"""Exercise both taps without installing them or sending system events."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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
        self.bridge = keys.GestureBridge(Mock(), accept)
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

    def key(self, sender, code, flags=0, repeat=0):
        event = {87: sender, Q.kCGKeyboardEventKeycode: code, "flags": flags,
                 Q.kCGKeyboardEventAutorepeat: repeat}
        self.assertIs(self.bridge._callback(None, Q.kCGEventKeyDown, event, None), event)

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
