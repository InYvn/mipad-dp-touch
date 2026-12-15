"""Hidden AppKit surfaces only. The picker, stream and all ordering are fakes."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,render,validate_buttons,plugin


def event(view,x,y,clicks=1):
    e = Mock()
    e.locationInWindow.return_value = view.convertPoint_toView_(A.NSMakePoint(x,y),None)
    e.clickCount.return_value = clicks
    e.hasPreciseScrollingDeltas.return_value = False
    e.scrollingDeltaY.return_value = 4.
    e.magnification.return_value = .3
    return e


def panes(c,surface,buttons,out=None,tag=""):
    previous = c.camera
    click(buttons["rows"])
    f = c.framing
    assert f.axis=="rows" and c.area=="A 区" and c.buttons["rows"].active
    validate_buttons(c.buttons,c.view)
    if c.tools:
        validate_buttons(c.tools,c.screen)
    assert not f.pick((f.box[0]/2,f.box[1]/2))
    def target(index,u=.5,v=.5,clicks=1):
        x,y,w,h = surface.panes()[index]
        return event(surface,x+w*u,y+h*v,clicks)
    click(buttons["z4"])
    c.locate((.452,.637))
    a = c.camera
    surface.mouseDown_(target(1))
    surface.mouseUp_(target(1))
    assert c.area=="B 区" and f.cameras[0]==a
    surface.magnifyWithEvent_(target(1,.5,.44))
    assert f.cameras[0]==a and c.camera.zoom>2
    click(buttons["z4"])
    c.locate((.452,.874))
    if out and not c.feed:
        render(c.screen if c.screen else c.view,out,"touchviewRows"+tag)
    click(buttons["hold"])
    assert f.held and f.active==1 and c.buttons["hold"].active
    surface.mouseDown_(target(0,clicks=2))
    surface.scrollWheel_(target(0))
    surface.magnifyWithEvent_(target(0))
    assert not c.gesture and f.active==1 and f.cameras[0]==a
    if out and not c.feed:
        render(c.screen if c.screen else c.view,out,"touchviewHeld"+tag)
    click(c.buttons["hold"])
    assert not f.held
    b = c.camera
    surface.mouseDown_(target(0,.51,.48))
    surface.mouseDragged_(target(1,.12,.83))
    surface.mouseUp_(target(1,.1,.82))
    assert f.active==0 and f.cameras[1]==b and not c.gesture
    surface.mouseDown_(target(0,clicks=2))
    assert c.camera.zoom==1 and f.cameras[1]==b
    click(buttons["mark"])
    surface.mouseDown_(target(0,.42,.35))
    surface.mouseDragged_(target(0,.68,.78))
    assert c.mark and c.selection and f.cameras[1]==b
    if out and not c.feed:
        render(c.screen if c.screen else c.view,out,"touchviewPairSelection"+tag)
    surface.mouseUp_(target(0,.68,.78))
    assert not c.mark and not c.selection and c.camera.zoom>1 and f.cameras[1]==b
    pair = f.cameras
    click(c.buttons["columns"])
    assert f.axis=="columns" and f.active==0
    c.zoom(2.8)
    c.locate((.194,.766))
    a = c.camera
    surface.scrollWheel_(target(1))
    assert f.active==1 and f.cameras[0]==a
    c.zoom(2.8)
    c.locate((.707,.766))
    if out and not c.feed:
        render(c.screen if c.screen else c.view,out,"touchviewColumns"+tag)
    click(buttons["hold"])
    assert f.held
    click(buttons["rows"])
    assert not f.held and f.cameras==pair and f.active==0
    click(buttons["mark"])
    surface.mouseDown_(target(1))
    assert c.gesture
    click(buttons["rows"])
    surface.mouseUp_(target(0))
    assert not c.mark and not c.gesture and not f.axis and c.camera==previous
    assert buttons["hold"].isHidden() and not buttons["hold"].isEnabled()
    if c.feed:
        assert [x.args[0] for x in c.feed.setFirstPaneHeld_.call_args_list]==[True,False,True,False]


def fake_output(c,mod,layout,out,style):
    # A real hidden view tree receives synthetic actions. Only the stand-in
    # objects below can receive orderFront, startInView, or selectWindow.
    control,output = Mock(),Mock()
    control.isVisible.return_value = True
    output.isVisible.return_value = True
    output.ignoresMouseEvents.return_value = False
    output.setContentView_.side_effect = c.output.setContentView_
    output.setFrame_display_.side_effect = c.output.setFrame_display_
    def configure(info):
        screen = info["screens"][1]
        output.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":20}
        output.screen.return_value.frame.return_value = A.NSMakeRect(*screen["frame"])
        output.frame.return_value = A.NSMakeRect(*screen["visible"])
        layout.return_value = info
        c.set_layout(info)
    with (patch.object(c,"win",control),patch.object(c,"output",output),
          patch.object(mod.Feed,"create") as create):
        feeds = []
        def factory():
            feed = Mock()
            feed.state.return_value = "choosing"
            feed.imageSize.return_value = (1280.,800.)
            feed.startInView_displayNumber_.return_value = True
            feeds.append(feed)
            return feed
        create.side_effect = factory
        b = c.buttons
        for size in ((1704,1110),(750,1064),(480,360)):
            frame = (-size[0],0,*size)
            tablet = dict(LAYOUT["screens"][1],frame=frame,visible=frame)
            configure(dict(LAYOUT,screens=[LAYOUT["screens"][0],tablet]))
            click(b["lesson"])
            assert c.mode=="lesson" and not c.feed and not c.timer
            assert c.screen.bounds().size.width==size[0]
            validate_buttons(c.tools,c.screen)
            panes(c,c.picture,c.tools,out,"Pad"+str(size[0])+style)
            click(c.tools["z2"])
            assert c.camera.zoom==2 and b["z2"].active
            click(c.tools["mark"])
            assert c.mark
            click(b["mark"])
            assert not c.mark
            click(c.tools["z0"])
            if size==(1704,1110):
                render(c.screen,out,"touchviewTablet"+style)
            if size==(750,1064):
                click(c.tools["z3"])
                c.locate((.47,.79))
                render(c.screen,out,"touchviewPortrait"+style)
            old = c.tools["z4"]
            click(c.tools["stop"])
            assert c.mode=="sample" and not c.screen and not c.tools
            c.performAction_(old)
            assert c.camera.zoom==1
        create.assert_not_called()
        configure(LAYOUT)
        def start():
            output.reset_mock()
            click(b["select"])
            feed = feeds[-1]
            feed.selectWindow.assert_called_once()
            feed.startInView_displayNumber_.assert_not_called()
            output.orderFrontRegardless.assert_not_called()
            assert c.mode=="choosing" and c.timer
            assert not b["lesson"].isEnabled() and not b["mark"].isEnabled()
            return feed
        def ready():
            feed = start()
            feed.state.return_value = "ready"
            c.poll_(c.timer)
            return feed
        def live():
            feed = ready()
            assert c.mode=="starting"
            feed.startInView_displayNumber_.assert_called_once_with(c.picture,20)
            output.orderFrontRegardless.assert_called_once()
            output.setAlphaValue_.assert_called_with(1.)
            feed.state.return_value = "live"
            c.poll_(c.timer)
            assert c.mode=="live"
            return feed
        def stopped(feed):
            feed.stop.assert_called_once()
            assert c.mode=="sample" and not c.screen and not c.feed and not c.timer and not c.tools
            output.orderOut_.assert_called_with(None)
            output.setAlphaValue_.assert_called_with(0.)

        feed = start()
        old_timer = c.timer
        click(b["select"])
        stopped(feed)
        assert not old_timer.isValid()
        feed.state.return_value = "ready"
        second = start()
        c.poll_(old_timer)
        feed.startInView_displayNumber_.assert_not_called()
        second.startInView_displayNumber_.assert_not_called()
        second.state.return_value = "cancelled"
        c.poll_(c.timer)
        stopped(second)
        for reason in ("rejected","busy","timeout","failed"):
            feed = start()
            feed.state.return_value = reason
            c.poll_(c.timer)
            stopped(feed)
            assert c.note==mod.ENDED[reason]
        feed = start()
        layout.return_value = None
        feed.state.return_value = "ready"
        c.poll_(c.timer)
        stopped(feed)
        feed.startInView_displayNumber_.assert_not_called()
        output.orderFrontRegardless.assert_not_called()
        configure(LAYOUT)
        output.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":1}
        feed = ready()
        stopped(feed)
        feed.startInView_displayNumber_.assert_not_called()
        configure(LAYOUT)
        feed = start()
        feed.state.return_value = "ready"
        layout.side_effect = [LAYOUT,None]
        c.poll_(c.timer)
        stopped(feed)
        feed.startInView_displayNumber_.assert_not_called()
        layout.side_effect = None
        feed = start()
        feed.state.return_value = "ready"
        feed.startInView_displayNumber_.return_value = False
        c.poll_(c.timer)
        stopped(feed)
        feed = live()
        panes(c,c.picture,c.tools)
        feed.startInView_displayNumber_.assert_called_once()
        feed.selectWindow.assert_called_once()
        click(c.tools["rows"])
        frames = c.framing.layers()
        feed.showFirstPane_frame_secondPane_frame_.assert_called_with(
            *(A.NSMakeRect(*r) for pair in frames for r in pair))
        render(c.view,out,"touchviewDoubleLive"+style)
        click(c.tools["rows"])
        click(c.tools["z2"])
        c.locate((.27,.43))
        feed.setPictureFrame_.assert_called_with(A.NSMakeRect(*c.camera.layer))
        render(c.view,out,"touchviewLive"+style)
        click(c.tools["stop"])
        stopped(feed)
        feed = live()
        feed.showFirstPane_frame_secondPane_frame_.return_value = False
        click(c.tools["columns"])
        stopped(feed)
        assert not c.area and c.note==mod.ENDED["changed"]
        feed = live()
        click(c.tools["rows"])
        feed.setFirstPaneHeld_.return_value = False
        click(c.tools["hold"])
        assert c.feed and not c.framing.held and "无法定格" in c.note
        feed.setFirstPaneHeld_.return_value = True
        click(c.tools["hold"])
        assert c.framing.held
        feed.setFirstPaneHeld_.return_value = False
        click(c.tools["columns"])
        stopped(feed)
        for reason in ("changed","ended","failed","timeout"):
            feed = live()
            feed.state.return_value = reason
            c.poll_(c.timer)
            stopped(feed)
        for new in (None,dict(LAYOUT,mirrored=True),dict(LAYOUT,pen_area={"view":(0,0,1,1)})):
            configure(LAYOUT)
            feed = live()
            layout.return_value = new
            c.tick()
            stopped(feed)
            assert not b["select"].isEnabled()
        for reason in ("pause","display","space","moved","hidden"):
            configure(LAYOUT)
            feed = live()
            click(c.tools["columns"])
            click(c.tools["hold"])
            assert c.framing.held
            if reason=="moved":
                output.frame.return_value = A.NSMakeRect(0,0,480,360)
                c.tick()
            elif reason=="hidden":
                control.isVisible.return_value = False
                c.tick()
                control.isVisible.return_value = True
            elif reason=="space":
                c.spaceChanged_(None)
            else:
                c.suspend(reason)
            stopped(feed)
            assert not c.framing.held and not c.area
        assert not mod.Feed._handle
    print("PASS TouchView",style,"· 3 layouts, picker cancel, late results, reserve blank output, stop, losses")


def exercise(mod,out,style):
    with patch.object(SDK,"dp_layout",return_value=None) as layout, \
            patch.object(mod.Feed,"create",side_effect=AssertionError("no picker")):
        c = mod.create()
        try:
            c.build()
            b = c.buttons
            assert not c.is_visible and not c.output.isVisible()
            assert not b["select"].isEnabled() and not b["lesson"].isEnabled()
            validate_buttons(b,c.view)
            render(c.view,out,"touchviewOffline"+style)
            c.supported = True
            layout.return_value = LAYOUT
            c.tick()
            assert b["select"].isEnabled() and b["lesson"].isEnabled()
            render(c.view,out,"touchview"+style)
            panes(c,c.canvas,b,out,style)
            click(b["mark"])
            v = c.canvas
            v.mouseDown_(event(v,58,28))
            v.mouseDragged_(event(v,312,145))
            assert c.selection and c.mark
            render(c.view,out,"touchviewSelection"+style)
            v.mouseUp_(event(v,312,145))
            assert c.camera.zoom>1 and not c.mark
            render(c.view,out,"touchviewDetail"+style)
            v.magnifyWithEvent_(event(v,232,123))
            assert c.camera.zoom>2
            v.scrollWheel_(event(v,232,123))
            assert c.camera.zoom>3
            v.mouseDown_(event(v,300,177,2))
            assert c.camera.zoom==1
            c.nav.mouseDown_(event(c.nav,34,81))
            assert c.camera.zoom==2 and c.camera.center[0]<.5
            click(b["z4"])
            assert c.camera.zoom==4
            click(b["z0"])
            assert c.camera.zoom==1
            fake_output(c,mod,layout,out,style)
            assert not c.win.isVisible() and not c.output.isVisible()
        finally:
            c.close()
    print("PASS TouchView",style,"· single, two directions, independent pan, hold A and stale gestures")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    app = A.NSApplication.sharedApplication()
    with tempfile.TemporaryDirectory() as root:
        m = plugin("touchview",root)
        for name,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            exercise(m,args.out,name)


if __name__=="__main__":
    main()
