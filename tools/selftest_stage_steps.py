#!/usr/bin/env python3
"""Page geometry, editable lecture plans, snapshots and file limits."""
import hashlib
import json
from pathlib import Path
import random
import tempfile
import unittest

from preview_test_support import plugin
from selftest_touchstage import fixture,raster


def setUpModule():
    global M,S,D,N,A,B
    root = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(root.cleanup)
    M = plugin("touchstage",root.name)
    S,D,N = M.Steps,M.D,M.N
    A = S.Cover(10000,20000,30000,70000)
    B = S.Cover(50000,25000,90000,75000)


def drag(editor,a,b,paper=(0,0,1000,1000)):
    editor.pointer("begin",a,paper)
    editor.pointer("move",b,paper)
    editor.pointer("end",b,paper)


def forge(surface,rows):
    raw = json.dumps([*surface,rows]).encode("ascii")
    return S.PREFIX+hashlib.sha256(raw).hexdigest().encode("ascii")+b" "+raw+b"\n"


class Geometry(unittest.TestCase):
    def test_thousands_of_upright_crops(self):
        rng = random.Random(551813)
        editor = S.Editor()
        editor.active = True
        for _ in range(5000):
            page = S.Page()
            editor.bind(page)
            paper = (rng.uniform(-41,80),rng.uniform(-90,200),rng.uniform(130,2700),rng.uniform(130,2200))
            x,y,w,h = paper
            a,b = ((x+w*.1,y+h*.7),(x+w*.3,y+h*.2))
            drag(editor,a,b,paper)
            self.assertEqual(page.boxes,(A,))
            dx,dy = rng.randint(-500000,500000),rng.randint(-500000,500000)
            translated = A.shift(dx,dy)
            rx,ry,rw,rh = translated.rect(paper)
            self.assertAlmostEqual(rw,.2*w)
            self.assertAlmostEqual(rh,.5*h)
            self.assertTrue(x-1e-6<=rx and y-1e-6<=ry and rx+rw<=x+w+1e-6 and ry+rh<=y+h+1e-6)
            for xx,yy in (a,b):
                mapped = S._point(xx,yy,paper,False)
                self.assertIn(mapped[0],(A.left,A.right))
                self.assertIn(mapped[1],(A.bottom,A.top))

    def test_select_reorder_resize_move_and_partial_drag_cancel(self):
        e,p = S.Editor(),S.Page()
        e.active = True
        e.bind(p)
        drag(e,(-1,5),(999,999))
        drag(e,(10,20),(11,800))
        self.assertFalse(p.boxes)
        drag(e,(100,700),(300,200))
        drag(e,(900,250),(500,750))
        self.assertEqual(p.boxes,(A,B))
        drag(e,(100,100),(650,850))
        self.assertTrue(e.message)
        self.assertEqual(p.boxes,(A,B))
        drag(e,(600,400),(600,400))
        self.assertEqual(e.selected,1)
        e.command("stepEarlier")
        self.assertEqual(p.boxes,(B,A))
        e.command("stepLater")
        drag(e,(900,750),(980,835))
        self.assertEqual(p.boxes[1],S.Cover(50000,25000,98000,83500))
        e.command("stepUndo")
        self.assertEqual(p.boxes[1],B)
        drag(e,(600,400),(1300,400))
        self.assertEqual(p.boxes[1],B.shift(10000,0))
        e.command("stepDelete")
        self.assertEqual(p.boxes,(A,))
        e.command("stepUndo")
        e.command("stepClear")
        self.assertFalse(p.boxes)
        e.pointer("begin",(10,10),(0,0,920,510))
        e.pointer("end",(222,233),(0,0,960,510))
        self.assertFalse(p.boxes)
        e.pointer("begin",(10,10),(0,0,920,510))
        p.edit((B,))
        e.pointer("end",(222,233),(0,0,920,510))
        self.assertEqual(p.boxes,(B,))
        for v in (float("inf"),float("nan")):
            drag(e,(v,1),(88,100))
            drag(e,(10,10),(v,345))
            self.assertEqual(p.boxes,(B,))
        e.close()
        self.assertIsNone(e.page)
        self.assertFalse(e.active)

    def test_edit_resets_rehearsal_hold_is_immutable(self):
        d = D.Deck()
        p = d.steps.pages[0]
        p.edit((A,B))
        self.assertFalse(p.advance(-1))
        self.assertTrue(p.advance(1))
        snapshot = D.HeldPage(d)
        self.assertEqual(snapshot.pending,((2,B),))
        p.advance(1)
        self.assertFalse(p.advance(1))
        self.assertEqual(p.pending,())
        p.advance(-1)
        p.edit((B,A))
        self.assertEqual(p.pending,((1,B),(2,A)))
        self.assertEqual(snapshot.pending,((2,B),))
        p.undo()
        self.assertEqual(p.pending,((1,A),(2,B)))
        d.steps.remember()
        p.advance(1)
        self.assertFalse(d.steps.dirty)
        d.steps.rewind()
        self.assertEqual(p.shown,0)
        for i in range(80):
            p.edit((A,) if i%2 else (B,))
        self.assertEqual(len(p.history),24)
        self.assertTrue(d.steps.dirty)
        self.assertFalse(d.dirty)


class Files(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = D.Deck()

    def test_exact_pdf_and_repeat_without_storing_answers_or_progress(self):
        d = self.source
        d.steps.pages[1].edit((A,B))
        d.steps.pages[1].advance(1)
        path = self.root/"步骤.mdpsteps"
        d.steps.save(d,path)
        data = path.read_bytes()
        self.assertNotIn(b"PDF",data)
        self.assertNotIn(d.path.name.encode(),data)
        self.assertFalse(d.steps.dirty)
        result = S.Plan.load(d,path)
        self.assertEqual(result.pages[1].pending,((1,A),(2,B)))
        self.assertFalse(result.dirty)
        altered = self.root/"copy.pdf"
        altered.write_bytes(bytes(d.data)+b"\n")
        with self.assertRaises(ValueError):
            S.Plan.load(D.Deck(altered),path)
        path.write_bytes(data[:-10])
        with self.assertRaises(ValueError):
            S.Plan.load(d,path)
        result.pages[0].edit((B,))
        with self.assertRaises(ValueError):
            result.save(d,path)
        self.assertEqual(path.read_bytes(),data[:-10])
        link = self.root/"link.mdpsteps"
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            S.Plan.load(d,link)
        with self.assertRaises(ValueError):
            d.steps.save(d,link)
        with self.assertRaises(ValueError):
            d.steps.save(d,d.path)
        d.exportable = False
        with self.assertRaises(ValueError):
            d.steps.save(d,path)

    def test_limits_overlap_negative_type_and_checksum(self):
        surface = ("pdf",1,"f"*64)
        valid = forge(surface,[[A.values,B.values]])
        example = S.Plan.decode(valid,surface)
        self.assertEqual(example.pages[0].boxes,(A,B))
        for row in (None,(),[True],[[]],[[True,0,19000,46000]],[[0.,0,9,10]],[[0,0,1,1]],
                    [[-1,2,78000,99000]],[[1,1,100001,1000]],[[0,0,90000,99999,3]],
                    [A.values]*13,[A.values,A.shift(100,0).values],[{"a":1}]):
            with self.assertRaises(ValueError,msg=str(row)):
                S.Plan.decode(forge(surface,[row]) if row!=() else forge(surface,()),surface)
        for raw in (valid[:-1],valid+b"\n",valid[:13],valid.replace(b"10000",b"11000"),
                    b"["*(S.MAX_BYTES+1),forge(surface,[]),forge(surface,[[],[]])):
            with self.assertRaises(ValueError):
                S.Plan.decode(raw,surface)
        full = S.Plan(500)
        boxes = tuple(S.Cover(i*8000,40000,i*8000+7000,99000) for i in range(S.MAX_STEPS))
        for page in full.pages:
            page.edit(boxes)
        surface = ("pdf",500,"d"*64)
        raw = full.encode(surface)
        self.assertLessEqual(len(raw),S.MAX_BYTES)
        self.assertEqual(S.Plan.decode(raw,surface).count,500*S.MAX_STEPS)

    def test_legacy_and_new_board_formats_move_duplicate_and_reopen_covered(self):
        book = N.Notebook()
        old = self.root/"v1.mdpboard"
        current = self.root/"v2.mdpboard"
        book.save(old)
        self.assertFalse(old.read_bytes().startswith(S.BOARD_HEADER))
        book = N.Notebook.load(old)
        book.steps.pages[0].edit((A,B))
        self.assertTrue(book.dirty)
        book.steps.pages[0].advance(1)
        book.insert(duplicate=True)
        self.assertEqual(book.steps.pages[1].shown,0)
        book.steps.pages[1].edit((B,))
        book.reorder(-1)
        book.insert()
        book.remove()
        self.assertEqual(book.steps.snapshot(),((B,),(A,B)))
        self.assertEqual(book.steps.pages[1].shown,1)
        with self.assertRaises(ValueError):
            book.style(shape="p")
        book.save(current)
        self.assertFalse(book.dirty)
        data = current.read_bytes()
        self.assertTrue(data.startswith(S.BOARD_HEADER))
        again = N.Notebook.load(current)
        self.assertEqual(again.steps.snapshot(),book.steps.snapshot())
        self.assertEqual(again.steps.pages[1].shown,0)
        self.assertFalse(again.dirty)
        current.write_bytes(data.replace(b"10000",b"11111"))
        with self.assertRaises(ValueError):
            N.Notebook.load(current)
        current.write_bytes(data[:data.index(b"\n",len(S.BOARD_HEADER))+1]+old.read_bytes())
        with self.assertRaises(ValueError):
            N.Notebook.load(current)


class Worksheets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def export(self,source,name="练习.pdf"):
        path = self.root/name
        task = D.Export(source,path)
        for i in range(len(source)):
            self.assertEqual(task.step(),i==len(source)-1)
        return D.Deck(path)

    def test_reopened_images_cover_each_rotated_crop_even_after_reveal(self):
        path = self.root/"转向.pdf"
        path.write_bytes(fixture())
        d = D.Deck(path)
        red = [(20,20),(20,220),(220,100),(100,20)]
        for i,(x,y) in enumerate(red):
            w,h = d.sizes[i]
            level = [round(t/axis*S.SCALE) for t,axis in zip((x-17,y-17,x+17,y+17),(w,h,w,h))]
            page = d.steps.pages[i]
            page.edit((S.Cover(*level),))
            page.advance(1)
        masked = M.Worksheet(d)
        for page in d.steps.pages:
            page.edit(())
        result = self.export(masked)
        self.assertEqual(result.sizes,d.sizes)
        for i,(x,y) in enumerate(red):
            w,h = (int(v) for v in d.sizes[i])
            pixels = raster(result,i)
            self.assertTrue(min(pixels(x,y))>=250,pixels(x,y))
            self.assertTrue(pixels(w-x,h-y)[2]>245 and max(pixels(w-x,h-y)[:2])<10)
            self.assertEqual(raster(d,i)(x,y),(255,0,0))
            for xx in range(x-10,x+11):
                for yy in range(y-10,y+11):
                    r,g,b = pixels(xx,yy)
                    self.assertLessEqual(r-b,5)
        self.assertEqual(path.read_bytes(),fixture())

    def test_image_copy_contains_no_source_text_or_private_layer(self):
        d = D.Deck()
        d.steps = S.practice()
        n = M.Notes.Notes(d)
        with self.assertRaises(ValueError):
            M.Worksheet(n)
        result = self.export(M.Worksheet(d))
        doc = D.Q.PDFDocument.alloc().initWithURL_(D.A.NSURL.fileURLWithPath_(str(result.path)))
        self.assertTrue(doc and doc.pageCount()==3)
        self.assertTrue(all(not str(doc.pageAtIndex_(i).string() or "").strip() for i in range(3)))
        data = result.path.read_bytes()
        for marker in (b"/Subtype /Form",b"/Type /Font",d.surface[2].encode(),b"TouchStage.notes"):
            self.assertNotIn(marker,data)
        self.assertEqual(len(result),3)
        d.exportable = False
        with self.assertRaises(ValueError):
            M.Worksheet(d)

    def test_board_retains_covered_ink_in_editable_file_only(self):
        book = N.Notebook()
        book.style(paper="b")
        book.steps.pages[0].edit((A,B))
        book.steps.pages[0].advance(2)
        pen = M.I.Pen()
        book.begin(pen,book.sizes[0],(120.,260.),.5,1.)
        book.board.move((1200.,260.),.7,2.)
        book.board.end()
        self.assertEqual(len(book.board.strokes),1)
        practice = M.Worksheet(book)
        book.insert()
        book.style(paper="n")
        book.reorder(-1)
        result = self.export(practice)
        self.assertEqual(len(result),1)
        pixel = raster(result,0)
        self.assertTrue(min(pixel(202,260))>=250)
        self.assertTrue(max(pixel(202,59))<85)
        self.assertTrue(book.dirty)
        saved = self.root/"练习.mdpboard"
        book.save(saved)
        self.assertEqual(N.Notebook.load(saved).steps.count,2)
        target = self.root/"existing.pdf"
        target.write_bytes(b"keep me")
        job = D.Export(M.Worksheet(book),target)
        self.assertFalse(job.step())
        job.cancel()
        self.assertEqual(target.read_bytes(),b"keep me")
        self.assertFalse(job.temp.exists())


if __name__=="__main__":
    unittest.main()
