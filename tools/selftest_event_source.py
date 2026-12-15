"""Exercise both taps without installing them or sending system events."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import Quartz as Q
import dptouch_event_source as source
import dptouch_gesture_bridge as keys
from dptouch_scroll import MAGIC, ScrollSmoother


class TabletSource(unittest.TestCase):
    def setUp(self):
        self.engine = SimpleNamespace(running=True, devices=[("pad", 0x2717, 0x2D05, True)])
        def accept(event):
            return source.from_tablet(event, self.engine)
        self.fn_icons = False
        self.action = Mock()
        self.bridge = keys.GestureBridge(Mock(), accept, self.action, lambda: self.fn_icons)
        self.bridge._media = Mock()
        self.bridge._notify_center = Mock()
        self.scroll = ScrollSmoother(Mock(), accept)
        for mocker in (
            patch.object(source, "sender_identity", side_effect={1: (0x2717, 0x2D05),
                         2: (0x1234, 0x5678), 3: None}.get),
            patch.object(Q, "CGEventGetIntegerValueField", side_effect=lambda e, f: e.get(f, 0)),
            patch.object(Q, "CGEventGetFlags", side_effect=lambda e: e.get("flags", 0)),
        ):
            mocker.start()
            self.addCleanup(mocker.stop)

    def key(self, sender, code, flags=0, repeat=0, up=False, consumed=False):
        event = {87: sender, Q.kCGKeyboardEventKeycode: code, "flags": flags,
                 Q.kCGKeyboardEventAutorepeat: repeat}
        kind = Q.kCGEventKeyUp if up else Q.kCGEventKeyDown
        self.assertIs(self.bridge._callback(None, kind, event, None), None if consumed else event)

    def test_icons_require_a_complete_matching_tablet_press(self):
        for number, code in enumerate((83, 84, 85, 86, 87, 88), 1):
            self.key(1, code, up=True)
            self.key(1, code, keys.ICON_MODS | keys.FN_FLAG, consumed=True)
            self.key(1, code, keys.ICON_MODS, repeat=1, consumed=True)
            self.key(2, code, up=True)
            self.assertEqual(self.action.call_count, number - 1)
            self.key(1, code, up=True, consumed=True)
            self.key(1, code, up=True)
        self.assertEqual(self.action.call_args_list, [call(i) for i in range(1, 7)])
        self.bridge._media.assert_not_called()
        self.bridge._notify_center.assert_not_called()

    def test_check_only_counts_complete_icon_pairs_from_tablet(self):
        check = self.bridge.check
        check.start()
        token = check.snapshot()[0]
        for sender in (0, 2, 3):
            self.key(sender, keys.ICON_CODES[1], keys.ICON_MODS)
            self.key(sender, keys.ICON_CODES[1], up=True)
        for code in (0, keys.ICON_CODES[2], keys.FUNCTION_CODES[2]):
            self.key(1, code)
            self.key(1, code, up=True)
        self.assertEqual(check.snapshot(), (token, 0, False))
        self.fn_icons = True
        for n, code in enumerate(keys.ICON_CODES):
            self.key(1, keys.FUNCTION_CODES[n], consumed=True)
            self.key(1, keys.FUNCTION_CODES[n], up=True, consumed=True)
            self.assertEqual(check.snapshot(), (token, (1 << n) - 1, True))
            for _ in range(2):
                self.key(1, code, keys.ICON_MODS, consumed=True)
                self.key(1, code, keys.ICON_MODS, repeat=1, consumed=True)
                self.key(1, code, up=True, consumed=True)
                self.assertEqual(check.snapshot(), (token, (2 << n) - 1, False))
        self.action.assert_not_called()
        check.stop()
        self.assertEqual(check.snapshot(), (None, 0, False))
        self.key(1, code, keys.ICON_MODS, consumed=True)
        self.key(1, code, up=True, consumed=True)
        self.action.assert_called_once_with(6)

    def test_no_action_or_false_positive_when_press_spans_check_boundary(self):
        code, check = keys.ICON_CODES[-1], self.bridge.check
        for before, after in (([], [check.start]), ([check.start], [check.stop]),
                              ([check.start], [check.stop, check.start]),
                              ([], [check.start, check.stop])):
            check.stop()
            for operation in before:
                operation()
            self.key(1, code, keys.ICON_MODS, consumed=True)
            for operation in after:
                operation()
            self.key(1, code, up=True, consumed=True)
            self.assertEqual(check.snapshot()[1:], (0, False))
            self.action.assert_not_called()

    def test_readiness_requires_enabled_active_tap(self):
        self.assertFalse(self.bridge.can_check())
        self.bridge._tap = object()
        with patch.object(Q, 'CGEventTapIsEnabled', side_effect=[True, False, OSError()]):
            self.assertTrue(self.bridge.can_check())
            self.assertFalse(self.bridge.can_check())
            self.assertFalse(self.bridge.can_check())
            self.bridge._active = False
            self.assertFalse(self.bridge.can_check())

    def test_fn_passthrough_and_opt_in(self):
        self.assertEqual(keys.ICON_MODS, Q.kCGEventFlagMaskControl | Q.kCGEventFlagMaskCommand |
                         Q.kCGEventFlagMaskAlternate | Q.kCGEventFlagMaskShift)
        for code in (122, 120, 99, 118, 96, 97):
            self.key(1, code, keys.FN_FLAG)
            self.key(1, code, up=True)
        self.fn_icons = True
        for code in keys.FUNCTION_CODES:
            for mods in range(1, 16):
                self.key(1, code, mods << 17)
                self.key(1, code, up=True)
        for code in keys.ICON_CODES:
            for mods in range(15):
                self.key(1, code, mods << 17)
                self.key(1, code, up=True)
        for code in keys.FUNCTION_CODES + keys.ICON_CODES:
            for sender in (0, 2, 3):
                for mods in (0, keys.ICON_MODS):
                    self.key(sender, code, mods)
                    self.key(sender, code, up=True)
            self.key(1, code, repeat=1)
        for code in (98, 100, 101, 109, 103, 111):  # standard F7..F12
            self.key(1, code)
            self.key(1, code, up=True)
        self.action.assert_not_called()
        for code in keys.FUNCTION_CODES:
            self.key(1, code, keys.FN_FLAG, consumed=True)
            self.key(1, code, up=True, consumed=True)
        self.assertEqual(self.action.call_args_list, [call(i) for i in range(1, 7)])

    def test_disabled_disconnected_or_expired(self):
        code = keys.ICON_CODES[2]
        self.key(1, code, keys.ICON_MODS, consumed=True)
        self.engine.running = False
        self.key(1, code, up=True, consumed=True)
        self.key(1, code, keys.ICON_MODS)
        self.engine.running = True
        self.key(1, code, keys.ICON_MODS, consumed=True)
        self.bridge._callback(None, Q.kCGEventTapDisabledByTimeout, {}, None)
        self.key(1, code, up=True)
        with patch.object(keys, 'time') as clock:
            clock.monotonic.side_effect = [5.0, 7.0]
            self.key(1, code, keys.ICON_MODS, consumed=True)
            self.key(1, code, up=True)
        self.engine.devices = [('unverified', 0x2717, 0x2D05, False)]
        self.key(1, code, keys.ICON_MODS)
        self.action.assert_not_called()

    def test_duplicate_semantic_toggle_but_repeating_brightness(self):
        with patch.object(keys, 'time') as clock:
            for number, when in ((3, 1), (3, 1.02), (3, 1.25), (1, 2), (1, 2.02)):
                clock.monotonic.return_value = when
                code = keys.ICON_CODES[number - 1]
                self.key(1, code, keys.ICON_MODS, consumed=True)
                self.key(1, code, up=True, consumed=True)
        self.assertEqual(self.action.call_args_list, [call(3), call(3), call(1), call(1)])

    def test_listen_only_fallback_preserves_media_and_gestures(self):
        with patch.object(Q, 'CGEventTapCreate', side_effect=[RuntimeError('denied'), None]) as create:
            self.bridge._run()
            self.assertEqual(create.call_args_list[-1].args[2], Q.kCGEventTapOptionListenOnly)
        self.assertFalse(self.bridge._active)
        self.fn_icons = True
        for code in keys.FUNCTION_CODES + keys.ICON_CODES:
            self.key(1, code, keys.ICON_MODS)
            self.key(1, code)
        self.action.assert_not_called()
        self.key(1, keys.F13_KEYCODE)
        self.key(1, keys.F17_KEYCODE)
        self.bridge._notify_center.assert_called_once()
        self.bridge._media.assert_called_once_with(2)

    def wheel(self, sender, continuous=False, tag=0):
        event = {87: sender, Q.kCGScrollWheelEventDeltaAxis1: 1,
                 Q.kCGScrollWheelEventIsContinuous: continuous, Q.kCGEventSourceUserData: tag}
        return self.scroll._on_event(None, Q.kCGEventScrollWheel, event, None)

    def test_external_and_unattributed_events_pass(self):
        for sender in (0, 2, 3):
            self.key(sender, keys.F13_KEYCODE)
            self.key(sender, keys.F17_KEYCODE)
            self.assertIsNotNone(self.wheel(sender))
        self.key(1, keys.F13_KEYCODE, flags=Q.kCGEventFlagMaskCommand)
        self.key(1, keys.F17_KEYCODE, repeat=1)
        self.assertIsNotNone(self.wheel(1, continuous=True))
        self.assertIsNotNone(self.wheel(1, tag=MAGIC))
        self.bridge._notify_center.assert_not_called()
        self.bridge._media.assert_not_called()
        self.assertEqual(self.scroll._vel_v, 0)

    def test_connected_tablet_only(self):
        self.key(1, keys.F13_KEYCODE)
        self.bridge._notify_center.assert_called_once()
        for code, command in [(keys.F16_KEYCODE, 5), (keys.F17_KEYCODE, 2), (keys.F18_KEYCODE, 4)]:
            self.key(1, code)
            self.bridge._media.assert_called_with(command)
        self.assertIsNone(self.wheel(1))
        self.assertGreater(self.scroll._vel_v, 0)
        self.engine.running = False
        self.key(1, keys.F13_KEYCODE)
        self.assertIsNotNone(self.wheel(1))
        self.engine.running, self.engine.devices = True, []
        self.key(1, keys.F13_KEYCODE)
        self.assertIsNotNone(self.wheel(1))
        self.bridge._notify_center.assert_called_once()


if __name__ == "__main__":
    unittest.main()
