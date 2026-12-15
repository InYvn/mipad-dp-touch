"""Offline boundary tests. No HID devices, screen locks or real event posting."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch as app
import dptouch_engine as E
import hid_bridge as H


class InterruptedInput(unittest.TestCase):
    def setUp(self):
        for mocker in (
            patch.object(E.DP, "resolve_target", return_value=dict(
                value="tablet", takeover=True, rect=(0, 0, 800, 600), label="test")),
            patch.object(E, "system_natural_scrolling", return_value=False),
            patch.object(E, "device_info", return_value=("Xiaomi Pad 9 Pro Max", 0x2717, 0x2D05)),
            patch.object(H.cg, "CGEventGetLocation", return_value=H.CGPoint(200, 200)),
            patch.object(H.cg, "CGEventPost", side_effect=AssertionError("unexpected CGEventPost")),
        ):
            mocker.start()
            self.addCleanup(mocker.stop)
        self.eng = E.Engine()
        self.eng._device_records[44] = ("pen", 0x2717, 0x2D05, True)
        self.eng._pro_devices.add(44)
        self.events = []
        self.eng.b.post = lambda kind, **kw: self.events.append(kind)

    def drag(self):
        self.eng.feed(0x01, 0x30, 500, 0, 1000, device=44)
        self.eng.feed(0x01, 0x31, 500, 0, 1000, device=44)
        self.eng.feed(0x0D, 0x42, 1, 0, 1, device=44)
        self.eng.b.hold_t0 -= 0.5
        self.eng.feed(0x01, 0x30, 700, 0, 1000, device=44)
        self.assertTrue(self.eng.b.dragging)

    def released_once(self):
        self.assertEqual(self.events.count(H.LDOWN), 1)
        self.assertEqual(self.events.count(H.LUP), 1)
        self.assertFalse(self.eng.b.down or self.eng.b.dragging or self.eng._want_down)

    def test_unplug_owning_device_only(self):
        self.eng._device_records[55] = ("touch", 0x2717, 0x2D05, True)
        self.drag()
        remove = self.eng._device_cb(False)
        remove(None, 0, None, 55)
        self.assertTrue(self.eng.b.dragging)
        remove(None, 0, None, 44)
        self.released_once()
        self.eng.stop()
        self.released_once()

    def test_change_binding(self):
        self.drag()
        self.eng.update(bind_tap="none")
        self.released_once()

    def test_stop_during_drag(self):
        self.drag()
        self.eng.stop()
        self.eng.stop()
        self.released_once()

    def test_failed_manager_creation_never_reports_success(self):
        kit = Mock()
        kit.IOHIDManagerCreate.return_value = None
        with patch.object(H, "iokit", kit), patch.object(H, "cf", Mock()):
            self.eng._hid_thread()
        self.assertNotEqual(self.eng.rc, 0)
        self.assertFalse(self.eng.running)
        kit.IOHIDManagerSetDeviceMatchingMultiple.assert_not_called()

    def test_display_resync(self):
        self.drag()
        self.eng.resync_display()
        self.released_once()

    def test_cancel_pending_tap_does_not_click(self):
        self.eng.feed(0x0D, 0x42, 1, 0, 1, device=44)
        self.eng.reset_transient()
        self.eng.feed(0x0D, 0x42, 0, 0, 1, device=44)
        self.assertEqual(self.events, [])

    def test_all_input_modes_open_distinct_managers(self):
        for mode in ("auto", "pen", "touch"):
            for unknown in (True, False):
                with self.subTest(mode=mode, allow_unknown=unknown):
                    e = self.eng
                    e.cfg.update(input_mode=mode, allow_unknown=unknown)
                    e._stop_flag = False
                    kit, cf = Mock(), Mock()
                    kit.IOHIDManagerCreate.side_effect = [1, 2]
                    kit.IOHIDManagerOpen.return_value = 0
                    cf.CFRunLoopRunInMode.side_effect = lambda *args: setattr(e, "_stop_flag", True)
                    with patch.object(H, "iokit", kit), patch.object(H, "cf", cf), \
                            patch.object(H, "cfstr", return_value=123), \
                            patch.object(e, "_match", side_effect=lambda u: u[0]):
                        e._hid_thread()
                    self.assertEqual(e.rc, 0, e.last_error)
                    matched = [c.args[1] for c in kit.IOHIDManagerSetDeviceMatchingMultiple.call_args_list]
                    self.assertCountEqual(matched, H.match_usages(mode))
                    opens = [c.args[1] for c in kit.IOHIDManagerOpen.call_args_list]
                    self.assertEqual(opens, [int(u == E.PEN_USAGE and not unknown) for u in matched])


class DisconnectLock(unittest.TestCase):
    def test_pause_restart_and_genuine_disconnect(self):
        a = Mock(enabled=True, _quitting=False, cfg={"lock_on_disconnect": True},
                 _locker=app.LOCK.LockDecider())
        def tick(t, present, running=True, session=1):
            with patch.object(app.time, "monotonic", return_value=t):
                app.DPApp._tick_lock(a, dict(running=running, started_at=session,
                                             devices=["pad"] if present else []))
        with patch.object(app.LOCK, "external_display_count", return_value=0), \
                patch.object(app.LOCK, "screen_locked", return_value=False), \
                patch.object(app.LOCK, "lock_screen") as lock, patch.object(app, "log"):
            tick(0, True)
            a.enabled = False
            tick(1, False)
            tick(11, False)
            a.enabled = True
            tick(12, True)
            tick(13, False, running=False)
            tick(24, False, running=False)
            tick(25, True)
            tick(26, False, session=2)
            tick(36, False, session=2)
            lock.assert_not_called()
            tick(40, True, session=2)
            tick(41, False, session=2)
            tick(48, False, session=2)
            lock.assert_not_called()
            tick(49, False, session=2)
            tick(99, False, session=2)
            lock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
