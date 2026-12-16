"""TouchPort's saved workspaces, with synthetic processes, screens and windows."""
from dataclasses import replace
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from preview_test_support import plugin, LAYOUT
import selftest_touchport as move


def setUpModule():
    global S, W, L, Library
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    mod = plugin("touchport",tmp.name)
    S, W, L, Library = mod.Space, mod.W, mod.L, mod.Library
    move.L = L


def entry(n,side="mac",box="fit"):
    return S.Member(f"org.example.app{n}",f"窗口 {n}",side,box)


def grouped(count=4):
    return S.Plan(tuple(entry(n,("mac","tablet")[n%2]) for n in range(count)),True)


def displays(w,h,x=1440,y=-142):
    return dict(LAYOUT,screens=[LAYOUT["screens"][0],
                               dict(LAYOUT["screens"][1],work=(x,y,w,h))])


class Workspaces(unittest.TestCase):
    def setUp(self):
        self.plan = grouped()
        self.apps = [W.App(401+n,30.+n,m.name,m.bundle) for n,m in enumerate(self.plan.members)]
        self.windows = {a:move.Window(pid=a.pid) for a in self.apps}
        for a,w in self.windows.items():
            w.app = a
        stack = self.enterContext(patch.object(W,"choices",return_value=self.apps))
        self.bind = self.enterContext(patch.object(W,"Window",side_effect=self.windows.__getitem__))
        self.choices = stack

    def test_capture_only_selected_window_and_preserve_edges(self):
        app = self.apps[0]
        w = self.windows[app]
        w.rect = (-1704,-210,848,1110)
        mark = S.capture(app,LAYOUT)
        self.assertEqual(mark.side,"tablet")
        self.bind.assert_called_once_with(app)
        self.choices.assert_not_called()
        plan = S.Plan().add(mark)
        self.assertEqual(plan.project(LAYOUT),(("tablet",w.rect),))
        self.assertEqual(plan.project(displays(852,740)),(("tablet",(1440,-142,424,740)),))
        self.assertFalse(w.writes)
        w.rect = (-540,120,920,600)
        with self.assertRaisesRegex(L.Refused,"完整"):
            S.capture(app,LAYOUT)

    def test_record_is_read_only_but_explicit_apply_restores_minimized_member(self):
        app = self.apps[0]
        w = self.windows[app]
        before = w.rect
        w.mini = True
        with self.assertRaises(L.Refused):
            S.capture(app, LAYOUT)
        plan = S.Plan((self.plan.members[0],))
        preview = plan.project(LAYOUT)
        task = plan.begin(LAYOUT, preview)
        self.assertFalse(w.writes)
        for action in ("apply","undo"):
            if action == "undo":
                task = L.Group.restore(task.record, LAYOUT)
            for i in range(25):
                task.step(LAYOUT, i*.15)
                w.commit()
                if task.done:
                    break
            self.assertTrue(task.ok, task.message)
            self.assertEqual(w.mini, action == "undo")
            self.assertEqual(w.rect, before if w.mini else preview[0][1])

    def test_placement_does_not_use_stale_pid_or_launch_missing_app(self):
        rects = self.plan.project(LAYOUT)
        self.choices.return_value = self.apps[1:]
        with self.assertRaisesRegex(L.Refused,"窗口 0"):
            self.plan.begin(LAYOUT,rects)
        self.choices.return_value = [*self.apps,replace(self.apps[2],pid=9001)]
        with self.assertRaisesRegex(L.Refused,"多个实例"):
            self.plan.begin(LAYOUT,rects)
        self.bind.assert_not_called()
        new = replace(self.apps[1],pid=983,stamp=230.)
        self.apps[1] = new
        self.windows[new] = move.Window(pid=new.pid)
        self.windows[new].app = new
        self.choices.return_value = self.apps
        task = self.plan.begin(LAYOUT,rects)
        self.assertEqual(task.plans[1].window.app,new)
        self.assertFalse(any(w.writes for w in self.windows.values()))

    def test_invalid_layout_or_preview_cannot_start(self):
        area = self.plan.project(LAYOUT)
        for layout in (None,dict(LAYOUT,mirrored=True),displays(1680,1200,x=1430),
                       dict(LAYOUT,screens=LAYOUT["screens"]+[{"id":3}]),
                       displays(768,1130)):
            with self.assertRaises(L.Refused):
                self.plan.begin(layout,area)
        with self.assertRaises(L.Refused):
            self.plan.begin(LAYOUT,area,gather=True)
        self.bind.assert_not_called()
        self.choices.assert_not_called()

    def test_retile_and_return_to_mac_are_distinct_from_saved_layout(self):
        custom = S.Plan().add(entry(1,"tablet","top")).add(entry(2,"tablet","bottom"))
        saved = custom.project(LAYOUT)
        self.assertEqual(saved[0][1],(-1704,-210,1704,551))
        auto = custom.tile(True)
        self.assertEqual(auto.project(LAYOUT)[0][1],(-1704,-210,848,1110))
        self.assertEqual(auto.project(displays(786,1160))[0][1],(1440,-142,786,576))
        self.assertEqual(custom.project(LAYOUT),saved)
        home = self.plan.project(LAYOUT,gather=True)
        self.assertEqual({r[0] for r in home},{"mac"})
        self.assertEqual([m.side for m in self.plan.members],["mac","tablet"]*2)
        task = self.plan.begin(LAYOUT,home,gather=True)
        for i in range(50):
            task.step(LAYOUT,i*.12)
            for w in self.windows.values():
                w.commit()
            if task.done:
                break
        self.assertTrue(task.ok)
        self.assertEqual([w.rect for w in self.windows.values()],[rect for _,rect in home])
        self.assertEqual(self.plan,grouped())

    def test_only_one_instance_per_application_and_at_most_four(self):
        with self.assertRaises(L.Refused):
            self.plan.add(entry(7))
        with self.assertRaises(L.Refused):
            grouped(2).add(entry(0))
        with self.assertRaises(L.Refused):
            grouped(1).add(entry(2,"mac",(1,1,1,10)))
        empty = grouped(1).edit(0,None)
        self.assertEqual(empty,S.Plan())
        with self.assertRaises(L.Refused):
            empty.begin(LAYOUT,())

    def test_generated_layouts_fit_and_never_overlap(self):
        rng = random.Random(5713)
        for _ in range(1000):
            x,y = rng.randint(-4000,4000),rng.randint(-4000,4000)
            width,height = rng.randint(568,6800),rng.randint(368,5000)
            area = (x,y,width,height)
            count = rng.randint(1,4)
            placement = S.tiles(area,count)
            self.assertEqual(len(placement),count)
            for idx,rect in enumerate(placement):
                box = S.normalize(rect,area)
                self.assertEqual(S._rectangle(area,box),rect)
                for other in placement[:idx]:
                    self.assertTrue(any(rect[j]+rect[j+2]+8 <= other[j] or
                                        other[j]+other[j+2]+8 <= rect[j] for j in (0,1)))

    def test_small_screen_recovery_and_read_only_preview(self):
        small = S.Plan().add(entry(0,"tablet",(0,0,270000,230000)))
        with self.assertRaisesRegex(L.Refused,"太小"):
            small.project(displays(768,1120))
        self.assertEqual(small.tile(True).project(displays(768,1120)),
                         (("tablet",(1440,-142,768,1120)),))
        self.bind.assert_not_called()
        self.choices.assert_not_called()


class Saving(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.book = Library(self.root)
        self.path = self.book.path

    def test_roundtrip_delete_rename_and_private_file(self):
        original = grouped(3).add(entry(7,"tablet",(100,0,750000,905000)))
        self.assertFalse(self.path.exists())
        self.book.save("研究 · 对照",original)
        fresh = Library(self.root)
        self.assertEqual(fresh.plans,{"研究 · 对照":original})
        self.assertEqual(self.path.stat().st_mode & 0o077,0)
        saved = json.loads(self.path.read_text("utf-8"))
        self.assertEqual(set(saved["plans"][0]["members"][0]),{"bundle","name","side","box"})
        fresh.save("笔记",original,replacing="研究 · 对照")
        with self.assertRaises(L.Refused):
            fresh.save("笔记",original)
        self.assertEqual(Library(self.root).plans,{"笔记":original})
        fresh.delete("笔记")
        self.assertEqual(Library(self.root).plans,{})

    def test_empty_duplicate_overflow_and_blank_names(self):
        for name in (""," ","\n输入","保留\x00","读"*25):
            with self.assertRaises(L.Refused):
                self.book.save(name,grouped())
        with self.assertRaises(L.Refused):
            self.book.save("空",S.Plan())
        for n in range(12):
            self.book.save(str(n),grouped())
        with self.assertRaises(L.Refused):
            self.book.save("满",grouped())
        self.book.save("7",grouped(1),replacing="7")
        self.assertEqual(len(Library(self.root).plans),12)

    def test_corrupt_or_unknown_format_is_never_overwritten(self):
        self.book.save("横屏",grouped())
        raw = self.path.read_bytes()
        for bad in (b"",b"x"*65537,b"\xff",b"["*3000,raw.replace(b'"version":1',b'"version":2'),
                    raw.replace(b'"version":1',b'"version":true'),raw.replace(b'"tiled":true',b'"tiled":1'),
                    raw.replace(b'"mac"',b'"other"'),raw.replace(b'"fit"',b'[0,0,true,100]'),
                    raw.replace(b'"fit"',b'[0,0,9999999,2]'),raw.replace(b'"fit"',b'NaN'),
                    raw.replace(b'"box":',b'"path":"x","box":'),raw.replace(b'app1',b'app0'),
                    raw.replace(b'"version":1',b'"version":1,"version":1')):
            self.path.write_bytes(bad)
            with self.assertRaises(L.Refused):
                Library(self.root)
            with self.assertRaises(L.Refused):
                self.book.delete("横屏")
            self.assertEqual(self.path.read_bytes(),bad)
            self.assertEqual(list(self.root.iterdir()),[self.path])

    def test_save_failure_and_external_edit_do_not_change_selection(self):
        self.book.save("原样",grouped(2))
        raw = self.path.read_bytes()
        for call in ("replace","fsync"):
            with patch.object(os,call,side_effect=OSError("test")):
                with self.assertRaises(L.Refused):
                    self.book.save("新布局",grouped())
            self.assertEqual(self.path.read_bytes(),raw)
            self.assertEqual(self.book.plans,{"原样":grouped(2)})
            self.assertEqual(list(self.root.iterdir()),[self.path])
        fresh = Library(self.root)
        fresh.save("后保存",grouped(3))
        with self.assertRaisesRegex(L.Refused,"更改"):
            self.book.save("先打开",grouped())
        self.assertEqual(Library(self.root).plans,fresh.plans)

    def test_no_following_symlinks(self):
        dummy = self.root/"untouched.txt"
        dummy.write_bytes(b"{}")
        self.path.symlink_to(dummy)
        with self.assertRaises(L.Refused):
            Library(self.root)
        with self.assertRaises(L.Refused):
            self.book.save("试验",grouped())
        self.assertEqual(dummy.read_bytes(),b"{}")


if __name__=="__main__":
    unittest.main()
