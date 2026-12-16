"""Split negotiation on synthetic windows. Never touches a running application."""
import random
import tempfile
import unittest

import selftest_touchport as base
from preview_test_support import LAYOUT, plugin


def setUpModule():
    global L
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    L = base.L = plugin("touchport", temp.name).L


SCREENS = dict(LAYOUT, primary=20, screens=[
    dict(LAYOUT["screens"][0], work=(1704, 30, 2560, 1410)),
    dict(LAYOUT["screens"][1], work=(0, 30, 1704, 1033)),
])


class Bounded(base.Window):
    def __init__(self, pid, rect, minimum, *, minimized=False):
        super().__init__(rect, pid=pid, minimized=minimized)
        self.minimum = minimum
        self.ignore_moves = 0
        self.accept = True

    def write(self, attr, value):
        super().write(attr, value)
        if attr == "size":
            size = tuple(max(x, floor) for x, floor in zip(value, self.minimum))
            self.pending = self.rect[:2] + size
        elif attr == "position" and self.ignore_moves:
            self.ignore_moves -= 1
            self.pending = None
        return self.accept


class SplitTests(unittest.TestCase):
    def setup_pair(self, first, second, *, mode="columns", minimized=False, frames=None):
        a, b = frames or L.pair_placement(SCREENS, "tablet", mode)
        self.a = Bounded(1, a, first)
        self.b = Bounded(2, b, second, minimized=minimized)
        self.before = self.snapshot()

    def snapshot(self):
        return (self.a.rect, self.a.mini), (self.b.rect, self.b.mini)

    def place(self, mode="rows", target="tablet"):
        return L.Pair.begin(self.a, self.b, SCREENS, target, mode)

    def drain(self, job, hook=None):
        for n in range(120):
            count = len(self.a.writes) + len(self.b.writes)
            job.step(SCREENS, n*.1)
            self.assertLessEqual(len(self.a.writes) + len(self.b.writes) - count, 1)
            if hook:
                hook(job)
            self.a.commit()
            self.b.commit()
            if job.done:
                return job
        self.fail("split did not settle")

    def undo(self, job):
        self.assertTrue(job.ok, job.message)
        ids = [r.window.app.pid for r in job.record.records]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(self.drain(L.Group.restore(job.record, SCREENS)).ok)
        self.assertEqual(self.snapshot(), self.before)

    def test_620_point_window_on_either_side_and_minimized(self):
        for first in (True, False):
            for mini in (True, False):
                high, low = (620, 405) if first else (405, 620)
                self.setup_pair((600, high), (600, low), minimized=mini)
                job = self.drain(self.place())
                self.assertEqual(self.a.rect, (0, 30, 1704, high))
                self.assertEqual(self.b.rect, (0, 38+high, 1704, low))
                self.assertIn("高度", job.message)
                self.undo(job)

    def test_already_at_minimum_and_second_click(self):
        self.setup_pair((600, 620), (600, 380),
                        frames=((0, 30, 848, 620), (856, 30, 848, 1032)))
        job = self.drain(self.place())
        self.assertTrue(job.ok)
        placed = self.snapshot()
        again = self.drain(self.place())
        self.assertIsNone(again.record)
        self.assertEqual(placed, self.snapshot())
        self.undo(job)

    def test_reduce_gap_before_declaring_insufficient_height(self):
        for low in (408, 412, 413):
            self.setup_pair((500, 620), (600, low))
            job = self.drain(self.place())
            self.assertEqual(self.a.rect, (0, 30, 1704, 620))
            self.assertEqual(self.b.rect, (0, 1063-low, 1704, low))
            self.assertGreaterEqual(self.b.rect[1], 650)
            self.undo(job)

    def test_too_tall_rolls_back_in_both_orders_including_minimized(self):
        for h1, h2 in ((620, 414), (414, 620), (620, 620), (550, 500)):
            for mini in (True, False):
                self.setup_pair((580, h1), (600, h2), minimized=mini)
                job = self.drain(self.place())
                self.assertFalse(job.ok)
                self.assertIsNone(job.record)
                self.assertIn("高度不足", job.message)
                self.assertEqual(self.snapshot(), self.before)

    def test_same_minimums_still_split_exactly_on_monitor(self):
        self.setup_pair((600, 620), (600, 620))
        job = self.drain(self.place(target="mac"))
        self.assertEqual((self.a.rect, self.b.rect),
                         ((1704, 30, 2560, 701), (1704, 739, 2560, 701)))
        self.undo(job)

    def test_minimum_width_and_lead(self):
        for mode in ("columns", "lead"):
            self.setup_pair((560, 300), (920, 310), mode="rows")
            job = self.drain(self.place(mode))
            self.assertEqual((self.a.rect, self.b.rect),
                             ((0, 30, 776, 1033), (784, 30, 920, 1033)))
            self.undo(job)
        self.setup_pair((960, 300), (920, 310), mode="rows")
        job = self.drain(self.place("columns"))
        self.assertFalse(job.ok)
        self.assertIn("宽度不足", job.message)
        self.assertEqual(self.snapshot(), self.before)

    def test_late_snap_back_including_initially_unchanged_side(self):
        target = L.pair_placement(SCREENS, "tablet", "columns")
        for first in (True, False):
            self.setup_pair((500, 300), (500, 300),
                            frames=(target[0], (0, 30, 848, 650)))
            changed = self.a if first else self.b
            manual = (0, 80, 810, 760)
            def snap(job):
                if job.settling is not None:
                    changed.rect = manual
            job = self.drain(self.place("columns"), snap)
            self.assertFalse(job.ok)
            self.assertIsNone(job.record)
            self.assertEqual(changed.rect, manual)
            if first:
                self.assertEqual(self.b.rect, self.before[1][0])

    def test_retry_once_only_if_position_was_accepted_and_never_changed(self):
        for accepted, missed in ((True, 1), (True, 2), (False, 1)):
            self.setup_pair((620, 300), (630, 300),
                            frames=((0, 30, 848, 1033), (0, 30, 848, 780)))
            self.b.ignore_moves, self.b.accept = missed, accepted
            job = self.drain(self.place("columns"))
            self.assertEqual(len([a for a, _ in self.b.writes if a == "position"]),
                             2 if accepted else 1)
            self.assertEqual(job.ok, accepted and missed == 1)
            if job.ok:
                self.assertEqual(self.b.rect, (856, 30, 848, 1033))
                self.undo(job)
            else:
                self.assertEqual(self.snapshot(), self.before)

    def test_drag_or_unplug_during_negotiation_keeps_user_changes(self):
        for unplug in (True, False):
            self.setup_pair((600, 620), (620, 300))
            job = self.place()
            job.step(SCREENS, 0)
            self.a.commit()
            self.a.rect = manual = (110, 70, 848, 630)
            job.step(None if unplug else SCREENS, .1)
            self.drain(job)
            self.assertFalse(job.ok)
            self.assertEqual(self.a.rect, manual)
            self.assertEqual(len(self.a.writes), 1)
            self.assertFalse(self.b.writes)

    def test_random_split_bounds_on_offset_displays(self):
        rng = random.Random(2701)
        for axis, floor in ((2, 280), (3, 180)):
            for _ in range(600):
                extent = rng.randint(floor*3+8, 3400)
                work = (-2100, -310, extent, extent)
                bounds = tuple(rng.randint(floor, extent-floor) for _ in range(2))
                goal = L.split(work, vertical=axis==3, lead=bool(rng.randrange(2)))
                if sum(bounds) > extent:
                    with self.assertRaises(L.Refused):
                        L.fitted_split(goal, axis, bounds)
                    continue
                a, b = L.fitted_split(goal, axis, bounds)
                self.assertGreaterEqual(a[axis], bounds[0])
                self.assertGreaterEqual(b[axis], bounds[1])
                gap = b[axis-2] - a[axis-2] - a[axis]
                self.assertEqual(gap, min(8, extent-sum(bounds)))
                self.assertEqual(a[axis-2], work[axis-2])
                self.assertEqual(b[axis-2]+b[axis], work[axis-2]+extent)


if __name__ == "__main__":
    unittest.main()
