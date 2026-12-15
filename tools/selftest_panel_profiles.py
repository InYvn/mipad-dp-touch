#!/usr/bin/env python3
"""Round-trip, eviction, migration and isolation for two kinds of DP-in fit."""
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_mapping as M
import dptouch_panel_profiles as P
import dptouch_pen_alignment as A
import dptouch_viewport as V


class ProfileTests(unittest.TestCase):
    def test_flat_records_preserved_when_user_adds_a_second_size(self):
        a = A.Surface(1, 0, 1704, 1136)
        b = A.Surface(2, 0, 3408, 2272)
        first = {"0": [1704, 1136, 1., 1., .004, -.003]}
        result = A.store(first, b, A.Correction(dy=.002))
        self.assertEqual(A.lookup(result, a), A.Correction(dx=.004, dy=-.003))
        self.assertEqual(A.lookup(result, b), A.Correction(dy=.002))
        self.assertEqual(A.store(result, b, None), A.clean(first))
        self.assertEqual(first["0"][0], 1704)
        m = V.Mirror(1, 2, 0, 1920, 1080)
        n = V.Mirror(1, 2, 0, 2560, 1440)
        before = {"0": [1920, 1080, 1., .81]}
        after = V.store(before, n, (.9, .8))
        self.assertEqual(V.lookup(after, m)[2:], (1., .81))
        self.assertEqual(V.lookup(after, n)[2:], (.9, .8))
        self.assertEqual(V.store(after, n, None), V.clean(before))
        self.assertEqual(A.clean(after), {})
        self.assertEqual(V.clean(result), {})

    def test_switch_and_restore_after_reload(self):
        # Compare with a separate ordered dictionary per angle. Continuously
        # alternate adds, replacements, removals, lookup and JSON round trips.
        rng = random.Random(60215)
        for module in (A, V):
            expected = {angle: {} for angle in P.ANGLES}
            records = {}
            for i in range(640):
                angle = rng.choice(P.ANGLES)
                scale = rng.randrange(10, 22)
                w, h = 150 * scale, 100 * scale
                if angle in (90, 270):
                    w, h = h, w
                screen = (A.Surface(3, angle, w, h) if module is A
                          else V.Mirror(1, 2, angle, w, h))
                previous = expected[angle]
                previous.pop((w, h), None)
                value = None
                if i % 7:
                    value = (A.Correction(dx=rng.uniform(-.003, .003)) if module is A
                             else (1., rng.uniform(.7, 1.)))
                    previous[w, h] = value
                    if len(previous) > 8:
                        previous.pop(next(iter(previous)))
                records = module.store(records, screen, value)
                records = module.clean(json.loads(json.dumps(records)))
                self.assertEqual(len(records.get(str(angle), ())), len(previous))
                for width, height in [(w, h), *previous]:
                    expected_fit = previous.get((width, height))
                    if module is A:
                        self.assertEqual(A.lookup(records, A.Surface(100, angle, width, height)),
                                         expected_fit or A.IDENTITY)
                    else:
                        target = dict(kind="tablet", id=4, panel=True, mirror_of=3, mirrored=True,
                                      rect=(0, 0, width, height), takeover=True, rotation=angle)
                        actual = M.for_target(target, dict(mirror_viewports=records))
                        self.assertEqual(actual.viewport[2:], expected_fit or
                                         M.for_target(target, {}).viewport[2:])

    def test_invalid_rows_do_not_poison_valid_neighbors(self):
        valid = [1704, 1136, 1, 1, .002, 0]
        damaged = {"0": [None, [1704, 1136, 1, 1, 0, []], valid, list(valid),
                         [True, 900, 1, 1, 0, 0], [800, 700, 1, 1, 0, .002]]}
        self.assertEqual(A.clean(damaged), {"0": [valid, [800, 700, 1, 1, 0, .002]]})
        self.assertEqual(V.clean(damaged), {})
        self.assertFalse(V.clean({"0": [[True, 600, .9, 1], [1000, 600, 1., float('nan')]]}))
        with self.assertRaises(ValueError):
            A.store({}, A.Surface(1, False, 1704, 1136), A.IDENTITY)
        with self.assertRaises(ValueError):
            V.store({}, V.Mirror(1, 2, 0, 0, 0), (.8, .7))


if __name__ == '__main__':
    unittest.main()
