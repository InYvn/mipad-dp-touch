#!/usr/bin/env python3
"""Native light-table editor, entirely hidden. Simulates digitizer navigation."""
import argparse
import math
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,click,render,validate_buttons,plugin
from selftest_touchtrace import ink_layout
from preview_trace_ui import check_form


def event(m,view,p):
    pt = m.Studio.screen(m.Studio.frame(view),p)
    e = Mock()
    e.locationInWindow.return_value = view.convertPoint_toView_(A.NSMakePoint(*pt),None)
    return e


def controls(m,c,out,tag):
    c.build()
    v,b,cards = c.paper,c.buttons,c.guide_buttons
    g = m.Guides
    def shot(label):
        assert c.draft and c.win.contentView()==c.studio
        assert c.studio.bounds().size==(m.Studio.W,m.Studio.H)
        assert c.paper.window()==c.win
        validate_buttons(cards,c.studio)
        assert all(x.isHidden() or not A.NSIntersectsRect(x.frame(),c.paper.frame()) for x in cards.values())
        render(c.studio,out,label+tag)
    def drag(p,q):
        v.mouseDown_(event(m,v,p))
        v.mouseDragged_(event(m,v,q))
        v.mouseUp_(event(m,v,q))
    def key(code,flags=0):
        e = Mock()
        e.keyCode.return_value = code
        e.modifierFlags.return_value = flags
        v.keyDown_(e)
    def edit(name):
        assert not cards[name].isHidden()
        click(cards[name])
    check_form(c)
    click(b["street"])
    assert c.image is m.Street.STORE
    render(c.view,out,"street"+tag)
    click(b["guides"])
    assert c.draft.now.mode==g.TWO
    shot("initial")
    edit("study")
    assert c.draft.overview
    expected = c.draft.now
    shot("extended")
    assert math.isclose(expected.left,m.Street.LEFT/900)
    drag((expected.left,expected.height),(-.31,.56))
    assert math.isclose(c.draft.now.left,-.31,abs_tol=.00001)
    edit("undo")
    assert c.draft.now==expected
    edit("redo")
    edit("wide")
    drag((0,.56),(.05,.58))
    assert c.draft.overview
    edit("reset")
    def segment(vp,end,y):
        return tuple((a/900,z/600) for a,z in (m.Street.at(vp,end,y),m.Street.at(vp,m.Street.POST,y)))
    for vp,end in ((m.Street.LEFT,108),(m.Street.RIGHT,788)):
        edit("trace")
        assert c.draft.sample==[]
        drag(*segment(vp,end,m.Street.ROOF))
        assert len(c.draft.sample)==1
        shot("trace"+("L" if end==108 else "R"))
        drag(*segment(vp,end,m.Street.BASE))
        assert c.draft.sample is None
    assert math.isclose(c.draft.now.left,expected.left,abs_tol=.00001)
    assert math.isclose(c.draft.now.right,expected.right,abs_tol=.00001)
    assert math.isclose(c.draft.now.height,expected.height,abs_tol=.00001)
    edit("trace")
    drag((.1,.2),(.7,.2))
    drag((.1,.5),(.7,.5))
    assert c.draft.note and c.draft.sample==[]
    key(53)
    assert c.draft and c.draft.sample is None
    drag((.5,.28),(.433,.201))
    assert math.isclose(c.draft.now.pin[0],.433,abs_tol=.00001)
    before = c.draft.now
    key(124,A.NSEventModifierFlagShift)
    assert math.isclose(c.draft.now.pin[0],before.pin[0]+10/c.surface.size[0])
    v.mouseDown_(event(m,v,c.draft.now.pin))
    v.mouseDragged_(event(m,v,(.22,.65)))
    key(53)
    assert c.draft.now.pin[0]>.43 and c.guide.mode==0
    shot("aligned")
    edit("apply")
    assert c.guide.mode==g.TWO and not c.draft and not c.live
    assert c.win.contentView()==c.view and c.view.bounds().size==(m.V.W,m.V.H)
    render(c.view,out,"committed"+tag)
    click(b["undo"])
    assert not c.guide.mode
    click(b["guides"])
    for i in (0,1,2,3,4):
        edit("mode"+str(i))
        if i:
            for spacing in g.SPACING:
                edit("step"+str(spacing))
            edit("step8")
        if i==3:
            edit("alone")
        shot("guide"+str(i))
    edit("apply")
    assert c.guide.mode==g.SQUARE and c.guide.alone and not b["rotate"].isEnabled()
    assert not c.sliders[1].isEnabled() and c.sliders[0].isEnabled()
    value = c.pose
    c.wheel((433,281),12.,False)
    c.nudge((10,10))
    assert c.pose==value
    click(b["small"])
    assert c.compact and not c.draft
    click(b["expand"])
    click(b["guides"])
    edit("mode0")
    edit("cancel")
    assert c.guide.alone and c.guide.mode==g.SQUARE
    click(b["guides"])
    key(53)
    assert c.win.contentView()==c.view
    click(b["demo"])
    assert c.guide==g.Guide() and c.image==m.I.DEMO and c.sliders[1].isEnabled()
    render(c.view,out,"traceHome"+tag)
    print("PASS",tag,"· street drawing, line extension, guides, dragging, reset, undo, crop")


def live(m,c,out,tag):
    a,_ = ink_layout(0,90,100,(104,85,900,600))
    b,_ = ink_layout(0,90,100,(104,85,900,600),4,(.32,.54))
    c.set_layout(a)
    click(c.buttons["street"])
    # Live status simulated. Do not order the actual overlay or main panel.
    with patch.object(m,"_at",return_value=True),patch.object(SDK,"dp_layout",return_value=a):
        fake = Mock()
        fake.isVisible.return_value = True
        fake.ignoresMouseEvents.return_value = True
        c.live = True
        with patch.object(c,"overlay",fake):
            click(c.buttons["guides"])
            click(c.guide_buttons["study"])
            assert c.draft and c.guide.mode==0
            click(c.guide_buttons["apply"])
            assert not c.draft and not c.live and c.guide.mode==0
            # A disappeared controller cannot publish draft settings.
            c.set_layout(a)
            click(c.buttons["street"])
            c.live = True
            click(c.buttons["guides"])
            click(c.guide_buttons["study"])
            shell = Mock(wraps=c.win)
            shell.isVisible.return_value = True
            with patch.object(c,"win",shell):
                click(c.guide_buttons["apply"])
                assert c.live and c.guide.mode==m.Guides.TWO
                original = c.guide
                click(c.buttons["guides"])
                click(c.guide_buttons["mode3"])
                c.set_layout(b)
                assert c.live and c.guide==original and c.surface.level==4
                assert c.draft and c.draft.now.mode==m.Guides.ISO
                render(c.studio,out,"crop"+tag)
                click(c.guide_buttons["cancel"])
                click(c.buttons["undo"])
                assert c.surface.level==4 and not c.guide.mode
                click(c.buttons["guides"])
                click(c.guide_buttons["hide"])
                assert not c.live and c.draft
                c.set_layout(None)
                assert not c.draft and not c.live and not c.guide.mode
                fake.orderFrontRegardless.assert_not_called()
    click(c.buttons["guides"])
    edit = c.guide_buttons["apply"]
    c.hide()
    c.guideAction_(edit)
    assert not c.live and not c.draft and c.image==m.I.DEMO
    assert c.overlay.ignoresMouseEvents() and not c.overlay.isVisible() and not c.win.isVisible()
    print("PASS",tag,"· simulated ordering, draft isolation, 4×, loss of focus, unplug, hidden stale event")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as root,patch.object(SDK,"dp_layout",return_value=None):
        mod = plugin("touchtrace",root)
        for tag,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            c = mod.create()
            try:
                controls(mod,c,args.out,tag)
                live(mod,c,args.out,tag)
            finally:
                c.close()
