#!/usr/bin/env python3
"""Exercise the packaged content matcher using original PDFs and hidden views."""
import argparse
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,render,validate_buttons,plugin
from preview_test_support import ROOT
from make_proof_pair import demo,EXPECTED


def dual(c,m,out,tag):
    solo = Mock()
    solo.isVisible.return_value = True
    def shell(d,v):
        item = Mock()
        item.isVisible.return_value = True
        item.frame.return_value = A.NSMakeRect(*d["visible"])
        item.screen.return_value.frame.return_value = A.NSMakeRect(*d["frame"])
        item.screen.return_value.visibleFrame.return_value = item.frame.return_value
        item.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":d["id"]}
        item.setFrame_display_.side_effect = lambda rect,opt:v.window().setContentSize_(rect.size)
        return item,v
    panes = tuple(shell(d,v) for d,(_,v) in zip(LAYOUT["screens"],c.surfaces))
    with (patch.object(c,"win",solo),patch.object(SDK,"dp_layout",return_value=LAYOUT),
          patch.object(m.C,"alert",return_value=1),patch.object(A,"NSApp",Mock()),
          patch.object(c,"surfaces",panes)):
        c.tick()
        assert not c.session.order.complete
        click(c.view.controls["start"])
        assert c.live
        for i,(_,v) in enumerate(panes):
            assert "match" not in v.controls
            validate_buttons(v.controls,v)
            render(v,out,"missing"+str(i)+tag)
        click(panes[1][1].controls["next"])
        assert c.session.order.pages==(1,2)
        click(panes[0][1].controls["diff"])
        assert c.session.found.total>0
        click(panes[1][1].controls["next"])
        assert c.session.order.pages==(2,None)
        assert c.session.mode==m.P.PAIR and not c.session.found
        click(panes[0][1].controls["next"])
        assert c.session.order.pages==(3,3) and c.session.mode==m.P.DIFF
        assert c.session.found.total==0
        click(panes[1][1].controls["end"])
        assert not c.live and c.session.order.rows==EXPECTED
    c.tick()


def exercise(c,m,out,tag):
    c.build()
    c.session = demo(m,ROOT/"assets/plugin-previews")
    c.refresh()
    v,b = c.view,c.view.controls
    def tap(name):
        assert not b[name].isHidden(),name
        click(b[name])
    def shot(name):
        validate_buttons(b,v)
        render(v,out,name+tag)
    def scan():
        tap("match")
        assert not c.live and not b["m_cancel"].isHidden() and b["m_apply"].isHidden()
        for _ in range(30):
            if not c.align_timer:
                break
            c.alignFrame_(c.align_timer)
        assert c.alignment.ready and c.align_timer is None
        assert not b["m_apply"].isHidden()
        return c.alignment
    original = c.session.order
    shot("before")
    tap("match")
    previous = c.align_timer
    c.alignFrame_(previous)
    prior = c.alignment
    shot("working")
    c.escape()
    assert c.session.order==original and prior.cancelled and not previous.isValid() and not c.align_timer
    with patch.object(m.Align.M,"fingerprint",side_effect=RuntimeError()):
        tap("match")
        c.alignFrame_(previous)
        assert c.alignment.position==0
        c.alignFrame_(c.align_timer)
        assert c.note and not c.alignment and not c.align_timer
    job = scan()
    assert job.rows==EXPECTED and job.summary==(5,1,2,0)
    shot("insert")
    tap("m_gap")
    assert job.selected==3
    shot("delete")
    tap("m_prev")
    assert job.selected==2
    shot("alignment")
    tap("m_split")
    assert job.summary[:3]==(4,2,3)
    shot("split")
    with patch.object(m.choose,"pages",return_value=original.paired(1,2)) as pick:
        tap("m_link")
        assert pick.call_args.kwargs["editing"] is True
    assert job.rows==EXPECTED and job.manual
    tap("m_undo")
    assert len(job.rows)==9
    tap("m_redo")
    assert job.rows==EXPECTED
    tap("m_reset")
    assert not job.manual
    tap("m_row5")
    assert job.selected==5
    for w,h in ((706,450),(719,974),(1480,540),(m.V.W,m.V.H)):
        c.win.setContentSize_((w,h))
        c.refresh()
        shot("rows"+str(w))
    v.scrollWheel_(SimpleNamespace(scrollingDeltaY=lambda:1,hasPreciseScrollingDeltas=lambda:False))
    assert job.selected==4
    for _ in range(33):
        v.scrollWheel_(SimpleNamespace(scrollingDeltaY=lambda:-1,hasPreciseScrollingDeltas=lambda:True))
    assert job.selected==4
    v.scrollWheel_(SimpleNamespace(scrollingDeltaY=lambda:-1,hasPreciseScrollingDeltas=lambda:True))
    assert job.selected==5
    for code,position in ((115,0),(125,1),(119,7),(123,6),(116,0),(121,7)):
        c.win.keyDown_(SimpleNamespace(keyCode=lambda:code,modifierFlags=lambda:0))
        assert job.selected==position
    tap("m_row1")
    assert c.session.order==original
    tap("m_apply")
    assert c.session.order.rows==EXPECTED and job.cancelled and c.session.order.cursor==1
    assert c.session.order.pages==(None,1) and not b["diff"].isEnabled()
    assert all(btn.isHidden() for k,btn in b.items() if k.startswith("m_"))
    shot("adopted")
    dual(c,m,out,tag)
    tap("filter")
    for _ in range(8):
        c.scanFrame_(c.timer)
    assert c.index.hits==[0,1,2,3,5,6] and c.index.missing==3
    active = c.index
    draft = scan()
    tap("m_row0")
    tap("m_split")
    tap("m_cancel")
    assert c.session.order.rows==EXPECTED and c.index is active and draft.cancelled
    tap("filter")
    tap("book")
    book = c.review.book
    for index in (4,2,1):
        book.insert(c.session.order.mapped(EXPECTED,index),(.1,.1,.4,.3))
    c.refresh()
    tap("rprev")
    assert c.session.order.pages==(1,2) and c.session.order.rows==EXPECTED
    tap("rnext")
    assert c.session.order.pages==(None,1) and c.session.order.rows==EXPECTED
    book.insert(original.paired(0,2),(.15,.14,.3,.4))
    m.Review._focus(c)
    assert not c.session.order.rows and c.session.order.pages==(0,2)
    tap("rback")
    assert c.session.order.rows==EXPECTED
    tap("same")
    assert not c.session.order.rows
    tap("match")
    waiting = c.align_timer
    c.privacyChanged_(None)
    c.alignFrame_(waiting)
    assert not waiting.isValid() and c.session is None and not c.align_timer and not c.alignment
    assert all(v.isHidden() and not v.info for k,v in b.items() if k.startswith("m_row"))
    assert not c.win.isVisible() and c.pending
    print("PASS",tag,"· content alignment, eight spreads, dual navigation, saved issues, cancellation")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as folder,patch.object(SDK,"dp_layout",return_value=None):
        mod = plugin("touchproof",folder)
        for tag,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            ctl = mod.create()
            try:
                exercise(ctl,mod,args.out,tag)
            finally:
                ctl.close()
