"""Exercise a display combination with fake screens, storage and preview process."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from selftest_settings_studio import A,D,DP,W,Host,draw
from preview_extensions_ui import click,validate_buttons
from selftest_resolution import M, PANEL, OPTIONS, mode, setup_quartz
from selftest_placement import START
import dptouch_placement_ui as UI
import dptouch_resolution_ui as TRIAL


def exercise(style,out):
    app = Host()
    app._quitting = False
    app._disp_opts = list(OPTIONS)
    app._disp_tgt = dict(PANEL)
    app._sync_display = Mock()
    app._ask = Mock(return_value=0)
    app.win = SimpleNamespace(mode_panel=None)
    app.remember_desk = lambda a,f:D.DPApp.remember_desk(app,a,f)
    session = app.mirror_preview
    main = Mock()
    main.visibleFrame.return_value = A.NSMakeRect(0,30,1440,840)
    main.deviceDescription.return_value = {"NSScreenNumber":11}
    with (patch.object(M,"Q",setup_quartz()),patch.object(M,"placement",return_value=None) as layout,
          patch.object(DP,"current",return_value=mode()) as current,
          patch.object(DP,"displays",return_value=[dict(PANEL)]),
          patch.object(DP,"switch") as switch,patch.object(DP,"apply") as apply,
          patch.object(DP,"options",return_value=[dict(m,ref=str(i)) for i,m in enumerate(OPTIONS)]),
          patch.object(M,"_launch") as launch,patch.object(D,"save_cfg",return_value=True) as save,
          patch.object(TRIAL,"_primary",return_value=main)):
        M.Q.kCGConfigurePermanently = 2
        M.Q.CGConfigureDisplayOrigin.return_value = 0
        c = app._placement_panel = UI.MDPPlacementPanel.alloc().init().configure(app)
        trial = app._mode_trial = TRIAL.MDPModeTrial.alloc().init().configure(app)
        buttons = c.buttons
        def shot(name,v=c.view):
            assert not c.win.isVisible() and not v.window().isVisible()
            if v is c.view:
                validate_buttons(buttons,v)
                assert all(not A.NSIntersectsRect(c.menu.frame(),b.frame()) for b in buttons.values())
            errors = W.check_layout(v,*v.bounds().size)
            assert not errors,errors
            data = draw(v)
            if out:
                (out/("desk"+name+style+".png")).write_bytes(data)
        def select(i):
            assert c.menu.isEnabled()
            c.menu.selectItemAtIndex_(i)
            c.chooseMode_(c.menu)
        try:
            select(2)
            assert c.proposal.panel==(1368,912) and not buttons["apply"].isEnabled()
            assert not buttons["save"].isEnabled()
            click(buttons["reset"])
            assert c.proposal==UI.DEMO
            layout.return_value = START
            c.refresh()
            assert not buttons["save"].isEnabled()
            click(buttons["align0"])
            click(buttons["tabletMain"])
            select(3)
            assert c.proposal.tablet_primary
            assert c.proposal.origin==(-1368,0) and c.mode.hz==120
            assert c.proposal.common==900 and buttons["apply"].isEnabled()
            shot("Preview")
            save.return_value = False
            click(buttons["save"])
            assert not c.favorite() and "失败" in c.message
            save.return_value = True
            click(buttons["save"])
            assert app.cfg["desk_favorites"]=={"0":["left",0,1368,912,1200,True]}
            assert not buttons["save"].isEnabled()
            click(buttons["reset"])
            assert c.proposal==START and c.mode.hz==60
            shot("Favorite")
            click(buttons["recall"])
            assert c.proposal.origin==(-1368,0) and c.mode.hz==120
            assert "载入预览" in c.message and not session.busy
            launch.assert_not_called()
            app._disp_opts.pop(3)
            click(buttons["apply"])
            assert c.proposal==START and "变化" in c.message
            assert not buttons["recall"].isEnabled()
            assert not buttons["apply"].isEnabled()
            app._disp_opts = list(OPTIONS)
            c.refresh()
            click(buttons["recall"])
            app._plug_ctls = {"touchview":SimpleNamespace(is_visible=True)}
            c.refresh()
            assert not buttons["apply"].isEnabled()
            app._plug_ctls.clear()
            c.refresh()
            app._ask.assert_not_called()
            with patch.object(c,"win",wraps=c.win) as editor:
                editor.isVisible.return_value = True
                click(buttons["apply"])
                app._ask.assert_called_once()
                assert "小米平板" in app._ask.call_args.args[0]
                assert not session.busy and c.proposal.tablet_primary and c.mode.hz==120
                editor.orderOut_.assert_not_called()
                # A new screen mode cannot piggyback on a pending confirmation.
                def change_options(*args):
                    app._disp_opts.pop(3)
                    return 1
                app._ask.side_effect = change_options
                click(buttons["apply"])
                assert c.proposal==START and "变化" in c.message and not session.busy
                app._disp_opts = list(OPTIONS)
                c.refresh()
                click(buttons["recall"])
                app._ask.side_effect = None
                app._ask.return_value = 1
            launch.assert_not_called()
            proc,sock = Mock(),Mock()
            proc.poll.return_value = None
            sock.recv.side_effect = [b"R",b"K"]
            launch.return_value = proc,sock
            with patch.object(trial,"win") as win:
                win.frame.return_value = A.NSMakeRect(488,318,464,264)
                win.screen.return_value = main
                win.isVisible.return_value = win.isOnActiveSpace.return_value = True
                with patch.object(c,"win",wraps=c.win) as editor:
                    editor.isVisible.return_value = True
                    click(buttons["apply"])
                assert session.phase=="starting" and session.before.before.layout==START
                assert session.before.selected.hz==120
                layout.return_value = session.before.opposite().layout
                assert layout.return_value.tablet_primary
                M.Q.CGDisplayIsMain.side_effect = lambda did:did==22
                current.side_effect = lambda did:OPTIONS[3] if did==22 else mode()
                session.tick()
                TRIAL.tick(app)
                assert session.phase=="preview" and trial.confirm.isEnabled()
                shot("Confirm",trial.view)
                assert trial.confirm.title()=="保存到系统"
                click(trial.confirm)
                M.Q.CGBeginDisplayConfiguration.assert_not_called()
                session.tick()
                TRIAL.tick(app)
                assert session.phase=="stopping" and session.committed
                sock.close.assert_called_once()
                proc.poll.return_value = 0
                session.tick()
                with patch.object(c,"show") as reopen:
                    TRIAL.tick(app)
                    reopen.assert_called_once()
                assert not session.busy and "已保存到系统" in session.message
            c.refresh()
            assert c.proposal==layout.return_value and c.menu.isEnabled()
            assert c.current.tablet_primary and buttons["otherMain"].isEnabled()
            assert c.mode==c.book.current and c.mode.w==1368
            shot("Saved")
            select(next(i for i,m in enumerate(c.book.items) if m.w==1704 and m.hz==120))
            assert c.proposal.panel==START.panel and c.mode.hz==120
            click(buttons["align1"])
            # A mode-only trial on the same main display needs no touch warning.
            assert c.proposal.tablet_primary==c.current.tablet_primary
            with patch.object(TRIAL,"begin",return_value="模拟试用") as begin:
                click(buttons["apply"])
                begin.assert_called_once()
                assert not begin.call_args.args[1].switch_main
            click(buttons["save"])
            assert c.favorite().mode.hz==120 and c.favorite().mode.w==1704
            click(buttons["forget"])
            assert not c.favorite() and not app.cfg["desk_favorites"]
            assert save.call_count==4
            assert app._ask.call_count==3
            launch.assert_called_once()
            apply.assert_not_called()
            switch.assert_not_called()
            M.Q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",2)
            M.Q.CGConfigureDisplayWithDisplayMode.assert_called_once_with("txn",22,"3",None)
            assert M.Q.CGConfigureDisplayOrigin.call_count==2
        finally:
            UI.close(app)
            TRIAL.close(app)
    print("PASS desk",style,"· load, exact mode, failed save, change, unplug, keep and restore")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    if out:
        out.mkdir(parents=True,exist_ok=True)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
        exercise(style,out)


if __name__=="__main__":
    main()
