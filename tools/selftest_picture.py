#!/usr/bin/env python3
"""Synthetic geometries and manual reports only. No CoreGraphics or AppKit."""
from copy import deepcopy
from dataclasses import replace
from itertools import product
from math import inf,nan
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_picture as P


def pair(w=1704,h=1136,turn=0,x=None,y=0):
    tablet = (-w if x is None else x,y,w,h)
    return dict(tablet=47897,primary=71353,drawing=47897,rotation=turn,mirrored=False,screens=[
        dict(id=71353,visible=(0,24,1440,800),name="Secret main"),
        dict(id=47897,builtin=False,rotation=turn,frame=tablet,name="Secret tablet")])


def mode(w=1704,h=1136,hz=60):
    return dict(w=w,h=h,pw=w*2,ph=h*2,hz=hz)


BASE = P.target(pair(),2,mode())


class Picture(unittest.TestCase):
    def test_geometries(self):
        for d,scale,hz,placement in product((0,90,180,270),(1,2),(0,59.94,60,120),range(4)):
            width,height = (1704,1136) if not d%180 else (1136,1704)
            x,y = ((-width,-20),(1440,-47),(18,900),(47,-height))[placement]
            src = P.target(pair(width,height,d,x,y),scale,mode(hz=hz))
            self.assertEqual(src.frame,(x,y,width,height))
            self.assertEqual(src.hz,round(hz,1))
            self.assertEqual(src.rotation,d)
            self.assertIn("未知" if not hz else "Hz",src.label())
        self.assertNotEqual(BASE,P.target(pair(),1,mode()))
        self.assertNotEqual(BASE,P.target(pair(),2,dict(mode(),pw=1704)))

    def test_bad_source(self):
        layout = pair()
        for change in (dict(mirrored=True),dict(primary=47897),dict(drawing=71353),dict(pen_area=True),
                       dict(screens=None),dict(screens=layout["screens"]*2),
                       dict(rotation=None),dict(rotation=180)):
            self.assertIsNone(P.target(dict(layout,**change),2,mode()))
        for v in (None,0,1.25,True,nan,inf,"1",[],{},-1,1048576):
            self.assertIsNone(P.target(layout,v,mode()))
            self.assertIsNone(P.target(layout,1,dict(mode(),pw=v)))
        for change in (dict(frame=None),dict(frame=(-1704,nan,1704,1136)),dict(builtin=True),
                       dict(frame=(-1600,-5,1704,1136)),dict(frame=(-1704,0,1703,1136))):
            temp = deepcopy(layout)
            temp["screens"][1].update(change)
            self.assertIsNone(P.target(temp,1,mode()))
        self.assertIsNone(P.target(pair(479,1080),1,mode(479,1080)))
        for v in (-1,True,None,nan):
            self.assertIsNone(P.target(layout,1,mode(hz=v)))

    def test_session_changes(self):
        b = replace(BASE,hz=120)
        s = P.Session()
        self.assertFalse(s.begin(None,0))
        self.assertFalse(s.report())
        self.assertFalse(s.mark(0,1,0))
        self.assertFalse(s.save())
        self.assertTrue(s.begin(BASE,0))
        self.assertFalse(s.begin(b,1))
        self.assertFalse(s.save())
        self.assertTrue(s.mark(1,2,1))
        self.assertTrue(s.mark(2,1,2))
        self.assertTrue(s.mark(2,0,3))
        self.assertFalse(s.mark(1,1,P.LIMIT))
        s.stop()
        self.assertFalse(s.begin(b,P.LIMIT+5))
        self.assertTrue(s.save())
        self.assertTrue(s.a.count()==1 and not s.b)
        self.assertTrue(s.begin(b,200))
        self.assertTrue(s.mark(1,1,202))
        self.assertFalse(s.save())
        s.stop()
        text = s.report()
        for expected in ("60 Hz","120 Hz","A 有疑问","B 正常","B 未记录","人工观察"):
            self.assertIn(expected,text)
        for private in ("47897","71353","Secret","-1704"):
            self.assertNotIn(private,text)
        self.assertFalse(s.begin(BASE,201))
        s.clear()
        self.assertTrue(s.a and not s.b)
        s.clear()
        self.assertFalse(s.report())
        self.assertTrue(s.begin(BASE,500))
        s.stop()
        self.assertFalse(s.b)

    def test_marks(self):
        # Every combination of statuses is independent and deterministic.
        for values in product(range(3),repeat=len(P.CARDS)):
            row = P.Result(BASE)
            for i,v in enumerate(values):
                row = row.mark(i,v)
            self.assertEqual(row.count(),5-values.count(0))
            self.assertEqual(row.marks,values)
        for value in (-1,999,False,"1",object()):
            with self.assertRaises(ValueError):
                row.mark(0,value)
            with self.assertRaises(ValueError):
                row.mark(value,0)

    def test_bounded_motion(self):
        s = P.Session()
        s.started = 5
        self.assertIsNone(s.elapsed(4))
        self.assertEqual(s.elapsed(5),0)
        self.assertIsNone(s.elapsed(5+P.MOTION))
        for distance,speed in product((305,322,1512,4096),(160,480)):
            before = 0
            for i in range(1,20*120):
                x = P.travel(i/120,speed,distance)
                self.assertTrue(0<=x<=distance)
                self.assertLessEqual(abs(x-before),speed/120+1e-10)
                before = x


if __name__=="__main__":
    unittest.main()
