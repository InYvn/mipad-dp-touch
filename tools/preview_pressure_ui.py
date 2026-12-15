#!/usr/bin/env python3
"""Real hidden AppKit views, local synthetic packets, no device or input posts."""
import argparse
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from selftest_settings_studio import D,Host
from preview_extensions_ui import A,Q,click,validate_buttons,render
from selftest_input_check import LAYOUT,SOURCE
import dptouch_pressure_ui as UI

V,P,PP = UI.V,UI.P,UI.PP


def host():
    app = Host()
    app._quitting = False
    app.cfg.update(pro_pen=True,pen_pressure=1,pen_steady=3)
    app.engine.input_check_source = Mock(return_value=SOURCE)
    app.engine.set_pen_feel = Mock(return_value=True)
    app._reflect = Mock()
    app.apply_pen_profile = lambda *args:D.DPApp.apply_pen_profile(app,*args)
    return app


def motion(c,kind,x,raw,*,y=130,pen=PP.DEVICE_ID):
    point = c.view.convertPoint_toView_(A.NSMakePoint(V.LEFT+x*(V.RIGHT-V.LEFT),y),None)
    pressure = c.lesson.original.curve(raw)
    event = SimpleNamespace(type=lambda:Q.kCGEventTabletPointer if kind=="pressure" else Q.kCGEventLeftMouseDragged,
                            subtype=lambda:Q.kCGEventMouseSubtypeTabletPoint,deviceID=lambda:pen,
                            pressure=lambda:round(8191*pressure)/8191,locationInWindow=lambda:point)
    {"down":c.view.mouseDown_,"drag":c.view.mouseDragged_,"up":c.view.mouseUp_,
     "pressure":c.view.tabletPoint_}[kind](event)


def stroke(c,raw,limit=96):
    def p(i):
        return raw(i) if callable(raw) else raw
    motion(c,"down",0,p(0))
    for i in range(1,limit+1):
        motion(c,"drag",i/96,p(i))
        if i%6==2:
            motion(c,"pressure",i/96,p(i))
    motion(c,"up",limit/96,0.)


def preview(c,out,style):
    def save(name):
        validate_buttons(c.buttons,c.view)
        render(c.view,out,"pressure"+name+style)
    app,b = c.app,c.buttons
    assert not c.win.isVisible() and c.win.canBecomeKeyWindow()
    with patch.object(UI.Screens,"current",return_value=LAYOUT) as layout, \
            patch.object(UI,"_located",return_value=True) as same, \
            patch.object(D,"save_cfg",return_value=True) as disk:
        assert UI.binding(app,c.win)==(SOURCE,"")
        layout.return_value = None
        c.prepare(*UI.binding(app,c.win))
        assert not c.source and c.lesson.example
        for i in range(3):
            click(b[str(i)])
            assert c.lesson.example.levels==V.EXAMPLES[i][1]
            motion(c,"down",0,.4)
            assert not c.lesson.stroke
            c.commit()
        save("Demo")
        with patch.object(UI.MDPPressurePanel,"show") as show:
            click(b["apply"])
            assert show.called
        assert not disk.called and not app.engine.set_pen_feel.called
        layout.return_value = LAYOUT
        app.engine.input_check_source.return_value = replace(SOURCE,pen=0)
        assert not UI.binding(app,c.win)[0]
        app.engine.input_check_source.return_value = SOURCE
        c.prepare(*UI.binding(app,c.win))
        motion(c,"down",0,.1,pen=PP.DEVICE_ID+1)
        assert not c.lesson.stroke and c.lesson.hint
        motion(c,"down",0,.3)
        motion(c,"drag",.55,.2,y=20)
        assert not c.lesson.stroke and c.lesson.hint
        stroke(c,.45,limit=15)
        assert c.lesson.stage==0 and c.lesson.hint
        stroke(c,.09)
        assert c.lesson.stage==1 and c.lesson.values[0]==90
        stroke(c,.12)
        assert c.lesson.stage==1 and c.lesson.hint
        click(b["restart"])
        assert c.lesson.stage==0 and c.lesson.values==[None]*3
        stroke(c,.125)
        stroke(c,.357)
        assert c.lesson.stage==2 and not b["apply"].isEnabled()
        motion(c,"down",0,.667)
        for i in range(35):
            motion(c,"drag",i/48,.60+(i%5)*.02)
        save("Sample")
        motion(c,"up",.7,0.)
        assert not c.lesson.reviewing
        stroke(c,.657)
        assert c.lesson.reviewing and b["apply"].isEnabled()
        click(b["2"])
        assert not c.lesson.reviewing and not b["apply"].isEnabled()
        stroke(c,.655)
        assert c.lesson.response.levels==(125,357,655)
        save("Compare")
        motion(c,"down",0,.1)
        assert not b["apply"].isEnabled()
        c.commit()
        motion(c,"up",.01,0.)
        stroke(c,lambda i:.1+.72*i/96)
        assert c.lesson.reviewing and len(c.lesson.pattern)==P.SAMPLES
        assert not disk.called and not app.engine.set_pen_feel.called
        app.engine.set_pen_feel.return_value = False
        click(b["apply"])
        assert not disk.called and app.cfg["pen_pressure"]==1 and not c.applied
        app.engine.set_pen_feel.return_value = True
        disk.return_value = False
        click(b["apply"])
        assert c.applied and "未能保存" in c.lesson.hint and disk.call_count==1
        assert app.cfg["pen_pressure"]==0 and app.cfg["pen_steady"]==3
        assert app.cfg["pen_response"]==[125,357,655]
        assert not b["0"].isEnabled()
        click(b["apply"])
        assert not c.applied and app.cfg["pen_pressure"]==1 and app.cfg["pen_response"] is None
        disk.return_value = True
        click(b["apply"])
        save("Applied")
        app.cfg["pen_pressure"] = 3
        click(b["apply"])
        assert disk.call_count==3 and c.lesson is None and app.cfg["pen_pressure"]==3
        assert not c.win.isVisible()
        for cause in ("time","escape","close","sleep","lost-key","other-run","other-screen","disabled","moved"):
            c.prepare(SOURCE)
            stroke(c,.13)
            old = c.lesson
            motion(c,"down",.03,.1)
            if cause=="time":
                c.started -= P.TIME_LIMIT-10
                UI.tick(app)
                assert c.lesson and 1<=c.remaining()<=10
                save("Countdown")
                c.started -= P.TIME_LIMIT+1.
            if cause=="escape":
                c.win.cancelOperation_(None)
            if cause=="close":
                c.windowWillClose_(None)
            if cause=="sleep":
                c.pressurePaused_(None)
            if cause=="lost-key":
                c.windowDidResignKey_(None)
            if cause=="other-run":
                app.engine.input_check_source.return_value = replace(SOURCE,run=270.)
            if cause=="other-screen":
                layout.return_value = dict(LAYOUT,mirrored=True)
            if cause=="moved":
                same.return_value = False
            if cause=="disabled":
                app.enabled = False
            UI.tick(app)
            assert not c.lesson and not old.stroke and not old.pattern and old.values==[None]*3,cause
            assert not any("%" in str(b[str(i)].title()) for i in range(3))
            app.enabled = same.return_value = True
            layout.return_value = LAYOUT
            app.engine.input_check_source.return_value = SOURCE
        assert disk.call_count==3
        assert not c.win.isVisible()


def locate():
    win,screen = Mock(),Mock()
    win.screen.return_value = screen
    win.frame.return_value = V.R(-1100,129,V.W,V.H)
    screen.frame.return_value = V.R(*SOURCE.screen.frame)
    screen.visibleFrame.return_value = V.R(*SOURCE.screen.visible)
    screen.deviceDescription.return_value = {"NSScreenNumber":22}
    with patch.object(A,"NSApp",Mock()):
        assert UI._located(win,SOURCE)
        win.frame.return_value = V.R(-300,129,V.W,V.H)
        assert not UI._located(win,SOURCE)
        win.frame.return_value = V.R(-1100,129,V.W,V.H)
        win.isKeyWindow.return_value = False
        assert not UI._located(win,SOURCE)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    ns = A.NSApplication.sharedApplication()
    ns.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    locate()
    for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        ns.setAppearance_(A.NSAppearance.appearanceNamed_(name))
        app = host()
        c = app._pressure_ui = UI.MDPPressurePanel.alloc().init().configure(app)
        try:
            preview(c,out,style)
        finally:
            UI.close(app)
            c.win.setDelegate_(None)
            c.win.close()
        print("PASS pressure",style,"· guarded apply / restore, nine exit paths, example / practice / review")


if __name__=="__main__":
    main()
