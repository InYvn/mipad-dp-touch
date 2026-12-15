"""TouchProof. Generated documents and synthetic screen geometry only."""
import copy
import math
import os
from pathlib import Path
import random
import tempfile
import unittest

import Quartz as Q

from preview_test_support import plugin,LAYOUT
from selftest_touchstage import fixture as pdf
from selftest_touchtrace import fixture as image,bitmap,pixel,pixels


def setUpModule():
    global mod,P,D,S
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    mod = plugin("touchproof",tmp.name)
    P,D,S = mod.P,mod.D,mod.S


class Geometry(unittest.TestCase):
    def test_page_alignment_covers_each_document_exactly_once(self):
        for n in range(1,14):
            for m in range(1,14):
                order = P.Sequence((n,m))
                for i in range(n):
                    for j in range(m):
                        shifted = order.paired(i,j)
                        self.assertEqual(shifted.pages,(i,j))
                        self.assertEqual(shifted.reset().pages[0],i)
                        first = shifted.advance(-999)
                        last = shifted.advance(999)
                        self.assertEqual(first.advance(-1),first)
                        self.assertEqual(last.advance(1),last)
                        rows = [P.Sequence((n,m),k,j-i).pages
                                for k in range(first.cursor,last.cursor+1)]
                        self.assertNotIn((None,None),rows)
                        self.assertEqual([a for a,b in rows if a is not None],list(range(n)))
                        self.assertEqual([b for a,b in rows if b is not None],list(range(m)))
        for value in ("-3","0","999","1.0","X","3个","1e9","７"):
            with self.assertRaises(ValueError):
                mod.choose.page_number(value,200)
        self.assertEqual(mod.choose.page_number(" 023 ",50),22)
        for wrong in (None,True,12.,-1,5):
            with self.assertRaises(ValueError):
                P.Sequence((5,6)).paired(wrong,1)

    def test_viewport_and_hit_locations_are_shared_on_all_screen_aspects(self):
        rand = random.Random(650)
        for k in range(4500):
            size = 122,rand.uniform(75,312)
            z = rand.choice(P.LEVELS)
            cam = P.Camera.at(z,(rand.random(),rand.random()))
            p = (rand.random(),rand.random())
            expected = tuple(c+(q-.5)/z for c,q in zip(cam.center,p))
            for w,h in ((800,1136),(2440,1090),(706,450)):
                vp = P.fit(size,(12,87,w-24,h-147))
                whole = cam.frame(vp)
                point = P.local(whole,P.screen(vp,p))
                self.assertLess(math.dist(point,expected),1.e-10)
                for l,t in ((0,0),(1,1)):
                    rel = P.local(whole,P.screen(vp,(l,t)))
                    self.assertLess(math.dist(rel,tuple(c+(l-.5)/z for c in cam.center)),1.e-10)
                next_cam = cam.scale(cam.level(),p)
                projected = P.local(next_cam.frame(vp),P.screen(vp,p))
                self.assertLess(math.dist(projected,point),1.e-10)
            self.assertEqual(cam.scale(1),P.Camera())
            self.assertEqual(cam.move(100,100),P.Camera.at(z,(0,0)))
        self.assertEqual(len(P.panes((1,1,900,1100),1.5)),2)

    def test_fails_closed_on_unknown_or_unsafe_output(self):
        self.assertIsNotNone(P.targets(LAYOUT))
        for value in (None,{},dict(LAYOUT,primary=20),dict(LAYOUT,tablet=37),
                      dict(LAYOUT,mirrored=True),dict(LAYOUT,drawing=1),
                      dict(LAYOUT,pen_area={"view":(1,1,1,1)}),
                      dict(LAYOUT,screens=LAYOUT["screens"]*2)):
            self.assertIsNone(P.targets(value))
        for patch in (dict(builtin=True),dict(visible=(0,0,782,700)),dict(rotation=45),
                      dict(visible=(-1704,0,669,500)),dict(visible=(-1704,0,900,449)),
                      dict(frame=(0,0,1704,1136),visible=(0,0,1704,1110))):
            value = copy.deepcopy(LAYOUT)
            value["screens"][1].update(patch)
            self.assertIsNone(P.targets(value),patch)



class DocumentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_photo_and_pdf_inputs_are_immutable_even_after_replacement(self):
        for blob,kind,size in ((pdf(),"pdf",(240,120)),(image(),"image",(120,80)),
                     (image("public.jpeg",orientation=6),"image",(80,120))):
            p = self.root/"paper"
            p.write_bytes(blob)
            doc = S.read(p)
            self.assertEqual(doc.title,"paper")
            self.assertEqual(p.read_bytes(),blob)
            p.write_bytes(b"")
            self.assertEqual((doc.kind,doc.sizes[0]),(kind,size))
            ctx = bitmap(*size)
            doc.draw(ctx,0,(0,0,*size))
            self.assertGreater(len(set(pixels(ctx))),1)
            self.assertEqual(D.analyze((doc,doc),(0,0)).total,0)
            self.assertEqual(p.read_bytes(),b"")

    def test_bad_documents_and_links(self):
        p = self.root/"doc"
        for blob in (b"",b"something.bin",image()[:-5],pdf(range(S.MAX_PAGES+1)),
                     pdf((0,),crop="0 0 0.0001 1000"),b"\x89PNG\r\n\x1a\nHELLO"):
            p.write_bytes(blob)
            with self.assertRaises(ValueError):
                S.read(p)
        with p.open("wb") as f:
            f.truncate(S.MAX_FILE+1)
        with self.assertRaises(ValueError):
            S.read(p)
        p.write_bytes(pdf())
        alias = self.root/"alias"
        alias.symlink_to(p)
        queue = self.root/"pipe"
        os.mkfifo(queue)
        for bad in (alias,queue,self.root,self.root/"missing"):
            with self.assertRaises(ValueError):
                S.read(bad)

    def test_off_origin_crop_and_rotation_in_overlay(self):
        plain = self.root/"a.pdf"
        edit = self.root/"b.pdf"
        blob = pdf()
        plain.write_bytes(blob)
        edit.write_bytes(blob.replace(b"1 0 0 rg",b"0 1 0 rg"))
        docs = [S.read(plain),S.read(edit)]
        for i,(x,y) in enumerate(((20,20),(20,220),(220,100),(100,20))):
            w,h = map(int,docs[0].sizes[i])
            result = D.analyze(docs,(i,i),edge=240)
            self.assertEqual(result.total,1,result)
            self.assertTrue(P.contains(result.regions[0],(x/w,y/h)),result)
            self.assertEqual(result.pixels,400)
            ctx = bitmap(w,h)
            docs[0].draw(ctx,i,(0,0,w,h))
            self.assertEqual(pixel(pixels(ctx),(w,h),(x,y))[:3],(255,0,0))
            ctx = bitmap(w,h)
            Q.CGContextDrawImage(ctx,((0,0),(w,h)),result.overlay)
            data = pixels(ctx)
            self.assertEqual(pixel(data,(w,h),(x,y))[-1],207)
            self.assertEqual(pixel(data,(w,h),(w-x,h-y))[-1],0)
            for zoom in (1.,2.,4.,8.):
                cam = P.Camera.at(zoom,(x/w,y/h))
                area = cam.frame((0,0,w,h))
                point = P.screen(area,(x/w,y/h))
                ctx = bitmap(w,h)
                docs[1].draw(ctx,i,area)
                self.assertEqual(pixel(pixels(ctx),(w,h),point)[:3],(0,255,0))

    def test_random_thresholds_and_bounded_navigation(self):
        rng = random.Random(2026)
        for n in (0,1,2,103,10007):
            data = rng.randbytes(n*4)
            for _,threshold in D.LEVELS:
                mask = D.differences(data,threshold)
                self.assertEqual(mask,bytes(int(max(data[k:k+3])>threshold) for k in range(0,n*4,4)))
        w = h = 1000
        mask = bytearray(w*h)
        for x in range(1,w,3*D.TILE):
            for y in range(1,h,3*D.TILE):
                mask[x+y*w] = 1
        boxes,n = D.outlines(mask,w,h)
        self.assertGreater(n,D.LIST_LIMIT)
        self.assertEqual(len(boxes),D.LIST_LIMIT)
        for x,y,width,height in boxes:
            self.assertTrue(0<=x<x+width<=1.00001)
            self.assertTrue(0<=y<y+height<=1.00001)
        self.assertTrue(P.contains(boxes[0],(.001,.999)))
        for bad in (True,0,10240,14.):
            with self.assertRaises(ValueError):
                D.dimensions((110,200),bad)
        for missing in ((None,0),(0,None),(-1,0),(4,4)):
            with self.assertRaises(ValueError):
                D.analyze(S.practice_pair(),missing)

    def test_page_filter_retains_unpaired_pages_but_no_old_markers(self):
        a = self.root/"a.pdf"
        b = self.root/"b.pdf"
        a.write_bytes(pdf((0,90,180,270)))
        b.write_bytes(pdf((270,0,90,180,270,0)))
        s = P.Session((S.read(a),S.read(b)))
        s.navigate(s.order.paired(0,1))
        ix = D.PageFilter(s)
        self.assertFalse(ix.first())
        while not ix.complete:
            ix.step(s)
        self.assertEqual((ix.hits,ix.total,ix.missing),([-1,4],6,2))
        self.assertEqual(ix.first().pages,(None,5))
        self.assertEqual(ix.nearby(ix.first(),-1).pages,(None,0))
        self.assertEqual(ix.nearby(ix.first(),1),ix.first())
        invalid = D.PageFilter(s)
        s.sensitivity = 0
        with self.assertRaises(ValueError):
            invalid.step(s)
        invalid = D.PageFilter(s)
        s.navigate(s.order.reset())
        with self.assertRaises(ValueError):
            invalid.step(s)


    def test_blank_pages_discard_previous_overlay_and_location(self):
        s = P.Session(S.practice_pair())
        s.found = D.Findings(None,((.08,.1,.07,.05),(.69,.9,.08,.07)),2,4)
        s.mode = P.DIFF
        s.choose_region(-1)
        self.assertEqual(s.selected,1)
        s.choose_region(1)
        self.assertEqual(s.selected,0)
        self.assertTrue(s.camera.zoom>1)
        s.marker = (.1,.1)
        self.assertTrue(s.navigate(s.order.advance(1)))
        self.assertFalse(s.marker or s.found or s.selected is not None)
        self.assertEqual(s.camera,P.Camera())
        self.assertEqual(s.mode,P.DIFF)


if __name__=="__main__":
    unittest.main()
