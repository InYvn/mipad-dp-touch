#!/usr/bin/env python3
"""Synthetic paper gestures. All HID event posting and display discovery intercepted."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
import math
import random
import unittest

import selftest_input_check as test
from selftest_input_check import C,SOURCE,LAYOUT
import dptouch_paper_motion as P
import dptouch_paper_session as S

AREA = (-1542,68,1010,655)
PANE = P.Pane(AREA,(8.,30.,990.,591.),1,(1,2,3))


def sensor(points,pane=PANE,src=SOURCE):
    a,b,w,h = src.screen.frame
    x,y = pane.view[:2]
    reverse = C.MAP.PanelMap((-src.mapping.angle)%360)
    return tuple((i,*reverse.point((u+x-a)/w,1-(v+y-b)/h)) for i,u,v in points)


def frame(points,src=SOURCE,pane=PANE):
    points = sensor(points,pane,src)
    return C.Snapshot((),points,0,0,0,(points,))


def blend(start,end,i,n=10):
    return tuple((j,a+(c-a)*i/n,b+(d-b)*i/n)
                 for j,((a,b),(c,d)) in enumerate(zip(start,end)))


NEXT = (((550,280),(680,390)),((343,281),(464,395)))
PREV = NEXT[::-1]
PINCH = (((408,330),(552,330)),((350,335),(620,334)))
PAN = (((487,280),(600,380)),((500,394),(614,495)))


def gesture(track,path,level=1,src=SOURCE,intercept=None):
    pane = replace(PANE,level=level)
    start,end = path
    track.consume(frame([],src),src,pane,0.)
    preview = action = None
    rows = [blend(start,end,0)[:1]]+[blend(start,end,i) for i in range(11)]
    rows += [blend(start,end,10)[1:],()]
    for n,row in enumerate(rows):
        now = .024*(n+1)
        sample = frame(row,src,pane)
        opts = {}
        if intercept is not None:
            sample,pane,now = intercept(n,sample,pane,now,opts)
        hint,commit = track.consume(sample,src,pane,now,**opts)
        if hint:
            preview = hint
        if commit:
            assert action is None and n==len(rows)-1
            action = commit
    return preview,action


class Motion(unittest.TestCase):
    def test_rotations_and_zoom(self):
        for angle in (0,90,180,270):
            src = replace(SOURCE,mapping=C.MAP.PanelMap(angle))
            for name,path,levels in (("next",NEXT,[1]),("prev",PREV,[1]),
                ("in",PINCH,[1,2,3]),("out",PINCH[::-1],[2,3,4]),
                ("pan",PAN,[2,3,4]),("pan",NEXT,[2,3,4])):
                for level in levels:
                    with self.subTest(angle=angle,level=level,name=name):
                        track = P.Pair()
                        preview,action = gesture(track,path,level,src)
                        self.assertEqual(preview,action)
                        self.assertEqual(action.kind,name)
                        self.assertIsNone(track.previous)
                        self.assertIsNone(track.initial)
                        self.assertFalse(track.armed)
                        self.assertAlmostEqual(action.target[0],sum(p[0] for p in path[1])/2.)

    def test_conflicting_input(self):
        cases = (("portrait",PAN),("small",(NEXT[0],((490,280),(640,390)))),
                 ("anchor",(NEXT[0],((550,280),(880,399)))),
                 ("one",(NEXT[0],((270,280),(680,390)))),
                 ("outside",(NEXT[0],((1,280),(112,390)))),
                 ("cross",(PINCH[0],PINCH[0][::-1])),
                 ("vertical",(((180,160),(250,190)),((199,506),(281,552)))),
                 ("too close",(((500,300),(506,300)),((264,300),(270,300)))))
        for name,path in cases:
            with self.subTest(name=name):
                self.assertIsNone(gesture(P.Pair(),path)[1])
        self.assertIsNone(gesture(P.Pair(),PINCH,4)[1])
        self.assertIsNone(gesture(P.Pair(),PINCH[::-1],1)[1])
        for which in ("pen","overflow","identity","outside","third","stale","changed","early","long"):
            for where in (2,7,10):
                def reject(i,s,v,t,opts):
                    if i==where:
                        if which=="pen":
                            opts["inhibited"] = True
                        if which=="overflow":
                            s = replace(s,overflow=True)
                        if which=="identity":
                            s = replace(s,frames=(((9,.4,.4),s.active[1]),))
                        if which=="outside":
                            s = replace(s,frames=(((0,.001,.4),s.active[1]),))
                        if which=="third":
                            s = replace(s,frames=(s.active+((3,.45,.41),),))
                        if which=="stale":
                            t += .50
                        if which=="changed":
                            v = replace(v,page=(1,3,4))
                        if which=="early":
                            s = replace(s,frames=(s.active[1:],))
                        if which=="long":
                            t += 4.
                    return s,v,t
                with self.subTest(which=which,where=where):
                    self.assertIsNone(gesture(P.Pair(),NEXT,intercept=reject)[1])

    def test_rotation_roundtrip_and_resting_palm(self):
        rng = random.Random(9668)
        for angle in (0,90,180,270):
            src = replace(SOURCE,mapping=C.MAP.PanelMap(angle))
            for _ in range(1500):
                a,b,c = [(rng.uniform(8,998),rng.uniform(30,621)) for i in range(3)]
                i,x,y = sensor(((1,*a),),PANE,src)[0]
                self.assertLess(math.dist(PANE.local(src,x,y),a),1e-9)
                self.assertIsNone(P.classify((a,b),(a,c),PANE))
                self.assertIsNone(P.classify((a,b),(c,b),replace(PANE,level=3)))


class Integration(unittest.TestCase):
    setUp = test.EngineIsolation.setUp
    engine = test.EngineIsolation.engine
    tap = test.EngineIsolation.tap

    def test_only_fully_visible_paper_on_the_tablet(self):
        import AppKit as A
        scr = SOURCE.screen
        w,view,device = Mock(),Mock(),Mock()
        user = NS(win=w,stage=view)
        w.isVisible.return_value = w.isKeyWindow.return_value = True
        w.isMiniaturized.return_value = w.attachedSheet.return_value = False
        w.occlusionState.return_value = A.NSWindowOcclusionStateVisible
        w.screen.return_value = device
        w.frame.return_value = A.NSMakeRect(*scr.visible)
        w.convertRectToScreen_.return_value = A.NSMakeRect(*AREA)
        device.frame.return_value = A.NSMakeRect(*scr.frame)
        device.visibleFrame.return_value = A.NSMakeRect(*scr.visible)
        device.deviceDescription.return_value = {"NSScreenNumber":scr.tablet}
        view.window.return_value = w
        view.isHiddenOrHasHiddenAncestor.return_value = view.isFlipped.return_value = False
        with patch.object(A,"NSApp") as app:
            app.isActive.return_value = True
            self.assertEqual(S.foreground(user,scr),AREA)
            for query,value in ((app.isActive,False),(w.isKeyWindow,False),(w.isVisible,False),
                (w.isMiniaturized,True),(w.attachedSheet,True),(w.occlusionState,0),
                (view.window,None),(view.isHiddenOrHasHiddenAncestor,True),(view.isFlipped,True),
                (w.screen,None),(w.frame,A.NSMakeRect(-700,100,1010,655)),
                (device.deviceDescription,{"NSScreenNumber":11}),
                (device.visibleFrame,A.NSMakeRect(*scr.frame)),
                (w.convertRectToScreen_,A.NSMakeRect(-1900,44,900,710))):
                old,query.return_value = query.return_value,value
                self.assertIsNone(S.foreground(user,scr))
                query.return_value = old

    def host(self,mode="native"):
        engine = self.engine(mode)
        engine._pro_devices = {44}
        engine._device_records[44] = ("pen",0x2717,0x2d05,True)
        engine.update(pro_pen=True)
        owner = NS(layout=LAYOUT,live=None,reverse=False,focus=NS(level=1,tracking=False),
                   deck=NS(index=0,board=NS(tool=None)),stage=NS(paper=lambda:PANE.paper),
                   modal=False,job=None,cues=NS(active=False),bar=NS(selection=NS(active=False)))
        return NS(_plug_ctls={"touchstage":owner},enabled=True,engine=engine),owner

    def test_source_lease_conflicts_and_foreground(self):
        host,ctl = self.host()
        e = host.engine
        def ask(action):
            return S.request(host,ctl,action)
        with patch.object(S.Screens,"current",return_value=LAYOUT), \
                patch.object(S,"foreground",return_value=AREA) as view:
            self.assertFalse(S.request(host,object(),"start")["ok"])
            self.assertTrue(ask("check")["ok"])
            self.assertIsNone(e._input_check)
            self.assertTrue(ask("start")["ok"])
            token,ob = e._input_check
            self.assertFalse(S.request(host,NS(),"stop")["ok"])
            self.assertIsNone(e.start_input_check(ob.source,C.GRID))
            self.assertTrue(ask("poll")["ok"])
            self.tap(e)
            self.assertEqual(ask("poll"),dict(ok=True,preview=""))
            self.assertFalse(self.events)
            view.return_value = None
            self.assertFalse(ask("poll")["ok"])
            self.assertIsNone(e._input_check)
            self.assertFalse(ask("start")["ok"])
            view.return_value = AREA
            self.assertTrue(ask("start")["ok"])
            e.stop_input_check(token)
            self.assertIsNotNone(e._input_check)
            e._input_check[1].expires = 0.
            self.assertFalse(ask("poll")["ok"])
            self.assertTrue(ask("start")["ok"])
            e._pro_devices.clear()
            self.assertFalse(ask("poll")["ok"])
            self.assertIsNone(e._input_check)
            self.assertFalse(ask("start")["ok"])
            host,ctl = self.host("legacy")
            self.assertFalse(ask("check")["ok"])

    def test_engine_to_ui_commands(self):
        host,ctl = self.host()
        e = host.engine
        def ask(action="poll"):
            return S.request(host,ctl,action)
        with patch.object(S.Screens,"current",return_value=LAYOUT) as screens, \
                patch.object(S,"foreground",return_value=AREA), \
                patch.object(S.time,"monotonic",return_value=1.) as clock:
            self.assertTrue(ask("start")["ok"])
            for state in ("ok","pen","cancel","newSheet","blocked","screen"):
                clock.return_value += .19
                ask()
                for i in range(11):
                    clock.return_value += .022
                    for n,x,y in sensor(blend(*NEXT,i)):
                        for axis,v in enumerate((x,y)):
                            e.feed(1,48+axis,round(v*32767),0,32767,rid=1,
                                   cookie=n*100+3+axis,device=99)
                        if i==0:
                            e.feed(13,66,1,0,1,rid=1,cookie=n*100+1,device=99)
                    if i==6:
                        if state=="pen":
                            e._pro_pen.last = NS(down=True)
                        elif state=="cancel":
                            ask("cancel")
                        elif state=="newSheet":
                            ctl.deck.index += 1
                        elif state=="blocked":
                            ctl.bar.selection.active = True
                        elif state=="screen":
                            screens.return_value = None
                    self.assertNotIn("command",ask())
                for n in (0,1):
                    e.feed(13,66,0,0,1,rid=1,cookie=n*100+1,device=99)
                reply = ask()
                if state=="ok":
                    self.assertEqual(reply.get("command"),"next",reply)
                    self.assertEqual(set(reply),{"ok","origin","target","command","preview"})
                else:
                    self.assertNotIn("command",reply)
                e._pro_pen.last = None
                ctl.bar.selection.active = False
                # Recover from pen cancellation with fresh empty frames.
                clock.return_value += .19
                ask()
                clock.return_value += .19
                ask()
            self.assertFalse(self.events)
            self.assertIsNone(e._input_check)


if __name__=="__main__":
    unittest.main()
