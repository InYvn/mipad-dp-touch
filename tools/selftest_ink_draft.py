"""Editable ink on both independent preview packages. No file chooser is displayed."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from preview_test_support import plugin


def setUpModule():
    global ink,stage,D,I,T
    root = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(root.cleanup)
    ink = plugin("touchink",root.name)
    stage = plugin("touchstage",root.name)
    D,I,T = ink.T.Draft,ink.I,ink.T


def fixture(header,stroke):
    payload = D._line(header)+D._line(stroke)
    return payload + D._line(["end",1,hashlib.sha256(payload).hexdigest()])


def mark(board,tool="pen",offset=0,*,api=None):
    api = api or I
    pen = api.Pen()
    pen.select(tool)
    board.begin(pen,(830,600),(175.5,143+offset),.15,0)
    board.move((550,144+offset),.9,.1)
    board.end()


class Draft(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name)/"notes.mdpink"
        self.surface = D.overlay((830,600))
        self.board = I.Board()
        mark(self.board)
        self.blob = D.encode(self.surface,[self.board])
        self.file.write_bytes(self.blob)

    def test_reopen_at_other_resolution_edit_undo_and_no_pointer(self):
        b = self.board
        mark(b,"marker",130)
        mark(b,"ellipse",200)
        mark(b,"laser",120)
        self.assertTrue(b.trace)
        pen = I.Pen()
        b.begin(pen,(830,600),(140,300),.4,1.)
        self.assertIsNotNone(b.draft)
        data = D.encode(self.surface,[b])
        self.file.write_bytes(data)
        self.assertNotIn(b"laser",data)
        new = D.load(self.file,D.overlay((1660,1200)))[0]
        self.assertEqual(len(new.strokes),3)
        self.assertFalse(new.past or new.draft or new.trace)
        for a,z in zip(b.strokes,new.strokes):
            self.assertEqual((a.tool,a.weight,a.color),(z.tool,z.weight,z.color))
            for p,q in zip(a.points,z.points):
                for x,y in zip(p,q):
                    self.assertAlmostEqual(x,y,delta=.000001)
        self.assertEqual(D.encode(self.surface,[new]),data)
        before = new.strokes
        pen.select("erase")
        new.begin(pen,(1660,1200),(461,286),None,1)
        new.end()
        self.assertEqual(new.strokes,before[1:])
        new.edit("undo")
        self.assertEqual(new.strokes,before)
        new.edit("redo")
        self.assertEqual(new.strokes,before[1:])

    def test_paper_and_screen_do_not_cross_and_original_pdf_is_required(self):
        deck = stage.D.Deck()
        F = stage.T.Draft
        for idx in (0,2):
            mark(deck.boards[idx],"marker",100*idx,api=stage.I)
        payload = F.encode(deck.surface,deck.boards)
        self.assertNotIn(deck.title.encode("utf-8"),payload)
        self.assertNotIn(b"%PDF-",payload)
        self.assertNotIn(str(deck.path).encode("utf-8"),payload)
        with self.assertRaises(ValueError):
            D.load(self.file,D.overlay((600,830)))
        with self.assertRaises(ValueError):
            F.load(self.file,deck.surface)
        self.file.write_bytes(payload)
        for wrong in (self.surface,F.document(b"another",3),F.document(deck.data,2)):
            with self.assertRaises(ValueError):
                F.load(self.file,wrong)
        restored = F.load(self.file,deck.surface)
        self.assertEqual([len(b.strokes) for b in restored],[1,0,1])
        self.assertEqual(F.encode(deck.surface,restored),payload)

    def test_reject_truncation_corruption_and_oversize(self):
        for data in (b"",self.blob[:16],self.blob[:-1],self.blob+b"x",
                     self.blob.replace(b"pen",b"box"),self.blob.splitlines(keepends=True)[0],
                     b"\xff\n",b"["*5000+b"\n"):
            self.file.write_bytes(data)
            with self.assertRaises(ValueError):
                D.load(self.file,self.surface)
        self.file.write_bytes(self.blob)
        with patch.object(D,"MAX_BYTES",32):
            with self.assertRaises(ValueError):
                D.load(self.file,self.surface)
        with self.assertRaises(ValueError):
            D.encode(self.surface,[I.Board()])

    def test_invalid_samples_and_transient_tools_even_with_new_checksum(self):
        header,stroke,_ = map(json.loads,self.blob.splitlines())
        for i,value in [(0,-1),(0,True),(0,1),(1,"laser"),(1,["pen"]),(1,"erase"),
                        (2,-1),(2,0x1000000),(3,0),(3,9),(4,[]),(4,[[1,2,3,4]]),
                        (4,[[True,0,0]]),(4,[[1,1,-1]]),(4,[[1,1,1000001]])]:
            row = stroke[:]
            row[i] = value
            self.file.write_bytes(fixture(header,row))
            with self.assertRaises(ValueError):
                D.load(self.file,self.surface)
        self.file.write_bytes(self.blob)
        with patch.object(D,"MAX_POINTS",1):
            with self.assertRaises(ValueError):
                D.load(self.file,self.surface)

    def test_modal_cancel_and_import_only_after_confirmation(self):
        b = I.Board()
        mark(b,"box",100)
        old = b.strokes
        with patch.object(T.A,"NSOpenPanel") as panels, patch.object(T.C,"alert") as alert:
            panel = panels.openPanel.return_value
            panel.URL.return_value.path.return_value=str(self.file)
            panel.URL.return_value.isFileURL.return_value=True
            panel.runModal.return_value=T.A.NSModalResponseOK
            alert.side_effect = [1,0]
            self.assertIsNone(T.draft_file(self.surface,[b]))
            self.assertEqual(b.strokes,old)
            alert.side_effect = [1,1]
            result = T.draft_file(self.surface,[b])
            self.assertEqual(result[0].strokes[0].tool,"pen")
            self.assertEqual(b.strokes,old)
            self.assertNotEqual(result[0],b)
            alert.side_effect = [2]
            self.assertIsNone(T.draft_file(self.surface,[b]))
            self.assertEqual(b.strokes,old)
            self.assertEqual(panel.runModal.call_count,2)

    def test_draft_explicit_path_only_and_protect_input(self):
        boards = [self.board]
        protect = Mock(side_effect=ValueError("source"))
        with patch.object(T.Paint,"save_location",return_value=str(self.file)):
            with self.assertRaises(ValueError):
                T.draft_file(self.surface,boards,save_only=True,protect=protect)
            self.assertEqual(self.file.read_bytes(),self.blob)
            mark(self.board,"arrow")
            self.assertIs(T.draft_file(self.surface,boards,save_only=True),boards)
            self.assertEqual(len(D.load(self.file,self.surface)[0].strokes),2)
        target = self.file.with_suffix(".pdf")
        with patch.object(T.Paint,"save_location",return_value=str(target)):
            with self.assertRaises(ValueError):
                T.draft_file(self.surface,boards,save_only=True)
            self.assertFalse(target.exists())

    def test_at_screen_capacity(self):
        b = I.Board()
        samples = ((.25,.35,.65),)*6000
        b.strokes = tuple(I.Stroke("pen",0xFF0022,.005,samples) for _ in range(10))
        self.file.write_bytes(D.encode(self.surface,[b]))
        restored = D.load(self.file,self.surface)[0]
        self.assertEqual(sum(len(s.points) for s in restored.strokes),I.POINT_LIMIT)


if __name__ == "__main__":
    unittest.main()
