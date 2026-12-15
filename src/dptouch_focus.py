"""Toggle only the Do Not Disturb control exposed by macOS Control Center."""
import time

import AppKit as A
import ApplicationServices as AX
import Quartz as Q
from Foundation import NSTimer

from dptouch_axkb import _attr, _children
import dptouch_lock as lock


_CENTER = "com.apple.controlcenter"
_MENU_AGENT = "com.apple.MenuBarAgent"
_MENU_ID = "com.apple.menuextra.controlcenter"
_DND_NAMES = {"勿扰模式", "勿擾模式", "do not disturb"}
_DETAILS_NAMES = {"显示详细信息", "顯示詳細資訊", "show details"}
_TOGGLES = {"AXCheckBox", "AXSwitch", "AXToggleButton", "AXButton"}


def _application(identifier):
    for proc in A.NSRunningApplication.runningApplicationsWithBundleIdentifier_(identifier):
        if not proc.bundleURL() or not str(proc.bundleURL().path()).startswith("/System/Library/"):
            continue
        element = AX.AXUIElementCreateApplication(proc.processIdentifier())
        AX.AXUIElementSetMessagingTimeout(element, 0.25)
        return element
    return None


def _pid(item):
    err, pid = AX.AXUIElementGetPid(item, None)
    return pid if not err and pid > 0 else None


def _windows(app):
    windows = list(_attr(app, "AXWindows") or ())
    focused = _attr(app, "AXFocusedWindow")
    if focused is not None and focused not in windows:
        windows.append(focused)
    return windows


def _menu_items_at_edge():
    # Some menu bar windows aren't enumerable. Hit-test for an AX element
    # only. Never move the mouse or send a click to a screen position.
    system = AX.AXUIElementCreateSystemWide()
    bounds = Q.CGDisplayBounds(Q.CGMainDisplayID())
    right = bounds.origin.x + bounds.size.width
    deadline = time.monotonic() + 0.4
    for offset in range(12, 322, 16):
        if time.monotonic() >= deadline:
            return
        err, item = AX.AXUIElementCopyElementAtPosition(system, right - offset, bounds.origin.y + 13, None)
        if not err and item is not None:
            yield item


def _menu_button(center, log):
    # On macOS 27 the menu is a MenuBarAgent window, which can include
    # references to other apps. Never descend into their menus.
    owners = [el for el in (center, _application(_MENU_AGENT)) if el is not None]
    pids = {_pid(owner) for owner in owners} - {None}

    def candidates():
        for owner in owners:
            for bar in [_attr(owner, "AXExtrasMenuBar"), *_windows(owner)]:
                if bar is not None:
                    yield from _children(bar)
        yield from _menu_items_at_edge()

    for item in candidates():
        if _pid(item) in pids and _attr(item, "AXIdentifier") == _MENU_ID:
            role = _attr(item, "AXRole")
            if role in ("AXMenuBarItem", "AXButton"):
                return item
            log("悬浮键盘 F6 · 控制中心入口不匹配 role=%s" % role)
    log("悬浮键盘 F6 · 未找到控制中心入口，系统服务数 %d" % len(pids))
    return None


def _nodes(window):
    todo = [window]
    for _ in range(160):
        if not todo:
            return
        item = todo.pop()
        yield item
        todo.extend(reversed(_children(item)))


def _panel(center):
    """Look for exact Control Center IDs, never a screen position or row index."""
    for window in _windows(center):
        nodes = list(_nodes(window))
        ids = [str(_attr(item, "AXIdentifier") or "") for item in nodes]
        if "focus-modes-header" in ids:
            return window, "details", nodes
        for item, identifier in zip(nodes, ids):
            if identifier == "controlcenter-focus-modes" or identifier.startswith("controlcenter-focus-modes-"):
                return window, "summary", item
    return None, None, None


def _details_action(item):
    err, actions = AX.AXUIElementCopyActionNames(item, None)
    if not err:
        for action in actions or ():
            if action == "AXPress":
                continue  # Pressing the compact toggle may resume a different Focus.
            if action == "AXShowDetails":
                return action
            # SwiftUI also exposes custom actions as "Name:<label>\nTarget:…".
            name = str(action).partition("\n")[0].removeprefix("Name:").strip().casefold()
            if name in _DETAILS_NAMES:
                return action
            err, desc = AX.AXUIElementCopyActionDescription(item, action, None)
            if not err and str(desc).strip().casefold() in _DETAILS_NAMES:
                return action
    return None


def _value(item):
    value = _attr(item, "AXValue")
    if value in (0, "0"):
        return False
    if value in (1, "1"):
        return True
    return None


def _dnd(nodes):
    """Only a single, clearly labelled, readable switch is eligible."""
    matches = []
    other_on = False
    for item in nodes:
        if _attr(item, "AXRole") not in _TOGGLES:
            continue
        value = _value(item)
        if value is None:
            continue
        label = str(_attr(item, "AXDescription") or _attr(item, "AXTitle") or "").strip().casefold()
        if label in _DND_NAMES:
            matches.append((item, value))
        elif value:
            other_on = True
    if len(matches) != 1:
        return None, None, other_on
    return *matches[0], other_on


class FocusControl:
    """Advance on the main run loop. One press maximum, even on AX timeout."""
    def __init__(self, log, feedback, connected):
        self.log = log
        self.feedback = feedback
        self.connected = connected
        self.timer = None
        self.center = self.opener = None

    def start(self, check_only=False):
        if self.timer is not None:
            return
        self.check_only = check_only
        self.opened = self.expanded = False
        self.expected = self.summary_active = None
        self.deadline = time.monotonic() + 2.5
        self.log("悬浮键盘 F6 · " + ("检查勿扰控件" if check_only else "收到按键"))
        if not AX.AXIsProcessTrusted():
            self._finish("请允许辅助功能以使用勿扰键")
            return
        self.center = _application(_CENTER)
        if self.center is None:
            self._finish("未找到系统控制中心")
            return
        self.timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.08, True, self._tick)
        self._tick(self.timer)

    def cancel(self):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self.center = self.opener = None

    def _finish(self, message):
        try:
            if self.opener is not None and _panel(self.center)[0] is not None:
                AX.AXUIElementPerformAction(self.opener, "AXPress")
        finally:
            self.cancel()
        self.log("悬浮键盘 F6 · " + message)
        self.feedback(message)

    def _tick(self, timer):
        try:
            if timer != self.timer:
                return
            if lock.screen_locked() or (not self.check_only and not self.connected()):
                self.cancel()
                return
            self._advance()
        except Exception as exc:
            self.cancel()
            self.log("悬浮键盘 F6 · 控制中心操作失败 " + type(exc).__name__)
            self.feedback("请在控制中心检查勿扰状态")

    def _advance(self):
        if time.monotonic() >= self.deadline:
            if self.expected is not None:
                return self._finish("未确认勿扰状态，请在控制中心检查")
            if self.expanded:
                return self._finish("未找到勿扰模式开关")
            return self._finish("请在控制中心添加「专注模式」控件")
        window, page, content = _panel(self.center)
        if window is None:
            if not self.opened and not self.expanded and self.expected is None:
                self.opened = True
                self.opener = _menu_button(self.center, self.log)
                if self.opener is None:
                    return self._finish("请打开控制中心后再试")
                err = AX.AXUIElementPerformAction(self.opener, "AXPress")
                if err:
                    self.log("悬浮键盘 F6 · 打开控制中心返回 %s" % err)
            return
        if page == "summary":
            if not self.expanded and self.expected is None:
                action = _details_action(content)
                if not action:
                    return self._finish("无法展开专注模式，请在控制中心检查")
                self.expanded = True
                self.summary_active = _value(content)
                err = AX.AXUIElementPerformAction(content, action)
                if err:
                    self.log("悬浮键盘 F6 · 展开专注模式返回 %s" % err)
            return
        item, enabled, other_on = _dnd(content)
        if item is None:
            return
        if self.expected is not None:
            if enabled == self.expected:
                return self._finish("勿扰模式已开启" if enabled else "勿扰模式已关闭")
            return
        if other_on or (self.summary_active and not enabled):
            return self._finish("其他专注模式正在使用，已保留")
        err, actions = AX.AXUIElementCopyActionNames(item, None)
        if _attr(item, "AXEnabled") in (False, "0") or err or "AXPress" not in (actions or ()):
            return self._finish("系统勿扰开关当前不可用")
        if self.check_only:
            return self._finish("已找到勿扰开关，当前" + ("开启" if enabled else "关闭"))
        self.expected = not enabled
        self.deadline = time.monotonic() + 1.5
        AX.AXUIElementPerformAction(item, "AXPress")
