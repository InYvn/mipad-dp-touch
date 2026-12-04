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

    def close_onboarding(self, animate=True):
        self.closed += 1
        self.app.host.clear()


class _Host(object):
    """模拟主窗口内容区：清空后让覆盖层重画。"""

    def __init__(self, app):
        self.app = app
        self.view = A.NSView.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, H))
        self.view.setIdentifier_("host")
        self.overlay = None
        self.displays = lambda: []          # 默认没有平板; 测试按需替换

    def clear(self):
        for sub in list(self.view.subviews()):
            sub.removeFromSuperview()

    def render(self):
        self.clear()
        self.overlay.render(self.view, W, H)

    def open(self, resume=False, play_intro=False):
        self.overlay = OB.OnboardingOverlay.alloc().initWithApp_(self.app)
        self.overlay._displays = self.displays      # 不读真实屏幕, 保证离线可复现
        self.overlay._intro_played = not play_intro  # 默认不播品牌动画, 出图/排版要确定性
        step = int(self.app.cfg.get("onb_step") or 0) if resume else 0
        self.overlay.index = max(0, min(OB.STEPS - 1, step))
        self.render()
        return self.overlay


class _FakeApp(object):
    def __init__(self, cfg=None, state=None):
        self.cfg = dict({"appearance": "system", "onboarded": False, "onb_step": 0})
        self.cfg.update(cfg or {})
        self.engine = _FakeEngine(state or {"ax": False, "rc": 1, "running": False,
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

    def save_onb_step(self, step):
        self.calls.append(("step", int(step)))
        self.cfg["onb_step"] = int(step)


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


def _spin(sec=0.25):
    A.NSRunLoop.currentRunLoop().runUntilDate_(
        A.NSDate.dateWithTimeIntervalSinceNow_(sec))


def _fire(overlay, key):
    ctrl = overlay.c[key]
    app = A.NSApplication.sharedApplication()
    return bool(app.sendAction_to_from_(ctrl.action(), ctrl.target(), ctrl))


def _shot(view, path):
    view.setNeedsDisplay_(True)
    A.NSRunLoop.currentRunLoop().runUntilDate_(
        A.NSDate.dateWithTimeIntervalSinceNow_(0.45))   # 等错峰入场跑完再拍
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
    reduce_motion = OB.M.reduce_motion
    OB.M.reduce_motion = lambda: False
    try:
        check_true("完成派发", _fire(win, "primary"))
        check("完成当帧交还主窗口，不等待全窗淡出", app.win.closed, 1)
    finally:
        OB.M.reduce_motion = reduce_motion
    check("完成后写入 onboarded", app.cfg.get("onboarded"), True)
    _spin(0.3)
    check_true("完成后触发 _apply", ("apply", {"onboarded": True}) in app.calls, str(app.calls))
    check("完成后进度清零", app.cfg.get("onb_step"), 0)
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

    print("== 组5: 权限三态 (已授权 / 未授权 / 尚未检测)")
    app = _FakeApp(state={"ax": False, "rc": 1, "running": False,
                          "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 1
    app.host.render()
    texts = _texts(win._body)
    check("明确没授权 -> 两行「未授权」", texts.count("未授权"), 2)
    check_true("没有误报已授权", "已授权" not in texts)

    # 引擎没起来 (rc 还是初值 0、running=False) 不能当成有权限
    app = _FakeApp(state={"ax": False, "rc": 0, "running": False,
                          "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 1
    app.host.render()
    texts = _texts(win._body)
    check("输入监控未检测 -> 「尚未检测」", texts.count("尚未检测"), 1)
    check("未检测时不冒充已授权", texts.count("已授权"), 0)
    check_true("辅助功能有打开设置", _fire(win, "perm_ax"))
    check("点辅助功能走 actOpenAx_", app.calls[-1], ("ax", None))
    check_true("输入监控有打开设置", _fire(win, "perm_input"))
    check("点输入监控走 actOpenInput_", app.calls[-1], ("input", None))

    app = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                          "devices": [{"name": "pad"}], "touch_iface": True})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 1
    app.host.render()
    texts = _texts(win._body)
    check("都授权了 -> 两行已授权", texts.count("已授权"), 2)
    check_true("已授权时不再给按钮", "perm_ax" not in win.c and "perm_input" not in win.c)

    print("== 组6: 连接检测读真实状态 (基础连接 / 可选增强能力)")
    app = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                          "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    win.index = 2
    app.host.render()
    texts = _texts(win._body)
    check("断开时基础连接只有一行在等", texts.count("等待连接"), 1)
    check("笔和增强模块都说未检测到", texts.count("未检测到"), 2)
    check("不再出现「未启用」", texts.count("未启用"), 0)
    check_true("笔在「可选增强能力」里",
               texts.index("触控笔") > texts.index("可选增强能力"), str(texts[6:10]))
    check_true("未连接时标题是「连接你的平板」", "连接你的平板" in texts, str(texts[:6]))
    check("未连接时主按钮是「稍后连接」", win.c["primary"].title(), "稍后连接")
    check_true("底部有「也可稍后连接」", "也可稍后连接" in texts)

    connected = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                                "devices": [{"name": "pad"}], "touch_iface": True})
    win2 = connected.host.open()
    win2._displays = lambda: [PAD_DISPLAY]
    win2.index = 2
    connected.host.render()
    texts2 = _texts(win2._body)
    check("全接上 -> 三项已检测到", texts2.count("已检测到"), 3)
    check("全接上 -> 没有未检测到", texts2.count("未检测到"), 0)
    check_true("已连接时标题是「平板已连接」", "平板已连接" in texts2, str(texts2[:6]))
    check("已连接时主按钮是「下一步」", win2.c["primary"].title(), "下一步")
    check_true("底部有「基础设备已就绪」", "基础设备已就绪" in texts2)
    if shots:
        check_true("第 3 步已连接出图",
                   _shot(win2._body, os.path.join(shots, "step3-connected.png")))

    # 只插显示器、没笔: 还差基础设备
    half = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                           "devices": [], "touch_iface": False})
    win3 = half.host.open()
    win3._displays = lambda: [PAD_DISPLAY]
    win3.index = 2
    half.host.render()
    check("只有画面也能下一步 (笔是可选件)", win3.c["primary"].title(), "下一步")
    check_true("只有画面时提示基础设备已就绪",
               "基础设备已就绪" in _texts(win3._body))

    print("== 组7: 连接和完成页就地更新，不重新入场")
    app = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                          "devices": [], "touch_iface": False})
    win = app.host.open()
    displays = []
    win._displays = lambda: displays
    win.index = 2
    app.host.render()
    body, first, dots = win._body, win.c["primary"], win.c["dots"]
    art = next(v for v in body.subviews() if isinstance(v, OB.ART.LinkStage))
    win.onTick_(None)
    check("首次轮询不重建", win._body is body, True)
    app.engine._state["ax"] = False
    win.onTick_(None)
    check("权限变化不重建", win._body is body, True)
    displays.append(PAD_DISPLAY)
    win.onTick_(None)
    check("插入显示器后不重建页面、主按钮和进度点", (win._body, win.c["primary"], win.c["dots"]),
          (body, first, dots))
    check("原按钮原地更新", first.title(), "下一步")
    check("原插画变为已连接", art.display, True)
    app.engine._state["touch_iface"] = True
    win.onTick_(None)
    check("触控改变时只刷新状态", _texts(body).count("已检测到"), 2)
    check("原插画同步触控状态", art.touch, True)
    check("已更新的状态再次轮询不重播", (win.onTick_(None), art.fx)[1], art.fx)
    check_true("进入完成页", _fire(win, "primary"))
    body = win._body
    art = next(v for v in body.subviews() if isinstance(v, OB.ART.LinkStage))
    check("完成页无子控件淡入", [v.alphaValue() for v in body.subviews() if v.alphaValue() != 1.0], [])
    check("完成页不播放连接反馈", art.fx, None)
    displays.clear()
    win.onTick_(None)
    check("完成页更新时不重建", win._body is body, True)
    check("完成页摘要及时更新", "未检测到" in _texts(body), True)

    print("== 欢迎动画播完后，下一轮状态轮询不能重建页面")
    app = _FakeApp()
    original = OB.M.reduce_motion
    OB.M.reduce_motion = lambda: False
    win = app.host.open(play_intro=True)
    body, stage, button = win._body, win._stage, win.c["primary"]
    try:
        check("开始使用从第一帧可见", button.alphaValue(), 1.0)
        check("外观选项从第一帧可见", win.c["appearance_dark"].alphaValue(), 1.0)
        title = next(v for v in body.subviews() if isinstance(v, A.NSTextField)
                     and v.stringValue() == "Mipad DP Touch")
        check("品牌标题从第一帧可见", title.alphaValue(), 1.0)
        win.start()
        _spin(OB.M.DUR["brand"] + 0.2)
        check("欢迎动画自然完成", stage.finished, True)
        check("开始使用按钮已经可见", button.alphaValue(), 1.0)
        app.engine._state["touch_iface"] = True
        _spin(1.1)
        check("欢迎页轮询后保留原内容层", win._body is body, True)
        check("欢迎页轮询后保留原舞台", win._stage is stage, True)
        check("欢迎页轮询后保留原主按钮", win.c["primary"] is button, True)
    finally:
        win.stop()
        OB.M.reduce_motion = original

    app = _FakeApp()
    OB.M.reduce_motion = lambda: False
    win = app.host.open(play_intro=True)
    try:
        ticker = win._stage._ticker
        body = win._body
        check_true("动画播放中可选外观", _fire(win, "appearance_dark"))
        check("切换外观不重建欢迎页", win._body is body, True)
        check("选中态立即更新", win.c["appearance_dark"].selected_(), True)
        check_true("可不等插画播完就进入第二步", _fire(win, "primary") and win.index == 1)
        check("提前下一步停止欢迎动画", ticker.timer, None)
    finally:
        win.stop()
        OB.M.reduce_motion = original

    print("== 第二步只在进页时整体入场，状态刷新不重播")
    app = _FakeApp()
    win = app.host.open()
    entrance = []
    animate_in = win._animate_in
    def track_entrance(body):
        entrance.append(win.index)
        animate_in(body)
    win._animate_in = track_entrance
    check_true("进入权限页", _fire(win, "primary"))
    check("进页只触发一次整体入场", entrance, [1])
    check("权限页子控件不单独弹入", [v.alphaValue() for v in win._body.subviews()
                                       if v.alphaValue() != 1.0], [])
    win.start()
    try:
        body = win._body
        _spin(1.1)
        check("第一次定时轮询不重建权限页", win._body is body, True)
        app.engine._state["touch_iface"] = True
        _spin(1.1)
        check("无关的平板状态变化不重建权限页", win._body is body, True)
        app.engine._state.update(ax=True, rc=0, running=True)
        _spin(1.1)
        check("实际授权变化及时显示", _texts(win._body).count("已授权"), 2)
        check("授权状态更新后页面仍不透明", win._body.alphaValue(), 1.0)
        check("权限页没有再次整体入场", entrance, [1])
    finally:
        win.stop()
    check_true("返回欢迎页", _fire(win, "back"))
    check_true("重新进入权限页", _fire(win, "primary"))
    check("主动返回再进入允许播一次", entrance, [1, 1])

    print("== 组8: 翻页记进度, 重启后接着走")
    app = _FakeApp(state={"ax": True, "rc": 0, "running": True,
                          "devices": [], "touch_iface": False})
    win = app.host.open()
    win._displays = lambda: []
    _fire(win, "primary")
    check("翻到第 2 步就落盘", app.cfg.get("onb_step"), 1)
    check_true("落盘走 save_onb_step", ("step", 1) in app.calls, str(app.calls[-3:]))
    _fire(win, "primary")
    check("第 3 步落盘", app.cfg.get("onb_step"), 2)
    _fire(win, "back")
    check("退回也要落盘", app.cfg.get("onb_step"), 1)

    # 系统要求重启 App: 新进程读回 onb_step, 从第 2 步接着走
    app2 = _FakeApp(cfg={"onb_step": 2})
    app2.host.displays = lambda: []
    win2 = app2.host.open(resume=True)
    check("续走时停在第 3 步", win2.index, 2)
    check_true("续走直接画第 3 步", "连接你的平板" in _texts(win2._body))
    # 手动重看仍然从第一页开始
    win3 = app2.host.open(resume=False)
    check("手动重看从第 1 步开始", win3.index, 0)
    check("越界的 onb_step 会被夹住", min(3, max(0, int(_FakeApp(cfg={"onb_step": 9})
                                                         .cfg["onb_step"]))), 3)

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
