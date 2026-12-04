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
import os

import objc

import AppKit as A
from Foundation import NSMakeRect

import dptouch_art as ART
import dptouch_edid as ED
import dptouch_motion as M
import dptouch_window as UI

STEPS = 4
APPEARANCES = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))
CHECKS = (
    ("display", "外接显示器", "DP-in 视频连接"),
)
# 笔和手指触控都是「有就用、没有也能干活」: 用户可以不买笔, 也可以不装增强模块,
# 所以不放进「基础连接」, 免得没笔的人以为自己卡在这一步。
PEN_ROW = ("pen", "触控笔", "定位、点击与书写")
TOUCH_ROW = ("touch", "手指多点触控", "需平板 Root 并启用增强模块")
ICONS = {"display": "display", "pen": "pen", "touch": "touch"}
ROW_H = 56.0
CONTENT_MAX = 760.0        # 内容最大宽度（窗口更宽时居中留白）


def _centered(label):
    label.setAlignment_(1)                # NSTextAlignmentCenter
    return label


def _reduce_motion():
    """系统「减弱动态效果」（统一走动效系统，别各处自己读）。"""
    return M.reduce_motion()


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


def _card(rect):
    """设置组卡片: 圆角 + 描边 + 内容底 (整组行共用一张卡, 不再一行一条横线)。"""
    v = A.NSView.alloc().initWithFrame_(rect)
    v.setWantsLayer_(True)
    v.layer().setCornerRadius_(10.0)
    v.layer().setBackgroundColor_(UI._card_bg().CGColor())
    v.layer().setBorderWidth_(1.0)
    v.layer().setBorderColor_(_card_line().CGColor())
    return v


def _symbol(name, rect, color=None):
    """行图标；名字不认识就返回 None（调用方跳过）。"""
    try:
        g = ART.Glyph.alloc().initWithName_color_(name, color)
    except Exception:
        return None
    g.setFrame_(rect)
    return g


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
        self._connection_snapshot = None
        self._link_art = None
        self._connection_rows = {}
        self._perm_snapshot = None
        self._rendered_index = None
        self._intro_played = False
        self._stage = None
        self._dir = 1
        self._w, self._h = 980.0, 700.0
        self._cw, self._ox = CONTENT_MAX, 110.0
        return self

    # ---------------- 渲染入口 ----------------

    @objc.python_method
    def render(self, host, w, h):
        """把当前步骤画进 host（整个窗口内容区），并做一次入场动效。"""
        old = getattr(self, "_stage", None)
        if old is not None:
            try:
                old.stop()
            except Exception:
                pass
            self._stage = None
        self._host, self._w, self._h = host, float(w), float(h)
        self._cw = min(CONTENT_MAX, self._w - 48.0)
        self._ox = (self._w - self._cw) / 2.0
        # 窗口比内容高时把整块往下压一点，免得全挤在上半屏
        self._top = max(0.0, (self._h - 560.0) * 0.55)
        self.c = {}
        self._connection_rows = {}
        if self._link_art is not None:
            self._link_art.stop()
            self._link_art = None
        body = A.NSView.alloc().initWithFrame_(NSMakeRect(0, 0, self._w, self._h))
        body.setIdentifier_("onboarding-body")
        host.addSubview_(body)
        self._body = body
        getattr(self, "_step_%d" % (self.index + 1))(body)
        self._footer(body)
        if self.index >= 2:
            self._update_connection(self._conn_state(), animate=False, initial=True)
        if (os.environ.get("DPTOUCH_ONB_T") is None and self.index != 0
                and self.index != self._rendered_index):
            self._animate_in(body)
        self._rendered_index = self.index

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
        self.c["dots"] = dots
        back = UI._button("上一步", self._rb(0, 24, 96, 32), self, "onBack:")
        back.setEnabled_(self.index > 0)
        back.setAlphaValue_(1.0 if self.index > 0 else 0.55)
        back.setHidden_(self.index == 0)       # 第一页没有上一步, 别留一个灰按钮
        v.addSubview_(back)
        self.c["back"] = back
        title = "开始使用" if self.index == 0 else ("完成" if self.index == STEPS - 1 else "下一步")
        if self.index == 2:
            hint = UI._label("", self._rb(cw - 132 - 12 - 204, 31, 204, 18),
                             size=11, dim=True, right=True)
            v.addSubview_(hint)
            self.c["connection_footer"] = hint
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
        heading = _centered(UI._label(title, self._r(0, top, self._cw, 34), size=26, bold=True))
        v.addSubview_(heading)
        self.c["heading"] = heading
        top += 38
        if second:
            v.addSubview_(_centered(UI._label(second, self._r(0, top, self._cw, 24),
                                              size=17, bold=True)))
            top += 28
        if third:
            v.addSubview_(_centered(UI._label(third, self._r(0, top, self._cw, 18),
                                              size=12, dim=True)))
            top += 24
        if subtitle is not None:
            detail = _centered(UI._label(subtitle, self._r(0, top, self._cw, 18), size=12, dim=True))
            v.addSubview_(detail)
            self.c["subtitle"] = detail
            top += 24
        return top + 20

    @objc.python_method
    def _row(self, v, y, title, why, status, ok, color=None, check=False,
             check_animate=True):
        """一行状态，返回下一行 y。"""
        cw = self._cw
        t = UI._label(title, self._r(26, y + 4, 320, 18), size=13, bold=True)
        v.addSubview_(t)
        w = UI._label(why, self._r(26, y + 24, cw - 268 - 26 - 12, 16), size=11, dim=True)
        v.addSubview_(w)
        if check:
            cm = ART.CheckMark.alloc().initWithFrame_(self._r(cw - 40, y + 11, 20, 20))
            cm.setOn_animate_(True, check_animate)
            v.addSubview_(cm)

            sx = cw - 40 - 8 - 90
        else:
            sx = cw - 268
        st = UI._label(status, self._r(sx, y + 14, 90 if check else 168, 18), size=11,
                       right=True,
                       color=(color or (UI._color("systemGreenColor") if ok
                                        else UI._color("secondaryLabelColor"))))
        v.addSubview_(st)
        sep = _sep(self._r(0, y + 46, cw, 1))
        v.addSubview_(sep)
        return y + 52

    @objc.python_method
    def _card_row(self, card, i, n, key, title, why, on_text, off_text):
        """卡片里的一行: 图标 + 标题/说明 + 右侧状态 (卡内坐标, 从下往上)。"""
        cw = card.frame().size.width
        y0 = card.frame().size.height - 8 - (i + 1) * ROW_H
        if key in ICONS:
            iv = _symbol(ICONS[key], NSMakeRect(16, y0 + 19, 18, 18), UI._color("labelColor"))
            if iv is not None:
                card.addSubview_(iv)
        card.addSubview_(UI._label(title, NSMakeRect(46, y0 + 29, cw - 260, 18),
                                   size=13, bold=True))
        card.addSubview_(UI._label(why, NSMakeRect(46, y0 + 9, cw - 260, 16),
                                   size=11, dim=True))
        right = cw - 18
        status = UI._label("", NSMakeRect(right - 84, y0 + 19, 84, 18), size=11, right=True)
        card.addSubview_(status)
        glyph = _symbol("wait", NSMakeRect(right - 84 - 6 - 14, y0 + 20, 14, 14))
        if glyph is not None:
            card.addSubview_(glyph)
        self._connection_rows[key] = (status, glyph, on_text, off_text)
        if i < n - 1:
            card.addSubview_(_sep(NSMakeRect(16, y0, cw - 32, 1)))

    # ---------------- 第 1 步 ----------------

    @objc.python_method
    def _step_1(self, v):
        """欢迎页: 品牌动画「连接 → 触摸 → 书写 → 收束成 logo」，动画结束后是稳定版式。"""
        stage = ART.BrandStage.alloc().initWithFrame_(
            NSMakeRect(0, 0, ART.BrandStage.W, ART.BrandStage.H))
        fixed = os.environ.get("DPTOUCH_ONB_T")
        play = not self._intro_played and fixed is None
        self._intro_played = True
        if fixed is not None:
            try:
                stage.setFixedTime_(float(fixed))
            except Exception:
                stage.setFixedTime_(M.DUR["brand"] * 1000.0)
        elif play:
            stage.start()
        else:
            stage.setFixedTime_(M.DUR["brand"] * 1000.0)
        top = 26.0
        stage.setFrame_(self._r((self._cw - ART.BrandStage.W) / 2.0, top,
                                ART.BrandStage.W, ART.BrandStage.H))
        v.addSubview_(stage)
        self._stage = stage

        y = top + ART.BrandStage.H + 2
        kicker = _centered(UI._label("欢迎使用", self._r(0, y, self._cw, 20),
                                     size=13, dim=True))
        v.addSubview_(kicker)
        y += 22
        name = _centered(UI._label("Mipad DP Touch", self._r(0, y, self._cw, 36),
                                   size=26, bold=True))
        v.addSubview_(name)
        y += 38
        tag = _centered(UI._label("让你的平板，成为 Mac 的触控延伸。",
                                  self._r(0, y, self._cw, 18), size=12, dim=True))
        v.addSubview_(tag)
        y += 30

        cw, gap = 150.0, 16.0
        x0 = max(0.0, (self._cw - (cw * 3 + gap * 2)) / 2.0)
        sec = UI._label("选择外观", self._r(x0, y, 200, 16), size=11, bold=True,
                        color=UI._color("secondaryLabelColor"))
        v.addSubview_(sec)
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
        """权限页整页入场一次，状态刷新只为新授权画勾。"""
        previous = self._perm_snapshot if self._rendered_index == 1 else None
        self._perm_snapshot = ax, input_ok = self._perm_state()
        y = self._head(v, "授予系统权限", "仅申请实现触控输入所需的系统权限。", top=88)
        steps = UI.perm_steps(ax, input_ok)
        for i, step in enumerate(steps):
            color = (UI._color("systemGreenColor") if step["ok"]
                     else (UI._color("secondaryLabelColor") if not step["known"]
                           else UI._color("systemOrangeColor")))
            animate = step["ok"] and previous is not None and not previous[i]
            y = self._row(v, y, step["title"], step["why"], step["label"],
                          ok=step["ok"], color=color, check=step["ok"],
                          check_animate=animate)
            if not step["ok"]:
                btn = UI._button("打开设置", self._r(self._cw - 92, y - 52 + 9, 92, 28),
                                 self, "onOpenPerm:", small=True)
                btn.setRepresentedObject_(step["key"])
                v.addSubview_(btn)
                self.c["perm_" + step["key"]] = btn
        hint = _centered(UI._label("可在日后的设置中补充授权。",
                                   self._r(0, y + 14, self._cw, 16), size=11, dim=True))
        v.addSubview_(hint)

    @objc.python_method
    def _perm_state(self):
        """(辅助功能, 输入监控) —— True 已授权 / False 明确没有 / None 还没检测到。

        引擎没跑起来时 rc 还是初值 0, 直接 `rc == 0` 会把「没检测」当成「已授权」;
        运行中 rc 才有意义 (running 为假且 rc 非 0 = HID 打不开, 缺输入监控)。
        """
        try:
            st = self.app.engine.status() or {}
        except Exception:
            st = {}
        ax = st.get("ax")
        ax_ok = None if ax is None else bool(ax)
        try:
            rc = int(st.get("rc"))
        except (TypeError, ValueError):
            rc = None
        if rc is None:
            input_ok = None
        elif st.get("running"):
            input_ok = rc == 0
        elif rc != 0:
            input_ok = False
        else:
            input_ok = None               # 已暂停/还没启动: 不猜
        return ax_ok, input_ok

    # ---------------- 第 3 步 ----------------

    @objc.python_method
    def _step_3(self, v):
        self._link_art = ART.LinkStage.alloc().initWithFrame_(
            NSMakeRect(0, 0, ART.LinkStage.W, ART.LinkStage.H))
        y = self._head(v, "", "", top=42, art=self._link_art)
        y += 2
        v.addSubview_(UI._label("基础连接", self._r(0, y, 260, 16), size=11, bold=True,
                                color=UI._color("secondaryLabelColor")))
        y += 21
        card = _card(self._r(0, y, self._cw, 8 + ROW_H * len(CHECKS)))
        v.addSubview_(card)
        for i, (key, name, why) in enumerate(CHECKS):
            self._card_row(card, i, len(CHECKS), key, name, why, "已检测到", "等待连接")
        y += card.frame().size.height + 16

        v.addSubview_(UI._label("可选增强能力", self._r(0, y, 260, 16), size=11, bold=True,
                                color=UI._color("secondaryLabelColor")))
        y += 21
        card2 = _card(self._r(0, y, self._cw, 8 + ROW_H * 2 + 24))
        v.addSubview_(card2)
        for i, (key, name, why) in enumerate((PEN_ROW, TOUCH_ROW)):
            self._card_row(card2, i, 2, key, name, why, "已检测到", "未检测到")
        hint = UI._label("", NSMakeRect(16, 8, self._cw - 32, 16), size=11, dim=True)
        card2.addSubview_(hint)
        self.c["connection_hint"] = hint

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
        """完成页：延续设备插画 + 真实能力摘要；没插平板也允许正常完成。"""
        self._link_art = ART.LinkStage.alloc().initWithFrame_(
            NSMakeRect(0, 0, ART.LinkStage.W, ART.LinkStage.H))
        y = self._head(v, "引导已完成", "", top=44, art=self._link_art)
        y += 4
        rows = (*CHECKS, PEN_ROW, TOUCH_ROW)
        card = _card(self._r(0, y, self._cw, 8 + ROW_H * len(rows)))
        v.addSubview_(card)
        for i, (key, name, why) in enumerate(rows):
            self._card_row(card, i, len(rows), key, name, why, "已就绪", "未检测到")
        y += card.frame().size.height + 14

        tail = _centered(UI._label("", self._r(0, y, self._cw, 16), size=11, dim=True))
        v.addSubview_(tail)
        self.c["connection_hint"] = tail

    @objc.python_method
    def _update_connection(self, states, animate, initial=False):
        previous = {} if initial else self._connection_snapshot or {}
        self._connection_snapshot = states
        art = self._link_art
        if art is not None:
            art.set_state(states["display"], states["pen"], states["touch"], animate=animate)
        for key, (label, glyph, on_text, off_text) in self._connection_rows.items():
            on = states[key]
            if previous.get(key) == on:
                continue
            color = UI._color("systemGreenColor" if on else "secondaryLabelColor")
            label.setStringValue_(on_text if on else off_text)
            label.setTextColor_(color)
            if glyph is not None:
                glyph.name, glyph.color = ("check" if on else "wait"), color
                glyph.setNeedsDisplay_(True)
        ready = states["display"]
        if self.index == 2:
            if previous.get("display") != ready:
                self.c["heading"].setStringValue_("平板已连接" if ready else "连接你的平板")
                self.c["subtitle"].setStringValue_(
                    "已检测到小米平板，查看当前可用的输入能力。" if ready else
                    "通过支持视频传输的 USB-C 数据线连接，并开启 DP-in。")
                self.c["primary"].setTitle_("下一步" if ready else "稍后连接")
                self.c["connection_footer"].setStringValue_("基础设备已就绪" if ready else "也可稍后连接")
            if previous.get("touch") != states["touch"]:
                self.c["connection_hint"].setStringValue_(
                    "" if states["touch"] else "不影响基础笔功能，可在日后按需启用。")
        elif previous.get("display") != ready:
            self.c["subtitle"].setStringValue_("一切就绪，可以开始使用了。" if ready else
                                         "还没连接平板也没关系，随时可以在设备概览里连接。")
            self.c["connection_hint"].setStringValue_(
                "笔和手指触控都是可选能力，缺一项不影响基础书写。" if ready else
                "接上平板后，显示器与触控笔会自动变绿；手指触控还需要平板端模块。")

    # ---------------- 动作 ----------------

    def onNext_(self, sender):
        if self.index >= STEPS - 1:
            self._finish()
            return
        self.index += 1
        self._dir = 1
        self._save_step()
        self._rehost()

    def onBack_(self, sender):
        if self.index > 0:
            self.index -= 1
            self._dir = -1
            self._save_step()
            self._rehost()

    @objc.python_method
    def _save_step(self):
        """把停在第一步记进配置: 授权后系统要求重启 App 时能接着走。"""
        try:
            self.app.save_onb_step(self.index)
        except Exception:
            pass

    def onAppearance_(self, sender):
        mode = str(sender.representedObject() or "system")
        try:
            self.app.set_appearance_mode(mode)
        except Exception:
            pass
        stage = self._stage
        if stage is not None and self.intro_busy():
            for key, _ in APPEARANCES:
                card = self.c["appearance_" + key]
                card.layer().setBackgroundColor_(UI._card_bg().CGColor())
                card.setSelected_(key == self.app.cfg.get("appearance"))
            stage.setNeedsDisplay_(True)
            return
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
        if self.index == 0:
            return       # 欢迎页不显示设备/权限状态，轮询不得触发二次入场
        if self.index == 1:
            if self._perm_state() != self._perm_snapshot:
                self._rehost(animate=False)
            return       # 权限页不消费设备状态
        states = self._conn_state()
        if self._link_art is not None and states != self._connection_snapshot:
            self._update_connection(states, animate=self.index == 2)

    @objc.python_method
    def _rehost(self, animate=True):
        """让宿主窗口重建这一层（整窗重排由 SettingsWindow 负责）。"""
        try:
            self.app.win.rehost_onboarding(animate=animate)
        except Exception:
            pass

    @objc.python_method
    def _finish(self):
        """完成后当帧交回主界面，不把整个窗口淡出到空白。"""
        try:
            self.app._apply(onboarded=True)
            self.app.save_onb_step(0)
        except Exception:
            pass
        self.app.win.close_onboarding()

    # ---------------- 定时器 ----------------

    @objc.python_method
    def start(self):
        if self._timer is not None:
            return
        self._timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "onTick:", None, True)

    @objc.python_method
    def intro_busy(self):
        """品牌动画正在播: 这段时间任何重排都会把动画打断，宿主应先跳过。"""
        st = getattr(self, "_stage", None)
        return bool(self.index == 0 and st is not None and st._ticker is not None and not st.finished
                    and not M.reduce_motion())

    @objc.python_method
    def stop(self):
        if self._link_art is not None:
            self._link_art.stop()
        stage = getattr(self, "_stage", None)
        if stage is not None:
            try:
                stage.stop()
            except Exception:
                pass
        if self._timer is not None:
            try:
                self._timer.invalidate()
            except Exception:
                pass
            self._timer = None
