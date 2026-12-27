"""One native sound page. Changing the selected route is always silent."""
import AppKit as A
import dptouch_settings_art as art
from dptouch_preferences import _add
from dptouch_sound import parse_delay, saved_value, timing_text

# Segment indices are also the public playback modes understood by the host.
_ROUTES = ("仅 Mac mini", "仅平板", "同时播放", "左右立体声")
_DETAILS = ("使用 Mac mini 内置扬声器", "通过 DP 使用平板扬声器", "两台设备都播放完整的声音")


def build(o, parent, x, w, y):
    from dptouch_window import _TouchModeSegments, _label, _button, _Switch, _hline_view
    y = o._settings_head(parent, x, w, y, "speaker.wave.2", "声音", "正在检查音频设备…",
                         "停止", "onSound:")
    o.c["head_btn"].setIdentifier_("sound_stop")
    expanded = getattr(o, "_sound_expanded", False)

    def r(left, offset, width, h):
        return o._r(x + left, y + offset, width, h)

    def text(title, left, offset, width, size=13, *, key=None, bold=False, dim=False, right=False):
        return _add(o, parent, key, _label(title, r(left, offset, width, 21), size, bold, dim, right))

    def button(key, title, left, offset, width, *, primary=False):
        control = _button(title, r(left, offset, width, 30), o, "onSound:", primary=primary)
        return _add(o, parent, key, control)

    def toggle(key, title, left, offset, help_text):
        control = _Switch.alloc().initWithFrame_(r(left, offset, 36, 22))
        control.setTarget_(o)
        control.setAction_("onSound:")
        control.setAccessibilityLabel_(title)
        control.setAccessibilityHelp_(help_text)
        control.setToolTip_(help_text)
        return _add(o, parent, key, control)

    def slider(key, title, left, offset, width, lo, hi):
        s = A.NSSlider.alloc().initWithFrame_(r(left, offset, width, 26))
        s.setMinValue_(lo)
        s.setMaxValue_(hi)
        s.setContinuous_(key != "sound_volume")
        s.setTarget_(o)
        s.setAction_("onSound:")
        s.setAccessibilityLabel_(title)
        return _add(o, parent, key, s)

    def line(offset):
        parent.addSubview_(_hline_view(r(20, offset, w-40, 1)))

    # A single persistent opt-in. The transient Stop action remains in the
    # heading and menu bar, so leaving the page never ends an ongoing call.
    o._card(parent, y, 84, x=x, w=w)
    art.tile(parent, r(20, 22, 40, 40), "mic.fill", "sound", 22)
    text("平板麦克风", 74, 17, 91, 15, bold=True)
    text("", 170, 18, w-424, 12, key="sound_mic_state", bold=True)
    text("", 74, 44, w-328, 12, key="sound_mic_note", dim=True)
    text("应用调用时自动开麦", w-238, 31, 159, 13, right=True)
    toggle("dp_mic_auto", "应用调用时自动开麦", w-58, 30,
           "应用释放输入后停麦。系统输入电平表也会触发开麦，开麦时平板暂停播放。")

    y += 98
    o._card(parent, y, 182, x=x, w=w)
    art.tile(parent, r(20, 16, 34, 34), "speaker.wave.2.fill", "sound", 19)
    text("扬声器", 68, 23, 112, 15, bold=True)
    button("sound_restore", "恢复原输出", w-135, 18, 115)
    choices = _TouchModeSegments.alloc().initWithFrame_(r(18, 63, w-36, 32))
    choices.setSegmentCount_(len(_ROUTES))
    choices.setTrackingMode_(0)
    choices.setSegmentStyle_(5)
    choices.setAccessibilityLabel_("播放方式")
    for i, title in enumerate(_ROUTES):
        choices.setLabel_forSegment_(title, i)
        choices.setWidth_forSegment_((w-36)/len(_ROUTES), i)
    choices.setTarget_(o)
    choices.setAction_("onSound:")
    _add(o, parent, "sound_modes", choices)
    text("", 20, 119, w-378, 12.5, key="sound_sides")
    text("交换左右", w-345, 119, 66, 12.5, key="sound_swap_label", right=True)
    toggle("sound_swap", "交换左右声道", w-268, 119,
           "关闭时平板在左，打开时平板在右。两台设备各自的延迟补偿保持不变。")
    button("sound_play", "试听", w-210, 115, 89)
    button("sound_use", "使用", w-110, 115, 90, primary=True)
    applied = text("当前输出", w-110, 119, 90, 12.5, key="sound_current", bold=True)
    applied.setAlignment_(A.NSTextAlignmentCenter)
    applied.setTextColor_(art.tint("sound"))
    text("", 20, 151, w-40, 11.5, key="sound_play_note", dim=True)

    y += 196
    o._card(parent, y, 397 if expanded else 80, x=x, w=w)
    art.tile(parent, r(20, 22, 36, 36), "slider.horizontal.3", "sound", 20)
    text("音量与同步", 70, 16, 260, 15, bold=True)
    text("", 70, 42, w-222, 12, key="sound_saved", dim=True)
    more = button("sound_details", "收起" if expanded else "展开", w-110, 25, 90)
    more.setAccessibilityLabel_("收起音量与同步" if expanded else "展开音量与同步")
    if expanded:
        line(78)
        text("Mac mini 音量", 20, 98, 160, 13.5)
        slider("sound_volume", "Mac mini 实际音量，百分比", 188, 95, w-302, 0, 100)
        text("", w-106, 98, 86, 12, key="sound_vol_label", right=True)
        text("试听音量", 20, 141, 160, 13.5)
        slider("sound_db", "试听音量，单位 dBFS", 188, 138, w-302, -42, -6)
        text("", w-106, 141, 86, 12, key="sound_db_label", right=True)
        text("平板音量请用机身音量键调节。", 20, 170, w-40, 11.5, dim=True)
        line(204)
        text("手动同步", 20, 220, 132, 14, bold=True)
        text("", w-397, 220, 258, 13, key="sound_delay_label", bold=True, right=True)
        entry = A.NSTextField.alloc().initWithFrame_(r(w-123, 217, 64, 25))
        entry.setAlignment_(2)
        entry.setTarget_(o)
        entry.setAction_("onSound:")
        entry.cell().setSendsActionOnEndEditing_(True)
        entry.setAccessibilityLabel_("延迟补偿，单位毫秒")
        entry.setToolTip_("范围 −200 到 +200 毫秒。正数延后 Mac mini，负数延后平板。")
        _add(o, parent, "sound_ms", entry)
        text("毫秒", w-53, 221, 38, 12, dim=True)
        button("sound_minus", "−", 20, 250, 32).setAccessibilityLabel_("补偿减少一毫秒")
        slider("sound_delay", "补偿毫秒，向左延后平板，向右延后 Mac mini", 66, 251, w-132, -200, 200)
        button("sound_plus", "+", w-52, 250, 32).setAccessibilityLabel_("补偿增加一毫秒")
        text("−200  ·  延后平板", 20, 287, 180, 11.5, dim=True)
        text("延后 Mac mini  ·  +200", w-200, 287, 180, 11.5, dim=True, right=True)
        text("", 20, 314, w-40, 11.5, key="sound_sync_note", dim=True)
        button("sound_pulses", "同步试听", 20, 348, 109)
        button("sound_verify", "核对组合", 139, 348, 109)
        button("sound_sync_stop", "停止", w-237, 348, 79).setAccessibilityLabel_("停止同步试听")
        button("sound_zero", "归零", w-237, 348, 79)
        button("sound_apply", "应用到组合", w-148, 348, 128, primary=True)
        y += 411
        o._card(parent, y, 70, x=x, w=w)
        text("系统组合", 20, 11, 145, 13.5, bold=True)
        text("可在其他应用中单独选择播放组合。", 20, 36, w-296, 11.5, dim=True)
        button("sound_add", "添加到系统", w-258, 20, 119)
        button("sound_remove", "移除组合", w-130, 20, 110)
    if hasattr(o.app, "_sync_sound"):
        o.app._sync_sound(inspect=True)
    refresh(o)
    return y + (70 if expanded else 80)


def _show(field, value):
    value = str(value)
    if field.toolTip() == value:
        return
    field.setToolTip_(value)
    from dptouch_window import measure
    width = field.frame().size.width - 6
    short = value
    while len(short) > 2 and measure(short, field.font()) > width:
        short = short[:-2] + "…"
    field.setStringValue_(short)


def _mic_info(s, automatic, previous, error):
    if previous:
        return "旧工具运行中", "请先结束旧会话并退出 Mipad Mic。"
    if error:
        return "不可用", error
    if s.get("micBusy"):
        state = {"LIVE": "采音中", "START": "正在连接", "WAIT": "等待输入", "CLOSING": "正在停止"}
        return state.get(s.get("mic"), "使用中"), s.get("micText") or "开麦时平板暂停播放。"
    if s.get("mic") == "CHECK_OUTPUT":
        return "请检查播放", s.get("micText") or "平板无声时，请重新进入 DP 输入。"
    if "available" in s and not s["available"]:
        return "不可用", "此构建未包含平板麦克风组件。"
    if not automatic and s.get("available"):
        return "已关闭", "开麦时平板会暂停播放。应用释放输入后自动停麦。"
    if not s.get("device"):
        return "未连接", s.get("micText") or "请检查 USB 连接和 2.6.1 或更高版本的平板模块。"
    if s.get("micReady"):
        return "已就绪", "在应用中选择「%s」。开麦时平板会暂停播放。" % s["device"]
    return "未开麦", s.get("micText") or "正在检查有线连接…"


def refresh(o):
    c = o.c
    if "sound_modes" not in c:
        return
    sound = getattr(o.app, "sound", None)
    s = sound.state if sound else {}
    automatic = o.app.cfg.get("dp_mic_auto") is True
    error = sound.error if sound else ""
    previous = bool(sound and sound.previous_tool)
    active, busy = bool(s.get("micBusy")), s.get("busy")
    real = bool(o.app.enabled and not error)
    ready = real and not active and not busy and not previous
    mode = s.get("mode", -1)
    selected = getattr(o, "_sound_selection", None)
    if selected not in range(4):
        selected = int(mode) if mode in range(4) else int(bool(s.get("tablet")))
    if selected == mode:
        o._sound_selection = None  # Follow future system changes after selection.
    available = s.get(("mac", "tablet", "pair", "pair")[selected])
    caption = str(s.get("current", "正在检查…"))
    _show(c["page_subtitle"], error or ("当前输出  ·  " + caption if o.app.enabled else "桥接已暂停"))
    c["head_btn"].setHidden_(not (active or busy in ("pulses", "preview", "verify")))
    c["head_btn"].setAccessibilityLabel_("停止本次使用" if active else "停止试听")

    def allow(key, enabled):
        control = c[key]
        if bool(control.isEnabled()) != bool(enabled):
            control.setEnabled_(bool(enabled))
        control.setAlphaValue_(1.0 if enabled else .86)

    state, note = _mic_info(s, automatic, previous, error)
    _show(c["sound_mic_state"], state)
    _show(c["sound_mic_note"], note)
    c["sound_mic_state"].setTextColor_(A.NSColor.systemOrangeColor() if active else
                                     art.tint("sound") if s.get("micReady") else A.NSColor.secondaryLabelColor())
    c["dp_mic_auto"].setState_(int(automatic))
    allow("dp_mic_auto", automatic or (ready and s.get("available")))

    if c["sound_modes"].selectedSegment() != selected:
        c["sound_modes"].setSelectedSegment_(selected)
    allow("sound_modes", real and not busy)
    right = bool(sound and sound.tablet_right)
    if busy != "side":
        c["sound_swap"].setState_(int(right))
    for name in ("sound_swap", "sound_swap_label"):
        c[name].setHidden_(selected != 3)
    allow("sound_swap", selected == 3 and ready and s.get("pair"))
    sides = "左声道在 Mac mini，右声道在平板" if right else "左声道在平板，右声道在 Mac mini"
    _show(c["sound_sides"], sides if selected == 3 else _DETAILS[selected])
    c["sound_current"].setHidden_(selected != mode)
    c["sound_use"].setHidden_(selected == mode)
    allow("sound_play", ready and available)
    allow("sound_use", real and available and not busy and (not active or selected == 0) and selected != mode)
    for key, verb in (("sound_play", "试听"), ("sound_use", "使用")):
        c[key].setAccessibilityLabel_(verb + _ROUTES[selected])
    c["sound_restore"].setHidden_(not s.get("restore"))
    allow("sound_restore", ready and s.get("restore"))
    if previous:
        hint = note
    elif active:
        hint = "平板麦克风使用中，可切换到 Mac mini 或耳机。"
    elif not available and "mode" in s:
        hint = ("未检测到 Mac mini 扬声器。" if not selected else "请检查平板的 DP 连接。" if selected == 1
                else "组合需要连接平板和 Mac mini，两个输出均设为 48 kHz 双声道。")
    else:
        hint = s.get("message") or ("试听不会切换系统输出。" if selected == mode else "可先试听，点「使用」切换系统输出。")
    _show(c["sound_play_note"], hint)

    ms = saved_value(s)
    summary = ("已保存  ·  " + timing_text(ms) if ms is not None else
               "两种组合的补偿不同，应用后将统一" if "splitMS" in s else "调节音量和两台设备的播放时差")
    _show(c["sound_saved"], summary)
    allow("sound_details", not busy)
    if "sound_ms" not in c:
        return

    level = s.get("level", -1)
    muted = s.get("muted", True)
    allow("sound_volume", real and not busy and level >= 0 and not muted)
    if not c["sound_volume"].cell().isHighlighted():
        c["sound_volume"].setIntegerValue_(max(0, level))
    _show(c["sound_vol_label"], "不可调" if level < 0 else "已静音" if muted else "%d%%" % level)
    db = sound.db if sound else -22
    allow("sound_db", ready)
    c["sound_db"].setIntegerValue_(db)
    _show(c["sound_db_label"], "%d dBFS" % db)
    delay = sound.delay if sound else 0
    _show(c["sound_delay_label"], "延后 Mac mini" if delay > 0 else "延后平板" if delay < 0 else "无额外延迟")
    c["sound_delay"].setIntegerValue_(delay)
    if c["sound_ms"].currentEditor() is None:
        c["sound_ms"].setStringValue_(str(delay))
    editable = ready or busy == "pulses"
    for key, ok in (("sound_delay", True), ("sound_ms", True), ("sound_plus", delay < 200),
                    ("sound_minus", delay > -200), ("sound_zero", delay != 0)):
        allow(key, editable and ok)
    playing = busy in ("pulses", "verify")
    c["sound_zero"].setHidden_(playing)
    c["sound_sync_stop"].setHidden_(not playing)
    allow("sound_pulses", ready and s.get("pair"))
    allow("sound_verify", ready and "splitMS" in s)
    allow("sound_apply", ready and s.get("pair"))
    allow("sound_add", ready and s.get("pair"))
    allow("sound_remove", ready and s.get("hasPair"))
    default = "平板麦克风使用中，请先停麦。" if active else "哪台设备先响，就延后哪台。听到一声时停止。"
    _show(c["sound_sync_note"], note if previous else s.get("message") or default)


def activate(o, sender):
    key = str(sender.identifier())
    if sender is not o.c.get("head_btn" if key == "sound_stop" else key):
        return
    if key == "sound_details":
        o._sound_expanded = not getattr(o, "_sound_expanded", False)
        o._relayout(animate=False)
        scroll = o.c["settings_scroll"]
        if o._sound_expanded:
            scroll.documentView().scrollRectToVisible_(A.NSMakeRect(0, 0, 1, 1))
        o.win.makeFirstResponder_(o.c["sound_details"])
        return
    sound = getattr(o.app, "sound", None)
    if sound is None:
        return
    if key in ("sound_ms", "sound_apply", "sound_pulses"):
        field = o.c["sound_ms"]
        value = parse_delay(field.stringValue())
        if value is None:
            o.toast("请填入 −200 到 +200 之间的整数毫秒。")
            field.selectText_(None)
            return
        if value != sound.delay:
            sound.adjust(value)
    if key == "dp_mic_auto":
        o.app.set_auto_mic(bool(sender.state()))
    elif key == "sound_modes":
        o._sound_selection = int(sender.selectedSegment())
    elif key == "sound_swap":
        sound.command("side", value=int(bool(sender.state())))
    elif key in ("sound_stop", "sound_sync_stop"):
        sound.command("endMic" if sound.state.get("micBusy") else "cancel")
    elif key == "sound_db":
        sound.db = round(sender.doubleValue())
    elif key == "sound_volume":
        sound.command("volume", value=round(sender.doubleValue()))
    elif key == "sound_delay":
        sound.adjust(sender.doubleValue())
    elif key in ("sound_plus", "sound_minus", "sound_zero"):
        sound.adjust(0 if key == "sound_zero" else sound.delay + (1 if key == "sound_plus" else -1))
    elif key in ("sound_use", "sound_play"):
        selected = int(o.c["sound_modes"].selectedSegment())
        if selected in range(4):
            sound.command("choose" if key == "sound_use" else "preview", selected)
    elif key in ("sound_add", "sound_remove", "sound_restore", "sound_apply", "sound_pulses", "sound_verify"):
        sound.command(key[6:])
    refresh(o)
