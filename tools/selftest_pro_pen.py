#!/usr/bin/env python3
"""Exercise the raw HID -> Engine -> Quartz boundary with posting intercepted."""
import ctypes
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_engine as E
import dptouch_pro_pen as PP
import hid_bridge as H
import Quartz as Q
from AppKit import NSEvent


def frame(flags=9, x=12000, y=16000, pressure=4096, tx=-30, ty=20):
    import struct
    return b'\x03' + struct.pack('<BHHHbb', flags, x, y, pressure, tx, ty)


class PenFeelTests(unittest.TestCase):
    def test_pressure_is_monotone_over_the_full_wire_range(self):
        for level in range(-4, 5):
            feel = PP.PenFeel(level)
            values = [feel.curve(i / 8191) for i in range(8192)]
            self.assertEqual((values[0], values[-1]), (0, 1))
            self.assertTrue(all(a < b for a, b in zip(values, values[1:])))
            self.assertAlmostEqual(feel.curve(.5), 1 / (1 + 2 ** (level / 2)))
            for i in range(8192):
                self.assertAlmostEqual(feel.input_at(values[i]), i/8191, places=12)
            filt = PP.StrokeFilter()
            filt.configure(dict(pen_pressure=level))
            self.assertGreater(filt.apply(PP.decode(3, frame(pressure=1)), 1).pressure, 0)

    def test_default_and_malformed_settings_are_pass_through(self):
        filt = PP.StrokeFilter()
        for value in (None, 0, 5, -5, "1", {}, float('nan'), True, [], 2.5):
            filt.configure(dict(pen_pressure=value, pen_steady=value))
            for flags in (8, 9, 9, 8, 0):
                item = PP.decode(3, frame(flags=flags))
                self.assertIs(filt.apply(item, 20), item)

    def test_smoothing_is_bounded_and_does_not_leak_between_strokes(self):
        for level in range(1, 5):
            filt = PP.StrokeFilter()
            filt.configure(dict(pen_steady=level))
            start, near, far = [PP.decode(3, frame(x=x)) for x in (100, 116, 30000)]
            self.assertIs(filt.apply(start, 0), start)
            self.assertTrue(100 < filt.apply(near, .004).x < 116)
            self.assertLessEqual(abs(filt.apply(far, .005).x - far.x), 1)
            self.assertIs(filt.apply(near, .5), near)  # pause
            hover = PP.decode(3, frame(x=116, flags=8))
            self.assertIs(filt.apply(hover, .501), hover)
            self.assertIs(filt.apply(start, .502), start)
            filt.reset()
            self.assertIs(filt.apply(near, .503), near)

    def test_steady_damps_small_alternating_noise(self):
        scores = []
        for level in range(5):
            filt = PP.StrokeFilter()
            filt.configure(dict(pen_steady=level))
            xs = [filt.apply(PP.decode(3, frame(x=1000 + 5 * (-1)**i)), i / 120).x
                  for i in range(120)]
            scores.append(sum(abs(x - 1000) for x in xs))
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertLess(scores[-1], scores[0] / 2)


class ProPenTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.nav = []
        for module, method, side_effect in (
            (Q, 'CGEventPost', lambda tap, event: self.events.append(event)),
            (H.Bridge, 'post', lambda bridge, *a, **kw: self.nav.append(a)),
            (H.cg, 'CGEventPost', lambda *a: self.nav.append(('raw nav',))),
            (E.DP, 'resolve_target', lambda *a, **kw: dict(
                value='tablet', takeover=True, rect=(-1000, 300, 800, 600), label='fixture')),
        ):
            p = patch.object(module, method, side_effect=side_effect, autospec=module is H.Bridge)
            p.start()
            self.addCleanup(p.stop)
        self.eng = E.Engine()
        self.eng._device_records[44] = ('fixture', 0x2717, 0x2D05, True)
        self.eng._pro_devices.add(44)
        self.eng.update(pro_pen=True, natural='on')

    def feed(self, raw, device=44, exclusive=True, rid=3, rc=0):
        buf = (ctypes.c_uint8 * len(raw)).from_buffer_copy(raw)
        self.eng._report_cb(exclusive)(None, rc, device, 0, rid, buf, len(raw))

    def kinds(self):
        return [Q.CGEventGetType(event) for event in self.events]

    def test_custom_pressure_reaches_mouse_and_tablet_but_preserves_diagnostics(self):
        self.eng.update(pen_pressure=-4, pen_steady=2)
        self.feed(frame())
        self.assertEqual(self.eng.pres_cur, 4096)
        self.assertEqual(self.eng.pres_peak, 4096)
        for field in (Q.kCGMouseEventPressure, Q.kCGTabletEventPointPressure):
            self.assertAlmostEqual(Q.CGEventGetDoubleValueField(self.events[-1], field), .8, delta=.004)
        self.eng.update(pen_pressure=4)
        self.feed(frame())
        self.assertEqual(self.kinds(), [24, 1, 23])
        self.assertAlmostEqual(Q.CGEventGetDoubleValueField(
            self.events[-1], Q.kCGTabletEventPointPressure), .2, delta=.004)
        self.feed(frame(flags=8))
        self.assertEqual(self.kinds()[-1], Q.kCGEventLeftMouseUp)
        self.assertEqual(Q.CGEventGetDoubleValueField(self.events[-1], Q.kCGTabletEventPointPressure), 0)

    def test_profile_at_the_appkit_boundary_reconstructs_the_three_input_levels(self):
        import dptouch_pressure as P
        from dptouch_sdk import pen_pressure
        profile = PP.PenFeel(-2,1,P.Response((122,347,644)))
        self.eng.update(**profile.settings())
        lesson = P.Lesson(profile)
        for i,v in enumerate((.144,.412,.686)):
            raw = round(v*8191)
            for k in range(49):
                # Real CGEvent -> NSEvent conversion, without any system delivery.
                self.feed(frame(x=2900+k*510,pressure=raw))
                self.assertEqual(self.eng.pres_cur,raw)
                evt = NSEvent.eventWithCGEvent_(self.events[-1])
                pressure = pen_pressure(evt)
                self.assertIsNotNone(pressure)
                self.assertAlmostEqual(pressure,profile.curve(v),delta=.004)
                method = lesson.start if k==0 else lesson.feed
                method(k/48,pressure)
            self.feed(frame(flags=8))
            self.assertEqual(pen_pressure(NSEvent.eventWithCGEvent_(self.events[-1])),0.)
            lesson.finish()
            self.assertAlmostEqual(lesson.values[i],v*1000,delta=5)
        self.assertTrue(lesson.reviewing)
        self.assertFalse(self.nav)


    def test_first_contact_is_a_tablet_down_at_mapped_point(self):
        self.feed(frame())
        self.assertEqual(self.kinds(), [24, 1])
        prox, down = map(NSEvent.eventWithCGEvent_, self.events)
        self.assertTrue(prox.isEnteringProximity())
        self.assertEqual(prox.deviceID(), down.deviceID())
        self.assertEqual(prox.pointingDeviceType(), 1)
        p = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(p.x, -1000 + 799 * 12000 / 32767, places=3)
        self.assertAlmostEqual(p.y, 300 + 599 * 16000 / 32767, places=3)
        self.assertEqual(down.subtype(), Q.kCGEventMouseSubtypeTabletPoint)
        self.assertAlmostEqual(down.pressure(), 4096 / 8191, delta=.004)
        self.assertAlmostEqual(down.tilt().x, -.5, delta=.001)
        self.assertAlmostEqual(down.tilt().y, 1 / 3, delta=.001)

    def test_alignment_after_rotation_updates_both_event_forms_and_releases(self):
        target = dict(id=4, value='tablet', kind='tablet', panel=True, takeover=True,
                      rect=(-1000, 300, 800, 600), rotation=90, label='fixture')
        with patch.object(E.DP, 'resolve_target', return_value=target):
            self.eng.update(pen_alignment={"90": [800, 600, 1, 1, .008, -.007]})
            self.feed(frame())
            down = self.events[-1]
            point = Q.CGEventGetLocation(down)
            x = round(32767-16000 + .008 * 32767)
            y = round(12000 - .007 * 32767)
            self.assertEqual(Q.CGEventGetIntegerValueField(down, Q.kCGTabletEventPointX), x)
            self.assertEqual(Q.CGEventGetIntegerValueField(down, Q.kCGTabletEventPointY), y)
            self.assertAlmostEqual(point.x, -1000 + 799*x/32767, places=3)
            self.assertAlmostEqual(point.y, 300 + 599*y/32767, places=3)
            self.eng.update(pen_alignment={})
            self.assertEqual(self.kinds(), [24, 1, 2, 24])
            self.feed(frame())
            self.assertEqual(self.kinds(), [24, 1, 2, 24])
            self.feed(frame(flags=8))
            self.feed(frame())
            self.assertEqual(Q.CGEventGetIntegerValueField(self.events[-1], Q.kCGTabletEventPointX),
                             32767-16000)

    def test_stationary_sensor_update_is_not_a_duplicate_drag(self):
        self.feed(frame())
        self.feed(frame(pressure=4097, tx=31, ty=-25)[1:])
        self.feed(frame(pressure=4097, tx=31, ty=-25))
        self.feed(frame(x=12001, pressure=2601))
        self.assertEqual(self.kinds(), [24, 1, 23, 6])
        native = NSEvent.eventWithCGEvent_(self.events[2])
        self.assertAlmostEqual(native.pressure(), 4097 / 8191, delta=1/65535)
        self.assertGreater(native.tilt().x, 0)
        self.assertLess(native.tilt().y, 0)

    def test_leaving_range_releases_at_last_valid_position(self):
        self.feed(frame())
        self.feed(frame(flags=0, x=0, y=0, pressure=0))
        self.assertEqual(self.kinds(), [24, 1, 2, 24])
        self.assertEqual(Q.CGEventGetLocation(self.events[1]), Q.CGEventGetLocation(self.events[2]))
        self.assertFalse(NSEvent.eventWithCGEvent_(self.events[-1]).isEnteringProximity())
        self.assertEqual(NSEvent.eventWithCGEvent_(self.events[2]).pressure(), 0)

    def test_mode_change_releases_once_and_returns_to_navigation(self):
        self.feed(frame())
        self.eng.feed(1, 0x30, 22500, 0, 32767, device=44)
        self.eng.feed(0x0D, 0x42, 1, 0, 1, device=44)
        self.assertFalse(self.nav)
        self.assertFalse(self.eng.b.down)
        self.eng.update(pro_pen=False)
        self.feed(frame())
        self.eng.stop()
        self.assertEqual(self.kinds(), [24, 1, 2, 24])

    def test_pen_only_attach_uses_mapped_drag_without_configuration_change(self):
        self.eng = E.Engine(log=lambda _msg: None)
        self.assertTrue(self.eng.b.follow_cursor)
        with patch.object(E, 'device_info', return_value=('Xiaomi Pad 9 Pro Max', 0x2717, 0x2D05)), \
                patch.object(E, 'first_finger_cookies', return_value=set()), \
                patch.object(E, 'finger_cookie_map', return_value=[]), \
                patch.object(H.cg, 'CGEventGetLocation', return_value=H.CGPoint(701, 501)):
            self.eng._device_cb(True, exclusive=True)(None, 0, None, 44)
            self.eng.feed(0x01, 0x30, 16000, 0, 32767, device=44)
            self.eng.feed(0x0D, 0x42, 1, 0, 1, device=44)
            self.eng.feed(0x01, 0x30, 20500, 0, 32767, device=44)
            self.assertNotEqual(self.eng.b.drag_pos(), (701, 501))

    def test_nonexclusive_pen_uses_system_cursor_even_with_a_pro_pen_present(self):
        self.eng._device_records[55] = ('shared', 0x18D1, 0x2D05, True)
        with patch.object(H.cg, 'CGEventGetLocation', return_value=H.CGPoint(701, 501)):
            self.eng.feed(0x01, 0x30, 16000, 0, 32767, device=55)
            self.assertFalse(self.nav)  # no competing hover movement
            self.eng.feed(0x0D, 0x42, 1, 0, 1, device=55)
            self.assertTrue(self.eng.b.down)
            self.eng.feed(0x01, 0x30, 20500, 0, 32767, device=55)
            self.assertEqual(self.eng.b.drag_pos(), (701, 501))
            self.eng.feed(0x0D, 0x42, 0, 0, 1, device=55)
        self.assertEqual(self.events, [])
        self.feed(frame(), device=44)
        self.assertEqual(self.kinds(), [24, 1])

    def test_shared_interface_falls_back_to_navigation_when_pen_cannot_be_owned(self):
        """Older tablet module: the pen lives in the 0x04 touch+pen interface and
        cannot be seized on its own. Falling back to navigation keeps the pen
        usable (2.2.7 behaviour) instead of silencing every report and leaving
        the user with a pen that draws nothing."""
        self.eng._pro_devices.discard(44)          # no exclusive pen interface
        self.eng.devices = list(self.eng._device_records.values())
        self.eng.running = True
        # A shared interface reaches us only through element values (the pen
        # manager matches nothing, so no report callback is registered).
        for page, usage, val, lo, hi in ((0x0D, 0x32, 1, 0, 1),
                                         (0x01, 0x30, 16000, 0, 32767),
                                         (0x01, 0x31, 20000, 0, 32767),
                                         (0x0D, 0x30, 4096, 0, 8191),
                                         (0x0D, 0x42, 1, 0, 1)):
            self.eng.feed(page, usage, val, lo, hi, rid=3, device=44)
        self.assertEqual(self.kinds(), [])         # pro path never ran
        self.assertTrue(self.eng.b.down)           # navigation took the stroke
        self.assertIn('未接管', self.eng.status_line_short())

        # Fingers on the same interface stay on the system-native path.
        before = len(self.nav)
        with patch.dict(self.eng._mode, {'native_touch': True}):
            self.eng.touch_iface = True
            self.eng.feed(0x0D, 0x42, 1, 0, 1, rid=1)
        self.assertEqual(len(self.nav), before)

        # Once the pen is on an exclusive interface, the pro path owns it again.
        self.eng._pro_devices.add(44)
        self.events.clear()
        self.nav.clear()
        self.eng.b.reset_state()
        self.feed(frame(), exclusive=True)
        self.assertEqual(self.kinds(), [24, 1])
        self.assertFalse(self.nav)

    def test_device_registration_respects_exclusive_open_and_known_identity(self):
        self.eng._pro_devices.clear()
        with patch.object(E, 'device_info', return_value=('Xiaomi Pad 9 Pro Max', 0x2717, 0x2D05)), \
                patch.object(E, 'first_finger_cookies', return_value=set()), \
                patch.object(E, 'finger_cookie_map', return_value=[]):
            self.eng._device_cb(True, exclusive=True)(None, -1, None, 44)
            self.feed(frame())
            self.assertEqual(self.kinds(), [])
            self.eng._device_cb(True, exclusive=False)(None, 0, None, 44)
            self.feed(frame())
            self.assertEqual(self.kinds(), [])
            self.eng._device_cb(True, exclusive=True)(None, 0, None, 44)
            self.feed(frame())
            self.assertEqual(self.kinds(), [24, 1])

    def test_fallback_drags_follow_the_system_cursor(self):
        """On a shared interface the system already positions the cursor. Posting
        drags at our own absolute mapping fights it and the stroke jumps."""
        self.eng._pro_devices.discard(44)
        self.eng._apply()
        self.assertTrue(self.eng.b.follow_cursor)
        fake = type('P', (), {'x': 700.0, 'y': 500.0})()
        real = H.cg.CGEventGetLocation
        H.cg.CGEventGetLocation = lambda ev: fake
        try:
            self.assertEqual(self.eng.b.drag_pos(), (700.0, 500.0))
            self.eng._pro_devices.add(44)
            self.eng._apply()
            self.assertFalse(self.eng.b.follow_cursor)
            self.eng.b.x, self.eng.b.y = 0.5, 0.5
            self.eng.b.drag_pen0 = (0.0, 0.0)
            self.eng.b.drag_root = (0.0, 0.0)
            self.assertNotEqual(self.eng.b.drag_pos(), (700.0, 500.0))
        finally:
            H.cg.CGEventGetLocation = real

    def test_zero_counters_does_not_interrupt_lifecycle(self):
        self.feed(frame())
        self.eng.zero_counters()
        self.assertEqual(self.eng.status()['fwd'], 0)
        self.assertTrue(self.eng.status()['down'])
        self.eng.stop()
        self.assertEqual(self.kinds(), [24, 1, 2, 24])

    def test_proximity_is_reissued_while_hovering_so_a_restarted_app_registers(self):
        """A drawing app that starts after the pen is already in range only learns
        the device from a proximity event; without a periodic re-issue it treats
        every tablet event as a plain mouse and loses pressure and tilt."""
        clock = [1000.0]
        with patch.object(PP.time, 'monotonic', lambda: clock[0]):
            self.feed(frame())                      # enter + press
            self.assertEqual(self.kinds(), [24, 1])
            clock[0] += 0.3
            self.feed(frame(flags=8, pressure=0))    # lift while staying in range
            self.assertEqual(self.kinds().count(24), 1)
            clock[0] += 1.5
            self.feed(frame(flags=8, pressure=0))    # still hovering, no re-enter
            self.assertEqual(self.kinds().count(24), 2)
            clock[0] += 1.5
            self.feed(frame(flags=8, pressure=0))
            self.assertEqual(self.kinds().count(24), 3)
            self.assertEqual(sum(1 for k in self.kinds() if k == 2), 1)

    def test_proximity_is_not_injected_mid_stroke(self):
        clock = [2000.0]
        with patch.object(PP.time, 'monotonic', lambda: clock[0]):
            self.feed(frame())
            clock[0] += 3.0
            self.feed(frame(x=12002, pressure=3000))   # tip still down
            self.assertEqual(self.kinds().count(24), 1)
            self.assertEqual(self.kinds()[-1], 6)

    def test_unknown_device_malformed_and_non_pen_reports_are_dropped(self):
        for kwargs, report in [({'device': 99}, frame()), ({'rid': 1}, frame()),
                               ({'rc': -1}, frame()), ({}, frame()[:-2]), ({}, b'\x04' + frame()[1:])]:
            self.feed(report, **kwargs)
        self.eng._device_records[44] = ('unverified', 0x2717, 2, False)
        self.feed(frame())
        self.assertEqual(self.kinds(), [])

    def test_disconnect_and_stop_close_the_active_stroke(self):
        self.feed(frame())
        with patch.object(E, 'device_info', return_value=('Xiaomi Pad 9 Pro Max', 0x2717, 0x2D05)):
            self.eng._device_cb(False)(None, 0, None, 44)
        self.feed(frame())
        self.eng.stop()
        self.assertEqual(self.kinds(), [24, 1, 2, 24])

    def test_stock_and_module_report_sequences(self):
        # Synthetic frames in the verified wire format; no captured strokes.
        fixture = Path(__file__).with_name('fixtures') / 'pro_pen_reports.json'
        for name, frames in json.loads(fixture.read_text()).items():
            with self.subTest(name=name):
                self.eng = E.Engine()
                self.eng._device_records[44] = ('fixture', 0x2717, 0x2D05, True)
                self.eng._pro_devices.add(44)
                self.eng.update(pro_pen=True, natural='on')
                self.events.clear()
                for raw in frames:
                    self.feed(bytes.fromhex(raw))
                self.eng.stop()
                self.assertEqual(self.kinds().count(1), 1)
                self.assertEqual(self.kinds().count(2), 1)
                self.assertIn(6, self.kinds())
                self.assertFalse(self.nav)
                self.assertTrue(any(NSEvent.eventWithCGEvent_(ev).pressure() > .05
                                    for ev in self.events if Q.CGEventGetType(ev) == 6))


if __name__ == '__main__':
    unittest.main()
