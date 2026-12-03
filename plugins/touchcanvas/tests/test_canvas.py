"""Offscreen AppKit and Quartz tests; never post events or touch a user library."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

if sys.platform != 'darwin':
    raise unittest.SkipTest('TouchCanvas requires AppKit and Quartz')

import AppKit as A
import Quartz as Q


def point(x, y, pressure=1, tx=0, ty=0):
    return SimpleNamespace(x=x, y=y, pressure=pressure, tx=tx, ty=ty)


def line(tool, color, width, *points):
    return SimpleNamespace(tool=tool, color=color, width=width, points=points)


class ExportTest(unittest.TestCase):
    def test_png_transparency_orientation_and_highlighter_union(self):
        from touchcanvas_plugin.render import export_note

        yellow = line('highlighter', '#FFFF00', 20, point(30, 40), point(120, 40),
                      point(120, 90), point(60, 90), point(60, 25))
        black = line('ballpoint', '#000000', 10, point(40, 120))
        note = SimpleNamespace(pages=[SimpleNamespace(size='letter', paper='ruled',
                                                       strokes=[yellow, black])])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ink.png'
            export_note(note, path, 'png', include_paper=False, scale=1)
            bitmap = A.NSBitmapImageRep.imageRepWithData_(A.NSData.dataWithContentsOfFile_(str(path)))
            self.assertEqual((bitmap.pixelsWide(), bitmap.pixelsHigh()), (612, 792))
            self.assertEqual(bitmap.colorAtX_y_(10, 10).alphaComponent(), 0)
            solid = bitmap.colorAtX_y_(40, 120)
            self.assertEqual(solid.alphaComponent(), 1)
            self.assertLess(solid.redComponent(), .05)
            alpha = bitmap.colorAtX_y_(85, 40).alphaComponent()
            self.assertGreater(alpha, .15)
            self.assertLess(alpha, .65)
            self.assertAlmostEqual(bitmap.colorAtX_y_(60, 40).alphaComponent(), alpha, delta=.015)

    def test_pdf_mixed_page_sizes_and_optional_single_page(self):
        from touchcanvas_plugin.render import export_note

        mark = line('ballpoint', '#000000', 12, point(30, 40), point(120, 40))
        note = SimpleNamespace(pages=[SimpleNamespace(size='a4', paper='blank', strokes=[]),
                                      SimpleNamespace(size='letter', paper='dots', strokes=[mark])])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'note.pdf'
            export_note(note, path, 'pdf')
            document = Q.CGPDFDocumentCreateWithURL(A.NSURL.fileURLWithPath_(str(path)))
            self.assertEqual(Q.CGPDFDocumentGetNumberOfPages(document), 2)
            first = Q.CGPDFDocumentGetPage(document, 1)
            second = Q.CGPDFDocumentGetPage(document, 2)
            self.assertAlmostEqual(Q.CGPDFPageGetBoxRect(first, Q.kCGPDFMediaBox).size.height,
                                   841.89, places=2)
            self.assertEqual(tuple(Q.CGPDFPageGetBoxRect(second, Q.kCGPDFMediaBox).size), (612, 792))
            path = path.with_name('selected.pdf')
            export_note(note, path, 'pdf', page_index=1)
            selected = Q.CGPDFDocumentCreateWithURL(A.NSURL.fileURLWithPath_(str(path)))
            self.assertEqual(Q.CGPDFDocumentGetNumberOfPages(selected), 1)
            page = Q.CGPDFDocumentGetPage(selected, 1)
            self.assertEqual(tuple(Q.CGPDFPageGetBoxRect(page, Q.kCGPDFMediaBox).size), (612, 792))

    def test_fountain_and_ballpoint_pressure_and_pencil_tilt_change_width(self):
        from touchcanvas_plugin.render import export_note

        strokes = [line(tool, '#000000', 20, point(50, a, .1), point(100, a, .1),
                        point(130, b), point(180, b))
                   for tool, a, b in [('fountain', 40, 80), ('ballpoint', 120, 160)]]
        strokes += [line('pencil', '#000000', 20, point(50, 200), point(100, 200)),
                    line('pencil', '#000000', 20, point(50, 240, tx=.8), point(100, 240, tx=.8))]
        note = SimpleNamespace(pages=[SimpleNamespace(size='letter', paper='blank', strokes=strokes)])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'brushes.png'
            export_note(note, path, 'png', include_paper=False, scale=1)
            bitmap = A.NSBitmapImageRep.imageRepWithData_(A.NSData.dataWithContentsOfFile_(str(path)))
            for a, b in [(40, 80), (120, 160)]:
                self.assertEqual(bitmap.colorAtX_y_(75, a + 8).alphaComponent(), 0)
                self.assertGreater(bitmap.colorAtX_y_(155, b + 8).alphaComponent(), .9)
            self.assertGreater(bitmap.colorAtX_y_(75, 240 + 10).alphaComponent(), .2)
            self.assertEqual(bitmap.colorAtX_y_(75, 200 + 10).alphaComponent(), 0)
            self.assertGreater(bitmap.colorAtX_y_(75, 200).alphaComponent(),
                               bitmap.colorAtX_y_(75, 240).alphaComponent())
