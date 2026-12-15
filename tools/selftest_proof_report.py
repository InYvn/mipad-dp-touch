"""Paired regions, plain review files and post-export pixel checks. No user documents."""
import copy
import json
import math
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import AppKit as A
import Quartz as Q

from make_proof_example import exercise
from preview_test_support import plugin
from selftest_touchstage import fixture as pdf
from selftest_touchtrace import fixture as png,bitmap,pixel,pixels


def setUpModule():
    global m,P,R,F
    base = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(base.cleanup)
    m = plugin("touchproof",base.name)
    P,R,F = m.P,m.Rv,m.report


class Review(unittest.TestCase):
    def setUp(self):
        self.docs,self.book = exercise(m)
        self.s = P.Session(self.docs)
        self.identity = self.book.identity

    def test_bundled_exercise_and_label_placement(self):
        sample = Path(__file__).resolve().parents[1]/"assets/plugin-previews/山间校对.mdpproof"
        self.assertEqual(R.read(sample,self.identity),self.book.snapshot())
        view = m.V.RV
        first,second = (23,166,51,37),(25,106,45,46)
        vp = (0,0,180,230)
        slot = view.label_position(vp,second,[first,second],[])
        self.assertFalse(any(view._intersects(slot,r) for r in (first,second)))
        other = view.label_position(vp,second,[first,second],[slot])
        self.assertFalse(view._intersects(other,slot))

    def test_edit_review_and_next_todo(self):
        b = R.Book(self.identity)
        self.assertFalse(b.dirty)
        self.assertTrue(b.insert(self.s.order,(.1,.1,.7,.4)))
        b.update(note="改")
        b.update(note="改到周日")
        self.assertTrue(b.undo())
        self.assertEqual(b.current.note,"")
        b.undo(redo=True)
        self.assertEqual(b.current.note,"改到周日")
        b.update(status=2)
        self.assertTrue(b.insert(self.s.order,(.2,.2,.1,.1)))
        self.assertEqual(b.at(self.s.order,(.25,.25)),1)
        self.assertFalse(b.insert(self.s.order,(.1,.1,.7,.4)))
        self.assertEqual(b.index,0)
        self.assertEqual(b.current.status,2)
        self.assertEqual(b.remaining,1)
        b.move(1,True)
        self.assertEqual(b.index,1)
        b.delete()
        self.assertEqual(b.remaining,0)
        self.assertTrue(b.undo())
        b.update(note="备注")
        self.assertFalse(b.undo(redo=True))
        self.assertEqual(b.current.note,"备注")
        count = len(b.past)
        b.delete()
        b.undo()
        self.assertEqual(len(b.past),count)
        self.assertEqual(b.current.note,"备注")

    def test_offsets_missing_retained(self):
        b = R.Book(self.identity)
        first = self.s.order.paired(0,2)
        missing = first.advance(-1)
        for order in (first,missing,first.advance(1),self.s.order.reset()):
            b.insert(order,(.12,.11,.50,.51))
        b.update(note="南侧场地 🌲")
        data = b.snapshot()
        self.assertEqual(R.decode(data.encode(),b.identity),data)
        self.assertEqual([i.order.pages for i in data.items],[(0,2),(None,1),(1,None),(0,0)])
        self.assertTrue(all(name not in data.encode().decode() for name in
                            ("山间小集","/Users/","payload","file:")))
        self.assertRaises(ValueError,R.decode,data.encode(),tuple(reversed(b.identity)))
        self.assertRaises(ValueError,R.Book(tuple(reversed(b.identity))).restore,data)
        self.assertIsNone(F.crop(self.docs,data.items[1],0))

    def test_history_and_file_bounds(self):
        b = R.Book(self.identity)
        for i in range(R.MAX_ITEMS):
            b.insert(self.s.order,(.001*i,.1,.2,.2))
            b.update(note="字"*96)
        self.assertLessEqual(len(b.past),R.HISTORY)
        blob = b.snapshot().encode()
        self.assertLess(len(blob),R.MAX_DATA)
        self.assertEqual(R.decode(blob,self.identity),b.snapshot())
        self.assertRaises(ValueError,b.insert,self.s.order,(.6,.6,.1,.1))
        self.assertRaises(ValueError,b.update,note="x"*97)
        self.assertRaises(ValueError,b.update,note="两个\n段落")
        self.assertRaises(ValueError,b.update,note="a\u202e")
        self.assertRaises(ValueError,b.update,note="不可见\x00内容")
        self.assertRaises(ValueError,b.update,status=True)
        self.assertRaises(ValueError,b.update,status=-1)
        self.assertEqual(len(b.items),R.MAX_ITEMS)

    def test_strict_draft_decode(self):
        original = self.book.snapshot().encode()
        raw = json.loads(original)
        bad = [b"",b"x"*R.MAX_DATA+b"!",b"[",b"["*10000,b"\xff",b"true",
               b'{"version":1,'+original[1:],original+original]
        for k,v in (("extra",3),("version",True),("version",2),("format","other"),
                    ("files",[]),("items",[]),("items",raw["items"]*30)):
            bad.append(json.dumps(dict(raw,**{k:v})).encode())
        for i,value in ((0,1000),(1,4),(2,-.2),(2,.99),(3,float("nan")),(3,True),
                        (4,.000001),(4,{}),(5,2.),(6,True),(6,4),(7,"\u0000"),(7,None)):
            data = copy.deepcopy(raw)
            data["items"][0][i] = value
            bad.append(json.dumps(data).encode())
        for attempt in bad:
            with self.subTest(blob=attempt[:40]):
                self.assertRaises(ValueError,R.decode,attempt,self.identity)

    def test_batch_confirmation_idempotence_and_limits(self):
        b = R.Book(self.identity)
        run = R.Batch(self.s,b,True)
        self.assertFalse(run.step())
        self.assertFalse(b.items)
        run.cancel()
        self.assertRaises(ValueError,run.commit,b)
        run = R.Batch(self.s,b,True)
        self.assertEqual([run.step() for _ in range(3)],[False,False,True])
        self.assertEqual(len(run.pending),5)
        self.assertFalse(b.items)
        run.commit(b)
        self.assertEqual(len(b.items),5)
        self.assertTrue(b.undo())
        self.assertFalse(b.items)
        b.undo(redo=True)
        b.update(note="原有意见",status=1)
        another = R.Batch(self.s,b,False)
        self.assertTrue(another.step())
        self.assertFalse(another.pending)
        self.assertEqual(another.duplicate,3)
        self.assertEqual(b.current.note,"原有意见")
        fresh = R.Book(self.identity)
        for i in range(98):
            fresh.insert(self.s.order,(i/100,.01,.01,.01))
        more = R.Batch(self.s,fresh,True)
        while not more.step():
            pass
        self.assertEqual(len(more.pending),2)
        self.assertEqual(more.overflow,3)
        self.assertIn("3 处未收录",more.explain())
        fresh.update(status=1)
        self.assertRaises(ValueError,more.commit,fresh)
        self.s.order = self.s.order.paired(0,2)
        shifted = R.Batch(self.s,b,True)
        while not shifted.step():
            pass
        self.assertEqual(shifted.skipped,4)
        self.assertEqual(shifted.total,5)
        self.assertTrue(all(i.order.pages==(0,2) for i in shifted.pending))

    def test_registration_for_all_clamped_boxes(self):
        rng = random.Random(514)
        for i in range(3500):
            box = R.rectangle((rng.random(),rng.random()),(rng.random(),rng.random()))
            if min(box[2:])<.0001:
                continue
            mark = R.Item(self.s.order,box)
            vp = P.fit(self.s.size,(-100,35,rng.uniform(350,1700),rng.uniform(300,1200)))
            cam = P.Camera.focus(mark.area)
            frame = cam.frame(vp)
            x,y,w,h = P.subrect(frame,mark.area)
            for p in ((x,y),(x+w,y+h)):
                self.assertTrue(P.contains((vp[0]-.1,vp[1]-.1,vp[2]+.2,vp[3]+.2),p))
                self.assertLess(math.dist(P.screen(frame,P.local(frame,p)),p),1.e-8)


class Report(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root/"private-source.pdf"
        self.source.write_bytes(pdf())
        self.other = self.root/"private-revision.png"
        self.other.write_bytes(png(w=160,h=80))
        self.docs = m.S.read(self.source),m.S.read(self.other)
        self.b = R.Book(R.key(self.docs))
        self.order = P.Session(self.docs).order
        self.b.insert(self.order,(.02,.04,.15,.26))
        self.b.update(note="请改标题")
        self.b.insert(self.order.advance(1),(.1,.1,.75,.75))
        self.b.update(status=1,note="核"*96)
        self.b.insert(self.order.paired(3,0),(.3,.3,.3,.3))
        self.b.update(status=2,note="英文 test & 换图")
        self.data = self.b.snapshot()
        self.pdf,self.draft = self.root/"out.pdf",self.root/"out.mdpproof"

    def test_atomic_draft_no_source_name_or_image(self):
        F.save_draft(self.draft,self.docs,self.data)
        blob = self.draft.read_bytes()
        self.assertLess(len(blob),1000)
        self.assertNotIn(b"private",blob)
        self.assertNotIn(b"%PDF",blob)
        self.assertNotIn(b"PNG",blob)
        self.assertEqual(R.read(self.draft,self.b.identity),self.data)
        self.b.update(note="新内容")
        with patch.object(F.os,"replace",side_effect=OSError("fixture")):
            self.assertRaises(OSError,F.save_draft,self.draft,self.docs,self.b.snapshot())
        self.assertEqual(blob,self.draft.read_bytes())
        self.assertFalse(list(self.root.glob(".mipad-proof-*")))
        self.pdf.symlink_to(self.draft)
        self.assertRaises(OSError,R.read,self.pdf,self.b.identity)
        self.other.write_bytes(png(w=121))
        mismatch = (self.docs[0],m.S.read(self.other))
        self.assertRaises(ValueError,R.read,self.draft,R.key(mismatch))

    def test_crop_rotations_and_content(self):
        both = P.Session(self.docs)
        both.order = self.order.paired(1,0)
        mismatched = R.Batch(both,self.b,False)
        self.assertTrue(mismatched.step())
        self.assertEqual(mismatched.skipped,1)
        self.assertEqual(mismatched.pending,[])
        for i in range(4):
            order = self.order.paired(i,0)
            for side in (0,1):
                cell = R.Item(order,(0.,0.,1.,1.))
                output = F.crop(self.docs,cell,side)
                w,h = Q.CGImageGetWidth(output),Q.CGImageGetHeight(output)
                self.assertLessEqual(w,868)
                self.assertLessEqual(h,594)
                direct = bitmap(w,h)
                self.docs[side].draw(direct,order.pages[side],(0,0,w,h))
                image = bitmap(w,h)
                Q.CGContextDrawImage(image,((0,0),(w,h)),output)
                a,b = pixels(direct),pixels(image)
                for k in range(23):
                    for j in range(13):
                        p = (w*(k+.3)/23,h*(j+.3)/13)
                        self.assertLess(max(abs(u-v) for u,v in zip(pixel(a,(w,h),p),pixel(b,(w,h),p))),7)
        # First selected crop is around the red PDF mark. Neither the blue
        # opposite corner nor the off-page green test strip should be present.
        cg = F.crop(self.docs,self.data.items[0],0)
        size = Q.CGImageGetWidth(cg),Q.CGImageGetHeight(cg)
        canvas = bitmap(*size)
        Q.CGContextDrawImage(canvas,((0,0),size),cg)
        data = pixels(canvas)
        self.assertEqual(pixel(data,size,(size[0]/2,size[1]/2)),(255,0,0,255))
        self.assertTrue(min(data[0::4])>245)

    def test_cancel_changed_target_and_source_safety(self):
        for target in (self.source,self.other,self.draft):
            self.assertRaises(ValueError,F.Export,target,self.docs,self.data)
        self.pdf.symlink_to(self.source)
        self.assertRaises(ValueError,F.Export,self.pdf,self.docs,self.data)
        self.pdf.unlink()
        self.pdf.hardlink_to(self.source)
        self.assertRaises(ValueError,F.Export,self.pdf,self.docs,self.data)
        self.pdf.unlink()
        self.pdf.write_bytes(b"old output")
        job = F.Export(self.pdf,self.docs,self.data)
        self.assertFalse(job.step())
        job.cancel()
        job.cancel()
        self.assertFalse(job.temp.exists())
        self.assertEqual(self.pdf.read_bytes(),b"old output")
        job = F.Export(self.pdf,self.docs,self.data)
        self.assertFalse(job.step())
        self.pdf.write_bytes(b"outside edit")
        self.assertRaises(ValueError,job.step)
        self.assertEqual(self.pdf.read_bytes(),b"outside edit")
        self.assertFalse(job.temp.exists())
        self.assertEqual(self.source.read_bytes(),pdf())
        renamed = self.root/"renamed.pdf"
        self.source.rename(renamed)
        self.assertRaises(ValueError,F.Export,renamed,self.docs,self.data)

    def test_export_metadata_and_pages(self):
        job = F.Export(self.pdf,self.docs,self.data)
        while not job.step():
            pass
        self.assertEqual(job.index,2)
        self.assertFalse(job.temp.exists())
        self.assertNotIn(b"private-source.pdf",self.pdf.read_bytes())
        doc = Q.PDFDocument.alloc().initWithURL_(A.NSURL.fileURLWithPath_(str(self.pdf)))
        self.assertEqual(doc.pageCount(),2)
        txt = str(doc.string()).replace(" ","").replace("\n","")
        for value in ("校对单","请改标题","需修改","英文test","无对应页"):
            self.assertIn(value,txt)
        self.assertIn("核"*96,txt)
        self.assertNotIn("private",txt)

    def test_fail_closed(self):
        for catalog in ("/AcroForm << >>","/Perms << >>"):
            restricted = self.root/"signed.pdf"
            restricted.write_bytes(pdf(extras=catalog))
            doc = m.S.read(restricted)
            self.assertFalse(F.copy_allowed(doc))
        with patch.object(F,"MAX_OUTPUT",1):
            job = F.Export(self.pdf,self.docs,self.data)
            self.assertRaises(ValueError,job.step)
        self.assertFalse(self.pdf.exists())
        self.assertFalse(list(self.root.glob(".mipad-proof-*")))


if __name__=="__main__":
    unittest.main()
