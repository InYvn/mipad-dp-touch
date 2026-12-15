"""Tablet-only gestures, media keys and function-row shortcuts."""
import ctypes
import threading
import time

try:
    import Quartz as Q
except Exception:  # pragma: no cover - pyobjc is bundled in the app
    Q = None

F13_KEYCODE = 105
F16_KEYCODE = 106
F17_KEYCODE = 64
F18_KEYCODE = 79
N_KEYCODE = 45
FN_FLAG = 0x00800000  # kCGEventFlagMaskSecondaryFn
FUNCTION_CODES = (122, 120, 99, 118, 96, 97)  # kVK_F1 ... kVK_F6
ICON_CODES = (83, 84, 85, 86, 87, 88)  # kVK_ANSI_Keypad1 ... Keypad6
ICON_MODS = 0x001e0000  # Shift + Control + Option + Command, see function_keys.h


class IconCheck:
    """Opt-in F1–F6 transport check, shared by the existing tap and AppKit.

    No extra monitor. Retain six presence bits and a fallback indicator only
    while the check is visible. A release from a previous check can neither
    trigger an action nor become a positive result in a new check.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self.stop()

    def start(self):
        with self._lock:
            self._token, self._mask, self._fallback = object(), 0, False

    def stop(self):
        with self._lock:
            self._token, self._mask, self._fallback = None, 0, False
            self._idle = object()

    def claim(self):
        """Each interval between checks also has a distinct identity."""
        with self._lock:
            return self._token if self._token is not None else self._idle

    def snapshot(self):
        with self._lock:
            return self._token, self._mask, self._fallback

    def consume(self, token, number, icon):
        with self._lock:
            if token is self._idle and self._token is None:
                return False
            if token is not None and token is self._token:
                if icon:
                    self._mask |= 1 << (number - 1)
                self._fallback = not icon
            return True


class GestureBridge:
    def __init__(self, log, accept_event, function_key=None, fn_icons=None, check=None):
        self._log = log
        self._accept_event = accept_event
        self._function_key = function_key
        self._fn_icons = fn_icons
        self.check = check if check is not None else IconCheck()
        self._claimed = {}
        self._last_icon = None
        self._active = function_key is not None
        self._thread = None
        self._tap = None
        self._running = False
        self._media_api = None
        self._media_failed = False

    def can_check(self):
        try:
            return bool(self._active and self._tap and Q.CGEventTapIsEnabled(self._tap))
        except Exception:
            return False

    def start(self):
        if Q is None:
            self._log("悬浮键盘桥: 缺少 Quartz，跳过")
            return
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="dptouch-gesture-bridge", daemon=True)
        self._thread.start()

    def _run(self):
        down = Q.CGEventMaskBit(Q.kCGEventKeyDown)
        tap = None
        if self._active:
            try:
                tap = Q.CGEventTapCreate(
                    Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault,
                    down | Q.CGEventMaskBit(Q.kCGEventKeyUp), self._callback, None)
            except Exception as exc:
                self._log("功能键拦截不可用 %r" % (exc,))
        try:
            if not tap:
                # Never fire a second action if we cannot consume the original F key.
                self._active = False
                tap = Q.CGEventTapCreate(
                    Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionListenOnly,
                    down, self._callback, None)
        except Exception as e:
            self._log("悬浮键盘桥: 创建失败 %r" % (e,))
            return
        if not tap:
            self._log("悬浮键盘桥: 需要“输入监控”或“辅助功能”权限，未启动")
            return
        self._tap = tap
        src = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
        loop = Q.CFRunLoopGetCurrent()
        Q.CFRunLoopAddSource(loop, src, Q.kCFRunLoopCommonModes)
        self._log("悬浮键盘桥已启动，图标功能键%s" % ("可用" if self._active else "需要辅助功能权限"))
        Q.CFRunLoopRun()

    def _function_event(self, type_, code, event):
        from dptouch_event_source import sender_id
        sender = sender_id(event)
        if sender <= 0:
            return event
        # The module emits 12 ms down/up pairs. Never replay a stale press
        # after sleep, a lost key-up or re-enumeration of the USB service.
        now = time.monotonic()
        self._claimed = {k: claim for k, claim in self._claimed.items() if now - claim[0] < 1}
        key = (sender, code)
        if type_ == Q.kCGEventKeyUp:
            claim = self._claimed.pop(key, None)
            if claim is None:
                return event
            # Run once per complete press, after releasing the transport modifiers.
            if self._accept_event(event):
                codes = ICON_CODES if code in ICON_CODES else FUNCTION_CODES
                number = codes.index(code) + 1
                if self.check.consume(claim[1], number, codes is ICON_CODES):
                    return None
                # Some drivers can report one semantic key on both nodes.
                # Avoid immediately undoing a toggle, but let brightness repeat.
                if codes is ICON_CODES and number >= 3:
                    if (self._last_icon and key == self._last_icon[0] and
                            now - self._last_icon[1] < 0.08):
                        return None
                    self._last_icon = key, now
                self._function_key(number)
            return None
        if Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventAutorepeat):
            return None if key in self._claimed else event
        self._claimed.pop(key, None)
        flags = Q.CGEventGetFlags(event) & ICON_MODS
        if code in ICON_CODES:
            if flags != ICON_MODS:
                return event
        elif flags or not self._fn_icons or not self._fn_icons():
            return event
        if not self._accept_event(event):
            return event
        self._claimed[key] = now, self.check.claim()
        return None

    def _callback(self, proxy, type_, event, refcon):
        try:
            if type_ in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                self._claimed.clear()
                self._last_icon = None
                if self._tap:
                    Q.CGEventTapEnable(self._tap, True)
                return event
            if type_ not in (Q.kCGEventKeyDown, Q.kCGEventKeyUp):
                return event
            code = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
            if self._active and (code in ICON_CODES or code in FUNCTION_CODES):
                return self._function_event(type_, code, event)
            if type_ != Q.kCGEventKeyDown:
                return event
            if code not in (F13_KEYCODE, F16_KEYCODE, F17_KEYCODE, F18_KEYCODE):
                return event
            if not self._accept_event(event):
                return event
            if Q.CGEventGetFlags(event) & (Q.kCGEventFlagMaskControl | Q.kCGEventFlagMaskAlternate |
                                           Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskShift):
                return event
            if Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventAutorepeat):
                return event
            if code == F13_KEYCODE:
                self._notify_center()
            elif code == F16_KEYCODE:
                self._media(5)      # previous track
            elif code == F17_KEYCODE:
                self._media(2)      # toggle play/pause
            elif code == F18_KEYCODE:
                self._media(4)      # next track
        except Exception:
            pass
        return event

    def _media(self, command):
        """Send a system-wide media command (private MediaRemote SPI).

        F16/F17/F18 arrive from the tablet because macOS ignores the keyboard-
        page media usages on a generic HID keyboard. The SPI is the same one
        media-key utilities use; failures only disable this bridge.
        """
        if self._media_failed:
            return
        try:
            if self._media_api is None:
                lib = ctypes.CDLL(
                    "/System/Library/PrivateFrameworks/MediaRemote.framework/MediaRemote")
                lib.MRMediaRemoteSendCommand.argtypes = [ctypes.c_int, ctypes.c_void_p]
                lib.MRMediaRemoteSendCommand.restype = ctypes.c_bool
                self._media_api = lib
            ok = self._media_api.MRMediaRemoteSendCommand(command, None)
            if not ok:
                self._log("媒体键: 命令 %d 返回失败" % command)
        except Exception as e:
            self._media_failed = True
            self._log("媒体键: MediaRemote 不可用 %r" % (e,))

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
