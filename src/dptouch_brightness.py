"""Single, explicit DDC/CI luminance query. Never runs on connection."""
import json
import subprocess
import time

from dptouch_edid import find_helper


_UNREADABLE = "未收到有效回复，可继续使用软件调光"
_CHANGED = "屏幕状态已变化，请重新检查"
_STATUS = {
    "unavailable": "当前 Mac 无法查询 DDC/CI",
    "profile": "未识别这份屏幕数据，已跳过查询",
    "changed": _CHANGED,
    "unsupported": "设备报告不支持读取 DDC/CI 亮度",
    "transport": "无法发送亮度查询，可尝试直连平板",
    "no_reply": _UNREADABLE,
}


def describe(output, target):
    try:
        data = json.loads(output)
    except (ValueError, TypeError, RecursionError):
        return _UNREADABLE
    if (not isinstance(data, dict) or data.get("cmd") != "brightness" or
            type(data.get("display")) is not int or data["display"] != target):
        return _UNREADABLE
    status = data.get("status")
    if status != "ok":
        return _STATUS.get(status, _UNREADABLE) if isinstance(status, str) else _UNREADABLE
    value, maximum = data.get("value"), data.get("maximum")
    if (type(value) is not int or type(maximum) is not int or not 1 <= maximum <= 65535 or
            not 0 <= value <= maximum):
        return _UNREADABLE
    return "上次读数 %d / %d · 仅确认可读" % (value, maximum)


class BrightnessProbe:
    """Poll the bundled, single-response helper on the existing AppKit tick."""
    def __init__(self):
        self.target = self.child = None
        self.message = ""
        self.deadline = 0.

    def start(self, expected_id, current_id):
        if self.child is not None:
            return
        self.cancel()
        if (not isinstance(expected_id, int) or isinstance(expected_id, bool) or
                not 0 < expected_id <= 0xffffffff or expected_id != current_id):
            return
        self.target = int(expected_id)
        helper = find_helper()
        if not helper:
            self.message = "缺少显示器助手"
            return
        try:
            self.child = subprocess.Popen(
                [helper, "brightness", "--display", str(self.target)], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            self.message = "无法启动显示器助手"
            return
        self.deadline = time.monotonic() + 3.
        self.message = "正在读取平板亮度…"

    def cancel(self):
        self.message = ""
        self.target = None
        child, self.child = self.child, None
        if child is not None:
            if child.poll() is None:
                try:
                    child.kill()
                    child.wait(timeout=.05)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            child.stdout.close()

    def tick(self, current_id):
        if self.target is None:
            return
        if self.target != current_id:
            self.cancel()
            return
        child = self.child
        if child is None:
            return
        rc = child.poll()
        if rc is not None:
            self.child = None
            # The native helper emits a single short JSON object before exiting.
            with child.stdout as output:
                self.message = describe(output.read(1024), self.target) if rc == 0 else _UNREADABLE
        elif time.monotonic() >= self.deadline:
            self.cancel()
            self.target = current_id
            self.message = "读取超时，可继续使用软件调光"
