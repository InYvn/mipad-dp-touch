#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动引导：四步向导（欢迎 / 权限 / 连接 / 完成），**铺满整个应用窗口**。

设计参考成熟的 macOS 首次运行流程：一页只讲一件事、顶部显示步骤、
右下角一个主操作、左下角一个文字返回。配色和设备图与工作台保持一致。

它是主窗口里的一层覆盖视图，不是独立窗口：进入引导时整个窗口
（侧栏 + 内容区）都被引导页占满，退出后原样回到设置界面。

用法（App 内）::

    win.open_onboarding()          # SettingsWindow 上挂覆盖层
    win.close_onboarding()         # 退出引导, 回到设置

它不持有业务状态：权限、设备、外观都读传入的 app 现值，
所以从「运行与诊断」重看时，看到的就是当前真实状态。
"""
import os
import time

import objc

import AppKit as A
from Foundation import NSMakeRect

import dptouch_art as ART
import dptouch_edid as ED
import dptouch_motion as M
import dptouch_window as UI
import dptouch_preferences as PR
import dptouch_settings_art as studio
import dptouch_workbench as WB

STEPS = 4
APPEARANCES = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))
CHECKS = (
    ("display", "外接显示器", "DP-in 视频连接"),
)
# 笔和手指触控都是「有就用、没有也能干活」: 用户可以不买笔, 也可以不装增强模块,
# 所以不放进「基础连接」, 免得没笔的人以为自己卡在这一步。
PEN_ROW = ("pen", "触控笔", "定位、点击与书写")
TOUCH_ROW = ("touch", "手指多点触控", "需平板 Root 并启用增强模块")
ROW_H = 56.0
CONTENT_MAX = 760.0        # 内容最大宽度（窗口更宽时居中留白）


def _centered(label):
    label.setAlignment_(1)                # NSTextAlignmentCenter
    return label


def _reduce_motion():
    """系统「减弱动态效果」（统一走动效系统，别各处自己读）。"""
    return M.reduce_motion()


def _card_line():
    return studio.border()


def _sep(rect):
    """Subtle inset separators between connection rows."""
    v = A.NSView.alloc().initWithFrame_(rect)
    v.setWantsLayer_(True)
    v.layer().setBackgroundColor_(A.NSColor.colorWithCalibratedWhite_alpha_(
        1.0 if UI._is_dark() else 0.0, 0.1).CGColor())
    v.setIdentifier_("line")                 # 布局自检跳过装饰件
    return v


# ---------------------------------------------------------------- 自绘小件

class _Dots(A.NSView):
    """The progress rail keeps all four step names visible."""
    titles = ("欢迎", "系统权限", "连接平板", "完成")

    def initWithCount_index_(self, count, index):
        self = objc.super(_Dots, self).initWithFrame_(A.NSZeroRect)
        if self is not None:
            self.count, self.index = count, index
        return self

    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        origin = (self.bounds().size.width-478)/2
        for i, title in enumerate(self.titles):
            x = origin+138*i
            if i < self.index:
                studio.check(x+10, 15, True, studio.rgb(0xE46247))
            else:
                current = i == self.index
                studio.dot(studio.rgb(0xE46247) if current else studio.border(), x+10, 15, 10)
                studio.text(str(i+1), x, 7.5, 20, 11,
                            studio.rgb(0xFFFFFF) if current else A.NSColor.secondaryLabelColor(),
                            True, True)
            studio.text(title, x+28, 6.5, 66, 12.5,
                        A.NSColor.labelColor() if i == self.index else A.NSColor.secondaryLabelColor(),
                        i == self.index)
            if i < self.count-1:
                studio.line(studio.border(), 1, (x+38+len(title)*12.5, 15), (x+126, 15))


class _ConnectedDevices(ART.LinkStage):
    """Retain the existing hot-plug animation lifecycle and reading of live inputs."""
    def content_box(self):
        w, h = self.bounds().size
        return (0.0, 0.0, w, h)

    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        panel = studio.box(.5, .5, w-1, h-1, 18)
        night = studio.dark()
        studio.gradient(panel, studio.rgb(0x242329 if night else 0xFCFBF9),
                        studio.rgb(0x362B2B if night else 0xF2E6DD), 70)
        studio.stroke(studio.border(), panel)
        width = min(w, h*3.2)
        frame = ((w-width)/2, (h-width/3.2)/2, width, width/3.2)
        family = WB.HOST.family()
        layers = WB._layers(family, self.display, self.touch, self.pen)
        art = [(name, WB._plate(name)) for name in layers]
        if any(image is None for _, image in art):
            studio.picture(WB._diagram(self.display, self.touch, self.pen, family), *frame)
            return
        fade = 1
        if self.fx:
            fade = M.ease_out_cubic(min(1, max(0, (time.monotonic()-self.fx[1])/.58)))
        for name, image in art:
            amount = .48+.52*fade if name.startswith("pad-") else fade if name.startswith("lead-") else 1
            studio.picture(image, *frame, amount)


def _card(rect):
    """设置组卡片: 圆角 + 描边 + 内容底 (整组行共用一张卡, 不再一行一条横线)。"""
    v = A.NSView.alloc().initWithFrame_(rect)
    v.setWantsLayer_(True)
    v.layer().setCornerRadius_(15.0)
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


class _AppearanceCard(PR._PreferenceChoice):
    """Share the keyboard-accessible radio cards with Settings → Appearance."""
    def initWithFrame_mode_title_(self, rect, mode, title):
        self = objc.super(_AppearanceCard, self).initWithFrame_(rect)
        if self is None:
            return None
        self.art = mode
        self.setButtonType_(A.NSButtonTypeRadio)
        self.setBordered_(False)
        self.setTitle_(title)
        self.setAccessibilityLabel_(title)
        self.setFocusRingType_(A.NSFocusRingTypeExterior)
        return self

    @objc.python_method
    def selected_(self):
        return bool(self.state())

    @objc.python_method
    def setSelected_(self, on):
        self.setState_(int(bool(on)))
        self.setNeedsDisplay_(True)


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
        self._top = max(0.0, (self._h-700)*.5)
        self.c = {}
        self._connection_rows = {}
        if self._link_art is not None:
            self._link_art.stop()
            self._link_art = None
        body = A.NSView.alloc().initWithFrame_(NSMakeRect(0, 0, self._w, self._h))
        body.setIdentifier_("onboarding-body")
        host.addSubview_(body)
        self._body = body
        body.addSubview_(UI._fill_view(body.bounds(), UI._page_bg(), ident="line"))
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
        dots.setFrame_(self._r(0, 21, cw, 30))
        dots.setAccessibilityElement_(True)
        dots.setAccessibilityRole_("AXStaticText")
        dots.setAccessibilityLabel_("第 %d 步，共 %d 步，%s" % (
            self.index+1, STEPS, _Dots.titles[self.index]))
        v.addSubview_(UI._hline_view(self._rb(0, 78, cw, 1)))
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
                             dark=True)
        primary.setKeyEquivalent_("\r")
        v.addSubview_(primary)
        self.c["primary"] = primary

    @objc.python_method
    def _connection_head(self, v, title, height):
        self.c["heading"] = _centered(UI._label(title, self._r(0, 73, self._cw, 36),
                                                  size=27, bold=True))
        self.c["subtitle"] = _centered(UI._label("", self._r(0, 114, self._cw, 20), size=13, dim=True))
        v.addSubview_(self.c["heading"])
        v.addSubview_(self.c["subtitle"])
        self._link_art = _ConnectedDevices.alloc().initWithFrame_(self._r(0, 151, self._cw, height))
        self._link_art.setAccessibilityElement_(False)
        v.addSubview_(self._link_art)
        return 151+height+16

    @objc.python_method
    def _card_row(self, card, i, n, key, title, why, on_text, off_text):
        """卡片里的一行: 图标 + 标题/说明 + 右侧状态 (卡内坐标, 从下往上)。"""
        cw = card.frame().size.width
        y0 = card.frame().size.height - 8 - (i + 1) * ROW_H
        symbol, color = {"pen": ("pencil.tip", "gestures"), "display": ("display", "display"),
                         "touch": ("hand.tap", "touch")}[key]
        studio.tile(card, NSMakeRect(16, y0+13, 32, 32), symbol, color, 18)
        card.addSubview_(UI._label(title, NSMakeRect(60, y0 + 29, cw - 260, 19),
                                   size=13, bold=True))
        card.addSubview_(UI._label(why, NSMakeRect(60, y0 + 9, cw - 260, 17),
                                   size=11, dim=True))
        right = cw - 18
        status = UI._label("", NSMakeRect(right - 84, y0 + 19, 84, 18), size=12, bold=True, right=True)
        card.addSubview_(status)
        glyph = _symbol("wait", NSMakeRect(right - 99, y0 + 20, 14, 14))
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
        top = 58.0
        stage.setFrame_(self._r((self._cw-ART.BrandStage.W)/2, top,
                                ART.BrandStage.W, ART.BrandStage.H))
        v.addSubview_(stage)
        self._stage = stage
        y = top+ART.BrandStage.H+1
        v.addSubview_(_centered(UI._label("欢迎使用", self._r(0, y, self._cw, 19),
                                          size=12.5, bold=True, color=studio.tint("brand"))))
        y += 22
        v.addSubview_(_centered(UI._label("Mipad DP Touch", self._r(0, y, self._cw, 39),
                                          size=30, bold=True)))
        v.addSubview_(_centered(UI._label("让你的平板，成为 Mac 的触控延伸。",
                                          self._r(0, y+45, self._cw, 21), size=14, dim=True)))
        cw, gap = 216.0, 14.0
        x0 = (self._cw-cw*3-gap*2)/2
        y += 95
        v.addSubview_(UI._label("选择应用外观", self._r(x0, y, 210, 19), size=12, bold=True, dim=True))
        v.addSubview_(UI._label("稍后可在「设置」中更改", self._r(self._cw-x0-260, y, 260, 19),
                                size=12, right=True, dim=True))
        y += 27
        current = str(self.app.cfg.get("appearance") or "system")
        for i, (mode, title) in enumerate(APPEARANCES):
            card = _AppearanceCard.alloc().initWithFrame_mode_title_(
                self._r(x0 + i * (cw + gap), y, cw, 138), mode, title)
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
        steps = UI.perm_steps(ax, input_ok)
        ready = all(s["ok"] for s in steps)
        width = self._cw
        v.addSubview_(_centered(UI._label("授予系统权限", self._r(0, 88, width, 36), size=27, bold=True)))
        v.addSubview_(_centered(UI._label("允许应用读取平板输入，在 Mac 上执行点击和拖移。",
                                          self._r(0, 132, width, 20), size=13, dim=True)))
        plate = studio.StatusPlate.alloc().initWithFrame_(self._r(0, 178, width, 132))
        plate.setIdentifier_("bg")
        plate.update("ready" if ready else "attention")
        v.addSubview_(plate)
        v.addSubview_(UI._label("权限已就绪" if ready else "在系统设置中开启权限",
                                self._r(25, 215, width-200, 29), size=20, bold=True))
        detail = ("已确认两项授权。下一步连接平板。" if ready else
                  "点按「打开设置」，在列表中找到 Mipad DP Touch 并打开开关。")
        v.addSubview_(UI._label(detail, self._r(25, 251, width-200, 21), size=13, dim=True))
        for i, step in enumerate(steps):
            y = 332+i*99
            card = _card(self._r(0, y, width, 86))
            card.setIdentifier_("bg")
            v.addSubview_(card)
            studio.tile(v, self._r(20, y+24, 38, 38), "hand.tap" if i else "accessibility",
                        "touch" if i else "display", 21)
            v.addSubview_(UI._label(step["title"], self._r(74, y+20, width-336, 21), size=15, bold=True))
            v.addSubview_(UI._label(step["why"], self._r(74, y+46, width-336, 20), size=12.5, dim=True))
            color = studio.tint("permissions" if step["ok"] else "appearance" if step["known"] else "general")
            sx = width-148 if step["ok"] else width-230
            v.addSubview_(UI._label(step["label"], self._r(sx, y+33, 91, 21),
                                    size=13, bold=True, right=True, color=color))
            if step["ok"]:
                mark = ART.CheckMark.alloc().initWithFrame_(self._r(width-44, y+32, 22, 22))
                mark.setOn_animate_(True, bool(previous is not None and not previous[i]))
                v.addSubview_(mark)
            else:
                btn = UI._button("打开设置", self._r(width-117, y+27, 98, 32), self, "onOpenPerm:")
                btn.setAccessibilityLabel_("打开"+step["title"]+"设置")
                btn.setRepresentedObject_(step["key"])
                v.addSubview_(btn)
                self.c["perm_"+step["key"]] = btn
        hint = ("如 macOS 提示重新启动应用，请按系统提示操作。" if ready else
                "也可以稍后在「设置」的「权限」页继续授权。")
        v.addSubview_(_centered(UI._label(hint, self._r(0, 544, width, 20), size=12, dim=True)))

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
        y = self._connection_head(v, "", 172)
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
        # Current engines report the pen interface separately from touch HID.
        out["pen"] = bool(st.get("pro_pen_ready", st.get("devices")))
        out["touch"] = bool(st.get("touch_iface"))
        return out

    # ---------------- 第 4 步 ----------------

    @objc.python_method
    def _step_4(self, v):
        """完成页：延续设备插画 + 真实能力摘要；没插平板也允许正常完成。"""
        y = self._connection_head(v, "引导已完成", 202)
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
            color = studio.tint("permissions") if on else UI._color("secondaryLabelColor")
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
                    "已识别触控接口。使用原生触控时，请在 macOS 中开启手指手势。" if states["touch"] else
                    "需要手指触控时，再启用平板端模块。")
        elif previous.get("display") != ready:
            self.c["subtitle"].setStringValue_("平板画面已连接，可在设备工作台查看各项输入状态。" if ready else
                                         "稍后连接平板，设备工作台会自动更新。")
            self.c["connection_hint"].setStringValue_(
                "可以在「设置」中调整触控方式、笔的手势和屏幕分辨率。" if ready else
                "请连接支持视频和数据传输的 USB-C 线，在平板上开启 DP-in。")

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
