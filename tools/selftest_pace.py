"""Compare aggregated public timing against a separate per-interval oracle."""
import itertools
import math
import random
import tempfile
import unittest
from unittest.mock import Mock

from preview_test_support import plugin


def setUpModule():
    global m,P
    root = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(root.cleanup)
    m = plugin("touchstage",root.name)
    P = m.Pace


class Pace(unittest.TestCase):
    def test_performance_clock(self):
        c = P.Session()
        self.assertEqual(c.display(10229),("2:50:29",None))
        c.adjust(600)
        self.assertEqual(c.minutes,180)
        c.adjust(-169)
        self.assertEqual(c.display(20.8),("余 10:40",None))
        self.assertEqual(c.display(595.5),("余 01:05","soon"))
        self.assertEqual(c.display(660),("余 00:00","soon"))
        self.assertEqual(c.display(732.5),("超时 01:12","late"))
        c.adjust(-50)
        self.assertEqual(c.minutes,0)
        self.assertRaises(ValueError,c.report)

    def test_mixed_timeline(self):
        # The test clock advances 100,000 times without touching a system clock.
        r = random.Random(6738)
        now = [0.]
        timer = m.S.Timer(lambda:now[0])
        for _ in range(100):
            model = P.Session()
            timer.pause()
            timer.reset()
            last,active = None,False
            totals = {}
            for i in range(1000):
                if r.random()<.14:
                    timer.toggle()
                    active = not active
                key = r.choice((("PDF",r.randint(1,13)),("白板",r.randint(1,4)),P.BLACK))
                held = r.choice((True,False))
                model.sync(timer.elapsed(),(key,held))
                delta = r.randrange(30)/4
                now[0] += delta
                if active and delta:
                    v = totals.setdefault(key,[0,0,0])
                    v[0] += delta
                    v[1] += key!=last
                    v[2] += delta if held and key!=P.BLACK else 0
                    last = key
            timer.pause()
            model.sync(timer.elapsed(),(("PDF",1),False))
            self.assertEqual(model.current,{k:P.Use(*v) for k,v in totals.items()})
            self.assertEqual(list(model.current),list(totals))
            self.assertEqual(model.total(),timer.elapsed())
            self.assertEqual(model.rows(True)[0].current.seconds,max(v[0] for v in totals.values()))

    def test_two_rounds_and_private_content(self):
        s = P.Session()
        x,y = ("PDF",1),("白板",2)
        s.sync(0,(x,False))
        s.sync(10,(x,True))
        s.sync(20,(P.BLACK,False))
        s.sync(30,(y,False))
        s.sync(54,(y,False))
        s.next_round()
        s.next_round()
        s.sync(0,(x,False))
        s.sync(15,(("PDF",3),False))
        s.sync(36,(x,False))
        for value in (math.nan,math.inf,-1):
            s.sync(value,(x,False))
        self.assertEqual((s.total(True),s.total()),(54,36))
        self.assertEqual([r.key for r in s.rows()],[x,("PDF",3),P.BLACK,y])
        self.assertEqual(s.rows()[0].previous,P.Use(20,1,10))
        text = s.report()
        self.assertIn("PDF\t1\t15.00\t1\t0.00\t20.00\t1\t10.00",text)
        self.assertNotIn("白板\t2\t24",text)
        self.assertIn("合计\t\t36.00\t\t\t54.00",text)
        s.next_round()
        self.assertEqual(s.total(True),36)
        self.assertNotIn("白板\t2",s.report())
        ctl = Mock(live=True,blank=False,held=None)
        ctl.output.return_value = Mock(index=9,whiteboard=False,path="private name",title="private")
        self.assertEqual(P.scene(ctl),(("PDF",10),False))
        ctl.blank,ctl.held = True,object()
        self.assertEqual(P.scene(ctl),(P.BLACK,False))

    def test_bounds_and_maximum_gaps(self):
        for w,h in itertools.product((650,660,820,936,1205,2300),(490,551,820,1020,1800)):
            x,width,top,n,frames = m.PaceUI.geometry(w,h)
            self.assertGreaterEqual(n,3)
            self.assertGreaterEqual(top-38*n,103)
            for key,(a,b,r,t) in frames.items():
                self.assertTrue(a>=0 and b>=0 and a+r<=w and b+t<=h)
                for other,(u,v,k,l) in frames.items():
                    self.assertTrue(key==other or a+r<=u or b+t<=v or u+k<=a or v+l<=b)
        model = P.Session()
        for i in range(600):
            model.sync(i,(("PDF",i+1) if i<500 else ("白板",i-499),False))
        model.sync(600,(P.BLACK,False))
        self.assertEqual(len(model.rows()),600)
        self.assertLess(len(model.report()),30000)
        order = tuple(range(0,500,2))+tuple(range(499,0,-2))
        self.assertEqual(m.O.parse(m.O.describe(order),500),order)


if __name__=="__main__":
    unittest.main()
