"""Vector report, pagination, matching the live readings, atomic save. No user files."""
import math
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import AppKit as A
import Quartz as Q

from preview_test_support import plugin


def setUpModule():
    global m,D,F,G,S
    base = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(base.cleanup)
    m = plugin("touchmeasure",base.name)
    D,F,G,S = m.PDF.D,m.PDF,m.G,m.S


def read(path,pages=1):
    doc = Q.PDFDocument.alloc().initWithURL_(A.NSURL.fileURLWithPath_(str(path)))
    assert doc.pageCount()==pages
    return "".join(str(doc.string()).split())


class Print(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.path = self.root/"private-name.pdf"

    def test_measures(self):
        plan = S.tilted()
        self.assertEqual(D.totals(plan.items,plan.scale),("24 cm","240 cm²"))
        self.assertEqual(F.save(self.path,plan,True),1)
        data = read(self.path)
        for val in ("内置练习","测量单","四角定标","60×40cm","原始测点","正视图",
                    "240cm²","周长64cm","周长200cm","90°","24cm","0212cm","合计"):
            self.assertIn(val,data)
        self.assertNotIn("…",data)
        self.assertNotIn(b"private-name",self.path.read_bytes())
        self.assertNotIn(b"/Subtype /Image",self.path.read_bytes())
        plan = S.example()
        self.assertEqual(F.save(self.path,plan),1)
        data = read(self.path)
        for val in ("平板记录","线段定标","6m","24m²","周长20m"):
            self.assertIn(val,data)
        self.assertNotIn("正视图",data)
        self.assertNotIn("内置练习",data)
        plan.reset_scale()
        plan.add("path",((30,70),(33,74),(39,82)))
        self.assertEqual(D.totals(plan.items,plan.scale),("255 pt","38400 pt²"))
        self.assertEqual(F.save(self.path,plan),1)
        data = read(self.path)
        self.assertIn("未定标",data)
        self.assertIn("255pt",data)
        self.assertIn("38400pt²",data)

    def test_atomic_replace(self):
        plan = S.tilted()
        self.path.write_bytes(b"unchanged")
        symlink = self.root/"link.pdf"
        symlink.symlink_to(self.path)
        self.assertRaises(ValueError,F.save,symlink,plan)
        self.assertRaises(ValueError,F.save,self.path.with_suffix(".txt"),plan)
        self.assertRaises(ValueError,F.save,self.path,G.Plan(S.SAMPLE))
        with patch.object(F,"MAX_BYTES",100):
            self.assertRaises(ValueError,F.save,self.path,plan)
        with patch.object(F,"_page",side_effect=RuntimeError):
            self.assertRaises(RuntimeError,F.save,self.path,plan)
        with patch.object(F.Q,"CGPDFDocumentCreateWithURL",return_value=None):
            self.assertRaises(ValueError,F.save,self.path,plan)
        self.assertEqual(self.path.read_bytes(),b"unchanged")
        original = F._write
        def concurrent(*args):
            original(*args)
            self.path.write_bytes(b"outside edit")
        with patch.object(F,"_write",side_effect=concurrent):
            self.assertRaises(ValueError,F.save,self.path,plan)
        self.assertEqual(self.path.read_bytes(),b"outside edit")
        self.assertEqual(set(self.root.iterdir()),{self.path,symlink})

    def test_badges_on_coincident_and_nearby_points(self):
        r = random.Random(72529)
        for i in range(1800):
            w,h = r.choice((321,525)),223
            start = r.choice((0,w,r.uniform(0,w))),r.choice((0,h,r.uniform(0,h)))
            anchors = [start]*3+[(r.uniform(0,w),r.uniform(0,h)) for _ in range(2)]
            a = D.badges(anchors,(0,0,w,h))
            self.assertEqual(len(a),5)
            for n,(x,y) in enumerate(a):
                self.assertTrue(11<=x<=w-11 and 8<=y<=h-8)
                self.assertFalse(any(abs(x-u)<22 and abs(y-v)<16 for u,v in a[:n]))
        for x,y in ((0,223),(0,0),(321,0),(321,223)):
            self.assertEqual(len(D.badges([(x,y)]*5,(0,0,321,223))),5)

    def test_maximum_geometry(self):
        plan = G.Plan((100000,100000))
        points = [(50000+43000*math.cos(i*math.pi/16),50000+43000*math.sin(i*math.pi/16))
                  for i in range(32)]
        for _ in range(G.MAX_ITEMS):
            plan.add("area",points)
        pages = D.paginate(plan.items,None)
        self.assertEqual(len(pages),G.MAX_ITEMS)
        self.assertTrue(all(page[0].height<=D.TOP-D.BOTTOM and len(page[0].sides)==32 for page in pages))
        self.assertEqual(F.save(self.path,plan),32)
        txt = read(self.path,32)
        self.assertNotIn("…",txt)
        self.assertIn("#32",txt)
        self.assertIn("32/32",txt)
        self.assertLess(self.path.stat().st_size,F.MAX_BYTES)
        self.assertEqual([r.item for p in pages for r in p],list(plan.items))

    def test_mixed_scale_and_holes_in_numbering(self):
        plan = G.Plan((100000,100000))
        plan.add("line",((0,0),(24,0)))
        plan.calibrate("999999.9999","mm")
        for i in range(28):
            plan.next_id += 2
            plan.add("line",((0,0),(99999,99999)))
        plan.add("path",((0,0),(99999,99999),(900,700),(0,0)))
        plan.add("area",((0,0),(99999,1),(99999,99999),(3,99999)))
        pages = D.paginate(plan.items,plan.scale)
        self.assertEqual(sum(map(len,pages)),len(plan.items))
        self.assertTrue(all(sum(r.height for r in p)<=D.TOP-D.BOTTOM for p in pages))
        self.assertEqual(F.save(self.path,plan),len(pages))
        txt = read(self.path,len(pages))
        self.assertNotIn("…",txt)
        for item in plan.items:
            self.assertIn("#"+str(item.no),txt)
        self.assertIn("999999.9999mm",txt)


if __name__=="__main__":
    unittest.main()
