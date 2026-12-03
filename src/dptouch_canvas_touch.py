"""Bounded, opt-in contact snapshots for the frontmost TouchCanvas window."""
from collections import deque
import struct
import threading


_SLOT = struct.Struct('<BBHH')


def decode_contacts(report_id, raw):
    """Verified 10-slot report 1, with either IOKit report-ID convention."""
    if report_id != 1:
        return None
    if len(raw) == 62 and raw[0] == 1:
        raw = raw[1:]
    if len(raw) != 61 or raw[-1] > 10:
        return None
    out = {}
    for offset in range(0, 60, 6):
        flags, identity, x, y = _SLOT.unpack_from(raw, offset)
        if not flags & 1:
            continue
        if identity in out or x > 32767 or y > 32767:
            return None
        out[identity] = (identity, x / 32767, y / 32767)
    if len(out) != raw[-1]:
        return None
    return tuple(out.values())


class ContactQueue:
    def __init__(self, limit=256):
        self._lock = threading.Lock()
        self._queue = deque()
        self._limit = limit
        self._owner = None
        self._device = None

    def set_focus(self, owner, focused):
        with self._lock:
            if self._owner is not None and self._owner != owner:
                return False
            wanted = owner if focused else None
            if self._owner != wanted:
                self._queue.clear()
                self._device = None
                self._owner = wanted
            return True

    def interested(self):
        with self._lock:
            return self._owner is not None

    def post(self, device, contacts):
        with self._lock:
            if self._owner is None or (self._device is not None and device != self._device):
                return
            self._device = device if contacts else None
            if len(self._queue) >= self._limit:
                self._queue.clear()
                self._queue.append({'contacts': (), 'cancelled': True})
            self._queue.append({'contacts': contacts, 'cancelled': False})

    def remove(self, device=None):
        with self._lock:
            if self._owner is None or (self._device is not None and device not in (None, self._device)):
                return
            self._queue.clear()
            self._queue.append({'contacts': (), 'cancelled': True})
            self._device = None

    def drain(self, owner):
        with self._lock:
            if owner != self._owner:
                return ()
            result = tuple(self._queue)
            self._queue.clear()
            return result


class TouchRoute:
    """Never start a canvas gesture outside its bounds or mid-contact."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = False
        self.started = False

    def deliver(self, frame, convert, inside):
        if frame['cancelled']:
            self.reset()
            return {'contacts': [], 'cancelled': True}
        points = [(cid, *convert(x, y)) for cid, x, y in frame['contacts']]
        if not points:
            self.armed = True
            self.started = False
            return {'contacts': [], 'cancelled': False}
        if not self.armed:
            return None
        if not self.started:
            if not all(inside(x, y) for _, x, y in points):
                self.armed = False
                return None
            self.started = True
        return {'contacts': points, 'cancelled': False}


_MAILBOX = ContactQueue()


def mailbox():
    """The one mailbox the input engine writes and canvas windows read."""
    return _MAILBOX


def snapshot(slots):
    """Active contacts from the engine's per-finger state, as (id, x, y)."""
    out = []
    for index, state in enumerate(slots):
        if not state.get('down'):
            continue
        x, y = state.get('x'), state.get('y')
        if x is None or y is None:
            continue
        out.append((index, float(x), float(y)))
    return tuple(out)


def apply_contact(slots, mapping, cookie, value):
    """Update one finger slot from a normalized element value.

    ``mapping`` is the engine's cookie -> (slot, kind) table. Returns True when
    a canvas window may want a fresh snapshot. The firmware sends a zero
    coordinate before the release flag, so zero never moves an existing point.
    """
    hit = mapping.get(cookie) if mapping else None
    if not hit:
        return False
    index, kind = hit
    if not 0 <= index < len(slots):
        return False
    state = slots[index]
    if kind == 'tip':
        state['down'] = bool(value)
    elif kind == 'inr':
        if not value:
            state['down'] = False
    elif kind in ('x', 'y'):
        if float(value) <= 0.0:
            return False
        state[kind] = float(value)
    else:
        return False
    return True
