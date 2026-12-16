"""Reference lengths and fake display arrangements only. No call requests a mode change."""
import copy
import math
import random
import unittest

from selftest_scale_compare import TARGET,OPTIONS,mode,D
from preview_test_support import LAYOUT
import dptouch_same_size as M


def layout(turn=0):
    l = copy.deepcopy(LAYOUT)
    l.update(tablet=17,drawing=17,rotation=turn)
    w,h = (1136,1704) if turn in (90,270) else (1704,1136)
    l["screens"][1].update(id=17,rotation=turn,frame=(-w,0,w,h),visible=(-w,0,w,h-26))
    return l


class Size(unittest.TestCase):
    def setUp(self):
        self.plan = D.comparison(TARGET,OPTIONS[0],OPTIONS)
        self.pair = M.pair(self.plan,layout())
        self.assertIsNotNone(self.pair)
        self.session = M.Session(self.plan,self.pair)

    def test_identical_length_and_guard(self):
        s = self.session
        self.assertIsNone(s.suggestion())
        self.assertIsNone(s.forward(self.plan,self.pair))
        s.adjust(0,228)
        s.adjust(1,284)
        self.assertAlmostEqual(s.ratio(self.plan.choices[4]),1.)
        s.locked[1] = True
        s.adjust(1,17)
        self.assertEqual(s.span,[228,284])
        self.assertIsNone(s.suggestion())
        s.locked[0] = True
        self.assertEqual(s.suggestion(),self.plan.choices[4])
        self.assertIn("比主屏小",M.delta(s.ratio(self.plan.current)))
        self.assertEqual(s.forward(self.plan,self.pair),self.plan.choices[4])
        self.assertIsNone(s.forward(None,self.pair))
        self.assertIsNone(s.forward(self.plan,None))
        for target in (dict(TARGET,serial=89),dict(TARGET,rotation=180)):
            self.assertIsNone(s.forward(D.comparison(target,mode(),OPTIONS),self.pair))
        self.assertIsNone(s.forward(D.comparison(TARGET,mode(),OPTIONS[::-1]),self.pair))
        changed = layout()
        changed["screens"][0]["visible"] = (0,0,1300,850)
        self.assertIsNone(s.forward(self.plan,M.pair(self.plan,changed)))
        sim = M.Session(D.DEMO)
        sim.locked = [True]*2
        self.assertIsNone(sim.forward(D.DEMO,None))

    def test_no_improvement_and_refresh(self):
        s = self.session
        s.locked = [True,True]
        s.span = [256,256]
        self.assertEqual(s.suggestion(),self.plan.current)
        self.assertIsNone(s.forward(self.plan,self.pair))
        self.assertIn("无需",s.note())
        s = M.Session(D.comparison(TARGET,mode(),[OPTIONS[1],OPTIONS[2],OPTIONS[3]]))
        s.locked = [True,True]
        self.assertEqual(s.suggestion().hz,120)
        self.assertTrue(s.can_filter)
        self.assertIn("刷新率",s.note())
        s.keep = True
        self.assertEqual(s.suggestion().hz,60)
        self.assertEqual(s.suggestion().w,1536)
        self.assertFalse(M.Session(D.comparison(TARGET,mode(rate=0),OPTIONS)).can_filter)
        self.assertFalse(M.Session(D.DEMO).can_filter)

    def test_reference_position_bounds(self):
        s = self.session
        for n in (None,False,{},math.nan,math.inf,-math.inf):
            s.adjust(0,n)
            s.adjust(n,85)
        self.assertEqual(s.span,list(M.DEFAULTS))
        s.adjust(0,-188)
        s.adjust(1,22333)
        self.assertEqual(s.span,[M.LO,M.HI])
        s.adjust(1,241.8)
        self.assertEqual(s.span[1],242)
        self.assertIn("主屏大",M.delta(1.047))
        self.assertIn("接近",M.delta(1.000001))

    def test_same_unit_and_theoretical_optimum(self):
        rng = random.Random(1309773)
        for _ in range(6000):
            plan = D.comparison(TARGET,rng.choice(OPTIONS),OPTIONS)
            s = M.Session(plan)
            s.span = [rng.randint(80,264),rng.randint(80,264)]
            s.locked = [True,True]
            s.keep = rng.choice((True,False))
            x,y = s.span
            choice = s.suggestion()
            # Geometry oracle for these synthetic 3:2 modes uses only horizontal points.
            error = lambda m: abs((x*plan.current.w)/(y*m.w)-1)
            options = [m for m in plan.choices if not (s.keep and plan.current.hz and m.hz!=plan.current.hz)]
            self.assertAlmostEqual(error(choice),min(map(error,options)),9)
            s.span = [2*x,2*y]
            self.assertEqual(s.suggestion(),choice)

    def test_only_recognized_unchanged_pair(self):
        for turn in (0,90,180,270):
            plan = D.comparison(dict(TARGET,rotation=turn),mode(),OPTIONS)
            data = layout(turn)
            source = M.pair(plan,data)
            self.assertEqual(source.turns,(0,turn))
            data["screens"].reverse()
            self.assertEqual(M.pair(plan,data),source)
        for patch in (dict(mirrored=True),dict(pen_area={"session":12}),dict(primary=17),
                      dict(primary=0),dict(tablet=47),dict(drawing=1),dict(rotation=90),
                      dict(screens=None),dict(screens=[{},{}]),dict(screens=layout()["screens"]+[{}])):
            self.assertIsNone(M.pair(self.plan,dict(layout(),**patch)))
        for patch in (dict(builtin=True),dict(rotation=90),dict(id=18),dict(frame=(-4,0,1704,1136)),
                      dict(frame=(-1704,0,1704,1135)),dict(visible=(-1704,0,520,309)),
                      dict(visible=(-1800,0,777,450)),dict(visible=(-1704,0,math.inf,900))):
            setup = layout()
            setup["screens"][1].update(patch)
            self.assertIsNone(M.pair(self.plan,setup))
        self.assertIsNone(M.pair(D.DEMO,layout()))


if __name__=="__main__":
    unittest.main()
