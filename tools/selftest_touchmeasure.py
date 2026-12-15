"""Planar math and pure tablet input. No live screens, files or system clipboard."""
import math
import random
import tempfile
import unittest
from unittest.mock import Mock

from preview_test_support import plugin,LAYOUT


def setUpModule():
    global M,G,S
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    M = plugin("touchmeasure",temp.name)
    G,S = M.G,M.S


class Geometry(unittest.TestCase):
    def test_practice(self):
        plan = S.example()
        self.assertEqual(G.reading(plan.chosen,plan.scale),("24 m²","周长 20 m"))
        self.assertTrue(plan.locked(1))
        self.assertFalse(plan.before)
        plan.selected = 1
        with self.assertRaises(ValueError):
            plan.remove()
        with self.assertRaises(ValueError):
            plan.revise(((0,0),(540,0)))
        plan.reset_scale()
        plan.calibrate("600","cm")
        self.assertEqual(G.reading(plan.items[-1],plan.scale),("240000 cm²","周长 2000 cm"))
        plan.history()
        self.assertIsNone(plan.scale)
        plan.history()
        self.assertEqual(plan.scale.unit,"m")
        plan.history(True)
        self.assertIsNone(plan.scale)

    def test_invalid_scale(self):
        plan = G.Plan((530,390))
        plan.add("line",((0,0),(12,0)))
        with self.assertRaises(ValueError):
            plan.calibrate("1","mm")
        plan.revise(((20,10),(65,10)))
        for val in ("-1","0","nan","inf"," 1e6","0.00001","1000000.1","=A1","\t","5,3","1.5.2","1..","１/４"):
            with self.assertRaises(ValueError):
                plan.calibrate(val,"m")
            self.assertIsNone(plan.scale)
        with self.assertRaises(ValueError):
            plan.calibrate(1,"mph")
        plan.calibrate(" .5 ","mm")
        self.assertEqual(plan.scale.length,.5)
        self.assertEqual(G.reading(plan.chosen,plan.scale),("0.5 mm",""))
        plan.clear()
        self.assertFalse(plan.items or plan.scale)
        plan.history()
        self.assertEqual(plan.chosen.no,plan.scale.no)
        self.assertEqual(G.number(.000001),"1e-06")

    def test_path_angle(self):
        plan = G.Plan((900,600))
        for pts,expected in (
            (((150,100),(100,100),(100,239)),90),
            (((120,120),(100,100),(0,100)),135),
            (((100,0),(100,100),(100,200)),180),
            (((100,0),(100,100),(100,50)),0),
            (((150,50),(100,100),(100,0)),45)):
            plan.add("angle",pts)
            self.assertEqual(G.reading(plan.chosen,None),(str(expected)+"°",""))
            plan.add("angle",tuple(reversed(pts)))
            self.assertEqual(G.reading(plan.chosen,None),(str(expected)+"°",""))
        plan.add("path",((0,0),(30,40),(54,40),(0,40)))
        self.assertEqual(G.reading(plan.chosen,None),("128 pt",""))
        with self.assertRaises(ValueError):
            plan.calibrate("2","m")

    def test_polygon(self):
        # Concavity, clockwise and counterclockwise winding, collinear continuation.
        pts = [(10,10),(40,10),(60,10),(60,30),(25,30),(25,55),(10,55)]
        for path in (pts,list(reversed(pts))):
            G.validate("area",path,(100,100))
            self.assertAlmostEqual(G.polygon_area(path),1375)
        for path in ([(0,0),(20,40),(10,60),(40,0)],
                     [(0,0),(20,0),(10,0),(10,10),(0,10)],
                     [(0,0),(20,0),(20,10),(0,0)],[(0,0),(10,0),(40,0)],
                     [(0,0),(60,0),(60,40),(10,0),(0,40)]):
            with self.assertRaises(ValueError):
                G.validate("area",path,(100,100))

    def test_malformed_geometry(self):
        for point in ((-1,3),(40,41),(0,0),(math.nan,20),(math.inf,1),(2,0)):
            with self.assertRaises(ValueError):
                G.validate("line",((0,0),point),(40,40))
        for kind in ("x","path","line","area","angle"):
            with self.assertRaises(ValueError):
                G.validate(kind,((0,0),),(500,600))
        for dim in ((31,200),(200,math.inf),(200,200,200)):
            with self.assertRaises(ValueError):
                G.Plan(dim)

    def test_metric_invariants(self):
        rng = random.Random(118)
        for _ in range(1200):
            a,b = rng.uniform(40.,260.),rng.uniform(40.,180.)
            t = rng.uniform(-math.pi,math.pi)
            def rotate(x,y):
                return (530+x*math.cos(t)-y*math.sin(t),490+x*math.sin(t)+y*math.cos(t))
            points = tuple(rotate(x,y) for x,y in ((0,0),(a,0),(a,b),(0,b)))
            plan = G.Plan((1080,980))
            plan.add("line",points[:2])
            plan.calibrate("10","m")
            plan.add("area",points)
            area,u,p = G.quantities(plan.chosen,plan.scale)
            self.assertEqual(u,"m²")
            self.assertAlmostEqual(area,100*b/a,places=7)
            self.assertAlmostEqual(p,20*(1+b/a),places=7)
            self.assertAlmostEqual(G.angle_radians(points[:3]),math.pi/2)
            self.assertLess(G.segment_distance(rotate(a/3,0),*points[:2]),1.e-9)
            self.assertTrue(G.intersects(points[0],points[2],points[1],points[3]))

    def test_tabular(self):
        p = S.example()
        p.add("line",((1,0),(81,0)))
        p.add("path",((3,0),(3,160),(83,160)))
        p.add("area",((10,20),(90,20),(90,100),(10,100)))
        report = G.report(p.items,p.scale)
        for value in ("合计\t线段和折线\t8\tm","合计\t面积\t28\tm²",
                      "3\t第 4 段\t4\tm","5\t第 1 段\t4\tm","6\t面积\t4\tm²\t8\tm"):
            self.assertIn(value,report)
        self.assertNotIn("练习图",report)
        fake = Mock()
        with self.assertRaises(ValueError):
            M.publish("",fake)
        fake.prepareForNewContentsWithOptions_.assert_not_called()
        with self.assertRaises(ValueError):
            G.report((),None)


def tap(s,p):
    s.pointer("begin",p)
    s.pointer("end",p)


def drag(s,a,b):
    s.pointer("begin",a)
    s.pointer("move",b)
    s.pointer("end",b)


class Input(unittest.TestCase):
    def setUp(self):
        self.p = G.Plan((660,460))
        self.s = S.Session(self.p)

    def test_drag_cancel(self):
        s = self.s
        drag(s,(30,30),(193,32))
        self.assertEqual(self.p.chosen.points,((30,30),(193,30)))
        tap(s,(38,29))
        self.assertEqual(s.pending,((30,30),))
        tap(s,(400,11))
        self.assertEqual(len(self.p.items),2)
        s.pointer("begin",(15,13))
        s.pointer("move",(50,100))
        s.abort()
        s.pointer("end",(50,100))
        self.assertEqual(len(self.p.items),2)
        s.pointer("begin",(20,40))
        s.pointer("move",(math.inf,10))
        self.assertIsNone(s.origin)
        tap(s,(-30,2))
        self.assertFalse(s.pending)
        s.command("snap")
        drag(s,(38,33),(200,37))
        self.assertEqual(self.p.chosen.points,((38,33),(200,37)))

    def test_draft(self):
        s = self.s
        s.command("area")
        a,b,c,d = (30,40),(90,40),(90,80),(30,80)
        for pt in (a,c,b,d):
            tap(s,pt)
        self.assertTrue(s.closable)
        s.command("finish")
        self.assertIn("交叉",s.notice)
        self.assertFalse(s.plan.items)
        for _ in range(3):
            s.command("step")
        for pt in (b,c,d,a):
            tap(s,pt)
        self.assertEqual(s.readout(),("2400 pt²","周长 200 pt"))
        s.command("edit")
        tap(s,c)
        before = s.plan.items
        drag(s,c,(60,20))
        self.assertIs(before,s.plan.items)
        self.assertTrue(s.notice)
        drag(s,(60,40),(820,72))
        self.assertEqual(max(x for x,y in self.p.chosen.points),660)
        s.command("undo")
        self.assertEqual(s.plan.items,before)

    def test_snap_and_nudge(self):
        s = self.s
        drag(s,(10,20),(85,20))
        s.command("edit")
        tap(s,(9,19))
        self.assertEqual(s.focus,(10,20))
        s.command("up")
        self.assertEqual(s.focus,(10,21))
        s.plan.calibrate("1","cm")
        self.assertIsNone(s.focus)
        s.command("down")
        self.assertEqual(s.plan.chosen.points[0],(10,21))
        s.command("undo")
        s.command("undo")
        self.assertEqual(s.plan.chosen.points[0],(10,20))
        s.command("redo")
        self.assertEqual(s.focus,(10,21))

    def test_limits_and_undo(self):
        s = self.s
        s.command("path")
        for i in range(33):
            tap(s,(i*15,50))
        self.assertEqual(len(s.pending),G.MAX_POINTS)
        self.assertIn("32",s.notice)
        s.command("finish")
        s.set_tool("line")
        for i in range(32):
            drag(s,(20,80),(170,80))
        self.assertEqual(len(s.plan.items),32)
        self.assertIn("32",s.notice)
        for _ in range(80):
            s.command("delete")
            drag(s,(60,190),(175,212))
            self.assertLessEqual(len(s.plan.before),G.HISTORY)
        s.command("undo")
        self.assertTrue(s.plan.after)
        s.command("delete")
        self.assertFalse(s.plan.after)

    def test_mapping(self):
        self.assertEqual(S.pair(LAYOUT)[1]["id"],20)
        for layout in (None,dict(LAYOUT,mirrored=True),dict(LAYOUT,pen_area={"session":1}),
                       dict(LAYOUT,drawing=1),dict(LAYOUT,primary=20),
                       dict(LAYOUT,screens=LAYOUT["screens"]*2)):
            self.assertIsNone(S.pair(layout))
        rng = random.Random(918)
        for _ in range(3000):
            size = (rng.uniform(490.,4000.),rng.uniform(350.,2950.))
            t = S.frame(size,(520,310))
            p = rng.random()*size[0],rng.random()*size[1]
            q = S.project(p,t)
            self.assertTrue(0<=q[0]<=520 and 0<=q[1]<=310)
            self.assertLess(math.dist(p,S.local(q,t)),1.e-9)

    def test_sequence(self):
        rng = random.Random(117)
        s = self.s
        for _ in range(6500):
            cmd = rng.choice(["edit","snap","area","line","angle","path","step","finish",
                              "undo","redo","up","delete","clear"]+["draw"]*11)
            if cmd=="draw":
                a,b = [(rng.randrange(661),rng.randrange(461)) for _ in range(2)]
                if rng.random()<.55:
                    tap(s,a)
                else:
                    drag(s,a,b)
            else:
                s.command(cmd)
            s.hint
            s.readout()
            self.assertLessEqual(len(s.pending),G.MAX_POINTS)
            self.assertFalse(s.origin)
            self.assertLessEqual(len(s.plan.items),G.MAX_ITEMS)
            self.assertTrue(not s.plan.items or s.plan.chosen or s.plan.selected is None)
            for item in s.plan.items:
                G.validate(item.kind,item.points,s.plan.size)


if __name__=="__main__":
    unittest.main()
