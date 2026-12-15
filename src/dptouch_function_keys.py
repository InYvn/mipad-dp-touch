"""Mac actions for the Xiaomi keyboard. Invoked on the AppKit main thread."""
import ctypes as C
import time

import AppKit as A
import Quartz as Q
from Foundation import NSURL

import dptouch_display as displays
import dptouch_lock as lock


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


def _clock_target():
    """Require both the actual clock AX item and its Apple process, even on 27."""
    import ApplicationServices as AX
    if not AX.AXIsProcessTrusted():
        return None
    bounds = Q.CGDisplayBounds(Q.CGMainDisplayID())
    point = (bounds.origin.x + bounds.size.width - 36, bounds.origin.y + 13)
    err, item = AX.AXUIElementCopyElementAtPosition(AX.AXUIElementCreateSystemWide(), *point, None)
    if err or not item:
        return None
    for attr, expected in (("AXRole", "AXMenuBarItem"), ("AXIdentifier", "com.apple.menuextra.clock")):
        err, value = AX.AXUIElementCopyAttributeValue(item, attr, None)
        if err or value != expected:
            return None
    err, pid = AX.AXUIElementGetPid(item, None)
    if err or pid <= 0:
        return None
    app = A.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app and app.bundleIdentifier() in ("com.apple.MenuBarAgent", "com.apple.controlcenter",
                                           "com.apple.systemuiserver"):
        return pid, point
    return None


def _toggle_focus():
    # macOS supports Option-clicking the clock to toggle Do Not Disturb.
    # Never click an unverified point or send a global click.
    target = _clock_target()
    if not target:
        return "请显示菜单栏时钟并允许辅助功能"
    pid, point = target
    events = [Q.CGEventCreateMouseEvent(None, kind, point, Q.kCGMouseButtonLeft)
              for kind in (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp)]
    if not all(events):
        return "无法切换勿扰模式"
    for event in events:
        Q.CGEventSetFlags(event, Q.kCGEventFlagMaskAlternate)
        Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, 1)
    for event in events:
        Q.CGEventPostToPid(pid, event)
    return None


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
    if not tablet or Q.CGDisplayIsInMirrorSet(tablet["id"]):
        return None
    for screen in A.NSScreen.screens():
        if screen.deviceDescription().get("NSScreenNumber") == tablet["id"]:
            return screen
    return None


class FunctionKeys:
    def __init__(self, log):
        self.log = log
        self.shade = None
        self.level = 100
        self.hud = None
        self.hud_until = 0

    def _clear_shade(self):
        if self.shade is not None:
            self.shade.orderOut_(None)
            self.shade = None
        self.level = 100

    def sync(self, connected):
        """Called on the existing 1 s tick, pause, screen changes and quit."""
        if self.hud and (not connected or time.monotonic() >= self.hud_until):
            self.hud.orderOut_(None)
            self.hud = None
        if self.shade is not None:
            try:
                screen = _tablet_screen(displays.displays()) if connected else None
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
        self.level = min(100, max(25, self.level + direction * 5))
        if self.level == 100:
            self._clear_shade()
        else:
            if self.shade is None:
                self.shade = _panel(screen.frame(), A.NSStatusWindowLevel + 1)
                self.shade.setBackgroundColor_(A.NSColor.blackColor())
            self.shade.setAlphaValue_(1 - self.level / 100)
            self.shade.orderFrontRegardless()
        return "平板画面 %d%% · 软件调光" % self.level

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
                message = _toggle_focus()
            else:
                return
            if message:
                self._feedback(message)
        except Exception as exc:
            self.log("悬浮键盘 F%d 操作失败 %r" % (number, exc))
