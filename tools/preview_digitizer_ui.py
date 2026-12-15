#!/usr/bin/env python3
"""Off-screen AppKit for the tablet outline, area picker, and exit button.
All topology, window ordering, HID and permissions are synthetic.
"""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from preview_extensions_ui import A,click,render,validate_buttons
from selftest_digitizer import BOTH
import dptouch_digitizer_ui as UI
from dptouch_digitizer_ui import DIG as D, V, R


def mouse(view,action,point):
    location = view.convertPoint_toView_(A.NSMakePoint(*point),None)
    action(SimpleNamespace(locationInWindow=lambda: location))


def screen(identifier,frame):
    return SimpleNamespace(frame=lambda:frame,visibleFrame=lambda:frame,
                           deviceDescription=lambda:{"NSScreenNumber":identifier})


def exercise(out,style):
    src = D.bind(BOTH,{},71,2.)
    p = screen(11,R(0,0,1920,1080))
    t = screen(22,R(-1704,-28,1704,1136))
    engine = Mock()
    engine.digitizer_context.return_value = None
    engine.ax_trusted.return_value = True
    app = SimpleNamespace(engine=engine,enabled=True,cfg=dict(pro_pen=True),_quitting=False,
                          mirror_preview=SimpleNamespace(phase="idle"),_plug_ctls={})
    c = app._digitizer_ui = UI.MDPDigitizerPanel.alloc().init().configure(app)
    v,b = c.view,c.buttons
    try:
        validate_buttons(b,v)
        render(v,out,"digitizerDemo"+style)
        assert not b["apply"].isEnabled() and not b["choose"].isEnabled()
        click(b["60"])
        assert c.plan.percent==60
        x,y,w,h = V.fit(UI.EXAMPLE.layout.main,V.RIGHT)
        mouse(v,v.mouseDown_,(x+w*.9,y+h*.8))
        mouse(v,v.mouseDragged_,(x+w*.1,y+h*.2))
        assert v.drag
        mouse(v,v.mouseUp_,(x+w*.1,y+h*.2))
        assert c.plan.region==(192,216,1536,648)
        engine.start_digitizer.assert_not_called()
        engine.digitizer_context.return_value = src
        c.refresh()
        assert b["apply"].isEnabled() and c.plan.region==src.full
        click(b["80"])
        mouse(v,v.mouseDown_,(x+w*.2,y+h*.3))
        assert not b["apply"].isEnabled()
        mouse(v,v.mouseUp_,(x+w*.85,y+h*.9))
        assert c.plan.region==(384,108,1248,648) and b["apply"].isEnabled()
        render(v,out,"digitizerArea"+style)
        app._plug_ctls = {"touchstage":SimpleNamespace(is_visible=True)}
        c.refresh()
        assert not b["apply"].isEnabled()
        app._plug_ctls = {}
        c.refresh()
        click(b["full"])
        assert c.plan.region==src.full
        # A changed display invalidates the whole pending draft.
        engine.digitizer_context.return_value = D.bind(BOTH,dict(panel_rotation=90),71,2.)
        click(b["apply"])
        engine.start_digitizer.assert_not_called()
        render(v,out,"digitizerPortrait"+style)
        engine.digitizer_context.return_value = src
        c.refresh()
        with patch.object(A,"NSScreen") as screens:
            screens.screens.return_value = [p,t]
            assert UI._screens(src)==(p,t)
            screens.screens.return_value = [p,screen(22,R(-1704,0,1704,1136))]
            assert not UI._screens(src)
            screens.screens.return_value = [t]
            click(b["apply"])
            engine.start_digitizer.assert_not_called()
        # The actual transparent picker is never ordered on screen.
        with patch.object(UI.MDPDigitizerPanel,"show") as show:
            c.picker = V.picker(c,p.frame())
            pick = c.picker.contentView()
            render(pick,None,"start")
            mouse(pick,pick.mouseDown_,(210,90))
            mouse(pick,pick.mouseUp_,(220,93))
            assert c.picker and "至少" in pick.message
            mouse(pick,pick.mouseDown_,(1350,860))
            mouse(pick,pick.mouseDragged_,(270,140))
            render(pick,out,"digitizerPicker"+style)
            mouse(pick,pick.mouseUp_,(270,140))
            assert c.picker is None and c.plan.region==(270,220,1080,720)
            show.assert_called_once()
            c.picker = V.picker(c,p.frame())
            c.picker.keyDown_(Mock(keyCode=lambda:53))
            assert c.picker is None and c.plan.region==(270,220,1080,720)
            c.picker = V.picker(c,p.frame())
            click(c.picker.contentView().subviews()[0])
            assert c.picker is None and c.plan.region==(270,220,1080,720)
            assert not c.win.isVisible()
        click(b["80"])
        outline,button = V.guides(c,t.frame(),t.visibleFrame(),c.plan)
        try:
            assert outline.ignoresMouseEvents() and not button.ignoresMouseEvents()
            assert A.NSContainsRect(t.frame(),button.frame())
            exit_button = button.contentView().subviews()[0]
            assert str(exit_button.action())=="stopDigitizer:"
            render(button.contentView(),out,"digitizerExit"+style)
            rep = render(outline.contentView(),out,"digitizerGuide"+style)
            assert rep.colorAtX_y_(rep.pixelsWide()//2,rep.pixelsHigh()//2).alphaComponent()<.01
            assert .15<rep.colorAtX_y_(8,8).alphaComponent()<.5
        finally:
            UI._drop(button)
            UI._drop(outline)
        def fake_guides(owner,frame,visible,plan):
            windows = Mock(),Mock()
            for win,rect in zip(windows,(t.frame(),R(-930,60,160,38))):
                win.frame.return_value = rect
                win.isVisible.return_value = True
            return windows
        with patch.object(UI,"_screens",return_value=(p,t)), \
                patch.object(V,"guides",side_effect=fake_guides),patch.object(V,"picker") as choose:
            # Also exercise the real control selectors without putting any
            # window on a real screen, including the confirmation and exit.
            choose.return_value.isKeyWindow.return_value = True
            choose.return_value.frame.return_value = p.frame()
            settings = Mock()
            settings.frame.return_value = R(100,100,600,600)
            settings.isVisible.return_value = True
            app.win = SimpleNamespace(win=settings,_focus_left=2)
            click(b["choose"])
            assert c.picker==choose.return_value
            settings.orderOut_.assert_called_once_with(None)
            assert app.win._focus_left==0
            settings.isVisible.return_value = False
            c.finish_pick(None,reopen=False)
            settings.orderFront_.assert_called_once_with(None)
            settings.isVisible.return_value = True
            settings.frame.return_value = t.frame()
            settings.orderOut_.reset_mock()
            engine.start_digitizer.return_value = False
            click(b["apply"])
            assert not UI.active(app)
            engine.start_digitizer.assert_called_once_with(c.plan)
            engine.start_digitizer.return_value = True
            for reason in ("button","menu","display","sleep","pause","engine"):
                c.refresh()
                click(b["apply"])
                engine.active_digitizer.return_value = c.plan
                assert UI.active(app) and not c.win.isVisible()
                windows = c.windows
                UI.tick(app)
                assert UI.active(app)
                if reason=="button":
                    c.stopDigitizer_(None)
                elif reason=="menu":
                    UI.toggle(app)
                elif reason=="display":
                    windows[0].frame.return_value = p.frame()
                    UI.tick(app)
                elif reason=="sleep":
                    c.workspacePausing_(None)
                elif reason=="pause":
                    app.enabled = False
                    UI.tick(app)
                    app.enabled = True
                else:
                    engine.active_digitizer.return_value = None
                    UI.tick(app)
                assert not UI.active(app)
                for window in windows:
                    window.close.assert_called_once()
            settings.orderOut_.assert_not_called()
        assert engine.stop_digitizer.call_count==6
    finally:
        UI.close(app)
        UI._drop(c.win)
    print("PASS digitizer",style,"UI, picker, outline, changes, exit, sleep and session loss")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    app = A.NSApplication.sharedApplication()
    for title,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
        exercise(args.out,title)


if __name__=="__main__":
    main()
