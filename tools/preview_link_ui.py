#!/usr/bin/env python3
"""Off-screen connection report. No HID, clipboard or display operations."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from selftest_settings_studio import Host,D
from selftest_link import MAIN,PAD,ST,CFG,SECRET,sequence
from preview_extensions_ui import A,click,render,validate_buttons
import dptouch_link_ui as UI

L,V = UI.L,UI.V


def example(c,out,style):
    host = c.app
    b = c.buttons
    with patch.object(UI.DP,"input_displays",return_value=[MAIN]), patch.object(UI.time,"monotonic",return_value=5):
        click_start = Mock()
        real = c.win
        c.win = Mock(makeKeyAndOrderFront_=click_start)
        try:
            UI.open_panel(host,D.APP_VERSION)
            assert c.timeline and click_start.call_count==1 and c.observing
            UI.open_panel(host,D.APP_VERSION)
            assert c.timeline.start==5 and click_start.call_count==2
        finally:
            c.win = real
        c.timeline = L.Timeline(5,sequence(0))
    run = c.timeline
    for i in range(1,49):
        if 10<=i<=12:
            continue
        with patch.object(UI,"sample",return_value=sequence(i)):
            c.update([],{},5+i)
    validate_buttons(b,c.view)
    assert run.interruptions(1)==[16,32]
    render(c.view,out,"dp-link-"+style)
    click(b["compare"])
    validate_buttons(b,c.view)
    assert c.comparison.left.t==0 and c.comparison.gaps==1
    assert c.comparison.lost==(1,2,1)
    click(b["back"])
    click(b["prev"])
    assert run.selected.t==39
    click(b["prev"])
    assert run.selected.t==36
    click(b["next"])
    assert run.selected.t==39
    point = lambda t: SimpleNamespace(locationInWindow=lambda:c.view.convertPoint_toView_(
        A.NSMakePoint(V.position(run,t+.1),340),None))
    c.view.mouseDown_(point(11))
    assert not run.selected.frame and b["route"].isHidden()
    assert not b["compare"].isEnabled()
    c.view.mouseDragged_(point(17))
    c.view.mouseUp_(point(17))
    assert run.selected.t==17 and not b["route"].isHidden()
    render(c.view,out,"dp-link-scrub-"+style)
    click(b["compare"])
    assert c.comparison.left.t==17 and c.comparison.right.t==48
    assert c.comparison.gaps==0 and c.comparison.lost==(1,1,1)
    assert SECRET not in c.report_text and "未识别 → 系统原生" in c.report_text
    render(c.view,out,"dp-link-compare-"+style)
    with patch.object(UI,"copy_report",return_value=True) as copy:
        click(b["apply"])
        copy.assert_called_once_with(c.comparison.report())
    click(b["back"])
    assert run.selected.t==17 and not c.comparison
    click(b["route"])
    assert host.win.onNav_.call_args.args[0].key=="touch"
    host.win.show.assert_called_once_with()
    assert c.timeline is run
    click(b["keyboard"])
    assert host.win.onNav_.call_args.args[0].key=="keyboard"
    click(b["live"])
    assert run.cursor is None
    click(b["summary"])
    validate_buttons(b,c.view)
    report = c.report_text
    assert SECRET not in report and report==c.editor.string() and "00:48" in report
    assert not c.editor.isEditable()
    render(c.view,out,"dp-link-text-"+style)
    c.update([MAIN],dict(ST,pen_interfaces=(0,0),finger_interfaces=(0,0)),54)
    assert run.elapsed==49 and c.report_text==report
    with patch.object(UI,"copy_report",return_value=True) as paste:
        click(b["apply"])
        paste.assert_called_once_with(report)
        assert "已复制" in c.note
        paste.side_effect = Exception("rejected")
        click(b["apply"])
        assert "复制失败" in c.note
    board = Mock()
    assert UI.copy_report(report,board)
    board.prepareForNewContentsWithOptions_.assert_called_once_with(A.NSPasteboardContentsCurrentHostOnly)
    item = board.writeObjects_.call_args.args[0][0]
    assert item.stringForType_(A.NSPasteboardTypeString)==report
    click(b["back"])
    assert not c.report_text and not c.note and not c.editor.string()
    click(b["pause"])
    c.update([MAIN,PAD],ST,55)
    assert run.elapsed==49
    click(b["summary"])
    c.win.cancelOperation_(None)
    assert c.timeline and not c.report_text
    with patch.object(UI.DP,"input_displays",side_effect=Exception(SECRET)), patch.object(
            UI.time,"monotonic",return_value=101.):
        click(b["restart"])
    assert c.timeline and len(c.timeline.points)==1 and c.timeline.selected.frame.states[0]=="unknown"
    c.app.cfg["lock_on_disconnect"] = True
    c.update([MAIN,PAD],ST,102.)
    assert c.warn_lock
    for i in range(2,181):
        c.update([MAIN,PAD],ST,101.+i)
    assert c.timeline.ended and not b["pause"].isEnabled()
    click(b["apply"])
    assert not c.timeline and not c.observing and not c.view.accessibilityHelp()
    for fn in (c.linkPaused_,c.windowWillClose_,c.win.cancelOperation_,lambda _:UI.tick(host,[],{})):
        with patch.object(UI.DP,"input_displays",return_value=[MAIN,PAD]):
            c.restart()
            if fn!=c.win.cancelOperation_:
                c.preview()
            fn(None)
            assert not c.timeline and not c.editor.string() and not c.report_text
    host._quitting = True
    UI.open_panel(host,D.APP_VERSION)
    assert not c.timeline and not c.win.isVisible()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    ns = A.NSApplication.sharedApplication()
    ns.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        ns.setAppearance_(A.NSAppearance.appearanceNamed_(name))
        host = Host()
        host._quitting = False
        host.win = Mock()
        host.icon_check_ready = lambda:True
        host.cfg.update(CFG)
        host.st.update(ST)
        c = host._link_panel = UI.MDPLinkPanel.alloc().init().configure(host,D.APP_VERSION)
        try:
            example(c,out,style)
        finally:
            UI.close(host)
            c.win.setDelegate_(None)
            c.win.close()
        print("PASS connection timeline",style,"· hidden controls, replay, summary and dismissal")


if __name__=="__main__":
    main()
