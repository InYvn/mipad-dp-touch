"""Refined V4 overview: native views fed by the settings window's snapshots.

Call build(owner, parent, x, width, top) when laying out the Overview page and
refresh(owner, st) after the host's display sync. The host owns polling, settings
navigation and all device actions; this page only reads and presents state.
"""
from functools import lru_cache

import AppKit as A
import objc
from Foundation import NSData

import dptouch_host as HOST
from dptouch_workbench_art import HOST_CENTER, svg_for


@lru_cache(maxsize=16)
def _diagram(display, touch, pen, family):
    svg = svg_for(family)
    svg = svg.replace('@DISPLAY@', str(int(display))).replace('@OFF@', str(int(not display)))
    svg = svg.replace('@TOUCH@', str(int(touch))).replace('@PEN@', str(int(pen)))
    data = svg.encode('utf-8')
    return A.NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))


class _WorkbenchArt(A.NSImageView):
    state = None
    family = "MacBook"

    @objc.python_method
    def update(self, state):
        key = state + (self.family,)
        if self.state != key:
            self.state = key
            self.setImage_(_diagram(*key))


class _WorkbenchMetric(A.NSButton):
    """Single native target for the icon, three text lines and disclosure."""

    def hitTest_(self, point):
        return self if objc.super(_WorkbenchMetric, self).hitTest_(point) else None

    def highlight_(self, flag):
        objc.super(_WorkbenchMetric, self).highlight_(flag)
        self.setAlphaValue_(0.65 if flag else 1.0)

    @objc.python_method
    def update(self, value, detail):
        self.value.setStringValue_(value)
        self.detail.setStringValue_(detail)
        text = ' · '.join((self.caption, value, detail))
        self.setAccessibilityLabel_(text)
        self.setToolTip_(text)


def _navigate(button, owner, key):
    button.key = key
    button.setTarget_(owner)
    button.setAction_('onNav:')


def _single_line(label):
    label.cell().setUsesSingleLineMode_(True)
    label.cell().setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    return label


def build(owner, v, x, w, y):
    """Install namespaced views in owner.c and return the next free top offset."""
    import dptouch_window as W

    def label(text, x, y, w, h, **style):
        field = _single_line(W._label(text, owner._r(x, y, w, h), **style))
        v.addSubview_(field)
        return field

    def jump(name, title, key, x, y, w):
        button = W._button(title, owner._r(x, y, w, 28), owner, 'onNav:', small=True)
        _navigate(button, owner, key)
        v.addSubview_(button)
        owner.c['wb_' + name] = button

    c = owner.c
    label('设备工作台', x, y, w, 16, size=11, bold=True, dim=True)
    label('连接，让触控延伸。', x, y + 20, w - 124, 43, size=34, bold=True)
    label('一块平板，两种输入方式。按你的习惯使用 Mac。', x, y + 65, w, 20, size=13, dim=True)
    jump('config', '设备配置 ›', 'general', x + w - 105, y + 27, 105)
    y += 101

    # The one framed scene is an illustration, not a second window or pane.
    inset = 18
    art_h = min(238, (w - 2 * inset) * 310 / 960)
    stage_h = 81 + art_h
    owner._card(v, y, stage_h, x=x, w=w)
    c['wb_link'] = label('', x + inset, y + 13, w / 2, 18, size=12, bold=True)
    label('USB-C · DisplayPort', x + w - inset - 142, y + 13, 142, 18,
          size=11, dim=True, right=True)
    art_width = art_h * 960 / 310
    art_x = x + (w - art_width) / 2
    host_family = HOST.family()
    art = _WorkbenchArt.alloc().initWithFrame_(owner._r(art_x, y + 32, art_width, art_h))
    art.family = host_family
    art.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
    art.setIdentifier_('ico')
    art.setAccessibilityElement_(False)  # the three metrics are the textual equivalent
    v.addSubview_(art)
    c['wb_art'] = art

    for i, (title, sub) in enumerate(((HOST.label(host_family), '本机 · 主机'), ('小米平板', ''))):
        anchor = HOST_CENTER.get(host_family, 256.0) if i == 0 else 723
        center = art_x + art_width * anchor / 960
        caption_w = min(w * 0.43, 306)
        title_field = label(title, center - caption_w / 2, y + art_h + 32,
                            caption_w, 19, size=13, bold=True)
        sub_field = label(sub, center - caption_w / 2, y + art_h + 53,
                          caption_w, 16, size=11, dim=True)
        for field in (title_field, sub_field):
            field.setAlignment_(A.NSTextAlignmentCenter)
        if i:
            c['wb_pad'], c['wb_pad_sub'] = title_field, sub_field
    y += stage_h + 17

    # Three adjacent native buttons with flat separators, not three cards.
    v.addSubview_(W._hline_view(owner._r(x, y, w, 1)))
    v.addSubview_(W._hline_view(owner._r(x, y + 84, w, 1)))
    col_w = w / 3
    specs = (('display', '显示器', 'display', 'display', None),
             ('touch', '手指触控', 'touch', 'hand.point.up.left', A.NSColor.systemTealColor()),
             ('pen', '触控笔', 'gestures', 'pencil', W.brand_color()))
    for i, (name, caption, key, symbol, tint) in enumerate(specs):
        bx = x + i * col_w
        if i:
            v.addSubview_(W._hline_view(owner._r(bx, y + 10, 1, 58)))
        b = _WorkbenchMetric.alloc().initWithFrame_(owner._r(bx + 2, y + 2, col_w - 4, 80))
        b.setTitle_('')
        b.setBordered_(False)
        b.setButtonType_(A.NSButtonTypeMomentaryChange)
        b.setFocusRingType_(A.NSFocusRingTypeExterior)
        b.caption = caption
        _navigate(b, owner, key)
        # 设计稿的 .metric .symbol: 36pt 圆角色块托住图标。
        tile = W._fill_view(A.NSMakeRect(10, 22, 36, 36), 'controlBackgroundColor', ident='line')
        tile.setWantsLayer_(True)
        tile.layer().setCornerRadius_(8.0)
        tile.layer().setMasksToBounds_(True)
        b.addSubview_(tile)
        icon = W._icon(symbol, 21, color=tint)
        if icon is not None:
            icon.setFrame_(A.NSMakeRect(7.5, 7.5, 21, 21))
            icon.setAccessibilityElement_(False)
            tile.addSubview_(icon)
        arrow = W._icon('chevron.right', 10)
        if arrow is not None:
            arrow.setFrame_(A.NSMakeRect(col_w - 24, 35, 10, 10))
            arrow.setAccessibilityElement_(False)
            b.addSubview_(arrow)
        tx = 58
        text_w = col_w - tx - 26
        for attr, text, top, h, size, bold, dim in (
            ('heading', caption, 8, 15, 11, False, True),
            ('value', '', 25, 20, 15, True, False),
            ('detail', '', 47, 16, 11, False, True),
        ):
            fy = top if b.isFlipped() else 80 - top - h
            field = _single_line(W._label(text, A.NSMakeRect(tx, fy, text_w, h),
                                           size=size, bold=bold, dim=dim))
            field.setAccessibilityElement_(False)  # voiced via the button
            setattr(b, attr, field)
            b.addSubview_(field)
        b.setAccessibilityLabel_(caption)
        v.addSubview_(b)
        c['wb_' + name] = b
    y += 97

    c['wb_note'] = label('', x, y + 4, w - 120, 20, size=12, dim=True)
    jump('permissions', '系统权限 ›', 'permissions', x + w - 105, y, 105)
    refresh(owner, getattr(owner, '_last_st', None))
    return y + 34


def refresh(owner, st):
    """Render one Engine.status() snapshot on the main thread; no hardware I/O."""
    c = owner.c
    if 'wb_art' not in c:
        return
    st = st or {}
    app = owner.app
    # The tablet display is the host's matched external screen, not its pen
    # target. Keep display status independent of HID enumeration and bridge state.
    display = getattr(app, '_disp_tgt', None)
    wh = getattr(owner, '_disp_wh', None)
    display_on = display is not None
    if display_on:
        resolution = ('%d × %d' % tuple(wh)) if wh and all(wh) else '已识别平板屏'
        c['wb_display'].update(resolution, 'DP-in · 当前显示模式' if wh and all(wh) else '显示模式待检测')
    else:
        c['wb_display'].update('未识别到平板屏', '检查 USB-C 视频连接')
    c['wb_link'].setStringValue_('●  显示连接正常' if display_on else '○  未识别到显示连接')
    c['wb_link'].setTextColor_(A.NSColor.systemGreenColor() if display_on else A.NSColor.secondaryLabelColor())

    running = bool(app.enabled and st.get('running') and st.get('rc') == 0)
    ax = bool(st.get('ax'))
    bridge_ready = running and ax
    route = st.get('selected_mode')
    touch_on = False
    if st.get('touch_iface') and route == 'native':
        # Native handling is not gated on this app's AX permission, and these
        # flags don't prove macOS gestures are enabled or events are flowing.
        touch_on = True
        touch = ('系统原生处理', '已识别接口 · 需开启系统手势')
    elif st.get('touch_iface') and route == 'legacy':
        touch_on = bridge_ready
        touch = (('应用兼容模拟', '手势由应用处理') if touch_on else
                 ('兼容模拟未运行', '等待辅助功能授权' if running else '需启用输入桥接'))
    elif st.get('touch_iface'):
        touch = ('已识别触控接口', '当前未启用手指处理')
    elif running:
        touch = ('未检测到手指接口', '可独立使用触控笔')
    else:
        touch = ('等待检测', '启用输入桥接后检测接口')
    c['wb_touch'].update(*touch)

    # Generic devices and event totals include touch; neither proves a pen is
    # present. pro_pen_ready is the Engine's reported pen takeover state.
    pen_detected = bool(st.get('pro_pen_ready'))
    pen_on = bridge_ready and pen_detected
    pro_requested = app.cfg.get('pro_pen') is True
    if pen_on:
        pen = ('专业笔模式', '数位笔通道已接管') if pro_requested else ('导航交互', '使用当前笔手势映射')
    elif pen_detected and not bridge_ready:
        pen = ('触控笔未运行', '等待辅助功能授权' if running else '需启用输入桥接')
    elif not bridge_ready:
        pen = ('等待检测', '等待辅助功能授权' if running else '启用输入桥接后检测接口')
    elif pro_requested:
        pen = ('专业笔未接管', '已配置专业笔模式 · 接口待确认')
    else:
        pen = ('笔接口未确认', '可独立使用手指触控')
    c['wb_pen'].update(*pen)

    devices = st.get('devices') or ()
    device = next((d[0] for d in devices if len(d) >= 4 and d[3] and d[0]), '')
    screen = (display or {}).get('name') or ''
    # 设备型号优先: 显示器的 EDID 名 (MI DISPLAY) 只是屏, 不是用户认的型号。
    c['wb_pad'].setStringValue_(device or screen or '小米平板')
    if display_on:
        c['wb_pad_sub'].setStringValue_('DP-in 已连接' if not screen or screen == device
                                        else 'DP-in 已连接 · %s' % screen)
    else:
        c['wb_pad_sub'].setStringValue_('DP-in 未识别')
    c['wb_art'].update((display_on, touch_on, pen_on))
    note = ('输入桥接已暂停 · 显示连接不受影响' if not app.enabled else
            '输入桥接不可用 · 检查系统权限' if st.get('rc') not in (None, 0) else
            '输入桥接等待辅助功能授权' if st.get('ax') is False else
            '手指与触控笔可独立使用，无需同时配置。')
    c['wb_note'].setStringValue_(note)
