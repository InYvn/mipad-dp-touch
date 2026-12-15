"""TouchProof in off-screen AppKit views. No real display ordering or file choosers."""
import argparse
import math
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,render,validate_buttons,plugin
from preview_view_ui import event


def sim(view,vp,x,y,clicks=1):
    a,b,w,h = vp
    return event(view,a+w*x,b+h*y,clicks)


def hidden(c,m,out,tag):
    v = c.view
    b = v.controls
    assert not c.win.isVisible() and not c.live and not b["start"].isEnabled()
    assert not any(w.isVisible() for w,_ in c.surfaces)
    validate_buttons(b,v)
    render(v,out,"touchproof"+tag)
    s = c.session
    vp = m.art.panels(s,v.role,v.bounds().size)[0][-1]
    p = sim(v,vp,.24,.8)
    v.mouseDown_(p)
    v.mouseUp_(p)
    assert math.dist(s.marker,(.24,.8))<1e-6
    render(v,out,"marker"+tag)
    v.mouseDown_(sim(v,vp,.24,.8,2))
    assert s.camera.zoom>1
    v.magnifyWithEvent_(p)
    start = s.camera
    v.mouseDown_(p)
    v.mouseDragged_(sim(v,vp,.12,.88))
    v.mouseUp_(sim(v,vp,.12,.88))
    assert start.zoom>1.5 and start!=s.camera and not c.gesture
    click(b["home"])
    assert s.camera==m.P.Camera() and not s.marker
    click(b["wipe"])
    assert s.mode==m.P.WIPE
    vp = m.art.panels(s,v.role,v.bounds().size)[0][-1]
    v.mouseDown_(sim(v,vp,.5,.5))
    v.mouseDragged_(sim(v,vp,.68,.47))
    v.mouseUp_(sim(v,vp,.68,.41))
    assert math.isclose(s.line,.68,abs_tol=.00001)
    render(v,out,"wipe"+tag)
    click(b["diff"])
    assert s.found and s.found.total==3,s.found
    validate_buttons(b,v)
    render(v,out,"differences"+tag)
    for expected in (0,1,2,0):
        click(b["after"])
        assert s.selected==expected and s.camera.zoom>=2
        if expected==1:
            render(v,out,"focused"+tag)
    click(b["before"])
    assert s.selected==2
    for _ in range(3):
        click(b["sense"])
        assert s.selected is None and s.mode==m.P.DIFF
    assert s.sensitivity==1
    click(b["next"])
    assert s.found.total==2
    click(b["next"])
    assert s.found.total==0
    assert not b["after"].isEnabled() and not b["next"].isEnabled()
    click(b["prev"])
    with patch.object(m.choose,"pages",return_value=s.order.paired(0,1)):
        click(b["align"])
    assert s.order.pages==(0,1)
    click(b["prev"])
    assert s.order.pages==(None,0) and s.mode==m.P.PAIR
    render(v,out,"unpaired"+tag)
    click(b["same"])
    assert s.order.pages==(0,0)
    assert s.mode==m.P.DIFF and s.found.total==3
    click(b["pair"])
    s.found = None
    with patch.object(m.D,"analyze",side_effect=ValueError("fixture")):
        click(b["diff"])
        assert s.mode==m.P.PAIR and "无法" in c.note
    click(b["diff"])
    assert not c.note and s.mode==m.P.DIFF
    click(b["filter"])
    prior = c.timer
    assert prior and not b["next"].isEnabled()
    c.scanFrame_(prior)
    assert c.index and not c.index.complete
    click(b["filter"])
    assert not c.timer and not c.index and not prior.isValid()
    click(b["filter"])
    c.scanFrame_(prior)
    assert c.index.position==c.index.lo
    for _ in range(3):
        c.scanFrame_(c.timer)
    assert not c.timer and c.index.hits==[0,1]
    click(b["next"])
    assert s.order.pages==(1,1) and not b["next"].isEnabled()
    render(v,out,"filter"+tag)
    click(b["sense"])
    assert c.index is None and b["next"].isEnabled()
    click(b["practice"])
    for width,height in ((706,450),(719,973),(1418,513),(m.V.W,m.V.H)):
        c.win.setContentSize_((width,height))
        c.refresh()
        assert v.bounds().size==(width,height)
        for mode in m.P.MODES:
            click(b[mode])
            validate_buttons(b,v)
            render(v,out,f"{mode}{width}{tag}")
    click(b["clear"])
    assert not any(c.session.docs) and not b["wipe"].isEnabled()
    render(v,out,"empty"+tag)
    click(b["practice"])
    print("PASS TouchProof",tag,"· 3 / 2 / 0 practice edits, paired and missing pages, swipe and zoom")


def dual(c,m,out,tag):
    solo = Mock()
    solo.isVisible.return_value = True
    solo.frame.return_value = c.win.frame()
    buttons = c.view.controls

    def shell(screen,view):
        w = Mock()
        w.isVisible.return_value = True
        w.frame.return_value = A.NSMakeRect(*screen["visible"])
        w.screen.return_value.frame.return_value = A.NSMakeRect(*screen["frame"])
        w.screen.return_value.visibleFrame.return_value = w.frame.return_value
        w.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":screen["id"]}
        w.setFrame_display_.side_effect = lambda rect,opt: view.window().setContentSize_(rect.size)
        return w,view

    def reserved(layout):
        return tuple(shell(d,v) for d,(_,v) in zip(layout["screens"],c.surfaces))

    with (patch.object(c,"win",solo),patch.object(SDK,"dp_layout") as layout,
          patch.object(m.C,"alert") as confirm,patch.object(A,"NSApp",Mock())):
        for dims in ((1270,780),(756,1068),(670,450)):
            w,h = dims
            b = dict(LAYOUT["screens"][1],visible=(-w,0,w,h),frame=(-w,0,w,h),
                     rotation=90 if h>w else 0)
            layout.return_value = dict(LAYOUT,screens=[LAYOUT["screens"][0],b])
            panes = reserved(layout.return_value)
            (first,a),(second,t) = panes
            with patch.object(c,"surfaces",panes):
                c.tick()
                assert c.targets and buttons["start"].isEnabled()
                confirm.return_value = 0
                click(buttons["start"])
                assert not c.live and not first.orderFrontRegardless.called
                confirm.return_value = 1
                click(buttons["start"])
                assert c.live and c.valid_dual()
                assert first.setAlphaValue_.call_args_list[0].args==(0.,)
                assert first.setAlphaValue_.call_args.args==(1.,)
                assert second.setAlphaValue_.call_args.args==(1.,)
                assert c.presenting(t) and c.presenting(a) and not c.presenting(c.view)
                click(t.controls["next"])
                assert c.session.order.pages==(1,1)
                click(a.controls["prev"])
                click(t.controls["filter"])
                assert c.timer and not t.controls["next"].isEnabled() and not a.controls["next"].isEnabled()
                for _ in range(3):
                    c.scanFrame_(c.timer)
                assert c.index.hits==[0,1] and not c.timer
                click(a.controls["filter"])
                click(t.controls["diff"])
                click(a.controls["after"])
                assert c.session.selected==0 and t.controls["diff"].active
                for v in (a,t):
                    validate_buttons(v.controls,v)
                    render(v,out,f"dual{v.role}-{w}-{tag}")
                click(t.controls["home"])
                click(a.controls["wipe"])
                assert c.session.mode==m.P.WIPE
                vp = m.art.panels(c.session,t.role,t.bounds().size)[0][-1]
                t.mouseDown_(sim(t,vp,.5,.44))
                t.mouseDragged_(sim(t,vp,.23,.8))
                t.mouseUp_(sim(t,vp,.23,.9))
                assert math.isclose(c.session.line,.23,abs_tol=.00001)
                click(t.controls["pair"])
                click(t.controls["end"])
                assert not c.live and c.session and c.win.makeKeyAndOrderFront_.called
                for win in (first,second):
                    assert win.setAlphaValue_.call_args.args==(0.,)
                    assert win.orderOut_.called
                # Stale buttons from either hidden display must not change pages.
                click(t.controls["next"])
                assert c.session.order.pages==(0,0)
        for cause in ("before","during","unplug","screen","frame","space","pause","sleep","focus","modal"):
            layout.return_value = LAYOUT
            panes = reserved(LAYOUT)
            (first,a),(second,t) = panes
            with patch.object(c,"surfaces",panes):
                confirm.side_effect = None
                confirm.return_value = 1
                c.show()
                if cause=="before":
                    def late(*args):
                        layout.return_value = None
                        return 1
                    confirm.side_effect = late
                if cause=="during":
                    second.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":11}
                click(buttons["start"])
                if cause in ("before","during"):
                    assert not c.live
                    assert all(v.args!=(1.,) for w,_ in panes for v in w.setAlphaValue_.call_args_list)
                    if cause=="before":
                        assert not first.orderFrontRegardless.called
                        c.hide()
                    continue
                assert c.live
                if cause=="unplug":
                    click(t.controls["filter"])
                    prior = c.timer
                    layout.return_value = None
                    c.scanFrame_(prior)
                    assert not prior.isValid() and not c.index
                elif cause=="screen":
                    first.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":33}
                    c.tick()
                elif cause=="frame":
                    second.frame.return_value = A.NSMakeRect(0,0,1500,716)
                    c.windowDidMove_(None)
                elif cause=="pause":
                    c.suspend("pause")
                elif cause=="modal":
                    def abandon(order):
                        c.hide()
                        return order.paired(0,2)
                    with patch.object(m.choose,"pages",side_effect=abandon):
                        click(t.controls["align"])
                else:
                    c.privacyChanged_(None)
                assert not c.live and not c.session and not c.gesture and not c.observing
                assert not c.presenting(a) and not c.presenting(t)
                for w,_ in panes:
                    assert w.setAlphaValue_.call_args.args==(0.,) and w.orderOut_.called
    print("PASS TouchProof",tag,"· 3 simulated dual layouts, cancellation, hot unplug, stale controls and closure")


def documents(c,m,root,tag):
    from selftest_touchstage import fixture
    from selftest_touchtrace import fixture as image
    path = Path(root)/"test.pdf"
    path.write_bytes(fixture())
    other = Path(root)/"test.png"
    other.write_bytes(image())
    b = c.view.controls
    with patch.object(m.choose,"file") as panel:
        panel.return_value = str(path)
        click(b["open0"])
        assert c.session.docs[0].kind=="pdf" and c.session.docs[1] is None
        assert not b["diff"].isEnabled() and not c.choosing
        click(b["open1"])
        click(b["filter"])
        for _ in range(4):
            c.scanFrame_(c.timer)
        assert not c.timer and not c.index and "未标出" in c.note
        click(b["filter"])
        with patch.object(m.D,"_mask",side_effect=ValueError("fake")):
            c.scanFrame_(c.timer)
        assert not c.timer and not c.index and "未能完成" in c.note
        panel.return_value = str(other)
        click(b["open1"])
        assert c.session.mismatch and b["diff"].isEnabled()
        click(b["diff"])
        assert c.session.found.total
        render(c.view,None,"ignored")
        old = c.session
        panel.return_value = None
        click(b["open0"])
        assert c.session==old
        panel.return_value = str(path)+".missing"
        click(b["open0"])
        assert c.session==old and "无法读取" in c.note
        click(b["clear"])
        assert not c.session.found and not any(c.session.docs)
        click(b["practice"])
        assert all(d.kind=="demo" for d in c.session.docs)
    print("PASS TouchProof",tag,"· PDF, PNG, differing aspects, no implicit replacement after cancel or failure")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    out = parser.parse_args().out
    app = A.NSApplication.sharedApplication()
    with tempfile.TemporaryDirectory() as root,patch.object(SDK,"dp_layout",return_value=None):
        m = plugin("touchproof",root)
        for tag,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            c = m.create()
            try:
                c.build()
                hidden(c,m,out,tag)
                documents(c,m,root,tag)
                dual(c,m,out,tag)
            finally:
                c.close()


if __name__=="__main__":
    main()
