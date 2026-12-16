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
    def __init__(self, rect=(30, 70, 980, 710), fixed=False, pid=1, minimized=False):
        self.app = Mock(pid=pid)
        self.rect = rect
        self.writes = []
        self.dead = False
        self.fixed = fixed
        self.mini = minimized
        self.pending = None

    def read(self):
        if self.dead:
            raise L.Refused("已关闭")
        return self.rect

    def minimized(self):
        return self.mini

    def check(self, resize, *, minimized=False, toggle=False):
        if self.mini != minimized:
            raise L.Refused("窗口状态已变化")
        if resize and self.fixed:
            raise L.Refused("固定尺寸")

    def write(self, attr, value):
        if attr == "minimized":
            assert type(value) is bool and value != self.mini
            self.pending = value
        else:
            assert attr in ("position", "size") and not self.mini
            self.pending = self.rect[:2]+value if attr == "size" else value+self.rect[2:]
        self.writes.append((attr, value))

    def commit(self):
        if type(self.pending) is bool:
            self.mini, self.pending = self.pending, None
        elif self.pending:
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
            keep, fit, left, right, top, bottom = [L.placement(area, old, mode) for mode in L.MODES]
            self.assertEqual(keep[2:], old[2:])
            self.assertEqual(fit, area)
            self.assertEqual(left[0]+left[2]+8, right[0])
            self.assertEqual(right[0]+right[2], x+w)
            self.assertEqual(top[1]+top[3]+8,bottom[1])
            self.assertEqual(bottom[1]+bottom[3],y+h)
            for a, b, width, height in (keep, fit, left, right, top, bottom):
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

    def test_minimized_same_frame_is_an_undoable_change(self):
        target = L.destination(LAYOUT, "tablet")["work"]
        w = Window(target, minimized=True)
        move = run(L.Move.begin(w, LAYOUT, "tablet", "fit"))
        self.assertTrue(move.ok)
        self.assertFalse(w.mini)
        self.assertEqual(w.writes, [("minimized", False)])
        undo = run(L.Move.restore(move.record, LAYOUT))
        self.assertTrue(undo.ok)
        self.assertTrue(w.mini)
        self.assertEqual(w.writes[-1], ("minimized", True))
        self.assertEqual(w.rect, target)

    def test_animation_retries_only_reads_and_times_out(self):
        for replies in (True, False):
            w = Window(minimized=True)
            move = L.Move.begin(w, LAYOUT, "tablet", "left")
            move.step(LAYOUT, 0.)
            w.commit()
            with patch.object(w, "read", side_effect=L.Busy("动画中")) as read:
                move.step(LAYOUT, .08)
                read.assert_not_called()
                move.step(LAYOUT, .52)
                read.assert_called_once()
                self.assertFalse(move.done)
                self.assertEqual(w.writes, [("minimized", False)])
                if not replies:
                    move.step(LAYOUT, 2.)
            if replies:
                move.step(LAYOUT, .65)
                w.commit()
                self.assertTrue(run(move).ok)
            else:
                self.assertTrue(move.done)
                self.assertFalse(move.ok)
                self.assertEqual(len(w.writes), 1)

    def test_refused_resize_rolls_back_restore_and_geometry(self):
        w = Window(minimized=True)
        before = w.rect
        move = L.Move.begin(w, LAYOUT, "tablet", "fit")
        for i in range(35):
            move.step(LAYOUT, i*.15)
            if w.pending and w.writes[-1][0] == "size":
                w.pending = None
            w.commit()
        self.assertTrue(move.done)
        self.assertFalse(move.ok)
        self.assertTrue(w.mini)
        self.assertEqual(w.rect, before)
        self.assertEqual([k for k,_ in w.writes],
                         ["minimized", "position", "size", "position", "minimized"])

    def test_manual_minimize_or_unplug_stops_writes(self):
        w = Window(minimized=True)
        move = L.Move.begin(w, LAYOUT, "tablet", "left")
        move.step(LAYOUT, 0.)
        w.commit()
        move.step(None, .05)
        move.step(LAYOUT, 1.)
        self.assertTrue(move.done)
        self.assertEqual(w.writes, [("minimized", False)])
        placed = run(L.Move.begin(w, LAYOUT, "tablet", "left"))
        w.mini = True
        with self.assertRaisesRegex(L.Refused, "保留"):
            L.Move.restore(placed.record, LAYOUT)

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


class PairTests(unittest.TestCase):
    def setUp(self):
        self.a = Window()
        self.b = Window((410,80,900,680),pid=2)
        self.before = self.a.rect,self.b.rect

    def drain(self,task,start=0,ignore_second=False):
        for i in range(55):
            task.step(LAYOUT,start+i*.12)
            self.a.commit()
            if ignore_second:
                self.b.pending = None
            else:
                self.b.commit()
            if task.done:
                return task
        self.fail("pair did not finish")

    def test_two_windows_one_undo_either_target(self):
        for target in ("tablet","mac"):
            for mode in L.PAIRS:
                result = self.drain(L.Pair.begin(self.a,self.b,LAYOUT,target,mode))
                self.assertTrue(result.ok,result.message)
                self.assertEqual((self.a.rect,self.b.rect),L.pair_placement(LAYOUT,target,mode))
                self.assertTrue(self.drain(L.Pair.restore(result.record,LAYOUT)).ok)
                self.assertEqual((self.a.rect,self.b.rect),self.before)

    def test_both_preflight_before_writing(self):
        for other in (self.a,Window(),Window(fixed=True,pid=2)):
            with self.assertRaises(L.Refused):
                L.Pair.begin(self.a,other,LAYOUT,"tablet","columns")
        self.assertFalse(self.a.writes)
        self.b.dead = True
        with self.assertRaises(L.Refused):
            L.Pair.begin(self.a,self.b,LAYOUT,"tablet","screens")
        self.assertFalse(self.a.writes)

    def test_minimized_companion_and_undo_share_one_record(self):
        self.b.mini = True
        task = L.Pair.begin(self.a, self.b, LAYOUT, "mac", "columns")
        self.assertFalse(self.a.writes or self.b.writes)
        self.assertTrue(self.drain(task).ok)
        self.assertEqual(self.b.writes[0], ("minimized", False))
        self.assertEqual((self.a.rect,self.b.rect), L.pair_placement(LAYOUT,"mac","columns"))
        self.assertTrue(self.drain(L.Group.restore(task.record, LAYOUT)).ok)
        self.assertEqual(self.b.writes[-1], ("minimized", True))
        self.assertEqual((self.a.rect,self.b.rect), self.before)
        self.assertEqual((self.a.mini,self.b.mini), (False,True))

    def test_failed_companion_reminimizes_confirmed_first(self):
        self.a.mini = True
        task = L.Pair.begin(self.a, self.b, LAYOUT, "mac", "columns")
        self.assertFalse(self.drain(task, ignore_second=True).ok)
        self.assertEqual((self.a.rect,self.b.rect), self.before)
        self.assertTrue(self.a.mini)
        self.assertEqual(self.a.writes[-1], ("minimized", True))

    def test_denied_restore_or_later_manual_minimize_preserves_both(self):
        self.b.mini = True
        task = L.Pair.begin(self.a,self.b,LAYOUT,"tablet","columns")
        self.assertFalse(self.drain(task, ignore_second=True).ok)
        self.assertEqual(self.b.writes, [("minimized", False)])
        self.assertEqual(self.a.rect, self.before[0])
        self.b.pending = None
        task = self.drain(L.Pair.begin(self.a,self.b,LAYOUT,"tablet","columns"))
        self.b.mini = True
        changed = self.b.rect
        undo = L.Group.restore(task.record, LAYOUT, keep_changes=True)
        self.assertTrue(self.drain(undo).ok)
        self.assertEqual(undo.skipped, 1)
        self.assertEqual((self.a.rect,self.b.rect), (self.before[0],changed))
        self.assertTrue(self.b.mini)

    def test_rejected_second_only_rolls_back_confirmed_first(self):
        task = L.Pair.begin(self.a,self.b,LAYOUT,"tablet","lead")
        self.drain(task,ignore_second=True)
        self.assertFalse(task.ok)
        self.assertIn("已撤回",task.message)
        self.assertEqual((self.a.rect,self.b.rect),self.before)
        self.assertTrue(self.a.writes)
        self.assertEqual(len(self.b.writes),1)

    def test_manual_reposition_and_disconnect_during_pair(self):
        task = L.Pair.begin(self.a,self.b,LAYOUT,"tablet","rows")
        for i in range(8):
            task.step(LAYOUT,i*.12)
            self.a.commit()
            if task.finished:
                break
        count = len(self.a.writes)
        self.a.rect = (111,237,640,400)
        self.b.dead = True
        self.drain(task,2.)
        self.assertFalse(task.ok)
        self.assertEqual(len(self.a.writes),count)
        self.b.dead = False
        task = L.Pair.begin(self.a,self.b,LAYOUT,"tablet","rows")
        task.step(LAYOUT,0.)
        self.a.commit()
        task.step(None,.12)
        self.assertTrue(task.done)
        self.assertFalse(task.ok)
        self.assertFalse(self.b.writes)

    def test_skip_window_already_at_target_and_refuse_stale_undo(self):
        self.a.rect = L.pair_placement(LAYOUT,"tablet","columns")[0]
        task = self.drain(L.Pair.begin(self.a,self.b,LAYOUT,"tablet","columns"))
        self.assertTrue(task.ok)
        self.assertFalse(self.a.writes)
        self.assertEqual(len(task.record.records),1)
        self.assertTrue(self.drain(L.Pair.restore(task.record,LAYOUT)).ok)
        self.assertFalse(self.a.writes)
        self.a.rect = self.before[0]
        task = self.drain(L.Pair.begin(self.a,self.b,LAYOUT,"tablet","columns"))
        count = len(self.b.writes)
        self.a.rect = (120,160,640,460)
        with self.assertRaises(L.Refused):
            L.Pair.restore(task.record,LAYOUT)
        self.assertEqual(len(self.b.writes),count)

    def test_portrait_work_area_uses_vertical_lead(self):
        tablet = dict(LAYOUT["screens"][1],work=(-768,-200,768,1175))
        layout = dict(LAYOUT,screens=[LAYOUT["screens"][0],tablet])
        first,second = L.pair_placement(layout,"tablet","lead")
        self.assertEqual(first[:3],(-768,-200,768))
        self.assertEqual(first[3],778)
        self.assertEqual(first[1]+first[3]+8,second[1])
        self.assertEqual(second[1]+second[3],975)
        with self.assertRaises(L.Refused):
            L.split((0,0,500,340))
        with self.assertRaises(L.Refused):
            L.split((0,0,500,340),vertical=True)


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.windows = [Window((60+i*20,100,740,520),pid=100+i) for i in range(4)]
        self.before = [w.rect for w in self.windows]
        self.after = list(L.split(LAYOUT["screens"][0]["work"])) + list(L.split(
            LAYOUT["screens"][1]["work"],vertical=True))

    def start(self):
        return L.Group.arrange(zip(self.windows,self.after),LAYOUT,"工作区")

    def drain(self,task,*,fail=None,hook=None):
        for i in range(125):
            counts = [len(w.writes) for w in self.windows]
            task.step(LAYOUT,i*.15)
            self.assertLessEqual(sum(len(w.writes)-n for w,n in zip(self.windows,counts)),1)
            if hook:
                hook(task)
            for idx,window in enumerate(self.windows):
                if idx==fail:
                    window.pending = None
                window.commit()
            if task.done:
                return task
        self.fail("group did not finish")

    def test_preflight_last_before_first_write(self):
        self.windows[-1].fixed = True
        with self.assertRaises(L.Refused):
            self.start()
        self.assertFalse(any(w.writes for w in self.windows))

    def test_rejection_at_each_step_rolls_back_every_confirmed_move(self):
        for idx in range(4):
            seen = []
            def hook(t):
                if t.back and t.back.window not in seen:
                    seen.append(t.back.window)
            job = self.drain(self.start(),fail=idx,hook=hook)
            self.assertFalse(job.ok)
            self.assertEqual(seen,self.windows[:idx][::-1])
            self.assertEqual([w.rect for w in self.windows],self.before)

    def test_rollback_skips_dragged_window_and_keeps_going(self):
        manual = (22,90,718,602)
        def move_during_rollback(t):
            if t.reason and self.windows[1].rect==self.after[1]:
                self.windows[1].rect = manual
        job = self.drain(self.start(),fail=3,hook=move_during_rollback)
        self.assertFalse(job.ok)
        self.assertEqual(job.unrestored,1)
        self.before[1] = manual
        self.assertEqual([w.rect for w in self.windows],self.before)

    def test_group_undo_preserves_later_manual_changes(self):
        placed = self.drain(self.start())
        self.assertTrue(placed.ok)
        self.assertEqual([w.rect for w in self.windows],self.after)
        self.before[2] = self.windows[2].rect = (77,80,630,450)
        undo = self.drain(L.Group.restore(placed.record,LAYOUT,keep_changes=True))
        self.assertTrue(undo.ok)
        self.assertEqual(undo.skipped,1)
        self.assertEqual([w.rect for w in self.windows],self.before)

    def test_unplug_inside_rollback_never_writes_again(self):
        def unplug(t):
            if t.back:
                count = sum(len(w.writes) for w in self.windows)
                t.step(None,4.)
                t.step(LAYOUT,5.)
                self.assertTrue(t.done)
                self.assertEqual(sum(len(w.writes) for w in self.windows),count)
        job = self.drain(self.start(),fail=3,hook=unplug)
        self.assertFalse(job.ok)
        self.assertIn("屏幕",job.message)


class SyntheticAXTests(unittest.TestCase):
    def setUp(self):
        ax, q = W.AX, W.Q
        self.attrs = dict(AXFocusedWindow="synthetic", AXMainWindow=None, AXHidden=False,
                          AXRole="AXWindow", AXSubrole="AXStandardWindow",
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
        self.count = stack.enter_context(patch.object(ax, "AXUIElementGetAttributeValueCount",
                                                    return_value=(0, 1)))
        self.single = stack.enter_context(patch.object(ax, "AXUIElementCopyAttributeValues",
                                                     return_value=(0, ["synthetic"])))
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
        self.count.assert_not_called()
        self.single.assert_not_called()

    def test_main_precedes_single_window_fallback(self):
        self.attrs.update(AXFocusedWindow=None, AXMainWindow="main")
        self.assertEqual(W.Window(self.process).element, "main")
        self.count.assert_not_called()
        self.single.assert_not_called()

    def test_single_minimized_no_focus_reads_no_titles_and_confirms_before_writes(self):
        self.attrs.update(AXFocusedWindow=None, AXMinimized=True)
        w = W.Window(self.process)
        self.single.assert_called_once_with("app", "AXWindows", 0, 1, None)
        self.assertEqual(w.element, "synthetic")
        move = L.Move.begin(w, LAYOUT, "mac", "fit")
        self.write.assert_not_called()
        move.step(LAYOUT, 0)
        self.write.assert_called_once_with("synthetic", "AXMinimized", False)
        move.step(LAYOUT, .35)
        self.assertEqual(self.write.call_count, 1)
        self.attrs["AXMinimized"] = False
        move.step(LAYOUT, .5)
        self.assertEqual(self.write.call_args.args[:2], ("synthetic", "AXPosition"))
        self.assertFalse({"AXTitle", "AXWindows", "AXValue", "AXDocument"} & set(self.read))
        self.assertTrue(all(call.args == ("app", "AXWindows", 0, 1, None)
                            for call in self.single.call_args_list))

    def test_multiple_none_or_unavailable_never_fetch_a_candidate(self):
        self.attrs.update(AXFocusedWindow=None, AXMinimized=True)
        for response, hint in [((0, 0), "打开"), ((0, 2), "多个窗口"),
                               ((W.AX.kAXErrorCannotComplete, 0), "切到")]:
            self.count.return_value = response
            with self.assertRaisesRegex(L.Refused, hint) as exc:
                W.Window(self.process)
            self.assertIn("Demo", str(exc.exception))
        self.single.assert_not_called()
        self.write.assert_not_called()

    def test_no_guess_when_reference_changes_after_preflight(self):
        self.attrs.update(AXFocusedWindow=None, AXMinimized=True)
        for count, candidate in ((2, "synthetic"), (1, "other")):
            self.single.return_value = (0, ["synthetic"])
            self.count.return_value = (0, 1)
            move = L.Move.begin(W.Window(self.process), LAYOUT, "tablet", "fit")
            self.single.return_value = (0, [candidate])
            self.count.return_value = (0, count)
            move.step(LAYOUT, 0)
            self.assertTrue(move.done)
            self.assertFalse(move.ok)
        self.write.assert_not_called()

    def test_fallback_fails_closed_and_respects_permissions(self):
        self.attrs.update(AXFocusedWindow=None, AXMinimized=True)
        for result in ((0, []), (0, ["one","two"]), (0, [None]), (-1, None)):
            self.single.return_value = result
            with self.assertRaises(L.Refused):
                W.Window(self.process)
        self.single.return_value = (0, ["synthetic"])
        with patch.object(W.AX, "AXUIElementGetPid", return_value=(0, self.process.pid+1)):
            with self.assertRaises(L.Refused):
                W.Window(self.process)
        for key, value in (("AXHidden", True), ("AXModal", True), ("AXSheets", [True]),
                           ("AXFullScreen", True), ("AXSubrole", "AXDialog"), ("AXMinimized", None)):
            with patch.dict(self.attrs, {key:value}), self.assertRaises(L.Refused):
                L.Move.begin(W.Window(self.process), LAYOUT, "mac", "left")
        with patch.object(W.AX, "AXUIElementIsAttributeSettable",
                          side_effect=lambda w,k,_: (0,k!="AXMinimized")):
            with self.assertRaisesRegex(L.Refused, "Demo"):
                L.Move.begin(W.Window(self.process), LAYOUT, "mac", "left")
        self.write.assert_not_called()

    def test_sheets_modals_and_nonunique_minimized_leave_window_alone(self):
        self.count.return_value = (0, 2)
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
