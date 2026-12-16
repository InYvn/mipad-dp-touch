"""Exercise the scale comparison against fake displays. No window ordering or modeset."""
import argparse
from pathlib import Path
from unittest.mock import Mock,patch

from selftest_settings_studio import A,D,DP,W,Host,draw
from selftest_scale_compare import TARGET,OPTIONS,mode
import dptouch_scale_ui as UI
from preview_extensions_ui import click,validate_buttons


def exercise(style,folder):
    app = Host()
    app._disp_tgt = dict(TARGET)
    app._disp_opts = list(OPTIONS)
    app._sync_display = Mock()
    app.apply_display_index = Mock()
    app.screens[1].update(TARGET)
    w = W.SettingsWindow.alloc().initWithApp_appName_version_(app,"Mipad DP Touch",D.APP_VERSION)
    w._last_st,w._disp_wh,w.page = app.st,(1704,1136),"display"
    w._relayout(animate=False)
    w._refresh(app.st,True)
    panel = UI.MDPScaleComparison.alloc().init().configure(w)
    w._scale_comparison = panel
    b = panel.buttons
    def shot(name):
        assert not panel.win.isVisible() and not w.win.isVisible()
        validate_buttons(b,panel.root)
        errors = W.check_layout(panel.root,UI.W,UI.H)
        assert not errors, errors
        raw = draw(panel.root)
        if folder:
            (folder/("comparison"+name+style+".png")).write_bytes(raw)
        return raw
    try:
        assert not b["apply"].isEnabled() and not b["move"].isEnabled()
        assert w.c["scale_compare"].isEnabled()
        with patch.object(UI,"open_panel") as open_panel:
            click(w.c["scale_compare"])
            open_panel.assert_called_with(w,None)
            w.c["disp"].selectItemAtIndex_(2)
            click(w.c["mode_compare"])
            open_panel.assert_called_with(w,app._disp_opts[2])
        if folder:
            (folder/("display"+style+".png")).write_bytes(draw(w.win.contentView()))
        shot("Offline")
        p = UI.D.read(app)
        assert p and not app.mirror_preview.busy
        panel.prepare(p)
        assert b["apply"].isEnabled() and panel.selected==p.choices[4]
        primary,tablet = Mock(),Mock()
        for screen,number,rect in ((primary,1,(0,0,1440,900)),(tablet,17,(-1704,0,1704,1136))):
            screen.frame.return_value = A.NSMakeRect(*rect)
            screen.visibleFrame.return_value = screen.frame()
            screen.deviceDescription.return_value = {"NSScreenNumber":number}
        with patch.object(UI.A,"NSScreen") as screens, patch.object(panel,"win") as win:
            screens.screens.return_value = [primary,tablet]
            win.frame.return_value = A.NSMakeRect(0,0,760,600)
            win.screen.return_value = primary
            panel.refresh()
            click(b["move"])
            win.setFrameOrigin_.assert_called_once_with((-1232,268))
            win.screen.return_value = tablet
            panel.refresh()
            click(b["move"])
            win.setFrameOrigin_.assert_called_with((340,150))
            win.setFrameOrigin_.reset_mock()
            win.screen.return_value = primary
            tablet.visibleFrame.return_value = A.NSMakeRect(-700,0,700,590)
            panel.refresh()
            assert not b["move"].isEnabled()
            panel.perform_(b["move"])
            win.setFrameOrigin_.assert_not_called()
        panel.refresh()
        reading = shot("Reading")
        click(b["s1"])
        sheet = shot("Sheet")
        click(b["s2"])
        points = shot("Points")
        assert len({reading,sheet,points})==3
        for paper in panel.papers:
            t,size,scale = paper.trial()
            for i in range(6):
                e = Mock()
                x,y,r = t.target(size,scale)
                for dx in (r+1,0):
                    e.locationInWindow.return_value = paper.convertPoint_toView_(
                        A.NSMakePoint(x+dx,y+UI.TAP_BAR),None)
                    paper.mouseDown_(e)
            assert t.done and t.hits==6 and t.misses==6
        shot("Result")
        click(b["reset"])
        assert not b["reset"].isEnabled() and all(t.hits==t.misses==0 for t in panel.trials)
        click(b["larger"])
        assert panel.selected==p.choices[-1] and not b["larger"].isEnabled()
        click(b["smaller"])
        assert panel.selected==p.choices[3]
        click(b["native"])
        assert panel.selected==p.choices[1] and b["apply"].isEnabled()
        panel.menu.selectItemAtIndex_(0)
        panel.choose_(panel.menu)
        assert not b["apply"].isEnabled()
        panel.menu.selectItemAtIndex_(2)
        panel.choose_(panel.menu)
        assert b["apply"].isEnabled()
        click(b["s0"])
        with patch.object(w,"mode_panel") as table,patch.object(UI.Art,"position_window"):
            table.isVisible.return_value = True
            click(b["apply"])
            table.makeKeyAndOrderFront_.assert_called_once()
            assert w.c["disp"].indexOfSelectedItem()==2 and w.c["mode_apply"].isEnabled()
            assert "待应用" in w.c["mode_status"].stringValue()
            app.apply_display_index.assert_not_called()
            w.c["disp"].deselectAll_(None)
            w.onDisp_(w.c["disp"])
            app.apply_display_index.assert_not_called()
            assert not w.c["mode_apply"].isEnabled()
            w.c["disp"].selectItemAtIndex_(2)
            w.onModeSelection_(w.c["disp"])
            app._disp_opts.reverse()
            click(w.c["mode_apply"])
            app.apply_display_index.assert_not_called()
            assert "已变化" in w.c["mode_status"].stringValue()
            table.reset_mock()
            click(b["apply"])
            table.makeKeyAndOrderFront_.assert_not_called()
            assert "重新" in panel.note or "已改变" in panel.note
            app._disp_opts.reverse()
            panel.prepare(p)
            app._disp_tgt["serial"] += 1
            click(b["apply"])
            assert panel.example and not b["apply"].isEnabled()
            table.makeKeyAndOrderFront_.assert_not_called()
            app.apply_display_index.assert_not_called()
        assert not app.log_errors
    finally:
        panel.hide()
        w.win.orderOut_(None)
    print("PASS scale",style,"· reading, sheet, independent tap targets, exact row, stale choice and unplug")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    folder = p.parse_args().out
    if folder:
        folder.mkdir(exist_ok=True,parents=True)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with (patch.object(DP,"displays",return_value=[dict(TARGET)]),
          patch.object(W.MODE_TRIAL.M,"current",return_value=None),
          patch.object(DP,"pick_target",return_value=(TARGET,"")),
          patch.object(DP,"current",return_value=mode()),
          patch.object(DP,"apply") as apply,patch.object(DP,"switch") as switch):
        for caption,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            exercise(caption,folder)
        apply.assert_not_called()
        switch.assert_not_called()


if __name__=="__main__":
    main()
