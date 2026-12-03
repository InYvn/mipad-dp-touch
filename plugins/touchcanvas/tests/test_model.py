"""TouchCanvas model tests; all filesystem writes use temporary libraries."""

import tempfile
import unittest
from pathlib import Path

from touchcanvas_plugin.model import smooth_samples, BRUSHES, PAPERS, SIZES, Library, Sample, Stroke


class LibraryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.library = Library(self.root)

    def test_first_save_round_trips_pages_ink_and_selection(self):
        lib = self.library
        self.assertEqual(len(lib.notes), 1)
        self.assertIs(lib.note.pages[0], lib.page)
        self.assertEqual(lib.page_index, 0)
        self.assertEqual(PAPERS, ('blank', 'ruled', 'grid', 'dots'))
        self.assertEqual(BRUSHES, ('fountain', 'ballpoint', 'highlighter', 'pencil', 'eraser'))
        self.assertLess(SIZES['a4'][0], SIZES['a4'][1])
        self.assertEqual(SIZES['letter'], (612, 792))

        original = lib.note.id
        note = lib.create('笔记 🖊')
        first_page = lib.page.id
        lib.set_paper('dots')
        lib.set_size('letter')
        lib.set_view(1.5, -23, 15)
        stroke = Stroke('fountain', '#1122AA', 2.5, [Sample(10, 15, 0.4, -0.3, 0.5), Sample(11, 18)])
        lib.add_stroke(stroke)
        last = lib.add_page().id
        lib.set_paper('grid')
        lib.set_view(2, 18, -32)
        self.assertEqual(list(self.root.iterdir()), [])  # Edits don't autosave.
        lib.save()

        saved = Library(self.root)
        self.assertEqual([n.id for n in saved.notes], [original, note.id])
        self.assertEqual(saved.note.title, '笔记 🖊')
        self.assertEqual(saved.page.id, last)
        self.assertEqual(saved.page.paper, 'grid')
        self.assertEqual(saved.page_index, 1)
        self.assertEqual(saved.view, (2, 18, -32))
        self.assertEqual(saved.page.strokes, [])
        saved.select_page(0)
        self.assertEqual(saved.page.id, first_page)
        self.assertEqual((saved.page.paper, saved.page.size), ('dots', 'letter'))
        self.assertEqual(saved.view, (1.5, -23, 15))
        self.assertEqual(saved.page.strokes, [stroke])

    def test_duplicate_note_copies_content_but_not_page_identity_or_mutations(self):
        lib = self.library
        source = lib.rename('  Research  ')
        self.assertTrue(source)
        source = lib.note
        ink = Stroke('ballpoint', '#0077BB', 2, [Sample(12, 13)])
        lib.add_stroke(ink)
        lib.add_page()
        lib.set_view(2, 12, -12)

        copy = lib.duplicate()
        self.assertNotEqual(copy.id, source.id)
        self.assertEqual(copy.title, 'Research Copy')
        self.assertEqual(lib.page_index, 1)
        self.assertEqual(lib.view, (2, 12, -12))
        self.assertTrue(all(a.id != b.id for a, b in zip(source.pages, copy.pages)))
        self.assertEqual(lib.select_page(0).strokes, [ink])
        lib.add_stroke(Stroke('pencil', '#000000', 1, [Sample(1, 2)]))
        self.assertIs(lib.select(source.id), source)
        self.assertEqual(lib.page_index, 1)
        self.assertEqual(lib.select_page(0).strokes, [ink])
        with self.assertRaises(KeyError):
            lib.select('missing')
        self.assertIs(lib.note, source)

    def test_duplicate_page_is_inserted_after_current_and_deletion_keeps_valid_selection(self):
        lib = self.library
        first = lib.page
        lib.set_paper('ruled')
        lib.set_size('letter')
        lib.set_view(2, 30, 40)
        ink = Stroke('pencil', '#FF8000', 2, [Sample(7, 19)])
        lib.add_stroke(ink)
        second = lib.add_page()
        self.assertEqual((second.paper, second.size, second.view), ('ruled', 'letter', (1, 0, 0)))
        self.assertEqual(second.strokes, [])
        lib.select_page(0)

        copy = lib.duplicate_page()
        self.assertEqual([p.id for p in lib.note.pages], [first.id, copy.id, second.id])
        self.assertEqual(len({p.id for p in lib.note.pages}), 3)
        self.assertEqual((copy.paper, copy.size, lib.view), ('ruled', 'letter', (2, 30, 40)))
        self.assertEqual(copy.strokes, [ink])
        self.assertIsNot(copy.strokes, first.strokes)
        for invalid in (-1, 3, True):
            with self.subTest(index=invalid), self.assertRaises(IndexError):
                lib.select_page(invalid)
        self.assertIs(lib.page, copy)
        self.assertTrue(lib.delete_page())
        self.assertIs(lib.page, second)
        self.assertTrue(lib.delete_page())
        self.assertIs(lib.page, first)
        self.assertFalse(lib.delete_page())

    def test_delete_and_restore_persist_lifo_trash_and_never_leave_no_active_note(self):
        lib = self.library
        first = lib.note.id
        deleted = lib.create('Keep my ink')
        lib.add_page()
        lib.set_view(3, 40, 50)
        ink = Stroke('highlighter', '#FEDCBA', 8, [Sample(20, 19, 0)])
        lib.add_stroke(ink)
        self.assertTrue(lib.delete())
        self.assertEqual(lib.note.id, first)
        self.assertTrue(lib.delete())
        replacement = lib.note.id
        self.assertNotIn(replacement, (first, deleted.id))
        self.assertEqual([n.id for n in lib.notes], [replacement])
        lib.save()

        lib = Library(self.root)
        self.assertEqual([n.id for n in lib.notes], [replacement])
        self.assertEqual(lib.restore_last_deleted().id, first)
        restored = lib.restore_last_deleted()
        self.assertEqual(restored.id, deleted.id)
        self.assertEqual([n.id for n in lib.notes], [first, deleted.id, replacement])
        self.assertEqual(lib.page_index, 1)
        self.assertEqual(lib.view, (3, 40, 50))
        self.assertEqual(lib.page.strokes, [ink])
        self.assertIsNone(lib.restore_last_deleted())

    def test_history_is_page_local_and_new_edits_branch_after_undo(self):
        lib = self.library
        ink = Stroke('pencil', '#112233', 1, [Sample(8, 9)])
        replacement = Stroke('ballpoint', '#00FF00', 3, [Sample(1, 1)])
        self.assertFalse(lib.can_undo)
        self.assertFalse(lib.undo())
        lib.add_stroke(ink)
        self.assertTrue(lib.can_undo)
        lib.add_page()
        self.assertFalse(lib.can_undo)
        lib.add_stroke(replacement)
        lib.select_page(0)
        self.assertTrue(lib.undo())
        self.assertEqual(lib.page.strokes, [])
        self.assertTrue(lib.can_redo)
        self.assertTrue(lib.redo())
        self.assertEqual(lib.page.strokes, [ink])
        lib.undo()
        lib.set_view(2, 0, 0)  # Navigation is not an ink edit.
        self.assertTrue(lib.can_redo)
        lib.add_stroke(replacement)
        self.assertFalse(lib.can_redo)
        self.assertFalse(lib.redo())
        lib.select_page(1)
        self.assertTrue(lib.can_undo)
        self.assertEqual(lib.page.strokes, [replacement])
        lib.save()
        reopened = Library(self.root)
        self.assertFalse(reopened.can_undo)
        self.assertFalse(reopened.can_redo)
        self.assertEqual(reopened.page.strokes, [replacement])

    def test_erase_gesture_hits_crossings_and_dots_as_one_ordered_edit(self):
        lib = self.library
        crossing = Stroke('fountain', '#FFFFFF', 1, [Sample(5, 5), Sample(5, 25)])
        miss = Stroke('pencil', '#222222', 1, [Sample(7, 5), Sample(7, 9)])
        dot = Stroke('ballpoint', '#445566', 2, [Sample(8, 17)])
        for stroke in (crossing, miss, dot):
            lib.add_stroke(stroke)

        # The eraser endpoints miss the ink; its segment hits the stroke
        # between samples and meets the edge of the dot's brush footprint.
        path = [Sample(0, 15), Sample(20, 15)]
        self.assertTrue(lib.erase_hits(path, 1))
        self.assertEqual(lib.page.strokes, [miss])
        self.assertTrue(lib.undo())
        self.assertEqual(lib.page.strokes, [crossing, miss, dot])
        self.assertFalse(lib.erase_hits([], 1))
        self.assertFalse(lib.erase_hits([(60, 60)], 1))
        self.assertTrue(lib.can_redo)
        self.assertTrue(lib.redo())
        self.assertEqual(lib.page.strokes, [miss])
        self.assertTrue(lib.erase_hits([(7, 7)], 1))
        self.assertEqual(lib.page.strokes, [])

    def test_history_has_a_limit_without_dropping_older_ink(self):
        lib = self.library
        for x in range(70):
            lib.add_stroke(Stroke('pencil', '#000000', 1, [Sample(x, 1)]))
        for _ in range(50):
            self.assertTrue(lib.undo())
        self.assertFalse(lib.undo())
        self.assertEqual([s.points[0].x for s in lib.page.strokes], list(range(20)))

    def test_a_dragged_eraser_is_one_undoable_edit(self):
        lib = self.library
        strokes = [Stroke('ballpoint', '#000000', 1, [Sample(x, 10)]) for x in (5, 15, 25)]
        for stroke in strokes:
            lib.add_stroke(stroke)
        before = lib.begin_erase()
        # The view erases as the finger moves; history is recorded once, at the end.
        self.assertTrue(lib.erase_hits([(0, 10), (10, 10)], 1, record=False))
        self.assertTrue(lib.erase_hits([(10, 10), (20, 10)], 1, record=False))
        self.assertEqual(len(lib.page.strokes), 1)
        self.assertTrue(lib.end_erase(before))
        self.assertEqual(len(lib.page.strokes), 1)
        self.assertTrue(lib.undo())
        self.assertEqual(lib.page.strokes, strokes)   # Original order restored.
        self.assertTrue(lib.redo())
        self.assertEqual(lib.page.strokes, [strokes[2]])
        empty = lib.begin_erase()
        self.assertFalse(lib.erase_hits([(90, 90)], 1, record=False))
        self.assertFalse(lib.end_erase(empty))


class SmoothTest(unittest.TestCase):
    def line(self, points):
        return [Sample(x, y, 1.0, 0.0, 0.0) for x, y in points]

    def test_a_straight_line_stays_straight_and_keeps_its_ends(self):
        samples = self.line([(0, 0), (40, 0)])
        out = smooth_samples(samples)
        self.assertEqual((out[0].x, out[0].y), (0, 0))
        self.assertEqual((out[-1].x, out[-1].y), (40, 0))
        self.assertTrue(all(abs(p.y) < 1e-6 for p in out))

    def test_a_staircase_gets_its_corners_cut(self):
        samples = self.line([(0, 0), (10, 0), (10, 10), (20, 10), (20, 20), (30, 20)])
        out = smooth_samples(samples)
        self.assertGreater(len(out), 2)
        corner = [p for p in out if 8 < p.x < 12 and 8 < p.y < 12]
        self.assertEqual(corner, [])          # the right angle is gone
        self.assertTrue(all(0 <= p.x <= 30 for p in out))

    def test_short_strokes_are_left_alone(self):
        samples = self.line([(1, 2), (3, 4)])
        self.assertEqual([(p.x, p.y) for p in smooth_samples(samples)], [(1, 2), (3, 4)])

    def test_pressure_is_interpolated(self):
        samples = [Sample(0, 0, 0.1, 0, 0), Sample(10, 0, 0.9, 0, 0), Sample(20, 0, 0.5, 0, 0)]
        out = smooth_samples(samples)
        self.assertTrue(all(0.05 <= p.pressure <= 1.0 for p in out))
