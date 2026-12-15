"""No native picker, real windows, attached device or external sources."""
from dataclasses import replace
import copy
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

from preview_test_support import LAYOUT,plugin
import dptouch_extensions as X
import dptouch_window_feed as Feed


def setUpModule():
    global mod,G
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    mod = plugin("touchview",tmp.name)
    G = mod.G


class Geometry(unittest.TestCase):
    def check(self,c):
        w,h = c.box
        x,y,a,b = c.frame
        self.assertAlmostEqual(c.source[0]/c.source[1],a/b)
        self.assertAlmostEqual(c.layer[1],h-y-b)
        self.assertEqual(c.layer[0],x)
        u,v,p,q = c.crop
        for dim,start,length,origin,span in ((w,x,a,u,p),(h,y,b,v,q)):
            self.assertGreaterEqual(origin,-1e-10)
            self.assertLessEqual(origin+span,1+1e-10)
            self.assertAlmostEqual(start+origin*length,max(start,0))
            self.assertAlmostEqual(start+(origin+span)*length,min(start+length,dim))
            if dim>length:
                self.assertAlmostEqual(start,(dim-length)/2)
            else:
                self.assertLessEqual(start,1e-9)
                self.assertGreaterEqual(start+length,dim-1e-9)

    def test_round_trips_and_both_axes_under_extreme_aspects(self):
        r = random.Random(81022)
        for source in ((1000,620),(620,1000),(3072,144),(168,3600),(1200,1200),(1512,982)):
            for box in ((480,294),(1378,1994),(2560,1540),(1704,1044),(600,1010)):
                whole = G.Camera(source,box)
                for i in range(160):
                    center = (r.uniform(-1,2),r.uniform(-1,2))
                    camera = whole.scale(r.uniform(.02,6)).locate(center)
                    self.check(camera)
                    self.check(camera.pan((r.uniform(-1500,1500),r.uniform(-1500,1500))))
                    points = [tuple(r.uniform(-100,limit+100) for limit in box) for _ in range(2)]
                    detail = camera.enclose(*points)
                    self.check(detail)
                    self.assertEqual(detail,camera.enclose(*reversed(points)))
                    self.assertTrue(1 <= detail.zoom <= 4)
                    self.assertAlmostEqual(detail.scale(1).center[0],.5)
                    self.assertAlmostEqual(detail.scale(1).center[1],.5)

    def test_anchor_stays_on_the_same_source_point(self):
        for point in ((0,0),(125,82),(399,106),(290,300),(200,150)):
            c = G.Camera((800,600),(400,300))
            for zoom in (1.5,2,3,4):
                after = c.scale(zoom,point)
                for i in (0,1):
                    self.assertAlmostEqual((point[i]-after.frame[i])/after.size[i],point[i]/c.size[i])

    def test_rectangle_controls_and_letterboxes(self):
        c = G.Camera((800,600),(400,300))
        d = c.enclose((140,105),(340,255))
        self.assertEqual(d.zoom,2)
        for a,b in zip(d.crop,(.35,.35,.5,.5)):
            self.assertAlmostEqual(a,b)
        self.assertIs(c,c.enclose((100,100),(110,110)))
        bar = G.Camera((1080,469),(660,1300))
        self.assertIs(bar,bar.enclose((10,10),(400,320)))
        d = bar.enclose((10,390),(25,720))
        self.check(d)
        top = c.scale(2).locate((.1,.1))
        self.assertAlmostEqual(top.frame[1],0)
        self.assertAlmostEqual(top.layer[1],-300)
        self.assertEqual(top.pan((100,100)),top)
        self.assertEqual(top.pan((-500,-500)).center,(.75,.75))

    def test_two_views_are_contained_and_have_an_inert_gap(self):
        rng = random.Random(90438)
        for source in ((1000,620),(620,1000),(3000,120),(120,2500),(1512,982)):
            for viewport in ((480,294),(801,1233),(1704,1044),(1793.5,1020.5)):
                f = G.Framing(source,viewport)
                initial = f.current
                for axis in G.AXES:
                    f.toggle(axis)
                    a,b = f.panes
                    i = int(axis=="rows")
                    self.assertEqual(b[i]-a[i+2],G.GAP)
                    self.assertEqual(b[i]+b[i+2],viewport[i])
                    self.assertEqual(a[3-i],viewport[1-i])
                    self.assertEqual(b[3-i],viewport[1-i])
                    self.assertIsNone(f.pick(tuple(q/2 for q in viewport)))
                    self.assertIsNone(f.pick((-10,100)))
                    self.assertIsNone(f.pick((10,float("nan"))))
                    for _ in range(120):
                        idx = rng.randrange(2)
                        x,y,w,h = f.panes[idx]
                        point = rng.random()*w,rng.random()*h
                        local = f.pick((point[0]+x,point[1]+y))
                        self.assertEqual(idx,f.active)
                        for coord,expected in zip(local,point):
                            self.assertAlmostEqual(coord,expected)
                        untouched = f.cameras[1-idx]
                        f.update(f.current.scale(rng.uniform(.2,7),local))
                        f.update(f.current.pan((rng.uniform(-w,w),rng.uniform(-h,h))))
                        self.check(f.current)
                        self.assertIs(untouched,f.cameras[1-idx])
                        pane,image = f.layers()[idx]
                        self.assertEqual(pane,(x,viewport[1]-y-h,w,h))
                        self.assertEqual(image,f.current.layer)
                    pair,selected = f.cameras,f.active
                    f.toggle(axis)
                    self.assertIsNone(f.axis)
                    self.assertIs(f.current,initial)
                    f.toggle(axis)
                    self.assertEqual(f.cameras,pair)
                    self.assertEqual(f.active,selected)
                    f.toggle(axis)

    def test_independent_rows_columns_and_single_camera(self):
        f = G.Framing((1200,800),(600,400))
        f.update(f.current.scale(2).locate((.46,.39)))
        single = f.current
        f.toggle("rows")
        self.assertAlmostEqual(f.current.center[0],.46,delta=.02)
        self.assertEqual(f.current.center[1],.39)
        self.assertIsNotNone(f.pick((200,385)))
        f.update(f.current.locate((.31,.74)))
        second = f.current
        f.toggle("columns")
        self.assertEqual(f.active,0)
        f.update(f.current.scale(1.5))
        columns = f.cameras
        f.toggle("rows")
        self.assertIs(f.current,second)
        f.toggle("columns")
        self.assertEqual(f.cameras,columns)
        f.toggle("columns")
        self.assertIs(f.current,single)
        self.assertRaises(ValueError,f.update,second)
        self.assertRaises(ValueError,f.toggle,"single")
        self.assertRaises(ValueError,G.regions,(8,9),"rows")

    def test_holding_first_region_routes_adjustments_to_b_only(self):
        f = G.Framing((1200,800),(600,400))
        self.assertRaises(ValueError,f.hold,True)
        for axis in G.AXES:
            f.toggle(axis)
            self.assertRaises(ValueError,f.hold,1)
            self.assertIsNotNone(f.pick((100,100)))
            a = f.current
            f.hold(True)
            self.assertEqual(f.active,1)
            self.assertIsNone(f.pick((100,100)))
            f.update(f.current.scale(4))
            self.assertIs(f.cameras[0],a)
            f.hold(False)
            self.assertIsNotNone(f.pick((100,100)))
            self.assertIs(f.current,a)
            f.hold(True)
            f.toggle(axis)
            self.assertFalse(f.held)
            self.assertIsNone(f.axis)

    def test_invalid_fit_is_rejected(self):
        c = G.Camera(G.SAMPLE,(400,300))
        for change in (dict(source=(0,120)),dict(box=(380,math.nan)),dict(zoom=5),dict(zoom=True),
                       dict(center=(.5,math.inf)),dict(box=(1,)),dict(zoom=math.nan)):
            with self.assertRaises(ValueError):
                replace(c,**change)


class Markup(unittest.TestCase):
    def test_letterboxes_projections_and_local_coordinates(self):
        rng = random.Random(243321)
        checked = 0
        for axis in (None,"rows","columns"):
            for _ in range(1200):
                w,h = rng.uniform(480,2600),rng.uniform(294,2600)
                f = G.Framing((rng.uniform(320,2560),rng.uniform(160,2200)),(w,h))
                if axis:
                    f.toggle(axis)
                f.update(f.current.scale(rng.uniform(1.,4.)).locate((rng.random(),rng.random())))
                if axis:
                    f.hold(True)
                s = mod.Ink.Sheet(f,True)
                x,y,a,b = s.bounds
                left,top,pw,ph = s.pane
                self.assertGreater(min(a,b),0)
                self.assertTrue(x>=0 and y>=0 and x+a<=pw+1e-7 and y+b<=ph+1e-7)
                u,v = rng.random(),rng.random()
                pt = (x+a*u+left,y+b*v+top)
                found = s.point(pt)
                self.assertAlmostEqual(found[0],u*a)
                self.assertAlmostEqual(found[1],(1.-v)*b)
                self.assertIsNone(s.point((left+x-.01,top+y+.1)))
                self.assertIsNone(s.point((left+x+.5,top+y+b+.01)))
                self.assertIsNone(s.point((math.nan,0)))
                ox,oy,aw,ah = s.projection((23,53,pw*.35,ph*.35))
                self.assertAlmostEqual(ox+u*aw,23+(x+a*u)*.35)
                self.assertAlmostEqual(oy+(1.-v)*ah,53+(ph-y-b*v)*.35)
                if axis:
                    other = f.panes[1]
                    self.assertIsNone(s.point((other[0]+1,other[1]+1)))
                    f.update(f.current.scale(1.1))
                    self.assertTrue(s.matches(f))
                    f.hold(False)
                else:
                    f.update(f.current.scale(2.))
                self.assertFalse(s.matches(f))
                checked += 1
        self.assertEqual(checked,3600)

    def test_ink_history_never_leaves_frozen_frame(self):
        f = G.Framing(G.SAMPLE,(800,600))
        f.toggle("rows")
        f.hold(True)
        s = mod.Ink.Sheet(f,True)
        a,b = object(),object()
        x,y,w,h = s.bounds
        self.assertTrue(s.stroke(a,"down",(x+12,y+15),.3))
        self.assertFalse(s.stroke(b,"move",(0,300),.9))
        self.assertFalse(s.stroke(b,"up",(0,300),None))
        s.stroke(a,"pressure",(0,0),.77)
        s.stroke(a,"move",(1000,550),.5)
        s.stroke(a,"up",(1000,550),0.)
        self.assertEqual(s.board.strokes[0].points[-1],(1.,0.,.5))
        self.assertEqual(s.board.strokes[0].points[0][2],.77)
        s.tool("clear")
        self.assertFalse(s.board.strokes)
        s.tool("undo")
        self.assertTrue(s.board.strokes)
        s.tool("redo")
        self.assertFalse(s.board.strokes)
        s.stroke(a,"down",(x+12,y+15),None)
        self.assertTrue(s.tracking)
        s.discard()
        self.assertFalse(s.tracking or s.source or s.renderer or s.board.strokes)
        self.assertFalse(s.board.points or s.board.past or s.board.future)
        self.assertFalse(s.stroke(a,"up",(50,90),None))


class Safety(unittest.TestCase):
    def test_only_independent_verified_secondary(self):
        self.assertEqual(G.destination(LAYOUT),LAYOUT["screens"][1])
        for invalid in (None,[],{},dict(LAYOUT,primary=20),dict(LAYOUT,drawing=1),
                        dict(LAYOUT,mirrored=True),dict(LAYOUT,pen_area={}),dict(LAYOUT,screens=57),
                        dict(LAYOUT,screens=LAYOUT["screens"]*2),dict(LAYOUT,primary=True)):
            self.assertIsNone(G.destination(invalid))
        for change in (dict(builtin=True),dict(visible=(0,0,1704,980)),dict(visible=None),
                       dict(id=1),dict(visible=(-1704,0,270,360)),dict(frame=(-1704,0,1704,math.nan))):
            layout = copy.deepcopy(LAYOUT)
            layout["screens"][1].update(change)
            self.assertIsNone(G.destination(layout))

    def test_loading_plugin_or_practicing_does_not_load_native_component(self):
        self.assertIsNone(Feed._handle)
        with patch.object(Feed,"create") as create:
            c = mod.create()
            c.zoom(3)
            c.locate((.8,.6))
            c.end()
            c.close()
            create.assert_not_called()
        self.assertIsNone(Feed._handle)
        with patch.object(sys,"frozen",True,create=True), patch.object(
                sys,"executable","/test.app/Contents/MacOS/MipadDPTouch"):
            self.assertEqual(Feed.library(),Path("/test.app/Contents/Frameworks/libDPTWindowFeed.dylib"))
            self.assertFalse(Feed.available())

    def test_only_stop_or_cancel_while_picker_is_open(self):
        other = Mock(is_visible=False)
        view = Mock(is_visible=True,choosing=True)
        app = Mock(_plug_ctls=dict(touchview=view,touchink=other))
        X.toggle(app,"touchink",other)
        other.toggle.assert_not_called()
        view.hide.assert_not_called()
        app._warn.assert_called_once()
        view.choosing = False
        other.toggle.side_effect = lambda:setattr(other,"is_visible",True)
        X.toggle(app,"touchink",other)
        view.hide.assert_called_once()
        view.is_visible = False
        app._digitizer_ui = Mock(routing=True)
        X.toggle(app,"touchview",view)
        view.toggle.assert_not_called()


if __name__=="__main__":
    unittest.main()
