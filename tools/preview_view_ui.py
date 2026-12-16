"""Hidden AppKit surfaces only. The picker, stream and all ordering are fakes."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,render,validate_buttons,plugin
from preview_test_support import TABLET_PRIMARY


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
    if not c.feed:
        click(buttons["ink"])
        click(buttons["ellipse"])
        surface.mouseDown_(target(0,.048,.11))
        surface.mouseDragged_(target(0,.25,.41))
        surface.mouseUp_(target(0,.25,.41))
        click(buttons["marker"])
        surface.mouseDown_(target(0,.357,.65))
        surface.mouseDragged_(target(0,.54,.65))
        surface.mouseUp_(target(0,.54,.65))
        assert len(c.ink.board.strokes)==2
        if out:
            render(c.screen if c.screen else c.view,out,"touchviewHeldInk"+tag)
        click(buttons["done"])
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


def markup(c,surface,buttons,mod,out=None,tag=""):
    """The tablet receives its own local ink. The Mac's live diagram remains empty."""
    import Quartz as Q
    import dptouch_pro_pen as PP
    def shot(name):
        validate_buttons(c.buttons,c.view)
        if c.screen:
            validate_buttons(c.tools,c.screen)
        if out:
            render(c.screen or c.view,out,"touchviewInk"+name+tag)
    def at(u,v,pressure=None,second=False):
        panel = surface.panes()[int(second)]
        x,y,w,h = panel if second else c.ink.projection(panel)
        item = event(surface,x+w*u,y+h*v)
        if pressure is not None:
            item.type.return_value = Q.kCGEventLeftMouseDragged
            item.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint
            item.deviceID.return_value = PP.DEVICE_ID
            item.pressure.return_value = pressure
        return item
    def draw(key,a,b):
        click(buttons[key])
        surface.mouseDown_(at(*a))
        surface.mouseDragged_(at(*b))
        surface.mouseUp_(at(*b))
    def discarded(sheet):
        assert not sheet.source and not sheet.renderer and not sheet.tracking
        assert not sheet.board.strokes and not sheet.board.past and not sheet.board.future
    assert not c.area and not c.ink
    click(buttons["freeze"])
    assert c.frozen and c.editing and not c.mark
    sheet = c.ink
    original = c.camera
    shot("Blank")
    if c.feed:
        def private():
            rep = render(c.canvas.outline,None,"proxy")
            return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
        before = private()
        c.canvas.mouseDown_(event(c.canvas,214,122))
        c.canvas.mouseUp_(event(c.canvas,218,122))
        assert not sheet.board.strokes
    draw("ellipse",(.203,.13),(.339,.256))
    draw("arrow",(.41,.296),(.332,.204))
    click(buttons["marker"])
    surface.mouseDown_(at(.69,.2))
    surface.mouseDragged_(at(.879,.2))
    surface.mouseUp_(at(.879,.2))
    shot("Single")
    if c.feed:
        assert before==private()
    assert len(sheet.board.strokes)==3
    click(buttons["weight"])
    click(buttons["color"])
    click(buttons["pen"])
    if c.feed:
        frames = c.feed.setPictureFrame_.call_count
    surface.mouseDown_(at(.311,.7,.2))
    surface.tabletPoint_(at(.311,.7,.72))
    surface.mouseDragged_(at(.49,.78,.42))
    surface.mouseUp_(at(.49,.78,0.))
    stroke = sheet.board.strokes[-1]
    assert stroke.tool=="pen" and abs(stroke.points[0][2]-.72)<.001
    if c.feed:
        assert c.feed.setPictureFrame_.call_count==frames
    click(buttons["erase"])
    surface.mouseDown_(at(.311,.7))
    surface.mouseUp_(at(.311,.7))
    assert len(sheet.board.strokes)==3
    click(buttons["clear"])
    assert not sheet.board.strokes
    click(buttons["undo"])
    assert len(sheet.board.strokes)==3
    click(buttons["redo"])
    assert not sheet.board.strokes
    click(buttons["undo"])
    click(buttons["done"])
    assert c.frozen and not c.editing and len(sheet.board.strokes)==3
    surface.mouseDown_(at(.51,.37))
    surface.mouseDragged_(at(.61,.57))
    surface.mouseUp_(at(.61,.57))
    surface.scrollWheel_(at(.12,.7))
    c.locate((.9,.2))
    assert c.camera==original and len(sheet.board.strokes)==3
    shot("Read")
    click(buttons["ink"])
    assert c.editing and c.ink is sheet
    click(buttons["done"])
    click(buttons["freeze"])
    assert not c.frozen and c.ink is None
    discarded(sheet)
    click(buttons["rows"])
    click(buttons["hold"])
    click(buttons["ink"])
    assert c.area=="B 区" and c.editing and c.framing.held
    sheet = c.ink
    cameras = c.framing.cameras
    draw("box",(.15,.18),(.39,.55))
    click(buttons["pen"])
    surface.mouseDown_(at(.3,.5,.3))
    surface.mouseDragged_(at(.5,.02,.6,True))
    surface.mouseUp_(at(.52,.02,0.,True))
    assert not c.gesture and cameras==c.framing.cameras
    assert sheet.board.strokes[-1].points[-1][1]==0
    click(buttons["undo"])
    shot("Pair")
    surface.mouseDown_(at(.5,.55,second=True))
    surface.mouseDragged_(at(.48,.71,second=True))
    surface.mouseUp_(at(.47,.77,second=True))
    assert len(sheet.board.strokes)==1 and c.framing.cameras[0]==cameras[0]
    if c.camera==cameras[1]:
        surface.scrollWheel_(at(.5,.64,second=True))
    assert c.camera!=cameras[1] and sheet.camera is c.framing.cameras[0]
    click(buttons["done"])
    assert c.ink and not c.editing
    shot("PairDone")
    click(buttons["rows"])
    assert not c.ink and not c.framing.axis
    discarded(sheet)
    click(buttons["rows"])
    assert c.framing.active==1
    x,y,w,h = surface.panes()[0]
    surface.mouseDown_(event(surface,x+w/2,y+h/2))
    surface.mouseUp_(event(surface,x+w/2,y+h/2))
    assert c.framing.active==0
    click(buttons["rows"])


def fake_output(c,mod,layout,out,style):
    # A real hidden view tree receives synthetic actions. Only the stand-in
    # objects below can receive orderFront, startInView, or a picker request.
    control,output = Mock(),Mock()
    control.isVisible.return_value = True
    output.isVisible.return_value = True
    output.ignoresMouseEvents.return_value = False
    output.setContentView_.side_effect = c.output.setContentView_
    output.setFrame_display_.side_effect = c.output.setFrame_display_
    def configure(info):
        screen = next(s for s in info["screens"] if s["id"]==info["tablet"])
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
            markup(c,c.picture,c.tools,mod,out,str(size[0])+style)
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
            feed.selectWindowForDisplay_controlDisplay_primaryDisplay_.assert_called_once_with(
                20,1,c.layout["primary"])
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
        markup(c,c.picture,c.tools,mod)
        assert feed.setPictureHeld_.call_count==2
        assert [x.args[0] for x in feed.setFirstPaneHeld_.call_args_list]==[True,False]
        feed.setFirstPaneHeld_.reset_mock()
        panes(c,c.picture,c.tools)
        feed.startInView_displayNumber_.assert_called_once()
        feed.selectWindowForDisplay_controlDisplay_primaryDisplay_.assert_called_once_with(20,1,1)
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
        feed = live()
        feed.setPictureHeld_.return_value = False
        click(c.tools["freeze"])
        assert c.feed and not c.ink and not c.frozen and "无法定格" in c.note
        feed.setPictureHeld_.return_value = True
        click(c.tools["freeze"])
        assert c.ink and c.editing
        click(c.tools["done"])
        feed.setPictureHeld_.return_value = False
        click(c.tools["freeze"])
        stopped(feed)
        for cause in ("ended","layout","wrong-screen","mixed","stale-up","stop"):
            configure(LAYOUT)
            feed = live()
            picture = c.picture
            click(c.tools["freeze"])
            sheet = c.ink
            x,y,w,h = sheet.projection(picture.panes()[0])
            a = event(picture,x+w*.28,y+h*.43)
            z = event(picture,x+w*.75,y+h*.55)
            picture.mouseDown_(a)
            picture.mouseDragged_(z)
            picture.mouseUp_(z)
            picture.mouseDown_(a)
            assert len(sheet.board.strokes)==1 and sheet.tracking is picture
            if cause=="ended":
                feed.state.return_value = "ended"
                c.poll_(c.timer)
            elif cause=="layout":
                layout.return_value = None
                c.tick()
            elif cause=="wrong-screen":
                output.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":1}
                picture.mouseUp_(z)
            elif cause=="mixed":
                c.framing.update(c.camera.scale(3))
                picture.mouseDragged_(z)
            elif cause=="stale-up":
                layout.return_value = None
                picture.mouseUp_(z)
            else:
                click(c.tools["stop"])
            stopped(feed)
            assert not c.ink and not sheet.board.strokes and not sheet.board.past
            assert not sheet.renderer and not sheet.tracking and not sheet.board.points
            picture.mouseUp_(z)
            assert not c.ink
        configure(LAYOUT)
        for reason in ("changed","ended","failed","timeout"):
            feed = live()
            feed.state.return_value = reason
            c.poll_(c.timer)
            stopped(feed)
        for phase in ("choosing","live"):
            configure(TABLET_PRIMARY)
            feed = live() if phase=="live" else start()
            if phase=="live":
                output.setFrame_display_.assert_called_with(A.NSMakeRect(0,73,1704,1033),False)
            layout.return_value = LAYOUT
            c.tick()
            stopped(feed)
            if phase=="choosing":
                feed.startInView_displayNumber_.assert_not_called()
            assert b["select"].isEnabled()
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
            markup(c,c.canvas,b,mod,out,style)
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
    print("PASS TouchView",style,"· single / dual markup, pressure, A/B separation, 6 exits and stale input")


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
