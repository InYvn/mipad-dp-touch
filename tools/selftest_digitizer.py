#!/usr/bin/env python3
"""Exercise DP-in pen-only mapping. Never enumerate hardware or post an event."""
import ctypes
import math
import random
from unittest import TestCase, main
from unittest.mock import patch

from selftest_pro_pen import E,H,PP,Q,frame

D = E.DIG
MAIN = dict(id=11,main=True,builtin=True,vendor=1552,model=14,serial=1,rotation=0,
            name="Mac",bounds=(0,0,1920,1080))
TABLET = dict(id=22,main=False,builtin=False,vendor=25001,model=4,serial=2,rotation=0,
              name="MI DISPLAY",bounds=(-1704,-28,1704,1136))
BOTH = [MAIN,TABLET]
# Mac mini with the DP-in tablet as primary and an external drawing monitor.
PAD_MAIN = dict(TABLET,main=True,bounds=(0,0,1704,1136))
DRAWING = dict(MAIN,main=False,builtin=False,name="G27q-30",vendor=12462,model=26344,
               bounds=(1704,0,1920,1080))
REVERSED = [PAD_MAIN,DRAWING]


class Mapping(TestCase):
    def test_only_identified_independent_tablet_is_the_only_display(self):
        single = dict(TABLET,main=True,bounds=(0,0,1704,1136))
        self.assertTrue(D.tablet_only([single]))
        for infos in (None,[],[MAIN],[TABLET],BOTH,[single,dict(MAIN,main=False)]):
            self.assertFalse(D.tablet_only(infos))
        for change in (dict(builtin=True),dict(vendor=0),dict(model=9),dict(mirrored=True),
                       dict(mirror_unknown=True),dict(mirror_of=11),dict(passive=True),
                       dict(sleeping=True)):
            self.assertFalse(D.tablet_only([dict(single,**change)]),change)

    def test_circle_remains_round_across_regions_orientations_and_scales(self):
        rng = random.Random(24125)
        cases = 0
        for rotation in (0,90,180,270):
            info = [MAIN,dict(TABLET,rotation=rotation)]
            for angle in (0,90,180,270):
                start = D.bind(info,dict(panel_rotation=angle),44,1.)
                for percent in D.SCALES:
                    for _ in range(50):
                        w,h = rng.randrange(420,1830),rng.randrange(420,957)
                        rect = (70,40,w,h)
                        plan = D.Plan(start,rect,percent)
                        mapping = plan.mapping
                        self.assertEqual(mapping.angle,angle)
                        self.assertAlmostEqual(max(mapping.viewport[2:]),percent/100.)
                        self.assertAlmostEqual(plan.guide[0]*2+plan.guide[2],1.)
                        self.assertAlmostEqual(plan.guide[1]*2+plan.guide[3],1.)
                        distances = []
                        for step in range(12):
                            theta = 2*math.pi*step/12
                            ux,uy = .5+.03*math.cos(theta)/1.5,.5+.03*math.sin(theta)
                            x,y = mapping.point(ux,uy)
                            distances.append(math.hypot((x-.5)*(w-1),(y-.5)*(h-1)))
                        self.assertLess(max(distances)-min(distances),1e-8)
                        # The physical outline in system orientation must match
                        # the mapped hit area even with a manual quarter turn.
                        x,y,w,h = plan.guide
                        for u,v in ((x,y),(x+w,y+h),(x,y+h),(x+w,y)):
                            raw = E.MAP.PanelMap((-rotation)%360).point(u,v)
                            px,py = mapping.point(*raw)
                            self.assertAlmostEqual(min(px,1-px),0.)
                            self.assertAlmostEqual(min(py,1-py),0.)
                        cases+=1
        self.assertEqual(cases,2400)

    def test_detail_stays_inside_even_at_the_corners_and_never_distorts(self):
        rng = random.Random(21478)
        low,high = (PP.decode(3,frame(x=i,y=i)) for i in (0,32767))
        cases = 0
        for angle in (0,90,180,270):
            start = D.bind(BOTH,dict(panel_rotation=angle),44,1.)
            for percent in D.SCALES:
                for level in D.LEVELS:
                    for _ in range(100):
                        x,y = rng.randrange(90),rng.randrange(50)
                        w,h = rng.randrange(450,1808),rng.randrange(450,980)
                        base = D.Plan(start,(x,y,w,h),percent)
                        anchor = rng.random()*1.6-.3,rng.random()*1.6-.3
                        detail = base.aim(level,anchor)
                        self.assertTrue(base.same_canvas(detail))
                        self.assertEqual(base.guide,detail.guide)
                        self.assertEqual(base.mapping,detail.mapping)
                        self.assertEqual(detail.aim(1),base)
                        a,b = detail.position(low,32767)
                        p,q = detail.position(high,32767)
                        self.assertTrue(x<=a<p<=x+w-1+1e-9 and y<=b<q<=y+h-1+1e-9)
                        self.assertAlmostEqual((p-a)*level,w-1)
                        self.assertAlmostEqual((q-b)*level,h-1)
                        self.assertAlmostEqual((p+a)/2,x+detail.center[0]*(w-1))
                        self.assertAlmostEqual((q+b)/2,y+detail.center[1]*(h-1))
                        cases+=1
        self.assertEqual(cases,3600)
        for invalid in (-1,True,2.0,0,5):
            with self.assertRaises(ValueError):
                base.aim(invalid)
        for center in ((.5,),(),(None,.3),(.3,float("inf")),(.4,math.nan),(True,.1)):
            with self.assertRaises(ValueError):
                base.aim(2,center)
        for center in ((.4,.1),(.1,.4),(.5,.76),(.8,.6)):
            with self.assertRaises(ValueError):
                D.Plan(start,base.region,level=2,center=center)

    def test_extreme_monitors_still_offer_a_valid_centered_starting_area(self):
        for w,h in ((100,32768),(32555,101),(20000,1000),(1920,1080),(3840,1600)):
            for angle in (0,90,180,270):
                start = D.bind([dict(MAIN,bounds=(0,0,w,h)),TABLET],dict(panel_rotation=angle),44,1.)
                plan = D.initial(start)
                x,y,a,b = plan.region
                self.assertIn(w-2*x-a,(0,1))
                self.assertIn(h-2*y-b,(0,1))
                self.assertGreaterEqual(min(plan.guide[2:]),.08)
                self.assertEqual(plan.region==start.full,max(w/h,h/w)<10)


    def test_explicit_target_and_inward_selection(self):
        binding = D.bind(BOTH,{},44,1.)
        self.assertEqual(D.selected((1920.,1080.),(900,420),(320,820)),(320,260,580,400))
        self.assertEqual(D.selected((1920,1080),(-100,-10),(2500,1400)),binding.full)
        for pt in ((42,28),(200,95),(float("nan"),460)):
            with self.assertRaises(ValueError):
                D.selected((1920,1080),(0,0),pt)
        for area in ((0,0,0,80),(0,0,1900,96),(-1,5,106,230),(1000,20,940,330),
                     (20,100,940,981),(True,0,710,1080),[0,0,480,480]):
            with self.assertRaises(ValueError):
                D.Plan(binding,area)
        for pct in (True,0,20,79,110,100.):
            with self.assertRaises(ValueError):
                D.Plan(binding,binding.full,pct)
        plan = D.Plan(binding,(100,300,1200,550))
        self.assertEqual(plan.position(PP.decode(3,frame(x=0,y=0)),32767),(100,300))
        self.assertEqual(plan.position(PP.decode(3,frame(x=32767,y=32767)),32767),(1299,849))

    def test_tablet_as_primary_on_each_edge_keeps_canvas_local_and_pen_global(self):
        lo,hi = (PP.decode(3,frame(x=i,y=i)) for i in (0,32767))
        for ox,oy in ((1704,0),(-1920,-55),(-99,-1080),(71,1136)):
            drawing = dict(DRAWING,bounds=(float(ox),float(oy),1920.,1080.))
            for infos in ([PAD_MAIN,drawing],[drawing,PAD_MAIN]):
                for target in ("auto","tablet","11","22"):
                    src = D.bind(infos,dict(target_display=target),44,1.)
                    self.assertTrue(src.tablet_primary)
                    self.assertEqual(src.drawing_bounds,(ox,oy,1920,1080))
                    self.assertEqual(src.drawing_frame(),(ox,56-oy,1920,1080))
                    self.assertEqual(src.tablet_frame,(0,0,1704,1136))
                    self.assertEqual(src.drawing_role,"扩展屏")
                    self.assertEqual(src.full,(0,0,1920,1080))
                    p = D.Plan(src,(30,60,901,701))
                    self.assertEqual(p.position(lo,32767),(ox+30,oy+60))
                    self.assertEqual(p.position(hi,32767),(ox+930,oy+760))
                    self.assertEqual(src.drawing_frame(p.region),(ox+30,375-oy,901,701))
                    detail = p.aim(4,(1.,1.))
                    self.assertEqual(detail.position(lo,32767),(ox+705,oy+585))
                    self.assertEqual(detail.position(hi,32767),(ox+930,oy+760))
                    self.assertEqual(detail.spans,(705,585,225,175))
        for delta in (dict(bounds=(0,0,1704,1136),main=False),dict(mirrored=True),
                      dict(builtin=True),dict(mirror_unknown=True),dict(passive=True),
                      dict(sleeping=True),dict(bounds=(8,0,1704,1136))):
            self.assertIsNone(D.bind([dict(PAD_MAIN,**delta),DRAWING],{},44,1.))
        for delta in (dict(name="MI DISPLAY"),dict(rotation=42),dict(sleeping=True),
                      dict(bounds=(1705,0,1920,1080)),dict(bounds=(0,0,1920,1080)),
                      dict(mirrored=True),dict(mirror_of=22),dict(main=True)):
            self.assertIsNone(D.bind([PAD_MAIN,dict(DRAWING,**delta)],{},44,1.))

    def test_reject_unknown_mirror_duplicates_asleep_and_partial_layouts(self):
        for info in ([],[TABLET],BOTH+[MAIN],[MAIN,MAIN],[TABLET,dict(TABLET,main=True)],
                     [dict(MAIN,main=False),TABLET],[dict(MAIN,mirrored=True),TABLET]):
            self.assertIsNone(D.bind(info,{},44,1.))
        for delta in (dict(vendor=7),dict(model=888),dict(mirror_unknown=True),dict(rotation=45),
                      dict(passive=True),dict(mirror_of=11),dict(sleeping=True),dict(id=11),
                      dict(bounds=(.5,0,900,900)),dict(bounds=(0,0,600,400)),dict(builtin=True)):
            self.assertIsNone(D.bind([MAIN,dict(TABLET,**delta)],{},44,1.))
        self.assertIsNone(D.bind(BOTH,dict(target_display="8822"),44,1.))
        self.assertNotEqual(D.bind(BOTH,{},44,1.),D.bind([MAIN,dict(TABLET,serial=3)],{},44,1.))


class PenRouting(TestCase):
    def setUp(self):
        self.events = []
        self.nav = []
        self.infos = BOTH
        def displays(infos=None):
            return self.infos if infos is None else infos
        for module,key,handler in (
                (Q,"CGEventPost",lambda tap,event:self.events.append(event)),
                (H.Bridge,"post",lambda *a,**kw:self.nav.append(a)),
                (H.cg,"CGEventPost",lambda *a:self.nav.append(a)),
                (E.DP,"input_displays",displays),
                (E.DP,"cursor_point",lambda:(32,220)),
                (E.DP,"displays",lambda:self.infos)):
            token = patch.object(module,key,side_effect=handler)
            token.start()
            self.addCleanup(token.stop)
        eng = self.eng = E.Engine()
        eng._device_records[44] = ("pen",0x2717,0x2d05,True)
        eng._pro_devices.add(44)
        eng.running = True
        eng.started_at = 100.
        eng.update(pro_pen=True,natural="on",target_display="tablet")
        self.source = eng.digitizer_context()
        self.pad = D.Plan(self.source,(300,110,990,702),80)

    def feed(self,flags=9,x=.5,y=.5,pressure=4096):
        raw = frame(flags=flags,x=round(32767*x),y=round(32767*y),pressure=pressure)
        buf = (ctypes.c_uint8*len(raw)).from_buffer_copy(raw)
        self.eng._report_cb(True)(None,0,44,0,3,buf,len(raw))
        self.assertFalse(self.eng.last_error,self.eng.last_error)
        self.assertFalse(self.nav)

    def kinds(self):
        return [Q.CGEventGetType(e) for e in self.events]

    def test_preview_follows_display_changes_without_moving_the_pen(self):
        only = [dict(TABLET,main=True,bounds=(0,0,1704,1136))]
        with patch.object(E.DP,"input_displays",side_effect=[only,BOTH,[MAIN],only]) as displays:
            self.assertEqual(self.eng.digitizer_preview(),(None,"tablet_only"))
            self.assertEqual(self.eng.digitizer_preview(),(self.source,None))
            self.assertEqual(self.eng.digitizer_preview(),(None,"missing"))
            self.assertEqual(self.eng.digitizer_preview(),(None,"tablet_only"))
            self.assertEqual(displays.call_count,4)
        self.assertIsNone(self.eng.active_digitizer())
        self.assertFalse(self.events)

    def test_unavailable_preview_reports_the_failed_check_without_relaxing_it(self):
        self.eng._pro_devices.clear()
        for infos,reason in ((REVERSED,"pen"),([PAD_MAIN],"tablet_only"),([],"missing"),
                             ([dict(PAD_MAIN,mirrored=True)],"mirror"),
                             ([PAD_MAIN,dict(DRAWING,sleeping=True)],"layout"),
                             ([PAD_MAIN,dict(DRAWING,name="MI DISPLAY")],"identity"),
                             (REVERSED+[MAIN],"extra")):
            self.infos = infos
            self.assertEqual(self.eng.digitizer_preview(),(None,reason))
            self.assertIsNone(self.eng.digitizer_context())
            self.assertFalse(self.eng.start_digitizer(self.pad))
        self.infos = REVERSED
        self.eng._pro_devices.add(44)
        self.eng.cfg["target_display"] = "8822"
        self.assertEqual(self.eng.digitizer_preview(),(None,"target"))
        self.assertFalse(self.events)

    def test_tablet_primary_real_report_path_and_primary_swap_mid_stroke(self):
        e = self.eng
        self.infos = REVERSED
        e.refresh_displays()
        src = e.digitizer_context()
        self.assertEqual(src.drawing_name,"G27q-30")
        self.assertEqual(src.drawing_frame(),(1704,56,1920,1080))
        self.assertEqual((e.b.ox,e.b.oy,e.b.w,e.b.h),(0,0,1704,1136))
        self.assertTrue(e.start_digitizer(D.initial(src)))
        self.feed()
        point = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(point.x,2663.5,delta=.05)
        self.assertAlmostEqual(point.y,539.5,delta=.05)
        self.feed(x=.62)
        self.assertEqual(self.kinds()[-1],6)
        # Same physical screens, same relative positions. Only the desktop
        # coordinate origin changes, which must invalidate the old session.
        self.infos = [dict(DRAWING,main=True,bounds=(0,0,1920,1080)),
                      dict(PAD_MAIN,main=False,bounds=(-1704,0,1704,1136))]
        e.refresh_displays()
        current = e.digitizer_context()
        self.assertEqual(src.layout,current.layout)
        self.assertNotEqual(src,current)
        self.assertIsNone(e.active_digitizer())
        self.assertEqual(self.kinds()[-2:],[2,24])
        count = len(self.events)
        self.feed()
        self.assertEqual(len(self.events),count)
        self.feed(8)
        self.assertFalse(e.start_digitizer(D.initial(src)))
        self.assertTrue(e.start_digitizer(D.initial(current)))
        self.feed()
        self.assertAlmostEqual(Q.CGEventGetLocation(self.events[-1]).x,959.5,delta=.05)

    def test_tablet_primary_monitor_to_left_after_changing_resolution(self):
        self.infos = [PAD_MAIN,dict(DRAWING,bounds=(-2560.,95.,2560.,1440.))]
        self.eng.refresh_displays()
        src = self.eng.digitizer_context()
        self.assertEqual(src.drawing_frame(),(-2560,-399,2560,1440))
        self.assertTrue(self.eng.start_digitizer(D.initial(src)))
        self.feed()
        point = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(point.x,-1280.5,delta=.05)
        self.assertAlmostEqual(point.y,814.5,delta=.05)
        self.infos = REVERSED
        self.eng.refresh_displays()
        self.assertIsNone(self.eng.active_digitizer())
        self.assertEqual(self.kinds()[-2:],[2,24])

    def test_only_pro_pen_moves_while_touch_and_alignment_remain_bound_to_tablet(self):
        e = self.eng
        settings = dict(e.cfg)
        bridge = (e.b.ox,e.b.oy,e.b.w,e.b.h,e.b.takeover,e.panel_map)
        self.assertTrue(e.start_digitizer(self.pad))
        self.assertFalse(e.start_digitizer(self.pad))
        self.assertIsNone(e.alignment_context())
        self.feed()
        point = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(point.x,794.5,delta=.05)
        self.assertAlmostEqual(point.y,460.5,delta=.05)
        self.assertEqual(self.kinds(),[24,1])
        self.feed(pressure=6400)
        self.assertEqual(self.kinds(),[24,1,23])
        self.assertAlmostEqual(Q.CGEventGetDoubleValueField(self.events[-1],Q.kCGTabletEventPointPressure),
                               6400/8191,delta=.002)
        self.feed(8)
        for _ in range(4):
            e.refresh_displays()
        self.assertIs(e.active_digitizer(),self.pad)
        self.assertEqual(bridge,(e.b.ox,e.b.oy,e.b.w,e.b.h,e.b.takeover,e.panel_map))
        self.assertEqual(settings,e.cfg)
        e._live_pen.update(x=.04,y=.005)
        e._live_fingers = [dict(x=.04,y=.005)]
        snap = e.live_snapshot()
        self.assertIsNone(snap["pen"]["x"])
        self.assertEqual(snap["fingers"][0],dict(x=.04,y=.005))
        e.stop_digitizer()
        self.assertTrue(e.alignment_context())
        self.assertEqual(e.live_snapshot()["pen"]["x"],.04)
        self.feed()
        self.assertLess(Q.CGEventGetLocation(self.events[-1]).x,0)
        self.assertEqual(settings,e.cfg)

    def test_atomic_detail_selection_between_strokes_only(self):
        e,base = self.eng,self.pad
        detail = base.aim(4,(1.,0.))
        self.assertFalse(e.start_digitizer(detail))
        self.assertFalse(e.focus_digitizer(base,detail))
        self.assertTrue(e.start_digitizer(base))
        self.assertFalse(e.focus_digitizer(base,D.Plan(self.source,self.source.full)))
        self.assertFalse(e.focus_digitizer(base,D.Plan(self.source,base.region,100)))
        self.assertFalse(e.focus_digitizer(D.Plan(self.source,base.region,80),detail))
        self.feed()
        self.assertFalse(e.focus_digitizer(base,detail))
        self.assertIs(e.active_digitizer(),base)
        self.feed(x=.52)
        self.assertEqual(self.kinds(),[24,1,6])
        self.feed(8)
        self.assertTrue(e.focus_digitizer(base,detail))
        self.assertFalse(e.focus_digitizer(base,base))
        self.feed()
        point = Q.CGEventGetLocation(self.events[-1])
        self.assertAlmostEqual(point.x,300+989*.875,delta=.02)
        self.assertAlmostEqual(point.y,110+701*.125,delta=.02)
        self.feed(x=1.)
        self.assertFalse(e.focus_digitizer(detail,base))
        self.assertIs(e.active_digitizer(),detail)
        self.feed(8)
        self.infos = [MAIN,dict(TABLET,serial=27)]
        self.assertFalse(e.focus_digitizer(detail,base))
        self.infos = BOTH
        self.assertTrue(e.focus_digitizer(detail,base))
        self.feed()
        self.assertAlmostEqual(Q.CGEventGetLocation(self.events[-1]).x,794.5,delta=.05)
        self.feed(8)
        e.stop_digitizer()
        self.assertFalse(e.focus_digitizer(base,detail))


    def test_outside_down_and_exit_while_dragging_require_lift(self):
        e = self.eng
        e.start_digitizer(self.pad)
        self.feed(y=.01)
        self.feed()
        self.assertFalse(self.events)
        self.feed(8)
        self.feed()
        self.feed(x=.61)
        self.assertEqual(self.kinds()[-2:],[1,6])
        here = Q.CGEventGetLocation(self.events[-1])
        self.feed(x=.99)
        self.assertEqual(self.kinds()[-2:],[2,24])
        self.assertEqual(Q.CGEventGetLocation(self.events[-2]),here)
        previous = len(self.events)
        self.feed()
        e.stop_digitizer()
        self.feed()
        self.assertEqual(len(self.events),previous)
        self.assertFalse(e.start_digitizer(self.pad))
        self.feed(8)
        self.assertTrue(e.start_digitizer(self.pad))
        self.feed()
        e.stop_digitizer()
        self.assertEqual(self.kinds()[-3:],[1,2,24])
        previous = len(self.events)
        self.feed()
        self.assertEqual(len(self.events),previous)
        self.feed(8)
        self.feed()
        self.assertEqual(self.kinds()[-1],1)
        self.assertLess(Q.CGEventGetLocation(self.events[-1]).x,0)

    def test_refuse_stale_selection_pro_disabled_ambiguous_devices_and_held_tip(self):
        e = self.eng
        self.feed()
        self.assertFalse(e.start_digitizer(self.pad))
        self.feed(8)
        self.infos = [dict(MAIN,serial=99),TABLET]
        self.assertFalse(e.start_digitizer(self.pad))
        self.infos = BOTH
        e._pro_devices.add(55)
        self.assertIsNone(e.digitizer_context())
        self.assertFalse(e.start_digitizer(self.pad))
        e._pro_devices.remove(55)
        e.started_at = 101.
        self.assertFalse(e.start_digitizer(self.pad))
        e.started_at = 100.
        e._device_records[44] = ("unknown",1,2,False)
        self.assertIsNone(e.digitizer_context())
        e._device_records[44] = ("pen",0x2717,0x2d05,True)
        e.update(pro_pen=False)
        self.assertFalse(e.start_digitizer(self.pad))

    def test_hotplug_stops_and_does_not_resume_on_reconnect(self):
        for change in ([MAIN], [MAIN,dict(TABLET,serial=3)], [MAIN,dict(TABLET,rotation=180)],
                       [dict(MAIN,bounds=(0,0,1400,900)),TABLET], [MAIN,dict(TABLET,mirrored=True)]):
            self.assertTrue(self.eng.start_digitizer(self.pad))
            self.feed()
            self.infos = change
            self.eng.refresh_displays()
            self.assertIsNone(self.eng.active_digitizer())
            self.assertEqual(self.kinds()[-2:],[2,24])
            self.infos = BOTH
            self.eng.refresh_displays()
            self.assertIsNone(self.eng.active_digitizer())
            self.feed(8)

    def test_orientation_tilt_and_basis_change_release_only_pen(self):
        e = self.eng
        e.update(panel_rotation=90)
        context = e.digitizer_context()
        plan = D.Plan(context,(100,100,650,650))
        self.assertTrue(e.start_digitizer(plan))
        self.feed(x=.5,y=.61)
        evt = self.events[-1]
        self.assertAlmostEqual(Q.CGEventGetDoubleValueField(evt,Q.kCGTabletEventTiltX),-20/60,delta=.001)
        self.assertAlmostEqual(Q.CGEventGetDoubleValueField(evt,Q.kCGTabletEventTiltY),-30/60,delta=.001)
        self.assertLess(Q.CGEventGetLocation(evt).x,425)
        e.update(pen_steady=4)
        self.assertIs(e.active_digitizer(),plan)
        e.update(target_display="11")
        self.assertIsNone(e.active_digitizer())
        self.assertEqual(self.kinds()[-2:],[2,24])

    def test_registered_exclusive_device_leaving_releases_pen(self):
        e = self.eng
        e.start_digitizer(self.pad)
        self.feed()
        e._device_cb(False,True)(None,0,0,44)
        self.assertEqual(self.kinds()[-2:],[2,24])
        self.assertFalse(e.active_digitizer())
        self.assertFalse(e._pro_devices)
        self.assertIsNone(e.digitizer_context())


if __name__=="__main__":
    main()
