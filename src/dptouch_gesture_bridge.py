"""Reserved-hotkey bridge for trackpad gestures.

The tablet HAL cannot express Apple's Fn key over standard USB HID, so a
right-edge two-finger swipe arrives as F13. This bridge listens for F13 and
posts Fn+N, which is macOS's official "Show Notification Center" shortcut.

Listen-only: the event is never swallowed, and a missing permission only
disables the bridge.
"""
import threading

try:
    import Quartz as Q
except Exception:  # pragma: no cover - pyobjc is bundled in the app
    Q = None

F13_KEYCODE = 105
N_KEYCODE = 45
FN_FLAG = 0x00800000  # kCGEventFlagMaskSecondaryFn


class GestureBridge:
    def __init__(self, log):
        self._log = log
        self._thread = None
        self._tap = None
        self._running = False

    def start(self):
        if Q is None:
            self._log("通知中心桥: 缺少 Quartz，跳过")
            return
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="dptouch-gesture-bridge", daemon=True)
        self._thread.start()

    def _run(self):
        try:
            mask = Q.CGEventMaskBit(Q.kCGEventKeyDown)
            tap = Q.CGEventTapCreate(
                Q.kCGSessionEventTap,
                Q.kCGHeadInsertEventTap,
                Q.kCGEventTapOptionListenOnly,
                mask,
                self._callback,
                None,
            )
        except Exception as e:
            self._log("通知中心桥: 创建失败 %r" % (e,))
            return
        if not tap:
            self._log("通知中心桥: 需要“输入监控”或“辅助功能”权限，未启动")
            return
        self._tap = tap
        src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(loop, src, Q.kCFRunLoopCommonModes)
        self._log("通知中心桥: 已启动（F13 -> Fn+N）")
        Q.CFRunLoopRun()

    def _callback(self, proxy, type_, event, refcon):
        try:
            if type_ in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                if self._tap:
                    Q.CGEventTapEnable(self._tap, True)
                return event
            code = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
            if code == F13_KEYCODE:
                self._notify_center()
        except Exception:
            pass
        return event

    def _notify_center(self):
        try:
            src = Q.CGEventSourceCreate(Q.kCGEventSourceStateHIDSystemState)
            for down in (True, False):
                ev = Q.CGEventCreateKeyboardEvent(src, N_KEYCODE, down)
                Q.CGEventSetFlags(ev, FN_FLAG)
                Q.CGEventPost(Q.kCGHIDEventTap, ev)
            self._log("通知中心: Fn+N")
        except Exception as e:
            self._log("通知中心: 合成失败 %r" % (e,))
