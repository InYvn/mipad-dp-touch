"""Synthetic display lists only. No display API writes."""
import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_scale_compare as D


TARGET = dict(id=17,vendor=25001,model=4,builtin=False,rotation=0,serial=3782,
              fb=(3408,2272),name="MI DISPLAY",main=False)


def mode(w=1704,h=1136,rate=60,scale=2):
    return dict(w=w,h=h,pw=w*scale,ph=h*scale,hz=rate,hidpi=scale==2)


OPTIONS = [mode(),mode(rate=120),mode(1536,1024,60),mode(1368,912,120),
           mode(1368,912,60),mode(1152,768,0)]


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.plan = D.comparison(TARGET,OPTIONS[0],OPTIONS)

    def test_default_and_same_size_different_refresh(self):
        plan = self.plan
        self.assertEqual(plan.initial(),plan.choices[4])
        self.assertEqual(plan.initial(plan.choices[1]),plan.choices[1])
        self.assertEqual(plan.metrics(plan.choices[4]),("约大 25%","约少 36%","60 Hz → 60 Hz"))
        self.assertEqual(plan.metrics(plan.choices[1]),("基本不变","基本不变","60 Hz → 120 Hz"))
        self.assertEqual(plan.metrics(plan.choices[-1])[-1],"60 Hz → 未报告")
        self.assertEqual(plan.scales(plan.choices[1]),(1,1))
        sole = D.comparison(TARGET,OPTIONS[0],[OPTIONS[0]])
        self.assertEqual(sole.initial(),sole.current)
        self.assertIsNone(D.selection(sole,sole,sole.current))
        self.assertIsNone(sole.step(sole.current,True))

    def test_steps_are_distinct_sizes_preserving_refresh_when_possible(self):
        plan = self.plan
        self.assertEqual(plan.step(plan.current,True),plan.choices[2])
        self.assertEqual(plan.step(plan.choices[2],True),plan.choices[4])
        self.assertIsNone(plan.step(plan.choices[-1],True))
        self.assertIsNone(plan.step(plan.current,False))
        self.assertEqual(plan.native(plan.choices[3]),plan.choices[1])
        self.assertEqual(plan.native(plan.choices[4]),plan.current)
        alt = D.comparison(TARGET,OPTIONS[-1],OPTIONS[2:])
        self.assertEqual(alt.initial(),plan.choices[3])
        self.assertIsNone(alt.native(alt.current))

    def test_rotated_and_non_hidpi_current_mode(self):
        portrait = dict(TARGET,rotation=90,fb=(2272,3408))
        modes = [mode(1136,1704),mode(912,1368)]
        plan = D.comparison(portrait,mode(2272,3408,scale=1),modes)
        self.assertEqual(plan.panel,(2272,3408))
        self.assertEqual(plan.native(plan.current),plan.choices[0])
        self.assertAlmostEqual(plan.factor(plan.choices[1]),2272/912)
        self.assertIsNone(D.comparison(portrait,mode(),modes))
        self.assertIsNotNone(D.comparison(dict(TARGET,rotation=90),mode(),OPTIONS))

    def test_invalid_or_ambiguous_modes_never_become_candidates(self):
        for bad in (None,{},mode(1920,1080),mode(scale=1),mode(0,1136),mode(rate=math.nan),
                    mode(rate=-1),dict(mode(),hidpi=1),dict(mode(),ph=9999999)):
            self.assertIsNone(D.comparison(TARGET,mode(),[bad]))
        self.assertIsNone(D.comparison(TARGET,mode(),[mode(),mode()]))
        self.assertIsNone(D.comparison(TARGET,mode(),[]))
        for bad in (dict(builtin=True),dict(mirrored=True),dict(mirror_unknown=True),
                    dict(mirror_of=1),dict(sleeping=True),dict(passive=True),dict(rotation=12),
                    dict(id=-1),dict(vendor=1),dict(model=1)):
            self.assertIsNone(D.comparison(dict(TARGET,**bad),mode(),OPTIONS))

    def test_no_transfer_to_a_different_screen_or_stale_mode(self):
        p = self.plan
        m = p.choices[3]
        self.assertEqual(D.selection(p,p,m),3)
        self.assertIsNone(D.selection(p,p,p.current))
        self.assertIsNone(D.selection(D.DEMO,D.DEMO,D.DEMO.choices[2]))
        for other in (None,D.DEMO,D.comparison(TARGET,mode(rate=120),OPTIONS),
                      D.comparison(dict(TARGET,serial=3783),mode(),OPTIONS),
                      D.comparison(dict(TARGET,id=18),mode(),OPTIONS),
                      D.comparison(dict(TARGET,rotation=180),mode(),OPTIONS),
                      D.comparison(TARGET,mode(),OPTIONS[:3])):
            self.assertIsNone(D.selection(p,other,m))

    def test_read_never_uses_unverified_permission_or_writes(self):
        app = SimpleNamespace(_disp_tgt=TARGET,_disp_opts=OPTIONS,mirror_preview=SimpleNamespace(busy=False))
        with (patch.object(D.DP,"pick_target",return_value=(TARGET,"")) as pick,
              patch.object(D.DP,"current",return_value=mode()),patch.object(D.DP,"apply") as apply):
            self.assertEqual(D.read(app),self.plan)
            pick.assert_called_once_with()
            pick.return_value = dict(TARGET,serial=12),""
            self.assertIsNone(D.read(app))
            app.mirror_preview.busy = True
            self.assertIsNone(D.read(app))
            apply.assert_not_called()

    def test_table_counts_complete_columns_and_rows(self):
        self.assertEqual(D.table_size(330,220),(6,4))
        ratio = self.plan.factor(self.plan.choices[4])
        self.assertEqual(D.table_size(330/ratio,220/ratio),(4,3))
        self.assertEqual(D.table_size(83,30),(0,0))
        self.assertEqual(D.table_size(84,62),(1,1))
        for i,span in enumerate(D.COLUMNS):
            w = sum(D.COLUMNS[:i]) + span
            self.assertEqual(D.table_size(w,D.ROW*4),(3,i+1))
            self.assertEqual(D.table_size(w-.001,D.ROW*4-.001),(2,i))

    def test_pointer_trials_only_retain_two_counts(self):
        for scale in (.5,1.,1.5,2.,3.):
            trial = D.Trial()
            for i in range(6):
                x,y,r = trial.target((330,196),scale)
                trial.tap((330,196),scale,(x+r+1,y))
                self.assertEqual(trial.misses,i+1)
                trial.tap((330,196),scale,(x+r*.9,y))
                self.assertEqual(trial.hits,i+1)
            trial.tap((330,196),scale,(0,0))
            self.assertTrue(trial.done)
            self.assertEqual(vars(trial),{"hits":6,"misses":6})


if __name__=="__main__":
    unittest.main()
