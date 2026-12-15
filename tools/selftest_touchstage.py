"""Synthetic PDF fixtures, rendering and session logic. No real screens or files."""
import copy
import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack
import Quartz as Q

from preview_test_support import plugin, LAYOUT


def setUpModule():
    global mod, D, S, I
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    mod = plugin("touchstage",temp.name)
    D, S, I = mod.D, mod.S, mod.I


def fixture(angles=(0,90,180,270), *, extras="", crop="25 50 265 170"):
    # A 240 x 120 crop within a displaced 300 x 200 media rectangle.
    # Red at (20,20), blue at (220,100), green outside the crop.
    paint = ("0 1 0 rg 0 15 14 14 re f\n"
             "1 0 0 rg 35 60 20 20 re f\n"
             "0 0 1 rg 235 140 20 20 re f\n")
    kids = " ".join(f"{4+i} 0 R" for i,_ in enumerate(angles))
    objs = [f"<< /Type /Catalog /Pages 2 0 R {extras} >>",
            f"<< /Type /Pages /Count {len(angles)} /Kids [{kids}] >>",
            f"<< /Length {len(paint)} >>\nstream\n{paint}endstream"]
    for angle in angles:
        objs.append("<< /Type /Page /Parent 2 0 R /Resources << >> /Contents 3 0 R "
                    f"/MediaBox [-5 10 295 210] /CropBox [{crop}] /Rotate {angle} >>")
    data = "%PDF-1.4\n"
    rows = ["0000000000 65535 f \n"]
    for i, name in enumerate(objs):
        rows.append(f"{len(data):010d} 00000 n \n")
        data += f"{i+1} 0 obj\n{name}\nendobj\n"
    pos = len(data)
    data += f"xref\n0 {len(rows)}\n" + "".join(rows)
    data += f"trailer\n<< /Size {len(rows)} /Root 1 0 R >>\nstartxref\n{pos}\n%%EOF\n"
    return data.encode("ascii")


def draw(deck,start,end,kind="pen"):
    pen = I.Pen()
    pen.select(kind)
    pen.colors[kind] = 2
    pen.weights[kind] = 2
    deck.begin(pen,deck.sizes[deck.index],start,.6,0)
    deck.board.move(end,.6,.1)
    deck.board.end()


def raster(deck,index,cache=None):
    w,h = (int(x) for x in deck.sizes[index])
    surface = bytearray(w*h*4)
    ctx = Q.CGBitmapContextCreate(surface,w,h,8,w*4,
                                 Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),
                                 Q.kCGImageAlphaPremultipliedLast)
    rect = (0,0,w,h)
    if cache is None:
        deck.paper(ctx,index,rect)
    else:
        cache.draw(ctx,deck,index,rect,2)
    Q.CGContextFlush(ctx)
    def sample(x,y):
        n = ((h-y-1)*w+x)*4
        return tuple(surface[n:n+3])
    return sample


class Document(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.src = self.root/"source.pdf"
        self.dst = self.root/"copy.pdf"
        self.src.write_bytes(fixture())
        self.deck = D.Deck(self.src)

    def test_enlarged_pdf_pixels_match_full_page_and_native_ink_for_all_rotations(self):
        def pixels(w,h,area,cache):
            data = bytearray(w*h*4)
            ctx = Q.CGBitmapContextCreate(data,w,h,8,w*4,
                    Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),
                    Q.kCGImageAlphaPremultipliedLast)
            cache.draw(ctx,self.deck,self.deck.index,area,1,viewport=(w,h))
            Q.CGContextFlush(ctx)
            return bytes(data)
        red = ((20,20),(20,220),(220,100),(100,20))
        cache = D.PageCache()
        for index,(rx,ry) in enumerate(red):
            self.deck.goto(index)
            w,h = map(int,self.deck.sizes[index])
            draw(self.deck,(22,51),(w-22,51))
            for zoom in (2,3,4):
                W,H = w*zoom,h*zoom
                full = pixels(W,H,(0,0,W,H),cache)
                pos = ((H-ry*zoom-1)*W+rx*zoom)*4
                self.assertEqual(full[pos:pos+3],b"\xff\x00\x00")
                for u in (0,(W-w)//2,W-w):
                    for v in (0,(H-h)//2,H-h):
                        cropped = pixels(w,h,(-u,-v,W,H),cache)
                        self.assertEqual((Q.CGImageGetWidth(cache.image),Q.CGImageGetHeight(cache.image)),(w,h))
                        expected = b"".join(full[o:o+w*4] for o in
                                            ((row*W+u)*4 for row in range(H-v-h,H-v)))
                        self.assertTrue(cropped==expected,(index,zoom,u,v))

    def test_dynamic_viewport_bounded_and_thumbnail_drag_cache_reused(self):
        deck = self.deck
        cache = D.PageCache()
        ctx = Q.CGBitmapContextCreate(None,160,80,8,160*4,
                Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),
                Q.kCGImageAlphaPremultipliedLast)
        for moving in (False,True):
            with patch.object(deck,"paper",wraps=deck.paper) as raster:
                for u in (3500,3100,2800,2800):
                    cache.draw(ctx,deck,0,(-u,-500,12000,6000),3,
                               viewport=(160,80),navigating=moving)
                self.assertEqual(raster.call_count,1 if moving else 3)
                self.assertEqual(Q.CGImageGetWidth(cache.image),1536 if moving else 480)
                self.assertEqual(Q.CGImageGetHeight(cache.image),768 if moving else 240)
        self.assertFalse(deck.dirty)

    def test_cache_crop_rotation_and_export_preserve_geometry_and_ink(self):
        d = self.deck
        cache = D.PageCache()
        sizes = ((240,120),(120,240))*2
        self.assertEqual(d.sizes,sizes)
        # Test known on-paper orientation independently of the export code.
        red = [(20,20),(20,220),(220,100),(100,20)]
        for i,(x,y) in enumerate(red):
            d.goto(i)
            direct = raster(d,i)
            preview = raster(d,i,cache)
            w,h = sizes[i]
            for sample in direct,preview:
                self.assertEqual(sample(x,y),(255,0,0))
                self.assertEqual(sample(w-x,h-y),(0,0,255))
                self.assertEqual(sample(w//2,54),(255,255,255))
            draw(d,(24,55),(w-24,55))
            self.assertGreater(raster(d,i,cache)(w//2,55)[1],150)
            self.assertLess(raster(d,i,cache)(w//2,55)[0],70)
        # Source removal or replacement must not change the snapshot.
        self.src.write_bytes(b"replaced after opening")
        d.goto(1)
        laser = I.Pen()
        laser.select("spot")
        d.begin(laser,(120,240),(100,100),None,0)
        job = D.Export(d,self.dst)
        for i in range(4):
            self.assertEqual(job.step(),i==3)
        self.assertFalse(d.dirty)
        self.assertEqual(self.src.read_bytes(),b"replaced after opening")
        result = D.Deck(self.dst)
        self.assertEqual(result.sizes,sizes)
        for i,pt in enumerate(red):
            w,h = sizes[i]
            sample = raster(result,i)
            self.assertEqual(sample(*pt),(255,0,0))
            self.assertGreater(sample(w//2,55)[1],150)
            self.assertLess(sample(w//2,55)[0],70)
            self.assertEqual(sample(w//2,74),(255,255,255))

    def test_page_history_hold_and_pending_work(self):
        d = self.deck
        self.assertFalse(d.goto(-1))
        self.assertFalse(d.goto(4))
        draw(d,(19,35),(190,35))
        held = D.HeldPage(d)
        d.board.edit("clear")
        self.assertTrue(held.boards[0].strokes)
        self.assertFalse(d.dirty)
        d.board.edit("undo")
        self.assertTrue(d.dirty)
        d.begin(I.Pen(),(240,120),(140,77),None,0)
        self.assertTrue(d.goto(2))
        self.assertFalse(d.boards[0].draft)
        self.assertFalse(d.board.past)
        self.assertEqual(held.index,0)
        job = D.Export(d,self.dst)
        draw(d,(19,67),(190,67))
        while not job.step():
            pass
        self.assertTrue(d.dirty)
        self.assertEqual(raster(D.Deck(self.dst),2)(70,67),(255,255,255))
        d.board.edit("undo")
        self.assertFalse(d.dirty)

    def test_no_original_overwrite_symlink_or_hardlink(self):
        soft = self.root/"soft.pdf"
        hard = self.root/"hard.pdf"
        soft.symlink_to(self.src)
        hard.hardlink_to(self.src)
        for name in (self.src,soft,hard,self.root/"test.txt"):
            with self.assertRaises(ValueError):
                D.Export(self.deck,name)
        self.assertEqual(self.src.read_bytes(),fixture())
        self.assertFalse(list(self.root.glob(".mipad*")))

    def test_cancel_or_failure_keeps_target_and_removes_partial_files(self):
        d = self.deck
        draw(d,(20,40),(50,40))
        self.dst.write_bytes(b"old")
        job = D.Export(d,self.dst)
        self.assertFalse(job.step())
        job.cancel()
        self.assertFalse(job.temp.exists())
        self.assertTrue(d.dirty)
        self.assertEqual(self.dst.read_bytes(),b"old")
        for owner,name in ((d,"paper"),(D.Export,"_check"),(D.os,"replace")):
            job = D.Export(d,self.dst)
            with patch.object(owner,name,side_effect=OSError("simulated write failure")):
                with self.assertRaises(OSError):
                    while not job.step():
                        pass
            self.assertTrue(d.dirty)
            self.assertEqual(self.dst.read_bytes(),b"old")
            self.assertFalse(job.temp.exists())
        job = D.Export(d,self.dst)
        self.dst.write_bytes(b"newer version")
        with self.assertRaises(ValueError):
            while not job.step():
                pass
        self.assertEqual(self.dst.read_bytes(),b"newer version")
        self.assertFalse(job.temp.exists())

    def test_file_validation(self):
        for body in (b"",b"not a pdf"):
            self.src.write_bytes(body)
            with self.assertRaises(ValueError):
                D.Deck(self.src)
        self.src.write_bytes(fixture(extras="/AcroForm << /Fields [] >>"))
        d = D.Deck(self.src)
        self.assertFalse(d.exportable)
        with self.assertRaises(ValueError):
            D.Export(d,self.dst)
        for name in ("MAX_PAGES","MAX_BYTES"):
            with patch.object(D,name,1):
                with self.assertRaises(ValueError):
                    D.Deck(self.src)
        with patch.object(D,"MAX_OUTPUT",20):
            job = D.Export(self.deck,self.dst)
            with self.assertRaises(ValueError):
                while not job.step():
                    pass
            self.assertFalse(self.dst.exists())
        self.assertEqual(len(D.Deck()),3)

    def test_embedded_font_export_has_a_readable_index_and_no_extra_files(self):
        d = D.Deck()
        draw(d,(60,40),(182,202))
        job = D.Export(d,self.dst)
        while not job.step():
            pass
        self.assertFalse(D._has_empty_offset(self.dst))
        self.assertEqual(D.Deck(self.dst).sizes,d.sizes)
        self.assertFalse(list(self.root.glob(".mipad*")))
        # Only an in-use zero offset in the generated index qualifies.
        for row,expected in ((b"0000000000 00000 n",True),(b"0000000000 65535 f",False),
                             (b"0000000008 00000 n",False)):
            self.dst.write_bytes(b"marked!\nxref\n0 1\n"+row+b" \ntrailer\nstartxref\n8\n%%EOF\n")
            self.assertEqual(D._has_empty_offset(self.dst),expected)
        self.dst.write_bytes(b"earlier document")
        with patch.object(D,"_has_empty_offset",return_value=True), \
                patch.object(D.Q,"PDFDocument") as kit:
            copy = kit.alloc.return_value.initWithURL_.return_value
            copy.pageCount.return_value = len(d)
            copy.writeToURL_.return_value = False
            job = D.Export(d,self.dst)
            with self.assertRaises(ValueError):
                while not job.step():
                    pass
            self.assertEqual(self.dst.read_bytes(),b"earlier document")
            self.assertFalse(list(self.root.glob(".mipad*")))

    def test_mark_budget_excludes_effects(self):
        d = self.deck
        with patch.object(D,"MAX_POINTS",4):
            for i in range(3):
                d.goto(i)
                draw(d,(5,6),(22,35))
            self.assertFalse(d.board.strokes)
            self.assertIn("已满",d.board.notice)
            self.assertTrue(all(d.boards[i].strokes for i in (0,1)))
            draw(d,(5,6),(22,35),"laser")
            self.assertTrue(d.board.trace)
            d.goto(0)
            d.board.edit("clear")
            d.goto(2)
            draw(d,(5,6),(22,35))
            self.assertTrue(d.board.strokes)


class NotebookTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.board = mod.N.Notebook()
        self.file = self.root/"课中推演.mdpboard"
        self.pdf = self.root/"发给学生.pdf"

    def test_explicit_whiteboard_save_is_independent_of_pdf_export(self):
        d = self.board
        self.assertFalse(d.dirty)
        for i,style in enumerate(mod.N.PAPERS):
            if i:
                d.insert()
            d.style(paper=style,shape=tuple(mod.N.FORMATS)[i%3])
            draw(d,(94,110),(470,110),"line")
        self.assertTrue(d.dirty)
        job = D.Export(d,self.pdf)
        for i in range(len(d)):
            self.assertEqual(job.step(),i==len(d)-1)
        self.assertTrue(d.dirty)
        copy = D.Deck(self.pdf)
        self.assertEqual(copy.sizes,d.sizes)
        for i in range(len(d)):
            frame = raster(copy,i)
            self.assertGreater(frame(300,110)[1],155)
            self.assertLess(frame(300,110)[0],60)
        self.assertLess(max(raster(copy,4)(12,12)),60)
        d.save(self.file)
        self.assertFalse(d.dirty)
        self.assertNotIn(b"PDF-",self.file.read_bytes())
        self.assertNotIn(str(self.root).encode(),self.file.read_bytes())
        incoming = mod.N.Notebook.load(self.file)
        self.assertFalse(incoming.dirty)
        self.assertEqual(incoming.sheets,d.sheets)
        self.assertEqual(mod.T.Draft.encode(incoming.surface,incoming.boards),self.file.read_bytes())
        incoming.board.edit("clear")
        self.assertTrue(incoming.dirty)
        incoming.board.edit("undo")
        self.assertFalse(incoming.dirty)

    def test_empty_pages_round_trip_but_overlay_still_requires_ink(self):
        d = self.board
        d.style(paper="b")
        d.insert()
        d.style(paper="d",shape="p")
        d.save(self.file)
        self.assertEqual(mod.N.Notebook.load(self.file).sheets,d.sheets)
        with self.assertRaises(ValueError):
            mod.T.Draft.encode(mod.T.Draft.overlay((1200,800)),[I.Board()])
        alias = self.root/"ink.mdpink"
        alias.write_bytes(self.file.read_bytes())
        with self.assertRaises(ValueError):
            mod.T.Draft.load(alias,mod.T.Draft.overlay((1200,800)))

    def test_held_page_survives_move_delete_restyle_and_drawing(self):
        d = self.board
        cache = D.PageCache()
        d.insert()
        d.style(paper="b")
        draw(d,(120,65),(460,65),"line")
        h = D.HeldPage(d)
        dark = raster(d,1,cache)(20,20)
        self.assertLess(max(dark),60)
        d.style(paper="n")
        self.assertEqual(raster(d,1,cache)(20,20),(255,255,255))
        d.board.edit("clear")
        self.assertTrue(d.reorder(-1))
        d.remove()
        self.assertTrue(h.whiteboard)
        self.assertEqual(h.index,1)
        frozen = raster(h,1,cache)
        self.assertEqual(frozen(20,20),dark)
        self.assertGreater(frozen(300,65)[1],155)
        self.assertEqual(len(d),1)
        self.assertFalse(d.dirty)

    def test_copy_history_order_and_no_stretching(self):
        d = self.board
        draw(d,(0,90),(520,110))
        original = d.board
        with self.assertRaises(ValueError):
            d.style(shape="p")
        d.insert(duplicate=True)
        self.assertIsNot(original,d.board)
        self.assertIsNot(original.strokes[0],d.board.strokes[0])
        d.board.edit("clear")
        self.assertTrue(original.strokes)
        with self.assertRaises(ValueError):
            d.style(shape="p")
        d.insert()
        d.style(shape="p")
        self.assertEqual(d.sizes[-1],(768,1024))
        self.assertTrue(d.reorder(-1))
        self.assertEqual(d.sizes[1],(768,1024))
        d.remove()
        d.remove()
        self.assertIs(d.board,original)
        with self.assertRaises(ValueError):
            d.remove()
        self.assertFalse(d.reorder(-1))
        self.assertFalse(d.reorder(1))

    def test_hostile_or_incomplete_input_never_replaces_session(self):
        d = self.board
        draw(d,(0,0),(120,150))
        d.save(self.file)
        good = self.file.read_bytes()
        for bad in (b"",b"[]\n",good[:-1],good+b"\n",good.replace(b"gw",b"bw"),
                    good.replace(b"gw",b"zz"),good.replace(b'"board",1',b'"board",true'),
                    good.replace(b'"board",1',b'"board",101'),good.replace(b'"board"',b'"pdf"'),
                    good.replace(b"gw",b"gw"*2000)):
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                mod.N.Notebook.load(self.file)
            self.assertTrue(d.board.strokes)
        with self.assertRaisesRegex(ValueError,"更改"):
            d.save(self.file)
        self.assertNotEqual(good,self.file.read_bytes())

    def test_interrupted_write_and_mid_export_edits(self):
        d = self.board
        d.save(self.file)
        d.insert()
        raw = self.file.read_bytes()
        with patch.object(mod.N.os,"replace",side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                d.save(self.file)
        self.assertEqual(raw,self.file.read_bytes())
        self.assertTrue(d.dirty)
        job = D.Export(d,self.pdf)
        self.assertFalse(job.step())
        d.style(paper="r")
        with self.assertRaises(ValueError):
            job.step()
        self.assertEqual(list(self.root.iterdir()),[self.file])
        alias = self.root/"alias.mdpboard"
        alias.symlink_to(self.file)
        for action in (d.save,mod.N.Notebook.load):
            with self.assertRaises(ValueError):
                action(alias)
        self.assertEqual(self.file.read_bytes(),raw)

    def test_limits_and_independent_totals_for_duplicate_pages(self):
        d = self.board
        draw(d,(120,80),(600,81))
        with patch.object(mod.N.Draft,"MAX_POINTS",3):
            with self.assertRaises(ValueError):
                d.insert(duplicate=True)
        for _ in range(99):
            d.insert()
        with self.assertRaises(ValueError):
            d.insert()
        self.assertEqual(len(d),100)
        d.save(self.file)
        self.assertEqual(len(mod.N.Notebook.load(self.file)),100)
        with patch.object(D,"MAX_POINTS",3):
            d.begin(I.Pen(),(1280,720),(70,90),None,0)
            self.assertFalse(d.board.draft)


class FacingNotes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/"unshared-name.pdf"
        self.path.write_bytes(fixture())
        self.pdf = D.Deck(self.path)
        self.notes = mod.Notes.Notes(self.pdf)
        self.file = self.root/"private.mdpnotes"
        self.mark = I.Stroke("pen",0xDD00DD,.04,((.25,.5,.8),(.75,.5,.8)))

    def export(self,d,name):
        path = self.root/name
        job = D.Export(d,path)
        while not job.step():
            pass
        return D.Deck(path)

    def test_shared_cursor_independent_pages_history_and_material(self):
        pdf,notes = self.pdf,self.notes
        self.assertEqual(len(notes),4)
        self.assertNotEqual(pdf.sizes,notes.sizes)
        draw(notes,(50,32),(140,80))
        self.assertTrue(notes.dirty and not pdf.dirty)
        self.assertFalse(pdf.board.strokes)
        self.assertTrue(notes.goto(2))
        self.assertEqual(pdf.index,2)
        draw(pdf,(39,30),(87,60))
        self.assertTrue(pdf.dirty)
        self.assertFalse(notes.board.strokes)
        pdf.goto(0)
        self.assertTrue(notes.board.strokes)
        self.assertFalse(pdf.board.strokes)
        self.assertEqual(notes.index,0)
        with self.assertRaises(ValueError):
            D.HeldPage(notes)
        with self.assertRaises(ValueError):
            D.Export(notes,self.root/"accident.pdf")
        self.assertFalse((self.root/"accident.pdf").exists())
        with self.assertRaises(ValueError):
            mod.Notes.Notes(mod.N.Notebook())
        pdf.exportable = False
        with self.assertRaises(ValueError):
            mod.Notes.Notes(pdf)
        with self.assertRaises(ValueError):
            mod.Notes.Handout(notes)

    def test_files_bound_to_pdf_bytes_and_cannot_be_loaded_as_public_ink(self):
        notes = self.notes
        notes.goto(3)
        notes.board.strokes = (self.mark,)
        notes.save(self.file)
        self.assertFalse(notes.dirty)
        blob = self.file.read_bytes()
        for part in (b"%PDF",str(self.root).encode(),self.path.name.encode(),b"/AcroForm"):
            self.assertNotIn(part,blob)
        self.path.rename(self.root/"renamed.pdf")
        pdf = D.Deck(self.root/"renamed.pdf")
        pdf.goto(2)
        loaded = mod.Notes.Notes.load(pdf,self.file)
        self.assertEqual(mod.T.Draft.encode(loaded.surface,loaded.boards),blob)
        self.assertEqual((loaded.index,pdf.index),(2,2))
        self.assertFalse(loaded.dirty)
        self.path.write_bytes(fixture(crop="25 50 260 164"))
        another = D.Deck(self.path)
        self.assertEqual(len(another),len(pdf))
        with self.assertRaisesRegex(ValueError,"当前 PDF"):
            mod.Notes.Notes.load(another,self.file)
        for suffix,reader in ((".mdpink",lambda path:mod.T.Draft.load(path,pdf.surface)),
                              (".mdpboard",mod.N.Notebook.load)):
            path = self.file.with_suffix(suffix)
            path.write_bytes(blob)
            with self.assertRaises(ValueError):
                reader(path)
        self.file.write_bytes(blob[:-5])
        with self.assertRaises(ValueError):
            mod.Notes.Notes.load(pdf,self.file)
        with self.assertRaisesRegex(ValueError,"已更改"):
            loaded.save(self.file)
        self.assertEqual(self.file.read_bytes(),blob[:-5])
        self.assertEqual(mod.T.Draft.encode(loaded.surface,loaded.boards),blob)

    def test_blank_notes_reopen_and_public_ink_never_misread(self):
        self.notes.save(self.file)
        self.assertFalse(mod.Notes.Notes.load(self.pdf,self.file).board.strokes)
        draw(self.pdf,(40,30),(80,65))
        self.file.write_bytes(mod.T.Draft.encode(self.pdf.surface,self.pdf.boards))
        with self.assertRaises(ValueError):
            mod.Notes.Notes.load(self.pdf,self.file)
        for name in ("hard","soft"):
            dest = self.root/(name+".mdpnotes")
            if name=="soft":
                dest.symlink_to(self.path)
            else:
                dest.hardlink_to(self.path)
            with self.assertRaises(ValueError):
                self.notes.save(dest)
        self.assertEqual(self.path.read_bytes(),fixture())

    def test_static_handout_draws_both_sides_with_frozen_ink(self):
        public = I.Stroke("pen",0x009933,.065,((.25,.25,.75),(.75,.25,.75)))
        for a,b in zip(self.pdf.boards,self.notes.boards):
            a.strokes = (public,)
            b.strokes = (self.mark,)
        combined = mod.Notes.Handout(self.notes)
        # Start a revision after the job is built. Neither export may pick it up.
        self.notes.boards[1].strokes = ()
        doc = self.export(combined,"personal.pdf")
        self.assertEqual(doc.sizes,combined.sizes)
        self.assertTrue(self.pdf.dirty and self.notes.dirty)
        regular = self.export(self.pdf,"normal.pdf")
        self.assertFalse(self.pdf.dirty)
        self.assertTrue(self.notes.dirty)
        for i,(shape,left,right) in enumerate(combined.columns):
            self.assertLess(left[0]+left[2],right[0])
            self.assertLessEqual(right[0]+right[2],shape[0])
            pixel = raster(doc,i)
            def center(box,ratio):
                return pixel(int(box[0]+.5*box[2]),int(box[1]+ratio*box[3]))
            r,g,b = center(right,.5)
            self.assertTrue(r>165 and b>165 and g<70,(r,g,b))
            r,g,b = center(left,.25)
            self.assertTrue(g>95 and r<60 and b<95,(r,g,b))
            w,h = regular.sizes[i]
            ref = raster(regular,i)
            r,g,b = ref(int(w/2),int(h/2))
            self.assertFalse(r>165 and b>165 and g<70,(r,g,b))
            self.assertEqual(regular.sizes[i],self.pdf.sizes[i])

    def test_interrupted_personal_export_preserves_existing_files(self):
        self.notes.board.strokes = (self.mark,)
        p = self.root/"out.pdf"
        p.write_bytes(b"existing")
        job = D.Export(mod.Notes.Handout(self.notes),p)
        self.assertFalse(job.step())
        job.cancel()
        self.assertFalse(job.temp.exists())
        self.assertEqual(p.read_bytes(),b"existing")
        self.assertTrue(self.notes.dirty)
        with self.assertRaises(ValueError):
            D.Export(mod.Notes.Handout(self.notes),self.path)

    def test_fit_notes_to_the_actual_pages_and_available_canvas(self):
        for w,h,horizontal,vertical in ((744,1080,True,False),(1220,714,False,False),
                                        (720,1580,True,True)):
            for sizes,stacked in ((((16,9),(4,3)),horizontal),(((210,297),(3,4)),vertical)):
                g = mod.V.layout(w,h,mode="notes",note_sizes=sizes)
                paper,notes = g["reference"],g["ink"]
                self.assertEqual(paper[1]>notes[1],stacked,(w,h,sizes))
                self.assertEqual(paper[0]<notes[0],not stacked,(w,h,sizes))

    def test_portrait_and_landscape_layouts_have_disjoint_pages(self):
        for w in (650,720,789,790,829,830,1080,1408,1704):
            for h in (490,523,581,680,950,1580):
                for live in (False,True):
                    for zoom in (False,True):
                        g = mod.V.layout(w,h,zoom,mode="notes",live=live)
                        self.assertNotIn("board",g["controls"])
                        self.assertIn("notes",g["controls"])
                        def overlaps(a,b):
                            return all(min(a[i]+a[i+2],b[i]+b[i+2])>max(a[i],b[i]) for i in (0,1))
                        if zoom:
                            self.assertIsNone(g["reference"])
                        else:
                            self.assertFalse(overlaps(g["reference"],g["ink"]))
                            if live:
                                self.assertEqual(g["reference"],g["thumb"])
                        for box in [g["ink"],g["reference"]]:
                            if box:
                                self.assertGreater(min(box[2:]),50)
                                for btn in g["controls"].values():
                                    self.assertFalse(overlaps(box,btn))


class Policy(unittest.TestCase):
    def test_focus_map_covers_only_visible_pixels_and_preserves_aspect(self):
        rng = random.Random(24172)
        F = mod.F
        for i in range(3000):
            size = rng.randrange(90,4200),rng.randrange(70,2800)
            sheet = rng.randrange(10,1500),rng.randrange(10,1500)
            base = D.fit(sheet,(0,0,*size))
            tile = D.fit(sheet,(20,30,183,110))
            point = (rng.random(),rng.random()) if i%2 else (i%3/2,i%5/4)
            z = rng.choice(F.LEVELS)
            area = F.projection(base,size,z,point)
            frame = F.locator(area,size,tile)
            self.assertAlmostEqual(area[2]/area[3],sheet[0]/sheet[1])
            for k in range(2):
                n = min(size[k],area[k+2])
                self.assertAlmostEqual(frame[k+2]/tile[k+2],n/area[k+2])
                self.assertGreaterEqual(frame[k],tile[k]-1e-6)
                self.assertLessEqual(frame[k]+frame[k+2],tile[k]+tile[k+2]+1e-6)
                local = tile[k]+tile[k+2]*point[k]
                self.assertTrue(frame[k]-1e-6<=local<=frame[k]+frame[k+2]+1e-6)

    def test_focus_rejects_letterbox_clicks_and_stale_drags(self):
        f = mod.F.Focus()
        d = mod.N.Notebook()
        tile = (40,30,80,90)
        f.sync(d)
        f.change("focus")
        self.assertFalse(f.move("begin",(8,83),tile))
        self.assertFalse(f.move("move",(82,90),tile))
        self.assertTrue(f.move("begin",(100,75),tile))
        self.assertEqual(f.center,(.75,.5))
        self.assertTrue(f.move("move",(200,-15),tile))
        self.assertEqual(f.center,(1,0))
        self.assertFalse(f.move("end",(float("nan"),0),tile))
        self.assertFalse(f.tracking)
        self.assertTrue(f.move("begin",(60,75),tile))
        d.insert()
        f.sync(d)
        self.assertFalse(f.active or f.tracking)
        self.assertFalse(f.move("end",(60,72),tile))
        self.assertEqual(f.center,mod.F.CENTER)
        self.assertFalse(any(b.strokes for b in d.boards))

    def test_guard(self):
        a,b = S.pair(LAYOUT)
        self.assertEqual(a["id"],20)
        self.assertTrue(b["builtin"])
        self.assertEqual(S.pair(LAYOUT,True),(b,a))
        self.assertEqual(S.directions(LAYOUT),[(False,(a,b)),(True,(b,a))])
        # A small tablet may still be an audience if controls fit on the Mac.
        tiny = dict(a,visible=(-640,0,640,420),frame=(-640,0,640,440))
        self.assertEqual(S.directions(dict(LAYOUT,screens=[b,tiny])),[(True,(b,tiny))])
        self.assertFalse(S.directions(dict(LAYOUT,mirrored=True)))
        self.assertEqual(S.pair(dict(LAYOUT,primary=20)),(a,b))
        self.assertFalse(S.pair(None))
        for patch_layout in (dict(mirrored=True),dict(drawing=1),dict(screens=[a,b,b]),
                             dict(screens=[a]),dict(screens=[a,a]),
                             dict(screens=[dict(a,frame=b["frame"]),b])):
            self.assertIsNone(S.pair(dict(copy.deepcopy(LAYOUT),**patch_layout)))

    def test_elapsed(self):
        seconds = [0]
        timer = S.Timer(lambda:seconds[0])
        timer.toggle()
        seconds[0] = 190.
        self.assertEqual(timer.label(),"03:10")
        timer.pause()
        seconds[0] += 300.
        self.assertEqual(timer.label(),"03:10")
        timer.toggle()
        seconds[0] += 3599.
        self.assertEqual(timer.label(),"1:03:09")
        timer.reset()
        self.assertTrue(timer.running)
        self.assertEqual(timer.label(),"00:00")

    def test_mocked_output_only_after_verified_direction_and_stop(self):
        with ExitStack() as calls:
            ctl = mod.create()
            def panel(rect):
                win = Mock()
                win.frame.return_value = mod.C.R(*rect)
                win.isVisible.return_value = True
                win.isMiniaturized.return_value = False
                win.setFrame_display_.side_effect = lambda frame,_: setattr(win.frame,"return_value",frame)
                return win
            ctl.win = panel((-1480,120,1080,710))
            original = ctl.win.frame()
            ctl.deck = source = D.Deck()
            def relocate(frame,display):
                if frame == original and ctl.notes is not None:
                    self.assertIs(ctl.deck,source)
                    ctl.win.displayIfNeeded.assert_called_once()
                ctl.win.frame.return_value = frame
            ctl.win.setFrame_display_.side_effect = relocate
            ctl.screen = panel((0,0,640,360))
            ctl.audience,ctl.thumb,ctl.stage,ctl.bar,ctl.reference = (Mock() for _ in range(5))
            ctl.layout = LAYOUT
            calls.enter_context(patch.object(mod.MDPTouchStage,"arrange"))
            calls.enter_context(patch.object(mod.MDPTouchStage,"refresh"))
            calls.enter_context(patch.object(mod.A,"NSWorkspace"))
            layout = calls.enter_context(patch.object(mod.SDK,"dp_layout",return_value=LAYOUT))
            ask = calls.enter_context(patch.object(mod.C,"alert",return_value=2))
            ctl.start()
            self.assertFalse(ctl.live)
            ctl.screen.orderFrontRegardless.assert_not_called()
            for index in (0,1):
                ask.return_value = index
                ctl.win.displayIfNeeded.reset_mock()
                ctl.start()
                self.assertTrue(ctl.located())
                presenter,target = S.pair(LAYOUT,bool(index))
                self.assertEqual(ctl.win.frame(),mod.C.R(*presenter["visible"]))
                self.assertEqual(ctl.screen.frame(),mod.C.R(*target["frame"]))
                self.assertEqual(ctl.reverse,bool(index))
                ctl.screen.setAlphaValue_.assert_called_with(1.)
                self.assertTrue(ctl.clock.running)
                ctl.switch_notes()
                self.assertIs(ctl.deck,ctl.notes)
                self.assertIs(ctl.output(),source)
                ctl.stop()
                self.assertIs(ctl.deck,source)
                self.assertFalse(ctl.clock.running or ctl.live or ctl.observing)
                self.assertEqual(ctl.win.frame(),original)
            ctl.notes = None
            # A reversed presentation must not move the answer key back to
            # the former audience display. Rehearsal progress is discarded.
            source.steps = mod.Steps.practice()
            source.steps.pages[0].advance(3)
            ask.return_value = 1
            ctl.start()
            self.assertTrue(ctl.reverse)
            self.assertEqual(source.steps.pages[0].shown,0)
            here = ctl.win.frame()
            self.assertNotEqual(here,original)
            ctl.stop()
            self.assertEqual(ctl.win.frame(),here)
            source.steps = mod.Steps.Plan(len(source))
            ctl.win.frame.return_value = original
            layout.side_effect = [LAYOUT,None]
            ctl.start()
            self.assertFalse(ctl.live)
            self.assertEqual(ctl.screen.orderFrontRegardless.call_count,3)
            layout.side_effect = None
            ctl.screen.setFrame_display_.side_effect = None
            ctl.screen.frame.return_value = mod.C.R(120,100,640,360)
            with self.assertRaises(ValueError):
                ctl.start()
            self.assertFalse(ctl.live)
            ctl.screen.setAlphaValue_.assert_called_with(0.)
            ctl.screen.orderOut_.assert_called()

    def test_presenter_geometry(self):
        self.assertEqual(D.fit((20,40),(50,40,200,180)),(105,40,90,180))
        self.assertEqual(D.fit((120,30),(50,40,200,180)),(50,105,200,50))
        from itertools import product
        for w in (650,729,759,760,790,829,830,880,960,1200,1600,2200):
            for h,zoom in product((490,501,601,690,812,1024,1470,1700),(False,True)):
                g = mod.V.layout(w,h,zoom=zoom)
                boxes = [g["canvas"],g["thumb"],g["shelf"],*g["controls"].values(),
                         *(v for v in g["text"].values() if v)]
                for i,(x,y,bw,bh) in enumerate(boxes):
                    self.assertTrue(x>=0 and y>=0 and x+bw<=w and y+bh<=h)
                    for u,v,cw,ch in boxes[:i]:
                        self.assertFalse(x<u+cw and y<v+ch and u<x+bw and v<y+bh,
                                         (w,h,(x,y,bw,bh),(u,v,cw,ch)))


if __name__ == "__main__":
    unittest.main()
