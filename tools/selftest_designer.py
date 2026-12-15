#!/usr/bin/env python3
"""Simulated TouchPort layout authoring only. Never creates an AX object."""
import random
import tempfile
import unittest
from unittest.mock import patch
from copy import deepcopy
from preview_test_support import LAYOUT,plugin


def setUpModule():
    global D,W,L,V,mod
    root = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(root.cleanup)
    mod = plugin("touchport",root.name)
    V = mod.Studio
    D,W,L = V.D,mod.Space,mod.L


def bound(plan):
    for i,t in enumerate(plan.tiles):
        plan.selected = i
        plan.edit("assign",("local.example."+str(i),"窗口 "+str(i+1)))
    return plan


class Editing(unittest.TestCase):
    def integrity(self,m):
        self.assertLessEqual(len(m.tiles),4)
        if m.tiles:
            self.assertIn(m.selected,range(len(m.tiles)))
        for tile in m.tiles:
            self.assertEqual(tile.rect,D.fit(tile.rect,m.areas[tile.side][2:]))
            self.assertTrue(all(type(n) is int for n in tile.rect))
        if m.complete:
            plan = m.result()
            self.assertEqual(len(plan.members),len(m.tiles))
            self.assertEqual(m.rectangles(plan),tuple(t.rect for t in m.tiles))

    def test_no_implicit_binding(self):
        with patch.object(mod.W,"choices") as apps,patch.object(mod.W,"Window") as ax:
            m = D.Studio(W.Plan(),None)
            self.assertFalse(m.connected)
            self.assertFalse(m.dirty)
            with self.assertRaises(L.Refused):
                m.result()
            before = m.snapshot()
            m.edit("rotate")
            self.assertEqual(m.areas["tablet"][2:],D.EXAMPLE["tablet"][2:][::-1])
            m.history(True)
            self.assertEqual(m.snapshot(),before)
            m.history(False)
            self.assertTrue(m.dirty)
            bound(m)
            self.integrity(m)
            with self.assertRaises(L.Refused):
                m.edit("assign",("local.example.0","重复"))
            with self.assertRaises(L.Refused):
                m.edit("assign",("bad id","不合法"))
            m.edit("insert","tablet")
            with self.assertRaises(L.Refused):
                m.edit("insert")
            m.history(True)
            with tempfile.TemporaryDirectory() as root:
                mod.Library(root).save("离线设计",m.result())
                self.assertEqual(mod.Library(root).plans["离线设计"],m.result())
            ax.assert_not_called()
            apps.assert_not_called()

    def test_projection_and_stale_pointer(self):
        m = D.Studio(W.Plan(),LAYOUT)
        self.assertTrue(m.connected)
        self.assertEqual(len(m.tiles),3)
        target = bound(m).result()
        for member,(_,rect) in zip(target.members,target.project(LAYOUT)):
            self.assertEqual(W.normalize(rect,W.screens(LAYOUT)[member.side]),member.box)
        automatic = target.tile(True)
        self.assertEqual(D.Studio(automatic,LAYOUT).result(),automatic)
        before = m.snapshot()
        m.begin("move",m.current.rect[:2])
        m.place("mac",(100,145))
        self.assertEqual(m.current.side,"mac")
        m.place("mac",(float("nan"),1))
        self.assertEqual(m.snapshot(),before)
        m.place("tablet",(-1,1))
        m.commit()
        self.assertEqual(m.snapshot(),before)
        m.begin("resize",(50,120))
        m.place("tablet",(8,10))
        m.cancel()
        self.assertEqual(m.snapshot(),before)
        for x in (701,840,995):
            for y in (496,567,707):
                p = V.Projection((12,236,x/2-26,y-306),m.areas["tablet"])
                for u,v in ((0,0),(.1,.8),(.53,.77),(.99,.98)):
                    xy = tuple(a*b for a,b in zip((u,v),m.areas["tablet"][2:]))
                    for first,second in zip(p.local(p.point(xy)),xy):
                        self.assertAlmostEqual(first,second)

    def test_dividers_at_tjunction(self):
        m = D.Studio(W.Plan(),None)
        m.edit("insert","tablet")
        bound(m)
        self.assertFalse(W.overlap(tuple((t.side,t.rect) for t in m.tiles)))
        for a in (0,1):
            if a:
                m.edit("rotate")
                m.edit("tile")
            primary, = (s for s in D.dividers(m.tiles) if s.axis==a)
            self.assertEqual(primary.first,(1,))
            self.assertEqual(primary.second,(2,3))
            extent = m.areas["tablet"][a+2]
            for target in (1,extent/3+3,extent//2,extent*2/3-3,extent-1):
                original = m.tiles
                point = list(primary.center)
                point[a] = target
                m.begin("divider",primary.center,primary)
                m.place("tablet",point)
                m.commit()
                self.integrity(m)
                for i in (2,3):
                    self.assertEqual(m.tiles[1].rect[a+2]+8,m.tiles[i].rect[a])
                if target!=extent//2:
                    self.assertNotEqual(original,m.tiles)
                    m.history(True)
                self.assertEqual(original,m.tiles)
                self.assertFalse(W.overlap(tuple((t.side,t.rect) for t in m.tiles)))

    def test_fuzz_keeps_tiles_inside_both_screens(self):
        rng = random.Random(990231)
        for run in range(80):
            layout = deepcopy(LAYOUT)
            mac,tab = layout["screens"]
            mac["work"] = (0,24,rng.randrange(870,3024),rng.randrange(532,1800))
            tab["work"] = (-3300,-500,rng.randrange(590,2900),rng.randrange(506,2090))
            m = bound(D.Studio(W.Plan(),layout))
            m.edit("insert",rng.choice(W.SIDES))
            m.edit("assign",("local.example.4","阅读"))
            for step in range(64):
                m.selected = rng.randrange(len(m.tiles))
                cmd = rng.choice(("resize","move","move","move","divider","tile","rows","columns","lead",
                                  "fill","swap","switch","undo","redo"))
                before = m.snapshot()
                try:
                    if cmd in ("move","resize","divider"):
                        lines = tuple(D.dividers(m.tiles))
                        tile = m.current
                        a,b,w,h = tile.rect
                        start = a+w/2,b+h/2
                        divider = rng.choice(lines) if lines else None
                        if cmd=="divider" and divider:
                            start = divider.center
                        m.begin(cmd,start,divider)
                        side = rng.choice(W.SIDES) if cmd=="move" else tile.side
                        for _ in range(3):
                            point = tuple(rng.randrange(z) for z in m.areas[side][2:])
                            m.place(side,point)
                        m.commit()
                    elif cmd in ("undo","redo"):
                        m.history(cmd=="undo")
                    else:
                        m.edit(cmd,rng.randrange(len(m.tiles)))
                except L.Refused:
                    self.assertEqual(m.snapshot(),before)
                self.integrity(m)
                self.assertLessEqual(max(len(m.old),len(m.future)),48)


if __name__=="__main__":
    unittest.main()
