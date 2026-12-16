#!/usr/bin/env python3
"""Calibrate against known projective ground truth. No screen or clipboard."""
from dataclasses import replace
import math
import random
import tempfile
import unittest

from preview_test_support import plugin


def setUpModule():
    global m,G,S,Plane
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    m = plugin("touchmeasure",tmp.name)
    G,S,Plane = m.G,m.S,m.G.Plane


class PlaneCheck(unittest.TestCase):
    def test_original_exercise(self):
        p = S.tilted()
        self.assertEqual([G.reading(i,p.scale)[0] for i in p.items],
                         ["2400 cm²","240 cm²","24 cm","90°"])
        self.assertEqual(G.reading(p.chosen,p.scale)[1],"周长 64 cm")
        self.assertTrue(p.locked(1))
        p.selected = 1
        with self.assertRaises(ValueError):
            p.remove()
        with self.assertRaises(ValueError):
            p.revise(S.QUAD[1:]+S.QUAD[:1])
        previous = p.scale
        p.reset_scale()
        self.assertNotEqual(G.reading(p.items[-1],None)[0],"90°")
        p.apply_plane(p.propose(".6",".4","m"))
        self.assertEqual(G.reading(p.items[1],p.scale),("0.024 m²","周长 0.64 m"))
        p.history()
        self.assertFalse(p.scale)
        p.history()
        self.assertEqual(p.scale,previous)
        self.assertEqual(p.items[0].points,S.QUAD)
        p.history(True)
        p.history(True)
        self.assertEqual(p.scale.unit,"m")

    def test_synthetic_lenses(self):
        # The fixture uses a camera with a known denominator. Recover lengths
        # using only four projected corners, without exposing the matrix.
        rng = random.Random(120721)
        distances = []
        for n in range(3000):
            width,height = rng.uniform(10,90),rng.uniform(10,80)
            yaw,pitch = rng.uniform(-.24,.36),rng.uniform(-.14,.28)
            shear = rng.uniform(-.07,.07)
            mirror = 1 if n%2 else -1
            theta = rng.uniform(-math.pi,math.pi)
            cos,sin = math.cos(theta),math.sin(theta)
            def observed(u,v):
                d = 1+yaw*u+pitch*v
                x = (640*(u-.5)+shear*580*(v-.5))*mirror/d
                y = 420*(v-.5)/d
                return 1300+x*cos-y*sin,1100+x*sin+y*cos
            quad = tuple(observed(u,v) for u,v in ((0,0),(1,0),(1,1),(0,1)))
            plane = Plane.build(1,quad,width,height,"m")
            pts = [(rng.random(),rng.random()) for _ in range(9)]
            projected = tuple(observed(u,v) for u,v in pts)
            expected = tuple((u*width,(1-v)*height) for u,v in pts)
            distances.extend(math.dist(q,p) for q,p in zip(plane.points(projected),expected))
            for item,k in (("angle",3),("area",4),("line",2),("path",9)):
                reference = G.Figure(1,item,expected[:k])
                warped = replace(reference,points=projected[:k])
                self.assertTrue(math.isclose(G.quantities(warped,plane)[0],G.quantities(reference,None)[0],
                                             rel_tol=1.e-8,abs_tol=1.e-8))
            for u,v in ((-.001,.2),(.3,1.01),(.5,-.03),(1.09,.9)):
                with self.assertRaises(ValueError):
                    plane.normalized(observed(u,v))
        self.assertLess(max(distances),1.e-8)
        print(f"{len(distances)} internal points, max error {max(distances):.2e} m (synthetic)")

    def test_reject_degenerate_and_extrapolation(self):
        for quad in (S.QUAD[:3],S.QUAD*2,(S.QUAD[0],)*4,
                     ((50,300),(400,300),(200,250),(30,20)),
                     ((10,10),(410,300),(410,10),(10,300)),
                     ((200,200),(240,200),(420,10),(10,10)),
                     ((10,10),(100,11),(300,10),(22,13)),
                     ((0,0),(0,23),(40,23),(40,0)),
                     ((0,0),(25,400),(math.nan,700),(800,35))):
            with self.assertRaises(ValueError,msg=quad):
                Plane.build(22,quad,60,40,"cm")
        plan = S.tilted()
        before = plan._state()
        for p in ((0,0),(500,310),(623,50)):
            with self.assertRaises(ValueError):
                plan.add("line",(p,(356,199)))
            with self.assertRaises(ValueError):
                plan.revise((p,(356,199),(413,208),(184,231)))
        self.assertEqual(plan._state(),before)
        plan.reset_scale()
        plan.selected = 1
        for a,b,u in ((".01",99999,"m"),(True,1,"cm"),(1,1,"ft"),(0,"1","m"),(3,"inf","mm")):
            with self.assertRaises(ValueError):
                plan.propose(a,b,u)
        good = plan.propose("60","40","cm")
        plan.add("line",((180,212),(65,337)))
        with self.assertRaises(ValueError):
            plan.apply_plane(good)
        plan.selected = 1
        with self.assertRaisesRegex(ValueError,"第 5 项"):
            plan.propose("60","40","cm")
        self.assertIsNone(plan.scale)

    def test_tabular_segments_and_report(self):
        sheet = S.tilted()
        rect = sheet.plane
        def points(*pairs):
            return [rect.observed(x/60,y/40) for x,y in pairs]
        sheet.add("area",points((0,0),(9,0),(9,4),(0,4)))
        sheet.add("path",points((0,0),(3,4),(3,9)))
        report = G.report(sheet.items,sheet.scale,True)
        self.assertIn("5\t面积\t36\tcm²\t26",report)
        self.assertIn("合计\t面积\t276\tcm²",report)
        self.assertIn("合计\t线段和折线\t34\tcm",report)
        self.assertIn("6\t第 2 段\t5\tcm",report)
        self.assertIn("四角定标 #1 = 60 × 40 cm",report)
        self.assertNotIn("60.0",report)
        self.assertNotIn("纳入基准",report)

    def test_pointer_avoids_screen_axis_snap(self):
        session = S.Session(S.tilted())
        session.pointer("begin",(24,12))
        session.pointer("end",(24,12))
        self.assertTrue(session.notice and not session.pending)
        self.assertEqual(session._snap((400,205),8,(300,200)),(400,205))
        self.assertEqual(session._snap((127,310),8),S.QUAD[0])
        session.pointer("begin",(250,140))
        session.pointer("move",(610,16))
        self.assertEqual(session.readout()[0],"待调整")
        session.pointer("end",(610,16))
        self.assertEqual(len(session.plan.items),4)


if __name__=="__main__":
    unittest.main()
