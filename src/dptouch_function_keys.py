"""Mac actions for the Xiaomi keyboard. Invoked on the AppKit main thread."""
import ctypes as C
import time

import AppKit as A
import Quartz as Q
from Foundation import NSURL

import dptouch_display as displays
import dptouch_lock as lock
from dptouch_focus import FocusControl


def _native_step(did, direction):
    """Adjust an active built-in panel. A desktop Mac can have no such panel."""
    try:
        lib = C.CDLL("/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices")
        read = lib.DisplayServicesGetBrightness
        read.argtypes = [C.c_uint32, C.POINTER(C.c_float)]
        read.restype = C.c_int
        write = lib.DisplayServicesSetBrightness
        write.argtypes = [C.c_uint32, C.c_float]
        write.restype = C.c_int
        level = C.c_float()
        if not Q.CGDisplayIsBuiltin(did) or not Q.CGDisplayIsActive(did) or Q.CGDisplayIsAsleep(did):
            return None
        if read(did, C.byref(level)) != 0 or not 0 <= level.value <= 1:
            return None
        target = min(1.0, max(min(level.value, 0.05), level.value + direction / 16))
        if target != level.value and write(did, target) != 0:
            return None
        return round(target * 100)
    except (OSError, AttributeError):
        return None


def _audio_address(selector, scope):
    def fourcc(value):
        return int.from_bytes(value, 'big')
    return (C.c_uint32 * 3)(fourcc(selector), fourcc(scope), 0)


def _toggle_mic():
    """Toggle the default input device's actual mute property. No audio capture."""
    lib = C.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    args = [C.c_uint32, C.c_void_p, C.c_uint32, C.c_void_p]
    get = lib.AudioObjectGetPropertyData
    get.argtypes = args + [C.POINTER(C.c_uint32), C.c_void_p]
    put = lib.AudioObjectSetPropertyData
    put.argtypes = args + [C.c_uint32, C.c_void_p]
    writable = lib.AudioObjectIsPropertySettable
    writable.argtypes = [C.c_uint32, C.c_void_p, C.POINTER(C.c_uint8)]

    def read(obj, addr):
        val = C.c_uint32()
        size = C.c_uint32(C.sizeof(val))
        if get(obj, addr, 0, None, C.byref(size), C.byref(val)) or size.value != C.sizeof(val):
            return None
        return val.value

    default = _audio_address(b'dIn ', b'glob')
    mute = _audio_address(b'mute', b'inpt')
    dev = read(1, default)
    can_set = C.c_uint8()
    if not dev or writable(dev, mute, C.byref(can_set)) or not can_set.value:
        return "当前麦克风不支持系统静音"
    old = read(dev, mute)
    if old not in (0, 1) or read(1, default) != dev:
        return "无法确认当前麦克风"
    new = C.c_uint32(1 - old)
    if put(dev, mute, 0, None, C.sizeof(new), C.byref(new)):
        return "麦克风静音切换失败"
    if read(dev, mute) != new.value or read(1, default) != dev:
        return "请检查麦克风静音状态"
    return "麦克风已静音" if new.value else "麦克风已取消静音"


def _panel(frame, level):
    panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        frame, A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel,
        A.NSBackingStoreBuffered, False)
    panel.setReleasedWhenClosed_(False)
    panel.setOpaque_(False)
    panel.setHasShadow_(False)
    panel.setHidesOnDeactivate_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setLevel_(level)
    panel.setCollectionBehavior_(A.NSWindowCollectionBehaviorCanJoinAllSpaces |
                                 A.NSWindowCollectionBehaviorStationary |
                                 A.NSWindowCollectionBehaviorIgnoresCycle |
                                 A.NSWindowCollectionBehaviorFullScreenAuxiliary)
    panel.setFrame_display_(frame, False)
    return panel


def _tablet_screen(infos):
    tablet, _ = displays.pick_target(allow_unverified=False, infos=infos)
    if (not tablet or tablet.get("mirrored") or Q.CGDisplayIsInMirrorSet(tablet["id"])
            or Q.CGDisplayIsAsleep(tablet["id"])):
        return None
    for screen in A.NSScreen.screens():
        if screen.deviceDescription().get("NSScreenNumber") == tablet["id"]:
            return screen
    return None


class FunctionKeys:
    def __init__(self, log, connected=lambda: True):
        self.log = log
        self.focus = FocusControl(log, self._feedback, connected)
        self.shade = None
        self.manual_shade = False
        self.level = 100
        self.hud = None
        self.hud_until = 0

    def _clear_shade(self):
        if self.shade is not None:
            self.shade.orderOut_(None)
            self.shade = None
        self.level = 100
        self.manual_shade = False

    def sync(self, connected, *, panel_enabled=False):
        """Called on the existing 1 s tick, pause, screen changes and quit."""
        if not connected and self.focus.timer is not None and not self.focus.check_only:
            self.focus.cancel()
        if self.hud and (not connected or time.monotonic() >= self.hud_until):
            self.hud.orderOut_(None)
            self.hud = None
        if self.shade is not None:
            try:
                keep = connected or (self.manual_shade and panel_enabled)
                screen = _tablet_screen(displays.displays()) if keep else None
            except Exception:
                screen = None  # Screen enumeration can fail during unplug.
            if not screen or self.shade.screen() != screen or self.shade.frame() != screen.frame():
                self._clear_shade()

    def _brightness(self, direction):
        infos = displays.displays()
        for info in infos:
            if info["builtin"]:
                value = _native_step(info["id"], direction)
                if value is not None:
                    if not self.manual_shade:
                        self._clear_shade()
                    return "Mac 亮度 %d%%" % value
        # DP-in overrides Android brightness independently. A click-through
        # shade is reversible, needs no ADB and never changes the backlight.
        screen = _tablet_screen(infos)
        if not screen:
            self._clear_shade()
            return "未找到可单独调节的屏幕"
        if self.shade and self.shade.screen() != screen:
            self._clear_shade()
        self._show_shade(screen, self.level + direction * 5, self.manual_shade)
        return "平板画面 %d%% · 软件调光" % self.level

    def panel_display_id(self):
        """Return a verified screen ID for the next UI action, never a saved preference."""
        try:
            screen = _tablet_screen(displays.displays())
            return screen.deviceDescription().get("NSScreenNumber") if screen else None
        except Exception:
            return None

    def set_panel_level(self, level, expected_id):
        """Software only. Re-resolve on every action in case the panel moved."""
        if level == 100:
            self._clear_shade()
            return True
        if not isinstance(level, int) or not 25 <= level < 100 or expected_id is None:
            return False
        try:
            screen = _tablet_screen(displays.displays())
            if not screen or screen.deviceDescription().get("NSScreenNumber") != expected_id:
                self._clear_shade()
                return False
            self._show_shade(screen, level, True)
            return True
        except Exception as exc:
            self._clear_shade()
            self.log("平板画面调光失败 %r" % (exc,))
            return False

    def _show_shade(self, screen, level, manual):
        if self.shade and (self.shade.screen() != screen or self.shade.frame() != screen.frame()):
            self._clear_shade()
        self.level = min(100, max(25, level))
        if self.level == 100:
            self._clear_shade()
        else:
            self.manual_shade = manual
            if self.shade is None:
                self.shade = _panel(screen.frame(), A.NSStatusWindowLevel + 1)
                self.shade.setBackgroundColor_(A.NSColor.blackColor())
            self.shade.setAlphaValue_(1 - self.level / 100)
            self.shade.orderFrontRegardless()

    def _feedback(self, message):
        from dptouch_window import _ToastView, measure
        screen = A.NSScreen.mainScreen()
        if not screen:
            return
        frame = screen.visibleFrame()
        width = measure(message, A.NSFont.systemFontOfSize_(12)) + 40
        rect = A.NSMakeRect(frame.origin.x + (frame.size.width - width) / 2,
                            frame.origin.y + 66, width, 36)
        # Reuse the same window and content view while holding a brightness key.
        if self.hud is None:
            self.hud = _panel(rect, A.NSStatusWindowLevel + 2)
            self.hud.setBackgroundColor_(A.NSColor.clearColor())
            self.hud.setContentView_(_ToastView.alloc().initWithFrame_(A.NSMakeRect(0, 0, width, 36)))
        else:
            self.hud.setFrame_display_(rect, False)
        view = self.hud.contentView()
        view.text = message
        view.setNeedsDisplay_(True)
        self.hud_until = time.monotonic() + 1.1
        self.hud.orderFrontRegardless()

    def perform(self, number):
        if lock.screen_locked():
            return
        try:
            if number in (1, 2):
                message = self._brightness(-1 if number == 1 else 1)
            elif number == 3:
                message = _toggle_mic()
            elif number in (4, 5):
                path = ("/System/Applications/Utilities/Screenshot.app" if number == 4
                        else "/System/Applications/Siri.app")
                ok = A.NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(path))
                message = None if ok else ("无法打开截屏工具" if number == 4 else "请检查 Siri 设置")
            elif number == 6:
                self.focus.start()
                return
            else:
                return
            if message:
                self._feedback(message)
        except Exception as exc:
            self.log("悬浮键盘 F%d 操作失败 %r" % (number, exc))
