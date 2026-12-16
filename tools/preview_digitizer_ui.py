#!/usr/bin/env python3
"""Off-screen AppKit for the tablet outline, area picker, and exit button.
All topology, window ordering, HID and permissions are synthetic.
"""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from preview_extensions_ui import A,click,render,validate_buttons
from selftest_digitizer import BOTH,REVERSED
import dptouch_digitizer_ui as UI
from dptouch_digitizer_ui import DIG as D, V, R


def mouse(view,action,point):
    location = view.convertPoint_toView_(A.NSMakePoint(*point),None)
    action(SimpleNamespace(locationInWindow=lambda: location))


def screen(identifier,frame):
    return SimpleNamespace(frame=lambda:frame,visibleFrame=lambda:frame,
                           deviceDescription=lambda:{"NSScreenNumber":identifier})


def mock_focus(owner,main,visible,plan):
    """Wire actual selectors and state to windows whose ordering is inert."""
    overlay,menu = Mock(),Mock()
    menu.contentView.return_value = UI.NAV.MDPDigitizerMap.alloc().initWithFrame_(
        R(0,0,*UI.NAV.SIZE)).setup(owner,plan)
    overlay.isVisible.return_value = menu.isVisible.return_value = True
    overlay.ignoresMouseEvents.return_value = True
    overlay.frame.return_value = main
    menu.frame.return_value = R(visible.origin.x+70,visible.origin.y+54,*UI.NAV.SIZE)
    return overlay,menu


def focus_sequence(c,app,engine):
    original = c.plan
    trace = Mock(is_visible=True)
    app._plug_ctls = {"touchtrace":trace}
    def begin():
        c.toggleFocus_(None)
        assert c.focus and c.focus[0].ignoresMouseEvents()
        for item in c.focus:
            item.orderFrontRegardless.assert_called_once()
            item.makeKeyAndOrderFront_.assert_not_called()
        return c.focus[1].contentView()
    card = begin()
    click(card.buttons["4"])
    c.spaceChanged_(None)
    assert not c.focus and not card.owner and c.plan is original
    engine.focus_digitizer.assert_not_called()
    card = begin()
    click(card.buttons["2"])
    c.toggleFocus_(None)
    assert not card.owner and not c.focus and c.plan is original
    engine.focus_digitizer.assert_not_called()
    card = begin()
    click(card.buttons["2"])
    engine.focus_digitizer.return_value = False
    click(card.buttons["apply"])
    assert c.focus and c.plan is original and "抬笔" in card.note
    trace.tick.assert_not_called()
    engine.focus_digitizer.return_value = True
    click(card.buttons["apply"])
    assert not c.focus and c.plan.level==2 and c.plan.same_canvas(original)
    engine.active_digitizer.return_value = c.plan
    trace.tick.assert_called_once_with()
    # A detached old view may not affect the newly focused session.
    c.apply_focus(card)
    assert engine.focus_digitizer.call_count==2
    card = begin()
    click(card.buttons["1"])
    click(card.buttons["apply"])
    assert not c.focus and c.plan==original
    assert trace.tick.call_count==2
    engine.active_digitizer.return_value = c.plan
    card = begin()
    c.focus[1].frame.return_value = R(50,50,*UI.NAV.SIZE)
    UI.tick(app)
    assert not c.focus and not card.owner and c.plan==original and c.routing
    app._plug_ctls = {}


def exercise(out,style):
    src = D.bind(BOTH,{},71,2.)
    p = screen(11,R(0,0,1920,1080))
    t = screen(22,R(-1704,-28,1704,1136))
    engine = Mock()
    engine.digitizer_context.return_value = None
    engine.digitizer_preview.side_effect = lambda: (engine.digitizer_context(),None)
    engine.ax_trusted.return_value = True
    app = SimpleNamespace(engine=engine,enabled=True,cfg=dict(pro_pen=True),_quitting=False,
                          mirror_preview=SimpleNamespace(phase="idle"),_plug_ctls={})
    c = app._digitizer_ui = UI.MDPDigitizerPanel.alloc().init().configure(app)
    v,b = c.view,c.buttons
    try:
        validate_buttons(b,v)
        render(v,out,"digitizerDemo"+style)
        assert not b["apply"].isEnabled() and not b["choose"].isEnabled()
        assert v.example and not v.detail and "唯一显示器" not in v.tip
        for issue,(tip,detail) in UI.PREVIEW_HELP.items():
            with patch.object(engine,"digitizer_preview",return_value=(None,issue)):
                c.refresh()
                assert (v.tip,v.detail)==(tip,detail)
                assert not b["apply"].isEnabled() and not b["choose"].isEnabled()
                assert tip in b["apply"].accessibilityHelp() and detail in b["choose"].toolTip()
        with patch.object(engine,"digitizer_preview",return_value=(None,"tablet_only")):
            c.refresh()
            assert v.example and "唯一显示器" in v.tip and "扩展屏" in v.detail
            assert not b["apply"].isEnabled() and not b["choose"].isEnabled()
            assert b["practice"].isEnabled()
            for key in ("apply","choose"):
                assert v.tip in b[key].accessibilityHelp() and v.detail in b[key].toolTip()
            render(v,out,"digitizerTabletOnly"+style)
            app.enabled = False
            c.refresh()
            assert "暂停" in v.tip and not v.detail
            app.enabled = True
            c.refresh()
            assert "唯一显示器" in v.tip
        c.refresh()
        assert "唯一显示器" not in v.tip and not v.detail
        reverse = D.bind(REVERSED,{},71,2.)
        drawing = screen(11,R(1704,56,1920,1080))
        pad = screen(22,R(0,0,1704,1136))
        with patch.object(A,"NSScreen") as screens:
            screens.screens.return_value = [pad,drawing]
            assert UI._screens(reverse)==(drawing,pad)
            assert not UI._screens(src)
            engine.digitizer_context.return_value = reverse
            c.refresh()
            assert v.role=="扩展屏" and v.drawing_name=="G27q-30"
            assert b["apply"].isEnabled() and b["choose"].isEnabled()
            assert b["full"].title()=="整个扩展屏" and b["choose"].title()=="在扩展屏圈选…"
            render(v,out,"digitizerTabletPrimary"+style)
            with patch.object(V,"picker") as choose:
                choose.return_value.isKeyWindow.return_value = True
                choose.return_value.frame.return_value = drawing.frame()
                click(b["choose"])
                choose.assert_called_once_with(c,drawing.frame())
                c.finish_pick((50,90,960,400),reopen=False)
                assert c.plan.region==(50,90,960,400)
            screens.screens.return_value = [pad,screen(11,R(1704,0,1920,1080))]
            assert not UI._screens(reverse)
            click(b["apply"])
            engine.start_digitizer.assert_not_called()
            assert "布局" in v.tip
            engine.digitizer_context.return_value = None
            c.refresh()
        original = c.plan
        click(b["practice"])
        demo = c.practice
        validate_buttons(demo.buttons,demo)
        assert demo.draft.level==2 and all(btn.isHidden() for btn in b.values())
        render(v,out,"digitizerPractice"+style)
        click(demo.buttons["4"])
        x,y,w,h = demo.map_area()
        mouse(demo,demo.mouseDown_,(x+w*.21,y+h*.8))
        mouse(demo,demo.mouseDragged_,(x+w*.75,y+h*.74))
        mouse(demo,demo.mouseUp_,(x+w*.75,y+h*.74))
        render(v,out,"digitizerPractice4"+style)
        assert demo.draft.level==4 and abs(demo.draft.center[0]-.75)<1e-5
        click(demo.buttons["cancel"])
        assert demo.draft.center==(.5,.5)
        click(demo.buttons["apply"])
        assert c.plan is original and c.practice is None and demo.owner is None
        engine.focus_digitizer.assert_not_called()
        assert all(not btn.isHidden() for btn in b.values())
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
        assert not v.example and not v.detail and "唯一显示器" not in b["apply"].toolTip()
        with patch.object(c,"win",Mock(isVisible=Mock(return_value=True))):
            with patch.object(engine,"digitizer_preview",return_value=(None,"tablet_only")):
                UI.tick(app)
                assert "唯一显示器" in v.tip and not b["apply"].isEnabled()
            UI.tick(app)
            assert not v.example and not v.detail and b["apply"].isEnabled()
            assert all(b[key].accessibilityHelp()==label for key,label in UI.CONTROL_HELP.items())
        click(b["80"])
        mouse(v,v.mouseDown_,(x+w*.2,y+h*.3))
        assert not b["apply"].isEnabled()
        mouse(v,v.mouseUp_,(x+w*.85,y+h*.9))
        assert c.plan.region==(384,108,1248,648) and b["apply"].isEnabled()
        render(v,out,"digitizerArea"+style)
        for pid in ("touchstage","touchview"):
            app._plug_ctls = {pid:SimpleNamespace(is_visible=True)}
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
        engine.digitizer_context.return_value = D.bind(
            [dict(BOTH[0],bounds=(0,0,15600,420)),BOTH[1]],{},71,2.)
        c.refresh()
        assert c.plan.region!=c.source.full and "中央区域" in c.message
        assert b["choose"].isEnabled()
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
            assert str(button.contentView().navigation.action())=="toggleFocus:"
            render(button.contentView(),out,"digitizerExit"+style)
            rep = render(outline.contentView(),out,"digitizerGuide"+style)
            assert rep.colorAtX_y_(rep.pixelsWide()//2,rep.pixelsHigh()//2).alphaComponent()<.01
            assert .15<rep.colorAtX_y_(8,8).alphaComponent()<.5
        finally:
            UI._drop(button)
            UI._drop(outline)
        outline,ctrl = UI.NAV.windows(c,p.frame(),t.visibleFrame(),c.plan)
        try:
            target,card = outline.contentView(),ctrl.contentView()
            assert outline.ignoresMouseEvents() and not ctrl.ignoresMouseEvents()
            c.focus = outline,ctrl
            validate_buttons(card.buttons,card)
            assert not card.buttons["apply"].isEnabled()
            click(card.buttons["4"])
            x,y,w,h = card.map_area()
            mouse(card,card.mouseDown_,(x+w*.9,y+h*.65))
            mouse(card,card.mouseUp_,(x+w*.9,y+h*.65))
            assert card.draft.level==4 and card.draft.center[0]==.875
            assert target.draft is card.draft and c.plan is card.original
            render(card,out,"digitizerMap"+style)
            rep = render(target,out,"digitizerTarget"+style)
            def alpha(x,y):
                return rep.colorAtX_y_(round(rep.pixelsWide()*x/p.frame().size.width),
                                        round(rep.pixelsHigh()*y/p.frame().size.height)).alphaComponent()
            px,py,pw,ph = card.draft.spans
            assert alpha(12,10)<.01
            assert .12<alpha(318,336)<.32
            assert alpha(px+.3*pw,py+.3*ph)<.01
            click(card.buttons["cancel"])
            assert not c.focus and not card.owner
            engine.focus_digitizer.assert_not_called()
        finally:
            c.close_focus()
        def fake_guides(owner,frame,visible,plan):
            windows = Mock(),Mock()
            for win,rect in zip(windows,(t.frame(),R(-930,60,160,38))):
                win.frame.return_value = rect
                win.isVisible.return_value = True
            return windows
        with patch.object(UI,"_screens",return_value=(p,t)), \
                patch.object(UI.NAV,"windows",side_effect=mock_focus), \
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
            for session,reason in enumerate(("button","menu","display","sleep","pause","engine","stale"),1):
                c.refresh()
                click(b["apply"])
                engine.active_digitizer.return_value = c.plan
                assert UI.active(app) and not c.win.isVisible() and c.session==session
                windows = c.windows
                UI.tick(app)
                assert UI.active(app)
                if session==1:
                    focus_sequence(c,app,engine)
                c.toggleFocus_(None)
                focus = c.focus
                assert focus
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
                elif reason=="stale":
                    active_card = focus[1].contentView()
                    click(active_card.buttons["4"])
                    engine.digitizer_context.return_value = None
                    click(active_card.buttons["apply"])
                else:
                    engine.active_digitizer.return_value = None
                    UI.tick(app)
                assert not UI.active(app) and not c.focus
                for window in (*windows,*focus):
                    window.close.assert_called_once()
            settings.orderOut_.assert_not_called()
        assert engine.stop_digitizer.call_count==7 and engine.focus_digitizer.call_count==3
    finally:
        UI.close(app)
        UI._drop(c.win)
    print("PASS digitizer",style,"picker, guide, practice, focus, pen-down, seven exits")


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
