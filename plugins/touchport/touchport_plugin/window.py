"""Read a single selected application's focused standard window, on demand."""
import os
from dataclasses import dataclass
import AppKit as A
import ApplicationServices as AX
import Quartz as Q
from .layout import Refused, geometry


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
        source = _bind(AX.AXUIElementCreateApplication(app.pid))
        element = _read(source, "AXFocusedWindow", optional=True)
        if element is None:
            element = _read(source, "AXMainWindow", optional=True)
        if element is None:
            raise Refused("没有找到可移动的普通窗口。")
        self.element = _bind(element)
        self._validate()

    def _validate(self):
        err, pid = AX.AXUIElementGetPid(self.element, None)
        if err or pid != self.app.pid or not self.app.live():
            raise Refused("原窗口已关闭，请重新选择。")

    def read(self):
        self._validate()
        return geometry(_value(self.element, "AXPosition", AX.kAXValueCGPointType) +
                        _value(self.element, "AXSize", AX.kAXValueCGSizeType))

    def check(self, resize):
        self._validate()
        w = self.element
        if (_read(w, "AXRole") != "AXWindow" or _read(w, "AXSubrole") != "AXStandardWindow"
                or _read(w, "AXMinimized") or _read(w, "AXFullScreen", optional=True)
                or _read(w, "AXModal", optional=True) or _read(w, "AXSheets", optional=True)):
            raise Refused("请退出全屏、关闭对话框，选择普通窗口。")
        if not _writable(w, "AXPosition"):
            raise Refused("应用不允许移动此窗口。")
        if resize and not _writable(w, "AXSize"):
            raise Refused("窗口大小固定，请尝试「原尺寸」。")

    def write(self, attribute, value):
        if attribute == "position":
            prop, val = "AXPosition", AX.AXValueCreate(AX.kAXValueCGPointType, Q.CGPointMake(*value))
        elif attribute == "size":
            prop, val = "AXSize", AX.AXValueCreate(AX.kAXValueCGSizeType, Q.CGSizeMake(*value))
        else:
            raise Refused("不支持的窗口操作。")
        self._validate()
        if not val:
            raise Refused("窗口尺寸无效。")
        # Even a timed-out AX operation can take effect. The move controller
        # reads back the result before another operation is allowed.
        AX.AXUIElementSetAttributeValue(self.element, prop, val)
