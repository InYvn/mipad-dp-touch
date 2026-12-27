"""The main app owns the sound session. Importing never opens an audio device."""
from pathlib import Path
import os
import re
import sys

_handle = None


def _native():
    global _handle
    import ctypes
    import objc
    from Foundation import NSProcessInfo
    frozen = getattr(sys, "frozen", False)
    if frozen:
        root = Path(sys.executable).parent.parent
        native, data = root / "Frameworks", root / "Resources"
    else:
        native = data = Path(__file__).resolve().parents[1] / "build/native"
    lib = native / "libDPTSound.dylib"
    if (not lib.is_file() or lib.is_symlink()
            or not NSProcessInfo.processInfo().isOperatingSystemAtLeastVersion_((14, 4, 0))):
        return None
    if _handle is None:
        _handle = ctypes.CDLL(str(lib))
    return objc.lookUpClass("DPTSoundHost").alloc().initWithResources_(str(data / "sound"))


def timing_text(value):
    if value == 0:
        return "无额外延迟"
    return "%s延后 %d 毫秒" % ("Mac mini " if value > 0 else "平板", abs(value))


def parse_delay(text):
    value = str(text).strip().replace("−", "-")
    if not re.fullmatch(r"[+-]?[0-9]{1,3}", value) or abs(int(value)) > 200:
        return None
    return int(value)


def saved_value(state):
    """Never silently choose one of two disagreeing profiles."""
    a, b = state.get("togetherMS"), state.get("splitMS")
    if a is not None and b is not None and a != b:
        return None
    return b if b is not None else a


class Sound:
    def __init__(self, log, *, tablet_right=False, on_side=None):
        self._log = log
        self._driver = None
        self._attempted = False
        self._test = any(k.startswith("DPTOUCH_SELFTEST_") for k in os.environ) or bool(os.getenv("DPTOUCH_TEST_DIR"))
        self.sleeping = False
        self._active = False
        self._visible = False
        self._saved = None
        self.tablet_right = tablet_right is True
        self._side_version = 0
        self._on_side = on_side
        self._edited = False
        self.previous_tool = False
        self.delay = 0
        self.db = -22
        self.state = {}
        self.error = ""

    def sync(self, enabled, automatic, visible, *, inspect=False):
        enabled = bool(enabled and not self.sleeping)
        automatic = automatic is True
        if self._test:
            return
        if not self._attempted and (visible or enabled and automatic):
            self._attempted = True
            try:
                self._driver = _native()
            except Exception as e:
                self._log("声音组件载入失败: %r" % (e,))
            if self._driver is None:
                self.error = "未载入声音组件。请使用带声音设置的版本和 macOS 14.4 或更高版本。"
        if inspect and (visible or automatic):
            # During migration an existing session belongs to its original
            # process. Do not take it over, stop it or claim the mic is off.
            from AppKit import NSRunningApplication
            self.previous_tool = any(not app.isTerminated() for app in
                NSRunningApplication.runningApplicationsWithBundleIdentifier_("io.inyvn.mipaddptouch.microphone"))
        self._active, self._visible = enabled, bool(visible)
        if self._driver is None:
            return
        self._driver.configure_(dict(enabled=enabled, auto=automatic and not self.previous_tool,
                                     visible=bool(visible), tabletRight=self.tablet_right))
        if visible and inspect:
            self._driver.refreshOutputs()
        self.update(dict(self._driver.snapshot()))

    def update(self, state):
        control = state.get("control", "")
        if control and control != self.state.get("control"):
            label = {"PREPARING": "正在准备", "READY": "已就绪", "USB": "等待有线调试授权或连接",
                     "ADB": "未找到 adb", "SERVER": "本机服务启动失败", "PORT": "本机端口占用或无响应",
                     "NO_KEY": "缺少调试密钥"}.get(control)
            if label:
                self._log("平板麦克风控制服务: " + label)
        self.state = state
        if "tabletRight" in state:
            self.tablet_right = bool(state["tabletRight"])
            # A refresh can discover an existing layout. Save only after the
            # host confirms a user change, never on a failed or pending write.
            version = int(state.get("sideVersion", 0))
            if version > self._side_version:
                self._side_version = version
                if self._on_side:
                    self._on_side(self.tablet_right)
        saved = saved_value(state)
        if saved != self._saved:
            if not self._edited or self.delay == self._saved:
                self.delay = int(saved or 0)
                self._edited = False
            self._saved = saved
        if self.delay == saved:
            self._edited = False

    def adjust(self, value):
        self.delay = max(-200, min(200, round(value)))
        self._edited = self.delay != self._saved
        if self.state.get("busy") == "pulses":
            self.command("offset", value=self.delay)

    def command(self, key, mode=0, value=0):
        if not self._driver or self._test:
            return
        if key not in ("endMic", "cancel", "choose", "restore", "add", "remove", "volume",
                       "preview", "side", "pulses", "verify", "offset", "apply"):
            return
        if key not in ("endMic", "cancel") and not (self._active and self._visible):
            return
        if self.previous_tool and key in ("preview", "verify", "pulses", "side"):
            return
        if key in ("pulses", "verify"):
            mode = 3
        if key in ("pulses", "apply"):
            value = self.delay
        self._driver.command_(dict(key=key, mode=int(mode), value=int(value), level=self.db))
        self.update(dict(self._driver.snapshot()))

    def suspend(self, exiting=False):
        self._active = self._visible = False
        if self._driver is not None:
            self._driver.suspend_(bool(exiting))
            self.update(dict(self._driver.snapshot()))
