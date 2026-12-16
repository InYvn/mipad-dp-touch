#!/usr/bin/env python3
"""Closed DP-in routes, matching and explicit action policies. Never opens AppKit."""
import sys
from pathlib import Path
from itertools import product
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_quick as Q


class Routes(unittest.TestCase):
    def test_closed_destinations(self):
        unique = [item for section in Q.SECTIONS.values() for item in section]
        self.assertEqual(len(unique),len(set(unique)))
        self.assertEqual(set(unique),set(Q.TOOLS))
        self.assertEqual(set(Q.SECTIONS),set(Q.GROUPS)-{"saved"})
        self.assertEqual(set(Q.PLUGINS)|{"link","test","desk","pressure","pad","picture"},
                         {k for k,v in Q.TOOLS.items() if not v.page})
        for name,group in Q.SECTIONS.items():
            pages = (len(group)+2)//3
            self.assertEqual(Q.rows(name,(),"",-10),(group[:3],0,pages,len(group)))
            self.assertEqual(tuple(k for i in range(pages) for k in Q.rows(name,(),"",i)[0]),group)
            for key in group:
                self.assertEqual(Q.group_for(key),name)
                for needle in (key.upper(),Q.TOOLS[key].title):
                    self.assertEqual(Q.matches("saved",(),needle)[0],key)
        self.assertEqual(Q.rows("saved",(),"",2),((),0,1,0))

    def test_typing_is_private_and_bounded(self):
        for needle,key in (("  ｆＮ\t Ｆ６　","keyboard"),("Ｆ１","keyboard"),
                           ("图标键","keyboard"),("黑边","mirror"),("HiDPI","screen"),
                           ("压感 曲线","pressure"),("双指 捏合","test"),("ＰＤＦ 讲课","touchstage"),
                           ("校对单","touchproof"),("工作区","touchport"),("笔 返显","pad"),
                           ("断开","link"),("连线","test"),("描图","touchtrace"),("纯色","picture"),
                           ("测量 面积","touchmeasure"),("取字","touchink"),("OCR","touchstage")):
            self.assertIn(key,Q.matches("saved",(),needle),needle)
        self.assertFalse(Q.matches("input",(),"EXEC:/bin/ls"))
        self.assertLessEqual(len(Q.normalize("x"*10000)),80)
        keys = Q.matches("desk",(),"屏")
        self.assertGreater(len(keys),3)
        all_rows = []
        for i in range((len(keys)+2)//3):
            part,page,count,total = Q.rows("saved",(),"屏",i)
            self.assertEqual((page,count,total),(i,(len(keys)+2)//3,len(keys)))
            all_rows.extend(part)
        self.assertEqual(tuple(all_rows),keys)
        self.assertEqual(Q.rows("desk",(),"屏",100)[1],count-1)

    def test_only_pinned_ids(self):
        for invalid in (True,False,{},0,"desk",None,[None,False,{},["desk"],42,"file:///app"]):
            self.assertEqual(Q.clean(invalid),())
        self.assertEqual(Q.clean(["desk","desk","pad","bad","audio","screen"]),("desk","pad","audio"))
        self.assertEqual(Q.matches("saved",["desk","pad"]," "),("desk","pad"))
        self.assertEqual(Q.pinned(("desk","pad"),"desk"),("pad",))
        with self.assertRaises(ValueError):
            Q.pinned(["desk","pad","touch"],"pen")
        for invalid in ("",None,[],"actPluginToggle:","file:///tmp"):
            with self.assertRaises(ValueError):
                Q.pinned([],invalid)

    def test_no_automatic_toggle(self):
        self.assertFalse(Q.resolve("unknown",Q.State()).enabled)
        for pad,busy,running,paired,source,screen in product((False,True),(False,True),(False,True),
                (False,True),("visible","other","ready",""),("main","extended","absent","many")):
            state = Q.State(screen,running,pad=pad,busy=busy)
            for pid in Q.PLUGINS:
                cmd = Q.resolve(pid,state,plugin=source,paired=paired)
                if busy or source=="visible":
                    self.assertFalse(cmd.enabled)
                elif source=="other":
                    self.assertEqual(cmd.verb,"extensions")
                elif not source:
                    self.assertEqual(cmd.verb,"install")
                    self.assertEqual("安装配套版" in cmd.caption,paired)
                elif pad and pid!="touchtrace":
                    self.assertFalse(cmd.enabled)
                else:
                    self.assertEqual(cmd.verb,"open")
        for key in Q.TOOLS:
            if key in Q.PLUGINS:
                continue
            op = Q.resolve(key,Q.State())
            self.assertIn(op.verb,("panel","settings"))
        self.assertFalse(Q.resolve("pad",Q.State(pad=True)).enabled)
        self.assertIn("示例",Q.resolve("pressure",Q.State()).caption)
        live = Q.State("extended",True,True,True,False,True)
        self.assertIn("书写",Q.resolve("pad",live).caption)
        primary = Q.State("main",True,True,True,False,True)
        self.assertEqual(Q.resolve("pad",primary).caption,Q.resolve("pad",live).caption)
        self.assertIn("示例",Q.resolve("pressure",primary).caption)
        self.assertIn("练习",Q.resolve("pad",Q.State("main")).caption)


if __name__=="__main__":
    unittest.main()
