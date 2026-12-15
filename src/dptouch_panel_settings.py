"""DP-in picture and bridge coordinates in the native Display settings page."""
import objc
import AppKit as A

import dptouch_mapping as M
import dptouch_mirror as MIRROR
import dptouch_audio as AUDIO
import dptouch_pen_guide as GUIDE
import dptouch_viewport as VP
from dptouch_preferences import _add, _fill, _line


class PanelPreview(A.NSView):
    """Render the oriented tablet, its physical top edge and the active image."""
    def drawRect_(self, dirty):
        from dptouch_window import brand_color
        panel = getattr(self, "panel", M.PanelMap())
        w, h = self.bounds().size
        portrait = panel.angle in (90, 270)
        pw, ph = (h * 2/3, h) if portrait else (h * 1.5, h)
        px = (w - pw) / 2
        _fill(A.NSColor.colorWithWhite_alpha_(.15, 1), px, 0, pw, ph, 7)
        left, top, width, height = panel.viewport
        iw, ih = (pw - 10) * width, (ph - 10) * height
        ix, iy = px + 5 + left * (pw - 10), 5 + top * (ph - 10)
        _fill(A.NSColor.colorWithWhite_alpha_(.97, 1), ix, iy, iw, ih, 3)
        _fill(brand_color(), ix + 3, iy + ih - 6, iw - 6, 3, 1)
        ink = A.NSColor.colorWithWhite_alpha_(.73, 1)
        for idx in range(3):
            ty = iy + ih * (.66 - .16 * idx)
            _line(ink, 1.5, (ix + iw * .11, ty), (ix + iw * (.65 if idx == 2 else .87), ty))
        # The camera marks the physical top edge even at 180°.
        cx, cy = {0: (w/2, ph-2.5), 90: (px+pw-2.5, ph/2),
                  180: (w/2, 2.5), 270: (px+2.5, ph/2)}[panel.angle]
        _fill(A.NSColor.whiteColor(), cx-1.4, cy-1.4, 2.8, 2.8, 1.4)


def build_mapping(owner, v, x, w, y):
    from dptouch_window import _TouchModeSegments, _label, _button

    def control(key, label, titles):
        def make(rect):
            seg = _TouchModeSegments.alloc().initWithFrame_(rect)
            seg.setSegmentCount_(len(titles))
            seg.setTrackingMode_(0)
            seg.setSegmentStyle_(5)
            for i, title in enumerate(titles):
                seg.setLabel_forSegment_(title, i)
                seg.setWidth_forSegment_(rect.size.width / len(titles), i)
            seg.setTarget_(owner)
            seg.setAction_("onPanelMap:")
            seg.setAccessibilityLabel_(label)
            owner.c[key] = seg
            return seg
        return make

    def preview(parent, top, inner_w):
        view = PanelPreview.alloc().initWithFrame_(owner._r(x+20, top+14, 148, 86))
        view.setAccessibilityElement_(True)
        view.setAccessibilityRole_("AXImage")
        _add(owner, parent, "panel_preview", view)
        _add(owner, parent, "panel_status", _label("", owner._r(x+190, top+13, w-210, 18),
                                                    size=13, bold=True))
        _add(owner, parent, "panel_detail", _label("", owner._r(x+190, top+36, w-210, 17),
                                                    size=11.5, dim=True))
        strip = A.NSView.alloc().initWithFrame_(owner._r(x+190, top+65, w-366, 28))
        parent.addSubview_(strip)
        _add(owner, strip, "panel_help", _label("", A.NSMakeRect(0, 5, w-366, 18),
                                               size=11.5, dim=True))
        _add(owner, strip, "mirror_measure", _button(
            "实测黑边…", A.NSMakeRect(0, 0, 106, 28), owner, "onMirrorMeasure:", small=True))
        _add(owner, strip, "mirror_reset", _button(
            "恢复估算", A.NSMakeRect(114, 0, 102, 28), owner, "onMirrorReset:", small=True))
        owner.c["mirror_reset"].setToolTip_("只清除当前方向和画面尺寸的实测黑边")
        _add(owner, parent, "panel_settings", _button("打开显示器设置…",
             owner._r(x+w-165, top+65, 145, 28), owner.app, "actOpenDisplaySettings:", small=True))

    def mirror(parent, top, inner_w):
        parent.addSubview_(_label("临时镜像与扩展", owner._r(x+20, top+10, w-264, 18), 13.5))
        _add(owner, parent, "mirror_detail", _label(
            "", owner._r(x+20, top+32, w-264, 17), size=11.5, dim=True))
        _add(owner, parent, "mirror_keep", _button(
            "保留", owner._r(x+w-227, top+16, 82, 28), owner, "onMirrorKeep:", small=True))
        _add(owner, parent, "mirror_action", _button(
            "试用镜像", owner._r(x+w-135, top+16, 115, 28), owner, "onMirrorAction:", small=True))

    end = owner._group(v, x, y, w, [
        dict(title="输入方向", desc="跟随系统旋转，或指定平板顺时针转过的角度", cw=320,
             control=control("panel_rotation", "输入方向", ("自动", "0°", "90°", "180°", "270°"))),
        dict(title="画面范围", desc="自动仅在镜像时按比例排除黑边", cw=320,
             control=control("panel_fit", "画面范围", ("自动", "铺满屏幕", "等比留边"))),
        dict(h=114, full=preview),
        dict(h=60, full=mirror),
    ], title="方向与镜像", note="调整桥接笔、兼容触控和画布插件的落点。系统原生手指触控仍由 macOS 处理。")
    refresh_mapping(owner)
    return end + 10


def refresh_mapping(owner):
    refresh_mirror(owner)
    cfg, c = owner.app.cfg, owner.c
    angle = M.rotation(cfg.get("panel_rotation"))
    fit = M.fit(cfg.get("panel_fit"))
    c['panel_rotation'].setSelectedSegment_(M.ROTATIONS.index(angle))
    c['panel_fit'].setSelectedSegment_(M.FITS.index(fit))
    target = getattr(getattr(owner.app, "engine", None), "target", {}) or {}
    live = (target.get('panel') and target.get('takeover') and target.get('rect')
            and target.get('kind') != 'auto')
    if live:
        panel = M.for_target(target, cfg)
        caption = ("镜像" if panel.mirrored else "平板屏幕") + " · %d°" % panel.angle
        caption += " · %d × %d" % tuple(target['rect'][2:])
    else:
        # This is deliberately an example, never evidence of a live device.
        example = dict(rect=(0, 0, 1920, 1080), panel=True, takeover=True, mirrored=True)
        panel = M.for_target(example, cfg)
        caption = "16∶9 镜像示例 · %d°" % panel.angle
    detail = "黑边" + VP.describe(*panel.viewport[2:]) if panel.bars else "整块屏幕均可落笔"
    screen = VP.surface(target, panel.angle) if live and fit == "auto" else None
    records = cfg.get("mirror_viewports")
    measured = VP.lookup(records, screen)
    owner._mirror_measurement = (screen, measured)
    if measured:
        detail = "实测 · " + detail
    note = "画面旋转请在系统设置中调整。"
    if live and panel.mirrored:
        if fit != "auto":
            note = "将画面范围设为自动，可用笔实测黑边。"
        elif owner.app.mirror_preview.phase not in ("idle", "kept"):
            note = "保留镜像后，可用笔实测黑边。"
        else:
            note = "专业笔就绪后，可在双屏镜像中实测黑边。"
    ctx = GUIDE.context(owner.app, mirror=True) if screen else None
    ready = bool(ctx and ctx[0] == screen and ctx[1] == panel.viewport)
    c["panel_help"].setHidden_(ready or measured is not None)
    c["panel_help"].setStringValue_(note)
    c["mirror_measure"].setHidden_(not ready and measured is None)
    c["mirror_measure"].setEnabled_(ready)
    c["mirror_reset"].setHidden_(measured is None)
    c["mirror_reset"].setEnabled_(bool(measured and owner.app.enabled))
    if not live:
        detail += " · 以已识别的平板为目标时生效"
    elif angle != "auto" and angle != M.system_angle(target.get("rotation")):
        detail += " · 输入方向已覆盖系统角度"
    c['panel_status'].setStringValue_(caption)
    c['panel_detail'].setStringValue_(detail)
    preview = c['panel_preview']
    preview.setAccessibilityLabel_(caption + "，" + detail)
    if getattr(preview, "panel", None) != panel:
        preview.panel = panel
        preview.setNeedsDisplay_(True)


def measure(owner, *, reset=False):
    app = owner.app
    screen, previous = owner._mirror_measurement
    target = app.engine.target
    panel = M.for_target(target, app.cfg)
    records = app.cfg.get("mirror_viewports")
    if (app.enabled and not app._quitting and screen and M.fit(app.cfg.get('panel_fit')) == 'auto'
            and VP.surface(target, panel.angle) == screen and VP.lookup(records, screen) == previous):
        if reset and previous is not None:
            GUIDE.discard(app)
            app._apply(mirror_viewports=VP.store(records, screen, None))
        elif not reset:
            if not GUIDE.start(app, mirror=True):
                owner.c['panel_detail'].setStringValue_("请确认镜像画面和专业笔均已就绪")
                return
    refresh_mapping(owner)


def refresh_mirror(owner):
    session = owner.app.mirror_preview
    action, keep = owner.c["mirror_action"], owner.c["mirror_keep"]
    phase = session.phase
    keep.setHidden_(phase not in ('preview', 'confirming'))
    keep.setEnabled_(phase == 'preview' and session.seconds > 0)
    if not session.busy:
        pair = MIRROR.current() if owner.app.enabled else None
        owner._mirror_pair = pair
        title = "试用" + (pair.opposite().name if pair else "镜像")
        hint = ("试用 15 秒，确认后保留至断开、暂停或退出" if pair else
                "仅连接主屏和一块已识别的小米副屏时可用")
        if not owner.app.enabled:
            hint = "桥接已暂停"
        elif session.message:
            hint = session.message
        action.setEnabled_(pair is not None)
    else:
        title = "结束试用" if phase != 'kept' else "恢复原模式"
        action.setEnabled_(phase != 'stopping')
        mode = session.before.opposite().name
        hint = {"starting": "正在检查" + mode + "是否生效…",
                "preview": "%s试用中，%d 秒后自动结束" % (mode, session.seconds),
                "confirming": "正在确认当前布局…",
                "kept": mode + "中 · 断开、暂停或退出时结束",
                "stopping": "正在检查系统是否恢复原模式…"}.get(phase, "")
    if action.title() != title:
        action.setTitle_(title)
    owner.c["mirror_detail"].setStringValue_(hint)


def mirror_action(owner):
    app = owner.app
    if app.mirror_preview.busy:
        app.mirror_preview.stop()
    elif app.enabled and not app._quitting:
        if owner.mode_panel.isVisible():
            owner.mode_panel.orderOut_(None)
        app.brightness_probe.cancel()
        GUIDE.discard(app)
        app.mirror_preview.start(owner._mirror_pair)
        if app.mirror_preview.busy:
            app._disp_tick = 0
    refresh_mirror(owner)
    owner._sync_display()


def on_mapping(owner):
    i, j = (owner.c[k].selectedSegment() for k in ("panel_rotation", "panel_fit"))
    if not owner._syncing and 0 <= i < len(M.ROTATIONS) and 0 <= j < len(M.FITS):
        owner.app._apply(panel_rotation=M.ROTATIONS[i], panel_fit=M.FITS[j])
        refresh_mapping(owner)


def build_dimming(owner, v, x, w, y):
    from dptouch_window import _button, _label

    def row(parent, top, inner_w):
        parent.addSubview_(_label("软件调光", owner._r(x+20, top+12, 110, 18), size=13.5))
        _add(owner, parent, "dp_dim_hint", _label(
            "", owner._r(x+135, top+13, w-155, 17), size=11.5, dim=True, right=True))
        slider = A.NSSlider.alloc().initWithFrame_(owner._r(x+18, top+39, w-190, 24))
        slider.setMinValue_(25)
        slider.setMaxValue_(100)
        slider.setContinuous_(True)
        slider.setTarget_(owner)
        slider.setAction_("onPanelDim:")
        slider.setAccessibilityLabel_("平板画面亮度，软件调光")
        _add(owner, parent, "dp_dim", slider)
        _add(owner, parent, "dp_dim_level", _label(
            "", owner._r(x+w-166, top+42, 49, 18), size=12, right=True))
        _add(owner, parent, "dp_dim_reset", _button("恢复", owner._r(x+w-102, top+38, 82, 26),
                                                   owner, "onPanelDimReset:", small=True))

    def hardware(parent, top, inner_w):
        parent.addSubview_(_label("DDC/CI 亮度", owner._r(x+20, top+10, w-180, 18), size=13.5))
        _add(owner, parent, "dp_brightness_status", _label(
            "", owner._r(x+20, top+32, w-180, 17), size=11.5, dim=True))
        _add(owner, parent, "dp_brightness_check", _button(
            "读取亮度", owner._r(x+w-130, top+16, 110, 28), owner, "onPanelBrightness:", small=True))

    end = owner._group(v, x, y, w, [dict(h=78, full=row), dict(h=60, full=hardware)],
                       title="平板画面亮度",
                       note="滑杆只调暗画面，不改变硬件背光。断开、暂停、显示布局变化或退出时恢复。")
    refresh_dimming(owner)
    return end + 10


def refresh_dimming(owner):
    keys = getattr(owner.app, "function_keys", None)
    target = keys.panel_display_id() if keys and owner.app.enabled else None
    owner._dim_display_id = target
    level = keys.level if keys else 100
    if not owner.app.enabled:
        hint = "桥接已暂停"
    elif target is None:
        hint = "连接一块已识别的非镜像平板后可用"
    else:
        hint = "仅在本次连接生效"
    owner.c["dp_dim_hint"].setStringValue_(hint)
    owner.c["dp_dim"].setEnabled_(target is not None)
    owner.c["dp_dim"].setIntegerValue_(level)
    owner.c["dp_dim_level"].setStringValue_("%d%%" % level)
    owner.c["dp_dim_reset"].setEnabled_(level < 100)
    probe = owner.app.brightness_probe
    if probe.target is not None and probe.target != target:
        probe.cancel()
    ready = target is not None and not owner.app.mirror_preview.busy
    owner.c["dp_brightness_check"].setEnabled_(ready and probe.child is None)
    owner.c["dp_brightness_status"].setStringValue_(
        probe.message or ("只查询屏幕报告的亮度，不更改设置" if ready else
                          "请在独立显示且未试用布局时读取"))


def read_brightness(owner):
    app = owner.app
    if app.enabled and not app._quitting and not app.mirror_preview.busy:
        app.brightness_probe.start(owner._dim_display_id, app.function_keys.panel_display_id())
    refresh_dimming(owner)


def on_dimming(owner, level):
    if owner._syncing:
        return
    if level == 100 or owner.app.enabled:
        keys = owner.app.function_keys
        if keys.set_panel_level(level, owner._dim_display_id):
            owner.c["dp_dim_level"].setStringValue_("%d%%" % keys.level)
            owner.c["dp_dim"].setIntegerValue_(keys.level)
            owner.c["dp_dim_reset"].setEnabled_(keys.level < 100)
            return
    refresh_dimming(owner)


def build_audio(owner, v, x, w, y):
    from dptouch_window import _Switch, _button, _label

    def toggle(rect):
        sw = _Switch.alloc().initWithFrame_(A.NSMakeRect(rect.origin.x, rect.origin.y + 2, 36, 22))
        sw.setBordered_(False)
        sw.setTitle_("")
        sw.setTarget_(owner)
        sw.setAction_("onPanelAudio:")
        sw.setAccessibilityLabel_("连接平板时切换声音输出")
        owner.c["dp_audio_follow"] = sw
        return sw

    def route(parent, top, inner_w):
        parent.addSubview_(_label("平板音频", owner._r(x + 20, top + 10, w - 190, 18), 13.5))
        _add(owner, parent, "dp_audio_status", _label(
            "", owner._r(x + 20, top + 31, w - 190, 18), size=11.5, dim=True))
        _add(owner, parent, "dp_audio_choices", _button(
            "选择输出…", owner._r(x + w - 148, top + 16, 128, 26), owner, "onPanelAudioChoices:", small=True))

    end = owner._group(v, x, y, w, [
        dict(title="连接时切换播放设备", desc="仅切换 Mac 默认声音输出，不调节音量", cw=36, control=toggle),
        dict(h=60, full=route),
    ], title="DP 音频", note="断开或暂停时尝试恢复原输出。手动切到耳机等其他设备后，本次连接不再自动切换。")
    refresh_audio(owner)
    return end + 10


def refresh_audio(owner):
    cfg = owner.app.cfg
    enabled = cfg.get("dp_audio_follow") is True
    owner.c["dp_audio_follow"].setState_(int(enabled))
    controller = getattr(owner.app, "dp_audio", None)
    preferred = cfg.get("dp_audio_output", AUDIO.AUTO)
    selected = AUDIO.unique(controller.options, preferred) if controller else None
    label = ("自动识别" if preferred == AUDIO.AUTO else
             (selected.name or "已绑定输出") if selected else "已绑定输出")
    message = controller.message if controller else "未开启"
    if enabled and not owner.app.enabled:
        message = "桥接已暂停"
    status = owner.c["dp_audio_status"]
    status.setStringValue_((label if len(label) <= 12 else label[:11] + "…") + " · " + message)
    status.setToolTip_(label + " · " + message)


def audio_menu(owner):
    """Resolve items when the menu opens; carry the UID token, never its index."""
    menu = A.NSMenu.alloc().initWithTitle_("")
    choices = [(AUDIO.AUTO, "自动识别小米平板")]
    outputs = owner.app.dp_audio.inspect()
    for output in outputs:
        if not AUDIO.unique(outputs, output.key):
            continue
        kind = "DP" if output.transport == b"dprt" else "HDMI"
        name = output.name or "未命名输出"
        if sum(o.name == output.name for o in outputs) > 1:
            name += " · " + output.key[:5]
        choices.append((output.key, name + "  (" + kind + ")"))
    for value, title in choices:
        item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "onPanelAudioPick:", "")
        item.setTarget_(owner)
        item.setRepresentedObject_(value)
        item.setState_(int(value == owner.app.cfg.get("dp_audio_output", AUDIO.AUTO)))
        menu.addItem_(item)
    if len(choices) == 1:
        menu.setAutoenablesItems_(False)
        item = menu.addItemWithTitle_action_keyEquivalent_("未找到可用的 DP 或 HDMI 输出", None, "")
        item.setEnabled_(False)
    return menu
