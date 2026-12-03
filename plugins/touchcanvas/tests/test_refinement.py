import tempfile
import unittest
from pathlib import Path

from touchcanvas_plugin.model import Library, Sample, Stroke


class RefinementTest(unittest.TestCase):
    def test_original_library_without_optional_style_or_time_is_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'library.json'
            path.write_text('''{"version":1,"active_note":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
               "notes":[{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","title":"Legacy","page_index":0,
               "pages":[{"id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","paper":"dots","size":"letter",
               "view":[1,0,0],"strokes":[{"tool":"pencil","color":"#111111","width":4,
               "points":[[10,20,0.6,0.4,0.2]]}]}]}],"trash":[]}''', encoding='utf-8')
            loaded = Library(directory)
            self.assertEqual(loaded.note.modified, 0)
            self.assertEqual(loaded.page.dimensions, (612, 792))
            self.assertEqual(loaded.page.strokes[0].opacity, 1)
            self.assertEqual(loaded.page.strokes[0].points[0].tx, .4)

    def test_free_dimensions_and_opacity_survive_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            lib = Library(directory)
            self.assertTrue(lib.set_size('free', (1152, 552)))
            lib.add_stroke(Stroke('fountain', '#111111', 4, [Sample(950, 350, .6, .2, .1)], opacity=.56))
            lib.grow_free_page(720, 400)
            lib.save()
            page = Library(directory).page
            self.assertEqual(page.dimensions, (1152, 552))
            self.assertEqual(page.strokes[0].opacity, .56)
            self.assertEqual(page.strokes[0].points[0], Sample(950, 350, .6, .2, .1))

    def test_mutating_other_notes_does_not_change_modified_time(self):
        with tempfile.TemporaryDirectory() as directory:
            lib = Library(directory)
            first = lib.note
            original = first.modified
            lib.create('Second')
            lib.rename('Edited')
            lib.select(first.id)
            lib.set_view(1.1, 0, 1)
            lib.save()
            self.assertEqual(Library(directory).note.modified, original)

    def test_free_page_expands_without_cropping_existing_content(self):
        with tempfile.TemporaryDirectory() as directory:
            lib = Library(directory)
            lib.add_stroke(Stroke('fountain', '#111111', 4, [Sample(300, 795)]))
            lib.set_size('free', (1080, 400))
            self.assertGreaterEqual(lib.page.dimensions[1], 797)
            lib.grow_free_page(1300, 580)
            self.assertEqual(lib.page.dimensions[0], 1300)
            self.assertEqual(lib.duplicate_page().dimensions, lib.page.dimensions)
