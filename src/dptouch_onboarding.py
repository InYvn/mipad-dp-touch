#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动引导：四步向导（欢迎 / 权限 / 连接 / 完成），**铺满整个应用窗口**。

设计参考成熟的 macOS 首次运行流程：一页只讲一件事、底部圆点是进度、
右下角一个主操作、左下角一个文字返回。配色沿用本 App 自己的 token。

它是主窗口里的一层覆盖视图，不是独立窗口：进入引导时整个窗口
（侧栏 + 内容区）都被引导页占满，退出后原样回到设置界面。

用法（App 内）::

    win.open_onboarding()          # SettingsWindow 上挂覆盖层
    win.close_onboarding()         # 退出引导, 回到设置

它不持有业务状态：权限、设备、外观都读传入的 app 现值，
所以从「运行与诊断」重看时，看到的就是当前真实状态。
"""
import objc

import AppKit as A
from Foundation import NSMakeRect

import dptouch_edid as ED
import dptouch_window as UI

STEPS = 4
APPEARANCES = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))
CHECKS = (
    ("display", "外接显示器检测", "Mac 已把平板识别为一块屏幕"),
    ("pen", "触控笔设备检测", "收到平板的笔 HID 接口"),
    ("touch", "手指触控能力检测", "识别到原生多点触控接口"),
)
CONTENT_MAX = 760.0        # 内容最大宽度（窗口更宽时居中留白）


def _centered(label):
    label.setAlignment_(1)                # NSTextAlignmentCenter
    return label


def _reduce_motion():
    try:
        return bool(A.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
    except Exception:
        return False


def _card_line():
    """卡片描边：比系统的 14% 线色再深一点，浅色下才看得见边界。"""
    import AppKit as _A
    dark = UI._is_dark()
    return _A.NSColor.colorWithCalibratedWhite_alpha_(1.0 if dark else 0.0, 0.30)


def _sep(rect):
    """行分隔线：用 14% 的线色画，浅色下也看得见（系统 separator 太淡）。"""
    v = A.NSView.alloc().initWithFrame_(rect)
    v.setWantsLayer_(True)
    v.layer().setBackgroundColor_(A.NSColor.colorWithCalibratedWhite_alpha_(
        1.0 if UI._is_dark() else 0.0, 0.18).CGColor())
    v.setIdentifier_("line")                 # 布局自检跳过装饰件
    return v


# ---------------------------------------------------------------- 自绘小件

class _Hero(A.NSView):
    """欢迎页插图：显示器 + 平板 + 一支斜放在平板上写字的笔。"""

    def drawRect_(self, dirty):
        import math
        b = self.bounds()
        w, h = b.size.width, b.size.height
        UI.brand_color(0.26).setFill()
        screen = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(w * 0.02, h * 0.40, w * 0.48, h * 0.40), 7, 7)
        screen.fill()
        UI.brand_color(0.78).setStroke()
        screen.setLineWidth_(1.6)
        screen.stroke()
        stand = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(w * 0.21, h * 0.31, w * 0.10, h * 0.09), 2, 2)
        stand.fill()
        base = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(w * 0.14, h * 0.26, w * 0.24, h * 0.05), 2.5, 2.5)
        base.fill()
        # 平板用淡品牌底，浅色页面上不会像纯白那样"消失"
        tab = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(w * 0.46, h * 0.16, w * 0.36, h * 0.52), 9, 9)
        UI.brand_color(0.16).setFill()
        tab.fill()
        UI.brand_color(0.95).setStroke()
        tab.setLineWidth_(2.2)
        tab.stroke()
        tip = (w * 0.56, h * 0.38)
        ang = math.radians(38.0)
        dx, dy = math.cos(ang), math.sin(ang)
        nx, ny = -dy, dx
        nib_len, body_len = w * 0.045, w * 0.20
        nib_w, body_w = w * 0.018, w * 0.034
        p_nib = (tip[0] + dx * nib_len, tip[1] + dy * nib_len)
        p_end = (p_nib[0] + dx * body_len, p_nib[1] + dy * body_len)
        body = A.NSBezierPath.bezierPath()
        body.moveToPoint_((p_nib[0] + nx * body_w / 2.0, p_nib[1] + ny * body_w / 2.0))
        body.lineToPoint_((p_end[0] + nx * body_w / 2.0, p_end[1] + ny * body_w / 2.0))
        body.lineToPoint_((p_end[0] - nx * body_w / 2.0, p_end[1] - ny * body_w / 2.0))
        body.lineToPoint_((p_nib[0] - nx * body_w / 2.0, p_nib[1] - ny * body_w / 2.0))
        body.closePath()
        UI._color("labelColor").setFill()
        body.fill()
        nib = A.NSBezierPath.bezierPath()
        nib.moveToPoint_((p_nib[0] + nx * body_w / 2.0, p_nib[1] + ny * body_w / 2.0))
        nib.lineToPoint_((p_nib[0] + nx * nib_w / 2.0, p_nib[1] + ny * nib_w / 2.0))
        nib.lineToPoint_(tip)
        nib.lineToPoint_((p_nib[0] - nx * nib_w / 2.0, p_nib[1] - ny * nib_w / 2.0))
        nib.lineToPoint_((p_nib[0] - nx * body_w / 2.0, p_nib[1] - ny * body_w / 2.0))
        nib.closePath()
        nib.fill()
        ring = A.NSBezierPath.bezierPath()
        r0 = (p_end[0] - dx * body_len * 0.18, p_end[1] - dy * body_len * 0.18)
        ring.moveToPoint_((r0[0] + nx * body_w / 2.0, r0[1] + ny * body_w / 2.0))
        ring.lineToPoint_((r0[0] - nx * body_w / 2.0, r0[1] - ny * body_w / 2.0))
        UI._card_bg().setStroke()
        ring.setLineWidth_(1.6)
        ring.stroke()
        ink = A.NSBezierPath.bezierPath()
        ink.moveToPoint_(tip)
        ink.curveToPoint_controlPoint1_controlPoint2_((w * 0.78, h * 0.22),
                                                      (w * 0.60, h * 0.24),
                                                      (w * 0.74, h * 0.30))
        UI.brand_color(1.0).setStroke()
        ink.setLineWidth_(2.6)
        ink.setLineCapStyle_(1)
        ink.stroke()

    @objc.python_method
    def content_box(self):
        return (0.0, 0.0, self.bounds().size.width, self.bounds().size.height)


class _LinkArt(A.NSView):
    """连接页插图：Mac ↔ 平板。"""

    def drawRect_(self, dirty):
        b = self.bounds()
        w, h = b.size.width, b.size.height
        for x, label in ((w * 0.04, "Mac"), (w * 0.60, "平板")):
            box = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(x, h * 0.20, w * 0.36, h * 0.58), 8, 8)
            UI.brand_color(0.22).setFill()
            box.fill()
            UI.brand_color(0.78).setStroke()
            box.setLineWidth_(2.0)
            box.stroke()
            attrs = {A.NSFontAttributeName: A.NSFont.systemFontOfSize_(13.0),
                     A.NSForegroundColorAttributeName: UI._color("labelColor")}
            text = A.NSAttributedString.alloc().initWithString_attributes_(label, attrs)
            size = text.size()
            text.drawAtPoint_((x + (w * 0.36 - size.width) / 2.0, h * 0.40))
        y = h * 0.49
        dash = A.NSBezierPath.bezierPath()
        dash.moveToPoint_((w * 0.40, y))
        dash.lineToPoint_((w * 0.60, y))
        dash.setLineDash_count_phase_([3.0, 3.0], 2, 0.0)
        UI.brand_color(0.62).setStroke()
        dash.setLineWidth_(1.5)
        dash.stroke()
        UI.brand_color(1.0).setFill()
        A.NSBezierPath.bezierPathWithOvalInRect_(
            NSMakeRect(w * 0.50 - 3.0, y - 3.0, 6.0, 6.0)).fill()

    @objc.python_method
    def content_box(self):
        return (0.0, 0.0, self.bounds().size.width, self.bounds().size.height)


class _MiniAppearance(A.NSView):
    """外观卡片里的迷你界面示意；每种都自带底色+描边，浅色也不会糊进卡片。"""

    def initWithMode_(self, mode):
        self = objc.super(_MiniAppearance, self).initWithFrame_(NSMakeRect(0, 0, 10, 10))
        if self is None:
            return None
        self.mode = mode
        return self

    def drawRect_(self, dirty):
        b = self.bounds()
        w, h = b.size.width, b.size.height
        half = w / 2.0
        if self.mode == "system":
            A.NSColor.colorWithCalibratedWhite_alpha_(0.17, 1.0).setFill()
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(0, 0, half + 1, h), 4, 4).fill()
            A.NSColor.colorWithCalibratedWhite_alpha_(0.97, 1.0).setFill()
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(half - 1, 0, half + 1, h), 4, 4).fill()
            bar = A.NSColor.colorWithCalibratedWhite_alpha_(0.34, 1.0)
            rows = A.NSColor.colorWithCalibratedWhite_alpha_(0.66, 1.0)
        else:
            dark = self.mode == "dark"
            bg = (A.NSColor.colorWithCalibratedWhite_alpha_(0.17, 1.0) if dark
                  else A.NSColor.colorWithCalibratedWhite_alpha_(0.90, 1.0))
            bg.setFill()
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(0, 0, w, h), 4, 4).fill()
            bar = A.NSColor.colorWithCalibratedWhite_alpha_(0.32 if dark else 0.74, 1.0)
            rows = A.NSColor.colorWithCalibratedWhite_alpha_(0.60 if dark else 0.80, 1.0)
        bar.setFill()
        A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(4, h * 0.18, w * 0.24, h * 0.64), 2, 2).fill()
        rows.setFill()
        for i in range(3):
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(w * 0.34, h * (0.20 + i * 0.22), w * 0.54, h * 0.10), 2, 2).fill()
        _card_line().setStroke()
        A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(0.5, 0.5, w - 1, h - 1), 4, 4).stroke()

    @objc.python_method
    def content_box(self):
        return (0.0, 0.0, self.bounds().size.width, self.bounds().size.height)


class _Dots(A.NSView):
    """底部进度点：当前页是胶囊，其余是圆点。"""

    def initWithCount_index_(self, count, index):
        self = objc.super(_Dots, self).initWithFrame_(NSMakeRect(0, 0, 10, 10))
        if self is None:
            return None
        self.count, self.index = int(count), int(index)
        return self

    def drawRect_(self, dirty):
        b = self.bounds()
        h = b.size.height
        gap, dot, pill = 14.0, 7.0, 20.0
        total = pill + (self.count - 1) * (dot + gap)
        x = (b.size.width - total) / 2.0
        for i in range(self.count):
            if i == self.index:
                UI.brand_color(1.0).setFill()
                A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    NSMakeRect(x, (h - dot) / 2.0, pill, dot), dot / 2.0, dot / 2.0).fill()
                x += pill + gap
            else:
                # 浅色下 tertiary 太淡：用 45% 的次级色
                UI._color("secondaryLabelColor").colorWithAlphaComponent_(0.55).setFill()
                A.NSBezierPath.bezierPathWithOvalInRect_(
                    NSMakeRect(x, (h - dot) / 2.0, dot, dot)).fill()
                x += dot + gap

    @objc.python_method
    def content_box(self):
        return (0.0, 0.0, self.bounds().size.width, self.bounds().size.height)


class _AppearanceCard(A.NSButton):
    """外观选择卡：上方迷你界面，下方名称，选中描品牌色边。"""

    def initWithFrame_mode_title_(self, rect, mode, title):
        self = objc.super(_AppearanceCard, self).initWithFrame_(rect)
        if self is None:
            return None
        self.mode = mode
        self._selected = False
        self.setBordered_(False)
        self.setTitle_("")
        self.setWantsLayer_(True)
        self.layer().setCornerRadius_(10.0)
        self.layer().setBackgroundColor_(UI._card_bg().CGColor())
        self.layer().setBorderWidth_(1.0)
        self.layer().setBorderColor_(_card_line().CGColor())
        mini = _MiniAppearance.alloc().initWithMode_(mode)
        mini.setFrame_(NSMakeRect(14, rect.size.height - 16 - 44,
                                  rect.size.width - 28, 44))
        self.addSubview_(mini)
        self.addSubview_(_centered(UI._label(title, NSMakeRect(0, 10, rect.size.width, 16),
                                             size=11)))
        return self

    @objc.python_method
    def selected_(self):
        return self._selected

    @objc.python_method
    def setSelected_(self, on):
        self._selected = bool(on)
        self.layer().setBorderWidth_(2.0 if on else 1.0)
        self.layer().setBorderColor_(
            (UI.brand_color(1.0) if on else _card_line()).CGColor())
        self.setNeedsDisplay_(True)


# ---------------------------------------------------------------- 向导（覆盖层）

class OnboardingOverlay(A.NSObject):
    """铺满主窗口内容区的四步向导。"""

    def initWithApp_(self, app):
        self = objc.super(OnboardingOverlay, self).init()
        if self is None:
            return None
        self.app = app
        self.index = 0
        self.c = {}
        self._host = None
        self._timer = None
        self._snapshot = None
        self._dir = 1
        self._w, self._h = 980.0, 700.0
        self._cw, self._ox = CONTENT_MAX, 110.0
        return self

    # ---------------- 渲染入口 ----------------

    @objc.python_method
    def render(self, host, w, h):
        """把当前步骤画进 host（整个窗口内容区），并做一次入场动效。"""
        self._host, self._w, self._h = host, float(w), float(h)
        self._cw = min(CONTENT_MAX, self._w - 48.0)
        self._ox = (self._w - self._cw) / 2.0
        # 窗口比内容高时把整块往下压一点，免得全挤在上半屏
        self._top = max(0.0, (self._h - 560.0) * 0.55)
        self.c = {}
        body = A.NSView.alloc().initWithFrame_(NSMakeRect(0, 0, self._w, self._h))
        body.setIdentifier_("onboarding-body")
        host.addSubview_(body)
        self._body = body
        getattr(self, "_step_%d" % (self.index + 1))(body)
        self._footer(body)
        self._animate_in(body)

    @objc.python_method
    def _animate_in(self, body):
        """换页动效：淡入 + 从侧向轻推（减少动态时直接出现）。"""
        if _reduce_motion():
            return
        try:
            from AppKit import NSAnimationContext
            from Quartz import CAMediaTimingFunction
            body.setWantsLayer_(True)
            body.setAlphaValue_(0.0)
            f = body.frame()
            dx = 26.0 if self._dir >= 0 else -26.0
            body.setFrameOrigin_((f.origin.x + dx, f.origin.y))
            NSAnimationContext.beginGrouping()
            ctx = NSAnimationContext.currentContext()
            ctx.setDuration_(0.24)
            try:
                ctx.setTimingFunction_(CAMediaTimingFunction.functionWithName_("easeOut"))
            except Exception:
                pass
            body.animator().setAlphaValue_(1.0)
            body.animator().setFrameOrigin_((f.origin.x, f.origin.y))
            NSAnimationContext.endGrouping()
        except Exception:
            try:
                body.setAlphaValue_(1.0)
            except Exception:
                pass

    # ---------------- 坐标 ----------------

    @objc.python_method
    def _r(self, x, y_top, w, h):
        return NSMakeRect(self._ox + x, self._h - (y_top + self._top) - h, w, h)

    @objc.python_method
    def _rb(self, x, from_bottom, w, h):
        return NSMakeRect(self._ox + x, from_bottom, w, h)

    # ---------------- 外壳 ----------------

    @objc.python_method
    def _footer(self, v):
        cw = self._cw
        dots = _Dots.alloc().initWithCount_index_(STEPS, self.index)
        dots.setFrame_(NSMakeRect(self._ox, 72, cw, 12))
        v.addSubview_(dots)
        back = UI._button("上一步", self._rb(0, 24, 96, 32), self, "onBack:")
        back.setEnabled_(self.index > 0)
        back.setAlphaValue_(1.0 if self.index > 0 else 0.55)
        v.addSubview_(back)
        self.c["back"] = back
        title = "开始使用" if self.index == 0 else ("完成" if self.index == STEPS - 1 else "下一步")
        primary = UI._button(title, self._rb(cw - 132, 24, 132, 32), self, "onNext:",
                             primary=True)
        primary.setKeyEquivalent_("\r")
        v.addSubview_(primary)
        self.c["primary"] = primary

    @objc.python_method
    def _head(self, v, title, subtitle, top, art=None, second=None, third=None):
        if art is not None:
            size = art.frame().size
            art.setFrame_(NSMakeRect(self._ox + (self._cw - size.width) / 2.0,
                                     self._h - top - size.height, size.width, size.height))
            v.addSubview_(art)
            top += size.height + 6
        v.addSubview_(_centered(UI._label(title, self._r(0, top, self._cw, 34),
                                          size=26, bold=True)))
        top += 38
        if second:
            v.addSubview_(_centered(UI._label(second, self._r(0, top, self._cw, 24),
                                              size=17, bold=True)))
            top += 28
        if third:
            v.addSubview_(_centered(UI._label(third, self._r(0, top, self._cw, 18),
                                              size=12, dim=True)))
            top += 24
        if subtitle:
            v.addSubview_(_centered(UI._label(subtitle, self._r(0, top, self._cw, 18),
                                              size=12, dim=True)))
            top += 24
        return top + 20

    @objc.python_method
    def _row(self, v, y, title, why, status, ok):
        cw = self._cw
        v.addSubview_(UI._label(title, self._r(26, y + 4, 320, 18), size=13, bold=True))
        v.addSubview_(UI._label(why, self._r(26, y + 24, cw - 268 - 26 - 12, 16),
                                size=11, dim=True))
        v.addSubview_(UI._label(status, self._r(cw - 268, y + 14, 168, 18), size=11,
                                right=True,
                                color=(UI._color("systemGreenColor") if ok
                                       else UI._color("secondaryLabelColor"))))
        v.addSubview_(_sep(self._r(0, y + 46, cw, 1)))
        return y + 52

    # ---------------- 第 1 步 ----------------

    @objc.python_method
    def _step_1(self, v):
        art = _Hero.alloc().initWithFrame_(NSMakeRect(0, 0, 220, 124))
        y = self._head(v, "欢迎使用", None, top=54, art=art,
                       second="Mipad DP Touch",
                       third="让你的平板，成为 Mac 的触控延伸。")
        y += 6
        cw, gap = 150.0, 16.0
        x0 = max(0.0, (self._cw - (cw * 3 + gap * 2)) / 2.0)
        v.addSubview_(UI._label("选择外观", self._r(x0, y, 200, 16), size=11, bold=True,
                                color=UI._color("secondaryLabelColor")))
        y += 22
        current = str(self.app.cfg.get("appearance") or "system")
        for i, (mode, title) in enumerate(APPEARANCES):
            card = _AppearanceCard.alloc().initWithFrame_mode_title_(
                self._r(x0 + i * (cw + gap), y, cw, 88), mode, title)
            card.setSelected_(mode == current)
            card.setTarget_(self)
            card.setAction_("onAppearance:")
            card.setRepresentedObject_(mode)
            v.addSubview_(card)
            self.c["appearance_" + mode] = card

    # ---------------- 第 2 步 ----------------

    @objc.python_method
    def _step_2(self, v):
        ax, input_ok = self._perm_state()
        y = self._head(v, "授予系统权限", "仅申请实现触控输入所需的系统权限。", top=88)
        for step in UI.perm_steps(ax, input_ok):
            y = self._row(v, y, step["title"], step["why"],
                          "已授权" if step["ok"] else "待授权", ok=step["ok"])
            if not step["ok"]:
                btn = UI._button("打开设置", self._r(self._cw - 92, y - 52 + 9, 92, 28),
                                 self, "onOpenPerm:", small=True)
                btn.setRepresentedObject_(step["key"])
                v.addSubview_(btn)
                self.c["perm_" + step["key"]] = btn
        v.addSubview_(_centered(UI._label("可在日后的设置中补充授权。",
                                          self._r(0, y + 14, self._cw, 16),
                                          size=11, dim=True)))

    @objc.python_method
    def _perm_state(self):
        try:
            st = self.app.engine.status()
        except Exception:
            st = {}
        return bool(st.get("ax")), int(st.get("rc") or 0) == 0

    # ---------------- 第 3 步 ----------------

    @objc.python_method
    def _step_3(self, v):
        art = _LinkArt.alloc().initWithFrame_(NSMakeRect(0, 0, 260, 96))
        y = self._head(v, "连接你的平板",
                       "用支持视频传输的 USB-C 数据线连接，并在平板上开启 DP-in。",
                       top=58, art=art)
        states = self._conn_state()
        for key, title, why in CHECKS:
            ok = bool(states.get(key))
            y = self._row(v, y, title, why, "已连接" if ok else "等待连接", ok=ok)
        v.addSubview_(_centered(UI._label("接入后这三项会自动变成「已连接」，不必手动刷新。",
                                          self._r(0, y + 8, self._cw, 16),
                                          size=11, dim=True)))

    @objc.python_method
    def _displays(self):
        """在线屏列表（测试可替换，生产读 Quartz）。"""
        return ED.default_displays()

    @objc.python_method
    def _conn_state(self):
        """(显示器, 笔, 触控) 三项真实状态 —— 读不到就当没有，不猜。"""
        out = {"display": False, "pen": False, "touch": False}
        try:
            for d in self._displays():
                if (int(d.get("vendor") or 0) == ED.TARGET_VENDOR
                        and int(d.get("model") or 0) == ED.TARGET_MODEL
                        and not d.get("builtin")):
                    out["display"] = True
                    break
        except Exception:
            pass
        try:
            st = self.app.engine.status()
        except Exception:
            st = {}
        out["pen"] = bool(st.get("devices"))
        out["touch"] = bool(st.get("touch_iface"))
        return out

    # ---------------- 第 4 步 ----------------

    @objc.python_method
    def _step_4(self, v):
        badge = A.NSView.alloc().initWithFrame_(
            NSMakeRect(self._ox + (self._cw - 64) / 2.0, self._h - 48 - 64, 64, 64))
        badge.setWantsLayer_(True)
        badge.layer().setBackgroundColor_(UI.brand_color(1.0).CGColor())
        badge.layer().setCornerRadius_(32.0)
        mark = _centered(UI._label("✓", NSMakeRect(0, 14, 64, 34), size=26, bold=True,
                                   color=A.NSColor.whiteColor()))
        badge.addSubview_(mark)
        v.addSubview_(badge)
        y = self._head(v, "引导已完成", "现在可以进入设备概览，检查连接与输入状态。", top=124)
        for text in ("基础笔交互与专业笔模式",
                     "显示管理与位置校正",
                     "探索手写画布等扩展插件"):
            v.addSubview_(UI._label("•", self._r(6, y, 16, 18), size=13, bold=True,
                                    color=UI.brand_color()))
            v.addSubview_(UI._label(text, self._r(26, y, self._cw - 26, 18), size=13))
            y += 26

    # ---------------- 动作 ----------------

    def onNext_(self, sender):
        if self.index >= STEPS - 1:
            self._finish()
            return
        self.index += 1
        self._dir = 1
        self._rehost()

    def onBack_(self, sender):
        if self.index > 0:
            self.index -= 1
            self._dir = -1
            self._rehost()

    def onAppearance_(self, sender):
        mode = str(sender.representedObject() or "system")
        try:
            self.app.set_appearance_mode(mode)
        except Exception:
            pass
        self._rehost(animate=False)

    def onOpenPerm_(self, sender):
        key = str(sender.representedObject() or "")
        try:
            if key == "ax":
                self.app.actOpenAx_(None)
            elif key == "input":
                self.app.actOpenInput_(None)
        except Exception:
            pass

    def onTick_(self, timer):
        snap = (self._perm_state(), self._conn_state())
        if snap != self._snapshot:
            self._snapshot = snap
            self._rehost(animate=False)

    @objc.python_method
    def _rehost(self, animate=True):
        """让宿主窗口重建这一层（整窗重排由 SettingsWindow 负责）。"""
        try:
            self.app.win.rehost_onboarding(animate=animate)
        except Exception:
            pass

    @objc.python_method
    def _finish(self):
        try:
            self.app._apply(onboarded=True)
        except Exception:
            pass
        try:
            self.app.win.close_onboarding()
        except Exception:
            pass

    # ---------------- 定时器 ----------------

    @objc.python_method
    def start(self):
        if self._timer is not None:
            return
        self._timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "onTick:", None, True)

    @objc.python_method
    def stop(self):
        if self._timer is not None:
            try:
                self._timer.invalidate()
            except Exception:
                pass
            self._timer = None
