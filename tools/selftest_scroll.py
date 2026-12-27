"""Replay tablet wheel input. Never install an event tap or post to the desktop."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_scroll as scroll

Q = scroll.Q


class AxisTests(unittest.TestCase):
    def test_slow_steps_are_symmetric_and_settle_in_profile_order(self):
        for hz in (60, 90, 120, 144):
            durations = []
            for profile in scroll.PROFILES.values():
                moves = []
                for direction in (1, -1):
                    axis = scroll.ScrollAxis()
                    distance = direction * 28 * profile.gain
                    axis.push(0, distance, profile.tau)
                    frames = [axis.advance(i / hz, 100, profile.tau) for i in range(1, hz // 2)]
                    moves.append(frames)
                    self.assertFalse(axis)
                    self.assertEqual(sum(frames), distance)
                    self.assertTrue(all(0 <= d * direction <= 12 for d in frames))
                self.assertEqual(moves[0], [-x for x in moves[1]])
                end = max(i+1 for i, v in enumerate(moves[0]) if v)
                durations.append(end / hz)
                if hz == 120:
                    self.assertTrue(all(moves[0][:end]))
            self.assertLess(durations[0], durations[1])
            self.assertLess(durations[1], durations[2])
            self.assertLess(durations[2], .32)

    def test_continuous_swipe_is_even_and_preserves_distance(self):
        # Even a slow step every 133 ms should not come to a halt in between.
        for name in ("smooth", "glide"):
            p = scroll.PROFILES[name]
            for spacing in (2, 3, 4, 6, 12, 16):
                axis = scroll.ScrollAxis()
                frames = []
                for i in range(144):
                    if i % spacing == 0:
                        axis.push(i / 120, 28 * p.gain, p.tau)
                    frames.append(axis.advance((i + 1) / 120, 50, p.tau))
                tail = [axis.advance((144 + i) / 120, 50, p.tau) for i in range(1, 61)]
                self.assertEqual(sum(frames + tail), 144 // spacing * 28 * p.gain)
                self.assertTrue(all(frames))
                if spacing <= 6:
                    self.assertLessEqual(max(frames[60:]) - min(frames[60:]), 2)
                self.assertFalse(axis)

    def test_elapsed_time_handles_dropped_frames_and_fractional_steps(self):
        totals = []
        for times in ([.01, .02, .03, .04], [.005, .036, .04], [.04]):
            axis = scroll.ScrollAxis()
            for _ in range(4):
                axis.push(0, 27.25, .036)
            sent = sum(axis.advance(t, 100, .036) for t in times)
            totals.append(sent)
            self.assertEqual(sent + axis.advance(.4, 100, .036), 109)
            self.assertFalse(axis)
        self.assertEqual(len(set(totals)), 1)

    def test_flood_is_limited_and_never_replayed_after_stop(self):
        for sign in (1, -1):
            axis = scroll.ScrollAxis()
            axis.push(0, sign * 2800, .036)
            frames = [axis.advance(i / 120, 50, .036) for i in range(1, 61)]
            self.assertLessEqual(max(map(abs, frames)), 50)
            self.assertFalse(any(frames[36:]))
            self.assertFalse(axis)

    def test_invalid_settings_fall_back(self):
        for key, speed in ((None, -1), ([], True), ("", float("nan")), ("other", "1")):
            self.assertEqual(scroll.settings(key, speed), ("smooth", 1.))


@unittest.skipUnless(Q, "Quartz required")
class WheelTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(scroll, 'time'))
        self.clock.monotonic.return_value = 0
        self.online = True
        self.accept = Mock(return_value=True)
        self.s = scroll.ScrollSmoother(Mock(), self.accept, connected=lambda: self.online)
        self.moves = []
        self.enterContext(patch.object(Q, 'CGEventPost', side_effect=self.post))

    def post(self, tap, event):
        self.moves.append((tap, event))

    def wheel(self, v, h=0, flags=0, unit=None):
        if unit is None:
            unit = Q.kCGScrollEventUnitLine
        event = Q.CGEventCreateScrollWheelEvent(None, unit, 2, v, h)
        Q.CGEventSetFlags(event, flags)
        return self.s._on_event(None, Q.kCGEventScrollWheel, event, None)

    def tick(self, t):
        self.clock.monotonic.return_value = t
        self.s._on_tick(None, None)

    def pixels(self):
        pairs = []
        for tap, event in self.moves:
            self.assertEqual(tap, Q.kCGHIDEventTap)
            get = Q.CGEventGetIntegerValueField
            self.assertEqual(get(event, Q.kCGEventSourceUserData), scroll.MAGIC)
            self.assertTrue(get(event, Q.kCGScrollWheelEventIsContinuous))
            pairs.append((get(event, Q.kCGScrollWheelEventPointDeltaAxis1),
                          get(event, Q.kCGScrollWheelEventPointDeltaAxis2)))
        return pairs

    def test_reverse_brakes_only_one_axis_even_after_a_fast_swipe(self):
        for i in range(8):
            self.assertIsNone(self.wheel(1, -1))
            self.tick((i * 2 + 1) / 120)
            self.tick((i * 2 + 2) / 120)
        before = len(self.moves)
        self.assertIsNone(self.wheel(-1))
        for i in range(17, 77):
            self.tick(i / 120)
        pairs = self.pixels()
        self.assertLess(pairs[before][0], 0)
        self.assertEqual(sum(v for v, _ in pairs[before:]), -63)
        self.assertEqual(sum(h for _, h in pairs), -8 * 63)

    def test_own_pixels_do_not_cancel_a_swipe(self):
        self.assertIsNone(self.wheel(0, 1))
        for i in range(1, 45):
            self.tick(i / 120)
            event = self.moves[-1][1]
            self.assertIs(self.s._on_event(None, Q.kCGEventScrollWheel, event, None), event)
        self.assertEqual(sum(h for _, h in self.pixels()), 63)
        self.accept.assert_called_once()

    def test_point_delta_acceleration_and_fallback(self):
        def travel(lines, points):
            self.moves.clear()
            ev = Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitLine, 2, lines, 0)
            Q.CGEventSetIntegerValueField(ev, Q.kCGScrollWheelEventPointDeltaAxis1, points)
            Q.CGEventSetFlags(ev, 0)
            self.assertIsNone(self.s._on_event(None, Q.kCGEventScrollWheel, ev, None))
            start = self.clock.monotonic.return_value
            for i in range(1, 60):
                self.tick(start + i / 120)
            return sum(v for v, _ in self.pixels())
        self.assertEqual(travel(1, 10), 63)
        self.assertEqual(travel(1, 56), 126)
        self.assertEqual(travel(-1, -56), -126)
        self.assertEqual(travel(2, 0), 126)
        self.s.feel = ("precise", .5)
        self.assertEqual(travel(1, 10), 14)
        self.s.feel = ("glide", 2.)
        self.assertEqual(travel(1, 10), 182)

    def test_live_setting_change_cancels_old_tail(self):
        self.assertIsNone(self.wheel(1))
        self.s.feel = ("precise", 1.)
        self.tick(.01)
        self.assertFalse(self.moves)
        self.assertIsNone(self.wheel(-1))
        for i in range(2, 32):
            self.tick(i / 120)
        self.assertEqual(sum(v for v, _ in self.pixels()), -28)

    def test_modified_native_and_foreign_wheels_pass_and_stop_the_tail(self):
        for flags in (Q.kCGEventFlagMaskControl, Q.kCGEventFlagMaskCommand,
                      Q.kCGEventFlagMaskAlternate, Q.kCGEventFlagMaskShift):
            self.assertIsNone(self.wheel(1))
            self.assertIsNotNone(self.wheel(1, flags=flags))
            self.tick(self.clock.monotonic.return_value + .02)
        self.assertIsNone(self.wheel(1))
        self.assertIsNotNone(self.wheel(1, unit=Q.kCGScrollEventUnitPixel))
        self.tick(.1)
        self.assertIsNone(self.wheel(1))
        self.accept.return_value = False
        self.assertIsNotNone(self.wheel(1))
        self.tick(.12)
        self.assertFalse(self.moves)

    def test_pause_timeout_and_stall_cannot_replay_a_tail(self):
        self.assertIsNone(self.wheel(1))
        self.online = False
        self.tick(.01)
        self.online = True
        self.tick(.02)
        self.assertIsNone(self.wheel(1))
        self.s._on_event(None, Q.kCGEventTapDisabledByTimeout, None, None)
        self.tick(.03)
        self.assertIsNone(self.wheel(1))
        self.tick(1)
        self.assertFalse(self.moves)
        self.assertIsNone(self.wheel(-1))
        self.tick(1.01)
        self.assertLess(self.pixels()[0][0], 0)

    def test_timer_only_runs_while_there_is_motion(self):
        self.s._loop = Q.CFRunLoopGetCurrent()
        self.addCleanup(self.s._cancel)
        for i in range(2):
            self.assertIsNone(self.wheel(1))
            timer = self.s._timer
            self.assertTrue(Q.CFRunLoopTimerIsValid(timer))
            self.assertIsNone(self.wheel(1))
            self.assertIs(self.s._timer, timer)
            for j in range(1, 61):
                self.tick(i * .5 + j / 120)
            self.assertFalse(Q.CFRunLoopTimerIsValid(timer))
            self.assertIsNone(self.s._timer)
        self.assertEqual(sum(v for v, _ in self.pixels()), 252)

    def test_cannot_create_pixels_restores_system_wheel(self):
        self.s._tap = object()
        self.s._running = True
        self.assertIsNone(self.wheel(1))
        with patch.object(Q, 'CGEventCreateScrollWheelEvent', return_value=None):
            self.tick(.01)
        self.assertFalse(self.s._running)
        self.assertIsNotNone(self.wheel(1))
        self.assertFalse(self.moves)

    def test_stop_then_restart_discards_pending_pixels(self):
        # Let the real run loop own its timer, without installing a global tap.
        import threading
        armed = threading.Event()
        def ready(message):
            if "已启动" in message:
                self.wheel(1)
                armed.set()
        self.s._log = ready
        with (patch.object(Q, 'CGEventTapCreate', return_value=object()),
              patch.object(Q, 'CGEventTapEnable'),
              patch.object(Q, 'CFMachPortCreateRunLoopSource'),
              patch.object(Q, 'CFMachPortInvalidate'),
              patch.object(Q, 'CFRunLoopAddSource')):
            for _ in range(3):
                armed.clear()
                self.s.start()
                try:
                    self.assertTrue(armed.wait(1))
                finally:
                    self.s.stop()
                self.assertFalse(self.s._thread.is_alive())
                self.assertIsNone(self.s._timer)
                self.assertFalse(self.s._vertical)
        self.assertFalse(self.moves)


if __name__ == "__main__":
    unittest.main()
