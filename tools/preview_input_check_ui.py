#!/usr/bin/env python3
"""Verify hidden check panels with synthetic points, no device or global input."""
import argparse
from dataclasses import replace
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from preview_extensions_ui import A,click,validate_buttons,render
from selftest_input_check import LAYOUT,SOURCE,C,norm,snapshot
from selftest_check_motion import replay,sample,route,spread,sweep
import dptouch_check_ui as UI
import dptouch_pro_pen as PP
import Quartz as Q

V = UI.V


def host():
    engine = Mock()
    engine.input_check_source.return_value = SOURCE
    engine.read_input_check.return_value = snapshot(())
    return SimpleNamespace(enabled=True,_quitting=False,cfg={},engine=engine,
                           mirror_preview=SimpleNamespace(phase="idle"),_plug_ctls={})


def render_area(c,task,source,out,name):
    exercise = C.Exercise(source,task)
    win,view,buttons = V.make_area(c,exercise)
    try:
        validate_buttons(buttons,view)
        assert not win.isVisible() and win.canBecomeKeyWindow()
        w,h = source.screen.size
        if task==C.GRID:
            points = [norm(source.screen,p) for p in exercise.targets]
            points[3] = norm(source.screen,(exercise.targets[3][0]-58,exercise.targets[3][1]+33))
            exercise.observe(snapshot(points[:4]))
            for x,y in exercise.targets[:3]:
                exercise.click((x+3,y+2))
            exercise.click((exercise.targets[3][0]-52,exercise.targets[3][1]+30))
        if task==C.PAIR:
            exercise.observe(C.Snapshot((),((0,.42,.51),(1,.58,.53)),.44,2,0))
        if task in C.M.TASKS:
            replay(exercise,False)
        if task==C.PEN:
            for i in range(900):
                r = i/900
                x,y = w*(.16+.68*r),h/2+math.sin(r*9*math.pi)*.18*h
                exercise.pressure((x,y),.05+.82*r)
            exercise.trail.append(None)
        rep = render(view,out,name)
        assert rep.pixelsWide()>=int(w)
    finally:
        win.setDelegate_(None)
        win.close()


def hidden(c,out,style):
    validate_buttons(c.buttons,c.view)
    c.refresh()
    assert not c.source and not any(c.buttons[t].isEnabled() for t in C.NAMES)
    render(c.view,out,"checkOffline"+style)
    with patch.object(UI.Screens,"current",return_value=LAYOUT) as layout:
        c.refresh()
        assert all(c.buttons[t].isEnabled() for t in C.NAMES)
        render(c.view,out,"checkReady"+style)
        for dim in ((1024,710),(535,1024),(460,460)):
            w,h = dim
            area = (-w,-24,w,h)
            source = replace(SOURCE,screen=C.Screen(22,area,area,0))
            for task in C.NAMES:
                suffix = task.title()+str(w)+style
                render_area(c,task,source,out,"check"+suffix)
        e = C.Exercise(SOURCE,C.GRID)
        taps = [norm(SOURCE.screen,(x-3,y+4)) for x,y in e.targets]
        e.observe(snapshot(taps))
        for x,y in e.targets:
            e.click((x-4.2,y+4.8))
        c.results[C.GRID] = e.result()
        e = C.Exercise(SOURCE,C.PAIR)
        e.observe(C.Snapshot((),(),1.24,2,0))
        c.results[C.PAIR] = e.result()
        e = C.Exercise(SOURCE,C.PEN)
        for pressure in (.08,.41,.68):
            e.pressure((240,220),pressure)
        c.results[C.PEN] = e.result()
        for task in C.M.TASKS:
            ex = C.Exercise(SOURCE,task)
            replay(ex)
            c.results[task] = ex.result()
        c.refresh()
        render(c.view,out,"checkResults"+style)
        assert all(r.complete for r in c.results.values())
        assert c.buttons["copy"].isEnabled()
        board = A.NSPasteboard.pasteboardWithUniqueName()
        try:
            assert UI.copy_summary(SOURCE,c.results,pasteboard=board)
            text = str(board.stringForType_(A.NSPasteboardTypeString))
            assert text==C.summary(SOURCE,c.results) and "鼠标" in text
            with patch.object(UI,"copy_summary",return_value=True) as copied:
                click(c.buttons["copy"])
                copied.assert_called_once_with(SOURCE,c.results)
        finally:
            board.releaseGlobally()
        click(c.buttons["clear"])
        assert not c.results and not c.buttons["copy"].isEnabled()
        c.results[C.PEN] = e.result()
        layout.return_value = dict(LAYOUT,mirrored=True)
        c.refresh()
        assert not c.source and not c.results
        for plug in ("touchink","touchport","touchstage","touchtrace","touchview"):
            c.app._plug_ctls = {plug:Mock(is_visible=True)}
            assert UI.input_blocker(c.app)
        c.app._plug_ctls = {}
        c.app._digitizer_ui = SimpleNamespace(routing=True)
        assert UI.input_blocker(c.app)
        c.app._digitizer_ui = None
        assert not c.win.isVisible()


def lifecycle(c):
    # All potential order-front calls end at mocks. Buttons stay real so target,
    # action, sizing and token cleanup can be checked through native dispatch.
    engine = c.app.engine
    def make(owner,exercise):
        fake = Mock()
        fake.convertPoint_fromView_.return_value = (400.,305.)
        buttons = {}
        for key,x,width in (("apply",1531,110),("retry",1450,75),("cancel",1376,68)):
            b = V.action(c.view,c,V.R(x,1019,width,35),key,"areaAction:")
            b.update_label(key,True)
            buttons[key] = b
        return Mock(),fake,buttons
    with patch.object(c,"win",Mock()),patch.object(V,"make_area",side_effect=make), \
            patch.object(UI.Screens,"current",return_value=LAYOUT) as layout, \
            patch.object(UI,"_located",return_value=True) as situated:
        c.refresh()
        engine.start_input_check.return_value = None
        click(c.buttons[C.GRID])
        assert not c.area and not c.token
        engine.start_input_check.side_effect = lambda *a:object()
        click(c.buttons[C.GRID])
        assert c.area and c.token and c.timer.isValid()
        token = c.token
        click(c.actions["retry"])
        assert c.token and c.token is not token
        engine.stop_input_check.assert_called_with(token)
        engine.read_input_check.return_value = snapshot((norm(SOURCE.screen,(1578,28)),))
        click(c.actions["apply"])
        assert "0/9" in c.results[C.GRID].detail
        assert not c.area and not c.timer and not c.token
        click(c.buttons[C.GRID])
        engine.read_input_check.return_value = snapshot(norm(SOURCE.screen,p) for p in c.exercise.targets)
        c.checkFrame_(c.timer)
        assert c.exercise.complete
        for x,y in c.exercise.targets:
            c.stage.convertPoint_fromView_.return_value = (x,SOURCE.screen.size[1]-y)
            c.reading("down",Mock())
        engine.read_input_check.return_value = snapshot(())
        click(c.actions["apply"])
        assert not c.area and c.results[C.GRID].complete
        click(c.buttons[C.PAIR])
        engine.read_input_check.return_value = C.Snapshot((),(),.96,2,0)
        c.checkFrame_(c.timer)
        assert c.exercise.complete
        click(c.actions["apply"])
        assert c.results[C.PAIR].complete
        engine.read_input_check.return_value = snapshot(())
        engine.start_input_check.reset_mock()
        click(c.buttons[C.PEN])
        assert not c.token
        engine.start_input_check.assert_not_called()
        event = Mock()
        event.type.return_value = Q.kCGEventLeftMouseDown
        event.pressure.return_value = .86
        c.reading("down",event)
        assert not c.exercise.samples
        event.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint
        event.deviceID.return_value = PP.DEVICE_ID
        c.reading("down",event)
        event.pressure.return_value = .18
        event.type.return_value = Q.kCGEventTabletPointer
        c.reading("pressure",event)
        c.reading("up",event)
        assert c.exercise.samples==2 and c.exercise.trail[-1] is None
        click(c.actions["apply"])
        assert len(c.results)==3
        assert "18%–86%" in c.results[C.PEN].detail
        click(c.buttons[C.PEN])
        click(c.actions["cancel"])
        assert "18%–86%" in c.results[C.PEN].detail
        for task in C.M.TASKS:
            click(c.buttons[task])
            assert c.area and c.timer and c.token
            engine.start_input_check.assert_called_with(SOURCE,task)
            m = c.exercise.motion
            if task==C.LINE:
                for i,p in enumerate(route(m)):
                    c.stage.convertPoint_fromView_.return_value = (p[0],SOURCE.screen.size[1]-p[1])
                    c.reading("drag" if i else "down",event)
                    engine.read_input_check.return_value = replace(snapshot(()),frames=(sample(SOURCE,((0,*p),)),))
                    c.checkFrame_(c.timer)
                c.reading("up",event)
            else:
                data = tuple(sample(SOURCE,spread(m,f)) for f in sweep())
                engine.read_input_check.return_value = replace(snapshot(()),frames=data)
                c.checkFrame_(c.timer)
            assert c.exercise.complete
            engine.read_input_check.return_value = snapshot(())
            click(c.actions["apply"])
            assert c.results[task].complete
            click(c.buttons[task])
            token = c.token
            click(c.actions["retry"])
            assert c.exercise.motion is not m and c.token!=token and not c.exercise.complete
            click(c.actions["cancel"])
            assert c.results[task].complete
        assert len(c.results)==len(C.NAMES)
        for i,cause in enumerate(("timeout","focus","window","display","sleep","stop","read","changed")):
            c.refresh()
            click(c.buttons[(C.PAIR,C.LINE,C.SPREAD)[i%3]])
            assert c.area and c.timer and c.token
            token,timer = c.token,c.timer
            if cause=="timeout":
                c.started -= C.LIMIT
                c.checkFrame_(timer)
            if cause=="focus":
                situated.return_value = False
                c.checkFrame_(timer)
                situated.return_value = True
            if cause=="window":
                c.windowDidResignKey_(SimpleNamespace(object=lambda:c.area))
            if cause=="display":
                layout.return_value = None
                UI.tick(c.app)
                layout.return_value = LAYOUT
            if cause=="sleep":
                c.checkPaused_(None)
            if cause=="stop":
                UI.close(c.app)
            if cause=="read":
                engine.read_input_check.return_value = None
                c.checkFrame_(timer)
                engine.read_input_check.return_value = snapshot(())
            if cause=="changed":
                engine.input_check_source.return_value = replace(SOURCE,run=321.)
                UI.tick(c.app)
                engine.input_check_source.return_value = SOURCE
            engine.stop_input_check.assert_called_with(token)
            assert not c.token and not c.area and not c.exercise and not c.results
            assert not timer.isValid()
            c.checkFrame_(timer)
        assert not c.win.makeKeyAndOrderFront_.called or c.win.makeKeyAndOrderFront_.call_count>=3


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    app = A.NSApplication.sharedApplication()
    for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
        a = host()
        c = a._input_check_ui = UI.MDPCheckController.alloc().init().configure(a)
        try:
            with patch.object(UI.Screens,"current",return_value=None):
                hidden(c,out,style)
                lifecycle(c)
        finally:
            c.stop()
            c.win.setDelegate_(None)
            c.win.close()
        print("PASS input check",style,"· five exercises, private summary, retry, eight exit paths")


if __name__=="__main__":
    main()
