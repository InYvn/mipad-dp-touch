"""AX coordinates in logical points. A move is bound to one actual window.

The adapter holds an AX element, never a mutable list index or title. Each
write changes just one attribute. Wait for acknowledgement between changes.
"""
from dataclasses import dataclass
import math


MODES = ("keep", "fit", "left", "right")


class Refused(Exception):
    """A human-readable reason for doing nothing."""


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
    half = math.floor((w - 8) / 2)
    if half < 280:
        raise Refused("屏幕太窄，无法左右分屏。")
    if mode == "left":
        return x, y, half, h
    return x + half + 8, y, w-half-8, h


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


class Move:
    """Finite write/read/rollback state machine, advanced on the AppKit thread."""
    def __init__(self, window, layout, before, wanted, *, undo=False):
        self.window = window
        self.layout = layout
        self.before = self.last = geometry(before)
        self.wanted = geometry(wanted)
        self.undo = undo
        self.done = self.ok = self.rolling = False
        self.reason = self.message = ""
        self.awaiting = None
        self.deadline = 0.
        self.count = 0
        self.record = None
        if equal(before, wanted):
            raise Refused("窗口已经在目标位置。")
        window.check(not equal(before[2:], wanted[2:]))

    @classmethod
    def begin(cls, window, layout, target, mode):
        screen = destination(layout, target)
        frame = geometry(window.read())
        if not any(x < frame[0]+frame[2] and frame[0] < x+w and
                   y < frame[1]+frame[3] and frame[1] < y+h
                   for x, y, w, h in (s["work"] for s in layout["screens"])):
            raise Refused("所选窗口已不在当前桌面。")
        return cls(window, layout, frame, placement(screen["work"], frame, mode))

    @classmethod
    def restore(cls, record, layout):
        if not layout or record.layout != layout:
            raise Refused("屏幕布局已变化，保留当前位置。")
        frame = geometry(record.window.read())
        if not equal(frame, record.after):
            raise Refused("窗口已经移动或缩放，保留你的调整。")
        return cls(record.window, layout, frame, record.before, undo=True)

    def finish(self, message):
        self.done = True
        self.message = message
        self.awaiting = None

    def _failed(self, reason):
        self.awaiting = None
        if self.rolling:
            self.finish("未能恢复原位置，请检查窗口。")
        elif equal(self.last, self.before):
            self.finish(reason)
        else:
            self.reason = reason
            self.rolling = True
            self.wanted = self.before

    def step(self, layout, now):
        if self.done:
            return
        if layout != self.layout:
            self.finish("屏幕发生变化，已停止操作。")
            return
        try:
            actual = geometry(self.window.read())
            if self.awaiting is not None:
                if equal(actual, self.awaiting):
                    self.last, self.awaiting = actual, None
                elif now < self.deadline:
                    return
                elif equal(actual, self.last):
                    self._failed("应用未接受请求。")
                    return
            if not equal(actual, self.last):
                # Includes a user drag, the app snapping to its own minimum
                # or the OS moving a window after an intervening layout change.
                self.finish("窗口位置或尺寸已变化，未继续调整。")
                return
            action = _next(actual, self.wanted)
            if not action:
                if self.rolling:
                    self.finish(self.reason + " 已恢复原位置。")
                else:
                    self.ok = True
                    self.record = Record(self.window, self.before, actual, self.layout)
                    self.finish("已恢复上一步。" if self.undo else "已移动并核对窗口位置。")
                return
            if self.count >= 8:
                self.finish("应用反复调整窗口，已停止。")
                return
            attr, target = action
            self.window.check(attr == "size")
            self.count += 1
            self.awaiting = target
            self.deadline = now + .48
            # A setter timeout is ambiguous. Never issue a second write until
            # the next measured frame confirms what actually happened.
            self.window.write(attr, target[:2] if attr == "position" else target[2:])
        except Refused as e:
            self.finish(str(e))
        except Exception:
            self.finish("窗口暂时不可用，请检查应用。")
