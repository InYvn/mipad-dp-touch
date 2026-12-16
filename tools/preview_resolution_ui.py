"""Hidden trial UI with two virtual displays. No worker or display mutation."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from selftest_settings_studio import A,D,DP,Host,W,draw
from selftest_resolution import setup_quartz, M, PANEL, OPTIONS, mode
from preview_extensions_ui import click
import dptouch_resolution_ui as UI


def exercise(style,folder):
    app = Host()
    app._quitting = False
    app._disp_tgt = dict(PANEL)
    app._disp_opts = list(OPTIONS)
    app._sync_display = Mock()
    app.apply_display_index = Mock()
    app.screens[1].update(PANEL)
    session = app.mirror_preview
    w = W.SettingsWindow.alloc().initWithApp_appName_version_(app,"Mipad DP Touch",D.APP_VERSION)
    w._last_st,w._disp_wh,w.page = app.st,(1704,1136),"display"
    w._relayout(animate=False)
    w._refresh(app.st,True)
    panel = app._mode_trial = UI.MDPModeTrial.alloc().init().configure(app)
    main = Mock()
    main.visibleFrame.return_value = A.NSMakeRect(0,30,1440,840)
    main.deviceDescription.return_value = {"NSScreenNumber":11}
    c = w.c
    table,window = w.mode_panel,panel.win
    def shot(name,root=panel.view):
        assert not w.win.isVisible() and not table.isVisible() and not window.isVisible()
        issues = W.check_layout(root,*root.bounds().size)
        assert not issues,issues
        raw = draw(root)
        if folder:
            (folder/("trial"+name+style+".png")).write_bytes(raw)
        return raw
    try:
        with (patch.object(w,"mode_panel") as fake_table,patch.object(panel,"win") as win,
              patch.object(M,"_launch") as launch,patch.object(UI,"_primary",return_value=main)):
            fake_table.isVisible.return_value = True
            win.frame.return_value = A.NSMakeRect(488,318,464,264)
            win.screen.return_value = main
            win.isVisible.return_value = win.isOnActiveSpace.return_value = True
            def select(i=2):
                w._sync_display()
                c["disp"].selectItemAtIndex_(i)
                w.onModeSelection_(c["disp"])
                return c["mode_trial"].isEnabled()
            assert not select(0) and select()
            shot("Table",table.contentView())
            for key,obj in (("_input_check_ui",SimpleNamespace(area=(0,0,1,1))),
                            ("_pen_guide_window",object()),("_digitizer_ui",SimpleNamespace(routing=True)),
                            ("_plug_ctls",{"touchstage":SimpleNamespace(is_visible=True)}),
                            ("_quitting",True),("enabled",False)):
                with patch.object(app,key,obj,create=True):
                    assert not select()
            with patch.object(M,"current",return_value=None):
                assert not select()
            assert select()
            app._disp_opts.reverse()
            click(c["mode_trial"])
            app._disp_opts.reverse()
            assert select()
            app._sync_display.side_effect = lambda **k:app._disp_tgt.update(serial=99)
            click(c["mode_trial"])
            app._sync_display.side_effect = None
            app._disp_tgt.update(PANEL)
            assert select()
            main.visibleFrame.return_value = A.NSMakeRect(0,0,400,215)
            click(c["mode_trial"])
            assert "未试用" in c["mode_status"].stringValue()
            main.visibleFrame.return_value = A.NSMakeRect(0,30,1440,840)
            win.isOnActiveSpace.return_value = False
            click(c["mode_trial"])
            win.isOnActiveSpace.return_value = True
            launch.assert_not_called()
            def begin():
                proc,sock = Mock(),Mock()
                launch.return_value = proc,sock
                proc.poll.return_value = None
                sock.recv.side_effect = [b"R",b"K"]
                assert select()
                click(c["mode_trial"])
                assert session.phase=="starting" and panel.matches()
                assert not panel.confirm.keyEquivalent() and panel.restore.keyEquivalent()=="\x1b"
                assert not panel.confirm.isEnabled()
                assert c["mode_change"].isEnabled() and not c["mode_apply"].isEnabled()
                shot("Start")
                session.tick()
                UI.tick(app)
                assert not panel.confirm.isEnabled() and session.phase=="starting"
                sock.recv.side_effect = [BlockingIOError,b"K"]
                DP.current.side_effect = lambda did:OPTIONS[2] if did==22 else mode()
                session.tick()
                UI.tick(app)
                assert panel.confirm.isEnabled() and session.phase=="preview"
                W.PANEL.refresh_mirror(w)
                assert not c["mirror_keep"].isEnabled() and c["mirror_keep"].isHidden()
                w.onMirrorKeep_(c["mirror_keep"])
                assert session.phase=="preview"
                return proc,sock
            def end(proc,sock):
                assert session.phase=="stopping"
                sock.close.assert_called_once()
                proc.poll.return_value = 0
                DP.current.side_effect = None
                session.tick()
                UI.tick(app)
                assert not session.busy
            proc,sock = begin()
            session.deadline -= 3
            UI.tick(app)
            preview = shot("Preview")
            click(panel.confirm)
            assert session.phase=="confirming" and not panel.confirm.isEnabled()
            session.tick()
            UI.tick(app)
            assert session.phase=="kept"
            assert preview!=shot("Kept")
            click(panel.confirm)
            panel.windowWillClose_(None)
            assert session.phase=="kept"
            win.makeKeyAndOrderFront_.reset_mock()
            click(c["mode_change"])
            win.makeKeyAndOrderFront_.assert_called_once()
            click(panel.restore)
            end(proc,sock)
            assert panel.view.picture[0]=="已恢复原档位"
            shot("Restored")
            click(panel.confirm)
            assert not panel.request
            proc,sock = begin()
            panel.windowWillClose_(None)
            end(proc,sock)
            proc,sock = begin()
            session.deadline -= 16
            click(panel.confirm)
            end(proc,sock)
            assert sock.sendall.call_count==1
            proc,sock = begin()
            win.isOnActiveSpace.return_value = False
            UI.tick(app)
            end(proc,sock)
            assert not panel.request
            win.isOnActiveSpace.return_value = True
            proc,sock = begin()
            main.deviceDescription.return_value = {"NSScreenNumber":22}
            click(panel.confirm)
            end(proc,sock)
            assert sock.sendall.call_count==1
            app.apply_display_index.assert_not_called()
            M.Q.CGBeginDisplayConfiguration.assert_not_called()
        assert not app.log_errors
    finally:
        UI.close(app)
        w.win.orderOut_(None)
    print("PASS",style,"· table, device guards, main-screen readback, confirm, timeout and recovery")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    folder = p.parse_args().out
    if folder:
        folder.mkdir(exist_ok=True,parents=True)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with (patch.object(M,"Q",setup_quartz()),patch.object(DP,"displays",return_value=[dict(PANEL)]),
          patch.object(DP,"current",return_value=mode()),patch.object(DP,"options",return_value=[]),
          patch.object(DP,"apply") as apply,patch.object(DP,"switch") as switch):
        for caption,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            exercise(caption,folder)
        apply.assert_not_called()
        switch.assert_not_called()


if __name__=="__main__":
    main()
