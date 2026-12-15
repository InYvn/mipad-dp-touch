#!/usr/bin/env python3
"""Exercise the real observer and hidden presentation windows with synthetic input only."""
import argparse
from pathlib import Path
from unittest.mock import patch,Mock
import tempfile

from preview_extensions_ui import A,SDK,plugin,render,validate_buttons,click
import selftest_paper as tests
from selftest_paper import S,P
import dptouch_pro_pen as PP
import Quartz as Q

LAYOUT = dict(tests.LAYOUT,screens=[dict(s,name="Pad" if s["id"]==22 else "Mac")
                                    for s in tests.LAYOUT["screens"]])


def run(root,out,style):
    case = tests.Integration()
    case.setUp()
    try:
        exercise(case,root,out,style)
    finally:
        case.doCleanups()


def exercise(case,root,out,style):
    m = plugin("touchstage",root)
    ctl = m.create()
    host,_ = case.host()
    host._plug_ctls["touchstage"] = ctl
    engine = host.engine
    def panel(owner,screen):
        return (-1510.,102.,*owner.stage.bounds().size)
    def size(w,h):
        ctl.win.setContentSize_(A.NSMakeSize(w,h))
        ctl.arrange()
        ctl.refresh()
        validate_buttons({**ctl.controls,**ctl.bar.buttons},ctl.view)
    def view(name):
        render(ctl.view,out,"hands"+name+style)
    def audience():
        rep = render(ctl.audience,None,"output")
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    def arm():
        click(b["hands"])
        g = ctl.hands.guide
        assert g.ready and not ctl.hands.active,(g.reason,g.ready)
        assert not engine._input_check
        click(g.buttons["enable"])
        assert ctl.hands.active and ctl.hands.guide is None
        assert engine._input_check
        ctl.pollHands_(ctl.hands.timer)
    def pen(x,y,value=None):
        e = Mock()
        w,h = ctl.stage.bounds().size
        e.locationInWindow.return_value = ctl.stage.convertPoint_toView_(A.NSMakePoint(w*x,h*y),None)
        e.type.return_value = Q.kCGEventLeftMouseDown
        e.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint if value is not None else 0
        e.deviceID.return_value = PP.DEVICE_ID
        e.pressure.return_value = value
        return e
    def draw(pro):
        ctl.input("begin",pen(.5,.48,.54 if pro else None))
        ctl.input("move",pen(.59,.52,.91 if pro else None))
        if pro:
            ctl.input("begin",pen(.13,.71))     # interleaved ordinary mouse
            ctl.input("end",pen(.15,.75))
            assert ctl.deck.board.tool
        ctl.input("end",pen(.6,.53,0 if pro else None))
    def pump():
        assert ctl.hands.active
        ctl.pollHands_(ctl.hands.timer)
    def motion(path,expected,shot=None):
        for n in range(3):
            clock.return_value += .158
            pump()
        pts = panel(ctl,None)
        w,h = pts[2:]
        pane = P.Pane(pts,ctl.stage.paper(),ctl.focus.level,())
        def scaled(pair):
            return [(w*u,h*v) for u,v in pair]
        first,last = map(scaled,path)
        page = ctl.deck.index
        for i in range(11):
            clock.return_value += .022
            for n,x,y in tests.sensor(tests.blend(first,last,i),pane):
                for axis,v in enumerate((x,y)):
                    engine.feed(1,48+axis,round(v*32767),0,32767,rid=1,
                                cookie=n*100+3+axis,device=99)
                if not i:
                    engine.feed(13,66,1,0,1,rid=1,cookie=n*100+1,device=99)
            pump()
            assert ctl.deck.index==page
        assert expected in ctl.hands.hint,(expected,ctl.hands.hint,ctl.stage.paper())
        if shot:
            view(shot)
        for n in (0,1):
            engine.feed(13,66,0,0,1,rid=1,cookie=n*100+1,device=99)
        pump()
        assert not ctl.hands.hint
    swipe = (((.60,.42),(.67,.595)),((.36,.425),(.43,.6)))
    zoom = (((.39,.48),(.53,.47)),((.29,.46),(.65,.47)))
    pan = (((.44,.37),(.56,.51)),((.58,.48),(.70,.62)))
    with patch.object(SDK,"dp_layout",return_value=LAYOUT) as layout, \
            patch.object(S.Screens,"current",return_value=LAYOUT), \
            patch.object(SDK._PLUG,"host",return_value=host), \
            patch.object(m.C,"alert",return_value=2) as alert, \
            patch.object(m.MDPTouchStage,"located",return_value=True), \
            patch.object(S.time,"monotonic",return_value=40.) as clock, \
            patch.object(S,"foreground",side_effect=panel) as front:
        try:
            ctl.build()
            ctl.tick()
            b = {**ctl.bar.buttons,**ctl.controls}
            ctl.screen.setFrame_display_(A.NSMakeRect(0,0,800,450),False)
            size(1080,710)
            ctl.live = LAYOUT
            ctl.refresh()
            original = audience()
            click(b["hands"])
            g = ctl.hands.guide
            for w,h in ((650,490),(734,1090),(790,504),(829,689),(830,490),(1210,810),(1080,687)):
                size(w,h)
                validate_buttons(g.buttons,g)
                for k in ("drag","zoom","turn"):
                    click(g.buttons[k])
                    assert g.key==k and g.ready
                    g.slider.setDoubleValue_(.45)
                    ctl.guideHands_(g.slider)
                    render(g,None,"")
            view("Guide")
            assert not engine._input_check and audience()==original
            click(b["next"])
            assert not ctl.deck.index
            stale = g.buttons["enable"]
            ctl.key(53,False)
            ctl.guideHands_(stale)
            assert not engine._input_check and not ctl.hands.guide
            front.side_effect = lambda *_:None
            click(b["hands"])
            assert not ctl.hands.guide.ready
            assert not ctl.hands.guide.buttons["enable"].isEnabled()
            size(650,490)
            click(ctl.hands.guide.buttons["zoom"])
            view("Offline")
            click(ctl.hands.guide.buttons["exit"])
            front.side_effect = panel
            size(1080,710)
            arm()
            click(b["pen"])
            draw(False)
            assert not ctl.deck.board.strokes and audience()==original
            draw(True)
            assert len(ctl.deck.board.strokes)==1
            painted = audience()
            assert painted!=original
            motion(zoom,"放大","Zoom")
            assert ctl.focus.level==2 and audience()==painted
            pos = ctl.stage.paper()
            motion(pan,"移动","Pan")
            assert pos!=ctl.stage.paper() and audience()==painted
            motion(zoom[::-1],"整页")
            assert not ctl.focus.active
            motion(swipe,"下一页","Turn")
            assert ctl.deck.index==1 and audience()!=painted
            click(b["hold"])
            held = audience()
            motion(swipe[::-1],"上一页")
            assert ctl.deck.index==0 and audience()==held
            click(b["blank"])
            blank = audience()
            assert blank!=held
            motion(swipe,"下一页")
            assert ctl.deck.index==1 and audience()==blank
            click(b["blank"])
            click(b["hold"])
            click(b["notes"])
            assert ctl.deck.personal
            before = audience()
            draw(True)
            assert ctl.deck.board.strokes and audience()==before
            motion(zoom,"放大")
            assert ctl.focus.level==2 and audience()==before
            motion(zoom[::-1],"整页")
            click(b["notes"])
            click(b["board"])
            assert ctl.can_append()
            motion(swipe,"最后一页")
            assert len(ctl.deck)==1
            click(b["next"])
            assert len(ctl.deck)==2
            motion(swipe[::-1],"上一页")
            assert ctl.deck.index==0
            click(b["steps"])
            assert not ctl.hands.active and not engine._input_check
            assert not b["hands"].isEnabled()
            click(b["steps"])
            arm()
            timer = ctl.hands.timer
            ctl.windowDidResignKey_(None)
            assert not ctl.hands.active and not engine._input_check
            ctl.pollHands_(timer)
            arm()
            ctl.windowDidMove_(None)
            assert not ctl.hands.active and not engine._input_check
            arm()
            click(b["hands"])
            assert not ctl.hands.active and not engine._input_check
            draw(False)
            assert len(ctl.deck.board.strokes)==1
            arm()
            front.side_effect = lambda *_:None
            pump()
            assert not ctl.hands.active and not engine._input_check
            front.side_effect = panel
            arm()
            layout.return_value = None
            ctl.tick()
            assert not ctl.hands.active and not engine._input_check and not ctl.live
            assert not case.events and not alert.called
        finally:
            ctl.close()
    print("PASS",style,"· pen isolation, page and zoom gestures, held/black/private pixels and focus loss")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    out = parser.parse_args().out
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as root:
        for style,appearance in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(appearance))
            run(root,out,style)
