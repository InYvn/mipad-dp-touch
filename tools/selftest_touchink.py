"""Synthetic pressure, drawing, editing and rendering, without opening a panel."""
import math
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch
from preview_test_support import plugin


def setUpModule():
    global mod, I, P
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    mod = plugin("touchink", tmp.name)
    I, P = mod.I, mod.Paint


SIZE = (800,600)


def stroke(board, tool, start, end):
    pen = I.Pen()
    pen.select(tool)
    board.begin(pen,SIZE,start,.18,0.)
    board.move(end,.9,.2)
    board.end()


class InkTest(unittest.TestCase):
    def setUp(self):
        self.board = I.Board()
        self.pen = I.Pen()

    def test_sparse_eraser_remove_intersections_and_undo_entire_drag(self):
        b = self.board
        for x in (110,210,310,410):
            stroke(b,"pen",(x,50),(x,550))
        saved = b.strokes
        stroke(b,"erase",(70,250),(370,250))
        self.assertEqual(b.strokes, saved[-1:])
        b.edit("undo")
        self.assertEqual(b.strokes, saved)
        b.edit("redo")
        self.assertEqual(b.strokes, saved[-1:])
        b.edit("clear")
        self.assertFalse(b.strokes)
        b.edit("undo")
        self.assertEqual(b.strokes, saved[-1:])
        stroke(b,"marker",(0,60),(700,330))
        b.edit("redo")
        self.assertEqual(len(b.strokes), 2)

    def test_erase_outlines_not_interiors_and_dots(self):
        for shape in ("box","ellipse"):
            b = I.Board()
            stroke(b,shape,(100,100),(700,500))
            stroke(b,"erase",(400,300),(460,300))
            self.assertEqual(len(b.strokes),1)
            stroke(b,"erase",(60,290),(160,310))
            self.assertFalse(b.strokes)
        b = self.board
        b.begin(self.pen,SIZE,(120,120),.3,0.)
        b.end()
        self.assertEqual(len(b.strokes[0].points),1)
        stroke(b,"erase",(120,120),(120,120))
        self.assertFalse(b.strokes)

    def test_bounds_limits_and_cancel_do_not_damage_history(self):
        b, p = self.board, self.pen
        b.begin(p, SIZE, (-1,11), None, 0.)
        self.assertIsNone(b.tool)
        b.begin(p, SIZE, (12,25), None, 0.)
        b.move((float("nan"),1), None, .1)
        self.assertEqual(len(b.points),1)
        b.move((1010,-3), None,.2)
        self.assertEqual(b.points[-1],(1.,0.,.60))
        b.cancel()
        self.assertFalse(b.strokes)
        with patch.object(I,"POINT_LIMIT",8):
            for _ in range(12):
                stroke(b, "pen", (8,9), (111,183))
            self.assertEqual(len(b.strokes),4)
            self.assertTrue(b.notice)
            b.edit("clear")
            stroke(b, "pen", (8,9), (120,190))
            b.edit("undo")
            b.edit("undo")
            self.assertEqual(len(b.strokes),4)
        for i in range(50):
            stroke(b, "pen", (i, 25), (70,65))
        self.assertLessEqual(len(b.past), I.HISTORY)

    def test_transient_tools_do_not_appear_in_export(self):
        b,p = self.board, self.pen
        stroke(b,"pen",(7,8),(630,471))
        original = P.png(b,SIZE,1)
        for tool in ("spot","laser","erase","marker","line"):
            p.select(tool)
            b.begin(p,SIZE,(170,170),None,1.)
            b.move((385,311),None,1.1)
            self.assertEqual(P.png(b,SIZE,1),original)
            if tool in ("spot","laser"):
                b.end()
                self.assertEqual(P.png(b,SIZE,1),original)
                if tool == "laser":
                    self.assertTrue(b.age(1.2))
                    self.assertFalse(b.age(2.))
            b.cancel()

    def test_png_alpha_scale_and_pressure(self):
        b,p = self.board,self.pen
        b.begin(p,SIZE,(80,120),.08,0)
        b.move((720,120),.08,.2)
        b.end()
        b.begin(p,SIZE,(80,370),1.,.3)
        b.move((720,370),1.,.4)
        b.end()
        stroke(b, "marker", (40,240),(740,240))
        data = P.png(b,SIZE)
        self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
        rep = P.A.NSBitmapImageRep.imageRepWithData_(data)
        self.assertEqual((rep.pixelsWide(),rep.pixelsHigh()),(1600,1200))
        def alpha(y):
            return rep.colorAtX_y_(500, round(1200-2*y)).alphaComponent()
        self.assertEqual(alpha(590),0)
        self.assertAlmostEqual(alpha(240),.34,delta=.02)
        self.assertGreater(alpha(372),.95)
        self.assertLess(alpha(122),.05)
        self.assertGreater(alpha(120),.95)

    def test_render_all_shapes_and_held_effects(self):
        b,p=self.board,self.pen
        for i,key in enumerate(I.SHAPES):
            stroke(b,key,(50,110*i+10),(610,110*i+90))
        q=P.Q
        ctx=q.CGBitmapContextCreate(None,800,600,8,3200,q.CGColorSpaceCreateDeviceRGB(),
                                    q.kCGImageAlphaPremultipliedLast)
        r=P.Renderer()
        for key in ("erase","laser","spot","pen"):
            p.select(key)
            b.begin(p,SIZE,(83,82),None,1.)
            b.move((489,384),.65,1.05)
            r.draw(ctx,b,(0,0,800,600), now=1.1)
            b.cancel()
        self.assertEqual(len(r.cache),len(I.SHAPES))
        r.draw(ctx,b,(17,30,600,450), live=False)
        self.assertEqual(r.size,(600,450))

    def test_grid_supports_portrait_desktops(self):
        for w in range(560,2001,7):
            (width,height), frames=mod.T.grid(mod.V.KEYS,w)
            self.assertLessEqual(width,w)
            self.assertEqual(len(frames),len(mod.V.KEYS))
            for x,y,b,h in frames.values():
                self.assertTrue(x>=0 and y>=0 and x+b<=width and y+h<=height and b>=38)
        with self.assertRaises(ValueError):
            mod.T.grid(mod.V.KEYS,280)

    def test_atomic_file_export(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"ink.png"
            path.write_bytes(b"old")
            with patch.object(P.os, "replace", side_effect=OSError):
                with self.assertRaises(OSError):
                    P.write_file(path,b"test")
            self.assertEqual(path.read_bytes(),b"old")
            self.assertEqual(list(path.parent.iterdir()),[path])
            P.write_file(path,b"new")
            self.assertEqual(path.read_bytes(),b"new")


if __name__ == "__main__":
    unittest.main()
