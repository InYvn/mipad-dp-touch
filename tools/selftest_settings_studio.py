#!/usr/bin/env python3
"""Exercise the native settings and extension browser without HID or user settings."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sandbox = tempfile.TemporaryDirectory(prefix="dptouch-settings-")
os.environ.update(DPTOUCH_TEST_DIR=sandbox.name, DPTOUCH_PLUGINS_DIR=sandbox.name + "/plugins",
                  DPTOUCH_SELFTEST_WINDOW="exit", DPTOUCH_HOST_FAMILY="Mac mini")

import AppKit as A
import dptouch as D
import dptouch_display as DP
import dptouch_gallery as gallery
import dptouch_gesture_guide as guide
import dptouch_settings_art as art
import dptouch_plugin as plugins
import dptouch_window as W


class Host:
    """Only the settings surface. Do not start the real input service or updater."""
    def __init__(self):
        self.cfg = dict(D.DEFAULTS, pro_pen=False, natural="on", smooth_scroll=False)
        self.enabled = self._boot_ax = self._boot_input = True
        self.st = dict(ax=True, running=True, rc=0, selected_mode="native", touch_iface=True,
                       pro_pen_ready=True, devices=[("小米平板", 1, 1, True)])
        self.screens = [dict(id=1, name="内建显示器", builtin=True, bounds=(0, 0, 1680, 1050)),
                        dict(id=2, name="MI DISPLAY", builtin=False, bounds=(-1704, -9, 1704, 1136))]
        self._disp_tgt = dict(id=2, name="MI DISPLAY", w=1704, h=1136, verified=True)
        self._disp_modes = self._disp_opts = [dict(w=1704, h=1136, hz=hz, hidpi=True, pw=3408, ph=2272)
                                              for hz in (60, 120)]
        self._tgt_opts = self.target_choices()
        self._plug_ctls, self._plug_records = {}, {}
        self.engine = SimpleNamespace(status=lambda: self.st, target=dict(id=2, label="MI DISPLAY"),
                                      alignment_context=lambda: None, touch_iface=True)
        self.edid = SimpleNamespace(status=lambda: dict(state="applied", readback_after=(280, 190)))
        self.log_errors, self.targets = [], []
        if hasattr(W, "PANEL"):
            import dptouch_mirror
            from dptouch_brightness import BrightnessProbe
            self.mirror_preview = dptouch_mirror.Preview()
            self.brightness_probe = BrightnessProbe()

    def target_choices(self):
        return [("auto", "自动 · 跟随光标"), ("tablet", "平板所在屏"), ("1", "内建显示器"), ("2", "MI DISPLAY")]

    def set_target(self, value):
        self.targets.append(value)

    def _disp_pick(self, *args):
        return self._disp_tgt

    def autostart_status(self):
        return dict(enabled=False, needs_approval=False, mechanism="test")

    def edid_status(self):
        return self.edid.status()

    def set_appearance_mode(self, mode):
        self.cfg["appearance"] = mode

    def set_smooth_scroll(self, active):
        self.cfg["smooth_scroll"] = active

    def set_scroll_feel(self, profile, speed):
        self.cfg.update(smooth_profile=profile, smooth_speed=speed)

    def log(self, msg):
        if "失败" in msg or "异常" in msg:
            self.log_errors.append(msg)


def draw(view):
    rect = view.bounds()
    bitmap = view.bitmapImageRepForCachingDisplayInRect_(rect)
    view.cacheDisplayInRect_toBitmapImageRep_(rect, bitmap)
    return bytes(bitmap.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {}))


class SettingsStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        A.NSApplication.sharedApplication()
        A.NSApp.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)

    def setUp(self):
        self.app = Host()
        for fixture in (patch.object(DP, "displays", lambda: self.app.screens),
                        patch.object(DP, "current", lambda did: self.app._disp_modes[1])):
            fixture.start()
            self.addCleanup(fixture.stop)
        self.w = W.SettingsWindow.alloc().initWithApp_appName_version_(self.app, "Mipad DP Touch", D.APP_VERSION)
        self.w._last_st = self.app.st
        self.w._disp_wh = (1704, 1136)
        self.addCleanup(self.w.win.orderOut_, None)

    def tearDown(self):
        self.assertFalse(self.app.log_errors)

    def goto(self, page):
        self.w.page = page
        self.w._relayout(animate=False)
        self.w._refresh(self.app.st, True)
        self.assertLayout()
        return self.w.c

    def assertLayout(self):
        c = self.w.c
        views = [self.w.win.contentView()]
        for key in ("settings_scroll", "market_scroll"):
            if key in c:
                views.append(c[key].documentView())
        views += [v for k, v in c.items() if k.startswith("display_section_")]
        for view in views:
            self.assertEqual(W.check_layout(view), [])

    def dispatch(self, control):
        self.assertTrue(A.NSApp.sendAction_to_from_(control.action(), control.target(), control))

    def test_appearance_native_selection(self):
        c = self.goto("appearance")
        for key in ("dark", "light", "system"):
            c["prefs_appearance_" + key].performClick_(None)
            self.assertEqual(self.app.cfg["appearance"], key)
            for mode in ("light", "dark", "system"):
                self.assertEqual(c["prefs_appearance_" + mode].state(), int(mode == key))

    def test_sound_sections_and_commands_with_no_hardware(self):
        import dptouch_sound as sound
        from unittest.mock import Mock
        self.app.sound = host = sound.Sound(print)
        host.command = Mock()
        self.app.set_auto_mic = lambda v: self.app.cfg.update(dp_mic_auto=v)
        state = dict(available=True, mac=True, tablet=True, pair=True, mode=0,
                     device="Capture Inactive", mic="OFF", micBusy=False, level=79, muted=False,
                     splitMS=76, togetherMS=76, current="Mac mini 扬声器")
        host.update(state)
        self.goto("display")
        self.dispatch(self.w.c["open_sound"])
        self.assertEqual(self.w.page, "sound")
        c = self.w.c
        self.assertEqual(c["sound_modes"].selectedSegment(), 0)
        self.assertTrue(c["sound_swap"].isHidden())
        self.assertIn("76", c["sound_saved"].stringValue())
        retired = {"sound_once", "sound_brief", "sound_simulate", "sound_measure", "sound_input", "sound_tabs"}
        self.assertFalse(retired.intersection(c))
        self.assertNotIn("sound_delay", c)
        self.assertFalse(c["dp_mic_auto"].state())
        c["dp_mic_auto"].performClick_(None)
        self.assertTrue(self.app.cfg["dp_mic_auto"])
        host.update(dict(state, micReady=True))
        W.SOUND_PAGE.refresh(self.w)
        self.assertIn("Capture Inactive", c["sound_mic_note"].stringValue())
        self.assertEqual(c["sound_mic_state"].stringValue(), "已就绪")
        self.assertLayout()
        for i in (1, 2, 0, 3):
            c["sound_modes"].setSelectedSegment_(i)
            self.dispatch(c["sound_modes"])
            self.assertEqual(c["sound_swap"].isHidden(), i != 3)
            self.assertEqual(c["sound_use"].isEnabled(), i != 0)
            self.assertEqual(c["sound_use"].isHidden(), i == 0)
            self.assertEqual(c["sound_current"].isHidden(), i != 0)
            self.assertLayout()
        host.command.assert_not_called()
        self.dispatch(c["sound_play"])
        host.command.assert_called_once_with("preview", 3)
        self.dispatch(c["sound_use"])
        host.command.assert_called_with("choose", 3)
        host.command.reset_mock()
        swap = c["sound_swap"]
        self.assertTrue(swap.isEnabled())
        self.assertFalse(swap.state())
        self.assertEqual(c["sound_sides"].stringValue(), "左声道在平板，右声道在 Mac mini")
        swap.performClick_(None)
        host.command.assert_called_once_with("side", value=1)
        host.update(dict(state, mode=3, tabletRight=True, current="Mac mini 左 · 平板右", restore=True))
        W.SOUND_PAGE.refresh(self.w)
        self.assertLayout()
        self.assertTrue(swap.state())
        self.assertTrue(swap.isEnabled())
        self.assertFalse(c["sound_use"].isEnabled())
        self.assertFalse(c["sound_restore"].isHidden())
        self.assertEqual(c["sound_sides"].stringValue(), "左声道在 Mac mini，右声道在平板")
        swap.performClick_(None)
        host.command.assert_called_with("side", value=0)
        host.command.reset_mock()
        for busy in (dict(pair=False), dict(busy="preview"), dict(busy="side"), dict(micBusy=True)):
            host.update(dict(state, mode=3, **busy))
            W.SOUND_PAGE.refresh(self.w)
            self.assertFalse(swap.isEnabled())
        host.update(dict(state, micBusy=True, mic="LIVE"))
        W.SOUND_PAGE.refresh(self.w)
        self.assertFalse(c["head_btn"].isHidden())
        self.assertTrue(c["dp_mic_auto"].isEnabled())
        self.assertFalse(c["sound_play"].isEnabled())
        self.dispatch(c["head_btn"])
        host.command.assert_called_once_with("endMic")
        host.update(dict(state, tabletRight=False))
        W.SOUND_PAGE.refresh(self.w)
        self.assertTrue(c["head_btn"].isHidden())
        self.assertFalse(swap.state())
        self.dispatch(c["sound_details"])
        c = self.w.c
        self.assertFalse(retired.intersection(c))
        self.assertLayout()
        self.assertEqual(c["sound_delay"].integerValue(), 76)
        self.dispatch(c["sound_plus"])
        self.assertEqual(c["sound_delay"].integerValue(), 77)
        host.update(dict(state, busy="pulses"))
        W.SOUND_PAGE.refresh(self.w)
        self.assertFalse(c["sound_sync_stop"].isHidden())
        self.assertTrue(c["sound_zero"].isHidden())
        self.assertLayout()
        self.dispatch(c["sound_sync_stop"])
        host.command.assert_called_with("cancel")
        host.update(state)
        W.SOUND_PAGE.refresh(self.w)
        self.assertTrue(c["sound_sync_stop"].isHidden())
        self.assertEqual(c["sound_delay"].integerValue(), 77)
        c["sound_ms"].setStringValue_("−35")
        self.dispatch(c["sound_ms"])
        self.assertEqual(host.delay, -35)
        self.assertEqual(c["sound_delay_label"].stringValue(), "延后平板")
        self.dispatch(c["sound_apply"])
        host.command.assert_called_with("apply")
        self.dispatch(c["sound_details"])
        self.assertNotIn("sound_delay", self.w.c)
        self.assertLayout()
        self.dispatch(self.w.c["sound_details"])
        self.assertEqual(self.w.c["sound_delay"].integerValue(), -35)
        self.goto("general")
        self.assertNotIn("sound_ms", self.goto("sound"))
        self.assertTrue(self.app.cfg["dp_mic_auto"])

    def test_permissions_only_one_action_and_no_premature_success(self):
        c = self.goto("permissions")
        for boot, ax, rc, running, text, action in [
            (True, None, 0, False, "等待检测权限", "recheck"),
            (False, False, -1, True, "请开启辅助功能", "recheck"),
            (True, True, -1, True, "请开启输入监控", "recheck"),
            (False, True, 0, True, "请重新启动应用", "relaunch"),
            (True, True, 0, True, "权限已就绪", "recheck"),
        ]:
            self.app._boot_ax = self.app._boot_input = boot
            self.w._refresh(dict(self.app.st, ax=ax, rc=rc, running=running), True)
            self.assertEqual(c["prefs_perm_title"].stringValue(), text)
            button = c["prefs_perm_" + action]
            self.assertEqual(list(c["prefs_perm_actions"].subviews()), [button])
            self.assertFalse(button.isHidden())
            self.assertLayout()

    def test_touch_and_diagnostics_show_engine_state(self):
        c = self.goto("touch")
        for mode in ("native", "legacy"):
            self.w._refresh(dict(self.app.st, selected_mode=mode), True)
            self.assertEqual(c["route_preview"].data, (mode, True))
        c = self.goto("runtime")
        checked = []
        self.app.actConnectionCheck_ = checked.append
        self.dispatch(c["link_check"])
        self.assertEqual(checked,[c["link_check"]])
        self.w._refresh(dict(self.app.st,pen_interfaces=(0,0),pro_pen_ready=True), True)
        self.assertIn("笔接口未确认", c["diag_touch"].stringValue())
        self.w._refresh(dict(self.app.st,pen_interfaces=(1,1),pro_pen_ready=False), True)
        self.assertIn("已识别笔接口", c["diag_touch"].stringValue())
        self.w._refresh(dict(self.app.st, click=53, drag=8, scroll=24, events=3046), True)
        self.assertEqual([c["diag_count_" + k].stringValue() for k in ("events", "click", "drag", "scroll")],
                         ["3046", "53", "8", "24"])
        self.w._refresh(dict(self.app.st, devices=[]), True)
        self.assertEqual(c["diag_state"].stringValue(), "等待连接平板")
        self.app.enabled = False
        self.w._refresh(self.app.st, True)
        self.assertEqual(c["diag_state"].stringValue(), "输入桥接已暂停")

    def test_displays_hide_inactive_controls_and_ignore_stale_target(self):
        c = self.goto("display")
        if "display_sections" in c:
            for index in (1, 2, 0):
                c["display_sections"].setSelectedSegment_(index)
                self.dispatch(c["display_sections"])
                self.assertEqual([i for i in range(3) if not c["display_section_%d" % i].isHidden()], [index])
        screen_map = c["monitor_preview"]
        buttons = {b.tag(): b for b in screen_map.subviews()}
        self.assertEqual({k for k, b in buttons.items() if b.resolved}, {2})
        self.dispatch(buttons[1])
        self.app.screens.pop()
        self.dispatch(buttons[2])
        self.assertEqual(self.app.targets, ["1"])
        self.assertEqual([b.tag() for b in screen_map.subviews()], [1])
        self.assertLayout()

    def test_guide_clicks_and_switch(self):
        c = self.goto("keyboard")
        pad = c["guide_pad"]
        for active in (True, False):
            c["smooth"].performClick_(None)
            self.assertEqual(self.app.cfg["smooth_scroll"], active)
            self.assertEqual(bool(c["smooth"].state()), active)
            for key in ("smooth_profile", "smooth_speed", "smooth_reset"):
                self.assertEqual(c[key].isEnabled(), active)
            if active:
                for i, profile in enumerate(W.SCROLL.PROFILES):
                    c["smooth_profile"].setSelectedSegment_(i)
                    self.dispatch(c["smooth_profile"])
                    self.assertEqual(self.app.cfg["smooth_profile"], profile)
                for i, speed in enumerate(W.SCROLL.SPEEDS):
                    c["smooth_speed"].selectItemAtIndex_(i)
                    self.dispatch(c["smooth_speed"])
                    self.assertEqual(c["smooth_value"].stringValue(), "%g×" % speed)
                    self.assertEqual(self.app.cfg["smooth_speed"], speed)
                    self.assertEqual(self.app.cfg["gain"], 1.)
                self.dispatch(c["smooth_reset"])
                self.assertEqual(self.app.cfg["smooth_profile"], "smooth")
                self.assertEqual(self.app.cfg["smooth_speed"], 1.)
                self.assertLayout()
        images = set()
        with patch.object(W, "reduce_motion", return_value=True):
            for idx, (_, title, detail, _, _) in enumerate(guide.GESTURES):
                self.dispatch(c["guide_row_%d" % idx])
                self.assertEqual(c["guide_title"].stringValue(), title)
                self.assertEqual(c["guide_detail"].stringValue(), detail)
                self.assertEqual(pad.index, idx)
                self.assertIsNone(pad.timer)
                self.assertTrue(c["guide_replay"].isHidden())
                self.assertEqual([i for i in range(len(guide.GESTURES)) if c["guide_row_%d" % i].state()], [idx])
                images.add(draw(pad))
                self.assertLayout()
        self.assertGreaterEqual(len(images), 7)
        with patch.object(W, "reduce_motion", return_value=False):
            self.dispatch(c["guide_replay"])
            self.assertIsNone(pad.timer)  # Hidden windows don't run animation timers.
            self.assertFalse(c["guide_replay"].isHidden())
            for progress in (0, .4, .8):
                pad.progress = progress
                images.add(draw(pad))
            self.assertGreaterEqual(len(images), 9)
        self.assertEqual(self.goto("keyboard")["guide_pad"].index, len(guide.GESTURES)-1)

    def test_filter_search_clear_and_scroll(self):
        c = self.goto("plugins")
        search = c["extension_search"]
        scroll = c["market_scroll"]
        self.assertIn("mk_touchcanvas_main", c)
        for idx in (2, 1, 0):
            c["extension_filter_%d" % idx].performClick_(None)
            self.assertEqual([i for i in range(3) if c["extension_filter_%d" % i].state()], [idx])
            self.assertEqual("mk_touchcanvas_main" in c, idx == 0)
            self.assertEqual("mk_empty" in c, idx == 1)
            self.assertLayout()
        for text in (" ToUcHCanVas ", "手写 画布", "no-results-xyz"):
            search.setStringValue_(text)
            self.dispatch(search)
            self.assertIs(search, c["extension_search"])
            self.assertIs(scroll, c["market_scroll"])
            self.assertNotIn("mk_touchkeys_main", c)
            self.assertEqual("mk_touchcanvas_main" in c, text != "no-results-xyz")
            self.assertLayout()
        self.dispatch(c["mk_empty"])
        self.assertFalse(search.stringValue())
        self.assertIn("mk_touchcanvas_main", c)
        self.assertIn("mk_touchkeys_main", c)
        scroll.contentView().scrollToPoint_((0, 22))
        scroll.reflectScrolledClipView_(scroll.contentView())
        self.assertEqual(self.goto("plugins")["market_scroll"].documentVisibleRect().origin.y, 22)

    def test_gallery_long_local_metadata_and_preview(self):
        meta = dict(plugins.get("touchcanvas"), name="手写画布 " * 18,
                    brand="Canvas " * 10, blurb="压感书写、手写笔记、导出 PDF。\n" * 10)
        with patch.object(plugins, "registry", lambda: [meta]):
            c = self.goto("plugins")
            doc = c["market_scroll"].documentView()
            item = next(v for v in doc.subviews() if v.toolTip() == meta["blurb"])
            self.assertTrue(item.stringValue().endswith("…"))
            self.assertEqual(item.accessibilityLabel(), meta["blurb"])
        panel = gallery.preview_panel(self.w, "touchcanvas")
        self.addCleanup(panel.orderOut_, None)
        self.assertIn("手写画布", panel.title())
        self.assertEqual(W.check_layout(panel.contentView()), [])
        self.assertGreater(len(draw(panel.contentView())), 10000)
        self.assertFalse(panel.isVisible())

    def test_auxiliary_window_follows_host_screen(self):
        child = (520, 340)
        for screen, parent in [((0, 23, 1440, 827), (230, 50, 980, 728)),
                               ((-1920, 0, 1920, 1056), (-1180, 120, 980, 728)),
                               ((0, -1080, 1920, 1056), (70, -1070, 980, 728))]:
            sx, sy, sw, sh = screen
            for beside in (True, False):
                x, y = art.auxiliary_origin(parent, child, screen, beside)
                self.assertTrue(sx <= x <= sx+sw-child[0])
                self.assertTrue(sy <= y <= sy+sh-child[1])
        c = self.goto("display")
        self.w._sync_display()
        self.assertEqual(self.w._mode_current_index, 1)
        self.assertEqual(c["disp"].indexOfSelectedItem(), 1)
        self.assertFalse(any(col.isEditable() for col in c["disp"].tableColumns()))
        art.position_window(self.w.mode_panel, self.w.win)
        self.assertFalse(self.w.mode_panel.isVisible())

    def test_library_keeps_only_installed_items(self):
        def record(pid, *args):
            return {"version": "1.0"} if pid in ("touchcanvas", "aiworkshop") else None
        with patch.object(plugins, "installed", record):
            c = self.goto("plugins")
            self.dispatch(c["extension_filter_1"])
            self.assertEqual(c["extension_total"].stringValue(), "2")
            self.assertIn("mk_aiworkshop_main", c)
            self.assertIn("mk_touchcanvas_main", c)
            self.assertNotIn("mk_touchkeys_main", c)
            self.assertLayout()

    @unittest.skipUnless(hasattr(guide, "FunctionKeys"), "Function key check unavailable")
    def test_function_key_progress_and_scroll(self):
        c = self.goto("keyboard")
        self.w.onShowFunctionKeys_(None)
        self.assertEqual(c["settings_scroll"].documentVisibleRect().origin.y, 0)
        c = self.goto("keyboard")
        self.assertEqual(c["settings_scroll"].documentVisibleRect().origin.y, 0)
        self.app.icon_check_ready = lambda: True
        state = [1, 0, False]
        self.app.icon_check = SimpleNamespace(snapshot=lambda: tuple(state))
        for mask, fallback, hint in [(1, False, "1 / 6"), (3, True, "Fn"), (63, False, "全部六个")]:
            state[1:] = [mask, fallback]
            self.w._refresh_icon_check()
            self.assertIn(hint, c["icon_check_detail"].stringValue())
            self.assertEqual(c["fn_diagram"].state, (True, mask))
        state[0] = None
        self.w._refresh_icon_check()
        self.assertEqual(c["fn_diagram"].state, (False, 0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
