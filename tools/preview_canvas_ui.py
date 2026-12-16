"""Fake picker, fake display identity, synthetic region only. No window is ordered."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from preview_digitizer_ui import A,D,UI,V,R,BOTH,REVERSED,click,screen,render,mock_focus
from preview_extensions_ui import validate_buttons

Canvas = UI.Canvas
main = screen(11,R(0,0,1920,1080))
tablet = screen(22,R(-1092,0,1092,728))
info = [BOTH[0],dict(BOTH[1],bounds=(-1092,352,1092,728))]
binding = D.bind(info,{},71,2.)
plan = D.Plan(binding,(338,196,1160,754),80)


class MDPSyntheticPaper(A.NSView):
    def drawRect_(self,dirty):
        area = (0.,0.,*self.bounds().size)
        V._color(Canvas.DARK).setFill()
        A.NSRectFill(self.bounds())
        rect = V.inner(area,self.model.guide)
        UI.NAV._demo(rect,self.model.crop)
        V._active(area,self.model.guide,0x3EEDBF)
        w,h = self.bounds().size
        V._text("画布返显    /    离线模拟画面",R(0,h-55,w,35),17,
                fg=V._color(0xBDCADA),bold=True,align="center")


def picture(c,out,style):
    canvas = Canvas.output(tablet.frame())
    outline,badge = V.guides(c,tablet.frame(),tablet.visibleFrame(),plan)
    try:
        v = canvas.contentView()
        assert v.layer() and not canvas.isVisible() and canvas.alphaValue()==0
        assert not canvas.ignoresMouseEvents() and not canvas.isMovable() and canvas.isOpaque()
        assert canvas.level()<outline.level()<badge.level()
        assert canvas.styleMask() & A.NSWindowStyleMaskNonactivatingPanel
        render(v,None,"blank")
        v.mouseDown_(None)
        v.scrollWheel_(None)
        bar = badge.contentView()
        assert bar.preview and str(bar.preview.action())=="toggleCanvas:"
        validate_buttons({str(b.identifier()):b for b in bar.subviews()},bar)
        bar.update_preview(plan,"live")
        scene = MDPSyntheticPaper.alloc().initWithFrame_(v.bounds())
        scene.model = plan.aim(2,(.64,.36))
        bar.update_preview(scene.model,"live")
        badge.setContentView_(A.NSView.alloc().initWithFrame_(bar.bounds()))
        bar.setFrameOrigin_(((scene.bounds().size.width-bar.bounds().size.width)/2,9))
        scene.addSubview_(bar)
        canvas.setContentView_(scene)
        render(scene,out,"canvas"+style)
    finally:
        for w in (canvas,outline,badge):
            UI._drop(w)


def fake_window(frame,screen):
    w = Mock()
    w.isVisible.return_value = True
    w.ignoresMouseEvents.return_value = False
    w.frame.return_value = frame
    w.screen.return_value = screen
    v = A.NSView.alloc().initWithFrame_(R(0,0,*frame.size))
    w.contentView.return_value = v
    return w


def lifecycle(c,app,out,tag,main,tablet,plan):
    binding = plan.source
    engine = app.engine
    engine.digitizer_context.return_value = binding
    engine.active_digitizer.return_value = plan
    def focus(old,new):
        assert engine.active_digitizer.return_value is old
        engine.active_digitizer.return_value = new
        return True
    engine.focus_digitizer.side_effect = focus
    overlay,badge = V.guides(c,tablet.frame(),tablet.visibleFrame(),plan)
    bar = badge.contentView()
    show = bar.preview
    first,second = fake_window(tablet.frame(),tablet),fake_window(badge.frame(),tablet)
    second.contentView.return_value = bar
    second.setFrame_display_.side_effect = lambda r,display:setattr(second.frame,"return_value",r)
    try:
        with (patch.object(UI,"_screens",return_value=(main,tablet)),
              patch.object(UI.NAV,"windows",side_effect=mock_focus),
              patch.object(Canvas,"output",side_effect=lambda r:fake_window(r,tablet)) as reserve,
              patch.object(Canvas.Feed,"create") as new):
            def reset():
                assert not c.canvas
                c.plan,c.source = plan,binding
                engine.active_digitizer.return_value = plan
                app._ask.return_value = 1
                app._ask.side_effect = None
                c.windows = first,second
                c.session += 1
                bar.update_preview(plan,"off")
                engine.stop_digitizer.reset_mock()
                reserve.reset_mock()
                new.reset_mock()
                new.return_value = Mock()
                return new.return_value
            def ready(feed):
                click(show)
                session = c.canvas
                feed.selectCanvasOnDisplay_bounds_region_.assert_called_once_with(
                    11,R(*binding.drawing_bounds),R(*plan.region))
                assert binding.drawing_role in app._ask.call_args.args[0]
                assert binding.drawing_name in app._ask.call_args.args[1]
                assert session.phase=="choosing" and not bar.navigation.isEnabled()
                assert not session.panel and not reserve.called
                c.toggleFocus_(None)
                assert not c.focus
                feed.state.return_value = "ready"
                feed.startInView_displayNumber_.return_value = True
                feed.showCanvasIn_crop_clockwise_.return_value = True
                session.canvasTick_(session.timer)
                panel = session.panel
                assert panel and session.phase=="starting"
                assert not panel.setAlphaValue_.called
                feed.showCanvasIn_crop_clockwise_.assert_called_once_with(*Canvas.projection(plan))
                feed.startInView_displayNumber_.assert_called_once_with(panel.contentView(),22)
                feed.state.return_value = "live"
                session.canvasTick_(session.timer)
                assert session.phase=="live" and bar.navigation.isEnabled()
                panel.setAlphaValue_.assert_called_once_with(1.)
                assert bar.preview.title()=="停止返显"
                return session,panel
            feed = reset()
            app._ask.return_value = 0
            click(show)
            assert not c.canvas and not new.called and not reserve.called
            def late(*args):
                c.stop()
                return 1
            app._ask.side_effect = late
            click(show)
            assert not c.canvas and not c.windows and not new.called
            for key in ("cancelled","busy","timeout","failed","rejected","manual"):
                feed = reset()
                click(show)
                session = c.canvas
                token = session.timer
                if key=="manual":
                    click(show)
                else:
                    feed.state.return_value = key
                    session.canvasTick_(token)
                assert not c.canvas and c.windows and not session.owner and not token.isValid()
                assert not reserve.called and not feed.startInView_displayNumber_.called
                feed.stop.assert_called_once()
                feed.state.return_value = "ready"
                session.canvasTick_(token)
                assert not reserve.called
            feed = reset()
            session,panel = ready(feed)
            render(bar,out,"canvasLive"+tag)
            home = second.frame()
            click(bar.move)
            assert second.frame().origin.y>tablet.frame().size.height/2
            assert c.canvas is session and not c.focus and c.plan is plan
            click(bar.move)
            assert A.NSEqualRects(home,second.frame())
            assert feed.showCanvasIn_crop_clockwise_.call_count==1
            click(bar.navigation)
            card = c.focus[1].contentView()
            click(card.buttons["4"])
            assert feed.showCanvasIn_crop_clockwise_.call_count==1
            engine.focus_digitizer.side_effect = None
            engine.focus_digitizer.return_value = False
            click(card.buttons["apply"])
            assert c.plan is plan and c.focus
            assert feed.showCanvasIn_crop_clockwise_.call_count==1
            engine.focus_digitizer.side_effect = focus
            click(card.buttons["apply"])
            assert c.plan.level==4 and not c.focus
            feed.showCanvasIn_crop_clockwise_.assert_called_with(*Canvas.projection(c.plan))
            assert feed.startInView_displayNumber_.call_count==1
            click(show)
            assert c.routing and not c.canvas and c.plan.level==4
            engine.stop_digitizer.assert_not_called()
            panel.close.assert_called_once()
            feed.stop.assert_called_once()
            for cause in ("phase","source","viewport","unplug","display","menu","space","focus","sleep","pause","stream"):
                feed = reset()
                session,panel = ready(feed)
                timer = session.timer
                if cause=="phase":
                    feed.state.return_value = "ended"
                if cause=="source":
                    engine.active_digitizer.return_value = plan.aim(2)
                if cause=="viewport":
                    panel.frame.return_value = R(0,0,640,480)
                if cause=="unplug":
                    panel.screen.return_value = None
                if cause=="display":
                    panel.screen.return_value = main
                if cause=="menu":
                    UI.toggle(app)
                if cause=="space":
                    c.spaceChanged_(None)
                if cause=="sleep":
                    c.workspacePausing_(None)
                if cause=="pause":
                    app.enabled = False
                    c.tick()
                    app.enabled = True
                if cause=="stream":
                    feed.state.side_effect = RuntimeError("late")
                if cause=="focus":
                    feed.showCanvasIn_crop_clockwise_.return_value = False
                    click(bar.navigation)
                    card = c.focus[1].contentView()
                    click(card.buttons["2"])
                    click(card.buttons["apply"])
                session.canvasTick_(timer)
                assert not c.canvas and not c.routing and not timer.isValid(),cause
                engine.stop_digitizer.assert_called_once()
                feed.stop.assert_called_once()
                panel.close.assert_called_once()
                assert panel.setAlphaValue_.call_args.args==(0.,)
                session.canvasTick_(timer)
                assert not session.feed and not session.panel and not session.owner
            print("PASS Canvas",tag,"· confirmed source, release-gated focus, manual stop and 11 interruptions")
    finally:
        c.stop()
        UI._drop(overlay)
        UI._drop(badge)


def main_test():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    out = parser.parse_args().out
    host = A.NSApplication.sharedApplication()
    for tag,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        host.setAppearance_(A.NSAppearance.appearanceNamed_(name))
        engine = Mock()
        engine.digitizer_context.return_value = None
        engine.digitizer_preview.side_effect = lambda: (engine.digitizer_context(),None)
        app = SimpleNamespace(engine=engine,enabled=True,cfg=dict(pro_pen=True),_quitting=False,
            mirror_preview=SimpleNamespace(phase="idle"),_plug_ctls={},_ask=Mock(),_warn=Mock())
        c = app._digitizer_ui = UI.MDPDigitizerPanel.alloc().init().configure(app)
        try:
            with patch.object(Canvas.Feed,"available",return_value=True):
                picture(c,out,tag)
                lifecycle(c,app,out,tag,main,tablet,plan)
                reverse = D.bind(REVERSED,{},71,2.)
                lifecycle(c,app,out,tag+"TabletPrimary",screen(11,R(1704,56,1920,1080)),
                          screen(22,R(0,0,1704,1136)),D.Plan(reverse,plan.region,80))
            with patch.object(Canvas.Feed,"available",return_value=False):
                a,b = V.guides(c,tablet.frame(),tablet.visibleFrame(),plan)
                assert not b.contentView().preview and b.contentView().navigation
                UI._drop(a)
                UI._drop(b)
        finally:
            c.stop()
            UI._drop(c.win)


if __name__=="__main__":
    main_test()
