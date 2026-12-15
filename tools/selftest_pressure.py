#!/usr/bin/env python3
"""Exercise pressure curves, practice strokes and guarded commits without HID."""
from dataclasses import replace
from unittest import TestCase,main
from unittest.mock import patch
import json
import math
import random

import selftest_input_check as checks
from selftest_pro_pen import PP,E
import dptouch_pressure as P


EXAMPLES = ((40,100,160),(40,900,960),(410,470,530),(120,325,628),
            (200,500,800),(840,900,960),(40,100,960),(50,760,950))


def write(lesson,pressure,*,start=0,end=96,step=1):
    def output(i):
        x = pressure(i) if callable(pressure) else pressure
        return round(8191*lesson.original.curve(x))/8191
    lesson.start(start/96,output(start))
    for i in range(start+step,end+1,step):
        lesson.feed(i/96,output(i))
    lesson.finish()


class Pressure(TestCase):
    def test_all_levels_output_bounds_monotone_and_trim_inverse(self):
        for levels in EXAMPLES:
            r = P.Response(levels)
            for level,target in zip(levels,P.TARGETS):
                x = level/1000
                self.assertAlmostEqual(r.curve(x),target,places=12)
                h = .0000001
                self.assertAlmostEqual((r.curve(x)-r.curve(x-h))/h,
                                       (r.curve(x+h)-r.curve(x))/h,places=4)
            for trim in range(-4,5):
                feel = PP.PenFeel(trim,0,r)
                ys = [feel.curve(i/8191) for i in range(8192)]
                self.assertEqual((ys[0],ys[-1]),(0,1))
                self.assertTrue(all(a<b for a,b in zip(ys,ys[1:])),(levels,trim))
                for k in range(0,8192,83):
                    self.assertAlmostEqual(feel.input_at(ys[k]),k/8191,places=8)
                self.assertEqual(feel.input_at(1.),1.)

    def test_wire_range_no_early_saturation_zero_hover_or_axis_changes(self):
        f = PP.StrokeFilter()
        sample = PP.Sample(True,True,111,19877,200,3,-40)
        for levels in EXAMPLES:
            for trim in (-4,0,4):
                f.configure(dict(pen_response=list(levels),pen_pressure=trim))
                result = [f.apply(replace(sample,pressure=i),i/120) for i in range(8192)]
                values = [s.pressure for s in result]
                self.assertEqual((values[0],values[-1]),(0,8191))
                self.assertEqual(values,sorted(values))
                self.assertTrue(values[1]>0 and values[-2]<8191)
                self.assertEqual(result[585],replace(sample,pressure=values[585]))
                hover = replace(sample,pressure=0,down=False)
                self.assertIs(f.apply(hover,190.),hover)
        f.configure({})
        self.assertIs(f.apply(sample,190.),sample)

    def test_settings_never_contain_strokes_or_untrusted_shape(self):
        for bad in [None,1,True,[],{},[1,2,3],(40,42,500),[-1,500,700],[50,500,961],
                    [100,True,700],[100,500.,700],["100",500,700],[[1],800,900],
                    [math.nan,300,500],[40,100,10**500],[120,450,600,710]]:
            self.assertEqual(PP.PenFeel.from_config(dict(pen_response=bad)),PP.PenFeel())
            with self.assertRaises(ValueError):
                P.Response(bad)
        data = [120,325,628]
        feel = PP.PenFeel.from_config(dict(pen_response=data,pen_pressure=1,pen_steady=2))
        self.assertEqual(json.loads(json.dumps(feel.settings())),
                         dict(pen_response=data,pen_pressure=1,pen_steady=2))
        data[1] = 999
        self.assertEqual(feel.response.levels,EXAMPLES[3])
        self.assertIsNone(PP.PenFeel().settings()["pen_response"])

    def test_noise_end_spikes_and_old_pressure_are_removed_before_sampling(self):
        randomizer = random.Random(227)
        for old in (PP.PenFeel(),PP.PenFeel(4,3),PP.PenFeel(-2,2,P.Response(EXAMPLES[3]))):
            lesson = P.Lesson(old)
            for index,value in enumerate((.148,.405,.74)):
                self.assertEqual(lesson.stage,index)
                write(lesson,lambda i: .03 if i<9 or i>88 else
                      (.999 if i==29 else value+randomizer.uniform(-.005,.005)))
                self.assertAlmostEqual(lesson.values[index],1000*value,delta=3)
                self.assertIsNone(lesson.stroke)
            self.assertTrue(lesson.reviewing)
            saved = lesson.response
            self.assertTrue(saved)
            self.assertEqual(lesson.pattern,P.demo(lesson.values))
            write(lesson,lambda i:.1+.8*i/96,step=3)
            self.assertEqual(lesson.response,saved)
            self.assertEqual(len(lesson.pattern),P.SAMPLES)
            self.assertAlmostEqual(lesson.pattern[25],.52,delta=.02)
            lesson.discard()
            self.assertEqual((lesson.pattern,lesson.response,lesson.values),((),None,[None]*3))

    def test_short_backward_unsteady_or_indistinguishable_strokes_preserve_progress(self):
        lesson = P.Lesson(PP.PenFeel())
        for opts in (dict(start=31),dict(end=69),dict(step=10)):
            write(lesson,.45,**opts)
            self.assertTrue(lesson.hint)
            self.assertEqual(lesson.stage,0)
        for bad in (lambda i:.2 if i<40 else .74,.01,.98,0):
            write(lesson,bad)
            self.assertTrue(lesson.hint)
            self.assertEqual(lesson.stage,0)
        lesson.choose(2)
        self.assertEqual(lesson.stage,0)
        write(lesson,.15)
        for pressure in (.12,.20):
            write(lesson,pressure)
            self.assertTrue(lesson.hint)
            self.assertEqual(lesson.values,[150,None,None])
        write(lesson,.35)
        write(lesson,.62)
        lesson.choose(1)
        self.assertFalse(lesson.reviewing)
        self.assertIsNone(lesson.response)
        write(lesson,.57)
        self.assertEqual(lesson.stage,1)
        self.assertTrue(lesson.hint)
        write(lesson,.44)
        self.assertEqual(lesson.response.levels,(150,440,620))
        reference = lesson.pattern
        write(lesson,.20,end=20)
        self.assertEqual(lesson.pattern,reference)
        self.assertTrue(lesson.hint)

    def test_fake_cases_never_take_input(self):
        lesson = P.Lesson(PP.PenFeel(),EXAMPLES[2])
        lesson.choose(1)
        lesson.start(.12,.1)
        lesson.feed(.6,.4)
        lesson.finish()
        self.assertEqual(lesson.example,lesson.response)
        self.assertEqual(lesson.pattern,P.demo(EXAMPLES[2]))
        self.assertIsNone(lesson.stroke)


class Commit(TestCase):
    setUp = checks.EngineIsolation.setUp
    engine = checks.EngineIsolation.engine

    def test_only_a_fresh_verified_panel_and_lifted_pen_can_apply_or_revert(self):
        e = self.engine()
        e._pro_devices = {44}
        e._device_records[44] = ("Pen",0x2717,0x2d05,True)
        before = PP.PenFeel(-1,2)
        after = PP.PenFeel(0,2,P.Response(EXAMPLES[3]))
        e.update(pro_pen=True,**before.settings())
        e.target = dict(id=22,panel=True,takeover=True,rect=(-1704,-28,1704,1136))
        source = e.input_check_source(checks.SOURCE.screen)
        self.assertEqual(source.pen,44)
        def apply():
            return e.set_pen_feel(source,before,after)
        for key,value in (("_blocked_pen",44),("_input_check",object()),("running",False),
                          ("started_at",120.),("_pro_devices",{44,55}),("_pro_devices",set()),
                          ("target",dict(e.target,id=11)),("target",dict(e.target,mirrored=True))):
            with patch.object(e,key,value):
                self.assertFalse(apply(),key)
        with patch.object(e._pro_pen,"last",PP.Sample(True,True,1,2,4096,5,3)):
            self.assertFalse(apply())
        self.assertFalse(e.set_pen_feel(source,before,replace(after,steady=1)))
        self.assertFalse(e.set_pen_feel(source,before,replace(after,pressure=False)))
        self.assertEqual(e._stroke_filter.feel,before)
        original = dict(e.cfg)
        self.assertTrue(apply())
        self.assertEqual(e.cfg,dict(original,**after.settings()))
        self.assertEqual(e._stroke_filter.feel,after)
        self.assertFalse(apply())
        self.assertTrue(e.set_pen_feel(source,after,before))
        self.assertEqual(e.cfg,original)
        self.assertFalse(self.events)


if __name__=="__main__":
    main()
