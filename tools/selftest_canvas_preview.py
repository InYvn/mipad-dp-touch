"""Synthetic tablet -> main -> local video projections. No displays or input devices."""
import math
import random
import unittest
from types import SimpleNamespace

from selftest_digitizer import D,BOTH,REVERSED
import dptouch_canvas_preview as Canvas


class CanvasChecks(unittest.TestCase):
    def test_all_panel_orientations_and_intermediate_focus_levels(self):
        rng = random.Random(24198)
        count = 0
        for system in (0,90,180,270):
            landscape = system%180==0
            pw,ph = (1704,1136) if landscape else (1136,1704)
            info = [BOTH[0],dict(BOTH[1],rotation=system,bounds=(-pw,140,pw,ph))]
            for angle in (0,90,180,270):
                src = D.bind(info,{"panel_rotation":angle},55,4321.)
                for region in (src.full,(59,62,1078,913),(1813,44,96,562),(26,157,370,96)):
                    for percentage in D.SCALES:
                        try:
                            start = D.Plan(src,region,percentage)
                        except ValueError:
                            self.assertLess(min(D._view(angle,region,percentage)[2:]),.08)
                            continue
                        for zoom in D.LEVELS:
                            for point in ((0,0),(1,1),(.45,.58),(rng.random(),rng.random())):
                                plan = start.aim(zoom,point)
                                area,crop,turn = Canvas.projection(plan)
                                self.assertEqual(turn,(system-angle)%360)
                                self.assertEqual((*crop.origin,*crop.size),plan.crop)
                                for k in range(9):
                                    # Project a real-addressable pen sample into the target,
                                    # then compare the inverse video projection to the nib.
                                    u,v = (k%3)/2,(k//3)/2
                                    ax,ay,aw,ah = plan.mapping.viewport
                                    physical = D.MAP.PanelMap((-angle)%360).point(ax+u*aw,ay+v*ah)
                                    tx,ty = D.MAP.PanelMap(system).point(*physical)
                                    sample = SimpleNamespace(x=u*32767,y=v*32767)
                                    sx,sy = plan.position(sample,32767)
                                    x,y,w,h = region
                                    a,b,sw,sh = plan.crop
                                    cx = ((sx-x)/(w-1)-a)/sw
                                    cy = ((sy-y)/(h-1)-b)/sh
                                    du,dv = D.MAP.PanelMap(turn).point(cx,cy)
                                    actual = area.origin.x+du*area.size.width,area.origin.y+(1-dv)*area.size.height
                                    self.assertLess(math.dist(actual,(tx*pw,(1-ty)*ph)),1.e-7)
                                    count += 1
        self.assertGreater(count,16000)

    def test_consent_describes_original_area_not_only_zoomed_crop(self):
        src = D.bind(BOTH,{},33,133.)
        p = D.Plan(src,(23,116,802,491)).aim(4,(.72,.5))
        text = Canvas.consent(p)
        self.assertIn("整块显示器",text)
        self.assertIn("802 × 491",text)
        self.assertIn("其他窗口",text)
        self.assertIn("通知",text)
        self.assertNotIn(str(src.device),text)
        self.assertIn("整个主屏",Canvas.consent(D.Plan(src,src.full)))

    def test_tablet_primary_changes_picker_target_but_not_local_crop(self):
        usual = D.bind(BOTH,{},33,133.)
        swapped = D.bind(REVERSED,{},33,133.)
        region = (23,116,802,491)
        a,b = [D.Plan(src,region).aim(4,(.72,.5)) for src in (usual,swapped)]
        self.assertEqual(Canvas.projection(a),Canvas.projection(b))
        self.assertIn("扩展屏「G27q-30」",Canvas.consent(b))
        self.assertIn("向右 23、向下 116",Canvas.consent(b))
        self.assertNotIn("主屏",Canvas.consent(b))


if __name__=="__main__":
    unittest.main()
