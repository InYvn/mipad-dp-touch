"""Window placement on synthetic AX objects. No running app or real window queries."""
import os
import random
import tempfile
import unittest
from unittest.mock import Mock, patch

from preview_test_support import LAYOUT, plugin
from contextlib import ExitStack


def setUpModule():
    global L, W
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    module = plugin("touchport", tmp.name)
    L, W = module.L, module.W


class Window:
    def __init__(self, rect=(30, 70, 980, 710), fixed=False):
        self.rect = rect
        self.writes = []
        self.dead = False
        self.fixed = fixed
        self.pending = None

    def read(self):
        if self.dead:
            raise L.Refused("已关闭")
        return self.rect

    def check(self, resize):
        if resize and self.fixed:
            raise L.Refused("固定尺寸")

    def write(self, attr, value):
        assert attr in ("position", "size")
        self.pending = self.rect[:2]+value if attr == "size" else value+self.rect[2:]
        self.writes.append((attr, value))

    def commit(self):
        if self.pending:
            self.rect, self.pending = self.pending, None


def run(move):
    for i in range(30):
        move.step(LAYOUT, i*.12)
        move.window.commit()
        if move.done:
            return move
    raise AssertionError("move did not finish")


class WindowTests(unittest.TestCase):
    def test_all_sides_and_retina_sizes(self):
        rng = random.Random(415)
        for _ in range(1000):
            x, y = rng.randint(-3000, 3000), rng.randint(-2000, 2000)
            w, h = rng.randint(590, 4000), rng.randint(380, 2500)
            area = (x, y, w, h)
            old = (42, 22, rng.randint(200, w), rng.randint(250, h))
            keep, fit, left, right = [L.placement(area, old, mode) for mode in L.MODES]
            self.assertEqual(keep[2:], old[2:])
            self.assertEqual(fit, area)
            self.assertEqual(left[0]+left[2]+8, right[0])
            self.assertEqual(right[0]+right[2], x+w)
            for a, b, width, height in (keep, fit, left, right):
                self.assertTrue(x<=a and y<=b and a+width<=x+w and b+height<=y+h)

    def test_cross_screens_and_undo_exact_window(self):
        for mode in L.MODES:
            w = Window()
            old = w.rect
            move = run(L.Move.begin(w, LAYOUT, "tablet", mode))
            self.assertTrue(move.ok)
            self.assertEqual(w.rect, L.placement(LAYOUT["screens"][1]["work"], old, mode))
            undo = run(L.Move.restore(move.record, LAYOUT))
            self.assertTrue(undo.ok)
            self.assertEqual(w.rect, old)
        w = Window((-1704, -210, 1704, 1110))
        move = run(L.Move.begin(w, LAYOUT, "mac", "fit"))
        self.assertTrue(move.ok)
        self.assertEqual(w.rect, LAYOUT["screens"][0]["work"])
        self.assertEqual(w.writes[0][0], "size")

    def test_reject_nonresizable_oversized_and_mirrored(self):
        w = Window(fixed=True)
        for layout in (None, dict(LAYOUT, mirrored=True), dict(LAYOUT, screens=LAYOUT["screens"][1:])):
            with self.assertRaises(L.Refused):
                L.Move.begin(w, layout, "tablet", "keep")
        with self.assertRaises(L.Refused):
            L.Move.begin(w, LAYOUT, "tablet", "left")
        with self.assertRaises(L.Refused):
            L.Move.begin(Window((0,0,3408,2272)), LAYOUT, "tablet", "keep")
        self.assertFalse(w.writes)
        self.assertTrue(run(L.Move.begin(w, LAYOUT, "tablet", "keep")).ok)

    def test_late_ack_and_rejected_size_restore(self):
        w = Window()
        initial = w.rect
        task = L.Move.begin(w, LAYOUT, "tablet", "fit")
        task.step(LAYOUT, 0)
        task.step(LAYOUT, .2)
        self.assertEqual(len(w.writes), 1)
        w.commit()
        task.step(LAYOUT, .25)
        self.assertEqual(w.writes[-1][0], "size")
        w.pending = None
        task.step(LAYOUT, .85)
        self.assertTrue(task.rolling)
        self.assertFalse(run(task).ok)
        self.assertEqual(w.rect, initial)
        self.assertIn("已恢复", task.message)

    def test_no_replay_after_manual_move_disconnect_or_close(self):
        for change in ("manual", "disconnect", "closed"):
            w = Window()
            task = L.Move.begin(w, LAYOUT, "tablet", "fit")
            task.step(LAYOUT, 0)
            if change == "manual":
                w.rect = (0, 0, 600, 750)
            if change == "closed":
                w.dead = True
            task.step(None if change == "disconnect" else LAYOUT, .8)
            self.assertTrue(task.done)
            self.assertFalse(task.ok)
            self.assertEqual(len(w.writes), 1)
        w = Window()
        move = run(L.Move.begin(w, LAYOUT, "tablet", "fit"))
        with self.assertRaises(L.Refused):
            L.Move.restore(move.record, None)
        w.rect = (12,60,953,722)
        with self.assertRaises(L.Refused):
            L.Move.restore(move.record, LAYOUT)
        w.dead = True
        with self.assertRaises(L.Refused):
            L.Move.restore(move.record, LAYOUT)


class SyntheticAXTests(unittest.TestCase):
    def setUp(self):
        ax, q = W.AX, W.Q
        self.attrs = dict(AXFocusedWindow="synthetic", AXRole="AXWindow", AXSubrole="AXStandardWindow",
                          AXMinimized=False, AXModal=False, AXFullScreen=False, AXSheets=None,
                          AXPosition=ax.AXValueCreate(1, q.CGPointMake(-40,30)),
                          AXSize=ax.AXValueCreate(2, q.CGSizeMake(720, 480)))
        self.read = []
        self.process = W.App(os.getpid()+100, 456., "Demo")
        def read(element, name, _):
            self.read.append(name)
            return (0, self.attrs[name])
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(W.App, "live", return_value=True))
        stack.enter_context(patch.object(ax, "AXUIElementCopyAttributeValue", side_effect=read))
        for function, value in (("AXIsProcessTrusted",True), ("AXUIElementCreateApplication", "app"),
                                ("AXUIElementGetPid", (0,self.process.pid)), ("AXUIElementSetMessagingTimeout", 0),
                                ("AXUIElementIsAttributeSettable",(0, True))):
            stack.enter_context(patch.object(ax, function, return_value=value))
        self.write = stack.enter_context(patch.object(ax, "AXUIElementSetAttributeValue", return_value=0))

    def test_values_via_real_pyobjc_structs_only(self):
        win = W.Window(self.process)
        self.assertEqual(win.read(), (-40,30,720,480))
        win.check(True)
        for attr, kind, name in (("position", 1, "AXPosition"), ("size", 2, "AXSize")):
            win.write(attr, (500, 300))
            element, prop, raw = self.write.call_args.args
            self.assertEqual((element, prop), ("synthetic", name))
            ok, value = W.AX.AXValueGetValue(raw,kind,None)
            self.assertTrue(ok)
            self.assertEqual(tuple(value),(500,300))
        self.assertFalse({"AXValue", "AXTitle", "AXWindows", "AXDocument"} & set(self.read))

    def test_sheets_modals_and_minimized_leave_window_alone(self):
        for name, state in [("AXSheets", [True]), ("AXFullScreen", True), ("AXModal",True),
                            ("AXSubrole","AXDialog"), ("AXMinimized",True)]:
            with patch.dict(self.attrs, {name:state}):
                with self.assertRaises(L.Refused):
                    L.Move.begin(W.Window(self.process), LAYOUT, "tablet", "fit")
        with patch.object(W.AX, "AXIsProcessTrusted", return_value=False):
            with self.assertRaises(L.Refused):
                W.Window(self.process)
        self.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
