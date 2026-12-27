#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设置窗口 —— 看得见的主界面 + 分步权限引导。

为什么要这个窗口(而不是继续把东西塞进菜单):
一个"能直接安装的图形化程序"应当有一个看得见的界面。菜单栏应用的惯例是 ——
菜单只放**常用开关**, 所有设置、状态、权限说明都进窗口。之前菜单里有 20 多项、
每项后面挂一句解释, 于是菜单读起来像 changelog, 权限说明是一整面弹窗文字。

这一版的三条硬规矩:

1. **菜单与窗口是同一份状态的两个表面。** 两边都只调 ``app.actXxx_``, 都从 app 的
   状态渲染。程序化写控件(``setState_`` / ``selectItemAtIndex_``)时必须挂
   ``_syncing`` 挡板 —— 否则设置控件的动作会反过来写一遍状态, 跟用户的手抢。
2. **权限分步。** 一次只让用户做一件事: 上一步没完成时, 下一步是灰的, 并写明"上一步
   完成后才能进行"。这样就不会一上来被两个系统弹窗同时轰。
3. **手算 frame, 不用 Auto Layout / NSStackView。** 布局是固定的, 手算二十行就够,
   还避开了 macOS 大版本之间 Auto Layout 常量改名(运行时才炸)的坑。

GUI 是"我改我看不见"的东西, 所以布局给了离线质检: ``check_layout()`` 在窗口无头
自检里跑, 报控件越界 / 互相重叠 / 文字被切。见 ``dptouch.py`` 的
``DPTOUCH_SELFTEST_WINDOW=exit``。
"""

import os

import Quartz  # Register CGColorRef and CALayer metadata before AppKit builds any views.
import dptouch_motion as MOTION
import dptouch_navigation as NAV
import dptouch_preferences as PR
import dptouch_settings_art as ART
import dptouch_display_ui as DISPLAY_UI
import dptouch_scale_ui as SCALE
import dptouch_resolution_ui as MODE_TRIAL
import dptouch_gesture_guide as GUIDE
import dptouch_scroll as SCROLL
import dptouch_pen_settings as PEN
import dptouch_panel_settings as PANEL
import dptouch_sound_settings as SOUND_PAGE
import dptouch_workbench as WB
import objc
from dptouch_previews import SettingPreview
from AppKit import (
    NSAlert, NSAffineTransform, NSAttributedString, NSBackingStoreBuffered, NSBox, NSBundle, NSButton,
    NSColor, NSFont, NSGradient, NSGraphicsContext, NSShadow,
    NSFontAttributeName, NSForegroundColorAttributeName, NSImage, NSImageView,
    NSMakePoint, NSMakeRect, NSMakeSize,
    NSObject, NSPopUpButton, NSSegmentedControl, NSSlider, NSTrackingArea,
    NSTextField, NSWindow, NSWorkspace,
    NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable, NSWindowStyleMaskTitled,
)

try:                                        # 新 SDK 里叫 NSButtonTypeSwitch
    from AppKit import NSButtonTypeSwitch as _BTN_SWITCH
except Exception:                           # pragma: no cover
    _BTN_SWITCH = 3
from AppKit import NSButtonTypeMomentaryChange


# 菜单栏 App 弹出窗口时, App 并没有被激活 —— 窗口是"未激活"的样子: 系统会把
# 下拉框文字画成灰的, 而且第一次点击只用来激活 App、不落到控件上(用户看到的就是
# "选项是灰的、点了没反应、勾选又弹回去")。这两个子类让控件直接吃下第一击;
# 抢焦点另见 SettingsWindow._activate()。
class _TitlebarActionProbe(NSWindow):
    def close(self):
        self.close_action_seen = True


def audit_native_titlebar(win, report=print):
    """Inspect actual AppKit hit testing; never inject desktop mouse events."""
    from AppKit import (NSWindowCloseButton, NSWindowMiniaturizeButton, NSWindowZoomButton,
                        NSWindowStyleMaskFullSizeContentView, NSWindowStyleMaskResizable)
    assert win.isOpaque() and win.backgroundColor().alphaComponent() == 1
    assert not win.titlebarAppearsTransparent()
    assert not win.styleMask() & NSWindowStyleMaskFullSizeContentView
    assert not win.ignoresMouseEvents() and win.isMovable()
    content = win.contentView()
    root = content.superview()
    assert root is not None
    content_rect = content.convertRect_toView_(content.bounds(), root)
    for kind in (NSWindowCloseButton, NSWindowMiniaturizeButton):
        button = win.standardWindowButton_(kind)
        assert button is not None and button.isEnabled() and not button.isHiddenOrHasHiddenAncestor()
        assert button.window() is win and button.respondsToSelector_("accessibilityPerformPress")
        report("Native accessibility: role=%s element=%s" % (button.accessibilityRole(), button.isAccessibilityElement()))
        bounds = button.bounds()
        center = (bounds.size.width / 2, bounds.size.height / 2)
        point = button.convertPoint_toView_(center, root)
        hit = root.hitTest_(point)
        assert hit is button or (hit is not None and hit.isDescendantOf_(button)), (kind, hit)
        assert point.y >= content_rect.origin.y + content_rect.size.height
        action, target = button.action(), button.target()
        assert action is not None
        from AppKit import NSApplication
        assert NSApplication.sharedApplication().targetForAction_to_from_(action, target, button) is not None
        report("Native titlebar: button=%s enabled visible native-control action=%s frame=%s hit=%s" %
               (kind, action, button.convertRect_toView_(bounds, root), hit.__class__.__name__))
    zoom = win.standardWindowButton_(NSWindowZoomButton)
    assert zoom is not None and not zoom.isHiddenOrHasHiddenAncestor()
    assert bool(zoom.isEnabled()) == bool(win.styleMask() & NSWindowStyleMaskResizable)
    zp = zoom.convertPoint_toView_((zoom.bounds().size.width / 2, zoom.bounds().size.height / 2), root)
    assert root.hitTest_(zp) is zoom
    report("Native titlebar: green zoom visible hit=button enabled=%s (original fixed-size style preserved)" % zoom.isEnabled())
    # Center of the native titlebar is outside custom content, leaving AppKit drag handling intact.
    assert win.frame().size.height > content.frame().size.height
    probe = _TitlebarActionProbe.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(0, 0, 120, 80), win.styleMask(), NSBackingStoreBuffered, False)
    probe.setReleasedWhenClosed_(False)
    probe.close_action_seen = False
    close = probe.standardWindowButton_(NSWindowCloseButton)
    assert NSApplication.sharedApplication().sendAction_to_from_(close.action(), close.target(), close)
    assert probe.close_action_seen, "native _close: did not reach performClose:"
    probe.orderOut_(None)
    report("Native titlebar: opaque alpha=1 standard chrome; no full-size content overlay; movable=True; native close dispatch reached mock close")


def _reduce_transparency():
    """Read the system accessibility preference; tests replace this accessor only."""
    try:
        return bool(NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceTransparency())
    except Exception:
        return True  # fail toward readability


def _public_glass_class():
    from Foundation import NSClassFromString
    if NSClassFromString("NSGlassEffectView") is None:
        return None
    try:
        return getattr(__import__("AppKit"), "NSGlassEffectView", None) or objc.lookUpClass("NSGlassEffectView")
    except Exception:
        return None


def _navigation_material(rect):
    """Real public Liquid Glass for navigation only, never the content plane.

    NSVisualEffectView is the older/accessibility fallback, not Liquid Glass.
    Keep controls inside contentView so AppKit applies legibility treatments.
    """
    reduced = _reduce_transparency()
    cls = None if reduced else _public_glass_class()
    if cls is not None:
        try:
            view = cls.alloc().initWithFrame_(rect)
            if all(view.respondsToSelector_(sel) for sel in ("setContentView:", "setCornerRadius:")):
                view.setContentView_(NSView.alloc().initWithFrame_(NSMakeRect(0, 0, rect.size.width, rect.size.height)))
                view.setCornerRadius_(0.0)  # a full-height pane, not an inset card
                view.setIdentifier_("line")
                return view, "liquid-glass", reduced
        except Exception:
            pass
    from AppKit import (NSVisualEffectView, NSVisualEffectMaterialSidebar,
                        NSVisualEffectBlendingModeBehindWindow, NSVisualEffectStateFollowsWindowActiveState)
    view = NSVisualEffectView.alloc().initWithFrame_(rect)
    view.setMaterial_(NSVisualEffectMaterialSidebar)
    view.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
    view.setState_(NSVisualEffectStateFollowsWindowActiveState)
    view.setIdentifier_("line")
    return view, "visual-effect-accessibility" if reduced else "visual-effect-legacy", reduced


class _FirstMousePopup(NSPopUpButton):
    def acceptsFirstMouse_(self, event):
        return True


class _TouchModeSegments(NSSegmentedControl):
    """Native select-one control; preserves the popup binding contract."""
    def acceptsFirstMouse_(self, event):
        return True

    @objc.python_method
    def selectItemAtIndex_(self, index):
        self.setSelectedSegment_(index)

    @objc.python_method
    def indexOfSelectedItem(self):
        return self.selectedSegment()


class _ThresholdSlider(NSSlider):
    """Discrete native slider; keeps existing index-based action selectors."""
    def acceptsFirstMouse_(self, event):
        return True

    @objc.python_method
    def selectItemAtIndex_(self, index):
        self.setDoubleValue_(float(index))

    @objc.python_method
    def indexOfSelectedItem(self):
        return int(round(self.doubleValue()))


from AppKit import NSTableView, NSTableColumn, NSIndexSet, NSScrollView, NSPanel


class _ModeList(NSTableView):
    def frameOfCellAtColumn_row_(self, column, row):
        # Cell-based tables position editable fields at the top of a tall
        # row. Keep the native full-height hit area and center its text.
        frame = objc.super(_ModeList, self).frameOfCellAtColumn_row_(column, row)
        inset = max(0.0, (frame.size.height - 18) / 2)
        frame.origin.y += inset
        frame.size.height -= 2*inset
        return frame

    @objc.python_method
    def removeAllItems(self):
        self.titles = []
        self.reloadData()

    @objc.python_method
    def addItemsWithTitles_(self, titles):
        self.titles.extend(titles)
        self.reloadData()

    @objc.python_method
    def selectItemAtIndex_(self, index):
        self.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(index), False)

    @objc.python_method
    def indexOfSelectedItem(self):
        return self.selectedRow()

    @objc.python_method
    def titleOfSelectedItem(self):
        i = self.selectedRow()
        return self.titles[i] if 0 <= i < len(self.titles) else ""

    def numberOfRowsInTableView_(self, table):
        return len(self.titles)

    def tableView_objectValueForTableColumn_row_(self, table, column, row):
        parts = self.titles[row].split(" · ", 2)
        index = {"size": 0, "scale": 1, "rate": 2}.get(str(column.identifier()), 0)
        if index >= len(parts):
            return "—" if index == 2 and len(parts) > 1 else ""
        return parts[index]


def mode_list(rect):
    table = _ModeList.alloc().initWithFrame_(rect)
    table.titles = []
    for ident, header, width in (("size", "逻辑分辨率", 162),
                                 ("scale", "像素比例", 201), ("rate", "刷新率", 102)):
        column = NSTableColumn.alloc().initWithIdentifier_(ident)
        column.setWidth_(width)
        column.setEditable_(False)
        column.headerCell().setStringValue_(header)
        column.dataCell().setFont_(NSFont.monospacedDigitSystemFontOfSize_weight_(12.5, .1))
        table.addTableColumn_(column)
    table.setAllowsColumnReordering_(False)
    table.setAllowsColumnResizing_(False)
    table.setUsesAlternatingRowBackgroundColors_(True)
    table.setRowHeight_(30)
    table.setAllowsMultipleSelection_(False)
    table.setDataSource_(table)
    table.setAccessibilityLabel_("可用分辨率；选择后按应用才会切换")
    return table


class _ActionMenu(NSPopUpButton):
    """Flat native menu entry; menu headers never change the persisted action index."""
    def acceptsFirstMouse_(self, event):
        return True

    @objc.python_method
    def indexOfSelectedItem(self):
        item = self.selectedItem()
        return item.tag() if item else 0

    @objc.python_method
    def selectItemAtIndex_(self, index):
        for item in self.itemArray():
            if item.isEnabled() and item.tag() == index:
                self.selectItem_(item)
                return


def action_control(rect, gesture):
    from AppKit import NSMenu, NSMenuItem
    options = HB.gesture_actions(gesture)
    control = _ActionMenu.alloc().initWithFrame_pullsDown_(rect, False)
    control.setBordered_(False)
    control.setWantsLayer_(True)
    control.layer().setBackgroundColor_(_well_bg().CGColor())
    control.layer().setCornerRadius_(9.0)
    control.layer().setBorderWidth_(1.0)
    control.layer().setBorderColor_(_line2().CGColor())
    menu = NSMenu.alloc().initWithTitle_("映射行为")
    menu.setAutoenablesItems_(False)
    symbols = {"none": "nosign", "left": "cursorarrow.click", "right": "contextualmenu.and.cursorarrow",
               "middle": "computermouse", "double": "cursorarrow.click.2", "scroll": "arrow.up.arrow.down",
               "drag": "arrow.up.left.and.arrow.down.right", "space": "space", "back": "arrow.backward", "screen": "display.2"}
    for heading, keys in (("鼠标", ("left", "right", "middle", "double")),
                          ("连续操作", ("scroll", "drag")),
                          ("键盘与导航", ("space", "back", "screen")), ("停用", ("none",))):
        choices = [key for key in keys if key in options]
        if not choices:
            continue
        header = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(heading, None, "")
        header.setEnabled_(False)
        header.setTag_(-1)
        menu.addItem_(header)
        for key in choices:
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(HB.action_title(gesture, key), None, "")
            item.setTag_(options.index(key))
            item.setImage_(NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbols[key], None))
            menu.addItem_(item)
    control.setMenu_(menu)
    control.selectItemAtIndex_(0)
    control.setAccessibilityLabel_("手势对应动作")
    return control


def direction_control(rect):
    control = _TouchModeSegments.alloc().initWithFrame_(rect)
    control.setSegmentCount_(3)
    control.setTrackingMode_(0)
    control.setSegmentStyle_(5)
    for i, title in enumerate(("跟随系统", "自然", "传统")):
        control.setLabel_forSegment_(title, i)
        control.setWidth_forSegment_(rect.size.width / 3, i)
    control.setAccessibilityLabel_("滚动方向")
    return control


def gain_control(rect):
    from dptouch_engine import GAINS
    control = _ThresholdSlider.alloc().initWithFrame_(rect)
    control.setMinValue_(0)
    control.setMaxValue_(len(GAINS) - 1)
    control.setNumberOfTickMarks_(len(GAINS))
    control.setAllowsTickMarkValuesOnly_(True)
    control.setContinuous_(True)
    control.setAccessibilityLabel_("滚动增益")
    return control


class _FirstMouseButton(NSButton):
    def acceptsFirstMouse_(self, event):
        return True

from AppKit import NSBezierPath, NSView


class _InkButton(_FirstMouseButton):
    """Inverted primary action with explicit foreground for inactive windows."""
    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        background, ink = ART.rgb(0x29282B), ART.rgb(0xFFFFFF)
        if _is_dark():
            background, ink = ART.rgb(0xF5F4F6), ART.rgb(0x222126)
        if self.isEnabled():
            ART.fill(ART.wash(background, .82) if self.isHighlighted() else background, 0, 0, w, h, 9)
        else:
            ART.fill(ART.wash(background, .09), 0, 0, w, h, 9)
            ink = _color("secondaryLabelColor")
        size = 12 if self.font().pointSize() <= 11 else 13
        ART.text(self.title(), 3, (h-size*1.36)/2, w-6, size, ink, True, True)


# 分组底: 深色模式下比窗口底稍亮的一层圆角块, 用来替"一堆粗体小标题"做分组。
CARD_R = 18.0


class _CardView(NSView):
    """一块圆角分组底(纯装饰, 不接收点击)。

    ``tint`` 传系统颜色名时画成"高亮行"(增强模式那一行); ``tint_alpha`` 控制深浅
    —— 用颜色自带的 alpha, 不靠视图的 setAlphaValue_ (那个在无层视图上不稳)。

    ★golden-gate 之后: 整页不再一层层套圆角卡片 (那是"把网页仪表盘塞进 Mac 窗口"),
    这个类只留给两处有语义的边界 —— 权限引导块(会消失的临时块) 和 增强模式那一行
    的**行状态**高亮。
    """
    tint = None
    tint_alpha = 1.0
    _hover = False               # 悬停时整行提一点亮 (heyimjames: 可点的地方都要有 hover)

    def drawRect_(self, rect):
        b = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            self.bounds(), CARD_R, CARD_R)
        c = _color(self.tint) if self.tint else _card_bg()
        a = self.tint_alpha
        if self.tint and self._hover:
            a = min(1.0, a + 0.06)
        if self.tint and a < 1.0:
            c = c.colorWithAlphaComponent_(a)
        c.set()
        b.fill()
        if not self.tint:
            _line().set()
            b.setLineWidth_(1.0)
            b.stroke()


class _GeometryIllustration(NSView):
    """Explanatory target diagram, not measured touch samples."""
    def drawRect_(self, rect):
        for x, offset in ((4, 9), (104, 0)):
            _color("secondaryLabelColor").setStroke()
            screen = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, 10, 76, 43), 4, 4)
            screen.setLineWidth_(1.2)
            screen.stroke()
            path = NSBezierPath.bezierPath()
            path.moveToPoint_((x + 32, 31)); path.lineToPoint_((x + 44, 31))
            path.moveToPoint_((x + 38, 25)); path.lineToPoint_((x + 38, 37))
            path.stroke()
            _color("systemOrangeColor" if offset else "systemGreenColor").setFill()
            NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x + 35 + offset, 28 + offset, 6, 6)).fill()


class _HoverTint(_CardView):
    """可悬停的高亮行: 鼠标进来时底色淡入淡出 (0.12s easeOut —— 慢了就显得迟钝)。"""

    def updateTrackingAreas(self):
        for t in list(self.trackingAreas() or []):
            self.removeTrackingArea_(t)
        opt = (0x01 | 0x20 | 0x200)      # MouseEnteredAndExited | ActiveInKeyWindow | InVisibleRect
        self.addTrackingArea_(NSTrackingArea.alloc()
                              .initWithRect_options_owner_userInfo_(NSMakeRect(0, 0, 0, 0),
                                                                    opt, self, None))
        objc.super(_HoverTint, self).updateTrackingAreas()   # 不能用裸 super(): PyObjC 会 trap

    def mouseEntered_(self, ev):
        self._set_hover(True)

    def mouseExited_(self, ev):
        self._set_hover(False)

    def _set_hover(self, on):
        self._hover = bool(on)
        try:
            from AppKit import NSAnimationContext
            NSAnimationContext.beginGrouping()
            NSAnimationContext.currentContext().setDuration_(0.12)
            NSAnimationContext.endGrouping()
        except Exception:
            pass
        self.setNeedsDisplay_(True)


def _line_view(rect):
    """原生分隔线 (NSBox 的 separator 样式) —— AppKit 自己按外观/深浅画发丝线。"""
    b = NSBox.alloc().initWithFrame_(rect)
    b.setBoxType_(2)                 # NSBoxSeparator
    b.setIdentifier_("line")         # 布局自检跳过装饰件 (同 "bg")
    return b


def reduce_motion():
    """系统「减弱动态效果」开关。开了就不做动画 (golden-gate 的硬要求)。"""
    return MOTION.reduce_motion()


import hid_bridge as HB
from hid_bridge import HOLD_MS_OPTS as _HOLD_MS   # 「停住再滑」判定档位(ms), 与 CLI 同源
from hid_bridge import RC_HOLD_MS_OPTS as _RC_HOLD   # 「停住不动」判定档位(ms), 与 CLI 同源

# ---------------------------------------------------------------- 外壳尺寸 / 调色板
# 依据: Downloads/Mipad_DP_Touch_Design_Prototype.html (侧边栏 + 多页版式)。
# 颜色尽量走语义色 (浅色/深色/失焦自动跟随); 只有品牌色是写死的 —— 它来自 logo,
# 不跟随系统强调色 (golden-gate: 品牌色可以显式 opt-out, 其余用语义色)。
W, H = 980.0, 700.0                         # 主窗口内容尺寸(固定; 不设 Resizable)
SIDEBAR_W = 220.0                           # 侧边栏宽
TOPBAR_H = 55.0                             # 原生标题栏下方的应用导航
STRIP_H = 38.0                              # 底部状态条
NAV_H = 39.0                                # 侧栏导航项高度
NAV_ICON = 17.0                             # 导航图标边长
CONTENT_MAX = 810.0                         # 内容区最大宽 (设计稿: max-width 810, 居中)
BRAND = (0.929, 0.416, 0.341)               # #ed6a57 —— logo 的橙红


def rgba(r, g, b, a=1.0):
    """固定字面色 (插画用)。★不要拿动态系统色再 colorWithAlphaComponent_ 塞进 NSGradient
    —— alpha 会被丢掉, 屏幕会画成饱和色块 (实测: 淡蓝紫粉变成青绿)。"""
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, a)


def brand_color(alpha=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(BRAND[0], BRAND[1], BRAND[2], alpha)


def _icon(name, size=NAV_ICON, weight=0.0, color=None):
    """SF Symbols 图标。取不到就返回 None (调用方按纯文字排, 不留空洞)。"""
    try:
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
        if img is None:
            return None
        try:
            from AppKit import NSImageSymbolConfiguration
            img = img.imageWithSymbolConfiguration_(
                NSImageSymbolConfiguration.configurationWithPointSize_weight_(size, weight))
        except Exception:
            pass
        iv = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, size, size))
        iv.setImage_(img)
        iv.setContentTintColor_(color if color is not None else _color("secondaryLabelColor"))
        iv.setIdentifier_("ico")             # 布局自检跳过 (纯图形, 没有文字宽度可比)
        return iv
    except Exception:
        return None


class _NavButton(NSButton):
    """侧栏导航项: 图标 + 文字 (+ 徽标由调用方另放)。

    悬停态由按钮绘制，选中底色在按钮下方独立移动。
    用 NSButton 而不是裸 NSView: 点击/目标/动作、首击、键盘可达全是现成的。
    """
    key = ""
    tab = False
    sidebar = False
    _hover = False

    def acceptsFirstMouse_(self, event):
        return True

    def updateTrackingAreas(self):
        for t in list(self.trackingAreas() or []):
            self.removeTrackingArea_(t)
        self.addTrackingArea_(NSTrackingArea.alloc()
                              .initWithRect_options_owner_userInfo_(NSMakeRect(0, 0, 0, 0),
                                                                    0x01 | 0x20 | 0x200,
                                                                    self, None))
        objc.super(_NavButton, self).updateTrackingAreas()

    def isAccessibilitySelected(self):
        return bool(self.state())

    def mouseEntered_(self, ev):
        if not self.state() and not self._hover:
            NAV.dissolve(self)
        self._hover = True
        self.setNeedsDisplay_(True)

    def mouseExited_(self, ev):
        if not self.state() and self._hover:
            NAV.dissolve(self)
        self._hover = False
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        r = 9.0 if self.tab else 11.0
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), r, r)
        if self.state() and not (self.tab or self.sidebar):
            brand_color(0.13 if _is_dark() else 0.10).setFill()
            path.fill()
        elif self._hover and not self.state():
            _color("labelColor").colorWithAlphaComponent_(0.05).setFill()
            path.fill()
        objc.super(_NavButton, self).drawRect_(rect)


class _FilterButton(NSButton):
    """A local filter, independent of the main navigation selection."""

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, rect):
        w, h = self.bounds().size
        if self.isHighlighted() and not self.state():
            ART.fill(ART.wash(ART.tint("brand"), .14 if _is_dark() else .09), 0, 0, w, h, 10)
        ART.text(self.title(), 0, (h-18)/2, w, 13,
                 ART.tint("brand") if self.state() else _color("secondaryLabelColor"),
                 bool(self.state()), center=True)


class _GestureActionButton(NSButton):
    """轻量动作选择: 当前动作 + 折叠箭头, 点开原生分组菜单 (设计稿的行内控件)。"""

    gesture = ""

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, rect):
        b = self.bounds()
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(0.5, 0.5, b.size.width - 1, b.size.height - 1), 8, 8)
        (_card_bg() if self.isEnabled() else _page_bg()).setFill()
        path.fill()
        (_line2() if self.isEnabled() else _line2().colorWithAlphaComponent_(0.6)).setStroke()
        path.setLineWidth_(1.0)
        path.stroke()
        fg = _color("labelColor") if self.isEnabled() else _color("tertiaryLabelColor")
        # Screen names can be long. Leave the disclosure arrow unobstructed
        # while retaining the full native title and accessibility value.
        ART.text(self.title(), 12, (b.size.height-24)/2, b.size.width-40, 13, fg)
        cx, cy = b.size.width - 17, b.size.height / 2
        chev = NSBezierPath.bezierPath()
        chev.setLineWidth_(1.6)
        chev.setLineCapStyle_(1)      # NSRoundLineCapStyle
        chev.moveToPoint_(NSMakePoint(cx - 4, cy - 2))
        chev.lineToPoint_(NSMakePoint(cx, cy + 2))
        chev.lineToPoint_(NSMakePoint(cx + 4, cy - 2))
        fg.setStroke()
        chev.stroke()

    def mouseDown_(self, event):
        if not self.isEnabled():
            return
        target, action = self.target(), self.action()
        if target is not None and action:
            from AppKit import NSApplication
            NSApplication.sharedApplication().sendAction_to_from_(action, target, self)


class _MenuChoiceButton(_GestureActionButton):
    """和手势动作同一套外观的单选: 当前值 + 箭头, 点开原生菜单。

    保留 NSPopUpButton 的常用方法 (selectItemAtIndex_ / indexOfSelectedItem …),
    这样同步与自检代码不用改。
    """

    _items = ()
    _index = 0

    def addItemsWithTitles_(self, items):
        self._items = [str(x) for x in items]
        self._index = 0
        self.setTitle_(self._items[0] if self._items else "")
        self.setNeedsDisplay_(True)

    def removeAllItems(self):
        self._items = []
        self._index = 0
        self.setTitle_("")

    def numberOfItems(self):
        return len(self._items)

    def itemTitleAtIndex_(self, index):
        try:
            return self._items[int(index)]
        except Exception:
            return ""

    def indexOfSelectedItem(self):
        return self._index

    def selectItemAtIndex_(self, index):
        if not self._items:
            return
        self._index = max(0, min(len(self._items) - 1, int(index)))
        self.setTitle_(self._items[self._index])
        self.setNeedsDisplay_(True)
        self.setAccessibilityValue_(self._items[self._index])

    def onMenuPick_(self, sender):
        try:
            self.selectItemAtIndex_(int(sender.representedObject()))
        except Exception:
            return
        target, action = self.target(), self.action()
        if target is not None and action:
            from AppKit import NSApplication
            NSApplication.sharedApplication().sendAction_to_from_(action, target, self)

    def mouseDown_(self, event):
        if not self.isEnabled() or not self._items:
            return
        from AppKit import NSMenu, NSMenuItem
        menu = NSMenu.alloc().initWithTitle_("")
        for i, title in enumerate(self._items):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "onMenuPick:", "")
            item.setTarget_(self)
            item.setRepresentedObject_(str(i))
            item.setState_(1 if i == self._index else 0)
            menu.addItem_(item)
        menu.popUpMenuPositioningItem_atLocation_inView_(
            None, NSMakePoint(0, self.bounds().size.height + 4), self)


class _Switch(NSButton):
    """The checkbox cell handles Space, AXPress and state before dispatch."""

    def initWithFrame_(self, frame):
        self = objc.super(_Switch, self).initWithFrame_(frame)
        if self is not None:
            self.setButtonType_(_BTN_SWITCH)
            self.setBordered_(False)
            self.setTitle_("")
            size = self.bounds().size.height
            thumb = NAV.MDPSwitchThumb.alloc().initWithFrame_(NSMakeRect(0, 0, size, size))
            thumb.setWantsLayer_(True)
            thumb.setAccessibilityElement_(False)
            self.addSubview_(thumb)
            self.thumb = thumb
        return self

    def setState_(self, state):
        objc.super(_Switch, self).setState_(state)
        if hasattr(self, "thumb"):
            self.thumb.sync()

    def setEnabled_(self, enabled):
        objc.super(_Switch, self).setEnabled_(enabled)
        if hasattr(self, "thumb"):
            self.thumb.setNeedsDisplay_(True)

    def sendAction_to_(self, action, target):
        # A native click changes the NSButtonCell before it sends the action.
        self.thumb.sync()
        return objc.super(_Switch, self).sendAction_to_(action, target)

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, rect):
        w, h = self.bounds().size
        on = bool(self.state())
        track = ART.rgb(0xE46149) if on else ART.rgb(0x626269 if _is_dark() else 0xCBCBD0)
        if not self.isEnabled():
            track = ART.wash(track, .36)
        ART.fill(track, 0, 0, w, h, h/2)
        if self.isHighlighted() and self.isEnabled():
            ART.fill(ART.rgb(0, .10), 0, 0, w, h, h/2)


class _IconButton(NSButton):
    """工具行/行尾的小图标按钮: 悬停浅底 (设计稿 .iconbtn)。"""

    _hover = False

    def acceptsFirstMouse_(self, event):
        return True

    def updateTrackingAreas(self):
        for t in list(self.trackingAreas() or []):
            self.removeTrackingArea_(t)
        self.addTrackingArea_(NSTrackingArea.alloc()
                              .initWithRect_options_owner_userInfo_(NSMakeRect(0, 0, 0, 0),
                                                                    0x01 | 0x20 | 0x200,
                                                                    self, None))
        objc.super(_IconButton, self).updateTrackingAreas()

    def mouseEntered_(self, ev):
        self._hover = True
        self.setNeedsDisplay_(True)

    def mouseExited_(self, ev):
        self._hover = False
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        if self._hover:
            _color("labelColor").colorWithAlphaComponent_(0.08).set()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), 7.0, 7.0).fill()
        objc.super(_IconButton, self).drawRect_(rect)


class _Fill(NSView):
    """一块纯色底 (侧栏 / 内容区 / 分隔条)。fill 给语义色名, 或直接给 NSColor。"""

    fill = "windowBackgroundColor"

    def drawRect_(self, rect):
        c = self.fill if hasattr(self.fill, "set") else _color(self.fill)
        c.set()
        NSBezierPath.fillRect_(self.bounds())


def _fill_view(rect, fill, ident="bg"):
    b = _Fill.alloc().initWithFrame_(rect)
    b.fill = fill
    b.setIdentifier_(ident)              # 装饰件: 布局自检跳过 (同卡片底/分隔线)
    return b


class _DeviceArt(NSView):
    """侧栏里的设备图: 斜放的平板 + 触控笔 + 屏幕涂鸦 + 一圈暖色光晕。

    照设计稿 .device-graphic / .tablet-art / .stylus 画的, 全矢量 —— 位图在浅色/深色
    下要出两套, 矢量跟着语义色走。未连接时整体压暗 (on=False)。
    """
    TW, TH = 146.0, 100.0       # 机身比例按真机 296.2×203.1 (1.46:1) 缩到侧栏宽度
    BEZ = 3.7                   # 边框: 真机 7.6mm / 296.2mm × 146 ≈ 3.7pt (屏占比 87.6%)
    RAD = 5.0                   # 圆角: 真机 ~10mm -> 5pt
    ROT = -7.0                  # 平板斜放角度
    PEN_L, PEN_W, PEN_ROT = 96.0, 5.5, 42.0     # 触控笔
    on = True

    def content_box(self):
        """画出来的东西**实际**占多大 (旋转后的外接矩形, 视图坐标系)。

        ★NSView 默认不裁剪绘制: 画到框外照样画出来, 会压住上下两行文字 ——
        而布局审计只看 frame, 看不见"画到框外"。所以把真实占位算出来给侧栏排,
        再在自检里断言它没超出 bounds。
        """
        import math
        r = math.radians(abs(self.ROT))
        bw = self.TW * math.cos(r) + self.TH * math.sin(r)
        bh = self.TH * math.cos(r) + self.TW * math.sin(r)
        pr = math.radians(self.PEN_ROT)
        pw = self.PEN_L * math.sin(pr) + self.PEN_W * math.cos(pr)
        ph = self.PEN_L * math.cos(pr) + self.PEN_W * math.sin(pr)
        w, h = self.bounds().size.width, self.bounds().size.height
        cx, cy = w / 2.0, h / 2.0                       # 平板居中
        px, py = w / 2.0 + 44.0, h / 2.0                # 笔在右侧
        x0 = min(cx - bw / 2.0, px - pw / 2.0)
        x1 = max(cx + bw / 2.0, px + pw / 2.0)
        y0 = min(cy - bh / 2.0, py - ph / 2.0)
        y1 = max(cy + bh / 2.0, py + ph / 2.0)
        return (x0, y0, x1 - x0, y1 - y0)

    def _scribble(self):
        """屏幕上那笔涂鸦 (设计稿的 SVG 路径, 72×52 坐标; AppKit 的 y 是反的, 调用方已翻)。"""
        p = NSBezierPath.bezierPath()
        p.setLineWidth_(4.0)
        try:
            p.setLineCapStyle_(1)               # round
            p.setLineJoinStyle_(1)
        except Exception:
            pass
        p.moveToPoint_(NSMakePoint(6, 30))
        p.curveToPoint_controlPoint1_controlPoint2_(
            NSMakePoint(24, 33), NSMakePoint(22, 1), NSMakePoint(34, 15))
        p.curveToPoint_controlPoint1_controlPoint2_(
            NSMakePoint(32, 33), NSMakePoint(16, 57), NSMakePoint(32, 45))
        p.curveToPoint_controlPoint1_controlPoint2_(
            NSMakePoint(55, 23), NSMakePoint(23, 33), NSMakePoint(35, 10))
        p.curveToPoint_controlPoint1_controlPoint2_(
            NSMakePoint(67, 29), NSMakePoint(63, 13), NSMakePoint(68, 16))
        return p

    def drawRect_(self, rect):
        b = self.bounds()
        cw, ch = b.size.width, b.size.height
        if not self.on:
            alpha = 0.45                        # 没连上 -> 压暗, 不抢视线
        else:
            alpha = 1.0
        NSGraphicsContext.saveGraphicsState()
        try:
            # ---- 1) 暖色光晕 (radial, 中心偏下) ----
            if self.on:
                glow = NSBezierPath.bezierPathWithOvalInRect_(
                    NSMakeRect(cw * 0.06, ch * 0.02, cw * 0.88, ch * 0.92))
                NSGradient.alloc().initWithColors_(
                    [rgba(0.945, 0.431, 0.337, 0.20 * alpha),
                     rgba(0.945, 0.431, 0.337, 0.0)]
                ).drawInBezierPath_relativeCenterPosition_(glow, NSMakePoint(0.0, -0.1))
            # ---- 2) 平板 (161×104, 圆角 12, 边框 6, 转 -7°) ----
            tw, th, bez = self.TW, self.TH, self.BEZ
            cx, cy = cw / 2.0, ch / 2.0
            NSGraphicsContext.saveGraphicsState()        # ★变换必须配对 save/restore:
            t = NSAffineTransform.transform()            #   少一个 restore 就把外层状态弹穿,
            t.translateXBy_yBy_(cx, cy)                  #   进程直接 trap (drawRect_ 跑完没事,
            t.rotateByDegrees_(-7.0)                     #   死在随后的 restoreGraphicsState)
            t.concat()
            outer = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(-tw / 2.0, -th / 2.0, tw, th), self.RAD, self.RAD)
            sh = NSShadow.alloc().init()
            sh.setShadowOffset_(NSMakeSize(0.0, -4.0))
            sh.setShadowBlurRadius_(10.0)
            sh.setShadowColor_(rgba(0.133, 0.149, 0.192, 0.14 * alpha))
            sh.set()
            rgba(0.208, 0.224, 0.255, alpha).set()                      # #353941 机身边框
            outer.fill()                                            # 机身边框
            inner = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(-tw / 2.0 + bez, -th / 2.0 + bez, tw - 2 * bez, th - 2 * bez),
                self.RAD - 1.8, self.RAD - 1.8)
            try:
                NSGradient.alloc().initWithColors_(
                    [rgba(0.914, 0.957, 0.988, alpha),                 # #e9f4fc
                     rgba(0.941, 0.929, 0.969, alpha),                 # #f0edf7
                     rgba(0.988, 0.863, 0.812, alpha)]                 # #fcdccf
                ).drawInBezierPath_angle_(inner, -55.0)
            except Exception:
                rgba(0.94, 0.94, 0.97, alpha).set()
                inner.fill()
            rgba(0.62, 0.65, 0.70, 0.85 * alpha).set()                 # 金属中框的高光
            _fr = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(-tw / 2.0, -th / 2.0, tw, th), self.RAD, self.RAD)
            _fr.setLineWidth_(1.0)
            _fr.stroke()
            # ---- 真机细节: 顶部电源键 + 音量键, 底部 USB-C ----
            rgba(0.52, 0.55, 0.60, alpha).set()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(tw / 2.0 - 26.0, th / 2.0 - 1.4, 14.0, 1.6), 0.8, 0.8).fill()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(tw / 2.0 - 8.0, th / 2.0 - 1.4, 6.0, 1.6), 0.8, 0.8).fill()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(-5.0, -th / 2.0 - 0.4, 10.0, 1.8), 0.9, 0.9).fill()
            # ---- 屏幕上的斜向反光 (玻璃感) ----
            NSGraphicsContext.saveGraphicsState()
            inner.addClip()
            rgba(1.0, 1.0, 1.0, 0.30 * alpha).set()
            _hl = NSBezierPath.bezierPath()
            _hl.moveToPoint_(NSMakePoint(-tw / 2.0 - 10.0, th / 2.0 - 22.0))
            _hl.lineToPoint_(NSMakePoint(-tw / 2.0 + 46.0, th / 2.0))
            _hl.lineToPoint_(NSMakePoint(-tw / 2.0 + 74.0, th / 2.0))
            _hl.lineToPoint_(NSMakePoint(-tw / 2.0 + 18.0, th / 2.0 - 22.0))
            _hl.closePath()
            _hl.fill()
            NSGraphicsContext.restoreGraphicsState()
            # 屏幕上的涂鸦 (72×52 坐标 -> 左下角起, y 翻转)
            NSGraphicsContext.saveGraphicsState()
            sc = NSAffineTransform.transform()
            sc.translateXBy_yBy_(-tw / 2.0 + 43.0, -th / 2.0 + 8.0)
            sc.scaleXBy_yBy_(1.0, -1.0)
            sc.translateXBy_yBy_(0.0, -52.0)
            sc.concat()
            brand_color(0.85 * alpha).set()
            self._scribble().stroke()
            NSGraphicsContext.restoreGraphicsState()
            NSGraphicsContext.restoreGraphicsState()                 # 退出平板变换
            # ---- 3) 触控笔 (6×108, 转 42°) ----
            NSGraphicsContext.saveGraphicsState()
            st = NSAffineTransform.transform()
            st.translateXBy_yBy_(cw / 2.0 + 44.0, ch / 2.0)
            st.rotateByDegrees_(self.PEN_ROT)
            st.concat()
            pen = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(-self.PEN_W / 2.0, -self.PEN_L / 2.0, self.PEN_W, self.PEN_L),
                2.6, 2.6)
            try:
                NSGradient.alloc().initWithColors_(
                    [rgba(0.357, 0.392, 0.431, alpha),                 # #5b646e
                     rgba(0.110, 0.141, 0.173, alpha),                 # #1c242c
                     rgba(0.431, 0.467, 0.502, alpha)]                 # #6e7780
                ).drawInBezierPath_angle_(pen, 0.0)
            except Exception:
                rgba(0.2, 0.24, 0.28, alpha).set()
                pen.fill()
            nib = NSBezierPath.bezierPath()
            nib.moveToPoint_(NSMakePoint(-self.PEN_W / 2.0, -self.PEN_L / 2.0))
            nib.lineToPoint_(NSMakePoint(self.PEN_W / 2.0, -self.PEN_L / 2.0))
            nib.lineToPoint_(NSMakePoint(0.0, -self.PEN_L / 2.0 - 8.0))
            nib.closePath()
            rgba(0.224, 0.243, 0.271, alpha).set()                     # #393e45 笔尖
            nib.fill()
            NSGraphicsContext.restoreGraphicsState()
        except Exception:
            pass
        finally:
            NSGraphicsContext.restoreGraphicsState()


class _ToastView(NSView):
    """临时提示条 (设计稿的 .toast): 深色胶囊 + 白字, 2.3 秒后自己淡掉。"""

    text = ""

    def drawRect_(self, rect):
        _color("blackColor").colorWithAlphaComponent_(0.88).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), 10.0, 10.0).fill()
        a = NSAttributedString.alloc().initWithString_attributes_(
            self.text, {NSFontAttributeName: NSFont.systemFontOfSize_(12.0),
                        NSForegroundColorAttributeName: _color("whiteColor")})
        sz = a.size()
        a.drawAtPoint_(NSMakePoint((self.bounds().size.width - sz[0]) / 2.0,
                                   (self.bounds().size.height - sz[1]) / 2.0))

HEAD_LOGO = 30.0                            # 状态行 logo 边长 (App 名字在标题栏里, 这里只做标识)
PERM_H_SLIM = 28.0                          # 权限完成后的单行高度
AW, AH = 520.0, 312.0                       # 「高级选项」小窗口的内容尺寸（4 开关 + 3 下拉 + 检查更新/诊断 + 平板屏参数）
                                            # (多了末尾「立即检查更新」那一行 30pt)
M = 20.0                                    # 页面左右留白 (heyimjames 4pt 栅格: 窗口内容边 20pt)
PAD = 12.0                                  # 卡片内边距
LBL_W = 94.0                                # 标签列宽
CTRL_X = M + PAD + LBL_W                    # 下拉框那一列的左边缘 (126)
CTRL_W = 250.0                              # 下拉框标准宽
HINT_X = CTRL_X + CTRL_W + 8                # 行尾说明那列 (384)
CR = W - M - PAD                            # 卡片内容右边线 (588)
ROW_H = 28.0                                # 「标签 + 控件」一行的高度
CB_H = 26.0                                 # 复选框一行的高度
SEC_GAP = 20.0                              # 分组之间的间距 (heyimjames: 20pt 一节)

# UI 文案 —— 短句, 不用括号。菜单里不再出现这些选项, 这里是唯一出处。
NAT_LABELS = [("system", "跟随系统"), ("on", "始终自然"), ("off", "始终传统")]
HOLD_TITLES = ["%.2gs %s" % (ms / 1000.0, lab)
               for ms, lab in zip(_HOLD_MS, ("极快", "快", "标准", "慢"))]
RC_TITLES = ["关" if not ms else "%.1f 秒" % (ms / 1000.0) for ms in _RC_HOLD]

# 主窗口「笔的输入」那张表: 四类手势, 每一类一个下拉 (可绑的动作来自 hid_bridge 那张表,
class _PageBox(NSView):
    """插件页容器：flipped，插件按左上角坐标往里画。"""

    def isFlipped(self):
        return True


def pages():
    """内置页 + 已安装插件声明页（插在「运行与诊断」前，按 order 排）。"""
    base = list(PAGES)
    try:
        import dptouch_plugin as PLUG
        extra = [("plugin:%s" % pid, m.get("icon") or "puzzlepiece.extension",
                  m.get("title") or pid)
                 for pid, m in PLUG.page_plugins()]
    except Exception:
        extra = []
    if not extra:
        return base
    out = []
    for p in base:
        if p[0] == "runtime":
            out.extend(extra)
        out.append(p)
    return out


# 唯一出处 —— 界面里出现的选项一定有实现)。
BIND_ROWS = tuple((g, title, HB.gesture_actions(g), d)
                  for g, title, _o, d in HB.BIND_GESTURES)
SCROLL_ROWS = (("nat", "滚动方向"), ("gain", "滚动速度"))

# 顶部目的地与设置分类独立；插件自定义页面留在扩展。
SETTINGS_GROUPS = (
    ("应用", (("general", "gearshape", "通用"), ("appearance", "sun.max", "外观"))),
    ("设备", (("display", "display", "显示器"), ("sound", "speaker.wave.2", "声音"),
              ("touch", "hand.tap", "手指触控"),
              ("gestures", "pencil.tip", "触控笔"),
              ("keyboard", "keyboard", "悬浮键盘"))),
    ("系统", (("permissions", "checkmark.shield", "权限"), ("runtime", "waveform.path", "诊断"))),
)
PAGES = (("overview", "display.2", "设备"), ("plugins", "square.grid.2x2", "扩展")) + tuple(
    page for _, items in SETTINGS_GROUPS for page in items)
TOP_TABS = (("device", "display.2", "设备"), ("extensions", "square.grid.2x2", "扩展"),
            ("settings", "gearshape", "设置"))


def top_destination(page):
    if page == "overview":
        return "device"
    if page == "plugins" or page.startswith("plugin:"):
        return "extensions"
    return "settings"

# 高级选项 (不常用的): 控件键, 配置键, 标题, 动作
ADV_SWITCHES = (
    ("drag_pen", "drag_pen", "拖拽位置跟随笔尖", "onDragPen:"),
    ("unknown", "allow_unknown", "允许未验证的小米设备", "onUnknown:"),
    ("disp_allow", "display_allow_unknown", "允许管理未实测的显示器", "onDispAllow:"),
    # 只有这一项会让程序联网 (查 GitHub 上的最新版本); 关掉它就完全不联网
    ("update_auto", "update_auto", "自动检查更新", "onUpdateAuto:"),
)
ADV_POPUPS = (
    # 光标基准屏: 笔的绝对坐标铺到哪块屏上 —— 接了多块屏时靠它决定笔"在哪块屏上"工作
    ("target", "target_display", "光标基准屏", "onTarget:"),
    ("hold_ms", "hold_ms", "停住再滑判定", "onHoldMs:"),
    ("rc_hold", "rc_hold_ms", "停住不动判定", "onRcHold:"),
)

# 分步授权的两条 (顺序就是展示顺序)
PERM_STEPS = (
    ("ax", "辅助功能", "允许合成点击与拖拽，否则笔点了没反应"),
    ("input", "输入监控", "读取平板传过来的原始输入，否则收不到任何事件"),
)


# ---------------------------------------------------------------- 纯逻辑(可离线测)

def perm_steps(ax_ok, input_ok):
    """分步授权模型。

    state: done = 已完成; next = 现在该做这一步; wait = 前一步做完才轮到它。
    纯函数 —— 没有 AppKit 依赖, 所以可以拿单测钉住"一次只推进一步"这条规矩。
    """
    # 三态: True 已授权 / False 明确没授权 / None 还没读到 (引擎没起过)。
    # 不能把 None 当成 False 之外的东西丢掉 —— 否则没启动时会显示成"未授权",
    # 反过来更不能默认成功 (rc 读不到 ≠ 有权限)。
    known = {"ax": ax_ok is not None, "input": input_ok is not None}
    ok = {"ax": ax_ok is True, "input": input_ok is True}
    order = [k for k, _, _ in PERM_STEPS]
    pending = [k for k in order if not ok[k]]
    nxt = pending[0] if pending else None
    out = []
    for i, (key, title, why) in enumerate(PERM_STEPS, 1):
        st = "done" if ok[key] else ("next" if key == nxt else "wait")
        out.append({"n": i, "key": key, "title": title, "why": why,
                    "state": st, "ok": ok[key], "known": known[key],
                    "label": ("已授权" if ok[key]
                              else ("未授权" if known[key] else "尚未检测"))})
    return out


def perm_summary(ax_ok, input_ok):
    """(进度文字, 已完成数, 总数)"""
    st = perm_steps(ax_ok, input_ok)
    done = sum(1 for s in st if s["ok"])
    return "%d / %d 已完成" % (done, len(st)), done, len(st)


def needs_relaunch(boot_ax, boot_input_ok, ax_ok, input_ok):
    """本次会话里权限从「没有」变成「有」 —— macOS 要求重启进程才生效。

    这是"授权后还得重启"这句话的唯一判据: 对比进程启动那一刻的状态和现在的状态。
    """
    return (bool(ax_ok) and not boot_ax) or (bool(input_ok) and not boot_input_ok)


def perm_glyph(state):
    """步骤序号/状态那个小圆点。"""
    return {"done": "✓", "next": "●", "wait": "○"}.get(state, "○")


# ---------------------------------------------------------------- 资源与放大预览

def asset_path(rel):
    """assets/ 下的资源路径：源码树与 PyInstaller bundle 都适用。"""
    import sys as _sys
    if getattr(_sys, "frozen", False):
        base = getattr(_sys, "_MEIPASS", os.path.dirname(_sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


class _ShotView(NSImageView):
    """放大预览：点一下或按 Esc 关闭。"""

    def acceptsFirstResponder(self):
        return True

    def mouseDown_(self, event):
        w = self.window()
        if w is not None:
            w.close()

    def keyDown_(self, event):
        if event.keyCode() == 53:
            w = self.window()
            if w is not None:
                w.close()
            return
        objc.super(_ShotView, self).keyDown_(event)


_SHOT_PANEL = None


def show_shot(rel):
    """把运行图放大到屏幕中央；点击 / ESC 关闭。"""
    global _SHOT_PANEL
    try:
        img = NSImage.alloc().initWithContentsOfFile_(asset_path(rel))
        if img is None:
            return False
        from AppKit import NSPanel, NSScreen, NSStatusWindowLevel, NSWindowStyleMaskBorderless
        scr = NSScreen.mainScreen().frame()
        iw, ih = img.size()
        if iw <= 0 or ih <= 0:
            return False
        scale = min(scr.size.width * 0.86 / iw, scr.size.height * 0.86 / ih, 1.0)
        w, h = iw * scale, ih * scale
        rect = NSMakeRect(scr.origin.x + (scr.size.width - w) / 2.0,
                          scr.origin.y + (scr.size.height - h) / 2.0, w, h)
        panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
        panel.setLevel_(NSStatusWindowLevel + 1)
        panel.setOpaque_(True)
        panel.setBackgroundColor_(NSColor.blackColor())
        panel.setReleasedWhenClosed_(False)
        panel.setHasShadow_(True)
        view = _ShotView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
        view.setImage_(img)
        view.setImageScaling_(3)
        panel.setContentView_(view)
        panel.makeKeyAndOrderFront_(None)
        panel.makeFirstResponder_(view)
        _SHOT_PANEL = panel
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 控件小工具

def _is_dark():
    """当前外观。不要用全局 NSApp —— 它在模块里没导入，异常会被吞成"浅色"。"""
    try:
        from AppKit import NSApplication
        name = str(NSApplication.sharedApplication().effectiveAppearance().name())
        if "Dark" in name:
            return True
        if "Aqua" in name or "Light" in name:
            return False
    except Exception:
        pass
    try:
        from Foundation import NSUserDefaults
        return (NSUserDefaults.standardUserDefaults().stringForKey_(
            "AppleInterfaceStyle") or "") == "Dark"
    except Exception:
        return False


def _page_bg():
    """页面底色：浅色 #F9F9FB / 深色 #1B1A18。"""
    return NSColor.colorWithCalibratedWhite_alpha_(0.105 if _is_dark() else 0.976, 1.0)


def _card_bg():
    return NSColor.colorWithCalibratedWhite_alpha_(0.137 if _is_dark() else 1.0, 1.0)


def _well_bg():
    """控件底（well）底色。"""
    return NSColor.colorWithCalibratedWhite_alpha_(0.095 if _is_dark() else 0.926, 1.0)


def _line():
    return NSColor.colorWithCalibratedWhite_alpha_(1.0 if _is_dark() else 0.0, 0.07)


def _line2():
    return NSColor.colorWithCalibratedWhite_alpha_(1.0 if _is_dark() else 0.0, 0.14)


def _danger():
    # 比品牌橙红更深，避免和主操作混淆
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(0.78, 0.16, 0.23, 1.0)


def _color(name, fallback=None):
    try:
        return getattr(NSColor, name)()
    except Exception:                       # pragma: no cover
        return fallback if fallback is not None else NSColor.labelColor()


def input_mode_text(st, enabled):
    """Render the Engine's resolved route, never infer it from a preference.

    A selected route is not evidence of input flow or of system gestures being on.
    Inactive states qualify the route instead of claiming the bridge is running.
    """
    title = {"pen_only": "仅笔", "native": "原生触控", "legacy": "兼容模拟"}.get(
        st.get("selected_mode"), "等待检测")
    if not enabled:
        state = "已暂停"
    elif not st.get("ax"):
        state = "等待授权"
    elif st.get("rc", 0) != 0:
        state = "输入不可用"
    elif not st.get("running"):
        state = "未运行"
    elif not st.get("devices"):
        state = "未连接"
    else:
        state = "运行中" if title != "等待检测" else "待确认"
    policy = st.get("touch_mode")
    provenance = "自动选择" if policy == "auto" else "手动选择" if policy in ("native", "legacy") else "来源待确认"
    detail = ("手指由系统处理 · 系统手势需开启" if st.get("selected_mode") == "native" else
              "手指由应用模拟 · 笔映射保留" if st.get("selected_mode") == "legacy" else
              "未接入手指接口 · 保留笔映射" if st.get("selected_mode") == "pen_only" else "等待接口检测")
    return "%s · %s" % (state, title), "%s · %s" % (provenance, detail)


def _hline_view(rect):
    n = NSView.alloc().initWithFrame_(rect)
    n.setWantsLayer_(True)
    n.layer().setBackgroundColor_(_line().CGColor())
    return n


class _HitlessLabel(NSTextField):
    """装饰性文字: 不参与命中测试 —— 否则按钮里的标签会把点击吃掉。"""

    def hitTest_(self, point):
        return None


def _label(text, rect, size=13.0, bold=False, dim=False, right=False, color=None):
    f = _HitlessLabel.alloc().initWithFrame_(rect)
    f.setStringValue_(text)
    f.setBezeled_(False)
    f.setDrawsBackground_(False)
    f.setEditable_(False)
    f.setSelectable_(False)
    f.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    if right:
        f.setAlignment_(2)                  # NSTextAlignmentRight
    if color is not None:
        f.setTextColor_(color)
    elif dim:
        f.setTextColor_(_color("secondaryLabelColor"))
    return f


def _button(text, rect, target, action, switch=False, state=0, small=False,
            primary=False, danger=False, dark=False):
    b = (_InkButton if dark else _FirstMouseButton).alloc().initWithFrame_(rect)
    b.setTitle_(text)
    if switch:
        b.setButtonType_(_BTN_SWITCH)
        b.setState_(1 if state else 0)
    elif dark:
        b.setBordered_(False)
    else:
        b.setBordered_(False)
        b.setWantsLayer_(True)
        b.layer().setCornerRadius_(8.0)
        b.layer().setBackgroundColor_((brand_color() if primary else _card_bg()).CGColor())
        b.layer().setBorderWidth_(0.0 if primary else 1.0)
        b.layer().setBorderColor_(_line2().CGColor())
        fg = (NSColor.whiteColor() if primary else
              (_danger() if danger else _color("labelColor")))
        b.setAttributedTitle_(NSAttributedString.alloc().initWithString_attributes_(
            text, {NSFontAttributeName: NSFont.systemFontOfSize_(11.0 if small else 13.0),
                   NSForegroundColorAttributeName: fg}))
    b.setFont_(NSFont.systemFontOfSize_(11.0 if small else 13.0))
    b.setTarget_(target)
    b.setAction_(action)
    return b


def _popup(rect, items):
    p = _FirstMousePopup.alloc().initWithFrame_pullsDown_(rect, False)
    p.addItemsWithTitles_(list(items))
    p.setFont_(NSFont.systemFontOfSize_(13.0))
    return p


# ---------------------------------------------------------------- 布局质检

def measure(text, font):
    a = NSAttributedString.alloc().initWithString_attributes_(
        text, {NSFontAttributeName: font})
    return float(a.size()[0])


def _rect(v):
    f = v.frame()
    return (float(f.origin.x), float(f.origin.y), float(f.size.width), float(f.size.height))


def _ident(v):
    """控件的 identifier (背景卡片 = "bg")。拿不到就给空串。"""
    try:
        return v.identifier() or ""
    except Exception:
        return ""


def _layout_views(root):
    """Audit app-owned containers without descending into AppKit internals."""
    for child in root.subviews():
        if _ident(child) in ("page-deck", "page-viewport", "settings-sidebar"):
            yield from _layout_views(child)
        elif _ident(child) == "navigation-material":
            content = child.contentView() if child.respondsToSelector_("contentView") else child
            yield from content.subviews()
        else:
            yield child


def _rect_relative(v, root):
    f = v.convertRect_toView_(v.bounds(), root)
    return (float(f.origin.x), float(f.origin.y), float(f.size.width), float(f.size.height))


def _hit(a, b, slack=0.5):
    """两个矩形是否真重叠 —— 只挨着不算(布局里行与行本来就是贴着的)。"""
    return (a[0] + a[2] - slack > b[0] and b[0] + b[2] - slack > a[0]
            and a[1] + a[3] - slack > b[1] and b[1] + b[3] - slack > a[1])


def check_layout(view, w=None, h=None):
    """离线 GUI 质检: 控件越界 / 互相重叠 / 文字被切。

    我看不到屏幕, 所以"排得对不对"只能这样验: 每个控件的 frame 与它自己那句
    文字用 AppKit 量出来的宽度比。返回问题列表(空 = 干净)。

    w/h 不给就按**窗口当前内容尺寸**判 —— 主窗口现在会随状态变高变矮 (见 _relayout),
    拿常量判会把"本来就应该更高"的展开态误报成越界。
    """
    if w is None or h is None:
        try:
            f = view.frame()
            _sz = getattr(f, "size", None) or f[1]      # PyObjC 的 NSRect 是 ((x,y),(w,h))
            _w = float(getattr(_sz, "width", _sz[0]))
            _h = float(getattr(_sz, "height", _sz[1]))
        except Exception:
            _w, _h = W, H
        w = _w if w is None else w
        h = _h if h is None else h
    items = []
    for v in _layout_views(view):
        try:
            if v.identifier() in ("bg", "line"):
                continue        # 分组底本来就垫在控件底下, 不算"重叠"
        except Exception:
            pass
        txt = ""
        # 按钮 (含 _FirstMouseButton 这类子类) 的 stringValue 是"选中态"("0"/"1"),
        # 报告里要的是那句标题; 下拉框是按钮的子类, 但它走下面 titleOfSelectedItem 那条路。
        if isinstance(v, NSButton) and not isinstance(v, NSPopUpButton):
            try:
                txt = v.title() or ""
            except Exception:
                txt = ""
        if not txt:
            try:
                txt = v.stringValue() or ""
            except Exception:
                pass
        if not txt:
            try:
                txt = v.titleOfSelectedItem() or ""
            except Exception:
                pass
        items.append((v, _rect_relative(v, view), txt))
    bad = []
    for v, r, txt in items:
        if r[0] < -0.5 or r[1] < -0.5 or r[0] + r[2] > w + 0.5 or r[1] + r[3] > h + 0.5:
            bad.append("越界: %r frame=%s (窗口 %gx%g)" % (txt[:18], tuple(r), w, h))
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            # An empty-state label can share a frame with a mutually exclusive row.
            if (_hit(items[i][1], items[j][1]) and not items[i][0].isHidden()
                    and not items[j][0].isHidden()):
                bad.append("重叠: %r%s <-> %r%s" % (items[i][2][:16], tuple(items[i][1]),
                                                   items[j][2][:16], tuple(items[j][1])))
    # ★画到框外: NSView 默认不裁剪绘制, 视图可以画到自己的 frame 之外压住别人,
    #   而 frame 之间并不重叠 —— 审计看不见。自绘视图声明 content_box() 就按它验。
    for _v in _layout_views(view):
        _cb = getattr(_v, "content_box", None)
        if not callable(_cb):
            continue
        try:
            _b = _v.bounds().size
            _x0, _y0, _bw, _bh = _cb()
            if _x0 < -0.5 or _y0 < -0.5 or _x0 + _bw > _b.width + 0.5 \
                    or _y0 + _bh > _b.height + 0.5:
                bad.append("画到框外: %r 实际占用 (%.0f,%.0f,%.0f×%.0f) 超出视图 %.0f×%.0f"
                           % (tuple(_rect(_v)), _x0, _y0, _bw, _bh, _b.width, _b.height))
        except Exception:
            pass
    # ★组合控件内部审计看不见 —— NSButton 的默认标题是 "Button", 忘了清就会自己画一行字
    #   叠在图标上 (用户实测报过: "侧边栏有 button 字样重叠在上面")。这里显式钉住。
    for _v in _layout_views(view):
        if isinstance(_v, NSButton) and not isinstance(_v, NSPopUpButton):
            try:
                if _v.title() == "Button":
                    bad.append("按钮没清默认标题: %r (会画一行 'Button' 叠在图标上)"
                               % (tuple(_rect(_v)),))
            except Exception:
                pass
    for v, r, txt in items:
        if not txt:
            continue
        if isinstance(v, NSTextField) and v.maximumNumberOfLines() > 1:
            # For wrapping labels measure the actual laid-out text at its
            # available width, including the NSTextField cell's internal inset.
            bounds = v.attributedStringValue().boundingRectWithSize_options_(
                NSMakeSize(max(1, r[2]-6), 10000), 1)
            if bounds.size.height > r[3]+1:
                bad.append("多行文字放不下: %r 需要 %.0fpt 高, frame 只有 %.0fpt"
                           % (txt[:24], bounds.size.height, r[3]))
            continue
        try:
            need = measure(txt, v.font())
        except Exception:
            continue
        if need > r[2] + 1.0:
            bad.append("文字放不下: %r 需要 %.0fpt, frame 只有 %.0fpt"
                       % (txt[:24], need, r[2]))
    # 「贴到卡片顶边」也看不出来 —— 用户报过的那次就是: 「恢复默认」按钮底边比卡片
    # 顶边还低 1pt, 不算重叠(重叠那条判据要两边都压过 slack, 1pt 只压了一边, 而且
    # 卡片自己在建 items 时就被跳过了), 但看着就是和下面的框粘在一起。留最小呼吸间距。
    # 注意坐标系: _r() 转出来的 frame 是 AppKit 的 y 向上, 卡片「顶边」= y + h。
    MIN_GAP = 3.5
    _cards = [_rect_relative(_v, view) for _v in _layout_views(view) if _ident(_v) == "bg"]
    if os.environ.get("DPTOUCH_AUDIT_DEBUG"):
        print("     bg 视图 %d 个: %s" % (len(_cards), [_cards[i] for i in range(len(_cards))]))
    for v, r, txt in items:
        for _c in _cards:
            _ct = _c[1] + _c[3]                     # 卡片顶边
            _hx = min(r[0] + r[2], _c[0] + _c[2]) - max(r[0], _c[0])
            if _hx <= 0:
                continue                            # 水平上不在卡片上方, 不算
            if r[1] < _ct + MIN_GAP and r[1] + r[3] > _ct:
                bad.append("贴到卡片顶边: %r frame=%s 底边离卡片顶边(%.1f)只有 %.1fpt (要 >= %gpt)"
                           % (txt[:18], tuple(r), _ct, r[1] - _ct, MIN_GAP))
    # 控件的 action 名字写错(例如 setAction_("onMode_") —— 少了冒号)会静默失效:
    # 界面看着完全正常, 点了就是没反应。只能靠这条查出来。
    for v, r, txt in items:
        try:
            act = v.action()
            tgt = v.target()
        except Exception:
            continue
        if not act or tgt is None:
            continue
        try:
            ok = bool(tgt.respondsToSelector_(act))
        except Exception:
            continue
        if not ok:
            bad.append("action 无人响应: %r -> %r" % (txt[:18], act))
    return bad


def logo_path():
    """logo 图片路径: 先找 .app bundle 里的 Resources/logo.png, 再找源码树。

    装成 .app 之后源码目录是不存在的, 所以要两套都试; 找不到就干脆不画 logo,
    不能让"没有图标"把整个设置窗口拖崩。
    """
    cands = []
    try:
        b = NSBundle.mainBundle()
        for nm, ext in (("logo", "png"), ("logo", None)):
            p = b.pathForResource_ofType_(nm, ext) if b else None
            if p:
                cands.append(str(p))
    except Exception:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    for rel in (("docs", "logo.png"), ("..", "docs", "logo.png"),
                ("logo.png",), ("..", "logo.png")):
        cands.append(os.path.normpath(os.path.join(here, *rel)))
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


LOGO_PX = 56.0                              # 窗口右上角 logo 的边长


def logo_view(path):
    iv = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, LOGO_PX, LOGO_PX))
    if path:
        try:
            img = NSImage.alloc().initWithContentsOfFile_(path)
            if img is not None and img.isValid():
                iv.setImage_(img)
                iv.setImageScaling_(3)      # 等比缩放填满 (NSImageScaleProportionallyUpOrDown)
        except Exception:
            pass
    iv.setEditable_(False)
    return iv          # 注意: NSImageView 没有 setBordered_ (那是 NSButton 的) —— 别顺手加回来


def dump_layout(view):
    for v in _layout_views(view):
        txt = ""
        if isinstance(v, NSButton) and not isinstance(v, NSPopUpButton):
            # NSButton 的 stringValue 是"选中态"不是标题, 这里要的是人看得懂的那句
            try:
                txt = "%s %s" % ("v" if v.state() else " ", v.title())
            except Exception:
                txt = ""
        if not txt:
            try:
                txt = v.stringValue() or ""
            except Exception:
                pass
        if not txt:
            try:
                txt = v.titleOfSelectedItem() or ""
            except Exception:
                pass
        try:                                # 下拉框: 把候选项也打出来 (布局检查看不到内容)
            _items = v.itemArray()
        except Exception:
            _items = None
        if _items:
            txt = "%s [%s]" % (txt, " | ".join(str(it.title()) for it in _items))
        try:
            if v.isHidden():
                txt = txt + "   [隐藏]"
        except Exception:
            pass
        r = _rect(v)
        print("  %-7.0f,%-6.0f %-5.0fx%-5.0f %-26s %s"
              % (r[0], r[1], r[2], r[3], v.__class__.__name__, txt[:46]), flush=True)


# ---------------------------------------------------------------- 窗口

class _Pane(NSObject):
    """两个窗口共用的手算坐标小工具 (子类设好 self._W / self._H 即可)。

    坐标一律按「从上往下」写, 这里翻成 AppKit 的从左下角 —— 布局代码读起来就是
    视觉顺序, 不用在脑子里做减法。
    """

    @objc.python_method
    def _preview(self, parent, key, rect):
        view = SettingPreview.alloc().initWithFrame_(rect)
        parent.addSubview_(view)
        self.c[key] = view
        return view

    @objc.python_method
    def _r(self, x, y_top, w, h):
        return NSMakeRect(x, self._H - y_top - h, w, h)

    @objc.python_method
    def _card(self, v, y_top, h, x=None, w=None):
        """垫在控件底下的一块圆角分组底。要先加, 才在控件下面。"""
        x = M if x is None else x
        w = (self._W - 2 * M) if w is None else w
        b = _CardView.alloc().initWithFrame_(self._r(x, y_top, w, h))
        b.setIdentifier_("bg")
        v.addSubview_(b)
        return b

    @objc.python_method
    def _group(self, v, x, y, w, rows, title=None, note=None, pad=20.0):
        """设置组：圆角卡片 + 行分隔线 + 右侧控件。

        rows 每项：{"title", "desc", "cw", "control": callable(rect)->view,
                    "full": callable(v, row_top, inner_w), "h": 覆盖行高}
        """
        if title:
            v.addSubview_(_label(title, self._r(x, y, w, 18), size=12, bold=True,
                                 color=_color("secondaryLabelColor")))
            y += 24
        heights = [float(r.get("h") or (56.0 if r.get("desc") else 52.0)) for r in rows]
        card = self._card(v, y, sum(heights), x=x, w=w)
        ry = y
        for i, r in enumerate(rows):
            rh = heights[i]
            cw = float(r.get("cw") or 0)
            inner = w - 2 * pad - (cw + 20 if cw else 0)
            if r.get("title"):
                v.addSubview_(_label(r["title"], self._r(x + pad,
                                                         ry + (12 if r.get("desc") else 17),
                                                         max(80.0, inner), 18),
                                     size=13.5, bold=False))
            if r.get("desc"):
                v.addSubview_(_label(r["desc"], self._r(x + pad, ry + 31,
                                                         max(80.0, inner), 16),
                                     size=11.5, dim=True))
            if r.get("control") and cw:
                try:
                    ctrl = r["control"](self._r(x + w - pad - cw, ry + (rh - 26) / 2.0, cw, 26))
                except Exception:
                    ctrl = None
                if ctrl is not None:
                    v.addSubview_(ctrl)
            if r.get("full"):
                r["full"](v, ry, w - 2 * pad)
            if i:
                v.addSubview_(_hline_view(self._r(x + pad, ry, w - 2 * pad, 1)))
            ry += rh
        if note:
            v.addSubview_(_label(note, self._r(x, ry + 8, w, 16), size=11, dim=True))
        return y + sum(heights) + (26 if note else 14)

    @objc.python_method
    def _perms_done(self):
        """两项权限都齐了没 —— 齐了权限区就压成一行 (没齐才展开分步引导)。

        优先用「最后一次刷新看到的那份状态」: 无头自检会喂假状态进来, 排版和刷新
        必须看同一份, 不然两边判断不一致会来回重排。
        """
        st = self._last_st
        if st is None:
            try:
                st = self.app.engine.status()
            except Exception:
                return False
        try:
            return all(s["ok"] for s in perm_steps(
                bool(st.get("ax")),
                bool(st.get("running")) and int(st.get("rc", 0)) == 0))
        except Exception:
            return False

    @objc.python_method
    def _counter_row(self, v, y_top, x=None):
        """计数行: 默认收起, 点右上「详情」才展开。"""
        x = (M + PAD) if x is None else x
        self.c["counters"] = _label("", self._r(x, y_top, CR - x, 16),
                                    size=11, dim=True)
        v.addSubview_(self.c["counters"])
        return self.c["counters"]

    @objc.python_method
    def _select(self, popup, keys, value):
        """把下拉拉到 value 那一项。数字档位对不上时退到最接近的一档。"""
        try:
            i = keys.index(value)
        except ValueError:
            try:
                i = min(range(len(keys)), key=lambda k: abs(float(keys[k]) - float(value)))
            except Exception:
                i = 0
        popup.selectItemAtIndex_(i)


class SettingsWindow(_Pane):
    """设置窗口。常驻一个实例, 反复开关只做 orderFront_ / orderOut_。"""

    def initWithApp_appName_version_(self, app, name, version):
        self = objc.super(SettingsWindow, self).init()
        if self is None:
            return None
        self.app = app
        self.name = name or ""
        self.version = version or ""
        self._W, self._H = W, H              # 手算坐标用 (见 _Pane)
        self.c = {}                          # 控件登记表
        self._syncing = False
        self._n = 0
        self._focus_left = 0            # 窗口刚起来时还欠几次"抢焦点"
        self._disp_sig = None
        self._details = False
        self.page = "overview"          # 侧栏当前页 (overview/gestures/display/runtime)
        self._disp_wh = None            # 平板屏当前档位 (由 _sync_display 缓存, 侧栏/概览读它)
        self._extension_filter = 0      # 扩展页筛选: 0 全部 / 1 已安装 / 2 第三方工具
        self._disp_name = ""           # 「详情」开关: 计数行默认收起
        self._laid_perm_done = None     # 上次排版时权限齐没齐 (变了要整页重排)
        self._onboarding = None          # 启动引导覆盖层 (懒建)
        self._last_st = None            # 最后一次刷新看到的状态 (排版也用这份)
        self._build()
        return self

    # ---------------- 坐标: 见 _Pane ----------------
    @objc.python_method
    def _sec(self, v, text, y_top, note=None):
        """一行分组标题 (12pt semibold 次级色), 返回它下面第一行的起始 y。

        golden-gate: 分组靠「标题 + 间距」, 不再靠一层层圆角卡片 (那是网页仪表盘的做法)。
        """
        v.addSubview_(_label(text, self._r(M, y_top, 240, 16), size=12, bold=True,
                             color=_color("secondaryLabelColor")))
        if note:
            v.addSubview_(_label(note, self._r(CR - 300, y_top, 300, 16),
                                 size=11, dim=True, right=True))
        return y_top + 24        # 标题 16 + 与内容 8pt (heyimjames 4pt 栅格)

    # ---------------- 构建 ----------------
    @objc.python_method
    def _build(self):
        style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                 | NSWindowStyleMaskMiniaturizable)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, H), style, NSBackingStoreBuffered, False)
        self.win.setTitle_(self.name)
        # Keep WindowServer's standard opaque titlebar and traffic-light hit region.
        # Transparency belongs to the navigation material's contentView, not NSWindow.
        self.win.setOpaque_(True)
        self.win.setBackgroundColor_(NSColor.windowBackgroundColor())
        self.win.setTitlebarAppearsTransparent_(False)
        self.win.setReleasedWhenClosed_(False)   # 关掉不销毁: 下次还能开
        from AppKit import NSWindowDidResignKeyNotification, NSWindowWillCloseNotification
        from Foundation import NSNotificationCenter
        for notice in (NSWindowDidResignKeyNotification, NSWindowWillCloseNotification):
            NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
                self, "stopIconCheck:", notice, self.win)
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self, "closeSound:", NSWindowWillCloseNotification, self.win)
        NAV.observe(self)
        self.win.center()
        self._layout()
        # 高级选项窗口: 独立小窗。内容全在主窗口这类里算 frame 会牵动整页重排,
        # 而且「高级」本来就该离常用开关远一点。
        self.adv = AdvancedWindow.alloc().initWithOwner_(self)

    def stopNavigation_(self, notification):
        NAV.stop(self.win.contentView(), recursive=True)
        if "guide_pad" in self.c:
            self.c["guide_pad"].stop()
            self.c["guide_replay"].setHidden_(reduce_motion())
            scroll = self.c.get("settings_scroll")
            if isinstance(scroll, GUIDE.MDPKeyboardScroll):
                scroll.finish_jump()

    @objc.python_method
    def _relayout(self, animate=True):
        """Rebuild native controls immediately. Only user navigation moves the page."""
        if self._onboarding is not None and self._onboarding.intro_busy():
            return          # 品牌动画在播: 重建会把动画打断并直接跳到终态
        if self.page!="overview" or self._onboarding is not None:
            self._quick_active = False
            self._quick_text = ""
        if self.page != "keyboard":
            self.stopIconCheck_(None)
        if self.page != "display":
            SCALE.close(self)
        if self.page != "sound" and "sound_modes" in self.c:
            self.closeSound_(None)
            self._sound_selection = None
            self._sound_expanded = False
        v = self.win.contentView()
        # Theme changes and live updates rebuild the native views. Preserve a
        # top-relative position on the same page even when its height changes.
        self._settings_offset = 0.0
        prior = self.c.get("settings_scroll")
        if prior is not None and getattr(self, "_scroll_page", None) == self.page:
            visible = prior.documentVisibleRect()
            self._settings_offset = max(0, prior.documentView().frame().size.height
                                        - visible.size.height - visible.origin.y)
        self._market_offset = 0.0
        old_scroll = self.c.get("market_scroll")
        if self.page == "plugins" and old_scroll is not None:
            visible = old_scroll.contentView().bounds()
            self._market_offset = max(0.0, old_scroll.documentView().bounds().size.height
                                      - visible.size.height - visible.origin.y)
        change = NAV.begin(self, animate)
        if change:
            self._mount_page()
        else:
            v.setSubviews_([])
            self.c = {}
            self._layout()
        # Our window has a fixed content size. Don't force an intermediate
        # display pass while new views still contain placeholder labels.
        if abs(v.bounds().size.height-self._H) > .5:
            f = self.win.frame()
            delta = self._H-v.bounds().size.height
            self.win.setFrame_display_(NSMakeRect(f.origin.x, f.origin.y-delta,
                                                   f.size.width, f.size.height+delta), False)
        # ★重排完接着用**同一份状态**刷新: 这里若不带 st, 刷新会再去问一次引擎, 而引擎的
        #   真实状态可能和刚喂进来的不一致 (无头自检喂假状态时必现) —— 于是"权限完成态变了"
        #   再次成立, 又翻回上一版, 来回重排 (实测: 权限就绪那一版永远排不出来)。
        self.refresh(self._last_st or None, force=True)
        if change is not None and change.host == self._page_viewport:
            change.finish(self)

    @objc.python_method
    def _layout(self):
        """Create the shell once per appearance. Navigation replaces its page only."""
        v = self.win.contentView()
        self._H = H
        self._rendered_page = self._page_viewport = self._side_host = None
        self._fixed_controls = self._side_controls = None
        if self._onboarding is not None:
            self._onboarding.render(v, W, H)
            return True
        self._nav_reduced = _reduce_transparency()
        self._nav_material = "plain"
        v.addSubview_(_fill_view(self._r(0, 0, W, H), _page_bg(), ident="line"))
        bottom = H - STRIP_H
        deck = NAV.container(v, self._r(0, 0, W, bottom), "page-deck")
        self._page_viewport = NAV.container(deck, self._r(0, TOPBAR_H, W, bottom-TOPBAR_H),
                                            "page-viewport")
        self._toolbar(v)
        v.addSubview_(_line_view(self._r(0, bottom, W, 1)))
        v.addSubview_(_label("v%s · MIT License" % self.version, self._r(34, bottom + 11, 220, 16),
                             size=11, dim=True))
        self._nav_button(v, "help_diagnostics", "runtime", "questionmark.circle", "帮助与诊断",
                         W - 156, bottom + 4, 124, 28)
        self._fixed_controls = dict(self.c)
        self._mount_page()
        return True

    @objc.python_method
    def _mount_page(self):
        """Keep the top bar and sidebar alive, including first responder and tracking areas."""
        pane = self._page_viewport
        deck = pane.superview()
        self.c = dict(self._fixed_controls)
        self._laid_perm_done = self._perms_done()
        self._rendered_page = (self.page, bool(getattr(self, "_quick_active", False)))
        active = top_destination(self.page)
        for key, _, _ in TOP_TABS:
            button = self.c["tab_"+key]
            if bool(button.state()) != (key == active):
                self._mark_navigation(button, key == active)
        self.c["tab_selection"].setFrame_(self.c["tab_"+active].frame())
        bottom = H-STRIP_H
        if active == "settings":
            if self._side_host is None:
                # Leave one point for the native separator's antialiased edge.
                side = NAV.container(deck, self._r(0, 0, 210, bottom), "settings-sidebar")
                self._side_host = side
                side.addSubview_(_fill_view(self._r(0, 0, 208., bottom), _card_bg(), ident="line"))
                side.addSubview_(_line_view(self._r(208., 0, 1, bottom)))
                self._sidebar(side, TOPBAR_H, bottom-TOPBAR_H)
                self._side_controls = {k: b for k, b in self.c.items() if k not in self._fixed_controls}
            else:
                if self._side_host.superview() is None:
                    deck.addSubview_(self._side_host)
                self.c.update(self._side_controls)
                for key, button in self._side_controls.items():
                    if key.startswith("nav_") and bool(button.state()) != (button.key == self.page):
                        self._mark_navigation(button, button.key == self.page)
                selected, mark = self.c.get("nav_"+self.page), self.c.get("side_selection")
                if selected is not None and mark is not None:
                    mark.tint_key = self.page
                    mark.setFrame_(selected.frame())
                    mark.setNeedsDisplay_(True)
        elif self._side_host is not None and self._side_host.superview() is not None:
            NAV.stop(self._side_host, recursive=True)
            self._side_host.removeFromSuperview()
        self._page(pane, TOPBAR_H, bottom-TOPBAR_H)

    @objc.python_method
    def _mark_navigation(self, button, selected):
        NAV.stop(button)
        button.setState_(int(selected))
        w, h = button.bounds().size
        label = button.caption_view
        if button.tab:
            label.setFont_(NSFont.boldSystemFontOfSize_(13.) if selected else NSFont.systemFontOfSize_(13.))
            width = self._text_width(str(label.stringValue()), 13., selected)
            x = max(8., (w-23-width)/2)
            label.setFrame_(NSMakeRect(x+23, (h-19)/2, width+4, 19))
            if button.glyph is not None:
                button.glyph.setFrameOrigin_((x, (h-16)/2))
                button.glyph.setContentTintColor_(brand_color() if selected else _color("secondaryLabelColor"))
        elif button.sidebar:
            label.setFont_(NSFont.systemFontOfSize_weight_(13.5, .32 if selected else .06))
            if button.glyph is not None:
                button.glyph.setHidden_(not selected)
        button.setNeedsDisplay_(True)

    @objc.python_method
    def _nav_button(self, v, control, key, symbol, title, x, y, w, h, selected=False, shortcut=None):
        btn = _NavButton.alloc().initWithFrame_(self._r(x, y, w, h))
        btn.key = key
        btn.tab = control.startswith("tab_")
        btn.sidebar = control.startswith("nav_")
        btn.setTitle_("")
        btn.setBordered_(False)
        btn.setAccessibilityLabel_(title)
        btn.setTarget_(self)
        btn.setAction_("onNav:")
        if shortcut:
            btn.setKeyEquivalent_(shortcut)
            btn.setKeyEquivalentModifierMask_(1 << 20)
        if btn.sidebar:
            ART.tile(btn, NSMakeRect(10, (h-26)/2, 26, 26), symbol, key, 17)
            rect = NSMakeRect(43, (h-20)/2, w-65, 20)
            btn.glyph = _icon("chevron.right", 10, .35, ART.tint(key))
            if btn.glyph is not None:
                btn.glyph.setFrameOrigin_((w-21, (h-10)/2))
        else:
            rect = NSMakeRect(35, (h-19)/2, w-38, 19)
            btn.glyph = _icon(symbol, 16)
            if btn.glyph is not None:
                btn.glyph.setFrameOrigin_((11, (h-16)/2))
        btn.caption_view = _label(title, rect, size=13, bold=selected)
        if btn.glyph is not None:
            btn.addSubview_(btn.glyph)
        btn.addSubview_(btn.caption_view)
        if btn.tab or btn.sidebar:
            self._mark_navigation(btn, selected)
        v.addSubview_(btn)
        self.c[control] = btn
        return btn

    @objc.python_method
    def _toolbar(self, v):
        img = logo_view(logo_path())
        if img is not None:
            img.setFrame_(self._r(33, 10, 34, 34))
            v.addSubview_(img)
        v.addSubview_(_label(self.name, self._r(77, 17, 201, 20), size=14, bold=True))
        tab_w = 94
        tx = (W - tab_w * 3) / 2
        active = top_destination(self.page)
        track = _line2().colorWithAlphaComponent_(0.065 if _is_dark() else 0.055)
        bg = _fill_view(self._r(tx - 3, 8, 3 * tab_w + 6, 38), track, ident="line")
        bg.setWantsLayer_(True)
        bg.layer().setCornerRadius_(12.0)
        bg.layer().setMasksToBounds_(True)
        v.addSubview_(bg)
        for i, (key, icon, title) in enumerate(TOP_TABS):
            self._nav_button(v, "tab_" + key, "tab:" + key, icon, title,
                             tx + i * tab_w, 11, tab_w, 32, active == key, str(i + 1))
        self.c["tab_selection"] = NAV.marker(v, self.c["tab_"+active], self.c["tab_device"], "tab")
        self.c["toolbar_status"] = _label("", self._r(W - 238, 17, 164, 20),
                                            size=12, dim=True, right=True)
        v.addSubview_(self.c["toolbar_status"])
        btn = _IconButton.alloc().initWithFrame_(self._r(W - 65, 10, 32, 34))
        btn.setTitle_("")
        btn.setBordered_(False)
        btn.setAccessibilityLabel_("切换浅色或深色外观")
        btn.setToolTip_("切换浅色或深色外观")
        btn.setTarget_(self)
        btn.setAction_("onTheme:")
        icon = _icon("sun.max" if _is_dark() else "moon", 16)
        if icon is not None:
            icon.setFrame_(NSMakeRect(8, 9, 16, 16))
            btn.addSubview_(icon)
        v.addSubview_(btn)

    @objc.python_method
    def _sidebar(self, v, y0, h):
        edge = 208.0
        v.addSubview_(_label("设置", self._r(23, y0 + 21, 160, 29), size=23, bold=True))
        y = y0 + 68
        for group, pages_in_group in SETTINGS_GROUPS:
            v.addSubview_(_label(group, self._r(24, y, 140, 17), size=11.5, bold=True, dim=True))
            y += 23
            for key, icon, label in pages_in_group:
                self._nav_button(v, "nav_" + key, key, icon, label, 12, y, edge - 24, 40, self.page == key)
                y += 43
            y += 17
        selected = self.c.get("nav_"+self.page)
        if selected is not None:
            self.c["side_selection"] = NAV.marker(v, selected, self.c["nav_general"], "side")

    @objc.python_method
    def _page(self, v, y0, h):
        setting = top_destination(self.page) == "settings"
        pane_x = 209.0 if setting else 0.0
        x, w = pane_x + 34, W - pane_x - 68
        y = y0 + 20
        if self.page == "overview":
            self._page_overview(v, x, w, y)
        elif self.page == "plugins":
            self._page_plugins(v, x, w, y, y0 + h)
        elif self.page.startswith("plugin:"):
            self._page_plugin(self.page.split(":", 1)[1], v, x, w, y)
        else:
            # Settings retain the real AppKit controls. Scroll the pane as a unit.
            scroll_type = GUIDE.MDPKeyboardScroll if self.page == "keyboard" else NSScrollView
            scroll = scroll_type.alloc().initWithFrame_(self._r(pane_x, y0, W - pane_x, h))
            scroll.setDrawsBackground_(False)
            scroll.setHasVerticalScroller_(True)
            scroll.setAutohidesScrollers_(True)
            doc = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, W - pane_x, H))
            builders = {"gestures": self._page_gestures, "keyboard": self._page_keyboard,
                        "sound": self._page_sound,
                        "touch": self._page_touch,
                        "display": self._page_display, "runtime": self._page_runtime,
                        "general": self._page_general, "appearance": self._page_appearance,
                        "permissions": self._page_permissions}
            end = builders.get(self.page, self._page_general)(doc, 35, w, 23)
            height = max(end + 18, scroll.contentSize().height)
            for subview in doc.subviews():
                origin = subview.frame().origin
                subview.setFrameOrigin_((origin.x, origin.y + height - H))
            doc.setFrameSize_((scroll.contentSize().width, height))
            scroll.setDocumentView_(doc)
            v.addSubview_(scroll)
            clip = scroll.contentView()
            self._scroll_page = self.page
            clip.scrollToPoint_((0, max(0, height - clip.bounds().size.height
                                       - getattr(self, "_settings_offset", 0))))
            scroll.reflectScrolledClipView_(clip)
            self.c["settings_scroll"] = scroll

    @objc.python_method
    def _eyebrow(self, v, x, y, text):
        v.addSubview_(_label(text, self._r(x, y, 400, 14), size=10, bold=True,
                             color=brand_color()))
        return y + 14 + 10

    @objc.python_method
    def _settings_head(self, v, x, w, y, symbol, title, subtitle,
                       btn_title=None, btn_act=None, extra=None):
        """One clear heading. Its symbol already appears in the persistent sidebar."""
        inset = 250 if extra else 138 if btn_title else 0
        title_field = _label(title, self._r(x, y-2, w-inset, 32), size=25, bold=True)
        detail = _label(subtitle, self._r(x, y+33, w-inset, 19), size=12.5, dim=True)
        self.c.update(page_title=title_field, page_subtitle=detail)
        v.addSubview_(title_field)
        v.addSubview_(detail)
        if btn_title:
            self.c["head_btn"] = _button(btn_title, self._r(x+w-108, y+9, 108, 30),
                                         self, btn_act)
            v.addSubview_(self.c["head_btn"])
        if extra:
            key,label,selector = extra
            self.c[key] = _button(label,self._r(x+w-224,y+9,108,30),self,selector)
            v.addSubview_(self.c[key])
        return y + 68

    @objc.python_method
    def _page_head(self, v, x, w, y, title, subtitle, btn_title=None, btn_act=None):
        self.c["page_title"] = _label(title, self._r(x, y, w - 200, 36), size=28, bold=True)
        try:
            rf = NSFont.fontWithName_size_("SFProRounded-Bold", 28.0)
            if rf is not None:
                self.c["page_title"].setFont_(rf)
        except Exception:
            pass
        self.c["page_subtitle"] = _label(subtitle, self._r(x, y + 40, w - 140, 18), size=13,
                                          color=_color("secondaryLabelColor"))
        v.addSubview_(self.c["page_title"])
        v.addSubview_(self.c["page_subtitle"])
        if btn_title:
            self.c["head_btn"] = _button(btn_title, self._r(x + w - 108, y + 6, 108, 26),
                                         self, btn_act, small=True)
            v.addSubview_(self.c["head_btn"])
        return y + 40 + 18 + 14

    @objc.python_method
    def _page_overview(self, v, x, w, y):
        """设备工作台: 连接关系、显示器与两种独立输入能力。"""
        return WB.build(self, v, x, w, y)

    @objc.python_method
    def _page_general(self, v, x, w, y):
        return PR.build_general(self, v, x, w, y)

    @objc.python_method
    def _page_appearance(self, v, x, w, y):
        return PR.build_appearance(self, v, x, w, y)

    @objc.python_method
    def _page_permissions(self, v, x, w, y):
        return PR.build_permissions(self, v, x, w, y)

    @objc.python_method
    def _page_gestures(self, v, x, w, y):
        y = self._settings_head(v, x, w, y, "pencil.tip", "触控笔",
                                "导航手势与专业笔模式。", "恢复默认", "onResetBinds:")
        y = PR.build_pen_modes(self, v, x, w, y)
        if self.app.cfg.get("pro_pen") is True:
            y = PEN.build(self, v, x, w, y)
        self.c["mapping_title"] = self.c["page_title"]
        self.c["mapping_scope"] = self.c["page_subtitle"]
        # Keep bindings and the dependent scroll controls visible together.
        mark = set(v.subviews())
        left_w = 354
        right = x+left_w+14
        right_w = w-left_w-14
        top = self._section_label(v, x, y, "手势动作")
        self._section_label(v, right, y, "滚动")
        self._card(v, top, 256, x=x, w=left_w)
        self._card(v, top, 256, x=right, w=right_w)
        descs = {"tap": "笔尖轻点后抬起", "swipe": "笔尖快速划过",
                 "hold_swipe": "短暂停留后移动", "hold": "保持笔尖不动"}
        binds_now = HB.binds_from_cfg(self.app.cfg)
        for i, (g, title, _options, _default) in enumerate(BIND_ROWS):
            ry = top+i*64
            if i:
                v.addSubview_(_hline_view(self._r(x+16, ry, left_w-32, 1)))
            v.addSubview_(_label(title, self._r(x+16, ry+12, 126, 19), size=13.5, bold=True))
            v.addSubview_(_label(descs[g], self._r(x+16, ry+33, 126, 17), size=11.5, dim=True))
            btn = _GestureActionButton.alloc().initWithFrame_(self._r(x+149, ry+17, left_w-165, 30))
            btn.gesture = g
            btn.setTitle_(HB.action_title(g, binds_now.get(g)))
            btn.setBordered_(False)
            btn.setTarget_(self)
            btn.setAction_("onBindMenu:")
            btn.setTag_(i)
            btn.setAccessibilityLabel_("%s 的动作" % HB.gesture_title(g))
            self.c["bind_%s" % g] = btn
            v.addSubview_(btn)

        left, width = right+18, right_w-36
        v.addSubview_(_label("滚动方向", self._r(left, top+15, width, 20), size=13.5, bold=True))
        direction = direction_control(self._r(left, top+42, width, 30))
        direction.setTarget_(self)
        direction.setAction_("onNat:")
        self.c["nat"] = direction
        v.addSubview_(direction)
        v.addSubview_(_hline_view(self._r(left, top+87, width, 1)))
        v.addSubview_(_label("滚动速度", self._r(left, top+104, 108, 19), size=13.5, bold=True))
        self.c["gain_value"] = _label("", self._r(left+112, top+104, width-112, 19),
                                      size=12.5, bold=True, right=True, color=ART.tint("gestures"))
        v.addSubview_(self.c["gain_value"])
        gain = gain_control(self._r(left, top+136, width-72, 30))
        gain.setTarget_(self)
        gain.setAction_("onGain:")
        self.c["gain"] = gain
        v.addSubview_(gain)
        self.c["gain_default"] = _button("默认", self._r(left+width-62, top+135, 62, 27),
                                         self, "onGainDefault:", small=True)
        v.addSubview_(self.c["gain_default"])
        self._preview(v, "scroll_preview", self._r(left, top+182, width, 56))
        self._gest_views = [sv for sv in v.subviews() if sv not in mark]
        self._apply_gesture_lock()
        return top+256

    @objc.python_method
    def _page_keyboard(self, v, x, w, y):
        """悬浮键盘的触控板手势、滚动设置和功能键。"""
        y = self._settings_head(v, x, w, y, "keyboard", "悬浮键盘",
                                "选择手势查看操作方法，或跳转到键盘的功能键设置。",
                                "查看功能键", "onShowFunctionKeys:")

        def switch(rect, key, pref, label, action, tip):
            sw = _Switch.alloc().initWithFrame_(
                NSMakeRect(rect.origin.x, rect.origin.y + 2, 36, 22))
            sw.setBordered_(False)
            sw.setTitle_("")
            sw.setState_(1 if self.app.cfg.get(pref) is True else 0)
            sw.setTarget_(self)
            sw.setAction_(action)
            sw.setAccessibilityLabel_(label)
            sw.setToolTip_(tip)
            self.c[key] = sw
            return sw

        def check_focus(rect):
            button = _button("检查勿扰", rect, self, "onCheckFocus:", small=True)
            button.setToolTip_("打开控制中心，检查能否识别勿扰开关。不会切换专注模式。")
            self.c["check_focus"] = button
            return button

        def icon_check_row(parent, top, inner_w):
            self.c["icon_check_title"] = _label(
                "", self._r(x + 20, top + 11, inner_w - 132, 19), size=13.5, bold=True)
            self.c["icon_check_detail"] = _label(
                "", self._r(x + 20, top + 34, inner_w - 132, 17), size=11.5, dim=True)
            self.c["icon_check_button"] = _button(
                "开始检测", self._r(x + w - 133, top + 18, 113, 28), self, "onIconCheck:", small=True)
            for name in ("icon_check_title", "icon_check_detail", "icon_check_button"):
                parent.addSubview_(self.c[name])

        def zoom_hint(rect):
            # 提示收在捏合行内。开关变化时只切换可见性，保留滚动位置和焦点。
            width = rect.size.width
            hint = NSView.alloc().initWithFrame_(
                NSMakeRect(rect.origin.x, rect.origin.y, width, 42))
            hint.setHidden_(True)
            hint.addSubview_(_line_view(NSMakeRect(0, 5, 1, 32)))
            hint.addSubview_(_label("双指缩放时整个屏幕被放大？",
                                    NSMakeRect(16, 19, width - 160, 18), size=12.5, bold=True))
            hint.addSubview_(_label("关闭「配合修饰键使用滚动手势缩放」后，仍能在应用内缩放网页和图片。",
                                    NSMakeRect(16, 2, width - 160, 16), size=11.5, dim=True))
            button = _button("打开系统缩放设置…", NSMakeRect(width - 130, 8, 130, 26),
                             self.app, "actOpenZoomSettings:", small=True)
            button.setToolTip_("系统设置 → 无障碍 → 缩放")
            hint.addSubview_(button)
            self.c["scroll_zoom_hint"] = hint
            self.c["open_zoom_settings"] = button
            return hint

        def scroll_feel(parent, top, inner_w):
            right = x + 20 + inner_w
            modes = _TouchModeSegments.alloc().initWithFrame_(self._r(right-286, top+14, 224, 28))
            modes.setSegmentCount_(len(SCROLL.PROFILES))
            modes.setSegmentStyle_(5)
            modes.setTrackingMode_(0)
            for i, profile in enumerate(SCROLL.PROFILES.values()):
                modes.setLabel_forSegment_(profile.title, i)
                modes.setWidth_forSegment_(72, i)
            modes.setAccessibilityLabel_("双指滚动手感")
            modes.setTarget_(self)
            modes.setAction_("onScrollFeel:")
            self.c["smooth_profile"] = modes
            parent.addSubview_(modes)
            parent.addSubview_(switch(self._r(right-36, top+15, 36, 26), "smooth", "smooth_scroll",
                                      "平滑滚动", "onSmoothScroll:", "使平板传来的滚动更连贯"))

        def scroll_speed(parent, top, inner_w):
            right = x + 20 + inner_w
            speed = _ThresholdSlider.alloc().initWithFrame_(self._r(right-286, top+14, 154, 28))
            speed.setMinValue_(0)
            speed.setMaxValue_(len(SCROLL.SPEEDS)-1)
            speed.setNumberOfTickMarks_(len(SCROLL.SPEEDS))
            speed.setAllowsTickMarkValuesOnly_(True)
            speed.setContinuous_(False)
            speed.setAccessibilityLabel_("双指滚动速度")
            speed.setTarget_(self)
            speed.setAction_("onScrollFeel:")
            self.c["smooth_speed"] = speed
            self.c["smooth_value"] = _label("", self._r(right-130, top+18, 51, 19),
                                            size=12.5, bold=True, right=True)
            self.c["smooth_reset"] = _button("默认", self._r(right-62, top+14, 62, 27),
                                              self, "onScrollReset:", small=True)
            self.c["smooth_reset"].setToolTip_("恢复顺滑手感和 1× 速度")
            for key in ("smooth_speed", "smooth_value", "smooth_reset"):
                parent.addSubview_(self.c[key])

        y = self._group(v, x, y, w, [
            {"title": "平滑滚动", "desc": "精准适合细调位置，惯性适合浏览长网页。",
             "cw": 286, "full": scroll_feel},
            {"title": "双指滚动速度", "desc": "只调整悬浮键盘触控板，不影响触控笔和鼠标。",
             "cw": 286, "full": scroll_speed},
        ])
        y = GUIDE.build(self, v, x, w, y)
        # Keep the warning in the same slot so toggling system zoom never moves
        # the pointer target, the selected demonstration or the scrolled content.
        info = NSView.alloc().initWithFrame_(self._r(x, y+8, w, 42))
        v.addSubview_(info)
        self.c["gesture_limits"] = _label(
            "触控板不支持用力点按、智能缩放、旋转或四指及以上手势。",
            NSMakeRect(2, 13, w-4, 17), size=12, dim=True)
        info.addSubview_(self.c["gesture_limits"])
        info.addSubview_(zoom_hint(NSMakeRect(0, 0, w, 42)))
        y += 68
        y = self._section_label(v, x, y, "功能键")
        diagram = GUIDE.FunctionKeys.alloc().initWithFrame_(self._r(x, y, w, 66))
        diagram.setAccessibilityElement_(True)
        diagram.setAccessibilityRole_("AXImage")
        diagram.setAccessibilityLabel_("F1 到 F12，" + "、".join(diagram.labels))
        self.c["fn_diagram"] = diagram
        v.addSubview_(diagram)
        end = self._group(v, x, y+78, w, [
            {"h": 64, "full": icon_check_row},
            {"title": "用 Fn + F1–F6 触发图标功能",
             "desc": "单按 F1–F6 无反应时可开启。关闭时，Fn + F1–F12 发送标准功能键。",
             "cw": 40, "control": lambda r: switch(
                 r, "keyboard_fn_icons", "keyboard_fn_icons", "用 Fn + F1–F6 触发图标功能",
                 "onKeyboardFnIcons:", "仅影响小米悬浮键盘，带其他修饰键的组合仍按原样发送。")},
            {"title": "F1 / F2　降低 / 提高亮度",
             "desc": "优先调节 Mac 内建屏。无法调节时，只对已识别的小米平板画面做软件调光。"},
            {"title": "F3 / F4　麦克风静音 / 截屏",
             "desc": "切换默认输入设备的静音状态，或打开 Mac 截屏工具。"},
            {"title": "F5 / F6　Siri / 勿扰模式",
             "desc": "F6 通过控制中心切换勿扰。检查按钮只读取开关状态。",
             "cw": 98, "control": check_focus},
            {"title": "F7–F12　媒体与音量",
             "desc": "上一首、播放或暂停、下一首、静音、降低音量、提高音量。"},
        ], note="单按 F1–F6 需要配套新版模块。如果部分图标键没有响应，可以开启 Fn 备用组合。")
        self._refresh_icon_check()
        return end

    @objc.python_method
    def _refresh_icon_check(self):
        if "icon_check_button" not in self.c:
            return
        check = getattr(self.app, "icon_check", None)
        ready = bool(check and self.app.icon_check_ready())
        token, mask, fallback = check.snapshot() if check else (None, 0, False)
        if token is not None and not ready:
            check.stop()
            token = None
        active = token is not None
        self.c["fn_diagram"].update(active, mask)
        if active:
            title = "     ".join("F%d %s" % (i + 1, "✓" if mask & (1 << i) else "·") for i in range(6))
            if mask == 63:
                detail = "已收到全部六个图标键。结束检测后恢复图标功能。"
            elif fallback:
                detail = "检测到 Fn 备用组合，请松开 Fn 后单按图标键。"
            else:
                detail = "已收到 %d / 6 · 请单按图标键。离开此页或窗口时结束检测。" % mask.bit_count()
        else:
            title = "F1–F6 单按检测"
            detail = ("检测时只显示收到的图标键，不执行对应功能。" if ready else
                      "连接平板并开启桥接，确认已授权辅助功能与输入监控。")
        self.c["icon_check_title"].setStringValue_(title)
        self.c["icon_check_detail"].setStringValue_(detail)
        button = self.c["icon_check_button"]
        button.setTitle_("结束检测" if active else "开始检测")
        button.setEnabled_(ready)
        for key in ("keyboard_fn_icons", "check_focus"):
            if key in self.c:
                self.c[key].setEnabled_(not active)

    @objc.python_method
    def _section_label(self, v, x, y, title):
        v.addSubview_(_label(title, self._r(x, y, 320, 18), size=11, bold=True,
                             color=_color("secondaryLabelColor")))
        return y + 24

    @objc.python_method
    def _page_touch(self, v, x, w, y):
        y = self._settings_head(v, x, w, y, "hand.tap", "手指触控",
                                "选择手指手势的处理方式。触控笔可单独设置。")
        stage = ART.TouchRoute.alloc().initWithFrame_(self._r(x, y, w, 153))
        stage.setIdentifier_("bg")
        v.addSubview_(stage)
        self.c["route_preview"] = stage
        v.addSubview_(_label("当前输入", self._r(x+25, y+27, 180, 18),
                             size=12, bold=True, color=ART.tint("touch")))
        for key, top, height, size in (("touch_actual", 51, 32, 21), ("touch_guide", 94, 36, 12.5)):
            field = _label("", self._r(x+25, y+top, w-296, height), size=size,
                           bold=key == "touch_actual", dim=key == "touch_guide")
            self.c[key] = field
            v.addSubview_(field)

        y = self._section_label(v, x, y+174, "触控方式")
        self._card(v, y, 114, x=x, w=w)
        seg = _TouchModeSegments.alloc().initWithFrame_(self._r(x+18, y+13, w-36, 32))
        self.c["touch_mode"] = seg
        seg.setSegmentCount_(3)
        seg.setTrackingMode_(0)
        seg.setSegmentStyle_(5)
        for i, (title, icon, detail) in enumerate((
                ("自动 · 推荐", "sparkles", "根据系统和接口选择"),
                ("原生触控", "hand.tap", "由 macOS 处理手势"),
                ("兼容模拟", "cursorarrow", "将触控转换为鼠标操作"))):
            seg.setLabel_forSegment_(title, i)
            seg.setWidth_forSegment_((w-36)/3, i)
            image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(icon, title)
            if image:
                seg.setImage_forSegment_(image, i)
            hint = _label(detail, self._r(x+18+i*(w-36)/3, y+51, (w-36)/3, 18), size=12, dim=True)
            hint.setAlignment_(1)
            v.addSubview_(hint)
        seg.setTarget_(self)
        seg.setAction_("onNativeTouch:")
        seg.setAccessibilityLabel_("触控方式")
        seg.setToolTip_("自动模式根据系统和接口选择。原生触控无响应时不会自动切换。")
        v.addSubview_(seg)
        v.addSubview_(_hline_view(self._r(x+18, y+77, w-36, 1)))
        self.c["touch_reason"] = _label("", self._r(x+19, y+86, w-38, 18), size=12, dim=True)
        v.addSubview_(self.c["touch_reason"])

        y = self._section_label(v, x, y+135, "触控设置")
        self._card(v, y, 132, x=x, w=w)
        for i, (symbol, title, detail) in enumerate((
                ("hand.tap", "接收手指触控", "控制触摸接口的接入，不改变系统手势设置。"),
                ("gearshape", "系统触控手势", "使用原生触控时，请在 macOS 中开启手指手势。"))):
            top = y+i*66
            ART.tile(v, self._r(x+17, top+17, 32, 32), symbol, "touch" if not i else "general", 18)
            v.addSubview_(_label(title, self._r(x+62, top+13, w-214, 19), size=13.5, bold=True))
            v.addSubview_(_label(detail, self._r(x+62, top+34, w-214, 18), size=12, dim=True))
        v.addSubview_(_hline_view(self._r(x+62, y+66, w-80, 1)))
        sw = _Switch.alloc().initWithFrame_(self._r(x+w-54, y+22, 36, 22))
        sw.setTarget_(self)
        sw.setAction_("onEnhanced:")
        sw.setAccessibilityLabel_("接收手指触控")
        self.c["enhanced"] = sw
        v.addSubview_(sw)
        self.c["disp_settings_btn"] = _button("打开设置", self._r(x+w-114, y+84, 96, 30),
                                              self, "onOpenDispSettings:")
        v.addSubview_(self.c["disp_settings_btn"])
        return y+132

    @objc.python_method
    def _page_sound(self, v, x, w, y):
        return SOUND_PAGE.build(self, v, x, w, y)

    @objc.python_method
    def _page_display(self, v, x, w, y):
        # 进这一页先同步一次档位缓存(31ms), 免得下拉停在「正在扫描…」等下一次 tick
        try:
            self.app._sync_display(force=True)
        except Exception:
            pass
        y = self._settings_head(v, x, w, y, "display", "显示器",
                                "调整平板画面、触控位置和声音输出。",
                                "重新扫描", "onDispRescan:")
        return PANEL.build_sections(self, v, x, w, y, DISPLAY_UI.build_screen)

    def onDisplaySection_(self, sender):
        index = int(sender.selectedSegment())
        if sender == self.c.get("display_sections") and index in range(3):
            NAV.section(self.c["display_area"], self._display_section, index)
            PANEL.select_section(self, index)

    _TILE_TINTS = {
        "touchport": ((0.18, 0.46, 0.83), "rectangle.on.rectangle"),
        "touchink": ((0.87, 0.30, 0.20), "pencil.tip"),
        "touchstage": ((0.37, 0.32, 0.78), "rectangle.on.rectangle"),
        "touchtrace": ((0.03, 0.49, 0.47), "square.on.square"),
        "touchview": ((0.1, 0.4, 0.77), "macwindow.on.rectangle"),
        "touchproof": ((0.61, 0.29, 0.68), "square.split.2x1"),
        "touchmeasure": ((0.02, 0.47, 0.38), "ruler"),
        "touchcanvas": ((0.93, 0.42, 0.35), "note.text"),
        "touchkeys": ((0.30, 0.45, 0.80), "keyboard"),
        "touchbar": ((0.45, 0.35, 0.70), "slider.horizontal.3"),
        "aiworkshop": ((0.16, 0.52, 0.55), "sparkles"),
    }

    @objc.python_method
    def _plugin_tile(self, pid, meta, size=54.0):
        """设计稿的 54pt 图标块: 淡色底 + 系统符号; 有预览图时点按放大。"""
        try:
            rgb, symbol = self._TILE_TINTS.get(
                pid, ((0.42, 0.45, 0.50), meta.get("symbol") or "puzzlepiece.extension"))
            if meta.get("symbol"):
                symbol = meta["symbol"]
            tint = NSColor.colorWithCalibratedRed_green_blue_alpha_(rgb[0], rgb[1], rgb[2], 1.0)
            dark = _is_dark()
            # 深色下把图标块压回卡片层级：不能用固定 50% 白高光，否则整块发灰。
            symbol_tint = tint.blendedColorWithFraction_ofColor_(
                0.38, NSColor.whiteColor()) if dark else tint
            btn = _FirstMouseButton.alloc().initWithFrame_(NSMakeRect(0, 0, size, size))
            btn.setTitle_("")
            btn.setBordered_(False)
            btn.setWantsLayer_(True)
            btn.layer().setCornerRadius_(13.0)
            btn.layer().setMasksToBounds_(True)
            btn.layer().setBackgroundColor_(
                tint.colorWithAlphaComponent_(0.28 if dark else 0.13).CGColor())
            if dark:
                btn.layer().setBorderWidth_(0.8)
                btn.layer().setBorderColor_(
                    NSColor.whiteColor().colorWithAlphaComponent_(0.10).CGColor())
            try:
                from Quartz import CAGradientLayer
                grad = CAGradientLayer.layer()
                grad.setFrame_(NSMakeRect(0, 0, size, size))
                if dark:
                    grad.setColors_([NSColor.whiteColor().colorWithAlphaComponent_(0.10).CGColor(),
                                     tint.colorWithAlphaComponent_(0.06).CGColor()])
                else:
                    grad.setColors_([NSColor.whiteColor().colorWithAlphaComponent_(0.5).CGColor(),
                                     tint.colorWithAlphaComponent_(0.10).CGColor()])
                btn.layer().insertSublayer_atIndex_(grad, 0)
            except Exception:
                pass
            img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, None)
            if img is not None:
                try:
                    from AppKit import NSImageSymbolConfiguration
                    img = img.imageWithSymbolConfiguration_(
                        NSImageSymbolConfiguration.configurationWithPointSize_weight_(24.0, 0.3))
                except Exception:
                    pass
                iv = NSImageView.alloc().initWithFrame_(
                    NSMakeRect((size - 26) / 2, (size - 26) / 2, 26, 26))
                iv.setImage_(img)
                iv.setContentTintColor_(symbol_tint)
                iv.setAccessibilityElement_(False)
                btn.addSubview_(iv)
            try:
                import plugin_icons
                has_preview = pid in plugin_icons.ICONS
            except Exception:
                has_preview = False
            if has_preview:
                btn.setTarget_(self)
                btn.setAction_("onPluginPreview:")
                btn.setRepresentedObject_(pid)
                btn.setToolTip_("查看界面预览")
            return btn
        except Exception:
            return None

    @objc.python_method
    def _plugin_icon(self, pid, w=96.0, h=64.0):
        """插件图片：优先用打包进来的真实预览图，取不到退回 SF Symbol。"""
        try:
            import base64
            import plugin_icons
            raw = plugin_icons.ICONS.get(pid)
            if raw:
                img = NSImage.alloc().initWithData_(base64.b64decode(raw))
                if img is not None:
                    b = _FirstMouseButton.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
                    b.setImage_(img)
                    b.setImagePosition_(1)      # 只显示图片
                    b.setImageScaling_(3)       # 等比缩放到按钮大小, 别溢出压到文字
                    b.setBordered_(False)
                    b.setTitle_("")
                    b.setToolTip_("点击放大预览")
                    b.setTarget_(self)
                    b.setAction_("onPluginPreview:")
                    b.setRepresentedObject_(pid)
                    return b
        except Exception:
            pass
        try:
            import dptouch_plugin as PLUG
            meta = PLUG.get(pid)
        except Exception:
            meta = {}
        return _icon(meta.get("symbol") or "puzzlepiece.extension", h * 0.62)

    @objc.python_method
    def _page_plugin(self, pid, v, x, w, y):
        """把插件声明的页嵌进内容区；坐标由宿主换算，插件只按本地坐标画。"""
        avail = max(120.0, self._H - y - STRIP_H - 18.0)
        box = _PageBox.alloc().initWithFrame_(self._r(x, y, w, avail))
        box.setIdentifier_("plugin-page")
        v.addSubview_(box)
        try:
            ctl = self.app.plugin_controller(pid)
            ctl.build_page(box, w, avail)
        except Exception as e:
            try:
                self.app.log("插件页构建失败(%s): %r" % (pid, e))
            except Exception:
                pass
            box.addSubview_(_label("插件页加载失败：%r" % (e,),
                                   NSMakeRect(0, 0, w, 40), size=12,
                                   color=_color("systemRedColor")))
        return y + avail

    @objc.python_method
    def _extensions_head(self, v, x, w, y):
        self.c["page_title"] = _label("扩展", self._r(x, y-1, 220, 33), size=25, bold=True)
        v.addSubview_(self.c["page_title"])
        v.addSubview_(_label("按需安装插件。点按缩略图可以查看界面。",
                             self._r(x, y+36, w-280, 20), size=12.5, dim=True))
        v.addSubview_(_label("已安装", self._r(x+w-213, y+16, 54, 19), size=12, dim=True))
        self.c["extension_total"] = _label("0", self._r(x+w-158, y+15, 36, 20),
                                            size=13, bold=True)
        v.addSubview_(self.c["extension_total"])
        self.c["head_btn"] = _button("检查更新", self._r(x+w-113, y+9, 113, 31),
                                     self, "onMarketCheck:")
        self.c["head_btn"].setToolTip_("检查已安装插件的独立仓库，不自动下载")
        self._market_check_status()
        v.addSubview_(self.c["head_btn"])
        return y+66

    @objc.python_method
    def _market_check_status(self):
        button = self.c.get("head_btn")
        if button is not None:
            busy = getattr(self.app, "_plug_busy", "")
            button.setTitle_("正在检查…" if busy == "updates" else "检查更新")
            button.setEnabled_(not busy)

    @objc.python_method
    def _page_plugins(self, v, x, w, y, bottom):
        """Keep search, the selected filter and the native first responder in place."""
        from AppKit import NSSearchField
        y = self._extensions_head(v, x, w, y)
        active = getattr(self, "_extension_filter", 0)
        for i, (title, dx, size) in enumerate((("全部", 0, 67), ("已安装", 75, 83), ("第三方工具", 166, 106))):
            button = _FilterButton.alloc().initWithFrame_(self._r(x+dx, y, size, 32))
            button.setButtonType_(NSButtonTypeMomentaryChange)
            button.setBordered_(False)
            button.setTitle_(title)
            button.setFont_(NSFont.systemFontOfSize_weight_(13, .32 if active == i else .05))
            button.setState_(int(active == i))
            button.setAccessibilitySelected_(active == i)
            button.setTarget_(self)
            button.setAction_("onExtensionFilter:")
            button.setTag_(i)
            v.addSubview_(button)
            self.c["extension_filter_%d" % i] = button
        self.c["filter_selection"] = NAV.marker(v, self.c["extension_filter_%d" % active],
                                                 self.c["extension_filter_0"], "filter")
        search = NSSearchField.alloc().initWithFrame_(self._r(x+w-223, y+1, 223, 29))
        search.setPlaceholderString_("搜索扩展")
        search.setAccessibilityLabel_("在当前分类搜索扩展")
        search.setStringValue_(getattr(self, "_extension_query", ""))
        search.setSendsSearchStringImmediately_(True)
        search.setTarget_(self)
        search.setAction_("onExtensionSearch:")
        self.c["extension_search"] = search
        v.addSubview_(search)
        y += 44
        v.addSubview_(_line_view(self._r(x, y, w, 1)))
        scroll = NSScrollView.alloc().initWithFrame_(self._r(x-6, y+1, w+28, bottom-y-1))
        scroll.setDrawsBackground_(False)
        scroll.setHasVerticalScroller_(True)
        scroll.setAutohidesScrollers_(True)
        v.addSubview_(scroll)
        self.c["market_scroll"] = scroll
        self._gallery_width = w
        self._refresh_gallery(getattr(self, "_market_offset", 0.0))

    @objc.python_method
    def _refresh_gallery(self, offset=0.0):
        import dptouch_gallery as gallery
        scroll = self.c.get("market_scroll")
        if scroll is None:
            return
        for key in tuple(self.c):
            if key.startswith("mk_"):
                self.c.pop(key)
        width = scroll.contentSize().width
        doc = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, width, self._H))
        end = gallery.render(self, doc, 6, self._gallery_width, 13)
        height = max(end, scroll.contentSize().height)
        for row in doc.subviews():
            origin = row.frame().origin
            row.setFrameOrigin_((origin.x, origin.y+height-self._H))
        doc.setFrameSize_((width, height))
        scroll.setDocumentView_(doc)
        clip = scroll.contentView()
        clip.scrollToPoint_((0, max(0.0, height-clip.bounds().size.height-offset)))
        scroll.reflectScrolledClipView_(clip)

    def onExtensionSearch_(self, sender):
        if sender == self.c.get("extension_search"):
            self._extension_query = str(sender.stringValue())
            NAV.stop(self.c.get("market_scroll"))
            self._refresh_gallery()

    def onClearExtensionSearch_(self, sender):
        search = self.c.get("extension_search")
        if search is not None:
            search.setStringValue_("")
            self.onExtensionSearch_(search)
            self.win.makeFirstResponder_(search)

    @objc.python_method
    def _extension_group(self, v, x, w, y, title, count):
        width = self._text_width(title, 13.5, True)
        # NSTextField 的 cell 左右各有内边距, 只给 +2 会把最后一个汉字截掉
        # (实测「已安装」→「已安」、「第三方工具」→「第三方工」)。留 16pt。
        label = _label(title, self._r(x, y + 4, max(20.0, width + 16), 18), size=13.5, bold=True)
        v.addSubview_(label)
        v.addSubview_(_label(str(count), self._r(x + width + 20, y + 6, 40, 16),
                             size=11, dim=True))
        return y + 30

    @objc.python_method
    def _extension_row_actions(self, v, x, w, y, pid, rec, shown, local):
        """右对齐的一排操作: 打开 / 更新 / ⋯ 或 安装 / ↗。"""
        import dptouch_plugin as PLUG
        right = x + w
        menu = _IconButton.alloc().initWithFrame_(self._r(right - 30, y + 33, 30, 30))
        menu.setTitle_("")
        menu.setBordered_(False)
        menu.setToolTip_("更多操作")
        menu.setAccessibilityLabel_("更多操作")
        ic = _icon("ellipsis", 14)
        if ic is not None:
            ic.setFrame_(NSMakeRect(8, 8, 14, 14))
            menu.addSubview_(ic)
        if rec:
            menu.setTarget_(self)
            menu.setAction_("onMarketMenuPid:")
            menu.setRepresentedObject_(pid)
            self.c["mk_%s_del" % pid] = menu
            v.addSubview_(menu)
            if PLUG.display_plugin(pid) and not PLUG.display_ready(pid, rec):
                update_x = right - 38 - 74
                update = _button("更新", self._r(update_x, y + 33, 74, 30), self,
                                 "onMarketUpdatePid:", small=True, dark=True)
                update.setRepresentedObject_(pid)
                self.c["mk_%s_main" % pid] = update
                v.addSubview_(update)
                return update_x
            if not local:
                upd = _button("更新", self._r(right - 30 - 8 - 62, y + 33, 62, 30),
                              self, "onMarketUpdatePid:", small=True, dark=True)
                upd.setRepresentedObject_(pid)
                self.c["mk_%s_upd" % pid] = upd
                v.addSubview_(upd)
                open_x = right - 30 - 8 - 62 - 8 - 64
            else:
                open_x = right - 30 - 8 - 64
            main = _button("收起" if shown else "打开", self._r(open_x, y + 33, 64, 30),
                           self, "onMarketTogglePid:", small=True)
            main.setRepresentedObject_(pid)
            self.c["mk_%s_main" % pid] = main
            v.addSubview_(main)
            return open_x
        # 未安装: 安装 (ink) + 发行页图标
        link = _IconButton.alloc().initWithFrame_(self._r(right - 30, y + 33, 30, 30))
        link.setTitle_("")
        link.setBordered_(False)
        link.setToolTip_("打开项目主页")
        link.setAccessibilityLabel_("打开项目主页")
        ic = _icon("arrow.up.right", 13)
        if ic is not None:
            ic.setFrame_(NSMakeRect(8, 8, 13, 13))
            link.addSubview_(ic)
        link.setTarget_(self)
        link.setAction_("onMarketOpenPid:")
        link.setRepresentedObject_(pid)
        self.c["mk_%s_open" % pid] = link
        v.addSubview_(link)
        install_x = right - 30 - 8 - 74
        install = _button("安装", self._r(install_x, y + 33, 74, 30), self,
                          "onMarketInstallPid:", small=True, dark=True)
        install.setRepresentedObject_(pid)
        self.c["mk_%s_main" % pid] = install
        v.addSubview_(install)
        return install_x

    @objc.python_method
    def _plugin_status(self, meta, rec):
        import dptouch_plugin as PLUG
        pending = getattr(self.app, "_plug_pending", None) or {}
        busy = getattr(self.app, "_plug_busy", "") if pending.get("pid") == meta["id"] else ""
        if busy == "check":
            return "正在检查…", ART.tint("brand")
        if busy == "install":
            return ("正在更新…" if rec else "正在安装…"), ART.tint("brand")
        if rec and PLUG.display_plugin(meta["id"]) and not PLUG.display_ready(meta["id"], rec):
            return "请更新插件", ART.tint("display")
        if rec:
            if PLUG.restart_required(meta["id"], rec):
                return "重启后生效", ART.tint("display")
            if meta.get("source") == "local":
                return "本地插件", ART.tint("permissions")
            remote = getattr(self.app, "_plug_versions", {}).get(meta["id"])
            if remote and PLUG.is_newer(remote, rec.get("version")):
                return "可更新至 " + remote, ART.tint("brand")
            return "已安装  ·  %s" % rec.get("version", "?"), ART.tint("permissions")
        return "未安装", _color("secondaryLabelColor")

    @objc.python_method
    def _market_tool(self, v, x, w, y, meta):
        tid = meta["id"]
        link = meta.get("kind") == "link"
        busy = getattr(self.app, "_tool_busy", "") == tid
        done, total = getattr(self.app, "_tool_progress", (0, 0))
        self._card(v, y, 113, x=x, w=w)
        tile = self._shot_button(meta["shot"], tid, 112, 78) if meta.get("shot") else None
        if tile is not None:
            tile.setFrame_(self._r(x+15, y+17, 112, 78))
            tile.setAccessibilityLabel_("预览"+meta["name"])
        else:
            tile = self._tool_icon(tid, 70) or self._plugin_tile(tid, meta, 70)
            if tile:
                tile.setFrame_(self._r(x+36, y+21, 70, 70))
        if tile is not None:
            v.addSubview_(tile)
        tx, width = x+144, w-391
        title_w = min(self._text_width(meta["name"], 15, True)+8, width-78)
        v.addSubview_(_label(meta["name"], self._r(tx, y+19, title_w, 23), size=15, bold=True))
        tag = self._tag_badge(meta.get("tag") or "")
        if tag:
            tag.setFrame_(self._r(tx+title_w+6, y+21, 64, 18))
            v.addSubview_(tag)
        font = NSFont.systemFontOfSize_(12)
        for i, value in enumerate(self._split_two(meta["blurb"], font, width-8)):
            line = _label(value, self._r(tx, y+48+i*20, width, 19), size=12, dim=True)
            line.setToolTip_(meta["blurb"])
            v.addSubview_(line)
        progress = "下载中 %d%%" % int(done*100/total) if busy and total else "下载中…" if busy else "下载"
        actions = (("rel", "发行页 ↗", "onToolRelease:"), ("main", "项目主页", "onToolOpen:")) if link else (
                   ("site", "官网 ↗", "onToolOpen:"), ("dl", progress, "onToolDownload:"))
        for idx, (key, title, action) in enumerate(actions):
            button = _button(title, self._r(x+w-219+idx*104, y+41, 96, 31), self, action,
                             dark=key == "dl")
            button.setRepresentedObject_(tid)
            button.setEnabled_(not (key == "dl" and busy))
            button.setAccessibilityHelp_(meta["name"])
            self.c["mk_%s_%s" % (tid, key)] = button
            v.addSubview_(button)
        return y+126

    @objc.python_method
    def _page_runtime(self, v, x, w, y):
        y = self._settings_head(v, x, w, y, "waveform.path", "诊断",
                                "查看输入状态，检查触点或排查连接问题。", "查看日志", "onLog:",
                                extra=("input_check","触控检查…","onInputCheck:"))
        plate = ART.StatusPlate.alloc().initWithFrame_(self._r(x, y, w, 147))
        plate.kind = "input"
        plate.setIdentifier_("bg")
        v.addSubview_(plate)
        self.c["diag_plate"] = plate
        self.c["diag_state"] = _label("", self._r(x+24, y+19, w-190, 28), size=20, bold=True)
        self.c["diag_touch"] = _label("", self._r(x+24, y+51, w-190, 19), size=12.5, dim=True)
        v.addSubview_(self.c["diag_state"])
        v.addSubview_(self.c["diag_touch"])
        self.c["link_check"] = _button("接线回放…",self._r(x+w-132,y+28,110,32),
                                       self,"onConnectionCheck:")
        self.c["link_check"].setToolTip_("观察三分钟内屏幕、手指、笔与输入服务的变化")
        v.addSubview_(self.c["link_check"])
        for i, (key, title) in enumerate((("events", "输入事件"), ("click", "点击"),
                                          ("drag", "拖移"), ("scroll", "滚动"))):
            dx = x+24+i*121
            count = _label("0", self._r(dx, y+82, 116, 23), size=16, bold=True)
            count.setFont_(NSFont.monospacedDigitSystemFontOfSize_weight_(16, .3))
            count.setAccessibilityLabel_(title)
            self.c["diag_count_"+key] = count
            v.addSubview_(count)
            v.addSubview_(_label(title, self._r(dx, y+108, 112, 18), size=11.5, dim=True))

        y = self._section_label(v, x, y+165, "排查工具")
        self._card(v, y, 134, x=x, w=w)
        self._card(v, y+174, 134, x=x, w=w)
        self._section_label(v, x, y+151, "更多选项")
        for idx, (key, symbol, color, title, desc, action, button_title) in enumerate((
                ("viz", "hand.tap", "touch", "触控可视化", "实时显示触点和笔尖位置。在本应用内查看时，轨迹可能略有延迟。",
                 "onTouchViz:", None),
                ("debug", "doc.text.magnifyingglass", "runtime", "详细日志", "记录设备识别与输入映射信息，排查完成后可关闭。",
                 "onDebug:", None),
                ("adv", "slider.horizontal.3", "display", "高级选项", "调整光标基准屏、停留时长和设备兼容性。",
                 "onAdvanced:", "查看选项"),
                ("onboarding", "book", "appearance", "启动引导", "重新查看授权步骤、连接方法和使用说明。",
                 "onOnboarding:", "打开引导"))):
            top = y+idx*67+(40 if idx >= 2 else 0)
            if idx % 2:
                v.addSubview_(_hline_view(self._r(x+62, top, w-80, 1)))
            ART.tile(v, self._r(x+17, top+17, 32, 32), symbol, color, 18)
            v.addSubview_(_label(title, self._r(x+62, top+14, w-242, 19), size=13.5, bold=True))
            hint = _label(desc, self._r(x+62, top+35, w-242, 18), size=12, dim=True)
            v.addSubview_(hint)
            if key == "adv":
                self.c["adv_hint"] = hint
            if button_title:
                button = _button(button_title, self._r(x+w-118, top+18, 100, 30), self, action)
            else:
                button = _Switch.alloc().initWithFrame_(self._r(x+w-54, top+22, 36, 22))
                button.setTarget_(self)
                button.setAction_(action)
                button.setAccessibilityLabel_(title)
                button.setAccessibilityHelp_(desc)
                if key == "viz":
                    button.setState_(int(bool(getattr(getattr(self.app, "_viz", None), "is_on", False))))
                else:
                    self._preview(v, "state_debug", self._r(x+w-153, top+18, 84, 30))
            self.c[key] = button
            v.addSubview_(button)
        return y+308

    @objc.python_method
    def _refresh_runtime(self, st):
        if not self.app.enabled:
            status, title, hint = "waiting", "输入桥接已暂停", "在「通用」中启用输入桥接。"
        elif not st.get("ax") or st.get("rc", 0) != 0:
            status, title, hint = "attention", "输入尚不可用", "请在「权限」中检查辅助功能和输入监控。"
        elif not st.get("running"):
            status, title, hint = "waiting", "输入服务未运行", "如已完成授权，请重新启动应用。"
        elif not st.get("devices"):
            status, title, hint = "waiting", "等待连接平板", "检查 USB-C 数据连接和平板侧模块。"
        else:
            status, title = "ready", "输入桥接运行中"
            mode = self.app.cfg.get("input_mode")
            hint = ("已排除手指接口" if mode=="pen" else
                    "已识别触摸屏接口" if st.get("touch_iface") else "未检测到触摸屏接口")
            pen = (st["pen_interfaces"]==(1,1) if "pen_interfaces" in st else st.get("pro_pen_ready"))
            hint += "  ·  " + ("已排除笔接口" if mode=="touch" else "已识别笔接口" if pen else "笔接口未确认")
        self.c["diag_plate"].update(status)
        self.c["diag_state"].setStringValue_(title)
        self.c["diag_touch"].setStringValue_(hint)
        for key in ("events", "click", "drag", "scroll"):
            field = self.c["diag_count_"+key]
            value = str(int(st.get(key) or 0))
            field.setToolTip_(value)
            field.setStringValue_(value if len(value) <= 10 else value[:9]+"+")

    # ---------------- 交互: 切页 / 外观 / 详情 / 提示条 ----------------
    # ---------------- 插件与工具 ----------------
    def onPluginPreview_(self, sender):
        from dptouch_gallery import preview_panel
        panel = preview_panel(self, sender.representedObject())
        if panel is not None:
            previous = getattr(self, "_preview_win", None)
            if previous is not None:
                previous.orderOut_(None)
            self._preview_win = panel
            panel.makeKeyAndOrderFront_(None)


    def onMarketInstallPid_(self, sender):
        self.app.actPluginInstall_(sender.representedObject())
        self._market_later_()

    def onMarketUpdatePid_(self, sender):
        self.app.actPluginUpdate_(sender.representedObject())
        self._market_later_()

    def onMarketTogglePid_(self, sender):
        self.app.actPluginToggle_(sender.representedObject())

    def onMarketUninstallPid_(self, sender):
        self.app.actPluginUninstall_(sender.representedObject())
        self._market_later_()

    @objc.python_method
    def _tool_icon(self, tid, size=64.0):
        """外部工具图标：优先用打包进来的官方 App 图标，取不到退回 SF Symbol。"""
        try:
            import base64
            import tool_icons
            raw = tool_icons.ICONS.get(tid)
            if raw:
                img = NSImage.alloc().initWithData_(base64.b64decode(raw))
                if img is not None:
                    iv = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, size, size))
                    iv.setImage_(img)
                    iv.setImageScaling_(3)
                    return iv
        except Exception:
            pass
        return None

    @objc.python_method
    def _shot_button(self, rel, tid, w=96.0, h=64.0):
        """缩略图做成无边框按钮：点按放大。"""
        try:
            img = NSImage.alloc().initWithContentsOfFile_(asset_path(rel))
            if img is None:
                return None
            b = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
            b.setBordered_(False)
            b.setTitle_("")
            b.setImage_(img)
            b.setImageScaling_(3)
            b.setTarget_(self)
            b.setAction_("onToolShot:")
            b.setRepresentedObject_(tid)
            b.setToolTip_("点击放大")
            b.setWantsLayer_(True)
            try:
                b.layer().setCornerRadius_(10.0)
                b.layer().setMasksToBounds_(True)
            except Exception:
                pass
            return b
        except Exception:
            return None

    @objc.python_method
    def _tool_shot(self, rel, w=96.0, h=64.0):
        """外部工具运行截图：仓库 assets/ 下，打包后在 _MEIPASS/assets 下。"""
        try:
            import sys as _sys
            if getattr(_sys, "frozen", False):
                base = getattr(_sys, "_MEIPASS", os.path.dirname(_sys.executable))
            else:
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            path = os.path.join(base, rel)
            img = NSImage.alloc().initWithContentsOfFile_(path)
            if img is None:
                return None
            iv = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
            iv.setImage_(img)
            iv.setImageScaling_(3)
            iv.setWantsLayer_(True)
            try:
                iv.layer().setCornerRadius_(10.0)
                iv.layer().setMasksToBounds_(True)
            except Exception:
                pass
            return iv
        except Exception:
            return None

    @objc.python_method
    def _symbol_icon(self, name, w=64.0, h=64.0):
        try:
            from AppKit import NSImageSymbolConfiguration
            img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
            if img is None:
                return None
            cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(34.0, 0.3)
            img = img.imageWithSymbolConfiguration_(cfg)
            iv = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
            iv.setImage_(img)
            iv.setImageScaling_(3)
            return iv
        except Exception:
            return None

    @objc.python_method
    def _text_width(self, text, size=15.0, bold=False):
        try:
            f = (NSFont.boldSystemFontOfSize_(size) if bold
                 else NSFont.systemFontOfSize_(size))
            s = NSAttributedString.alloc().initWithString_attributes_(
                text, {NSFontAttributeName: f})
            return float(s.size().width)
        except Exception:
            return len(text) * size * 0.6

    def _split_two(self, text, font, width):
        """按实际字宽折成最多两行; 两行还放不下就第二行省略号。"""
        text = str(text or "")
        if measure(text, font) <= width:
            return [text]
        lo, hi = 1, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if measure(text[:mid], font) <= width:
                lo = mid
            else:
                hi = mid - 1
        # Keep a short English name or file format together at a line break.
        import re
        suffix = re.search(r"[A-Za-z0-9_./+-]+$", text[:lo])
        if suffix and suffix.start() > 0 and re.match(r"[A-Za-z0-9_./+-]", text[lo:]):
            lo = suffix.start()
        if lo > 1 and text[lo:lo+1] in ("，", "。", "、", "）", "！", "？"):
            lo -= 1
        first, rest = text[:lo].rstrip(), text[lo:].lstrip()
        if measure(rest, font) <= width:
            return [first, rest]
        lo2, hi2 = 1, len(rest)
        while lo2 < hi2:
            mid = (lo2 + hi2 + 1) // 2
            if measure(rest[:mid] + "…", font) <= width:
                lo2 = mid
            else:
                hi2 = mid - 1
        return [first, rest[:lo2] + "…"]

    @objc.python_method
    def _tag_badge(self, text):
        try:
            f = _label(text, NSMakeRect(0, 0, 56, 16), size=9, color=brand_color())
            f.setAlignment_(1)
            f.setWantsLayer_(True)
            f.layer().setCornerRadius_(4.0)
            f.layer().setBackgroundColor_(brand_color().colorWithAlphaComponent_(0.12).CGColor())
            return f
        except Exception:
            return None

    def onToolDownload_(self, sender):
        self.app.actToolDownload_(sender.representedObject())

    def onToolOpen_(self, sender):
        self.app.actToolOpen_(sender.representedObject())

    def onToolShot_(self, sender):
        self.app.actToolShot_(sender.representedObject())

    def onToolRelease_(self, sender):
        self.app.actToolRelease_(sender.representedObject())

    def onMarketMenuPid_(self, sender):
        """行尾 ⋯: 项目主页 / 卸载 (设计稿的更多菜单)。"""
        from AppKit import NSMenu, NSMenuItem
        import dptouch_plugin as PLUG
        pid = sender.representedObject()
        menu = NSMenu.alloc().initWithTitle_("")
        if PLUG.get(pid).get("repo"):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("项目主页", "onMarketOpenPid:", "")
            item.setTarget_(self)
            item.setRepresentedObject_(pid)
            menu.addItem_(item)
            menu.addItem_(NSMenuItem.separatorItem())
        drop = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("卸载", "onMarketUninstallPid:", "")
        drop.setTarget_(self)
        drop.setRepresentedObject_(pid)
        menu.addItem_(drop)
        pt = NSMakePoint(0, sender.bounds().size.height + 4)
        menu.popUpMenuPositioningItem_atLocation_inView_(None, pt, sender)

    def onMarketOpenPid_(self, sender):
        import dptouch_plugin as PLUG
        from Foundation import NSURL
        NSWorkspace.sharedWorkspace().openURL_(
            NSURL.URLWithString_("https://github.com/" + PLUG.get(sender.representedObject())["repo"]))

    def onMarketInstall_(self, sender):
        self.app.actKeyboardPlugin_(None)
        self._market_later_()

    def onMarketToggle_(self, sender):
        self.app.actKeyboardPlugin_(None)
        self._market_later_()

    def onMarketCheck_(self, sender):
        self.app.actPluginCheck_(None)
        self._market_later_()

    def onMarketUninstall_(self, sender):
        self.app.actKeyboardUninstall_(None)
        self._market_later_()

    def onMarketAuto_(self, sender):
        self.app.actKeyboardAuto_(None)
        self._market_later_()

    def onMarketOpen_(self, sender):
        from Foundation import NSURL
        NSWorkspace.sharedWorkspace().openURL_(
            NSURL.URLWithString_("https://github.com/InYvn/TouchKeys/releases"))

    @objc.python_method
    def _market_later_(self, delay=1.4):
        """动作是异步的（下载/弹窗），过一会儿再把这一页重排一次。"""
        from AppKit import NSTimer
        NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            delay, self, "onMarketRefresh:", None, False)

    def onMarketRefresh_(self, timer):
        from AppKit import NSApp
        if NSApp.modalWindow() is not None:
            self._market_later_(1.5)     # 还开着弹窗: 等它关了再重排
            return
        if self.page == "plugins" and "market_scroll" in self.c:
            scroll = self.c["market_scroll"]
            visible = scroll.documentVisibleRect()
            offset = scroll.documentView().bounds().size.height-visible.size.height-visible.origin.y
            self._refresh_gallery(max(0, offset))

    @objc.python_method
    def market_changed(self, full=True):
        """App 侧安装/卸载/显隐完成后调用。

        显隐只改按钮标题: 点一下「显示」就把整窗拆了重建没有意义, 而且重建会
        在 0.6s 后销毁刚才那个按钮。安装/卸载才需要整页重排。
        """
        if self.page != "plugins":
            return
        self._market_check_status()
        if full:
            self._market_later_(0.6)
            return
        import dptouch_plugin as PLUG
        ctls = getattr(self.app, "_plug_ctls", {}) or {}
        for meta in PLUG.registry():
            pid = meta["id"]
            b = self.c.get("mk_%s_main" % pid)
            if b is None or str(b.action()) != "onMarketTogglePid:":
                continue
            ctl = ctls.get(pid)
            try:
                _pm = PLUG.page_meta(pid)
            except Exception:
                _pm = None
            shown = (self.page == "plugin:%s" % pid) if _pm else (
                ctl is not None and bool(getattr(ctl, "is_visible", False)))
            b.setTitle_("收起" if shown else "打开")

    def onPrefsGeneral_(self, sender):
        PR.on_general(self, sender)

    def onPrefsAppearance_(self, sender):
        if getattr(sender, "art", None) != self.app.cfg.get("appearance", "system"):
            NAV.dissolve(self.win.contentView(), .18)
        PR.on_appearance(self, sender)

    def onPrefsPermission_(self, sender):
        PR.on_permission(self, sender)

    def onPrefsPenMode_(self, sender):
        previous = self.app.cfg.get("pro_pen") is True
        PR.on_pen_mode(self, sender)
        if previous != (self.app.cfg.get("pro_pen") is True):
            NAV.settle([self.c.get("prefs_pen_hint"), self.c.get("pen_pad")])

    def onPenFeel_(self, sender):
        if not self._syncing:
            self.app._apply(pen_pressure=int(self.c["pen_pressure"].integerValue()),
                            pen_steady=int(self.c["pen_steady"].integerValue()))
            PEN.refresh(self)

    def onPenReset_(self, sender):
        self.app._apply(pen_pressure=0, pen_steady=0, pen_response=None)
        PEN.refresh(self)

    def onPenGuide_(self, sender):
        self.app.actPressureGuide_(sender)

    def onPenClear_(self, sender):
        self.c["pen_pad"].clear_ink()

    def onPenAlign_(self, sender):
        if not PEN.GUIDE.start(self.app):
            PEN.refresh_alignment(self)
            self.c["pen_align_status"].setStringValue_("请确认专业笔和独立平板屏幕均已就绪")

    def onPenAlignReset_(self, sender):
        PEN.reset_alignment(self)

    def onPanelMap_(self, sender):
        PANEL.on_mapping(self)

    def onMirrorMeasure_(self, sender):
        PANEL.measure(self)

    def onMirrorReset_(self, sender):
        PANEL.measure(self, reset=True)

    def onMirrorAction_(self, sender):
        PANEL.mirror_action(self)

    def onMirrorKeep_(self, sender):
        if MODE_TRIAL.owns(self.app.mirror_preview):
            return
        self.app.mirror_preview.keep()
        PANEL.refresh_mirror(self)

    def onPanelDim_(self, sender):
        PANEL.on_dimming(self, sender.integerValue())

    def onPanelDimReset_(self, sender):
        PANEL.on_dimming(self, 100)

    def onPanelBrightness_(self, sender):
        PANEL.read_brightness(self)

    def onPanelAudio_(self, sender):
        if not self._syncing:
            self.app.set_panel_audio(bool(sender.state()), self.app.cfg.get("dp_audio_output", "auto"))
            PANEL.refresh_audio(self)

    def closeSound_(self, notification):
        if "sound_modes" in self.c and hasattr(self.app, "_sync_sound"):
            self.app._sync_sound(closing=True)

    def onSound_(self, sender):
        if not self._syncing:
            SOUND_PAGE.activate(self, sender)

    def onOpenSound_(self, sender):
        self.onNav_(self.c["nav_sound"])

    def onPanelAudioChoices_(self, sender):
        menu = PANEL.audio_menu(self)
        menu.popUpMenuPositioningItem_atLocation_inView_(
            None, NSMakePoint(0, sender.bounds().size.height + 4), sender)
        PANEL.refresh_audio(self)

    def onPanelAudioPick_(self, sender):
        if not self._syncing:
            self.app.set_panel_audio(self.app.cfg.get("dp_audio_follow") is True,
                                     str(sender.representedObject()))
            PANEL.refresh_audio(self)

    def onExtensionFilter_(self, sender):
        old, new = getattr(self, "_extension_filter", 0), int(sender.tag())
        if new in range(3) and new != old and "market_scroll" in self.c:
            mark = self.c["filter_selection"]
            origin = NAV.current(mark)
            self._extension_filter = new
            for index in range(3):
                control = self.c["extension_filter_%d" % index]
                control.setState_(int(index == self._extension_filter))
                control.setAccessibilitySelected_(index == self._extension_filter)
                control.setNeedsDisplay_(True)
            mark.setFrame_(self.c["extension_filter_%d" % new].frame())
            if NAV.enabled(mark):
                NAV.travel(mark, origin)
            else:
                NAV.stop(mark)
            NAV.section(self.c["market_scroll"], old, new)
            self._refresh_gallery()

    def onQuickBegin_(self,sender):
        WB.QUICK.begin(self)

    def onQuickBack_(self,sender):
        WB.QUICK.back(self)

    def onQuickGroup_(self,sender):
        WB.QUICK.group(self,sender)

    def onQuickSearch_(self,sender):
        WB.QUICK.search(self,sender)

    def onQuickPage_(self,sender):
        WB.QUICK.turn(self,sender)

    def onQuickPin_(self,sender):
        WB.QUICK.pin(self,sender)

    def onQuickOpen_(self,sender):
        WB.QUICK.activate(self,sender)

    def onNav_(self, sender):
        """顶部导航和深链共用一个路由；记住上次打开的设置分类。"""
        key = getattr(sender, "key", "")
        if key.startswith("tab:"):
            target = key[4:]
            if target == top_destination(self.page):
                if target=="device" and getattr(self,"_quick_active",False):
                    WB.QUICK.back(self)
                return
            key = {"device": "overview", "extensions": "plugins",
                   "settings": getattr(self, "_settings_page", "general")}.get(target, "")
        if key and key != self.page:
            if top_destination(key) == "settings":
                self._settings_page = key
            self.page = key
            self._relayout(animate=True)

    def onTheme_(self, sender):
        """浅色 / 深色外观切换 (设计稿右上角那颗月亮)。"""
        from AppKit import NSApp, NSAppearance
        try:
            dark = "Dark" in str(NSApp.effectiveAppearance().name())
            NAV.dissolve(self.win.contentView(), .18)
            self.app.set_appearance_mode("light" if dark else "dark")
            self.toast("已切换为%s外观" % ("浅色" if dark else "深色"))
        except Exception as e:
            self.app.log("切换外观失败: %r" % (e,))

    def onDetails_(self, sender):
        """设备详情 (设计稿右上角那颗 info): 用提示条报当前连接实况。"""
        st = self._last_st or {}
        devs = st.get("devices") or []
        if devs:
            self.toast("%s · 已连接 · 事件 %d" % (devs[0][0], st.get("events", 0)))
        else:
            self.toast("还没检测到平板 · 插上 USB-C，或看「设备概览」里的权限")

    def onToastExpire_(self, timer):
        tv = self.c.get("toast")
        if tv is None:
            return
        try:
            if not reduce_motion():
                from AppKit import NSAnimationContext
                NSAnimationContext.beginGrouping()
                NSAnimationContext.currentContext().setDuration_(0.2)
                tv.animator().setAlphaValue_(0.0)
                NSAnimationContext.endGrouping()
            tv.removeFromSuperview()
        except Exception:
            pass
        self.c["toast"] = None

    @objc.python_method
    def toast(self, msg, seconds=2.3):
        """临时提示条: 窗口底部中间, 2.3 秒后自己淡掉 (设计稿的 .toast)。"""
        try:
            old = self.c.get("toast")
            if old is not None:
                old.removeFromSuperview()
            w = max(150.0, measure(msg, NSFont.systemFontOfSize_(12.0)) + 36.0)
            tv = _ToastView.alloc().initWithFrame_(
                self._r((W - w) / 2.0, H - STRIP_H - 52.0, w, 34.0))
            tv.text = msg
            tv.setIdentifier_("bg")
            self.win.contentView().addSubview_(tv)
            self.c["toast"] = tv
            if not reduce_motion():
                from AppKit import NSAnimationContext
                tv.setWantsLayer_(True)
                tv.setAlphaValue_(0.0)
                NSAnimationContext.beginGrouping()
                NSAnimationContext.currentContext().setDuration_(0.16)
                tv.animator().setAlphaValue_(1.0)
                NSAnimationContext.endGrouping()
            from Foundation import NSTimer
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                seconds, self, "onToastExpire:", None, False)
        except Exception as e:
            self.app.log("提示条失败: %r" % (e,))

    @objc.python_method
    def _gain_titles(self):
        from dptouch_engine import GAINS
        return ["%.3gx %s" % (g, lab) for g, lab in GAINS]

    # ---------------- 显示 / 隐藏 ----------------
    @objc.python_method
    def show(self):
        if self.win is None:
            return False
        was_visible = self.win.isVisible() and not self.win.isMiniaturized()
        try:
            self._focus_left = 6            # 头几拍接着抢(菜单刚收起时激活会被忽略)
            self._activate()
            from AppKit import NSApp as _A
            self.app.log("设置窗口: 已请求激活 (App 激活=%s 窗口 key=%s)"
                         % (bool(_A.isActive()), bool(self.win.isKeyWindow())))
        except Exception as e:
            self.app.log("打开设置窗口失败: %r" % (e,))
            return False
        self.refresh(force=True)
        if not was_visible and NAV.enabled(self.win.contentView()):
            NAV.enter(self.win.contentView(), duration=.18, opacity=.36)
        return True

    @objc.python_method
    def _pulse_dot(self, on):
        """连接正常时状态圆点轻微呼吸 —— 只表示"活着", 不用变形/弹跳解释状态
        (golden-gate); 减弱动态效果开着就不动。"""
        dot = self.c.get("conn_dot")
        if dot is None:
            return
        try:
            dot.setWantsLayer_(True)
            lay = dot.layer()
            if not on or reduce_motion():
                if lay.animationForKey_("pulse") is not None:
                    lay.removeAnimationForKey_("pulse")
                dot.setAlphaValue_(1.0)
                return
            if lay.animationForKey_("pulse") is not None:
                return                      # 已经在跳了, 别每拍重启
            from Quartz import CABasicAnimation
            a = CABasicAnimation.animationWithKeyPath_("opacity")
            a.setFromValue_(1.0)
            a.setToValue_(0.45)
            a.setDuration_(0.9)
            a.setAutoreverses_(True)
            a.setRepeatCount_(1.0e9)
            lay.addAnimation_forKey_(a, "pulse")
        except Exception:
            pass

    @objc.python_method
    def _activate(self):
        """把窗口抬到最前并让它成为 key。

        窗口不是 key 的时候, 系统会把里面的下拉框画成灰的 —— 这正是"笔输入的选项
        都是灰色的"的由来; 顺带第一次点击也会被吃掉。三种 API 都试, 老系统没有
        activate() 就退回 activateIgnoringOtherApps_()。
        """
        from AppKit import NSApp, NSRunningApplication
        self.win.makeKeyAndOrderFront_(None)
        self.win.orderFrontRegardless()
        for fn in (lambda: NSApp.activate(),                    # macOS 14+ 的正路
                   lambda: NSApp.activateIgnoringOtherApps_(True),
                   lambda: NSRunningApplication.currentApplication()
                   .activateWithOptions_(2)):                   # 2 = IgnoringOtherApps
            try:
                fn()
            except Exception:
                pass

    @objc.python_method
    def toggle(self):
        if self.win is not None and self.win.isVisible():
            self._focus_left = 0
            self.win.orderOut_(None)
            try:
                self.adv.hide()          # 主窗口收起时高级选项跟着收起 (它是同一套设置)
            except Exception:
                pass
            return False
        return self.show()

    @objc.python_method
    def is_visible(self):
        return bool(self.win is not None and self.win.isVisible())

    # ---------------- 刷新(菜单与窗口共用的唯一渲染入口) ----------------
    @objc.python_method
    def refresh(self, st=None, force=False):
        if self._onboarding is not None:
            return                      # 引导覆盖整窗时没有可刷新的设置控件
        if self.win is None:
            return
        # 子窗口按可见性刷新，避免使用早先连接的平板档位。
        try:
            SCALE.check(self)
            if self.adv is not None:
                self.adv.refresh()
        except Exception as e:
            self.app.log("设置子窗口刷新失败: %r" % (e,))
        if not force and not self.win.isVisible():
            return
        try:
            self._refresh(st, force)
        except Exception as e:              # 定时器回调里出错不能静默
            self.app.log("设置窗口刷新失败: %r" % (e,))

    @objc.python_method
    def refresh_all(self):
        """主窗口 + 高级选项一起刷 (改高级里那几项, 主窗口的可用状态也跟着变)。"""
        self.refresh(force=True)
        try:
            if self.adv is not None:
                self.adv.refresh(force=True)
        except Exception as e:
            self.app.log("高级选项窗口刷新失败: %r" % (e,))

    @objc.python_method
    def _refresh(self, st, force):
        self._n += 1
        a = self.app
        st = st if st is not None else a.engine.status()
        get = (st or {}).get
        self._last_st = st or {}
        if getattr(self, "_nav_reduced", None) != _reduce_transparency():
            self._relayout(animate=False)
            return
        mode_main, mode_detail = input_mode_text(st or {}, a.enabled)
        route = get("selected_mode")
        if "toolbar_status" in self.c:
            running = bool(get("running")) and get("rc") == 0
            self.c["toolbar_status"].setStringValue_("● 后台运行中" if running else
                                                     "○ 等待权限" if a.enabled else "○ 桥接已暂停")
            green = rgba(.38, .89, .67) if _is_dark() else rgba(.03, .44, .29)
            self.c["toolbar_status"].setTextColor_(green if running else _color("secondaryLabelColor"))
        for key, text in (("ov_mode", mode_main), ("ov_mode_detail", mode_detail),
                          ("ov_hero", "设备已连接。" if get("devices") else "等待设备接入。"),
                          ("sum_scope", "当前笔与手指手势配置" if route == "legacy" else "当前笔手势配置"),
                          ("mapping_scope", "手指手势由系统处理，以下设置仅影响笔" if route == "native" else
                           "以下手势也会应用于兼容模拟的手指触控" if route == "legacy" else "以下设置仅影响笔"),
                          ("enhanced_hint", "系统原生处理" if route == "native" else "应用兼容模拟" if route == "legacy" else "仅笔 · 未接入手指接口"),
                          ("ov_touch_sub", "需开启系统触控手势" if route == "native" else "不修改系统手势设置")):
            if key in self.c:
                self.c[key].setStringValue_(text)

        # --- 状态 ---
        devs = get("devices") or []
        names = "、".join(d[0] for d in devs)
        if names:
            self.c.get("conn") and self.c.get("conn") and self.c["conn"].setStringValue_("已连接 · %s" % names)
            self.c.get("conn_dot") and self.c.get("conn_dot") and self.c["conn_dot"].setTextColor_(_color("systemGreenColor"))
        elif get("running"):
            self.c.get("conn") and self.c.get("conn") and self.c["conn"].setStringValue_("已开启 · 等平板上线")
            self.c.get("conn_dot") and self.c.get("conn_dot") and self.c["conn_dot"].setTextColor_(_color("systemOrangeColor"))
        else:
            self.c.get("conn") and self.c.get("conn") and self.c["conn"].setStringValue_("未运行")
            self.c.get("conn_dot") and self.c.get("conn_dot") and self.c["conn_dot"].setTextColor_(_color("systemRedColor"))
        self._pulse_dot(bool(names))        # 连上了才呼吸; 其它状态保持静止
        if "counters" in self.c:            # 计数行只在右上「详情」展开时存在
            self.c["counters"].setStringValue_(
                "事件 %d · 点击 %d · 拖拽 %d · 滚动 %d"
                % (get("events", 0), get("click", 0), get("drag", 0), get("scroll", 0)))

        # --- 权限(每拍都刷: 用户正在系统设置里改, 得马上看到进度) ---
        ax_ok = bool(get("ax"))
        in_ok = bool(get("running")) and int(get("rc", 0)) == 0
        # 设置页有固定的状态与操作区域。权限变化时只刷新这些控件，保留搜索和键盘焦点。
        if self.page == "gestures" and ("pen_pad" in self.c) != (a.cfg.get("pro_pen") is True):
            self._relayout(animate=False)
            return
        if "pen_pad" in self.c:
            PEN.refresh(self)
        if self.page == "overview" and all(s["ok"] for s in perm_steps(ax_ok, in_ok)) != self._laid_perm_done:
            self._relayout()
            return
        steps = perm_steps(ax_ok, in_ok)
        txt, done, total = perm_summary(ax_ok, in_ok)
        if "perm_sum" in self.c:            # 概览页才有这一行
            self.c["perm_sum"].setStringValue_(txt)
        need_re = needs_relaunch(bool(getattr(a, "_boot_ax", False)),
                                bool(getattr(a, "_boot_input", False)), ax_ok, in_ok)
        if done != total and "p_ax_dot" in self.c:
            # 未完成: 分步引导那套控件在 (只有概览页、且未完成时才画)。
            for s in steps:
                k = s["key"]
                self.c["p_%s_dot" % k].setStringValue_(perm_glyph(s["state"]))
                self.c["p_%s_dot" % k].setTextColor_(
                    _color("systemGreenColor") if s["state"] == "done"
                    else (_color("labelColor") if s["state"] == "next"
                          else _color("tertiaryLabelColor")))
                title = "第 %d 步 · %s" % (s["n"], s["title"])
                self.c["p_%s_title" % k].setStringValue_(
                    title if s["state"] != "done" else s["title"])
                self.c["p_%s_title" % k].setTextColor_(
                    _color("secondaryLabelColor") if s["state"] in ("done", "wait")
                    else _color("labelColor"))
                why = s["why"]
                if s["state"] == "done":
                    why = "已授权"
                elif s["state"] == "wait":
                    why = "上一步完成后才能进行"
                self.c["p_%s_why" % k].setStringValue_(why)
                btn = self.c["p_%s_btn" % k]
                btn.setTitle_("已完成" if s["state"] == "done" else "打开设置")
                btn.setEnabled_(s["state"] == "next")
            if "hint" in self.c:
                if need_re:
                    self.c["hint"].setStringValue_("改动需要重启本程序才生效")
                    self.c["hint"].setTextColor_(_color("systemOrangeColor"))
                else:
                    self.c["hint"].setStringValue_("")
        if "relaunch" in self.c:            # 只有「权限已完成」的版式里才有这颗按钮
            self.c["relaunch"].setHidden_(not need_re)

        # --- 开关与下拉(借用挡板, 免得设置动作反过来写一遍) ---
        binds = HB.binds_from_cfg(a.cfg)
        # ★每一页只画自己的控件 —— 这里全部按"存在才写"来 (切页 = 整窗重建)
        _on = str(a.cfg.get("input_mode", "auto")) in ("auto", "touch")
        self._syncing = True
        try:
            for _k, _v in (("enable", 1 if a.enabled else 0),
                           ("debug", 1 if a.cfg["debug_log"] else 0),
                           ("lock_disconnect", 1 if a.cfg.get("lock_on_disconnect") else 0),
                           ("wake_tablet", 1 if a.cfg.get("wake_with_tablet", True) else 0),
                           ("convenience_unlock", 1 if a.cfg.get("convenience_unlock") else 0),
                           ("enhanced", 1 if _on else 0),
                           ("smooth", int(a.cfg.get("smooth_scroll") is True)),
                           ("keyboard_fn_icons", int(a.cfg.get("keyboard_fn_icons") is True)),
                           ("edid_correct", 1 if a.cfg.get("edid_correct") else 0)):
                if _k in self.c:
                    self.c[_k].setState_(_v)
            if "smooth_profile" in self.c:
                profile, speed = SCROLL.settings(a.cfg.get("smooth_profile"), a.cfg.get("smooth_speed"))
                self.c["smooth_profile"].setSelectedSegment_(list(SCROLL.PROFILES).index(profile))
                self.c["smooth_speed"].selectItemAtIndex_(SCROLL.SPEEDS.index(speed))
                self.c["smooth_speed"].setAccessibilityValueDescription_("%g 倍" % speed)
                self.c["smooth_value"].setStringValue_("%g×" % speed)
                for key in ("smooth_profile", "smooth_speed", "smooth_reset"):
                    self.c[key].setEnabled_(a.cfg.get("smooth_scroll") is True)
            if "target" in self.c:
                AdvancedWindow._sync_target_popup(self, a)
            if "touch_mode" in self.c:
                from dptouch_mode import POLICIES
                self._select(self.c["touch_mode"], list(POLICIES), a.cfg.get("touch_mode", "auto"))
                ms = st or {}
                self.c["touch_actual"].setStringValue_(mode_main)
                reason = ms.get("mode_reason", "")
                if ms.get("native_touch") and ms.get("touch_mode") != "legacy":
                    reason = ("macOS 27.3+ 优先原生" if ms.get("touch_mode") == "auto" else "手动原生") + " · 系统手势需开启，无事件不回退"
                if route == "native" and ms.get("touch_iface"):
                    guide = "已识别原生触控接口。请在系统设置中开启手指手势。"
                elif not a.enabled:
                    guide = "在「通用」中启用输入桥接后再试。"
                elif not ms.get("ax") or ms.get("rc", 0) != 0:
                    guide = "请在「权限」中检查辅助功能和输入监控。"
                elif not ms.get("devices"):
                    guide = "用支持视频和数据的 USB-C 线连接平板。"
                elif not ms.get("running"):
                    guide = "输入服务尚未启动，请在「诊断」中检查。"
                elif route == "native":
                    guide = "尚未确认触控接口，请检查平板侧模块和数据连接。"
                elif route == "legacy":
                    guide = "由应用把手势转换为鼠标操作，保留触控笔映射。"
                elif route == "pen_only":
                    guide = "尚未接入手指触控，触控笔仍可单独使用。"
                else:
                    guide = "正在等待系统识别可用的触摸接口。"
                self.c["touch_guide"].setStringValue_(guide)
                detail = reason or "此处显示偏好设置，实际生效的触控方式见上方。"
                self.c["touch_reason"].setStringValue_(detail)
                self.c["touch_reason"].setToolTip_(ms.get("native_hint") or detail)

            for g, _t, opts, _d in BIND_ROWS:
                if ("bind_%s" % g) in self.c:
                    # 动作按钮不是下拉: 标题与可用性由 _apply_gesture_lock 统一写
                    pass
            if "nat" in self.c:
                self._select(self.c["nat"], [k for k, _ in NAT_LABELS], a.cfg["natural"])
                from dptouch_engine import GAINS
                self._select(self.c["gain"], [g for g, _ in GAINS], a.cfg["gain"])
                self.c["gain_value"].setStringValue_("%g×%s" % (a.cfg["gain"], " · 默认" if a.cfg["gain"] == 1.0 else ""))
                self.c["gain_default"].setEnabled_(a.cfg["gain"] != 1.0)
        finally:
            self._syncing = False
        self._refresh_icon_check()
        if "nat" in self.c:
            # 滚动方向 / 速度: 只有「没有手势绑滚动」时才没意义 (用悬停提示说, 不占一行)
            usable = "scroll" in binds.values()
            for _k in ("nat", "gain"):
                self.c[_k].setEnabled_(usable)
                self.c[_k].setToolTip_(None if usable else "没有手势绑「滚动」")

        # --- 显示页: 位置校正状态行 (同一份状态: 设置页 + 诊断弹窗) ---
        if "edid_status" in self.c:
            try:
                es = a.edid_status()
            except Exception as e:
                es = {"state": "unsupported", "detail": "%r" % (e,), "helper_ok": False}
            t1, t2, c1 = self._edid_status_text(a, es)
            self.c["edid_status"].setStringValue_(t1)
            self.c["edid_status"].setTextColor_(c1)
            self.c["edid_status2"].setToolTip_(t2)
            self.c["edid_status2"].setStringValue_(t2)
            # 助手缺失时校正开关灰掉 (特性安全禁用, 不影响笔桥接)
            if "edid_correct" in self.c:
                busy = a.mirror_preview.busy
                self.c["edid_correct"].setEnabled_(bool(es.get("helper_ok")) and not busy)
                self.c["edid_correct"].setToolTip_(
                    "结束临时显示模式后可调整" if busy else
                    None if es.get("helper_ok") else "原生助手未打包或无法执行")

        # 窗口起来了却还没成为 key: 再抢几次(菜单收起那一刻的激活请求系统会忽略)。
        # 抢到就停, 免得一直跟用户抢焦点。
        if self._focus_left > 0:
            if self.win.isKeyWindow():
                self._focus_left = 0
            else:
                self._focus_left -= 1
                try:
                    self._activate()
                except Exception:
                    self._focus_left = 0

        # --- 自启 / 显示器: 都是系统查询, 别每拍都问 (每 10 拍或 force 一次) ---
        if force or self._n % 10 == 1:
            try:
                s = a.autostart_status()
            except Exception as e:
                s = {"enabled": False, "detail": "状态读不出来: %r" % (e,)}
            if "autostart" in self.c:
                self.c["autostart"].setState_(1 if s["enabled"] else 0)
            self._sync_display()
        if "ver" in self.c:
            self.c["ver"].setStringValue_("v%s" % self.version)
        # Visual feedback consumes the same current state as the native controls.
        if "scroll_preview" in self.c:
            natural = a.cfg["natural"] == "on" or (a.cfg["natural"] == "system" and self._sys_natural())
            self.c["scroll_preview"].update("scroll", (natural, float(a.cfg["gain"]), "scroll" in binds.values()),
                "笔向上，内容" + ("向上" if natural else "向下") + " · 增益 %s" % a.cfg["gain"])
        if "route_preview" in self.c:
            self.c["route_preview"].update("route", (route, "运行中" in mode_main), mode_main + " · " + mode_detail)
        for key, symbol in (("enable", "cursorarrow"), ("autostart", "power"),
                            ("debug", "doc.text.magnifyingglass"), ("lock_disconnect", "lock"),
                            ("wake_tablet", "sun.max"), ("convenience_unlock", "lock.open")):
            if "state_" + key in self.c:
                on = bool(self.c[key].state())
                self.c["state_" + key].update("state", (on, symbol), key + (" 已开启" if on else " 已关闭"))
        if "sound_modes" in self.c:
            SOUND_PAGE.refresh(self)
        if "monitor_preview" in self.c:
            PANEL.refresh_mapping(self)
            PANEL.refresh_dimming(self)
            PANEL.refresh_audio(self)
            import dptouch_display as DP
            infos = DP.displays()
            resolved = dict(getattr(a.engine, "target", {}) or {})
            self.c["monitor_preview"].sync(self, infos, resolved.get("id"))
            name = resolved.get("label") or "尚未确定"
            self.c["target_result"].setToolTip_(name)
            self.c["target_result"].setStringValue_("当前  ·  " + (name if len(name) <= 19 else name[:18]+"…"))
            note = resolved.get("note", "")
            detail = note or ("绝对坐标接管" if resolved.get("takeover") else "跟随光标 · 不接管坐标")
            if len(detail) > 28:
                detail = "未确定唯一目标，暂时跟随光标所在屏幕"
            self.c["target_note"].setStringValue_(detail)
            self.c["target_note"].setToolTip_(note)
        # --- 侧栏设备区 / 底条 / 概览页的实时字段 ---
        _d = devs[0] if devs else None
        if "dev_name" in self.c:
            self.c["dev_name"].setStringValue_(_d[0] if _d else "未连接平板")
        if "dev_art" in self.c:
            self.c["dev_art"].on = bool(_d)            # 没连上就压暗
            self.c["dev_art"].setNeedsDisplay_(True)
        _tgt_wh = getattr(self, "_disp_wh", None) or (None, None)
        if "dev_meta" in self.c:
            self.c["dev_meta"].setStringValue_(
                ("%d × %d · 触控就绪" % _tgt_wh) if all(_tgt_wh) else "插上 USB-C 开始")
        if "live_tag" in self.c:
            self.c["live_tag"].setStringValue_("● 已连接" if _d else "○ 未连接")
            self.c["live_tag"].setTextColor_(_color("systemGreenColor") if _d
                                             else _color("tertiaryLabelColor"))
        if "mini_disp" in self.c:
            self.c["mini_disp"].setStringValue_("正常" if _d else "—")
            self.c["mini_touch"].setStringValue_("可用" if get("touch_iface") else "未检测到")
            self.c["mini_events"].setStringValue_("%d" % get("events", 0))
        if "ov_disp" in self.c:
            self.c["ov_disp"].setStringValue_(("%d × %d" % _tgt_wh) if all(_tgt_wh)
                                              else "未识别到平板屏")
            self.c["ov_disp_sub"].setStringValue_(
                ("像素 1:1 · 最锐模式" if all(_tgt_wh)
                 and getattr(self, "_disp_name", "") else "") if all(_tgt_wh) else "")
        if "diag_touch" in self.c:
            self._refresh_runtime(st or {})
        for _g, _t, _o, _dd in BIND_ROWS:
            if ("sum_%s" % _g) in self.c:
                self.c["sum_%s" % _g].setStringValue_(HB.action_title(_g, binds.get(_g)))
        if self.page == "gestures":
            self._apply_gesture_lock()
        # (旧的「详情」按钮已被右上角图标按钮取代, 见 onDetails_)
        try:
            WB.refresh(self, st)
            PR.refresh(self, st, force=force)
        except Exception as e:
            self.app.log("新界面刷新失败: %r" % (e,))

    @objc.python_method
    def _edid_status_text(self, a, es):
        """位置校正状态 -> (主行, 副行, 主行颜色)。"""
        st = es.get("state", "disabled")
        detail = (es.get("detail") or "").strip()
        grey = _color("secondaryLabelColor")
        if st == "failed" and "没找到平板" in detail:
            return "设备位置修正：自动 · 未连接", detail, grey
        if st == "applied":
            ra = es.get("readback_after")
            if not ra:
                return "设备位置修正：自动 · 待读回确认", "暂无有效尺寸读回，不宣称生效", grey
            main = ("设备位置修正：自动 · 已生效 · 读回 %.1f×%.1f mm" % (ra[0], ra[1])) if ra \
                else "设备位置修正：自动 · 已应用（缺少读回尺寸）"
            if (es.get("native_apply") or {}).get("adopted_existing"):
                return main, "沿用已有校正，关闭后可能需要重新连接平板", _color("systemOrangeColor")
            return main, "退出后恢复", ART.tint("permissions")
        if st == "restore_pending":
            return "设备位置修正：待确认恢复", detail, _color("systemOrangeColor")
        if st == "disabled":
            if not a.cfg.get("edid_correct"):
                return "设备位置修正：手动关闭 · 未生效", "保留现有手动策略；开启后仅接受已验证设备", grey
            return "设备位置修正：自动 · 未生效", "平板屏未接入或应用已暂停", grey
        if st == "unsupported":
            return "设备位置修正：自动 · 不可用", (detail or "原生助手未打包或无法执行"), \
                _color("systemOrangeColor")
        if st == "ambiguous":
            return "设备位置修正：自动 · 目标不唯一", "拒绝改动 · 拔掉多余的同型号屏后再试", \
                _color("systemOrangeColor")
        if st == "checking":
            return "设备位置修正：自动 · 检查中", detail or "解析目标并读回工厂 EDID", grey
        return "设备位置修正：自动 · 失败 / 不匹配", (detail or "未知错误")[:96], _color("systemRedColor")

    @objc.python_method
    def _sys_natural(self):
        try:
            from dptouch_engine import system_natural_scrolling
            return bool(system_natural_scrolling())
        except Exception:
            return False

    @objc.python_method
    def _build_mode_panel(self):
        previous = getattr(self, "mode_panel", None)
        if previous:
            previous.orderOut_(None)
        panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 560, 410), NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered, False)
        panel.setTitle_("更改分辨率")
        panel.setReleasedWhenClosed_(False)
        self.mode_panel = panel
        view = panel.contentView()
        view.addSubview_(_fill_view(view.bounds(), _page_bg(), ident="line"))
        ART.tile(view, NSMakeRect(20, 351, 40, 40), "display", "display", 23)
        self.c["mode_status"] = _label("选择平板的显示模式", NSMakeRect(72, 372, 468, 21),
                                       size=13.5, bold=True)
        view.addSubview_(self.c["mode_status"])
        self.c["mode_help"] = _label(MODE_TRIAL.HELP, NSMakeRect(72, 351, 468, 17), size=11.5, dim=True)
        view.addSubview_(self.c["mode_help"])
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(20, 68, 520, 267))
        scroll.setHasVerticalScroller_(True)
        scroll.setAutohidesScrollers_(True)
        scroll.setWantsLayer_(True)
        scroll.layer().setCornerRadius_(11)
        scroll.layer().setMasksToBounds_(True)
        scroll.layer().setBorderWidth_(1)
        scroll.layer().setBorderColor_(_line().CGColor())
        table = mode_list(NSMakeRect(0, 0, 500, 242))
        table.setTarget_(self)
        table.setAction_("onModeSelection:")
        table.setDelegate_(self)
        scroll.setDocumentView_(table)
        view.addSubview_(scroll)
        self.c["disp"] = table
        self._disp_sig = None
        for key, title, x, width, action in (("mode_scan", "重新扫描", 20, 90, "onDispRescan:"),
                                            ("mode_compare", "档位对照…", 118, 101, "onCompareModes:"),
                                            ("mode_trial", "试用 15 秒", 227, 104, "onModeTrial:"),
                                            ("mode_cancel", "取消", 352, 87, "onModeCancel:"),
                                            ("mode_apply", "应用", 447, 93, "onModeApply:")):
            button = _button(title, NSMakeRect(x, 19, width, 30), self, action,
                             dark=key == "mode_apply")
            view.addSubview_(button)
            self.c[key] = button
        self.c["mode_apply"].setKeyEquivalent_("\r")
        self.c["mode_cancel"].setKeyEquivalent_("\x1b")
        self.c["mode_apply"].setEnabled_(False)
        self.c["mode_trial"].setEnabled_(False)

    def onModeTrial_(self, sender):
        MODE_TRIAL.start(self,sender)

    def onCompareModes_(self, sender):
        preferred = None
        if sender is self.c.get("mode_compare"):
            i = self.c["disp"].indexOfSelectedItem()
            opts = self.app._disp_opts
            if 0 <= i < len(opts) and self._disp_sig == self._mode_signature():
                preferred = opts[i]
        SCALE.open_panel(self,preferred)

    def onModePanel_(self, sender):
        if self.app.mirror_preview.busy:
            MODE_TRIAL.reveal(self.app)
            return
        self.app._sync_display(force=True)
        self._sync_display()
        ART.position_window(self.mode_panel, self.win)
        self.mode_panel.makeKeyAndOrderFront_(None)
        self.mode_panel.makeFirstResponder_(self.c["disp"])
        self.onModeSelection_(self.c["disp"])

    def onModeCancel_(self, sender):
        self.mode_panel.orderOut_(None)

    def tableViewSelectionDidChange_(self, notification):
        if not self._syncing and "mode_apply" in self.c:
            self.onModeSelection_(self.c["disp"])

    def onModeSelection_(self, sender):
        index = self.c["disp"].indexOfSelectedItem()
        opts = list(getattr(self.app, "_disp_opts", []) or [])
        valid = (getattr(self.app, "_disp_tgt", None) is not None and 0 <= index < len(opts)
                 and self.c["disp"].isEnabled() and not self.app.mirror_preview.busy
                 and self._disp_sig == self._mode_signature())
        pending = valid and index != getattr(self, "_mode_current_index", -1)
        self.c["mode_apply"].setEnabled_(pending)
        why = MODE_TRIAL.unavailable(self.app) if pending and self.mode_panel.isVisible() else ""
        self.c["mode_trial"].setEnabled_(pending and not why and self.mode_panel.isVisible())
        self.c["mode_trial"].setToolTip_(why or "在 Mac 主屏确认，15 秒内未确认会自动恢复。")
        self.c["mode_help"].setStringValue_(why or MODE_TRIAL.HELP)
        self.c["mode_status"].setStringValue_(
            ("待应用  ·  " if pending else "当前已应用  ·  ") + self.c["disp"].titleOfSelectedItem()
            if valid else "未识别到平板屏；不会改变任何显示设置")

    def onModeApply_(self, sender):
        if sender is not self.c.get("mode_apply") or not sender.isEnabled():
            return
        requested = self.c["disp"].indexOfSelectedItem()
        signature = self._disp_sig
        self.app._sync_display(force=True)
        self._sync_display()
        if (not sender.isEnabled() or requested < 0 or signature != self._disp_sig or
                requested != self.c["disp"].indexOfSelectedItem()):
            self.c["mode_status"].setStringValue_("档位或连接已变化，请核对后再选择")
            return
        self.c["mode_status"].setStringValue_("正在应用…")
        self.onDisp_(self.c["disp"])
        self._sync_display()
        self.onModeSelection_(self.c["disp"])
        if requested != getattr(self, "_mode_current_index", -1):
            self.c["mode_status"].setStringValue_("未应用 · 当前档位未改变；可以重试或取消")

    @objc.python_method
    def _mode_signature(self):
        import dptouch_display as DP
        return DP.catalog_key(getattr(self.app,"_disp_tgt",None),getattr(self.app,"_disp_opts",None))

    @objc.python_method
    def _sync_display(self):
        """把「缩放档位」下拉与显示器现状对齐。

        档位列表来自 app._disp_opts(菜单那份, 唯一出处), 只在档位集合真的变了时重建
        —— 反复 removeAllItems+addItems 会让正在拉开的菜单失焦。
        """
        import dptouch_display as DP
        # ★概览/运行页没有档位下拉, 但侧栏和概览要读"当前档位" —— 缓存必须**在早退之前**
        #   更新, 否则那两页永远显示"未识别到平板屏"(实测踩过)。
        has_popup = "disp" in self.c
        opts = list(getattr(self.app, "_disp_opts", []) or [])
        tgt = getattr(self.app, "_disp_tgt", None)
        sig = self._mode_signature()
        target = getattr(getattr(self.app, "engine", None), "target", {}) or {}
        if has_popup:
            self.c["mode_trial"].setEnabled_(False)
            self.c["mode_change"].setTitle_("更改分辨率…")
            self.c["mode_help"].setStringValue_(MODE_TRIAL.HELP)
        if self.app.mirror_preview.busy:
            if has_popup:
                self.c["disp_summary"].setStringValue_("临时显示模式")
                self.c["disp_hint"].setStringValue_("结束临时模式后可更改分辨率")
                for key in ("mode_change", "mode_apply", "disp"):
                    self.c[key].setEnabled_(False)
                session = self.app.mirror_preview
                if MODE_TRIAL.owns(session):
                    self.c["disp_summary"].setStringValue_("试用  ·  "+session.before.selected.label)
                    self.c["disp_hint"].setStringValue_("在组合试用窗口确认后保存到系统" if session.before.before.layout
                                                       else "可随时恢复原档位，断开、暂停或退出后结束")
                    self.c["mode_change"].setTitle_("查看试用…")
                    self.c["mode_change"].setEnabled_(session.phase!="stopping")
                self.c["mode_status"].setStringValue_("已暂停档位切换")
                self._disp_sig = None
            return
        if (tgt and tgt.get("mirrored")) or (not tgt and target.get("panel") and target.get("mirrored")):
            rect = target.get("rect") if not tgt else tgt.get("bounds")
            self._disp_wh = rect[2:] if rect else None
            self._disp_name = (tgt or target).get("name", "")
            if has_popup:
                self.c["disp_summary"].setStringValue_("镜像显示")
                self.c["disp_hint"].setStringValue_("分辨率由镜像组共享，请在系统显示器设置中调整")
                self.c["mode_change"].setEnabled_(False)
                self.c["mode_apply"].setEnabled_(False)
                self.c["disp"].setEnabled_(False)
                self.c["mode_status"].setStringValue_("当前正在镜像，已暂停档位切换")
                self._disp_sig = None
            return
        if tgt is None:
            self._disp_wh = None
            self._disp_name = ""
            if has_popup:
                self.c["disp_summary"].setStringValue_("未识别到平板屏")
                self.c["mode_change"].setEnabled_(False)
                self.c["mode_apply"].setEnabled_(False)
                self.c["mode_status"].setStringValue_("平板屏离线；不会改变任何显示设置")
                self.c["disp_hint"].setStringValue_("检查视频线，开启 DP-in 后重新扫描")
                self.c["disp"].setEnabled_(False)
                if self.c["disp"].titleOfSelectedItem() != "未识别到平板屏":
                    self.c["disp"].removeAllItems()
                    self.c["disp"].addItemsWithTitles_(["未识别到平板屏"])
                    self._disp_sig = None
            return
        panel = DP.panel_native(tgt)
        cur = DP.current(tgt["id"])
        if not cur:
            self._disp_wh = None
            self._disp_sig = None
            if has_popup:
                self.c["disp_summary"].setStringValue_("正在重新识别平板屏幕")
                self.c["disp_hint"].setStringValue_("连接稳定后再选择分辨率")
                for key in ("mode_change", "mode_apply", "disp"):
                    self.c[key].setEnabled_(False)
            return
        self._disp_wh = (cur.get("w"), cur.get("h"))
        self._disp_name = tgt.get("name") or ""
        if not has_popup:
            return
        rate = "%g Hz" % cur["hz"] if cur.get("hz") else "刷新率未知"
        self.c["disp_summary"].setStringValue_("%s × %s · %s · %s" %
            (cur["w"], cur["h"], "HiDPI" if cur.get("hidpi") else "标准", rate))
        self.c["mode_change"].setEnabled_(bool(opts))
        self.c["disp"].setEnabled_(bool(opts))
        changed = sig != self._disp_sig
        if changed:
            self._disp_sig = sig
            self.c["disp"].removeAllItems()
            self.c["disp"].addItemsWithTitles_([
                DP.label_short(o, panel) for o in opts] or ["没有可选档位"])
        # (cur 与缓存已在上面算过, 这里直接用)
        # 正常时不占视线 (「当前 UI / 帧缓冲…」那串挪到高级选项了); 只有出问题才在这说一句
        self.c["disp_hint"].setStringValue_("当前分辨率和刷新率" if opts else "系统暂未提供其他可选分辨率")
        self._syncing = True
        self._mode_current_index = -1
        try:
            for i, o in enumerate(opts):
                if DP.mode_key(o) == DP.mode_key(cur):
                    self._mode_current_index = i
                    if changed or not self.mode_panel.isVisible():
                        self.c["disp"].selectItemAtIndex_(i)
                    break
        finally:
            self._syncing = False
        self.onModeSelection_(self.c["disp"])

    # ---------------- 交互(一律转交 app, 不在窗口里另留一份状态) ----------------
    def onPerm_(self, sender):
        self.app.perm_step(int(sender.tag()))
        self.refresh(force=True)

    def onOnboarding_(self, sender):
        self.app.show_onboarding()

    # ---------------- 启动引导（覆盖整个窗口） ----------------

    @objc.python_method
    def open_onboarding(self, resume=False):
        """resume=True: 首次启动自动打开, 从上次离开的那一步接着走。"""
        import dptouch_onboarding as OB
        if self._onboarding is None:
            self._onboarding = OB.OnboardingOverlay.alloc().initWithApp_(self.app)
        try:
            step = int(self.app.cfg.get("onb_step") or 0) if resume else 0
        except Exception:
            step = 0
        self._onboarding.index = max(0, min(OB.STEPS - 1, step))
        self._onboarding.start()
        self.show()
        self._relayout(animate=False)
        return self._onboarding

    @objc.python_method
    def close_onboarding(self):
        """当帧恢复主界面，窗口的内容容器不参与淡出/淡入。"""
        if self._onboarding is not None:
            self._onboarding.stop()
        self._onboarding = None
        self._relayout(animate=False)

    @objc.python_method
    def rehost_onboarding(self, animate=True):
        if self._onboarding is None:
            return
        self._relayout(animate=animate)

    def onRecheck_(self, sender):
        self.app.actRecheck_(None)
        self.refresh(force=True)

    def onRelaunch_(self, sender):
        self.app.actRelaunch_(None)

    def onEnable_(self, sender):
        self.app.actToggleEnable_(None)
        self.refresh(force=True)

    @objc.python_method
    def _enhanced_hint(self, a):
        """增强模式右边那行小字: 开着报实测状态, 关着说明它是"只认笔"。"""
        if str(a.cfg.get("input_mode", "auto")) not in ("auto", "touch"):
            return "已关 · 只认笔接口（与 1.1 相同）"
        try:
            if a.engine.touch_iface:
                return "已检测到触摸屏接口 · 手指可直接点击 / 拖拽"
            return "未检测到触摸屏接口 · 平板侧需 root 解锁"
        except Exception:
            return "已开启"

    def onDetails_(self, sender):
        """右上「详情」: 展开/收起计数行。会改卡片高度, 所以整页重排。"""
        self._details = not self._details
        self._relayout()

    def onEnhanced_(self, sender):
        """「增强模式」开关: 开 = 连触摸屏接口一起认（手指可用）, 关 = 只认笔（1.1 行为）。"""
        self.app.actToggleEnhanced_(None)
        self.refresh(force=True)

    def onMonitorTarget_(self, sender):
        import dptouch_display as DP
        if int(sender.tag()) in {int(info['id']) for info in DP.displays()}:
            self.app.set_target(str(sender.tag()))
        self.refresh_all()

    def onTargetAuto_(self, sender):
        self.app.set_target("auto")
        self.refresh_all()

    def onTarget_(self, sender):
        """高级选项里的「光标基准屏」下拉 —— 值按下标回到 app._tgt_opts 里取。"""
        if self._syncing:
            return
        opts = list(getattr(self.app, "_tgt_opts", []) or [])
        i = max(0, int(sender.indexOfSelectedItem()))
        if i < len(opts):
            self.app.set_target(opts[i][0])
        self.refresh_all()

    def onDragPen_(self, sender):
        self.app.actDragPen_(None)
        self.refresh_all()

    def onUnknown_(self, sender):
        self.app.actUnknown_(None)
        self.refresh_all()

    def onBind_(self, sender):
        """手势下拉: 第 tag 行 (BIND_ROWS 的顺序) 选了第 index 个动作。"""
        if self._syncing:
            return
        i = max(0, int(sender.tag()))
        if i >= len(BIND_ROWS):
            return
        g, _t, opts, _d = BIND_ROWS[i]
        self.app.set_bind(g, opts[max(0, int(sender.indexOfSelectedItem()))])
        self.refresh_all()

    _BIND_GROUPS = (
        ("指针与点击", ("left", "right", "middle", "double")),
        ("滚动与拖拽", ("scroll", "drag")),
        ("键盘与导航", ("space", "back", "screen")),
        ("停用", ("none",)),
    )

    def onBindMenu_(self, sender):
        """动作按钮: 按语义分组弹出原生菜单 (设计稿的行内选择, 不用下拉框)。"""
        from AppKit import NSMenu, NSMenuItem
        g = getattr(sender, "gesture", "")
        if not g or not PR.pen_gestures_active(self, self._last_st or {}):
            return
        opts = set(HB.gesture_actions(g))
        current = HB.binds_from_cfg(self.app.cfg).get(g)
        menu = NSMenu.alloc().initWithTitle_("")
        for heading, actions in self._BIND_GROUPS:
            keys = [a for a in actions if a in opts]
            if not keys:
                continue
            head = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(heading, None, "")
            head.setEnabled_(False)
            menu.addItem_(head)
            for a in keys:
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    HB.action_title(g, a), "onBindPick:", "")
                item.setTarget_(self)
                item.setRepresentedObject_("%s|%s" % (g, a))
                item.setState_(1 if a == current else 0)
                menu.addItem_(item)
            menu.addItem_(NSMenuItem.separatorItem())
        if menu.numberOfItems():
            menu.removeItemAtIndex_(menu.numberOfItems() - 1)
        menu.popUpMenuPositioningItem_atLocation_inView_(
            None, NSMakePoint(0, sender.bounds().size.height + 4), sender)

    def onBindPick_(self, sender):
        if self._syncing:
            return
        try:
            g, a = str(sender.representedObject()).split("|", 1)
        except Exception:
            return
        if not PR.pen_gestures_active(self, self._last_st or {}):
            return                      # 专业笔接管时导航手势不可改
        self.app.set_bind(g, a)
        self.refresh_all()

    @objc.python_method
    def _apply_gesture_lock(self):
        """专业笔模式下, 下方触控动作与滚动整体变灰并停用。"""
        # 只有专业笔**真的接管**时手势才停用; 选中但未接管 = 仍然回退到导航手势
        pro = not PR.pen_gestures_active(self, self._last_st or {})
        for sv in getattr(self, "_gest_views", []) or []:
            try:
                sv.setAlphaValue_(0.45 if pro else 1.0)
            except Exception:
                pass
        binds = HB.binds_from_cfg(self.app.cfg)
        for g, _t, _o, _d in BIND_ROWS:
            btn = self.c.get("bind_%s" % g)
            if btn is not None:
                btn.setTitle_(HB.action_title(g, binds.get(g)))
                btn.setEnabled_(not pro)
                btn.setNeedsDisplay_(True)
        if pro:                      # 反方向不抢现有可用性判定 (滚动未绑定时本来就是灰的)
            for key in ("nat", "gain", "gain_default"):
                if key in self.c:
                    self.c[key].setEnabled_(False)

    def onResetBinds_(self, sender):
        self.app.reset_binds()
        self.refresh_all()

    def onAdvanced_(self, sender):
        self.adv.show()
        self.refresh_all()

    def onTouchViz_(self, sender):
        """开/关系统级触控覆盖层。"""
        self.app.toggle_viz()

    def onInputCheck_(self,sender):
        self.app.actInputCheck_(sender)

    def onConnectionCheck_(self,sender):
        self.app.actConnectionCheck_(sender)

    def set_viz_state(self, on):
        btn = self.c.get("viz")
        if btn is not None:
            btn.setState_(1 if on else 0)

    def onHoldMs_(self, sender):
        if self._syncing:
            return
        self.app.set_hold_ms(_HOLD_MS[max(0, sender.indexOfSelectedItem())])
        self.refresh_all()

    def onRcHold_(self, sender):
        if self._syncing:
            return
        self.app.set_rc_hold(_RC_HOLD[max(0, sender.indexOfSelectedItem())])
        self.refresh_all()

    def onDispAllow_(self, sender):
        self.app.actDispAllow_(None)
        self.refresh_all()

    def onUpdateAuto_(self, sender):
        self.app.actUpdateAuto_(None)
        self.refresh_all()

    def onCheckUpdate_(self, sender):
        """手动查一次新版本。查到/查不到/查不动都由 app 那边弹窗说明。"""
        self.app.actCheckUpdate_(None)

    def onDebug_(self, sender):
        self.app.actDebugLog_(None)
        self.refresh(force=True)

    def onConvenienceUnlock_(self, sender):
        self.app.actToggleConvenienceUnlock_(None)
        self.refresh(force=True)

    def onWakeTablet_(self, sender):
        self.app.actWakeWithTablet_(None)
        self.refresh(force=True)

    def onConnInfo_(self, sender):
        a = NSAlert.alloc().init()
        a.setMessageText_("连接行为")
        a.setInformativeText_(sender.toolTip() or "")
        a.addButtonWithTitle_("好")
        a.runModal()

    def onLockDisconnect_(self, sender):
        self.app.actLockDisconnect_(None)
        self.refresh(force=True)

    def onAutostart_(self, sender):
        self.app.actAutostart_(None)
        self.refresh(force=True)

    def onNat_(self, sender):
        if self._syncing:
            return
        self.app.set_natural(NAT_LABELS[max(0, sender.indexOfSelectedItem())][0])
        self.refresh(force=True)

    def onShowGesture_(self, sender):
        previous, selected = getattr(self, "_guide_index", 0), int(sender.tag())
        GUIDE.select(self, selected)
        if previous != selected:
            NAV.settle([self.c.get("guide_title"), self.c.get("guide_detail")],
                       dy=-5 if selected > previous else 5)

    def onReplayGesture_(self, sender):
        GUIDE.select(self, getattr(self, "_guide_index", 0))

    def onSmoothScroll_(self, sender):
        if self._syncing:
            return
        self.app.set_smooth_scroll(bool(sender.state()))
        self.refresh(force=True)

    def onScrollFeel_(self, sender):
        if self._syncing or not sender.isEnabled():
            return
        profile = self.c["smooth_profile"].selectedSegment()
        speed = self.c["smooth_speed"].indexOfSelectedItem()
        if 0 <= profile < len(SCROLL.PROFILES) and 0 <= speed < len(SCROLL.SPEEDS):
            self.app.set_scroll_feel(list(SCROLL.PROFILES)[profile], SCROLL.SPEEDS[speed])
            self.refresh(force=True)

    def onScrollReset_(self, sender):
        if not self._syncing and sender.isEnabled():
            self.app.set_scroll_feel(SCROLL.DEFAULT_PROFILE, 1.)
            self.refresh(force=True)

    def onShowFunctionKeys_(self, sender):
        scroll = self.c.get("settings_scroll")
        if scroll and self.page == "keyboard":
            scroll.reveal_keys(animated=NAV.enabled(scroll))

    def stopIconCheck_(self, notification):
        check = getattr(self.app, "icon_check", None)
        if check and check.snapshot()[0] is not None:
            check.stop()
            self._refresh_icon_check()

    def onIconCheck_(self, sender):
        check = self.app.icon_check
        if check.snapshot()[0] is not None:
            check.stop()
        elif self.page == "keyboard" and self.app.icon_check_ready():
            check.start()
        self._refresh_icon_check()

    def onKeyboardFnIcons_(self, sender):
        if not self._syncing and self.app.icon_check.snapshot()[0] is None:
            self.app.set_keyboard_fn_icons(bool(sender.state()))
            self.refresh(force=True)

    def onCheckFocus_(self, sender):
        if self.app.icon_check.snapshot()[0] is None:
            self.app.function_keys.focus.start(check_only=True)

    def onGainDefault_(self, sender):
        self.app.set_gain(1.0)
        self.refresh(force=True)

    def onGain_(self, sender):
        if self._syncing:
            return
        from dptouch_engine import GAINS
        i = max(0, sender.indexOfSelectedItem())
        self.app.set_gain(GAINS[min(i, len(GAINS) - 1)][0])
        self.refresh(force=True)

    def onDisp_(self, sender):
        if (self._syncing or sender is not self.c.get("disp") or sender.indexOfSelectedItem()<0
                or not sender.isEnabled() or self._disp_sig!=self._mode_signature()):
            return
        self.app.apply_display_index(sender.indexOfSelectedItem())
        self.refresh(force=True)

    def onDispRescan_(self, sender):
        self.app.actDisplayRescan_(None)
        self.refresh(force=True)

    def onNativeTouch_(self, sender):
        if self._syncing:
            return
        from dptouch_mode import POLICIES, modern
        mode = POLICIES[max(0, sender.indexOfSelectedItem())]
        acknowledged = False
        if mode == "legacy" and modern():
            acknowledged = self._confirm_legacy_touch()
            if not acknowledged:
                self.refresh(force=True)
                return
        self.app.set_touch_mode(mode, acknowledged=acknowledged)
        self.refresh(force=True)

    @objc.python_method
    def _confirm_legacy_touch(self):
        from AppKit import NSAlert, NSAlertFirstButtonReturn
        alert = NSAlert.alloc().init()
        alert.setMessageText_("兼容模拟 · 高级选项")
        alert.setInformativeText_("兼容模拟会独占触摸接口、由本应用合成鼠标事件；系统的原生触控会暂时收不到这支设备。")
        alert.addButtonWithTitle_("取消")
        alert.addButtonWithTitle_("使用兼容模拟")
        return alert.runModal() != NSAlertFirstButtonReturn

    def onCorr_(self, sender):
        """显示页「位置校正」开关。"""
        self.app.set_edid_correct(not bool(self.app.cfg.get("edid_correct")))
        self.refresh(force=True)

    def onOpenDispSettings_(self, sender):
        """Open the system Touch pane, without changing its preferences."""
        self.app.actOpenTouchSettings_(None)

    def onCalibrate_(self, sender):
        # Retired selector: stale senders cannot start a sampler.
        return False

    def onLog_(self, sender):
        self.app.actOpenLog_(None)

    def onDiag_(self, sender):
        self.app.actDiagnostics_(None)


# ---------------------------------------------------------------- 高级选项

class AdvancedWindow(_Pane):
    """高级选项 —— 不常用的那几项都搬这儿, 主窗口只留常用开关。

    为什么是独立小窗而不是折叠块: 主窗口的 frame 是手算的 (见模块头), 折叠会让整页
    重排; 而且「高级」本来就该离常用开关远一点, 免得两边互相干扰。

    状态不在这里另存一份: 控件全指向 SettingsWindow 的那几个动作, 读一律读 app.cfg。
    """

    def initWithOwner_(self, owner):
        self = objc.super(AdvancedWindow, self).init()
        if self is None:
            return None
        self.owner = owner
        self.app = owner.app
        self._W, self._H = AW, AH
        self.c = {}
        self._syncing = False
        self._build()
        return self

    @objc.python_method
    def _build(self):
        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, AW, AH), style, NSBackingStoreBuffered, False)
        self.win.setTitle_("高级选项")
        self.win.setReleasedWhenClosed_(False)
        self.win.center()
        v = self.win.contentView()
        v.addSubview_(_fill_view(v.bounds(), _page_bg(), ident="line"))
        self._card(v, 12, 76, x=16, w=AW-32)
        # Allowing an unverified device/display stays opt-in. These controls
        # still use the original AppKit checkbox cells and confirmation paths.
        for idx, (key, _cfg, title, action) in enumerate(ADV_SWITCHES):
            column = 0 if idx in (0, 3) else 1
            row = 0 if idx in (0, 1) else 1
            button = _button(title, self._r(30+column*229, 22+row*30, 223, 24),
                             self.owner, action, switch=True)
            self.c[key] = button
            v.addSubview_(button)
        self._card(v, 98, 134, x=16, w=AW-32)
        for idx, (key, _cfg, title, action) in enumerate(ADV_POPUPS):
            y = 107+idx*40
            v.addSubview_(_label(title, self._r(30, y+5, 105, 19), size=12.5, bold=True))
            if key == "target":
                titles = [t for _, t in self.app.target_choices()]
                control = _popup(self._r(142, y, 348, 28), titles)
                self._tgt_titles = list(titles)
                v.addSubview_(_hline_view(self._r(30, y+34, AW-60, 1)))
            else:
                values = HOLD_TITLES if key == "hold_ms" else RC_TITLES
                control = _ThresholdSlider.alloc().initWithFrame_(self._r(142, y, 139, 28))
                control.setMinValue_(0)
                control.setMaxValue_(len(values)-1)
                control.setNumberOfTickMarks_(len(values))
                control.setAllowsTickMarkValuesOnly_(True)
                self._preview(v, "time_"+key, self._r(299, y, 187, 28))
            control.setAccessibilityLabel_(title)
            control.setTarget_(self.owner)
            control.setAction_(action)
            v.addSubview_(control)
            self.c[key] = control
        self.c["disp_info"] = _label("", self._r(22, 242, AW-44, 18), size=11.5, dim=True)
        self.c["check_upd"] = _button("检查更新", self._r(18, 270, 110, 28),
                                      self.owner, "onCheckUpdate:")
        self.c["diag_btn"] = _button("诊断…", self._r(136, 270, 96, 28), self.owner, "onDiag:")
        self.c["hint"] = _label("更改立即生效", self._r(246, 276, AW-266, 18),
                                size=11.5, dim=True, right=True)
        for key in ("disp_info", "check_upd", "diag_btn", "hint"):
            v.addSubview_(self.c[key])
        return True

    @objc.python_method
    def show(self):
        if self.win is None:
            return False
        self.refresh(force=True)
        try:
            self.owner._activate()          # 菜单栏 App 的窗口要自己抢一次焦点, 否则下拉是灰的
        except Exception:
            pass
        if self.owner.win.isVisible():
            ART.position_window(self.win, self.owner.win, beside=True)
        else:
            self.win.center()
        self.win.makeKeyAndOrderFront_(None)
        self.win.orderFrontRegardless()
        self.app.log("高级选项: 已打开")
        return True

    @objc.python_method
    def hide(self):
        if self.win is not None and self.win.isVisible():
            self.win.orderOut_(None)
            return True
        return False

    @objc.python_method
    def is_visible(self):
        return bool(self.win is not None and self.win.isVisible())

    @objc.python_method
    def refresh(self, force=False):
        """控件拉回 app.cfg 的真值 (借用挡板, 免得设置动作反过来把状态写一遍)。"""
        if self.win is None:
            return
        if not force and not self.win.isVisible():
            return
        a = self.app
        self._syncing = True
        try:
            for key, cfg, _t, _act in ADV_SWITCHES:
                self.c[key].setState_(1 if a.cfg.get(cfg) else 0)
            self._sync_target_popup(a)
            self._select(self.c["hold_ms"], list(_HOLD_MS), int(a.cfg.get("hold_ms") or 250))
            self._select(self.c["rc_hold"], list(_RC_HOLD), int(a.cfg.get("rc_hold_ms") or 0))
            for key, cfg, maximum in (("hold_ms", "hold_ms", max(_HOLD_MS)), ("rc_hold", "rc_hold_ms", max(_RC_HOLD))):
                ms = int(a.cfg.get(cfg) or (250 if key == "hold_ms" else 0))
                self.c["time_" + key].update("timeline", (ms, maximum), "%d ms · %s" % (ms, "短按 / 长按分界" if ms else "关闭"))
                self.c[key].setAccessibilityValueDescription_("%d 毫秒" % ms if ms else "关闭")
            # 平板屏当前参数 (只读; 原来在主窗口显示缩放下面)
            try:
                import dptouch_display as DP
                tgt = getattr(a, "_disp_tgt", None)
                if tgt:
                    cur = DP.current(tgt["id"])
                    self.c["disp_info"].setStringValue_(
                        "平板屏 %d×%d UI · %d×%d 帧缓冲 · %gHz · %s"
                        % (cur["w"], cur["h"], cur["pw"], cur["ph"], cur["hz"],
                           "HiDPI" if cur["hidpi"] else "1x"))
                else:
                    self.c["disp_info"].setStringValue_("未识别到平板屏")
            except Exception:
                self.c["disp_info"].setStringValue_("")
        finally:
            self._syncing = False

    @objc.python_method
    def _sync_target_popup(self, a):
        """光标基准屏: 屏插拔过就重建条目, 再按配置值选中 (值对不上退到第一项)。"""
        pop, opts = self.c.get("target"), list(a.target_choices())
        if pop is None:
            return
        titles = [t for _v, t in opts]
        if titles != getattr(self, "_tgt_titles", None):
            pop.removeAllItems()
            pop.addItemsWithTitles_(titles)
            self._tgt_titles = titles
        cur = str(a.cfg.get("target_display") or "auto")
        pop.selectItemAtIndex_(next((i for i, (v, _t) in enumerate(opts) if v == cur), 0))
