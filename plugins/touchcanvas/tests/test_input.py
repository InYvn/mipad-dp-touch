"""Input policy tests; no window, no hardware."""

import unittest

from touchcanvas_plugin.input import PointerArbiter


class ArbiterTest(unittest.TestCase):
    def setUp(self):
        self.a = PointerArbiter()
        self.a.finger_ink = True      # drawing with a finger is opt-in now

    def test_mode_decides_who_may_ink(self):
        pen, mouse, finger = ('stylus', 'mouse', 'finger')
        self.assertTrue(self.a.can_start_ink('pen', pen))
        self.assertFalse(self.a.can_start_ink('pen', mouse))
        self.assertFalse(self.a.can_start_ink('pen', finger))
        self.assertTrue(self.a.can_start_ink('mouse', mouse))
        self.assertFalse(self.a.can_start_ink('mouse', pen))
        self.assertTrue(self.a.can_start_ink('finger', finger))
        self.assertFalse(self.a.can_start_ink('finger', pen))
        # Navigation stays available in every mode.
        for mode in ('pen', 'finger', 'mouse'):
            for source in (pen, mouse, finger):
                self.assertTrue(self.a.can_navigate(mode, source))

    def test_single_contact_inks_only_in_finger_mode_and_two_cancel_it(self):
        self.assertEqual(self.a.touch(((1, 10, 10),), 'finger'), [('ink', (10, 10))])
        self.assertTrue(self.a.finger_stroke)
        self.assertEqual(self.a.touch(((1, 12, 10), (2, 40, 40)), 'finger'), [('cancel',)])
        self.assertFalse(self.a.finger_stroke)
        self.assertTrue(self.a.panning)

    def test_lifting_one_finger_never_leaves_a_ghost_stroke(self):
        self.a.touch(((1, 10, 10), (2, 40, 40)), 'finger')
        self.assertEqual(self.a.touch(((1, 10, 10),), 'finger'), [])
        self.assertFalse(self.a.finger_stroke)
        self.assertEqual(self.a.touch((), 'finger'), [])
        # A fresh single contact may ink again.
        self.assertEqual(self.a.touch(((3, 5, 5),), 'finger'), [('ink', (5, 5))])

    def test_ink_is_not_started_while_navigating_or_outside_finger_mode(self):
        self.assertEqual(self.a.touch(((1, 10, 10),), 'pen'), [])
        self.assertFalse(self.a.finger_stroke)
        self.a.reset()
        self.a.panning = True
        self.assertEqual(self.a.touch(((1, 10, 10),), 'finger'), [])

    def test_without_finger_ink_a_single_contact_pans(self):
        arbiter = PointerArbiter()
        self.assertFalse(arbiter.can_start_ink('finger', 'finger'))
        self.assertEqual(arbiter.touch(((1, 10, 10),), 'finger'), [('pan', (10, 10))])
        self.assertEqual(arbiter.touch(((1, 30, 10),), 'finger'), [('pan', (30, 10))])

    def test_leaving_the_canvas_ends_an_open_stroke(self):
        self.a.touch(((1, 10, 10),), 'finger')
        self.assertEqual(self.a.touch((), 'finger'), [('end',)])
        self.assertFalse(self.a.finger_stroke)


if __name__ == '__main__':
    unittest.main()
