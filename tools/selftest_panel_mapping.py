#!/usr/bin/env python3
"""Synthetic panel/mirror tests. No live HID, display writes or event injection."""
import ctypes
import math
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import Quartz as Q

import dptouch_canvas_touch as CT
import dptouch_display as D
import dptouch_engine as E
import dptouch_mapping as M
import dptouch_pro_pen as P
import hid_bridge as H


MI = dict(id=5, vendor=25001, model=4, name="MI DISPLAY", main=False, builtin=False,
          bounds=(-1704, -300, 1704, 1136))
MAC = dict(id=9, name="Main", builtin=True, main=True, bounds=(0, 0, 1920, 1080))


def for_tablet(tab, cfg=None):
    return M.for_target(D.resolve_target("tablet", [tab, MAC]), cfg or {})


class GeometryTests(unittest.TestCase):
    def test_four_rotations_preserve_point_and_tilt(self):
        for angle, point, tilt in [(0, (.2, .3), (12, -18)), (90, (.7, .2), (18, 12)),
                                   (180, (.8, .7), (-12, 18)), (270, (.3, .8), (-18, -12))]:
            with self.subTest(angle=angle):
                panel = for_tablet(dict(MI, rotation=float(angle)))
                self.assertLess(math.dist(panel.point(.2, .3), point), 1e-10)
                self.assertEqual(panel.tilt(12, -18), tilt)
                self.assertEqual(panel.viewport, M.FULL)
                self.assertEqual(for_tablet(MI, dict(panel_rotation=angle)), panel)

    def test_landscape_and_portrait_mirror_with_both_bar_directions(self):
        for angle in (0, 90, 180, 270):
            for ratio in ((16, 9), (4, 3), (3, 2)):
                w, h = ratio if angle in (0, 180) else ratio[::-1]
                with self.subTest(degrees=angle, size=ratio):
                    p = for_tablet(dict(MI, rotation=angle, mirrored=True,
                                         bounds=(-1440, -33, w * 100, h * 100)))
                    self.assertEqual(p.bars, ratio != (3, 2))
                    self.assertLess(math.dist(p.point(.5, .5), (.5, .5)), 1e-10)
                    left, top, width, height = p.viewport
                    self.assertAlmostEqual((2/3 if angle % 180 else 3/2) * width / height, w / h)
                    if p.bars:
                        self.assertIsNone(p.point(.001, .001))
                        self.assertIsNone(p.point(.999, .999))
                    # Reconstruct raw sensor samples from arbitrary screen points.
                    for i in range(11):
                        for j in range(11):
                            x, y = left + width * i / 10, top + height * j / 10
                            raw = {0: (x, y), 90: (y, 1 - x), 180: (1 - x, 1 - y),
                                   270: (1 - y, x)}[angle]
                            self.assertLess(math.dist(p.point(*raw), (i/10, j/10)), 1e-9)

    def test_presets_and_invalid_settings(self):
        tab = dict(MI, rotation=270, bounds=(0, 0, 1920, 1080))
        self.assertFalse(for_tablet(tab).bars)
        self.assertTrue(for_tablet(tab, dict(panel_rotation=0, panel_fit='fit')).bars)
        self.assertFalse(for_tablet(dict(tab, mirrored=True), dict(panel_fit='full')).bars)
        for bad in (True, [], {}, '90', -90, 2.8, 360, None):
            self.assertEqual(for_tablet(tab, dict(panel_rotation=bad, panel_fit=bad)).angle, 270)
        for bad in ((), None, (0, 0, 0, 3), (0, 0, float('nan'), 3)):
            self.assertEqual(M.for_target(dict(panel=True, takeover=True, rect=bad),
                                          dict(panel_rotation=90)), M.PanelMap())

    def test_unknown_non_tablet_or_ambiguous_displays_are_not_corrected(self):
        cfg = dict(panel_rotation=90, panel_fit='fit')
        for target, infos in [('tablet', [MI, dict(MI, id=6)]), ('9', [MI, MAC]),
                              ('tablet', [dict(MI, vendor=99)]), ('auto', [MI])]:
            result = D.resolve_target(target, infos, allow_unknown=True, cursor=(0, 0))
            self.assertEqual(M.for_target(result, cfg), M.PanelMap())

    def test_passive_mirror_uses_primary_bounds_but_not_its_rotation(self):
        source = dict(MAC, mirrored=True, rotation=180)
        with patch.object(D, "displays", return_value=[source]), \
                patch.object(Q, "CGGetOnlineDisplayList", return_value=(0, [9, 5, 21], 3)), \
                patch.object(D, "_orientation", return_value=dict(
                    rotation=90, mirrored=True, mirror_of=9)), \
                patch.object(Q, "CGDisplayIsBuiltin", return_value=False), \
                patch.object(Q, "CGDisplayIsAsleep", side_effect=lambda did: did == 21), \
                patch.object(Q, "CGDisplayVendorNumber", return_value=25001), \
                patch.object(Q, "CGDisplayModelNumber", return_value=4):
            r = D.resolve_target("tablet")
            self.assertEqual((r["id"], r["mirror_of"], r["rect"], r["rotation"]),
                             (5, 9, MAC["bounds"], 90))
            self.assertTrue(M.for_target(r, {}).bars)
            self.assertIsNone(D.summary()[0])  # never offer the hidden framebuffer to DP.apply

    def test_no_real_display_queries_for_injected_lists(self):
        with patch.object(Q, "CGGetOnlineDisplayList", side_effect=AssertionError):
            infos = [dict(MI, mirrored=True, mirror_of=9), MAC]
            self.assertEqual(D.resolve_target("tablet", infos)["rect"], MAC["bounds"])
            self.assertEqual(infos[0]["bounds"], MI["bounds"])

    def test_portrait_hidpi_respects_the_driver_orientation(self):
        portrait = dict(MI, rotation=90, fb=(2272, 3408))
        self.assertEqual(D.panel_native(portrait), (2272, 3408))
        self.assertEqual(D.panel_native(dict(portrait, fb=(3408, 2272))), (3408, 2272))
        mode = dict(w=1136, h=1704, hz=60, hidpi=True, pw=2272, ph=3408)
        with patch.object(D, "modes", return_value=[mode, dict(mode, w=1704, h=1136)]):
            options = D.options(5, panel=D.panel_native(portrait))
            self.assertEqual(len(options), 1)
            self.assertTrue(options[0]['native'])

    def test_mirror_blocks_mode_writes_even_with_an_old_menu_selection(self):
        with patch.object(D, 'displays', return_value=[dict(MI, mirrored=True)]), \
                patch.object(D, 'switch') as write, patch.object(D, 'current') as read:
            attempt = D.apply(5, None, 800, 600)
            self.assertFalse(attempt['ok'])
            self.assertIn('镜像', attempt['msg'])
            write.assert_not_called()
            read.assert_not_called()

    def test_no_clipping_or_reentry_from_a_bar(self):
        p = for_tablet(dict(MI, mirrored=True, mirror_of=9))
        c = M.Contact()
        self.assertIsNone(c.move(p, .4, .01))
        self.assertFalse(c.tip(True))
        self.assertIsNone(c.move(p, y=.5))
        c.tip(False)
        self.assertEqual(c.move(p, x=.2), (.2, .5))
        self.assertTrue(c.tip(True))
        self.assertIsNone(c.move(p, y=.99))
        self.assertIsNone(c.move(p, y=.2))

    def test_multitouch_preserves_identity_or_cancels_as_one(self):
        p = for_tablet(dict(MI, rotation=90))
        self.assertEqual(p.contacts(((4, .25, .25), (1, .75, .75))), ((4, .75, .25), (1, .25, .75)))
        p = for_tablet(dict(MI, mirrored=True, mirror_of=9))
        self.assertIsNone(p.contacts(((1, .5, .5), (2, .3, 0.))))
        self.assertEqual(p.contacts(()), ())


class BridgeMappingTests(unittest.TestCase):
    def setUp(self):
        self.infos = [dict(MI), dict(MAC)]
        self.events, self.nav = [], []
        self.mail = CT.ContactQueue()
        for hook in (patch.object(D, "displays", return_value=self.infos),
                     patch.object(D, "cursor_point", return_value=(0, 0)),
                     patch.object(CT, "mailbox", return_value=self.mail),
                     patch.object(Q, "CGEventPost", side_effect=lambda tap, ev: self.events.append(ev)),
                     patch.object(H.cg, "CGEventPost", side_effect=AssertionError("live input")),
                     patch.object(H.cg, "CGEventGetLocation", return_value=H.CGPoint(0, 0)),
                     patch.object(E, "system_natural_scrolling", return_value=False)):
            hook.start()
            self.addCleanup(hook.stop)
        self.eng = E.Engine()
        self.eng.b.post = lambda kind, **kw: self.nav.append((kind, kw))
        self.eng._device_records[10] = ('Mi', 0x2717, 0x2D05, True)
        self.eng._pro_devices.add(10)
        self.eng.touch_iface = True
        self.eng.update(pro_pen=True)
        self.addCleanup(self.eng.stop)

    def pen(self, x=.25, y=.5, flags=9):
        data = struct.pack('<BBHHHbb', 3, flags, round(x * P.XY_MAX), round(y * P.XY_MAX),
                           4096, 24, -13)
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        self.eng._report_cb(True)(None, 0, 10, 0, 3, buf, len(data))

    def types(self):
        return [Q.CGEventGetType(e) for e in self.events]

    def test_screen_poll_is_outside_the_hid_lock(self):
        with patch.object(D, "displays", side_effect=lambda: (
                self.assertFalse(self.eng._lk._is_owned()) or self.infos)) as read:
            self.infos[0]['rotation'] = 180
            snapshot = self.eng.refresh_displays()
            read.assert_called_once_with()
            self.assertEqual(snapshot[0]['rotation'], 180)
            self.assertEqual(self.eng.panel_map.angle, 180)

    def test_pro_pen_all_event_fields_follow_rotation_and_offset(self):
        self.eng.update(panel_rotation=90)
        self.pen(x=.25, y=.75)
        self.assertEqual(self.types(), [24, 1])
        ev = self.events[-1]
        g = Q.CGEventGetDoubleValueField
        pos = Q.CGEventGetLocation(ev)
        self.assertAlmostEqual(pos.x, -1704 + 1703 * .25, delta=.04)
        self.assertAlmostEqual(pos.y, -300 + 1135 * .25, delta=.04)
        self.assertAlmostEqual(g(ev, Q.kCGTabletEventTiltX), 13/60, delta=.003)
        self.assertAlmostEqual(g(ev, Q.kCGTabletEventTiltY), 24/60, delta=.003)
        self.assertEqual(Q.CGEventGetIntegerValueField(ev, Q.kCGTabletEventPointX), 8192)
        self.assertEqual(Q.CGEventGetIntegerValueField(ev, Q.kCGTabletEventPointY), 8192)

    def test_primary_mirror_bounds_ignored_bars_and_paired_exit(self):
        self.infos[0].update(mirrored=True, mirror_of=9)
        self.eng.update(pen_steady=4)
        self.pen(y=.02)
        self.pen()
        self.assertFalse(self.events)
        self.pen(flags=8)
        self.pen()
        end = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(end.x, 1919 * .25, delta=.04)
        self.assertAlmostEqual(end.y, 1079 * .5, delta=.04)
        self.pen(y=.01)
        self.pen()
        self.assertEqual(self.types(), [24, 5, 1, 2, 24])
        self.assertEqual(Q.CGEventGetLocation(self.events[-2]), end)
        self.pen(flags=0)
        self.pen()
        self.assertEqual(self.types().count(1), 2)

    def test_measured_mirror_does_not_apply_stored_pen_offsets(self):
        self.infos[0].update(mirrored=True, mirror_of=9)
        self.eng.running, self.eng._stop_flag = True, False
        self.eng.update(mirror_viewports={'0': [1920, 1080, .8, .9]},
                        pen_alignment={'0': [1920, 1080, 1., 1., .006, .005]})
        session = self.eng.alignment_context(mirror=True)
        self.assertEqual((session[0].display, session[0].tablet), (9, 5))
        self.assertEqual(session[1][2:], (.8, .9))
        self.assertIsNone(self.eng.alignment_context())
        self.pen(x=.06, y=.64)
        self.assertFalse(self.events)
        self.pen(flags=8, x=.3, y=.5)
        self.pen(x=.3, y=.5)
        point = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(point.x, 1919 * .25, delta=.08)
        self.assertAlmostEqual(point.y, 1079 * .5, delta=.08)
        self.eng.update(panel_fit='full')
        self.assertIsNone(self.eng.alignment_context(mirror=True))
        self.assertEqual(self.types()[-2:], [2,24])
        self.pen(x=.06, y=.64)
        self.assertEqual(self.types().count(1), 1)
        self.pen(flags=8)
        self.pen(x=.06, y=.64)
        self.assertEqual(self.types().count(1), 2)

    def test_rotation_while_down_finishes_original_stroke_only(self):
        self.pen()
        self.infos[0]["rotation"] = 180
        self.eng.update()
        self.pen(x=.6)
        self.assertEqual(self.types(), [24, 1, 2, 24])
        self.pen(flags=8)
        self.pen()
        self.assertEqual(self.types().count(1), 2)

    def test_navigation_disallows_crossing_bar_and_clamps_screen_edge(self):
        self.infos[0].update(mirrored=True, mirror_of=9)
        self.eng.update(pro_pen=False)
        def send(page, usage, v):
            self.eng.feed(page, usage, v, 0, 1000, device=10)
        send(1, 0x30, 1000)
        send(1, 0x31, 10)
        send(13, 0x42, 1)
        send(1, 0x31, 500)
        send(13, 0x42, 0)
        self.assertFalse(self.nav)
        send(1, 0x31, 510)
        self.assertEqual(self.nav[-1][0], H.MOVED)
        self.assertEqual(self.eng.b.pen_screen()[0], 1919)
        send(13, 0x42, 1)
        self.assertEqual(self.eng.b.tap_pos, self.eng.b.pen_screen())
        self.eng.b.hold_t0 -= 1.
        send(1, 0x30, 440)
        self.assertTrue(self.eng.b.dragging)
        send(1, 0x31, 10)
        send(13, 0x42, 0)
        self.assertEqual([k for k, _ in self.nav].count(H.LUP), 1)

    def test_unrotated_edge_stays_inside_the_panel_for_move_tap_and_drag(self):
        self.eng.update(pro_pen=False, touch_mode='legacy', legacy_touch_ack=True)
        b = self.eng.b
        b.fire = lambda *args: self.nav.append(('tap', args)) or True
        for rid in (1, 3):
            with self.subTest(report=rid):
                self.nav.clear()
                for axis in (0x30, 0x31):
                    self.eng.feed(1, axis, 1000, 0, 1000, rid, device=10)
                self.eng.feed(13, 0x42, 1, 0, 1, rid, device=10)
                self.assertTrue(b.down)
                self.assertEqual(b.pen_screen(), (-1., 835.))
                self.assertEqual(b.tap_pos, b.pen_screen())
                self.assertEqual(b.drag_pos(), b.pen_screen())
                self.eng.feed(13, 0x42, 0, 0, 1, rid, device=10)
                self.assertIn(('tap', ('left', -1., 835.)), self.nav)

    def test_mouse_owned_by_system_remains_unchanged(self):
        self.eng.update(pro_pen=False)
        self.eng.feed(1, 0x30, 1000, 0, 1000, 3, device=11)
        self.eng.feed(1, 0x31, 1000, 0, 1000, 3, device=11)
        self.eng.feed(13, 0x42, 1, 0, 1, 3, device=11)
        self.assertTrue(self.eng.b.follow_cursor)
        self.assertEqual(self.eng.b.tap_pos, (0., 0.))
        self.assertFalse(self.nav)

    def test_bar_blocked_tip_cannot_restart_across_two_layout_changes(self):
        for rid in (1, 3):
            with self.subTest(report=rid):
                self.infos[0].update(mirrored=True, mirror_of=9)
                self.eng.update(pro_pen=False, touch_mode='legacy', legacy_touch_ack=True, panel_rotation=0)
                def send(page, usage, value):
                    self.eng.feed(page, usage, value, 0, 1000, rid, device=10)
                send(1, 0x30, 500)
                send(1, 0x31, 10)
                send(13, 0x42, 1)
                self.assertFalse(self.eng.b.down)
                self.eng.update(panel_rotation=180)
                self.infos[0].update(mirrored=False, mirror_of=0)
                self.eng.update(panel_rotation=0)
                self.nav.clear()
                send(1, 0x30, 500)
                send(1, 0x31, 510)
                send(13, 0x42, 1)
                self.assertFalse(self.eng.b.down)
                self.assertFalse(self.nav)
                send(13, 0x42, 0)

    def test_pinch_keeps_same_anchor_on_release_interruption_and_bar_exit(self):
        for stop in ('release', 'cancel', 'bar', 'failure'):
            with self.subTest(reason=stop):
                self.infos[0].update(mirrored=True, mirror_of=9)
                self.eng.update(pro_pen=False, touch_mode='legacy', legacy_touch_ack=True)
                e, b = self.eng, self.eng.b
                calls = []
                def pinch(delta, phase, x, y):
                    calls.append((phase, x, y))
                    return stop != 'failure' or phase != 2
                b.pinch_native = pinch
                b.zoom_step = lambda *args: None
                e._fstate = [dict(down=True, x=.3, y=.5), dict(down=True, x=.6, y=.5)]
                e._cookie2finger = {10: (0, 'tip'), 20: (1, 'tip')}
                e._multi, e._pinch_native_ok, e._pinch_t = True, True, 0.
                e._two_apply(b, [0, 1])
                e._fstate[1]['x'] = .69
                e._two_apply(b, [0, 1])
                if stop == 'release':
                    for cookie in (20, 10):
                        e._route_finger(b, cookie, 'tip', 0)
                elif stop == 'bar':
                    e._fstate[1]['y'] = .02
                    e._two_apply(b, [0, 1])
                e._cancel_gesture()
                self.assertEqual([c[0] for c in calls], [1, 2, 4])
                self.assertEqual(len({c[1:] for c in calls}), 1)
                self.assertAlmostEqual(calls[-1][1], 1920 * .495)
                self.assertAlmostEqual(calls[-1][2], 540.)

    def test_live_preview_includes_pro_alignment_only_for_pen(self):
        self.eng.update(pen_alignment={'0': [1704, 1136, 1., 1., .006, -.004]})
        self.eng._live_pen.update(x=.5, y=.45)
        self.eng._live_fingers = [dict(x=.5, y=.45)]
        snap = self.eng.live_snapshot()
        self.assertEqual((snap['pen']['x'], snap['pen']['y']), (.506, .446))
        self.assertEqual(snap['fingers'], [dict(x=.5, y=.45)])
        self.eng.update(pro_pen=False)
        self.assertEqual(self.eng.live_snapshot()['pen']['x'], .5)

    def test_legacy_touch_does_not_click_a_bar(self):
        self.infos[0].update(mirrored=True, mirror_of=9)
        self.eng.update(touch_mode='legacy', legacy_touch_ack=True)
        for page, axis, value in [(1, 0x31, 20), (1, 0x30, 500), (13, 0x42, 1),
                                  (1, 0x31, 500), (1, 0x30, 520), (13, 0x42, 0)]:
            self.eng.feed(page, axis, value, 0, 1000, 1)
        self.assertFalse(self.nav)
        self.assertFalse(self.eng.b.down)

    def test_legacy_scroll_center_and_staged_axes_rotate_together(self):
        self.eng.update(touch_mode='legacy', legacy_touch_ack=True, panel_rotation=90)
        self.eng.feed(1, 0x31, 250, 0, 1000, 1)
        self.eng.feed(1, 0x30, 375, 0, 1000, 1)
        self.assertEqual((self.eng.b.x, self.eng.b.y), (.75, .375))
        self.eng._fstate = [dict(down=True, x=.25, y=.25), dict(down=True, x=.75, y=.25)]
        self.eng._two_apply(self.eng.b, [0, 1])
        self.assertEqual(self.eng._two_prev, (.75, .5))

    def test_legacy_zero_pair_cannot_reuse_previous_mirrored_tap(self):
        self.eng.b.fire = lambda *args: self.nav.append(("tap", args)) or True
        self.infos[0].update(mirrored=True, mirror_of=9)
        self.eng.update(touch_mode='legacy', legacy_touch_ack=True)
        def touch(x, y):
            self.eng.feed(1, 0x31, y, 0, 1000, 1)
            self.eng.feed(1, 0x30, x, 0, 1000, 1)
            self.eng.feed(13, 0x42, 1, 0, 1, 1)
        touch(500, 500)
        self.assertTrue(self.eng.b.down)
        self.eng.feed(13, 0x42, 0, 0, 1, 1)
        self.nav.clear()
        touch(0, 0)
        self.assertFalse(self.eng.b.down)
        self.eng.feed(13, 0x42, 0, 0, 1, 1)
        self.assertFalse(self.nav)
        touch(210, 480)
        self.assertTrue(self.eng.b.down)

    def test_half_received_axis_cannot_cross_rotation(self):
        self.eng.update(touch_mode='legacy', legacy_touch_ack=True, panel_rotation=90)
        self.eng.feed(1, 0x31, 250, 0, 1000, 1)
        self.eng.update(panel_rotation=180)
        self.eng.feed(1, 0x30, 375, 0, 1000, 1)
        self.assertFalse(self.nav)
        self.eng.feed(1, 0x31, 300, 0, 1000, 1)
        self.assertEqual((self.eng.b.x, self.eng.b.y), (.625, .7))

    def test_change_back_to_landscape_cannot_restart_held_contact(self):
        for finger in (True, False):
            with self.subTest(finger=finger):
                self.eng.update(pro_pen=False, touch_mode="legacy", legacy_touch_ack=True,
                                panel_rotation=180)
                def send(page, usage, value):
                    self.eng.feed(page, usage, value, 0, 1000, 1 if finger else 3, device=10)
                def tap_start():
                    send(1, 0x31, 310)
                    send(1, 0x30, 420)
                    send(13, 0x42, 1)
                tap_start()
                self.assertTrue(self.eng.b.down)
                self.eng.update(panel_rotation=0)
                self.assertFalse(self.eng.b.down)
                self.nav.clear()
                tap_start()
                send(13, 0x42, 0)
                self.assertFalse(self.eng.b.down)
                self.assertFalse(self.nav)
                tap_start()
                self.assertTrue(self.eng.b.down)
                self.eng._cancel_gesture()

    def test_native_route_only_adjusts_the_plugin_and_live_preview(self):
        self.eng.update(touch_mode="native", panel_rotation=270)
        self.eng._fstate = [dict(down=False, x=None, y=None)]
        self.eng._finger_map = [dict(x=2, y=3, tip=4)]
        self.eng._cookie2finger = {k: (0, v) for k, v in [(2, 'x'), (3, 'y'), (4, 'tip')]}
        self.mail.set_focus('canvas', True)
        self.eng.set_live(True)
        for page, axis, value, cookie in [(1, 0x30, 250, 2), (1, 0x31, 400, 3), (13, 0x42, 1, 4)]:
            self.eng.feed(page, axis, value, 0, 1000, 1, cookie)
        self.assertEqual(self.mail.drain('canvas')[-1]['contacts'], ((0, .4, .75),))
        pt = self.eng.live_snapshot()['fingers'][0]
        self.assertEqual((pt["x"], pt["y"]), (.4, .75))
        self.assertFalse(self.nav)
        self.assertFalse(self.events)


if __name__ == '__main__':
    unittest.main()
