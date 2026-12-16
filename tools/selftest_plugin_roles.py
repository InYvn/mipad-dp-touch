"""Exercise all four packaged displays using synthetic DP-in snapshots."""
import copy
import tempfile
import unittest
from types import SimpleNamespace

from preview_test_support import LAYOUT, TABLET_PRIMARY, plugin
import dptouch_digitizer as digitizer
import dptouch_plugin_screens as screens


class ScreenRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.proof = plugin("touchproof",root.name).P
        cls.measure = plugin("touchmeasure",root.name).S
        cls.trace = plugin("touchtrace",root.name).G
        cls.view = plugin("touchview",root.name).G
        cls.plugins = (cls.proof,cls.measure,cls.trace,cls.view)

    def check_roles(self,layout):
        for mod in self.plugins:
            with self.subTest(module=mod.__name__):
                (other,pad),reason = mod.displays(layout)
                self.assertEqual(reason,"")
                self.assertEqual(pad["id"],layout["tablet"])
                self.assertNotEqual(other["id"],pad["id"])
                self.assertEqual({other["id"],pad["id"]},{s["id"] for s in layout["screens"]})
        self.assertEqual(self.proof.targets(layout),self.measure.pair(layout))
        self.assertEqual(self.view.destination(layout),self.proof.targets(layout)[1])
        surface = self.trace.target(layout)
        self.assertEqual(surface.frame,pad["frame"])
        x,y,w,h = pad["visible"]
        self.assertEqual(surface.area,(x-pad["frame"][0],y-pad["frame"][1],w,h))

    def test_display_order_origins_and_rotation(self):
        for layout in (LAYOUT,TABLET_PRIMARY):
            self.check_roles(layout)
            self.check_roles(dict(layout,screens=layout["screens"][::-1]))
        for x,y in ((1704,-304),(-2560,-304),(10,1136),(-40,-1440)):
            layout = copy.deepcopy(TABLET_PRIMARY)
            pad,other = layout["screens"]
            other.update(frame=(x,y,2560,1440),visible=(x,y,2560,1410))
            for turn in (0,90,180,270):
                pad["rotation"] = layout["rotation"] = turn
                self.check_roles(layout)

    def test_host_snapshot_and_digitizer(self):
        pad = dict(id=2,builtin=False,name="MI DISPLAY",vendor=25001,model=4,main=True,
                   bounds=(0,0,1704,1136),rotation=0)
        monitor = dict(id=3,builtin=False,name="G27q-30",main=False,
                       bounds=(1704,0,2560,1440),rotation=0)
        ns = [dict(s,id=i) for s,i in zip(TABLET_PRIMARY["screens"],(2,3))]
        infos = [monitor,pad]
        layout = screens.resolve(infos,ns,2)
        self.check_roles(layout)
        plan = digitizer.initial(digitizer.bind(infos,{},103,97.))
        panel = SimpleNamespace(routing=True,plan=plan,session=2)
        engine = SimpleNamespace(active_digitizer=lambda: panel.plan)
        normal = screens._pen_surface(layout,panel,engine)
        panel.plan = plan.aim(2,(.6,.4))
        focused = screens._pen_surface(layout,panel,engine)
        self.assertTrue(self.trace.same_canvas(normal,focused))
        for snapshot in (normal,focused):
            self.assertTrue(self.trace.target(snapshot).pen)
            self.assertEqual(self.trace.target(snapshot).frame,pad["bounds"])
            self.assertEqual(self.trace.displays(snapshot)[0][0]["id"],3)
            for mod in (self.proof,self.measure,self.view):
                pair,reason = mod.displays(snapshot)
                self.assertIsNone(pair)
                self.assertIn("数位板",reason)

    def test_never_guess_another_display(self):
        extra = dict(id=40,frame=(-960,0,960,800),visible=(-960,0,960,770),rotation=0,builtin=False)
        ambiguous = dict(TABLET_PRIMARY,screens=TABLET_PRIMARY["screens"]+[extra])
        for mod in self.plugins:
            pair,reason = mod.displays(ambiguous)
            self.assertIsNone(pair)
            self.assertTrue(reason)
        # A distinct primary remains unambiguous for proof and trace.
        extra.update(frame=(1440,0,960,800),visible=(1440,0,960,770))
        three = dict(LAYOUT,screens=LAYOUT["screens"]+[extra])
        self.assertEqual(self.proof.targets(three),tuple(LAYOUT["screens"]))
        self.assertEqual(self.trace.target(three),self.trace.target(LAYOUT))
        self.assertIsNone(self.measure.pair(three))
        self.assertIsNone(self.view.destination(three))

    def test_incomplete_or_stale_snapshot(self):
        pad,monitor = TABLET_PRIMARY["screens"]
        for bad in (None,{},dict(TABLET_PRIMARY,primary=1),dict(TABLET_PRIMARY,mirrored=True),
                    dict(TABLET_PRIMARY,drawing=1),dict(TABLET_PRIMARY,screens=[pad]),
                    dict(TABLET_PRIMARY,screens=[pad,monitor,monitor]),
                    dict(TABLET_PRIMARY,screens=[pad,dict(monitor,id=True)]),
                    dict(TABLET_PRIMARY,screens=[pad,dict(monitor,frame=(0,0,4000,2000),
                                                          visible=(20,30,950,600))]),
                    *(dict(TABLET_PRIMARY,screens=[dict(pad,**change),monitor]) for change in
                      (dict(builtin=True),dict(rotation=45),dict(frame=(0,0,float("inf"),1200)),
                       dict(visible=(0,73,1704,1200)),dict(visible=(0,0,float("nan"),800))))):
            for mod in self.plugins:
                with self.subTest(module=mod.__name__,layout=bad):
                    pair,reason = mod.displays(bad)
                    self.assertIsNone(pair)
                    self.assertTrue(reason)


if __name__=="__main__":
    unittest.main()
