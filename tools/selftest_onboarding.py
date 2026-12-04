#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动引导离线自检：整窗覆盖、四步页面、按钮派发、权限/连接状态、外观、离屏出图。

    python tools/selftest_onboarding.py                     # 全过 exit 0
    python tools/selftest_onboarding.py --shots /tmp/onb    # 另外输出四张 PNG
    python tools/selftest_onboarding.py --appearance light  # 指定浅色/深色出图

不打开真实窗口、不读用户配置、不联网：app/engine 全部是本文件里的假对象。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import AppKit as A          # noqa: E402

import dptouch_edid as ED            # noqa: E402
import dptouch_onboarding as OB      # noqa: E402
import dptouch_window as UI          # noqa: E402

PAD_DISPLAY = {"id": 3, "vendor": ED.TARGET_VENDOR, "model": ED.TARGET_MODEL,
               "builtin": False, "serial": 1}
W, H = 980.0, 700.0                     # 主窗口内容尺寸（引导要铺满它）

FAILED = []
N = [0]


def check(name, got, want):
    N[0] += 1
    if got != want:
        FAILED.append(name)
        print("  ✗ %s\n     期望 %r\n     实际 %r" % (name, want, got))


def check_true(name, ok, detail=""):
    N[0] += 1
    if not ok:
        FAILED.append(name)
        print("  ✗ %s%s" % (name, " | " + detail if detail else ""))


class _FakeEngine(object):
    def __init__(self, state):
        self._state = dict(state)

    def status(self):
        return dict(self._state)


class _FakeWin(object):
    """SettingWindow 的替身：只实现引导会回调的三个方法。"""

    def __init__(self, app):
        self.app = app
        self.closed = 0

    def rehost_onboarding(self, animate=True):
        self.app.host.render()

    def close_onboarding(self):
        self.closed += 1
        self.app.host.clear()


class _Host(object):
    """模拟主窗口内容区：清空后让覆盖层重画。"""

    def __init__(self, app):
        self.app = app
        self.view = A.NSView.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
        self.view.setIdentifier_("host")
        self.overlay = None

    def clear(self):
        for sub in list(self.view.subviews()):
            sub.removeFromSuperview()

    def render(self):
        self.clear()
        self.overlay.render(self.view, W, H)

    def open(self):
        self.overlay = OB.OnboardingOverlay.alloc().initWithApp_(self.app)
        self.render()
        return self.overlay


class _FakeApp(object):
    def __init__(self, cfg=None, state=None):
        self.cfg = dict({"appearance": "system", "onboarded": False})
        self.cfg.update(cfg or {})
        self.engine = _FakeEngine(state or {"ax": False, "rc": 1,
                                            "devices": [], "touch_iface": False})
        self.calls = []
        self.win = _FakeWin(self)
        self.host = _Host(self)

    def set_appearance_mode(self, mode):
        self.calls.append(("appearance", mode))
        self.cfg["appearance"] = mode
        return mode

    def actOpenAx_(self, sender):
        self.calls.append(("ax", None))

    def actOpenInput_(self, sender):
        self.calls.append(("input", None))

    def _apply(self, **kw):
        self.calls.append(("apply", kw))
        self.cfg.update(kw)


def _texts(view):
    out = []

    def walk(v):
        try:
            s = v.stringValue()
        except Exception:
            s = ""
        if isinstance(v, A.NSButton):
            try:
                s = v.title() or s
            except Exception:
                pass
        if s:
            out.append(str(s))
        for child in v.subviews():
            walk(child)

    walk(view)
    return out


def _fire(overlay, key):
    ctrl = overlay.c[key]
    app = A.NSApplication.sharedApplication()
    return bool(app.sendAction_to_from_(ctrl.action(), ctrl.target(), ctrl))


def _shot(view, path):
    view.setNeedsDisplay_(True)
    A.NSRunLoop.currentRunLoop().runUntilDate_(
        A.NSDate.dateWithTimeIntervalSinceNow_(0.05))
    rect = view.bounds()
    rep = view.bitmapImageRepForCachingDisplayInRect_(rect)
    A.NSGraphicsContext.saveGraphicsState()
    A.NSGraphicsContext.setCurrentContext_(
        A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep))
    UI._page_bg().setFill()
    A.NSBezierPath.fillRect_(A.NSMakeRect(0, 0, rep.pixelsWide(), rep.pixelsHigh()))
    A.NSGraphicsContext.restoreGraphicsState()
    view.cacheDisplayInRect_toBitmapImageRep_(rect, rep)
    data = rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    return bool(data.writeToFile_atomically_(path, True))


def main():
    shots = None
    if "--shots" in sys.argv:
        shots = sys.argv[sys.argv.index("--shots") + 1]
        os.makedirs(shots, exist_ok=True)
    A.NSApplication.sharedApplication()
    A.NSApplication.sharedApplication().setActivationPolicy_(1)
    if "--appearance" in sys.argv:
        name = sys.argv[sys.argv.index("--appearance") + 1]
        if name in ("light", "dark"):
            A.NSApplication.sharedApplication().setAppearance_(
                A.NSAppearance.appearanceNamed_(
                    "NSAppearanceNameDarkAqua" if name == "dark" else "NSAppearanceNameAqua"))

    print("== 组1: 铺满整窗 + 四步都能排出来")
    app = _FakeApp()
    win = app.host.open()
    win._displays = lambda: [{"id": 1, "vendor": 0x610, "model": 0, "builtin": True}]
    check("内容宽度上限 760", win._cw, 760.0)
    check("内容在整窗居中", win._ox, (W - 760.0) / 2.0)
    check("覆盖层铺满窗口", (win._body.frame().size.width, win._body.frame().size.height),
          (W, H))
    titles = ("欢迎使用", "授予系统权限", "连接你的平板", "引导已完成")
    for i, title in enumerate(titles):
        win.index = i
        app.host.render()
        body = win._body
        problems = UI.check_layout(body, W, H)
        check("第 %d 步布局干净" % (i + 1), problems, [])
        texts = _texts(body)
        check_true("第 %d 步有标题 %r" % (i + 1, title), title in texts, str(texts[:6]))
        check_true("第 %d 步有进度点" % (i + 1),
                   any(isinstance(v, OB._Dots) for v in body.subviews()))
        check_true("第 %d 步有主按钮" % (i + 1), "primary" in win.c)
        check("第 %d 步返回键可用性" % (i + 1), win.c["back"].isEnabled(), i > 0)
        if shots:
            p = os.path.join(shots, "step%d.png" % (i + 1))
            check_true("第 %d 步出图" % (i + 1), _shot(body, p), p)

    print("== 组2: 第一步文案 = 欢迎使用 / Mipad DP Touch / 一句话")
    win.index = 0
    app.host.render()
    texts = _texts(win._body)
    check_true("有「欢迎使用」", "欢迎使用" in texts, str(texts[:8]))
    check_true("有「Mipad DP Touch」", "Mipad DP Touch" in texts, str(texts[:8]))
    check_true("有副标题", "让你的平板，成为 Mac 的触控延伸。" in texts, str(texts[:8]))

    print("== 组3: 前进/后退/完成都走真实 AppKit 派发")
    check_true("下一步派发", _fire(win, "primary"))
    check("前进到第 2 步", win.index, 1)
    check_true("返回派发", _fire(win, "back"))
    check("退回第 1 步", win.index, 0)
    for _ in range(3):
        _fire(win, "primary")
    check("走到第 4 步", win.index, 3)
    check("第 4 步主按钮文案", win.c["primary"].title(), "完成")
    check_true("完成派发", _fire(win, "primary"))
    check("完成后写入 onboarded", app.cfg.get("onboarded"), True)
    check_true("完成后触发 _apply", ("apply", {"onboarded": True}) in app.calls, str(app.calls))
    check("完成后关掉覆盖层", app.win.closed >= 1, True)
    check("关掉后内容区已清空", app.host.view.subviews(), [])

    print("== 组4: 外观卡片")
    app = _FakeApp()
    win = app.host.open()
    win._displays = lambda: []
    modes = [m for m, _ in OB.APPEARANCES]
    check("三张外观卡都在", sorted(k for k in win.c if k.startswith("appearance_")),
          sorted("appearance_" + m for m in modes))
    check("默认选中跟随系统", win.c["appearance_system"].selected_(), True)
    check_true("点深色卡派发", _fire(win, "appearance_dark"))
    check("写入外观", app.cfg.get("appearance"), "dark")
    check("选中态跟着变", win.c["appearance_dark"].selected_(), True)
    check("旧选中态清掉", win.c["appearance_system"].selected_(), False)

    print("== 组5: 权限状态与打开设置")
    app = _FakeApp(state={"ax": False, "rc": 1, "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 1
    app.host.render()
    texts = _texts(win._body)
    check("两项都待授权", texts.count("待授权"), 2)
    check_true("没有已授权", "已授权" not in texts)
    check_true("辅助功能有打开设置", _fire(win, "perm_ax"))
    check("点辅助功能走 actOpenAx_", app.calls[-1], ("ax", None))
    check_true("输入监控有打开设置", _fire(win, "perm_input"))
    check("点输入监控走 actOpenInput_", app.calls[-1], ("input", None))

    app = _FakeApp(state={"ax": True, "rc": 0, "devices": [{"name": "pad"}],
                          "touch_iface": True})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 1
    app.host.render()
    texts = _texts(win._body)
    check("都授权了 -> 两行已授权", texts.count("已授权"), 2)
    check_true("已授权时不再给按钮", "perm_ax" not in win.c and "perm_input" not in win.c)

    print("== 组6: 连接检测读真实状态")
    app = _FakeApp(state={"ax": True, "rc": 0, "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 2
    app.host.render()
    check("断开时三项都等待", _texts(win._body).count("等待连接"), 3)
    connected = _FakeApp(state={"ax": True, "rc": 0, "devices": [{"name": "pad"}],
                                "touch_iface": True})
    win2 = connected.host.open()
    win2._displays = lambda: [PAD_DISPLAY]
    win2.index = 2
    connected.host.render()
    check("全接上 -> 三项已连接", _texts(win2._body).count("已连接"), 3)

    print("== 组7: 状态没变不重排, 变了才重排")
    app = _FakeApp(state={"ax": True, "rc": 0, "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 2
    app.host.render()
    win.onTick_(None)                       # 建立快照
    first = win.c["primary"]
    for _ in range(3):
        win.onTick_(None)
    check("状态不变时主按钮还是同一个对象", win.c["primary"] is first, True)
    app.engine._state["touch_iface"] = True
    win.onTick_(None)
    check("状态变了才重排", win.c["primary"] is not first, True)
    check("重排后触控显示已连接", _texts(win._body).count("已连接"), 1)

    print()
    if FAILED:
        print("失败 %d 项:" % len(FAILED))
        for name in FAILED:
            print("  ✗", name)
        return 1
    print("共 %d 项断言, 全部通过" % N[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
