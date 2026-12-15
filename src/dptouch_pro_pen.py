"""Report 3 for the verified Xiaomi DP-in pen and its Quartz output.

Keep this state separate from the navigation Bridge (which also handles fingers).
The Engine serializes all calls, including release on disconnect/config changes.
"""
from dataclasses import dataclass, replace
import math
import struct
import time

import Quartz as Q
from objc import autorelease_pool

from dptouch_pressure import Response


REPORT_ID = 3
DEVICE_ID = 0x4D50
XY_MAX = 32767
PRESSURE_MAX = 8191
TILT_MAX = 60
# A drawing app only learns the pen from a proximity event. Apps (and their
# Qt/Cocoa tablet registries) can start while the pen is already hovering and
# would otherwise treat every tablet event as a plain mouse — no pressure, no
# tilt — until the pen happens to leave and re-enter range. Re-issue the
# entering-proximity event this often while hovering so a restart self-heals.
PROXIMITY_REFRESH_S = 1.0
_REPORT = struct.Struct('<BHHHbb')


@dataclass(frozen=True)
class Sample:
    in_range: bool
    down: bool
    x: int
    y: int
    pressure: int
    tx: int
    ty: int


def decode(report_id, data):
    if report_id != REPORT_ID:
        return None
    if len(data) == _REPORT.size + 1 and data[0] == REPORT_ID:
        data = data[1:]
    if len(data) != _REPORT.size:
        return None
    flags, x, y, p, tx, ty = _REPORT.unpack(data)
    in_range = bool(flags & 8)
    down = in_range and bool(flags & 1)
    return Sample(in_range, down, min(x, XY_MAX), min(y, XY_MAX),
                  min(p, PRESSURE_MAX) if down else 0,
                  max(-TILT_MAX, min(tx, TILT_MAX)),
                  max(-TILT_MAX, min(ty, TILT_MAX)))


def setting(value, minimum, maximum):
    """Unrecognized or corrupt preferences must leave the HID path unchanged."""
    return value if type(value) is int and minimum <= value <= maximum else 0


@dataclass(frozen=True)
class PenFeel:
    """Optional personal response followed by the existing soft/hard adjustment."""
    pressure: int = 0
    steady: int = 0
    response: Response | None = None

    @classmethod
    def from_config(cls, cfg):
        return cls(setting(cfg.get('pen_pressure'), -4, 4),
                   setting(cfg.get('pen_steady'), 0, 4),
                   Response.read(cfg.get("pen_response")))

    def curve(self, p):
        """Monotonic from 0 to 1, with no dead zone or early full pressure."""
        if self.response is not None:
            p = self.response.curve(p)
        if not self.pressure or p == 0 or p == 1:
            return p
        return p / (p + (1 - p) * 2 ** (self.pressure / 2))

    def input_at(self, output):
        """Place an already-shaped pressure sample on the preview curve."""
        base = output / (output + (1 - output) * 2 ** (-self.pressure / 2))
        return self.response.input_at(base) if self.response is not None else base

    def settings(self):
        return dict(pen_pressure=self.pressure,pen_steady=self.steady,
                    pen_response=list(self.response.levels) if self.response else None)


class StrokeFilter:
    """One active pen. No lookahead, extra events, timers or sample history.

    Smooth only slow movements. The time constant is independent of the HID
    report rate and the maximum trailing distance is bounded in panel space.
    """
    def __init__(self):
        self.feel = PenFeel()
        self.reset()

    def reset(self):
        self._previous = None

    def configure(self, cfg):
        feel = PenFeel.from_config(cfg)
        if self.feel != feel:
            self.reset()
            self.feel = feel

    def apply(self, sample, now):
        if not sample.down:
            self.reset()
            return sample
        strength = self.feel.steady
        p = sample.pressure
        if (self.feel.pressure or self.feel.response) and p:
            p = max(1, round(PRESSURE_MAX * self.feel.curve(p / PRESSURE_MAX)))
            if self.feel.response and sample.pressure<PRESSURE_MAX:
                p = min(p,PRESSURE_MAX-1)
        x, y = sample.x, sample.y
        if strength:
            if self._previous is not None:
                t, px, py = self._previous
                dt = now - t
                if 0 <= dt < .080:
                    dx, dy = x - px, y - py
                    # The same physical distance spans 1.5x more HID units
                    # along the short axis of the 3:2 panel.
                    distance = math.hypot(dx, dy / 1.5)
                    limit = strength * 24.0
                    decay = math.exp(-dt / (.004 * strength))
                    # Large changes and fast lines bypass the filter.
                    lag = decay / (1 + (distance / limit) ** 2)
                    x, y = x - dx * lag, y - dy * lag
            self._previous = (now, x, y)
            x, y = round(x), round(y)
        if (x, y, p) == (sample.x, sample.y, sample.pressure):
            return sample
        return replace(sample, x=x, y=y, pressure=p)


def map_sample(sample, panel, correction=None):
    """Keep the tablet axes, tilt and mouse location in one coordinate system."""
    if not sample.in_range or (panel.identity and correction is None):
        return sample
    point = panel.point(sample.x / XY_MAX, sample.y / XY_MAX)
    if point is None:
        return None
    if correction is not None:
        point = correction.point(*point)
    tx, ty = panel.tilt(sample.tx, sample.ty)
    return replace(sample, x=round(point[0] * XY_MAX), y=round(point[1] * XY_MAX), tx=tx, ty=ty)


class ProPen:
    def __init__(self):
        self.device = None
        self.last = None
        self.point = None
        # Session-local virtual pen. Only one physical pen drives it at a time.
        self.device_id = DEVICE_ID
        self.source = None
        self.sent = 0
        self._prox_at = 0.0

    def _event(self, kind, sample, point, entering=False):
        # Match Apple's two event forms: cursor motion/button transitions carry
        # a tablet subtype, while a stationary sensor update is a tablet point.
        with autorelease_pool():
            if self.source is None:
                self.source = Q.CGEventSourceCreate(Q.kCGEventSourceStateCombinedSessionState)
            is_proximity = kind == Q.kCGEventTabletProximity
            base = (Q.kCGEventMouseMoved if kind in (Q.kCGEventTabletPointer,
                                                     Q.kCGEventTabletProximity) else kind)
            event = Q.CGEventCreateMouseEvent(self.source, base, point, Q.kCGMouseButtonLeft)
            if event is None:
                raise RuntimeError('CGEventCreateMouseEvent failed for professional pen')
            Q.CGEventSetType(event, kind)
            si = Q.CGEventSetIntegerValueField
            sd = Q.CGEventSetDoubleValueField
            if is_proximity:
                si(event, Q.kCGTabletProximityEventDeviceID, self.device_id)
                si(event, Q.kCGTabletProximityEventSystemTabletID, self.device_id)
                si(event, Q.kCGTabletProximityEventTabletID, self.device_id)
                si(event, Q.kCGTabletProximityEventPointerID, 1)
                si(event, Q.kCGTabletProximityEventVendorID, 0x2717)
                # AppKit pen; the vendor-type stylus bit is also read by Qt 5.
                si(event, Q.kCGTabletProximityEventPointerType, 1)
                si(event, Q.kCGTabletProximityEventVendorPointerType, 2)
                si(event, Q.kCGTabletProximityEventVendorUniqueID, 0x27172D050001)
                si(event, Q.kCGTabletProximityEventEnterProximity, int(entering))
            else:
                if kind != Q.kCGEventTabletPointer:
                    si(event, Q.kCGMouseEventSubtype, Q.kCGEventMouseSubtypeTabletPoint)
                    sd(event, Q.kCGMouseEventPressure, sample.pressure / PRESSURE_MAX)
                    if kind in (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp):
                        si(event, Q.kCGMouseEventClickState, 1)
                si(event, Q.kCGTabletEventDeviceID, self.device_id)
                si(event, Q.kCGTabletEventPointButtons, int(sample.down))
                si(event, Q.kCGTabletEventPointX, sample.x)
                si(event, Q.kCGTabletEventPointY, sample.y)
                sd(event, Q.kCGTabletEventPointPressure, sample.pressure / PRESSURE_MAX)
                sd(event, Q.kCGTabletEventTiltX, sample.tx / TILT_MAX)
                sd(event, Q.kCGTabletEventTiltY, sample.ty / TILT_MAX)
            Q.CGEventPost(Q.kCGHIDEventTap, event)
            self.sent += 1

    def feed(self, device, sample, point):
        if self.device is not None and device != self.device:
            return
        if not sample.in_range:
            self.end()
            return
        last = self.last
        now = time.monotonic()
        if last is None or (not last.down and (now - self._prox_at) >= PROXIMITY_REFRESH_S):
            self._event(Q.kCGEventTabletProximity, sample, point, entering=True)
            self.device = device
            self._prox_at = now
        if sample.down and (last is None or not last.down):
            kind = Q.kCGEventLeftMouseDown
        elif last is not None and last.down and not sample.down:
            kind = Q.kCGEventLeftMouseUp
        elif last is None or point != self.point or (sample.x, sample.y) != (last.x, last.y):
            kind = Q.kCGEventLeftMouseDragged if sample.down else Q.kCGEventMouseMoved
        elif sample != last:
            kind = Q.kCGEventTabletPointer
        else:
            return
        self._event(kind, sample, point)
        self.last, self.point = sample, point

    def end(self, device=None):
        if (device is not None and device != self.device) or self.last is None:
            return
        sample, point = self.last, self.point
        self.last = self.point = self.device = None
        self._prox_at = 0.0
        if sample.down:
            self._event(Q.kCGEventLeftMouseUp, replace(sample, down=False, pressure=0), point)
        self._event(Q.kCGEventTabletProximity, sample, point)
