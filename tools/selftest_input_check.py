"""Checks a synthetic input path with the event-posting boundary intercepted."""
from dataclasses import replace
import itertools
import random
import unittest
from unittest.mock import patch

from selftest_digitizer import E,H,Q,BOTH

C = E.CHECK
LAYOUT = {"primary":11,"drawing":22,"tablet":22,"mirrored":False,"screens":[
    dict(id=11,builtin=True,frame=(0,0,1920,1080),visible=(0,31,1920,1027),rotation=0),
    dict(id=22,builtin=False,frame=(-1704,-28,1704,1136),visible=(-1672,10,1660,1066),rotation=0)]}
COOKIES = {100*i+j:(i,key) for i in range(10) for j,key in enumerate(("tip","inr","x","y"),1)}
SOURCE = C.Source(C.screen(LAYOUT),100.,"native",C.MAP.PanelMap(),99,tuple(COOKIES.items()),44)


def norm(screen,local,angle=0):
    x,y,w,h = screen.frame
    a,b,_,d = screen.visible
    p = (local[0]-x+a)/w,(local[1]-b-d+y+h)/h
    return C.MAP.PanelMap((-angle)%360).point(*p)


def snapshot(taps):
    return C.Snapshot(tuple(taps),(),0.,0,0)


class Checks(unittest.TestCase):
    def test_source_and_insets(self):
        for bad in (None,{},dict(LAYOUT,mirrored=True),dict(LAYOUT,pen_area={"size":(1,2)}),
                    dict(LAYOUT,drawing=11),dict(LAYOUT,screens=LAYOUT["screens"]*2),
                    dict(LAYOUT,screens=[dict(LAYOUT["screens"][1],rotation=45)]),
                    dict(LAYOUT,screens=[dict(LAYOUT["screens"][1],visible=(-1704,0,1704,1136))])):
            self.assertIsNone(C.screen(bad))
        self.assertEqual(SOURCE.slots,10)
        self.assertTrue(replace(SOURCE,touch=0).blocker(C.GRID))
        self.assertTrue(replace(SOURCE,pen=0).blocker(C.PEN))
        self.assertTrue(replace(SOURCE,cookies=SOURCE.cookies[:4]).blocker(C.PAIR))
        self.assertFalse(SOURCE.blocker(C.PEN))

    def test_expected_points_and_wrong_orientation_are_distinct(self):
        rng = random.Random(378)
        for w,h in ((1704,1136),(1136,1704),(768,512),(960,1440),(512,2880)):
            for layout in range(0,360,90):
                screen = C.Screen(22,(-w,75,w,h),(-w+5,81,w-21,h-39),layout)
                for angle in range(0,360,90):
                    for raw in range(0,360,90):
                        src = replace(SOURCE,mode="legacy",screen=screen,mapping=C.MAP.PanelMap(angle))
                        check = C.Exercise(src,C.GRID)
                        points = [norm(screen,(x+rng.uniform(-4,4),y+rng.uniform(-4,4)),raw)
                                  for x,y in screen.targets]
                        check.observe(snapshot(points))
                        for p in check.targets:
                            check.click(p)
                        result = check.result()
                        self.assertTrue(check.complete)
                        if raw==angle:
                            self.assertTrue(result.complete,result)
                        else:
                            self.assertFalse(result.complete)
                            self.assertIn(f"{raw}°",result.advice,result)

    def test_window_delivery_is_separate_and_partial_is_inconclusive(self):
        e = C.Exercise(SOURCE,C.GRID)
        goals = [norm(SOURCE.screen,t) for t in e.targets]
        e.observe(snapshot(goals[:5]))
        self.assertIn("5/9",e.result().detail)
        e.observe(snapshot(goals[5:]+goals))
        self.assertTrue(e.complete)
        self.assertIn("未见窗口点击",e.result().title)
        self.assertFalse(e.result().complete)
        for p in e.targets:
            e.click(p)
        self.assertTrue(e.result().complete)
        e.raw[2] = (.5,.5)
        self.assertFalse(e.result().complete)
        e.raw = [(.5,.5)]*9
        self.assertIn("偏离",e.result().title)
        e = C.Exercise(replace(SOURCE,mapping=C.MAP.PanelMap(0,(.1,.1,.8,.8))),C.GRID)
        e.observe(snapshot([(.05,.5)]))
        self.assertFalse(e.raw)
        self.assertIn("范围",e.message)

    def test_misplaced_duplicate_and_mouse_only_clicks(self):
        e = C.Exercise(SOURCE,C.GRID)
        for x,y in e.targets:
            e.click((x-50,y-37))
        self.assertFalse(e.complete or e.result().complete)
        e.observe(snapshot([norm(SOURCE.screen,t) for t in e.targets]))
        self.assertEqual(e.clicks,9)
        self.assertIn("窗口落点偏离",e.result().title)
        for _ in range(500):
            e.click((120,130))
        self.assertEqual(len(e.window_points),9)
        self.assertIn("次数偏多",e.result().title)
        self.assertFalse(e.result().complete)

    def test_pair_pressure_isolation_and_memory_cap(self):
        e = C.Exercise(SOURCE,C.PAIR)
        e.observe(C.Snapshot(((.8,.1),),((1,.3,.3),(2,.5,.6)),.45,2,0))
        self.assertFalse(e.complete)
        self.assertEqual(len(e.contacts),2)
        e.observe(C.Snapshot((),(),1.23,2,0))
        self.assertTrue(e.complete and e.result().complete)
        self.assertFalse(e.raw)
        e.pressure((0,0),1.)
        self.assertFalse(e.trail)
        e = C.Exercise(SOURCE,C.PEN)
        e.observe(snapshot([(.1,.1)]))
        for p in (0.,-1.,None,True,float("nan"),1.2):
            e.pressure((10,10),p)
        self.assertFalse(e.samples or e.raw or e.result().complete)
        for _ in range(1500):
            e.pressure((450,300),.36)
        self.assertEqual(len(e.trail),1000)
        self.assertFalse(e.result().complete)
        e.pressure((450,300),.03)
        e.pressure((450,300),.72)
        self.assertTrue(e.result().complete)
        self.assertEqual((e.low,e.high),(.03,.72))

    def test_plain_summary_contains_aggregates_only(self):
        self.assertEqual(C.summary(SOURCE,{}),"")
        s = replace(SOURCE,touch=89300495,pen=123991985,run=123456789.567)
        e = C.Exercise(s,C.GRID)
        e.observe(snapshot([(.785425,.151926)]))
        rows = {C.GRID:e.result(),"other":"do not copy"}
        report = C.summary(s,rows)
        for private in ("89300495","123991985","123456789","785425","151926","do not copy","cookies"):
            self.assertNotIn(private,report)
        self.assertIn("九点落位",report)
        self.assertIn("1/9",report)


class Elements(unittest.TestCase):
    def setUp(self):
        self.ob = C.Observer(SOURCE,0.)

    def add(self,cookie,value=1,t=.1,device=99):
        self.ob.feed(device,cookie,value,0,1000 if cookie%100 in (3,4) else 1,t)

    def test_all_axis_orders_reset_sentinels_and_bounded_pending_taps(self):
        for order in itertools.permutations([(1,1),(3,600),(4,400)]):
            for cookie,value in order:
                self.add(cookie,value)
            self.assertEqual(self.ob.drain(.2).active,((0,.6,.4),))
            self.add(3,0)
            self.add(4,1000)
            self.add(1,0)
            self.add(2,0)
            self.assertEqual(self.ob.drain(.2).taps,((.6,.4),))
        for _ in range(45):
            self.add(3,500)
            self.add(4,500)
            self.add(1)
            self.add(1,0)
        self.assertEqual(len(self.ob.drain(.2).taps),16)
        self.assertFalse(self.ob.drain(.2).taps)

    def test_ignored_other_device_old_axis_slide_and_multi(self):
        self.add(3,340)
        self.add(4,540,device=100)
        self.add(1)
        self.add(1,0)
        self.add(3,450)
        self.add(4,520)
        self.add(1,t=.9)
        self.add(1,0,t=.91)
        self.add(1,t=1.)
        self.add(3,100,1.)
        self.add(4,260,1.)
        self.add(4,700,1.25)
        self.add(1,0,1.4)
        snap = self.ob.drain(1.5)
        self.assertEqual(snap.rejected,3)
        self.assertFalse(snap.taps)
        for finger in (0,100):
            self.add(finger+3,450+finger,2.)
            self.add(finger+4,450+finger,2.)
            self.add(finger+1,1,2.)
        self.assertAlmostEqual(self.ob.drain(2.8).together,.8)
        self.add(101,0,3.)
        self.add(1,0,3.05)
        snap = self.ob.drain(3.5)
        self.assertEqual((snap.taps,snap.peak,snap.together),((),2,1.))


class EngineIsolation(unittest.TestCase):
    def setUp(self):
        self.events = []
        for module,key,handler in ((H.cg,"CGEventPost",lambda *args:None),
                (Q,"CGEventPost",lambda *args:None),
                (H.cg,"CGEventCreateMouseEvent",
                 lambda a,k,p,b:self.events.append((k,p.x,p.y))),
                (H.cg,"CGEventSetIntegerValueField",lambda *a:None),
                (E.DP,"input_displays",lambda infos=None:BOTH if infos is None else infos),
                (E.DP,"cursor_point",lambda:(120,120)),(E.DP,"displays",lambda:BOTH)):
            token = patch.object(module,key,side_effect=handler)
            token.start()
            self.addCleanup(token.stop)

    def engine(self,mode="native"):
        e = E.Engine()
        e._device_records[99] = ("Touch",0x2717,0x2d05,True)
        e._touch_devices = {99}
        e._touch_cookies = {1,2,3,4}
        e._cookie2finger = dict(COOKIES)
        e._fstate = [dict(x=None,y=None,down=False) for _ in range(10)]
        e.running = e.touch_iface = True
        e.started_at = 100.
        e.update(touch_mode=mode,natural="on",legacy_touch_ack=True,target_display="tablet")
        return e

    def tap(self,e):
        for page,usage,value,hi,cookie in ((1,49,400,1000,4),(1,48,600,1000,3),
                (13,50,1,1,2),(13,66,1,1,1),(13,66,0,1,1)):
            e.feed(page,usage,value,0,hi,rid=1,cookie=cookie,device=99)

    def test_event_stream_and_gesture_slots_equal_with_or_without_observer(self):
        for mode in ("native","legacy"):
            ref = None
            for observe in (None,*C.FINGERS):
                e = self.engine(mode)
                self.events.clear()
                if observe:
                    source = e.input_check_source(SOURCE.screen)
                    token = e.start_input_check(source,observe)
                    self.assertTrue(token)
                self.tap(e)
                if observe:
                    result = e.read_input_check(token)
                    self.assertEqual(result.taps,((.6,.4),))
                    self.assertEqual(bool(result.frames),observe in C.M.TASKS)
                    self.assertEqual(ref,(self.events,e._fstate,e.b.down))
                else:
                    ref = list(self.events),list(e._fstate),e.b.down
                self.assertEqual(bool(self.events),mode=="legacy")

    def test_binding_fails_closed_on_wrong_device_stale_run_and_expiry(self):
        e = self.engine()
        src = e.input_check_source(SOURCE.screen)
        self.assertFalse(src.blocker(C.GRID))
        self.assertIsNone(e.start_input_check(src,C.PEN))
        token = e.start_input_check(src,C.GRID)
        self.assertIsNone(e.start_input_check(src,C.PAIR))
        e.stop_input_check(object())
        self.assertIsNone(e.read_input_check(object()))
        self.assertTrue(e.read_input_check(token))
        e.started_at += 1.
        self.assertIsNone(e.read_input_check(token))
        self.assertIsNone(e.start_input_check(src,C.GRID))
        src = e.input_check_source(SOURCE.screen)
        token = e.start_input_check(src,C.PAIR)
        e._input_check[1].expires = 0.
        self.assertIsNone(e.read_input_check(token))
        e._device_records[99] = ("unknown",0x2717,0x2d05,False)
        self.assertTrue(e.input_check_source(SOURCE.screen).blocker(C.GRID))
        e._device_records[99] = ("touch",0x2717,0x2d05,True)
        e._touch_devices.add(33)
        self.assertTrue(e.input_check_source(SOURCE.screen).blocker(C.GRID))
        e.running = False
        self.assertIsNone(e.input_check_source(SOURCE.screen))

    def test_exception_cannot_break_delivery(self):
        e = self.engine("legacy")
        token = e.start_input_check(e.input_check_source(SOURCE.screen),C.GRID)
        self.assertTrue(token)
        with patch.object(C.Observer,"feed",side_effect=RuntimeError("test")):
            self.tap(e)
        self.assertTrue(self.events)
        self.assertIsNone(e.read_input_check(token))


if __name__=="__main__":
    unittest.main()
