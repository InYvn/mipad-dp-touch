#!/usr/bin/env python3
"""Offline geometry and validation for professional pen tip alignment."""
import json
import math
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_mapping as M
import dptouch_pen_alignment as A
import dptouch_pen_guide as PG


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        self.screen = A.Surface(14, 0, 1704, 1136)
        self.delta = A.Correction(1.005, .996, -.006, .007)

    def run_profile(self, transform, previous=A.IDENTITY):
        guide = A.Guide(self.screen, previous)
        for point in A.ANCHORS:
            self.assertEqual(guide.target, point)
            guide.tap(*previous.point(*transform.undo(*point)))
        self.assertIsNone(guide.target)
        return guide

    def test_known_offset_and_scale(self):
        guide = self.run_profile(self.delta)
        self.assertIsNotNone(guide.result)
        for col in range(21):
            for row in range(21):
                point = (col/20, row/20)
                fit = guide.result.point(*self.delta.undo(*point))
                self.assertLess(self.screen.distance(point, fit), .001)
        self.assertEqual(guide.result.point(-1, 3), (0, 1))

    def test_repeat_alignment_replaces_instead_of_stacking(self):
        previous = A.Correction(1, 1, .002, -.003)
        result = self.run_profile(self.delta, previous).result
        for pt in A.ANCHORS:
            self.assertLess(self.screen.distance(result.point(*pt), self.delta.point(*pt)), .00001)
        self.assertIsNone(self.run_profile(self.delta, self.delta).result)

    def test_outlier_does_not_advance_and_restart_discards(self):
        guide = A.Guide(self.screen)
        guide.tap(.9, .2)
        guide.tap(math.nan, .14)
        self.assertEqual(guide.samples, [])
        guide.tap(.14, .14)
        self.assertEqual(len(guide.samples), 1)
        guide.restart()
        self.assertEqual(guide.samples, [])
        self.assertIsNone(guide.result)

    def test_center_is_an_independent_check(self):
        guide = A.Guide(self.screen)
        for point in A.ANCHORS[:-1]:
            guide.tap(*self.delta.undo(*point))
        guide.tap(.5, .5)
        self.assertIsNone(guide.result)
        self.assertIn("不一致", guide.message)
        guide.tap(.5, .5)
        self.assertEqual(len(guide.samples), 5)

    def test_bad_edges_or_no_improvement_not_saved(self):
        self.assertIsNone(self.run_profile(A.IDENTITY).result)
        self.assertIsNone(self.run_profile(A.Correction(dx=.015)).result)
        self.assertIsNone(self.run_profile(A.Correction(sy=1.03, dy=-.015)).result)
        with self.assertRaises(ValueError):
            A.store({}, self.screen, A.Correction(dx=.12))

    def test_invalid_and_tampered_profiles_ignored(self):
        for invalid in [None, 1, 'bad', [1704, 1136], [1704, 1136, 1, 1, float('nan'), 0],
                        [1704, 1136, 1, 1, 0, 1e200], [1704, 1136, 1, 1, True, 0],
                        [1704, 1136, 1, 1, {}, 0], [1704, 1136, 1, 1, 0, .05],
                        [1704, 1136, 1.04, 1, 0, 0], ['1704', 1136, 1, 1, 0, 0]]:
            self.assertEqual(A.clean({'0': invalid}), {})
        self.assertEqual(A.clean({'45': [1704, 1136, 1, 1, 0, 0]}), {})

    def test_no_reuse_across_mirror_rotation_or_size(self):
        target = dict(id=14, kind='tablet', panel=True, takeover=True, rect=(0, 0, 1704, 1136))
        self.assertEqual(A.surface(target, M.PanelMap()), self.screen)
        for kw in (dict(kind='auto'), dict(id=None), dict(takeover=False), dict(mirrored=True),
                   dict(rect=(0, 0, 800, 0)), dict(panel=False)):
            self.assertIsNone(A.surface(dict(target, **kw), M.PanelMap()))
        self.assertIsNone(A.surface(target, M.PanelMap(viewport=(.1, 0, .8, 1))))
        records = json.loads(json.dumps(A.store({}, self.screen, self.delta)))
        for screen in (None, A.Surface(14, 180, 1704, 1136), A.Surface(14, 0, 3408, 2272)):
            self.assertEqual(A.lookup(records, screen), A.IDENTITY)
        rotated = A.Surface(14, 90, 1136, 1704)
        other = A.Correction(dx=.002)
        records = A.store(records, rotated, other)
        self.assertEqual(A.lookup(records, rotated), other)
        self.assertEqual(A.lookup(records, self.screen), self.delta)
        cleared = A.store(records, self.screen, None)
        self.assertEqual(A.lookup(cleared, rotated), other)
        self.assertEqual(A.lookup(cleared, self.screen), A.IDENTITY)
        self.assertIn("0", records)

    def test_noise_and_quantization(self):
        rng = random.Random(3207)
        for angle in A.ANGLES:
            size = (1136, 1704) if angle in (90, 270) else (1704, 1136)
            screen = A.Surface(14, angle, *size)
            for _ in range(80):
                guide = A.Guide(screen)
                for point in A.ANCHORS:
                    xy = self.delta.undo(*point)
                    guide.tap(*(round((v + rng.uniform(-.7, .7) / n) * 32767)/32767
                                for v, n in zip(xy, size)))
                self.assertIsNotNone(guide.result, guide.message)
                for point in ((0, 0), (.3, .6), (1, 1)):
                    self.assertLess(screen.distance(guide.result.point(*self.delta.undo(*point)), point), 1.6)


class GuideLifecycle(unittest.TestCase):
    def setUp(self):
        self.app = Mock(enabled=True, cfg={'pro_pen': True}, _quitting=False)
        self.panel = self.app._pen_guide_window
        self.view = self.panel.contentView()
        self.view.deadline = 110.
        self.view.app = self.app
        self.view.expected = (A.Surface(14, 0, 1704, 1136), A.IDENTITY, 127., 44)
        self.app.engine.alignment_context.return_value = self.view.expected
        self.panel.isKeyWindow.return_value = True
        self.view.window.return_value = self.panel
        self.app.function_keys.panel_display_id.return_value = 14
        self.screen = Mock()
        self.screen.deviceDescription.return_value = {"NSScreenNumber": 14}
        self.screen.frame.return_value.size = (1704, 1136)
        self.panel.frame.return_value = self.screen.frame.return_value
        def check():
            with patch.object(PG, "A") as kit:
                kit.NSScreen.screens.return_value = [self.screen]
                return PG.PenGuideView.is_current(self.view)
        self.view.is_current.side_effect = check

    def test_expiry_releases_samples_and_panel(self):
        with patch.object(PG.time, 'monotonic', side_effect=[109., 110.]):
            PG.tick(self.app)
            self.panel.close.assert_not_called()
            PG.tick(self.app)
        self.assertIsNone(self.app._pen_guide_window)
        self.assertIsNone(self.view.app)
        self.view.guide.restart.assert_called_once()
        self.panel.close.assert_called_once()
        self.app._apply.assert_not_called()

    def test_changed_device_or_mode_discard_instead_of_saving(self):
        for cause in ('pause', 'nav', 'other_pen', 'other_window', 'unplug', 'frame', 'quit'):
            with self.subTest(cause=cause), patch.object(PG.time, 'monotonic', return_value=100.):
                self.setUp()
                if cause == 'pause':
                    self.app.enabled = False
                elif cause == 'nav':
                    self.app.cfg['pro_pen'] = False
                elif cause == 'other_pen':
                    self.app.engine.alignment_context.return_value = (*self.view.expected[:3], 45)
                elif cause == 'other_window':
                    self.panel.isKeyWindow.return_value = False
                elif cause == 'unplug':
                    self.app.engine.alignment_context.return_value = None
                elif cause == 'frame':
                    self.panel.frame.return_value = Mock()
                else:
                    self.app._quitting = True
                PG.tick(self.app)
                self.view.guide.restart.assert_called_once()
                self.panel.close.assert_called_once()
                self.app._apply.assert_not_called()

    def test_display_must_still_match_at_confirmation(self):
        screen = Mock()
        screen.deviceDescription.return_value = {'NSScreenNumber': 14}
        screen.frame.return_value.size = (1704, 1136)
        with patch.object(PG.A, 'NSScreen') as ns:
            ns.screens.return_value = [screen]
            self.app.function_keys.panel_display_id.return_value = 14
            self.assertIs(PG.active_screen(self.app, self.view.expected), screen)
            screen.frame.return_value.size = (1136, 1704)
            self.assertIsNone(PG.active_screen(self.app, self.view.expected))
            screen.frame.return_value.size = (1704, 1136)
            self.app.function_keys.panel_display_id.return_value = 15
            self.assertIsNone(PG.active_screen(self.app, self.view.expected))


if __name__ == "__main__":
    unittest.main()
