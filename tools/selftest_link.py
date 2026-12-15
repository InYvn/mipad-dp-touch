#!/usr/bin/env python3
"""Synthetic DP-in enumeration only. No HID manager or live display changes."""
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_link as L


SECRET = "DO-NOT-RETAIN•笔迹/User/个人资料"
MAIN = dict(id=129942,main=True,builtin=True,name=SECRET,match="known")
PAD = dict(id=612778,match="known",name=SECRET,serial=9831141,logical=(1704,1136),
           fb=(3408,2272),rotation=90.,hz=120.)
ST = dict(ax=True,running=True,rc=0,error=SECRET,target=SECRET,devices=[(SECRET,170992,883244,True)],
          finger_interfaces=(1,1),pen_interfaces=(1,1),selected_mode="native",pro_pen_ready=True)
CFG = dict(input_mode="auto",pro_pen=True,account=SECRET)


def snap(screen=True,finger=True,pen=True,**st):
    infos = [MAIN]+([PAD] if screen else [])
    return L.capture(infos,dict(ST,finger_interfaces=(int(finger),)*2,pen_interfaces=(int(pen),)*2,
                                **st),CFG,True,True)


def sequence(i):
    # Simulate plug-in with delayed HID, an isolated touch drop, temporary mode
    # change and full disconnect, reconnecting with input before a picture.
    if i<3 or 32<=i<36:
        return snap(False,False,False)
    if i<5:
        return snap(True,False,False)
    if i<8 or 16<=i<19:
        return snap(True,False,True)
    if 22<=i<28:
        return L.capture([MAIN,dict(PAD,mirrored=True)],ST,CFG,True,True)
    if 36<=i<39:
        return snap(False)
    return snap()


class Timeline(unittest.TestCase):
    def test_registration_is_not_takeover(self):
        import dptouch_engine as E
        from selftest_native import Recorder
        Recorder().install()
        with patch.object(E.DP,"input_displays",return_value=[]), patch.object(
                E,"device_info",return_value=(E.PRODUCT_NAME,E.SUPPORTED_VENDOR_IDS[0],E.PRODUCT_ID)), patch.object(
                E,"finger_cookie_map",return_value=[]), patch.object(E,"first_finger_cookies",return_value={51,52}) as ck:
            e = E.Engine(log=lambda *_:None)
            e._device_cb(True,exclusive=True)(None,0,None,21)
            self.assertEqual(e.status()["pen_interfaces"],(0,0))
            self.assertEqual(e.status()["finger_interfaces"],(1,1))
            ck.return_value = set()
            e._device_cb(True,pen=True)(None,1,None,22)
            self.assertEqual(e.status()["pen_interfaces"],(0,0))
            e._device_cb(True,pen=True)(None,0,None,22)
            self.assertEqual(e.status()["pen_interfaces"],(1,1))
            e._device_cb(False)(None,0,None,21)
            self.assertEqual(e.status()["finger_interfaces"],(0,0))
            self.assertFalse(e.status()["pro_pen_ready"])
            self.assertEqual(e.status()["pen_interfaces"],(1,1))
            with patch.object(E,"device_info",return_value=(SECRET,1234,1)):
                e._device_cb(True,pen=True)(None,0,None,23)
            self.assertEqual(e.status()["pen_interfaces"],(2,1))
            self.assertEqual(L.capture([MAIN,PAD],dict(e.status(),running=True),
                                       CFG,True,False).states[2],"many")
            e._device_cb(False)(None,0,None,22)
            self.assertEqual(e.status()["pen_interfaces"],(1,0))
            e.stop()
            self.assertEqual(e.status()["pen_interfaces"],(0,0))

    def test_not_all_absences_are_failures(self):
        ready = snap()
        self.assertEqual(ready.states,("extended","native","professional","running"))
        self.assertEqual(ready.resolution(),"1704 × 1136 点 · 120 Hz · 90°")
        self.assertEqual(snap(False).states[0],"absent")
        self.assertEqual(snap(selected_mode="legacy").states[1],"legacy")
        no_hid = L.capture([MAIN,PAD],ST,CFG,False,True)
        self.assertEqual(no_hid.states[1:],("off","off","paused"))
        self.assertFalse(no_hid.check_keys)
        self.assertEqual(snap(rc=-1).states[1:],("off","off","failed"))
        self.assertEqual(snap(running=False).states[1:],("off","off","stopped"))
        for info,result in (([],"unknown"),([MAIN],"absent"),([PAD,PAD],"many"),
                            ([dict(PAD,match="likely")],"unverified"),
                            ([dict(PAD,mirror_unknown=True)],"display"),
                            ([dict(PAD,mirrored=True)],"mirror"),([dict(PAD,main=True)],"main")):
            self.assertEqual(L.capture(info,ST,CFG,True,False).states[0],result)
        for orig,expected in (("pen",("skip","professional")),("touch",("native","skip"))):
            self.assertEqual(L.capture([PAD],ST,dict(CFG,input_mode=orig),True,False).states[1:3],expected)
        self.assertEqual(L.guidance(snap(False))[2],"display")
        self.assertEqual(L.guidance(snap(finger=False))[2],"touch")
        self.assertEqual(L.guidance(snap(pen=False))[2],"gestures")
        self.assertEqual(L.guidance(snap(ax=False))[2],"permissions")

    def test_readback_and_time_travel(self):
        run = L.Timeline(120,sequence(0))
        for i in range(1,48):
            self.assertTrue(run.observe(120+i,sequence(i)))
        self.assertEqual(run.interruptions(0),[32])
        self.assertEqual(run.interruptions(1),[16,32])
        self.assertEqual(run.interruptions(2),[32])
        self.assertEqual(run.edges(),[0,3,5,8,16,19,22,28,32,36,39])
        self.assertEqual(run.comparison().lost,(1,2,1))
        self.assertIn("有 4 项不同",run.comparison().report())
        self.assertEqual(run.step(-1),39)
        run.seek(9)
        self.assertIn("读数相同，期间有",run.comparison().description())
        run.seek(17.6)
        self.assertEqual(run.selected.t,17)
        comparison = run.comparison()
        self.assertEqual(comparison.lost,(1,1,1))
        self.assertEqual(comparison.rows()[2],("手指接口","未识别","系统原生"))
        self.assertEqual(run.step(-1),16)
        self.assertEqual(run.step(1),19)
        self.assertTrue(run.observe(168,snap()))
        self.assertEqual(run.selected.t,17)
        self.assertIn("00:36  手指接口 系统原生，笔接口 专业笔",run.report())
        run.seek(1000)
        self.assertEqual(run.selected.t,48)
        run.seek(-5)
        self.assertEqual(run.index,0)

    def test_gap_does_not_count_as_loss(self):
        run = L.Timeline(0,snap())
        self.assertFalse(run.observe(.01,snap(False)))
        self.assertFalse(run.observe(-1,snap(False)))
        self.assertTrue(run.observe(1,snap()))
        self.assertTrue(run.observe(20,snap(False)))
        self.assertEqual(run.comparison().gaps,1)
        self.assertEqual(run.interruptions(0),[])
        run.seek(5)
        self.assertIsNone(run.selected.frame)
        self.assertIsNone(run.comparison())
        self.assertIn("00:02  暂停采样",run.report())
        run.observe(195,snap())
        self.assertTrue(run.ended)
        self.assertFalse(run.observe(196,snap()))
        self.assertEqual(run.elapsed,L.LIMIT)
        self.assertIsNone(run.points[-1].frame)
        self.assertIsNone(run.selected.frame)
        for state in (snap(running=False),snap(rc=9),L.capture([PAD],ST,CFG,False,False),
                      L.capture([PAD],ST,dict(CFG,input_mode="pen"),True,False)):
            run = L.Timeline(0,snap())
            run.observe(1,state)
            run.observe(2,snap(finger=False))
            self.assertFalse(run.interruptions(1))

    def test_privacy_and_size(self):
        run = L.Timeline(0,snap())
        for i in range(1,15001):
            run.observe(i*.02,snap(bool((i//25)%2)))
        self.assertTrue(run.ended)
        self.assertLessEqual(len(run.points),361)
        report = run.report("2.4.1",SECRET)
        self.assertIn("省略中间",report)
        self.assertLess(len(report.splitlines()),50)
        self.assertIn("App 2.4.1",report)
        self.assertNotIn(SECRET,report+repr(run.points))
        self.assertNotIn("9831141",report+repr(run.points))
        self.assertNotIn("612778",report+repr(run.points))
        self.assertNotIn(SECRET,run.report(SECRET,"27.3"))
        spoof = L.capture([dict(PAD,logical=[SECRET,3],hz=SECRET)],dict(ST,selected_mode=SECRET),
                          dict(CFG,input_mode=SECRET),True,False)
        self.assertEqual(spoof.states[1],"finger")
        self.assertNotIn(SECRET,repr(spoof))
        with self.assertRaises(ValueError):
            L.Frame((SECRET,"native","professional","running"),(),True,True)

    def test_guidance_matrix(self):
        display = ([],[MAIN],[PAD],[PAD,PAD],[dict(PAD,match="likely")],
                   [dict(PAD,mirrored=True)],[dict(PAD,main=True)])
        counts = ((0,0),(1,0),(1,1),(2,1),None)
        for infos,finger,pen,enabled,ax,mode in product(display,counts,counts,(True,False),
                                                        (True,False),("pen","touch","auto")):
            st = dict(ST,ax=ax,finger_interfaces=finger,pen_interfaces=pen)
            f = L.capture(infos,st,dict(CFG,input_mode=mode),enabled,True)
            title,detail,route = L.guidance(f)
            self.assertTrue(title and detail)
            self.assertIn(route,("display","runtime","permissions","general","touch","gestures"))
            self.assertEqual(len(f.labels()),6)
            self.assertNotIn(SECRET,L.Timeline(0,f).report())


if __name__=="__main__":
    unittest.main()
