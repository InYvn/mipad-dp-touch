# -*- coding: utf-8 -*-
"""Native V4 settings content, without window or navigation ownership.

Builders consume the host's top-origin (x, w, y) and return the next y. The
host keeps the controls in ``owner.c``, forwards the four onPrefs…: selectors
listed below, and calls ``refresh(owner, status, force=...)`` from its normal
refresh loop. Only query login-item state on initial/forced or periodic passes.
"""

import AppKit as A
import objc


# (config key, label, description, default, existing app action)
_GENERAL = (
    ("启动", (
        ("autostart", "开机启动", "登录 macOS 时在后台启动。", False, "actAutostart_"),
        ("enabled", "自动启用桥接", "打开应用时启动输入桥接；更改立即生效。", True, "actToggleEnable_"),
    )),
    ("连接行为", (
        ("wake_with_tablet", "保持唤醒", "连接平板期间保持 Mac 唤醒。", True, "actWakeWithTablet_"),
        ("lock_on_disconnect", "断开锁屏", "平板断开后锁定 Mac。", False, "actLockDisconnect_"),
    )),
    ("软件更新", (
        ("update_auto", "自动检查更新", "启动后检查发行版本。", True, "actUpdateAuto_"),
        ("check", "检查更新", "查看是否有新的正式发行版本。", None, "actCheckUpdate_"),
    )),
)
_GENERAL_ROWS = tuple(row for _, rows in _GENERAL for row in rows)
_PERMISSIONS = (
    ("ax", "辅助功能", "允许应用发送点击、拖拽等系统输入事件。"),
    ("input", "输入监控", "允许应用读取平板的 HID 输入。"),
)
_APPEARANCES = (
    ("system", "跟随系统", ""), ("light", "浅色", ""), ("dark", "深色", ""),
)
_PEN_MODES = (
    ("nav", "导航交互", "点击、拖拽与滚动 · 适合日常桌面操作"),
    ("pro", "专业笔模式", "压感、倾斜与精细书写 · 适合绘画和笔记"),
)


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
        owner._settings_head(v, x, w, y, symbol, title, subtitle)
        return y + 72
    head = _label(title, owner._r(x, y, w, 36), size=26, bold=True)
    _add(owner, v, "page_title", head)
    _add(owner, v, "page_subtitle", _label(subtitle, owner._r(x, y + 40, w, 18), dim=True))
    return y + 72


def _section(owner, v, x, w, y, title):
    from dptouch_window import _label

    v.addSubview_(_label(title, owner._r(x, y, w, 18), size=11, bold=True, dim=True))
    return y + 22


def _panel(owner, v, x, w, y, count, row_h=62.0):
    """一组行的圆角面板 (先画底, 控件后加才在上面)。"""
    owner._card(v, y, row_h * count, x=x, w=w)
    return y


def _row(owner, v, x, w, y, title, desc, trailing, row_h=62.0, first=False):
    from dptouch_window import _label

    text_w = w - 36 - trailing - 12
    v.addSubview_(_label(title, owner._r(x + 18, y + 12, text_w, 18), size=13, bold=True))
    detail = _label(desc, owner._r(x + 18, y + 32, text_w, 16), size=11.5, dim=True)
    v.addSubview_(detail)
    return detail


def _divider(owner, v, x, w, y):
    from dptouch_window import _hline_view

    v.addSubview_(_hline_view(owner._r(x + 18, y, w - 36, 1)))


def build_general(owner, v, x, w, y):
    """Build General. The host forwards ``onPrefsGeneral:`` to ``on_general``."""
    from dptouch_window import _button

    y = _heading(owner, v, x, w, y, "通用", "管理启动、连接行为与软件更新。", "gearshape")
    for title, rows in _GENERAL:
        y = _section(owner, v, x, w, y, title)
        y = _panel(owner, v, x, w, y, len(rows))
        for j, (key, label, desc, default, _) in enumerate(rows):
            ry = y + j * 62.0
            if j:
                _divider(owner, v, x, w, ry)
            detail = _row(owner, v, x, w, ry, label, desc, 120)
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
            _add(owner, v, "prefs_" + key, control)
        y += 62.0 * len(rows) + 18
    _refresh_general(owner, query_autostart=True)
    return y


def build_appearance(owner, v, x, w, y):
    """Build Appearance. Forward ``onPrefsAppearance:`` to ``on_appearance``."""
    from dptouch_window import _label

    y = _heading(owner, v, x, w, y, "外观", "调整界面呈现方式。", "sun.max")
    y = _choices(owner, v, x, w, y, _APPEARANCES, "prefs_appearance", "onPrefsAppearance:", 112)
    v.addSubview_(_label("外观更改会即时应用到整个应用。", owner._r(x, y + 12, w, 18), dim=True))
    _refresh_appearance(owner)
    return y + 44


def build_permissions(owner, v, x, w, y):
    """Build Permissions. Forward ``onPrefsPermission:`` to ``on_permission``."""
    from dptouch_window import _button, _label

    y = _heading(owner, v, x, w, y, "权限", "在系统设置中管理 Mipad DP Touch 所需的权限。",
                 "checkmark.shield")
    y = _section(owner, v, x, w, y, "系统权限")
    y = _panel(owner, v, x, w, y, len(_PERMISSIONS))
    for tag, (key, title, desc) in enumerate(_PERMISSIONS):
        ry = y + tag * 62.0
        if tag:
            _divider(owner, v, x, w, ry)
        _row(owner, v, x, w, ry, title, desc, 184)
        status = _label("尚未检测", owner._r(x + w - 18 - 176, ry + 21, 72, 18), dim=True, right=True)
        _add(owner, v, "prefs_perm_" + key + "_status", status)
        button = _button("打开设置", owner._r(x + w - 18 - 96, ry + 17, 96, 26),
                         owner, "onPrefsPermission:")
        button.setAccessibilityLabel_("打开%s设置" % title)
        button.setTag_(tag)
        _add(owner, v, "prefs_perm_" + key, button)
    y += 62.0 * len(_PERMISSIONS) + 14
    _add(owner, v, "prefs_perm_hint", _label("", owner._r(x + 2, y + 12, w - 130, 18), dim=True))
    restart = _button("重新启动应用", owner._r(x + w - 18 - 104, y + 8, 104, 26),
                      owner, "onPrefsPermission:")
    restart.setTag_(len(_PERMISSIONS))
    restart.setHidden_(True)
    _add(owner, v, "prefs_perm_relaunch", restart)
    return y + 46


def build_pen_modes(owner, v, x, w, y):
    """Insert before the existing pen gesture rows; the host owns the page header.

    Forward ``onPrefsPenMode:`` to ``on_pen_mode``. Use ``pen_gestures_active``
    to keep the gesture controls usable when the engine falls back to navigation.
    """
    from dptouch_window import _label

    y = _section(owner, v, x, w, y, "输入模式") + 12
    y = _choices(owner, v, x, w, y, _PEN_MODES, "prefs_pen", "onPrefsPenMode:", 178)
    _add(owner, v, "prefs_pen_hint", _label("", owner._r(x, y + 12, w, 36), size=12, dim=True))
    _refresh_pen(owner, {})
    return y + 56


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
        c["prefs_perm_" + key + "_status"].setStringValue_(
            "尚未检测" if state is None else "已授权" if state else "未授权")
    restart = needs_relaunch(getattr(app, "_boot_ax", None), getattr(app, "_boot_input", None), ax, input_ok)
    c["prefs_perm_relaunch"].setHidden_(not restart)
    c["prefs_perm_hint"].setStringValue_("权限已变更；重新启动应用以使其生效。" if restart else "")


def pen_gestures_active(owner, status):
    """True when navigation is selected or professional takeover is not ready."""
    return owner.app.cfg.get("pro_pen") is not True or not bool(status.get("pro_pen_ready"))


def _refresh_pen(owner, st):
    pro = owner.app.cfg.get("pro_pen") is True
    _select(owner, "prefs_pen", _PEN_MODES, "pro" if pro else "nav")
    if not pro:
        hint = "导航模式使用下方笔手势配置。手指触控不受笔模式切换影响。"
    elif not pen_gestures_active(owner, st):
        hint = "专业笔已接管 · 导航手势暂停。手指触控不受影响。"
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
        c["scroll_zoom_hint"].setHidden_(not scroll_zoom_enabled())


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
        _rounded(box.origin.x, box.origin.y, box.size.width, box.size.height, 11).fill()

    def drawRect_(self, dirty):
        from dptouch_window import brand_color

        w, h = self.bounds().size
        on = self.state() == A.NSControlStateValueOn
        # 外观卡用青色描边、笔模式卡用品牌色 —— 与设计稿的两个强调色一致。
        tint = A.NSColor.systemTealColor() if self.art in ("system", "light", "dark") else brand_color()
        shell = _rounded(1, 1, w - 2, h - 2, 11)
        A.NSColor.controlBackgroundColor().setFill()
        shell.fill()
        if on or self.isHighlighted():
            tint.colorWithAlphaComponent_(0.14 if self.isHighlighted() else 0.07).setFill()
            shell.fill()
        (tint if on else A.NSColor.separatorColor()).setStroke()
        shell.setLineWidth_(2 if on else 1)
        shell.stroke()

        dot_x, dot_y = w - 23, h - 20
        dot = A.NSBezierPath.bezierPathWithOvalInRect_(A.NSMakeRect(dot_x - 7, dot_y - 7, 14, 14))
        if on:
            tint.setFill()
            dot.fill()
            d = 1 if self.isFlipped() else -1       # 视觉上的「下-上」才是对勾, 不随视图翻转变成 ^
            _line(A.NSColor.whiteColor(), 1.5, (dot_x - 4, dot_y),
                  (dot_x - 1, dot_y + 2 * d), (dot_x + 4, dot_y - 4 * d))
        else:
            A.NSColor.secondaryLabelColor().setStroke()
            dot.stroke()

        if self.art in ("nav", "pro"):
            _pen_art(w / 2 - 70, h - 116, self.art == "pro", tint)
            _text(self.title(), A.NSMakeRect(8, 34, w - 16, 21), 15, bold=True)
            _text(self.caption, A.NSMakeRect(8, 12, w - 16, 18), 11.5)
        else:
            _appearance_art(w / 2 - 48, 38, self.art)
            _text(self.title(), A.NSMakeRect(8, 11, w - 16, 20), 13, bold=True)


def _appearance_art(x, y, mode):
    # Fixed grayscale swatches depict both themes independently of the host theme.
    gray = A.NSColor.colorWithWhite_alpha_
    styles = (True, False) if mode == "system" else (mode == "dark",) * 2
    _fill(A.NSColor.separatorColor(), x, y, 96, 50, 6)
    for i, dark in enumerate(styles):
        half = x + 2 + i * 46
        _fill(gray(0.22 if dark else 0.94, 1), half, y + 2, 46, 46, 2)
        _fill(gray(0.39 if dark else 0.77, 1), half + 4, y + 7, 10, 36, 2)
        for j, length in enumerate((23, 18, 21)):
            _fill(gray(0.6 if dark else 0.70, 1), half + 18, y + 34 - j * 9, length, 3, 1)


def _pen_art(x, y, pro, tint):
    color = A.NSColor
    _fill(color.separatorColor(), x, y, 128, 70, 7)
    _fill(color.windowBackgroundColor(), x + 1, y + 1, 126, 68, 6)
    if pro:
        for i in range(8):
            for j in range(4):
                _fill(color.tertiaryLabelColor(), x + 10 + 15 * i, y + 10 + 16 * j, 1.5, 1.5, 0.75)
        start = (x + 12, y + 22)
        for width, end, c1, c2 in (
            (1.6, (35, 33), (19, 43), (28, 45)),
            (4.2, (67, 35), (47, 10), (56, 16)),
            (2.5, (99, 37), (79, 55), (86, 57)),
        ):
            path = A.NSBezierPath.bezierPath()
            path.setLineWidth_(width)
            path.setLineCapStyle_(A.NSRoundLineCapStyle)
            path.moveToPoint_(start)
            start = (x + end[0], y + end[1])
            path.curveToPoint_controlPoint1_controlPoint2_(start, (x + c1[0], y + c1[1]), (x + c2[0], y + c2[1]))
            tint.setStroke()
            path.stroke()
        tip = start
    else:
        _line(color.separatorColor(), 1, (x + 1, y + 55), (x + 127, y + 55))
        for i in range(3):
            _fill(color.secondaryLabelColor(), x + 7 + i * 6, y + 60, 3, 3, 1.5)
        _fill(color.separatorColor(), x + 8, y + 8, 31, 40, 4)
        for i in range(3):
            _fill(color.tertiaryLabelColor(), x + 13, y + 37 - i * 8, 17, 2, 1)
        _fill(color.separatorColor(), x + 48, y + 33, 63, 11, 4)
        _fill(tint.colorWithAlphaComponent_(0.30), x + 48, y + 14, 39, 12, 4)
        tip = (x + 79, y + 22)
        arrow = A.NSBezierPath.bezierPath()
        arrow.moveToPoint_(tip)
        for dx, dy in ((0, -19), (5, -13), (10, -20), (13, -18), (8, -11), (16, -11)):
            arrow.lineToPoint_((tip[0] + dx, tip[1] + dy))
        arrow.closePath()
        color.labelColor().setFill()
        arrow.fill()
    sx, sy = tip
    _line(color.secondaryLabelColor(), 7, (sx + 5, sy + 7), (sx + 30, sy + 43))
    _line(color.controlBackgroundColor(), 1.4, (sx + 7, sy + 8), (sx + 31, sy + 42))
    _line(color.labelColor(), 2, tip, (sx + 4, sy + 6))
