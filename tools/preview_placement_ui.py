#!/usr/bin/env python3
"""Hidden AppKit controls over synthetic DP screens and a simulated preview worker."""
import argparse
from dataclasses import replace
from pathlib import Path
import socket
from types import SimpleNamespace
from unittest.mock import Mock,patch

from preview_extensions_ui import A, click, render, validate_buttons
from selftest_placement import START, END, backend, snapshot as screen_state
import dptouch_placement_ui as UI

M = UI.M


def exercise(out,style):
    session = M.Preview()
    app = SimpleNamespace(enabled=True,_quitting=False,mirror_preview=session,_ask=Mock(return_value=0),
                          _plug_ctls={},win=SimpleNamespace(mode_panel=None),brightness_probe=Mock())
    with patch.object(M,"placement",return_value=None) as read, \
            patch.object(M,"current",side_effect=AssertionError("live display read")), \
            patch.object(M,"resolution",side_effect=lambda **_:screen_state(read.return_value)), \
            patch.object(M,"Q",backend()) as q,patch.object(M,"_launch") as launch:
        c = UI.MDPPlacementPanel.alloc().init().configure(app)
        app._placement_panel = c
        v,b = c.view,c.buttons

        def snapshot(name):
            validate_buttons(b,v)
            render(v,out,"placement"+name+style)

        def mouse(action,pt):
            loc = v.convertPoint_toView_(UI.P(*pt),None)
            action(SimpleNamespace(locationInWindow=lambda: loc))

        def pickup():
            x,y,w,h = c.proposal.diagram(UI.DIAGRAM)[1]
            mouse(v.mouseDown_,(x+w/2,y+h/2))
            assert c.drag

        try:
            assert not c.win.isVisible() and not b["apply"].isEnabled()
            assert "未识别到平板" in v.message and "示例档位" in v.message
            snapshot("Demo")
            app._disp_tgt = {"mirrored":True}
            c.refresh()
            assert "镜像" in v.message and not b["apply"].isEnabled()
            app._disp_tgt = None
            click(b["top"])
            click(b["align2"])
            assert not b["apply"].isEnabled() and c.proposal==UI.DEMO.place("top",2)
            read.return_value = replace(START,tablet_primary=True)
            c.refresh()
            assert "平板主屏" in v.heading and not b["apply"].isEnabled()
            click(b["otherMain"])
            assert c.proposal==START and c.proposal.alignment is None and b["apply"].isEnabled()
            snapshot("SwitchMain")
            app._ask.assert_not_called()
            with patch.object(UI,"_companion_label",return_value="G27q-30"), patch.object(c,"win",wraps=c.win) as win:
                win.isVisible.return_value = True
                click(b["apply"])
                title,body,choices = app._ask.call_args.args
                assert "G27q-30" in title and "手指触控会切换到新主屏" in body and "另一块屏幕" in body
                assert choices==("取消","仍要切换")
                assert c.proposal==START and not session.busy and b["apply"].isEnabled()
                # No answer, an aborted alert, or a closed panel must never count as consent.
                for answer,visible in ((None,True),(-1,True),(1,False)):
                    app._ask.return_value = answer
                    win.isVisible.return_value = visible
                    click(b["apply"])
                win.isVisible.return_value = True
                def unplug(*args):
                    read.return_value = None
                    return 1
                app._ask.side_effect = unplug
                click(b["apply"])
                assert c.current is None and not b["apply"].isEnabled()
                app._ask.side_effect = None
                read.return_value = START.with_main(True)
                c.refresh()
                click(b["otherMain"])
            launch.assert_not_called()
            app.brightness_probe.cancel.assert_not_called()
            app._ask.reset_mock()
            app._ask.return_value = 1
            click(b["tabletMain"])
            assert not b["apply"].isEnabled()
            click(b["bottom"])
            assert c.proposal.tablet_primary and c.proposal.secondary_origin[0]==START.primary
            assert b["apply"].isEnabled() and "移动另一屏" in v.message
            snapshot("TabletMain")
            read.return_value = END
            c.refresh()
            assert not b["reset"].isEnabled()
            click(b["left"])
            click(b["align0"])
            assert c.proposal==END.place("left",0) and b["apply"].isEnabled()
            snapshot("Left")
            pickup()
            with patch.object(M,"placement",side_effect=AssertionError("poll during drag")):
                mouse(v.mouseDragged_,(249,UI.DROP_ZONE[1]+178))
                assert c.proposal==END.place("top",1)
            assert not b["apply"].isEnabled()
            mouse(v.mouseUp_,(-1,307))
            assert c.proposal==END.place("left",0)
            pickup()
            mouse(v.mouseUp_,(140,UI.DROP_ZONE[1]+4))
            assert c.proposal==END.place("bottom",0)
            snapshot("Bottom")
            pickup()
            read.return_value = START
            c.refresh()
            assert c.drag is None and c.current==c.proposal==START
            mouse(v.mouseUp_,(140,UI.DROP_ZONE[1]+4))
            assert c.proposal==START and not b["apply"].isEnabled()
            click(b["right"])
            assert c.proposal==END and b["apply"].isEnabled()
            for pid,facts in (("touchstage",dict(live=True)),("touchstage",dict(job=True)),
                              ("touchproof",dict(live=True)),
                              ("touchview",dict(mode="choosing")),("touchview",dict(mode="live")),
                              ("touchport",dict(task=True)),("touchink",dict(exporting=True))):
                app._plug_ctls = {pid:SimpleNamespace(**facts)}
                c.refresh()
                assert not b["apply"].isEnabled()
            app._plug_ctls = {}
            c.refresh()
            read.return_value = None
            click(b["apply"])
            assert c.current is None and not b["apply"].isEnabled()
            read.return_value = START
            c.refresh()
            launch.assert_not_called()
            for finish in ("save","close","timeout","changed","saveMain","reject"):
                initial = read.return_value
                if finish=="saveMain":
                    click(b["tabletMain"])
                else:
                    click(b["right" if finish=="save" else "top"])
                target = c.proposal
                assert target!=initial
                proc = Mock()
                proc.poll.return_value = None
                local,peer = socket.socketpair()
                with local, peer:
                    local.setblocking(False)
                    peer.settimeout(1)
                    launch.return_value = proc,local
                    with patch.object(c,"win",wraps=c.win) as win:
                        win.isVisible.return_value = True
                        click(b["apply"])
                    assert session.phase=="starting" and not b["left"].isEnabled()
                    assert not b["tabletMain"].isEnabled() and not b["otherMain"].isEnabled()
                    assert session.before.before==initial and session.before.opposite()==target
                    read.return_value = target
                    peer.sendall(b"R")
                    session.tick()
                    assert peer.recv(1)==b"V"
                    c.refresh()
                    assert session.phase=="preview" and b["apply"].isEnabled()
                    assert "保存到系统" in b["apply"].title()
                    saved = finish in ("save","saveMain")
                    if saved or finish=="reject":
                        snapshot("Trial")
                        q.CGCompleteDisplayConfiguration.return_value = int(not saved)
                        click(b["apply"])
                        assert peer.recv(1)==b"K"
                        peer.sendall(b"K")
                        session.tick()
                        c.refresh()
                        assert session.committed==saved
                    elif finish=="close":
                        c.windowWillClose_(None)
                    elif finish=="timeout":
                        session.deadline = 0
                        session.tick()
                    else:
                        read.return_value = None
                        click(b["apply"])
                    assert session.phase=="stopping" and peer.recv(1)==b""
                    proc.poll.return_value = 0
                    read.return_value = target if saved else initial
                    session.tick()
                    c.refresh()
                    assert not session.busy and c.current==c.proposal==read.return_value
                    assert b["left"].isEnabled() and b["otherMain"].isEnabled() and not b["apply"].isEnabled()
                    if saved:
                        assert "已保存到系统" in v.message
                        snapshot("Saved")
                        pickup()
                        mouse(v.mouseUp_,(-1,307))
                    elif finish=="reject":
                        assert "未接受" in v.message
            assert launch.call_count==6 and q.CGCompleteDisplayConfiguration.call_count==3
            app._ask.assert_called_once()
            assert "小米平板" in app._ask.call_args.args[0] and "直接操作平板" in app._ask.call_args.args[1]
            assert all(args.args[1]==2 for args in q.CGCompleteDisplayConfiguration.call_args_list)
            app.enabled = False
            c.refresh()
            assert c.current is None and not b["apply"].isEnabled()
            assert not c.win.isVisible()
        finally:
            UI.close(app)
            c.win.setDelegate_(None)
            c.win.close()
    print("PASS placement",style,"drag, stale screens, main touch alert, repeated saves, cancel, timeout, rejection, hot unplug")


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
