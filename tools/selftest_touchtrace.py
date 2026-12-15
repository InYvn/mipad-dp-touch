"""Synthetic data only. Never opens a window or an image chosen by a user."""
from dataclasses import replace
import copy
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock,patch

from Foundation import NSMutableData
import Quartz as Q

from preview_test_support import plugin, LAYOUT
import dptouch_mapping as MAP
import dptouch_digitizer as D
import dptouch_arrangement as ARR
import dptouch_plugin_screens as S


def setUpModule():
    global mod,G,I,P
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    mod = plugin("touchtrace",temp.name)
    G,I,P = mod.G,mod.I,mod.Paint


def bitmap(w,h):
    return Q.CGBitmapContextCreate(None,w,h,8,w*4,Q.CGColorSpaceCreateDeviceRGB(),
                                   Q.kCGImageAlphaPremultipliedLast|Q.kCGBitmapByteOrder32Big)


def fixture(kind="public.png",w=120,h=80,orientation=1):
    c = bitmap(w,h)
    for x,y,col in ((0,0,(1,0,0)),(0,.5,(0,1,0)),(.5,.5,(0,0,1))):
        Q.CGContextSetRGBFillColor(c,*col,1.)
        Q.CGContextFillRect(c,((x*w,y*h),(w/2,h/2)))
    data = NSMutableData.data()
    out = Q.CGImageDestinationCreateWithData(data,kind,1,None)
    Q.CGImageDestinationAddImage(out,Q.CGBitmapContextCreateImage(c),
                                  {Q.kCGImagePropertyOrientation:orientation})
    if not Q.CGImageDestinationFinalize(out):
        raise RuntimeError("fixture encode")
    return bytes(data)


def pixels(c):
    image = Q.CGBitmapContextCreateImage(c)
    return bytes(Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(image)))


def pixel(data,size,p):
    x,y = map(int,p)
    w,h = size
    assert 0<=x<w and 0<=y<h,(p,size)
    i = ((h-1-y)*w+x)*4
    return tuple(data[i:i+4])


def ink_layout(system,angle,percent,region,level=1,center=(.5,.5)):
    pair = ARR.Layout(1,20,(1440,900),(1704,1136),(-1704,-236),(0,system))
    source = D.Binding(pair,angle,1,100.,(),())
    plan = D.Plan(source,region,percent).aim(level,center)
    panel = Mock(routing=True,plan=plan,picker=None,session=1)
    engine = Mock()
    engine.active_digitizer.return_value = plan
    layout = copy.deepcopy(LAYOUT)
    layout["rotation"] = layout["screens"][1]["rotation"] = system
    return S._pen_surface(layout,panel,engine),plan


class Geometry(unittest.TestCase):
    def test_extended_tablet_only(self):
        self.assertEqual(G.target(LAYOUT).area,(0,0,1704,1110))
        for bad in (None,{},dict(LAYOUT,primary=20),dict(LAYOUT,mirrored=True),
                    dict(LAYOUT,drawing=1),dict(LAYOUT,tablet=21),
                    dict(LAYOUT,screens=LAYOUT["screens"]*2),
                    dict(LAYOUT,pen_area={}),dict(LAYOUT,pen_area=None)):
            self.assertIsNone(G.target(bad))
        for edit in (dict(builtin=True),dict(visible=(-1704,0,1800,1000)),
                     dict(frame=(-1704,0,1704,0)),dict(visible=(float("nan"),0,100,100))):
            self.assertIsNone(G.target(dict(LAYOUT,screens=[dict(LAYOUT["screens"][1],**edit)])))
        layout,plan = ink_layout(90,180,60,(91,32,800,700))
        for edit in (dict(turn=45),dict(view=(0,.1,1,1)),dict(view=(0,0,1,.0001)),
                     dict(size=(600,300000)),dict(size=(64,740))):
            self.assertIsNone(G.target(dict(layout,pen_area=dict(layout["pen_area"],**edit))))

    def test_real_pen_path_all_orientations(self):
        rnd = random.Random(73128)
        for angle in range(0,360,90):
            for system in range(0,360,90):
                for scale in D.SCALES:
                    for region in ((0,0,1440,900),(399,41,478,798),(210,320,970,348)):
                        layout,plan = ink_layout(system,angle,scale,region)
                        surface = G.target(layout)
                        self.assertTrue(surface.pen)
                        x,y,w,h = plan.mapping.viewport
                        for i in range(20):
                            u,v = (i%2,i//2) if i<4 else (rnd.random(),rnd.random())
                            raw = MAP.PanelMap((-angle)%360).point(x+u*w,y+v*h)
                            display = MAP.PanelMap(system).point(*raw)
                            point = (display[0]*1704,(1-display[1])*1136)
                            expected = (u*(region[2]-1),(1-v)*(region[3]-1))
                            # Reference painted under a raw pen point and the
                            # matching sample on the Mac must point at the same detail.
                            for a,b in zip(surface.unproject(point),expected):
                                self.assertAlmostEqual(a,b,places=8)
                            for a,b in zip(surface.project(expected),point):
                                self.assertAlmostEqual(a,b,places=8)

    def test_detail_projection_follows_verified_pen_without_reframing_the_art(self):
        rng = random.Random(71486)
        cases = 0
        for angle in range(0,360,90):
            for system in range(0,360,90):
                for scale in D.SCALES:
                    rect = 399,41,478,798
                    before,root = ink_layout(system,angle,scale,rect)
                    for level in (2,4):
                        for center in ((0,0),(.62,.41),(1,1)):
                            layout,plan = ink_layout(system,angle,scale,rect,level,center)
                            self.assertTrue(G.same_canvas(before,layout))
                            surface = G.target(layout)
                            self.assertEqual(surface.level,level)
                            self.assertEqual(surface.area,G.target(before).area)
                            x,y,w,h = root.mapping.viewport
                            for i in range(10):
                                u,v = (i%2,i//2) if i<4 else (rng.random(),rng.random())
                                raw = MAP.PanelMap((-angle)%360).point(x+u*w,y+v*h)
                                dx,dy = MAP.PanelMap(system).point(*raw)
                                sheet = dx*1704,(1-dy)*1136
                                px,py = plan.position(Mock(x=u,y=v),1.)
                                paper = px-rect[0],rect[3]-1-(py-rect[1])
                                for a,b in zip(surface.unproject(sheet),paper):
                                    self.assertAlmostEqual(a,b,places=8)
                                for a,b in zip(surface.project(paper),sheet):
                                    self.assertAlmostEqual(a,b,places=8)
                                cases+=1
        self.assertEqual(cases,2880)
        guide = layout["pen_area"]
        for change in (dict(session=2),dict(size=(200,150)),dict(turn=90),
                       dict(view=(0,0,1,1))):
            self.assertFalse(G.same_canvas(before,dict(layout,pen_area=dict(guide,**change))))
        for crop in ((),None,(0,0,.5,.25),(0,0,.4,.4),(.9,0,.25,.25),(-.1,0,.25,.25),
                     (float("nan"),0,1,1)):
            self.assertIsNone(G.target(dict(layout,pen_area=dict(guide,crop=crop))))


    def test_drag_zoom_clip_and_selection(self):
        base = G.target(LAYOUT)
        self.assertEqual(base.selection((1900,1230),(240,94)).area,(240,94,1464,1016))
        for end in ((34,2000),(3000,-50)):
            with self.assertRaises(ValueError):
                base.selection((0,0),end)
        layout,_ = ink_layout(90,0,80,(0,0,1024,768))
        with self.assertRaises(ValueError):
            G.target(layout).selection((0,0),(640,400))
        rng = random.Random(711)
        for _ in range(1500):
            source = (rng.randint(1,16384),rng.randint(1,16384))
            size = (rng.randint(96,6000),rng.randint(96,6000))
            pose = G.Pose(rng.randint(10,400),rng.choice([0,90,180,270]))
            pose = pose.move((rng.uniform(-1e4,1e4),rng.uniform(-1e4,1e4)),source,size)
            pose = pose.rotate(source,size).scale(rng.randint(-100,1000),source,size)
            x,y,w,h = pose.rect(source,size)
            self.assertTrue(10<=pose.zoom<=400)
            self.assertTrue(x+w>0 and y+h>0 and x<size[0] and y<size[1])
            self.assertAlmostEqual((h/w if pose.angle%180 else w/h),source[0]/source[1])
        pose = G.Pose().scale(150,(240,180),(480,360),(120,90))
        self.assertEqual(pose.rect((240,180),(480,360)),(-60,-45,720,540))


class Images(unittest.TestCase):
    def test_real_png_jpeg_orientation_and_decode_cap(self):
        self.assertEqual(I.decode(fixture()).size,(120,80))
        jpeg = I.decode(fixture("public.jpeg",orientation=6))
        self.assertEqual(jpeg.size,(80,120))
        self.assertEqual(I.decode(fixture(w=4000,h=200)).size,(I.MAX_OUTPUT,170))
        with patch.object(I,"MAX_AREA",120*80-1):
            with self.assertRaises(ValueError):
                I.decode(fixture())
        with patch.object(I,"MAX_EDGE",119):
            with self.assertRaises(ValueError):
                I.decode(fixture())

    def test_bad_input_and_bounded_regular_file(self):
        for bad in (b"",b"%PDF",b"GIF89a",I.PNG,I.JPEG,fixture()[:-2],fixture("public.jpeg")[:-2]):
            with self.assertRaises(ValueError):
                I.decode(bad)
        with tempfile.TemporaryDirectory() as tmp:
            loc = Path(tmp)
            path = loc/"private-name"
            path.write_bytes(fixture())
            self.assertNotIn(path.name,str(I.read(path)))
            (loc/"alias").symlink_to(path)
            os.mkfifo(loc/"pipe")
            for p in (loc,loc/"missing",loc/"alias",loc/"pipe"):
                with self.assertRaises(ValueError):
                    I.read(p)
            with patch.object(I,"MAX_FILE",20):
                with self.assertRaises(ValueError):
                    I.read(path)

    def test_actual_color_quadrants_in_all_preview_and_drawing_transforms(self):
        image = I.decode(fixture())
        size = (420,360)
        for turn in range(0,360,90):
            surface = G.Surface((-420,0,*size),(60,80,300,200),(320,240),turn,True)
            for flip in (False,True):
                for angle in range(0,360,90):
                    pose = G.Pose(angle=angle,flip=flip)
                    c = bitmap(*size)
                    P.render(c,surface,image,pose,alpha=.6)
                    data = pixels(c)
                    w,h = pose.rect(image.size,surface.size)[2:]
                    for u,v,expected in [(-1,-1,(153,0,0,153)),(-1,1,(0,153,0,153)),
                                           (1,1,(0,0,153,153)),(1,-1,(0,0,0,0))]:
                        for _ in range(angle//90):
                            u,v = v,-u
                        test = (160+(-u if flip else u)*w/4,120+v*h/4)
                        got = pixel(data,size,surface.project(test))
                        self.assertTrue(all(abs(a-b)<=1 for a,b in zip(got,expected)),
                                        (turn,angle,flip,test,got,expected))
                    self.assertEqual(pixel(data,size,(2,5)),(0,0,0,0))

    def test_detail_exposes_the_same_quadrant_as_the_nib_in_every_rotation(self):
        image = I.decode(fixture())
        size = 320,220
        for turn in range(0,360,90):
            for n in (2,4):
                for a,b,expected in ((0,0,(0,255,0,255)),(1,0,(0,0,255,255)),
                                     (0,1,(255,0,0,255)),(1,1,(0,0,0,0))):
                    crop = a*(1-1/n),b*(1-1/n),1/n,1/n
                    sheet = G.Surface((-320,0,*size),(10,10,300,200),(600,400),turn,True,crop)
                    c = bitmap(*size)
                    P.render(c,sheet,image,G.Pose())
                    data = pixels(c)
                    for probe in ((150,110),(73,35),(260,136)):
                        self.assertEqual(pixel(data,size,probe),expected,(turn,n,a,b))
                    self.assertEqual(pixel(data,size,(4,6)),(0,0,0,0))


    def test_grid_and_demo_remain_inside_the_target(self):
        c = bitmap(400,320)
        surface = G.Surface((-400,0,400,320),(50,60,300,200),(300,200))
        P.render(c,surface,I.DEMO,G.Pose(155),True)
        data = pixels(c)
        self.assertGreater(sum(1 for a in data[3::4] if a),3000)
        self.assertFalse(any(a for i,a in enumerate(data[3::4])
                             if not (50<=i%400<350 and 60<=i//400<260)))


if __name__ == "__main__":
    unittest.main()
