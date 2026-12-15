# -*- coding: utf-8 -*-
"""Native V4 settings content, without window or navigation ownership.

Builders consume the host's top-origin (x, w, y) and return the next y. The
host keeps the controls in ``owner.c``, forwards the four onPrefs…: selectors
listed below, and calls ``refresh(owner, status, force=...)`` from its normal
refresh loop. Only query login-item state on initial/forced or periodic passes.
"""

import AppKit as A
import objc

import dptouch_settings_art as art


# (config key, label, description, default, existing app action)
_GENERAL = (
    ("启动", (
        ("autostart", "登录时启动", "登录 macOS 后在后台打开 Mipad DP Touch。", False, "actAutostart_"),
        ("enabled", "启用输入桥接", "接收平板的输入，在 Mac 上执行点击、拖移和滚动。", True, "actToggleEnable_"),
    )),
    ("连接行为", (
        ("wake_with_tablet", "保持唤醒", "连接平板时让 Mac 保持唤醒。", True, "actWakeWithTablet_"),
        ("lock_on_disconnect", "断开时锁屏", "拔掉平板连接线后锁定 Mac。", False, "actLockDisconnect_"),
    )),
    ("软件更新", (
        ("update_auto", "自动检查更新", "启动后检查是否有新的正式版本。", True, "actUpdateAuto_"),
        ("check", "检查更新", "查看是否有新的正式发行版本。", None, "actCheckUpdate_"),
    )),
)
_GENERAL_ROWS = tuple(row for _, rows in _GENERAL for row in rows)
_PERMISSIONS = (
    ("ax", "辅助功能", "让应用在 Mac 上执行点击、拖移等操作。"),
    ("input", "输入监控", "让应用读取平板传来的触控和笔输入。"),
)
_APPEARANCES = (
    ("system", "跟随系统", ""), ("light", "浅色", ""), ("dark", "深色", ""),
)
_PEN_MODES = (
    ("nav", "导航交互", "轻点、拖移和滚动，适合桌面操作"),
    ("pro", "专业笔模式", "保留压感与倾斜，适合绘画和书写"),
)


_ROW_SYMBOLS = {
    "autostart": ("power", "general"), "enabled": ("cable.connector", "touch"),
    "wake_with_tablet": ("sun.max", "appearance"), "lock_on_disconnect": ("lock", "display"),
    "update_auto": ("arrow.triangle.2.circlepath", "permissions"),
    "check": ("arrow.down.circle", "general"),
    "ax": ("accessibility", "display"), "input": ("hand.tap", "touch"),
}


def _add(owner, parent, key, view):
    if key is not None:
        owner.c[key] = view
        view.setIdentifier_(key)
    parent.addSubview_(view)
    return view


def _heading(owner, v, x, w, y, title, subtitle, symbol=None):
    """设置页页头: 图标块 + 标题 + 一句说明 (与设备页的 eyebrow 风格区分)。"""
    from dptouch_window import _label

    if symbol is not None and hasattr(owner, "_settings_head"):
        return owner._settings_head(v, x, w, y, symbol, title, subtitle)
    head = _label(title, owner._r(x, y, w, 36), size=26, bold=True)
    _add(owner, v, "page_title", head)
    _add(owner, v, "page_subtitle", _label(subtitle, owner._r(x, y + 40, w, 18), dim=True))
    return y + 72


def _section(owner, v, x, w, y, title):
    from dptouch_window import _label

    v.addSubview_(_label(title, owner._r(x, y, w, 18), size=12, bold=True, dim=True))
    return y + 23


def _panel(owner, v, x, w, y, count, row_h=62.0):
    """一组行的圆角面板 (先画底, 控件后加才在上面)。"""
    owner._card(v, y, row_h * count, x=x, w=w)
    return y


def _row(owner, v, x, w, y, title, desc, trailing, key, row_h=62.0):
    from dptouch_window import _label

    text_w = w - 94 - trailing
    mid = y + row_h / 2
    art.tile(v, owner._r(x+17, mid-16, 32, 32), *_ROW_SYMBOLS[key], size=19)
    v.addSubview_(_label(title, owner._r(x+62, mid-20, text_w, 19), size=13.5, bold=True))
    detail = _label(desc, owner._r(x+62, mid+1, text_w, 18), size=12, dim=True)
    v.addSubview_(detail)
    return detail


def _divider(owner, v, x, w, y):
    from dptouch_window import _hline_view

    v.addSubview_(_hline_view(owner._r(x+62, y, w-80, 1)))


def build_general(owner, v, x, w, y):
    """Build General. The host forwards ``onPrefsGeneral:`` to ``on_general``."""
    from dptouch_window import _button

    y = _heading(owner, v, x, w, y, "通用", "设置应用启动、连接平板和断开时的行为。", "gearshape")
    for title, rows in _GENERAL:
        y = _section(owner, v, x, w, y, title)
        y = _panel(owner, v, x, w, y, len(rows))
        for j, (key, label, desc, default, _) in enumerate(rows):
            ry = y + j * 62.0
            if j:
                _divider(owner, v, x, w, ry)
            heading = "手动检查" if key == "check" else label
            detail = _row(owner, v, x, w, ry, heading, desc, 120, key)
            if key == "autostart":
                owner.c["prefs_autostart_detail"] = detail
            if default is None:
                control = _button(label, owner._r(x + w - 18 - 96, ry + 17, 96, 26),
                                  owner, "onPrefsGeneral:")
            else:
                from dptouch_window import _Switch
                control = _Switch.alloc().initWithFrame_(owner._r(x + w - 18 - 38, ry + 20, 36, 22))
                control.setBordered_(False)
                control.setTitle_("")
                control.setTarget_(owner)
                control.setAction_("onPrefsGeneral:")
                control.setAccessibilityLabel_(label)
                control.setAccessibilityHelp_(desc)
            _add(owner, v, "prefs_" + key, control)
        y += 62.0 * len(rows) + 18
    _refresh_general(owner, query_autostart=True)
    return y


def build_appearance(owner, v, x, w, y):
    """Show the effective appearance, including changes initiated by macOS."""
    from dptouch_window import _label

    y = _heading(owner, v, x, w, y, "外观", "选择应用的显示方式，切换后立即生效。", "sun.max")
    stage = art.ThemeStage.alloc().initWithFrame_(owner._r(x, y, w, 252))
    stage.setAccessibilityElement_(True)
    stage.setAccessibilityRole_("AXImage")
    _add(owner, v, "prefs_theme_stage", stage)
    y += 271
    v.addSubview_(_label("显示方式", owner._r(x, y, 130, 18), size=12, bold=True, dim=True))
    _add(owner, v, "prefs_effective", _label("", owner._r(x+w-270, y, 270, 18),
                                              size=12, dim=True, right=True))
    y = _choices(owner, v, x, w, y+25, _APPEARANCES, "prefs_appearance", "onPrefsAppearance:", 138)
    v.addSubview_(_label("选择「跟随系统」后，应用会随 macOS 自动切换浅色和深色。",
                         owner._r(x, y+13, w, 18), size=12, dim=True))
    _refresh_appearance(owner)
    return y+38


def build_permissions(owner, v, x, w, y):
    """OS settings remain explicit actions. Refresh only reads the current snapshot."""
    from dptouch_window import _button, _label

    y = _heading(owner, v, x, w, y, "权限", "在 macOS 中允许 Mipad DP Touch 读取和发送输入。",
                 "checkmark.shield")
    plate = art.StatusPlate.alloc().initWithFrame_(owner._r(x, y, w, 138))
    plate.setIdentifier_("bg")
    owner.c["prefs_perm_plate"] = plate
    v.addSubview_(plate)
    for key, top, size, height in (("count", 23, 12, 18), ("title", 47, 21, 30), ("step", 87, 12.5, 20)):
        _add(owner, v, "prefs_perm_"+key, _label("", owner._r(x+25, y+top, w-206, height),
                                                  size=size, bold=key != "step", dim=key == "step"))
    y = _section(owner, v, x, w, y+161, "系统权限")
    _panel(owner, v, x, w, y, len(_PERMISSIONS), 76)
    for tag, (key, title, desc) in enumerate(_PERMISSIONS):
        ry = y + tag * 76
        if tag:
            _divider(owner, v, x, w, ry)
        _row(owner, v, x, w, ry, title, desc, 188, key, row_h=76)
        status = _label("尚未检测", owner._r(x+w-218, ry+28, 84, 20), size=12.5, bold=True, right=True)
        _add(owner, v, "prefs_perm_" + key + "_status", status)
        button = _button("打开设置", owner._r(x+w-114, ry+23, 96, 30), owner, "onPrefsPermission:")
        button.setAccessibilityLabel_("打开%s设置" % title)
        button.setTag_(tag)
        _add(owner, v, "prefs_perm_" + key, button)
    y += 174
    _panel(owner, v, x, w, y, 1, 72)
    art.tile(v, owner._r(x+17, y+20, 32, 32), "arrow.clockwise", "general", 18)
    _add(owner, v, "prefs_perm_followup", _label("", owner._r(x+62, y+16, w-240, 19),
                                                 size=13.5, bold=True))
    _add(owner, v, "prefs_perm_hint", _label("", owner._r(x+62, y+37, w-222, 18), size=12, dim=True))
    restart = _button("重新启动应用", owner._r(x+w-130, y+21, 112, 30), owner, "onPrefsPermission:")
    restart.setTag_(len(_PERMISSIONS))
    restart.setHidden_(True)
    # Mount the appropriate action in the trailing slot. There must be exactly
    # one keyboard/VoiceOver target, including while an OS permission changes.
    slot = A.NSView.alloc().initWithFrame_(restart.frame())
    _add(owner, v, "prefs_perm_actions", slot)
    restart.setFrame_(slot.bounds())
    owner.c["prefs_perm_relaunch"] = restart
    recheck = _button("重新检测", A.NSMakeRect(16, 0, 96, 30), owner, "onRecheck:")
    recheck.setToolTip_("重新连接输入设备，并清零本次的事件计数。")
    owner.c["prefs_perm_recheck"] = recheck
    return y+80


def build_pen_modes(owner, v, x, w, y):
    """Insert before the existing pen gesture rows; the host owns the page header.

    Forward ``onPrefsPenMode:`` to ``on_pen_mode``. Use ``pen_gestures_active``
    to keep the gesture controls usable when the engine falls back to navigation.
    """
    from dptouch_window import _label

    y = _choices(owner, v, x, w, y, _PEN_MODES, "prefs_pen", "onPrefsPenMode:", 151)
    _add(owner, v, "prefs_pen_hint", _label("", owner._r(x, y+10, w, 19), size=12, dim=True))
    _refresh_pen(owner, {})
    return y + 44


def _refresh_general(owner, query_autostart):
    app, c = owner.app, owner.c
    if query_autostart and "prefs_autostart" in c:
        system = app.autostart_status()
        c["prefs_autostart"].setState_(int(bool(system.get("enabled"))))
        detail = "需要在系统设置的「登录项」中批准。" if system.get("needs_approval") else _GENERAL_ROWS[0][2]
        c["prefs_autostart_detail"].setStringValue_(detail)
    for key, _, _, default, _ in _GENERAL_ROWS:
        name = "prefs_" + key
        if default is not None and key != "autostart" and name in c:
            c[name].setState_(int(bool(app.cfg.get(key, default))))


def _refresh_appearance(owner):
    mode = owner.app.cfg.get("appearance", "system")
    if mode not in ("light", "dark"):
        mode = "system"
    _select(owner, "prefs_appearance", _APPEARANCES, mode)
    current = "深色" if art.dark() else "浅色"
    label = ("跟随 macOS  ·  " if mode == "system" else "当前  ·  ") + current
    if owner.c["prefs_effective"].stringValue() != label:
        owner.c["prefs_effective"].setStringValue_(label)
        stage = owner.c["prefs_theme_stage"]
        stage.setAccessibilityLabel_("设备工作台的%s外观预览" % current)
        stage.setNeedsDisplay_(True)


def _permission_state(st):
    # The engine's initial rc is 0 even before HID has ever been opened.
    ax = st.get("ax")
    try:
        rc = int(st.get("rc"))
    except (TypeError, ValueError):
        rc = None
    input_ok = None if rc is None or (rc == 0 and not st.get("running")) else rc == 0
    return (None if ax is None else bool(ax)), input_ok


def _refresh_permissions(owner, st):
    from dptouch_window import needs_relaunch

    c, app = owner.c, owner.app
    ax, input_ok = _permission_state(st)
    for (key, _, _), state in zip(_PERMISSIONS, (ax, input_ok)):
        status = c["prefs_perm_" + key + "_status"]
        status.setStringValue_("尚未检测" if state is None else "已授权" if state else "未授权")
        status.setTextColor_(A.NSColor.secondaryLabelColor() if state is None else
                             art.tint("permissions" if state else "appearance"))
    restart = needs_relaunch(getattr(app, "_boot_ax", None), getattr(app, "_boot_input", None), ax, input_ok)
    count = sum(state is True for state in (ax, input_ok))
    if restart:
        title, detail = "请重新启动应用", "macOS 的权限已更改，重新启动后生效。"
    elif count == 2:
        title, detail = "权限已就绪", "两项权限都已开启。连接平板后就可以使用输入桥接。"
    elif ax is False:
        title, detail = "请开启辅助功能", "打开辅助功能设置，找到 Mipad DP Touch 并打开开关。"
    elif input_ok is False:
        title, detail = "请开启输入监控", "在输入监控列表中允许 Mipad DP Touch 读取设备输入。"
    else:
        title, detail = "等待检测权限", "请先在「通用」中启用输入桥接，再检查权限状态。"
    state = ("attention" if restart or False in (ax, input_ok) else
             "ready" if count == 2 else "waiting")
    c["prefs_perm_plate"].update(state)
    c["prefs_perm_count"].setStringValue_("已授权  %d / 2" % count)
    c["prefs_perm_count"].setTextColor_(art.tint({"ready": "permissions", "attention": "appearance",
                                                  "waiting": "general"}[state]))
    c["prefs_perm_title"].setStringValue_(title)
    c["prefs_perm_step"].setStringValue_(detail)
    c["prefs_perm_relaunch"].setHidden_(not restart)
    selected = c["prefs_perm_relaunch" if restart else "prefs_perm_recheck"]
    if selected.superview() is None:
        c["prefs_perm_actions"].setSubviews_([selected])
    c["prefs_perm_followup"].setStringValue_("应用新权限" if restart else "刷新权限状态")
    c["prefs_perm_hint"].setStringValue_("请先保存正在处理的内容，再重新启动应用。" if restart else
                                         "重新检测会重连输入设备，并清零本次事件计数。")


def pen_gestures_active(owner, status):
    """True when navigation is selected or professional takeover is not ready."""
    return owner.app.cfg.get("pro_pen") is not True or not bool(status.get("pro_pen_ready"))


def _refresh_pen(owner, st):
    pro = owner.app.cfg.get("pro_pen") is True
    _select(owner, "prefs_pen", _PEN_MODES, "pro" if pro else "nav")
    if not pro:
        hint = "下方设置仅用于导航交互，修改后自动保存。"
    elif not pen_gestures_active(owner, st):
        hint = "专业笔已接管，导航手势已暂停。手指触控不受影响。"
    else:
        # 选了专业笔但没接管: 引擎仍在用导航手势, 文案必须与真实行为一致
        hint = "专业笔未接管，已回退至导航交互。"
        if not st.get("devices"):
            hint += " 连接具有可独占笔接口的受支持平板后可用。"
    owner.c["prefs_pen_hint"].setStringValue_(hint)


def scroll_zoom_enabled():
    """只读修饰键配合滚动的开关。当前放大倍率和触控调节状态与此无关。"""
    try:
        # 按用户和域读取单个键，避免跨进程修改后读到旧的应用偏好缓存。
        from CoreFoundation import CFPreferencesCopyValue, kCFPreferencesCurrentUser, kCFPreferencesAnyHost
        value = CFPreferencesCopyValue("closeViewScrollWheelToggle", "com.apple.universalaccess",
                                       kCFPreferencesCurrentUser, kCFPreferencesAnyHost)
        return value == 1  # CFBoolean 或数字 1。缺失或无法识别时不提示。
    except Exception:
        return False


def refresh(owner, status, force=False):
    """Synchronize visible content only. Pass the window's current engine snapshot.

    The host can also pass force=True on its usual slower login-item poll.
    Refresh never starts the bridge, requests permission, or writes preferences.
    """
    c = owner.c
    st = status or {}
    if "prefs_autostart" in c:
        _refresh_general(owner, query_autostart=force)
    if "prefs_appearance_system" in c:
        _refresh_appearance(owner)
    if "prefs_perm_ax_status" in c:
        _refresh_permissions(owner, st)
    if "prefs_pen_hint" in c:
        _refresh_pen(owner, st)
    if "scroll_zoom_hint" in c:
        zoom = scroll_zoom_enabled()
        c["scroll_zoom_hint"].setHidden_(not zoom)
        c["gesture_limits"].setHidden_(zoom)


def on_general(owner, sender):
    ident = sender.identifier()
    for key, _, _, default, action in _GENERAL_ROWS:
        if ident == "prefs_" + key:
            getattr(owner.app, action)(None)
            if default is not None:
                owner.refresh(force=True)
            return


def on_appearance(owner, sender):
    mode = _APPEARANCES[int(sender.tag())][0]
    if mode != owner.app.cfg.get("appearance", "system"):
        owner.app.set_appearance_mode(mode)
    # The action may rebuild the host. Sync its current controls, not the sender.
    _refresh_appearance(owner)


def on_permission(owner, sender):
    tag = int(sender.tag())
    if tag == len(_PERMISSIONS):
        owner.app.actRelaunch_(None)
    elif 0 <= tag < len(_PERMISSIONS):
        owner.app.perm_step(tag)
        owner.refresh(force=True)


def on_pen_mode(owner, sender):
    pro = int(sender.tag()) == 1
    if pro != (owner.app.cfg.get("pro_pen") is True):
        owner.app.actToggleProPen_(None)
    owner.refresh(force=True)


def _choices(owner, v, x, w, y, choices, prefix, action, height):
    gap = 12
    width = (w - (len(choices) - 1) * gap) / len(choices)
    for i, (key, title, desc) in enumerate(choices):
        rect = owner._r(x + i * (width + gap), y, width, height)
        b = _PreferenceChoice.alloc().initWithFrame_(rect)
        b.art = key
        b.caption = desc
        b.setButtonType_(A.NSButtonTypeRadio)
        b.setBordered_(False)
        b.setTitle_(title)
        b.setAccessibilityLabel_(title)
        if desc:
            b.setAccessibilityHelp_(desc)
        b.setFocusRingType_(A.NSFocusRingTypeExterior)
        b.setTag_(i)
        b.setTarget_(owner)
        b.setAction_(action)
        _add(owner, v, prefix + "_" + key, b)
    return y + height


def _select(owner, prefix, choices, selected):
    for key, _, _ in choices:
        b = owner.c.get(prefix + "_" + key)
        if b is not None:
            state = int(key == selected)
            if b.state() != state:
                b.setState_(state)
                b.setNeedsDisplay_(True)



def _rounded(x, y, w, h, radius):
    return A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(A.NSMakeRect(x, y, w, h), radius, radius)


def _fill(color, x, y, w, h, radius=0):
    color.setFill()
    _rounded(x, y, w, h, radius).fill()


def _line(color, width, *points):
    line = A.NSBezierPath.bezierPath()
    line.setLineWidth_(width)
    line.setLineCapStyle_(A.NSRoundLineCapStyle)
    line.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    line.moveToPoint_(points[0])
    for pt in points[1:]:
        line.lineToPoint_(pt)
    color.setStroke()
    line.stroke()


def _text(text, rect, size, bold=False):
    if text:
        p = A.NSMutableParagraphStyle.alloc().init()
        p.setAlignment_(A.NSTextAlignmentCenter)
        p.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        attrs = {
            A.NSParagraphStyleAttributeName: p,
            A.NSFontAttributeName: A.NSFont.boldSystemFontOfSize_(size) if bold else A.NSFont.systemFontOfSize_(size),
            A.NSForegroundColorAttributeName: A.NSColor.labelColor() if bold else A.NSColor.secondaryLabelColor(),
        }
        A.NSAttributedString.alloc().initWithString_attributes_(text, attrs).drawInRect_(rect)


class _PreferenceChoice(A.NSButton):
    """A native radio button with an illustrated tile instead of the default cell."""

    def acceptsFirstMouse_(self, event):
        # 菜单栏 App 的窗口常常不是 key: 第一击必须直接落到卡片上, 只激活 App 会读成"点了没反应"
        return True

    def mouseDown_(self, event):
        """卡片自己派发动作, 不走 NSButtonCell 的鼠标跟踪 (窗口非 key 时会吞掉点击)。"""
        import AppKit as _A
        self.setState_(_A.NSControlStateValueOn)
        self.setNeedsDisplay_(True)
        target, action = self.target(), self.action()
        if target is not None and action:
            _A.NSApp.sendAction_to_from_(action, target, self)

    def focusRingMaskBounds(self):
        return A.NSInsetRect(self.bounds(), 1, 1)

    def drawFocusRingMask(self):
        box = self.focusRingMaskBounds()
        art.box(box.origin.x, box.origin.y, box.size.width, box.size.height, 14).fill()

    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        selected = self.state() == A.NSControlStateValueOn
        accent = art.rgb(0xE65F41)
        shell = art.box(1, 1, w-2, h-2, 15)
        art.surface().setFill()
        shell.fill()
        if selected or self.isHighlighted():
            art.wash(accent, .10 if self.isHighlighted() else .04).setFill()
            shell.fill()
        art.stroke(accent if selected else art.border(), shell, 2 if selected else 1)
        pen = self.art in ("nav", "pro")
        if pen:
            art.pen_sample(9, 9, w-18, h-73, self.art == "pro")
            art.text(self.title(), 16, h-54, w-54, 15, bold=True)
            art.text(self.caption, 16, h-30, w-30, 12, A.NSColor.secondaryLabelColor())
        else:
            art.wallpaper(9, 9, w-18, h-54, 10)
            art.miniature((w-100)/2, 16, 100, 70, self.art)
            art.text(self.title(), 15, h-33, w-53, 14, bold=True)
        art.check(w-24, h-44 if pen else h-23, selected, accent)
