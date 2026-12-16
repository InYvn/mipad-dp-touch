"""Bind one standard window of the explicitly selected app, on demand."""
import os
from dataclasses import dataclass
import AppKit as A
import ApplicationServices as AX
import Quartz as Q
from .layout import Busy, Refused, geometry


@dataclass(frozen=True)
class App:
    pid: int
    stamp: float
    name: str
    bundle: str = ""

    @classmethod
    def from_process(cls, process):
        if (process is None or process.isTerminated() or
                process.activationPolicy() != A.NSApplicationActivationPolicyRegular):
            return None
        pid = int(process.processIdentifier())
        date = process.launchDate()
        if not date or pid <= 0 or pid == os.getpid():
            return None
        name = str(process.localizedName() or "应用")[:64]
        return cls(pid, float(date.timeIntervalSinceReferenceDate()), name,
                   str(process.bundleIdentifier() or ""))

    def live(self):
        return self == self.from_process(A.NSRunningApplication.runningApplicationWithProcessIdentifier_(self.pid))


def front():
    return App.from_process(A.NSWorkspace.sharedWorkspace().frontmostApplication())


def choices():
    # Only on an explicit picker, capture or placement action. No windows,
    # titles or documents are enumerated. Never activate an application here.
    apps = (App.from_process(p) for p in A.NSWorkspace.sharedWorkspace().runningApplications())
    return sorted((a for a in apps if a), key=lambda a: (a.name.casefold(), a.pid))


def _read(element, name, *, optional=False):
    err, result = AX.AXUIElementCopyAttributeValue(element, name, None)
    if not err:
        return result
    if optional and err in (AX.kAXErrorAttributeUnsupported, AX.kAXErrorNoValue):
        return None
    if err == AX.kAXErrorCannotComplete and name in ("AXPosition", "AXSize", "AXMinimized"):
        raise Busy("窗口暂时没有响应，请核对状态后重试。")
    raise Refused("此窗口暂时无法访问，请切到普通窗口重试。")


def _value(window, name, kind):
    raw = _read(window, name)
    if raw is None or AX.AXValueGetType(raw) != kind:
        raise Refused("应用未提供有效的窗口位置。")
    ok, value = AX.AXValueGetValue(raw, kind, None)
    if not ok:
        raise Refused("无法读取窗口区域。")
    return tuple(value)


def _writable(window, prop):
    err, allowed = AX.AXUIElementIsAttributeSettable(window, prop, None)
    return not err and bool(allowed)


def _bind(element):
    if element is None or AX.AXUIElementSetMessagingTimeout(element, .18):
        raise Refused("应用暂时没有响应。")
    return element


class Window:
    def __init__(self, app):
        self.app = app
        if not AX.AXIsProcessTrusted():
            raise Refused("请先在系统设置中允许本 App 使用辅助功能。")
        if not app or not app.live():
            raise Refused("请先切到要移动的应用，或手动选择。")
        self.source = _bind(AX.AXUIElementCreateApplication(app.pid))
        element = _read(self.source, "AXFocusedWindow", optional=True)
        if element is None:
            element = _read(self.source, "AXMainWindow", optional=True)
        if element is None:
            element = self._only_window()
        self.element = _bind(element)
        self._validate()

    def _only_window(self):
        # Minimized windows often lose both focus and main status. Request
        # exactly one reference, only after checking the selected app's count.
        name = self.app.name
        err, count = AX.AXUIElementGetAttributeValueCount(self.source, "AXWindows", None)
        if err:
            raise Refused(f"请先切到「{name}」的普通窗口。")
        if count == 0:
            raise Refused(f"请先打开「{name}」的普通窗口。")
        if count != 1:
            raise Refused(f"「{name}」有多个窗口，请先选中目标窗口。")
        err, refs = AX.AXUIElementCopyAttributeValues(self.source, "AXWindows", 0, 1, None)
        if (err or not refs or len(refs) != 1 or refs[0] is None
                or AX.AXUIElementGetAttributeValueCount(self.source, "AXWindows", None) != (0, 1)):
            raise Refused(f"请先还原「{name}」的普通窗口。")
        if _read(self.source, "AXHidden", optional=True):
            raise Refused(f"请先显示「{name}」。")
        return refs[0]

    def _validate(self):
        err, pid = AX.AXUIElementGetPid(self.element, None)
        if err or pid != self.app.pid or not self.app.live():
            raise Refused("原窗口已关闭，请重新选择。")

    def read(self):
        self._validate()
        return geometry(_value(self.element, "AXPosition", AX.kAXValueCGPointType) +
                        _value(self.element, "AXSize", AX.kAXValueCGSizeType))

    def minimized(self):
        self._validate()
        state = _read(self.element, "AXMinimized")
        if type(state) is not bool:
            raise Refused("无法确认窗口是否已最小化。")
        return state

    def check(self, resize, *, minimized=False, toggle=False):
        w = self.element
        if self.minimized() != minimized:
            raise Refused(f"请先还原「{self.app.name}」的窗口。")
        if minimized and self._only_window() != w:
            raise Refused(f"「{self.app.name}」的窗口已变化，请重新选择。")
        if (_read(w, "AXRole") != "AXWindow" or _read(w, "AXSubrole") != "AXStandardWindow"
                or _read(w, "AXFullScreen", optional=True)
                or _read(w, "AXModal", optional=True) or _read(w, "AXSheets", optional=True)):
            if minimized:
                raise Refused(f"请先手动还原「{self.app.name}」并选择普通窗口。")
            raise Refused(f"请在「{self.app.name}」退出全屏或关闭对话框。")
        if toggle and not _writable(w, "AXMinimized"):
            raise Refused(f"请手动切换「{self.app.name}」的最小化状态。")
        if not _writable(w, "AXPosition"):
            raise Refused(f"「{self.app.name}」不允许移动此窗口。")
        if resize and not _writable(w, "AXSize"):
            raise Refused(f"「{self.app.name}」窗口固定，请尝试「原尺寸」。")

    def write(self, attribute, value):
        if attribute == "position":
            prop, val = "AXPosition", AX.AXValueCreate(AX.kAXValueCGPointType, Q.CGPointMake(*value))
        elif attribute == "size":
            prop, val = "AXSize", AX.AXValueCreate(AX.kAXValueCGSizeType, Q.CGSizeMake(*value))
        elif attribute == "minimized" and type(value) is bool:
            self.check(False, minimized=not value, toggle=True)
            AX.AXUIElementSetAttributeValue(self.element, "AXMinimized", value)
            return
        else:
            raise Refused("不支持的窗口操作。")
        self._validate()
        if not val:
            raise Refused("窗口尺寸无效。")
        # A successful setter can be clamped to the app's minimum. Even a
        # timeout can take effect, so the controller always reads back first.
        return AX.AXUIElementSetAttributeValue(self.element, prop, val) == 0
