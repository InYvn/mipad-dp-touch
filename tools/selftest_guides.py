#!/usr/bin/env python3
"""Geometry and pixel checks for passive drafting without any displays or input."""
from dataclasses import replace
from itertools import product
import math
import random
import tempfile
import unittest

from preview_test_support import plugin
from selftest_touchtrace import bitmap,pixels,pixel,ink_layout


def setUpModule():
    global m,G,P,A
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    m = plugin("touchtrace",temp.name)
    G,P,A = m.Guides,m.Paint,m.Street


class Guides(unittest.TestCase):
    def test_take_real_edge_pairs(self):
        current = G.Guide(G.TWO)
        for vp,end,name in ((A.LEFT,108,"left"),(A.RIGHT,788,"right")):
            def segment(height):
                return tuple((x/900,y/600) for x,y in (A.at(vp,end,height),A.at(vp,A.POST,height)))
            lines = segment(A.ROOF),segment(A.BASE)
            for reverse in product((False,True),repeat=2):
                pick = tuple(line[::-1] if swap else line for line,swap in zip(lines,reverse))
                edited = current.estimate(pick)
                self.assertAlmostEqual(getattr(edited,name),vp/900)
                self.assertAlmostEqual(edited.height,A.HORIZON/600)
            d = G.Draft(current)
            d.sample = []
            d.trace(lines[0])
            self.assertEqual(d.now,current)
            d.trace(lines[1])
            self.assertIsNone(d.sample)
            self.assertEqual(d.now,current.estimate(lines))
            d.undo()
            self.assertEqual(d.now,current)
            d.undo(True)
            self.assertEqual(d.now,current.estimate(lines))
        v = current.change(G.ONE).estimate((((0.,0.),(1.,1.)),((0.,1.),(1.,0.))))
        self.assertEqual((v.center,v.height),(.5,.5))

    def test_unstable_edges(self):
        good = ((0.,0.),(.3,.6))
        for edge in (((0,.5),(.3,1.1)),((.1,.1),(.4,.701)),
                     ((0,0),(.01,.01)),((.1,0),(math.nan,1)),((3,1),(4,1.2))):
            with self.assertRaises(ValueError):
                G.Guide(G.ONE).estimate((good,edge))
        d = G.Draft(G.Guide(G.TWO))
        d.sample = []
        d.trace(good)
        d.trace(good)
        self.assertTrue(d.note and not d.stack and d.now==d.start and d.sample==[])
        d.trace(((0,0),(.01,0)))
        self.assertFalse(d.sample)
        self.assertEqual(d.now,d.start)
        self.assertIsNone(G.clip((0,1),(0,0),(10,10)))
        self.assertIsNone(G.clip((0,-1),(1,0),(10,10)))

    def test_geometry_and_coverage(self):
        rng = random.Random(3211)
        for _ in range(3200):
            size = (rng.randint(64,32768),rng.randint(64,32768))
            s = G.Guide(rng.randrange(1,5),rng.choice(G.SPACING))
            for key in s.handles():
                s = s.drag(key,(rng.uniform(-3,4),rng.uniform(-.1,1.1)))
            segments = G.lines(s,size)
            self.assertTrue(2<=len(segments)<=320)
            for style,p,q in segments:
                for point in (p,q):
                    self.assertTrue(all(0<=u<=v for u,v in zip(point,size)))
                    self.assertTrue(min(abs(a-b) for a,maxi in zip(point,size) for b in (0,maxi))<.00001)
                dx,dy = (b-a for a,b in zip(p,q))
                if s.mode==G.SQUARE:
                    self.assertLess(abs(dx*dy),1e-6)
                if s.mode==G.ISO and style in (G.LEFT,G.RIGHT) and abs(dx)>1e-5:
                    self.assertAlmostEqual(abs(dy/dx),1/math.sqrt(3),places=5)
                if s.mode in (G.ONE,G.TWO) and style in (G.LEFT,G.RIGHT):
                    vp = s.center if s.mode==G.ONE else (s.left if style==G.LEFT else s.right)
                    xx,yy = vp*size[0]-p[0],s.height*size[1]-p[1]
                    self.assertLess(abs(dx*yy-dy*xx)/max(1.,math.hypot(dx,dy)),.00001)
        self.assertLessEqual(G.lines.cache_info().currsize,24)

    def test_canvas_navigation_pixels(self):
        root = G.Guide(G.SQUARE,4,pin=(.5,.5),alone=True)
        for angle,level in product((0,90,180,270),(1,2,4)):
            size = (420,300)
            canvas = (1259,780)
            crop = (.5-.5/level,.5-.5/level,1/level,1/level)
            surface = m.G.Surface((0,0,*size),(46,28,314,230),canvas,angle,True,crop)
            context = bitmap(*size)
            P.composite(context,surface,A.STORE,m.G.Pose(),True,root)
            rgba = pixels(context)
            self.assertEqual(pixel(rgba,size,(2,152))[-1],0)
            self.assertEqual(pixel(rgba,size,(370,149))[-1],0)
            self.assertEqual(pixel(rgba,size,(222,26))[-1],0)
            self.assertEqual(pixel(rgba,size,(222,259))[-1],0)
            px,py = surface.project((.5*canvas[0],.5*canvas[1]))
            for y in (py+11,py+21,py+31):
                thickness = sum(pixel(rgba,size,(px+i,y))[-1]>24 for i in range(-4,5))
                self.assertIn(thickness,(2,3,4),(angle,level,thickness))
            context2 = bitmap(*size)
            P.composite(context2,surface,m.I.DEMO,m.G.Pose(180,90,True),False,root)
            self.assertEqual(pixels(context2),rgba)
            for mode in (G.ONE,G.TWO,G.ISO,G.SQUARE):
                ctx = bitmap(*size)
                P.guides(ctx,surface,replace(root,mode=mode))
                data = pixels(ctx)
                self.assertGreater(pixel(data,size,(px,py))[-1],100)
                self.assertEqual(pixel(data,size,(px,9))[-1],0)
                self.assertEqual(pixel(data,size,(36,py))[-1],0)
        for turn,angle,level in product((0,90,180,270),(0,90,180,270),(1,2,4)):
            d,_ = ink_layout(turn,angle,80,(25,41,1246,692),level,(.63,.38))
            surf = m.G.target(d)
            for s,p,q in G.lines(G.Guide(G.TWO),surf.size):
                for point in (p,q):
                    self.assertLess(math.dist(surf.unproject(surf.project(point)),point),1e-8)

    def test_guides_off_is_same_render(self):
        for level in (1,2,4):
            size = (430,256)
            crop = (0.,0.,1/level,1/level)
            area = m.G.Surface((0,0,*size),(5,5,420,246),(841,485),270,True,crop)
            a,b = bitmap(*size),bitmap(*size)
            P.render(a,area,m.I.DEMO,m.G.Pose(),True,.6)
            P.composite(b,area,m.I.DEMO,m.G.Pose(),True,G.Guide(),.6)
            self.assertEqual(pixels(a),pixels(b))


if __name__=="__main__":
    unittest.main()
