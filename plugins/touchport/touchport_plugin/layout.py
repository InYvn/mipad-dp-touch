"""AX coordinates in logical points. A move is bound to one actual window.

The adapter holds an AX element, never a mutable list index or title. Each
write changes just one attribute. Wait for acknowledgement between changes.
"""
from dataclasses import dataclass
import math


MODES = ("keep", "fit", "left", "right", "top", "bottom")
PAIRS = ("columns", "rows", "lead", "screens")


class Refused(Exception):
    """A human-readable reason for doing nothing."""


class Busy(Refused):
    """A transient AX read failure during an outstanding write."""


def geometry(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 4 or
            not all(type(n) in (int, float) and -100000 <= n <= 100000 for n in value)
            or min(value[2:]) < 1):
        raise Refused("无法确认窗口区域，请重新选择。")
    return tuple(value)


def panel(layout):
    if not layout:
        raise Refused("请连接平板并启用桥接。")
    if layout["mirrored"]:
        raise Refused("请先切换到扩展桌面。")
    if len(layout["screens"]) < 2:
        raise Refused("需要平板和另一块独立屏幕。")
    return next(s for s in layout["screens"] if s["id"] == layout["tablet"])


def mac(layout):
    screen = panel(layout)
    choices = [s for s in layout["screens"] if s["id"] != screen["id"]]
    builtin = [s for s in choices if s["builtin"]]
    if len(builtin) == 1:
        return builtin[0]
    if len(choices) == 1:
        return choices[0]
    return next((s for s in choices if s["id"] == layout["primary"]), None)


def destination(layout, target):
    if target == "tablet":
        return panel(layout)
    if target == "mac":
        result = mac(layout)
        if result:
            return result
    raise Refused("无法确认要移往哪块屏幕。")


def placement(work, previous, mode):
    """Keep is exact or refused. Tiling uses the entire safe area with a gutter."""
    x, y, w, h = geometry(work)
    _, _, width, height = geometry(previous)
    if mode not in MODES or w < 280 or h < 180:
        raise Refused("当前屏幕可用区域过小。")
    if mode == "keep":
        if width > w or height > h:
            raise Refused("原窗口比目标区域大，请使用「铺满」。")
        return x + math.floor((w-width)/2), y + math.floor((h-height)/2), width, height
    if mode == "fit":
        return x, y, w, h
    halves = split(work,vertical=mode in ("top","bottom"))
    return halves[int(mode in ("right","bottom"))]


def split(work, *, vertical=False, lead=False):
    """The AX work area starts at top left, including on a rotated display."""
    x,y,w,h = geometry(work)
    length = (h if vertical else w)-8
    first = math.floor(length*(2/3 if lead else 1/2))
    second = length-first
    if vertical:
        if min(first,second) < 180 or w < 280:
            raise Refused("可用高度不足，请尝试左右分屏。")
        return (x,y,w,first),(x,y+first+8,w,second)
    if min(first,second) < 280 or h < 180:
        raise Refused("可用宽度不足，请尝试上下分屏。")
    return (x,y,first,h),(x+first+8,y,second,h)


def pair_placement(layout,target,mode):
    work = geometry(destination(layout,target)["work"])
    if mode == "screens":
        other = destination(layout, "tablet" if target=="mac" else "mac")
        second = geometry(other["work"])
        if (min(work[2],second[2]) < 280 or min(work[3],second[3]) < 180
                or all(work[i]<second[i]+second[i+2] and second[i]<work[i]+work[i+2]
                       for i in (0,1))):
            raise Refused("无法确认两块独立的可用区域。")
        return work, second
    if mode not in PAIRS:
        raise Refused("请选择两个窗口的排列方式。")
    vertical = mode=="rows" or mode=="lead" and work[3]>work[2]
    return split(work,vertical=vertical,lead=mode=="lead")


def measured(window,layout):
    frame = geometry(window.read())
    if not any(x < frame[0]+frame[2] and frame[0] < x+w and
               y < frame[1]+frame[3] and frame[1] < y+h
               for x, y, w, h in (s["work"] for s in layout["screens"])):
        raise Refused("所选窗口已不在当前桌面。")
    return frame


def equal(a, b):
    return len(a) == len(b) and all(abs(x-y) <= 1 for x, y in zip(a, b))


def _next(current, wanted):
    # Shrink before crossing a display edge. Enlarge only at the destination.
    position, size = current[:2], current[2:]
    smaller = tuple(min(a, b) for a, b in zip(size, wanted[2:]))
    if not equal(size, smaller):
        return "size", position + smaller
    if not equal(position, wanted[:2]):
        return "position", wanted[:2] + size
    if not equal(size, wanted[2:]):
        return "size", position + wanted[2:]
    return None


@dataclass(frozen=True)
class Record:
    window: object
    before: tuple
    after: tuple
    layout: dict
    before_minimized: bool = False
    after_minimized: bool = False


class Move:
    """Finite write/read/rollback state machine, advanced on the AppKit thread."""
    def __init__(self, window, layout, before, wanted, *, undo=False,
                 before_minimized=False, wanted_minimized=False):
        self.window = window
        self.layout = layout
        self.before = self.last = geometry(before)
        self.wanted = geometry(wanted)
        self.before_minimized = self.last_minimized = before_minimized
        self.wanted_minimized = wanted_minimized
        self.undo = undo
        self.done = self.ok = self.rolling = False
        self.reason = self.message = ""
        self.awaiting = None
        self.check_after = 0.
        self.deadline = 0.
        self.count = 0
        self.record = None
        toggle = before_minimized != wanted_minimized
        if equal(before, wanted) and not toggle:
            raise Refused("窗口已经在目标位置。")
        window.check(not equal(before[2:], wanted[2:]), minimized=before_minimized, toggle=toggle)

    @classmethod
    def begin(cls, window, layout, target, mode):
        screen = destination(layout, target)
        frame = measured(window,layout)
        return cls(window, layout, frame, placement(screen["work"], frame, mode),
                   before_minimized=window.minimized())

    @classmethod
    def restore(cls, record, layout):
        if not layout or record.layout != layout:
            raise Refused("屏幕布局已变化，保留当前位置。")
        frame = geometry(record.window.read())
        if not equal(frame, record.after) or record.window.minimized() != record.after_minimized:
            raise Refused("窗口位置或状态已变化，保留你的调整。")
        return cls(record.window, layout, frame, record.before, undo=True,
                   before_minimized=record.after_minimized, wanted_minimized=record.before_minimized)

    def finish(self, message):
        self.done = True
        self.message = message
        self.awaiting = None

    def _failed(self, reason):
        self.awaiting = None
        if self.rolling:
            self.finish("未能恢复原状态，请检查窗口。")
        elif equal(self.last, self.before) and self.last_minimized == self.before_minimized:
            self.finish(reason)
        else:
            self.reason = reason
            self.rolling = True
            self.wanted = self.before
            self.wanted_minimized = self.before_minimized

    def step(self, layout, now):
        if self.done:
            return
        if layout != self.layout:
            self.finish("屏幕发生变化，已停止操作。")
            return
        if self.awaiting is not None and now < self.check_after:
            return
        try:
            actual = geometry(self.window.read())
            minimized = self.window.minimized()
            if self.awaiting is not None:
                frame, state = self.awaiting
                if equal(actual, frame) and minimized == state:
                    self.last, self.last_minimized, self.awaiting = actual, minimized, None
                elif now < self.deadline:
                    return
                elif equal(actual, self.last) and minimized == self.last_minimized:
                    if state == minimized:
                        self._failed("应用未接受请求。")
                    elif state:
                        self._failed("应用未能最小化窗口。")
                    else:
                        self._failed("请先手动还原窗口。")
                    return
            if not equal(actual, self.last) or minimized != self.last_minimized:
                # Includes a user drag, the app snapping to its own minimum
                # or the OS moving a window after an intervening layout change.
                self.finish("窗口位置或状态已变化，未继续调整。")
                return
            action = _next(actual, self.wanted)
            # Unminimize before geometry writes. Minimize only after the
            # original geometry is confirmed, including during a rollback.
            next_minimized = False if action else self.wanted_minimized
            toggle = minimized != next_minimized
            if not action and not toggle:
                if self.rolling:
                    self.finish(self.reason + " 已恢复原状态。")
                else:
                    self.ok = True
                    self.record = Record(self.window, self.before, actual, self.layout,
                                         self.before_minimized, minimized)
                    self.finish("已恢复上一步。" if self.undo else "已移动并核对窗口位置。")
                return
            if self.count >= 10:
                self.finish("应用反复调整窗口，已停止。")
                return
            self.count += 1
            # A setter timeout is ambiguous. Never issue a second write until
            # both the frame and the minimized state have been confirmed.
            if toggle:
                self.awaiting = actual, next_minimized
                # The Dock animation can block AX on the other process.
                # Yield to the run loop before the first bounded readback.
                self.check_after = now + .50
                self.deadline = now + 1.5
                self.window.write("minimized", next_minimized)
                return
            attr, target = action
            self.window.check(attr == "size")
            self.awaiting = target, False
            self.check_after = now
            self.deadline = now + .48
            self.window.write(attr, target[:2] if attr == "position" else target[2:])
        except Busy as e:
            if self.awaiting is None or now >= self.deadline:
                self.finish(str(e))
        except Refused as e:
            if self.awaiting is not None:
                # A lost acknowledgement is not a safe starting point for rollback.
                self.finish(str(e))
            else:
                self._failed(str(e))
        except Exception:
            self.finish("窗口暂时不可用，请检查应用。")


@dataclass(frozen=True)
class GroupRecord:
    records: tuple
    layout: dict
    title: str


class Group:
    """Preflight the whole selection, then move one window at a time.

    On failure roll back all confirmed moves, newest first. A manual change
    only invalidates that window's rollback, never another window's. A layout
    change cancels the entire job, including any rollback still in progress.
    """
    def __init__(self, plans, layout, title, *, undo=False, skipped=0):
        self.layout, self.title = layout, title
        self.undo, self.skipped = undo, skipped
        self.record = self.back = None
        self.ok = self.done = False
        self.reason = self.message = ""
        self.plans = list(plans)
        self.finished = []
        self.rollback = []
        self.unrestored = 0

    @classmethod
    def arrange(cls, entries, layout, title):
        panel(layout)
        seen = set()
        plans = []
        for window, rect in entries:
            if window.app.pid in seen:
                raise Refused("请选择不同的应用。")
            seen.add(window.app.pid)
            before = measured(window,layout)
            minimized = window.minimized()
            if equal(before,geometry(rect)) and not minimized:
                window.check(False)
                continue
            plans.append(Move(window,layout,before,rect,before_minimized=minimized))
        if not plans:
            raise Refused("窗口已经在目标位置。")
        return cls(plans,layout,title)

    @classmethod
    def restore(cls, entry, layout, *, keep_changes=False):
        if not layout or layout != entry.layout:
            raise Refused("屏幕布局已变化，保留当前位置。")
        plans = []
        skipped = 0
        for record in reversed(entry.records):
            try:
                plans.append(Move.restore(record,layout))
            except Refused:
                if not keep_changes:
                    raise
                skipped += 1
        if not plans:
            raise Refused("窗口已变化或不可用，保留当前位置。")
        return cls(plans,layout,entry.title,undo=True,skipped=skipped)

    def finish(self,message):
        self.message = message
        self.done = True

    def _rollback(self,layout,now):
        if self.back is None:
            if not self.rollback:
                detail = (f" 另有 {self.unrestored} 个窗口请核对。" if self.unrestored
                          else " 已撤回此前的移动。")
                self.finish(self.reason + detail)
                return
            try:
                self.back = Move.restore(self.rollback.pop(),layout)
            except Exception:
                self.unrestored += 1
                return
        self.back.step(layout,now)
        if self.back.done:
            self.unrestored += int(not self.back.ok)
            self.back = None

    def _complete(self,layout):
        # Recheck earlier windows. A later manual change must not become an
        # Undo target. The last window was just acknowledged by Move.step.
        verified = []
        for entry in self.finished[:-1]:
            try:
                if (equal(geometry(entry.window.read()),entry.after)
                        and entry.window.minimized() == entry.after_minimized):
                    verified.append(entry)
            except Exception:
                pass
        verified.append(self.finished[-1])
        self.ok = True
        self.record = GroupRecord(tuple(verified),layout,self.title)
        skipped = self.skipped + len(self.finished) - len(verified)
        action = "已撤回" if self.undo else "已应用"
        self.finish(action + self.title + (f"，另有 {skipped} 个窗口已变化。" if skipped else "。"))

    def step(self,layout,now):
        if self.done:
            return
        if layout != self.layout:
            self.finish("屏幕发生变化，已停止操作。")
            return
        if self.reason:
            self._rollback(layout,now)
            return
        task = self.plans[0]
        task.step(layout,now)
        if not task.done:
            return
        if not task.ok:
            if not self.finished:
                self.finish(task.message)
                return
            self.reason = task.message
            self.rollback = self.finished.copy()
            return
        self.finished.append(task.record)
        self.plans.pop(0)
        if not self.plans:
            self._complete(layout)


class Pair(Group):
    @classmethod
    def begin(cls, one, two, layout, target, mode):
        wanted = pair_placement(layout,target,mode)
        return cls.arrange(zip((one,two),wanted),layout,"双窗口投送")
