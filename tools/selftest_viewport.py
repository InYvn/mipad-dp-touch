#!/usr/bin/env python3
"""Simulate mirrored screens, local pen events and changed display identities."""
import math
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_mapping as M
import dptouch_mirror as MR
import dptouch_pen_guide as PG
import dptouch_viewport as V


TARGET = dict(panel=True, takeover=True, kind='tablet', id=11, mirrored=True,
              mirror_of=22, rect=(0, 0, 1920, 1080))


def inverse(angle, x, y):
    return {0: (x, y), 90: (y, 1-x), 180: (1-x, 1-y), 270: (1-y, x)}[angle]


def project(angle, spans, point):
    x, y = (.5 + (t-.5)*v for t, v in zip(point, spans))
    return inverse(angle, x, y)


def measure(screen, previous, actual, rng=None):
    guide = V.Guide(screen, previous.viewport)
    for p in guide.anchors:
        x, y = project(screen.angle, actual, p)
        if rng:
            x += rng.uniform(-.00035, .00035)
            y += rng.uniform(-.00035, .00035)
        # Quantize on the way in (HID) and again on the way out (CGEvent).
        x, y = previous.point(round(x*32767)/32767, round(y*32767)/32767)
        guide.tap(round(x*32767)/32767, round(y*32767)/32767)
    return guide


class ViewportTests(unittest.TestCase):
    def test_rotation_noise_and_recovery(self):
        rng = random.Random(45527)
        for angle in (0, 90, 180, 270):
            size = (1080, 1920) if angle % 180 else (1920, 1080)
            target = dict(TARGET, rotation=angle, rect=(-1900, -120, *size))
            screen = V.surface(target, angle)
            for old in ((1, 1), (.86, 1), (1, .84), (.45, .9)):
                data = V.store({}, screen, old)
                previous = M.for_target(target, dict(mirror_viewports=data))
                for actual in ((1, 1), (.90, 1), (1, .76), (.94, .81), (.4, 1)):
                    if old == actual:
                        continue
                    for _ in range(12):
                        with self.subTest(angle=angle, old=old, actual=actual):
                            guide = measure(screen, previous, actual, rng)
                            self.assertIsNotNone(guide.result, guide.message)
                            for estimated, real in zip(guide.result, actual):
                                self.assertAlmostEqual(estimated, real, delta=.003)
                            data = V.store(data, screen, guide.result)
                            panel = M.for_target(target, dict(mirror_viewports=data))
                            for p in ((.2, .2), (.9, .15), (.5, .5), (.8, .8)):
                                point = panel.point(*project(angle, actual, p))
                                self.assertLess(math.dist(point, p), .003)
                            if actual[0] < 1:
                                self.assertIsNone(panel.point(*inverse(angle, .001, .5)))
                            if actual[1] < 1:
                                self.assertIsNone(panel.point(*inverse(angle, .5, .001)))

    def test_measured_only_during_auto_mirroring(self):
        view = V.surface(TARGET, 0)
        old = M.for_target(TARGET, {})
        cfg = dict(mirror_viewports=V.store({}, view, (1., .8)))
        new = M.for_target(TARGET, cfg)
        self.assertNotEqual(old, new)
        self.assertEqual(new.viewport[2:], (1., .8))
        self.assertIsNone(new.contacts(((0,.4,.09),)))
        self.assertEqual(new.point(.5,.5), (.5,.5))
        self.assertEqual(M.for_target(TARGET, dict(cfg, panel_fit="fit")), old)
        self.assertTrue(M.for_target(TARGET, dict(cfg, panel_fit="full")).identity)
        for update in [dict(rect=(0, 0, 1280, 720)), dict(mirrored=False), dict(panel=False),
                       dict(takeover=False), dict(rotation=90), dict(kind="auto"),
                       dict(mirror_of=0), dict(mirror_of=11)]:
            target = dict(TARGET, **update)
            self.assertEqual(M.for_target(target, cfg), M.for_target(target, {}))
        again = dict(TARGET, id=85, mirror_of=86)
        self.assertEqual(M.for_target(again, cfg), new)
        self.assertFalse(V.store(cfg['mirror_viewports'], view, None))

    def test_invalid_records_do_not_map_input(self):
        for item in (None, [], True, {0: []}, {"90": {}}, {"0": ["x", 800, 1, 1]},
                     {"0": [1920, 1080, .1, 1]}, {"0": [1920, 1080, 1, math.nan]},
                     {"0": [1920, 1080, True, 1]}, {"0": [1920, 1080, 1.01, 1]},
                     {"45": [1920, 1080, 1, 1]}):
            self.assertFalse(V.clean(item))
        with self.assertRaises(ValueError):
            V.store({}, V.surface(TARGET, 0), (.8, -.8))

    def test_no_shift_no_relearning_and_center_crosscheck(self):
        surface = V.surface(TARGET, 0)
        old = M.for_target(TARGET, {})
        guide = measure(surface, old, old.viewport[2:])
        self.assertIsNone(guide.result)
        self.assertIn('已较准', guide.message)
        for offset in ('center', 'shift', 'inconsistent'):
            guide.restart()
            for i, p in enumerate(guide.anchors):
                x, y = project(0, (.9, .78), p)
                if offset == 'shift' or (offset == 'center' and i == 4) or (offset == 'inconsistent' and i == 2):
                    x += .018
                guide.tap(*old.point(x, y))
            self.assertIsNone(guide.result)
            self.assertIn('不一致', guide.message)
        guide.restart()
        guide.tap(.99,.99)
        guide.tap(math.nan,.2)
        self.assertEqual(guide.samples, [])

    def test_guide_only_on_exact_mirror_and_after_keep(self):
        screen = V.surface(TARGET, 0)
        ctx = screen, M.for_target(TARGET, {}).viewport, 1., 42
        app = Mock(enabled=True, cfg={'pro_pen': True}, _quitting=False)
        app.engine.alignment_context.return_value = ctx
        app.mirror_preview.phase = 'preview'
        with patch.object(MR, 'current', return_value=MR.Pair(22, 11, True)) as topology:
            self.assertIsNone(PG.context(app, mirror=True))
            app.mirror_preview.phase = 'kept'
            self.assertEqual(PG.context(app, mirror=True), ctx)
            with patch.object(PG, 'A') as kit:
                primary = Mock()
                primary.deviceDescription.return_value = {'NSScreenNumber': 22}
                primary.frame.return_value.size = (1920, 1080)
                kit.NSScreen.screens.return_value = [primary]
                self.assertIs(PG.active_screen(app, ctx), primary)
                app.function_keys.panel_display_id.assert_not_called()
                for pair in (None, MR.Pair(23, 11, True), MR.Pair(22, 12, True), MR.Pair(22, 11, False)):
                    topology.return_value = pair
                    self.assertIsNone(PG.active_screen(app, ctx))


if __name__ == '__main__':
    unittest.main()
