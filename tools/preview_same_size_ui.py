"""Two hidden reference windows. No real screen selection, configuration or HID access."""
import argparse
from pathlib import Path
from unittest.mock import Mock,patch

from selftest_settings_studio import A,W,draw
from selftest_same_size import layout,TARGET,OPTIONS,D,M
from preview_extensions_ui import click,validate_buttons
import dptouch_scale_ui as UI
import dptouch_same_size_ui as U


def exercise(folder,style):
    def shot(view,buttons,name):
        assert not view.window().isVisible()
        validate_buttons(buttons,view)
        errors = W.check_layout(view,*view.bounds().size)
        assert not errors,errors
        raw = draw(view)
        if folder:
            (folder/(name+style+".png")).write_bytes(raw)
        return raw
    def drag(line,value):
        for method,p in ((line.mouseDown_,value-12),(line.mouseDragged_,value+5),(line.mouseUp_,value)):
            e = Mock()
            e.locationInWindow.return_value = line.convertPoint_toView_(A.NSMakePoint(p+U.START,28),None)
            method(e)
    def distances(line):
        # Scan the two upright markers above the baseline in the backing store.
        for value in (M.LO,237,284,M.HI):
            drag(line,value)
            rep = line.bitmapImageRepForCachingDisplayInRect_(line.bounds())
            line.cacheDisplayInRect_toBitmapImageRep_(line.bounds(),rep)
            width,height = map(int,line.bounds().size)
            k = rep.pixelsWide()//width
            assert k>=1 and k*height==rep.pixelsHigh()
            mid = height//2+3
            found = []
            for x in range((U.START+M.HI+4)*k):
                col = rep.colorAtX_y_(x,(height-mid-12)*k).colorUsingColorSpace_(A.NSColorSpace.sRGBColorSpace())
                if (col.blueComponent()-col.redComponent())*(1 if not line.side else -1)>.4:
                    found.append(x)
            assert len(found)==4*k and found[2*k]-found[0]==value*k,(found,k,value)
    owner = Mock(page="display")
    panel = UI.MDPScaleComparison.alloc().init().configure(owner)
    owner._scale_comparison = panel
    with (patch.object(U,"_present") as present,patch.object(U,"_placed",return_value=True) as placed,
          patch.object(U.Screens,"current",return_value=layout()) as screen,
          patch.object(U.D,"read",return_value=None) as scan):
        try:
            shot(panel.root,panel.buttons,"entry")
            click(panel.buttons["match"])
            g = panel.guide
            b = g.buttons
            assert g.session and panel.example and not g.pad and not g.session.source
            assert not b["apply"].isEnabled()
            shot(g.root,b,"demo")
            for line in g.lines:
                distances(line)
            drag(g.lines[0],228)
            drag(g.lines[1],284)
            click(b["lock0"])
            assert g.session.locked==[True,False]
            assert not b["more0"].isEnabled() and not b["apply"].isEnabled()
            click(b["lock1"])
            assert g.session.ready and b["apply"].isEnabled()
            assert g.session.suggestion().w==1368
            shot(g.root,b,"suggest")
            click(b["apply"])
            assert not g.session and panel.example and panel.selected.w==1368
            assert not panel.buttons["apply"].isEnabled()
            present.assert_not_called()
            scan.assert_not_called()
            screen.assert_not_called()
            data = D.comparison(TARGET,OPTIONS[0],OPTIONS)
            scan.return_value = data
            panel.prepare(data)
            screen.return_value = dict(layout(),mirrored=True)
            click(panel.buttons["match"])
            assert not g.session and panel.note and not present.called
            screen.return_value = layout()
            click(panel.buttons["match"])
            assert g.session and g.session.source and g.observer and g.pad
            present.assert_called_once_with(g.pad)
            k = g.pad_buttons
            assert g.lines[1].isHidden()
            shot(g.root,b,"main")
            shot(g.pad_root,k,"pad")
            distances(g.extra)
            drag(g.lines[0],228)
            drag(g.extra,284)
            assert g.session.span==[228,284]
            click(k["more1"])
            click(b["less1"])
            assert g.session.span==[228,284]
            click(k["lock1"])
            assert not b["more1"].isEnabled() and not k["minus1"].isEnabled()
            drag(g.extra,222)
            assert g.session.span==[228,284]
            click(b["lock0"])
            click(b["same"])
            assert g.session.keep and g.session.suggestion()==data.choices[4]
            shot(g.root,b,"result")
            shot(g.pad_root,k,"ready")
            click(b["apply"])
            assert not g.session and not g.observer and not g.pad.isVisible()
            assert panel.selected==data.choices[4] and panel.buttons["apply"].isEnabled()
            assert "还没有切换" in panel.note
            assert panel.matched
            screen.return_value["screens"][0]["visible"] = (0,0,1200,740)
            click(panel.buttons["apply"])
            assert not panel.matched and "重新对照" in panel.note
            screen.return_value = layout()
            click(panel.buttons["match"])
            for key in ("lock0","lock1","apply"):
                click(b[key])
            click(panel.buttons["smaller"])
            assert not panel.note and not panel.matched
            old = panel.selected
            for cause in ("pad","window","space","layout","stale","cross","hidden","back","close"):
                panel.prepare(data,old)
                click(panel.buttons["match"])
                assert g.session and g.session.source
                click(b["reset"])
                drag(g.extra,220)
                click(b["lock1"])
                click(b["lock0"])
                assert not b["apply"].isEnabled() and g.session.suggestion()==data.current
                click(b["reset"])
                assert not g.session.ready
                click(b["lock1"])
                click(b["lock0"])
                if cause=="pad":
                    click(k["back"])
                elif cause=="window":
                    assert not g.windowShouldClose_(g.pad)
                elif cause=="space":
                    g.interrupt_(None)
                elif cause=="layout":
                    screen.return_value = None
                    click(b["apply"])
                    screen.return_value = layout()
                elif cause=="stale":
                    scan.return_value = D.comparison(TARGET,OPTIONS[1],OPTIONS)
                    click(b["apply"])
                    assert panel.plan.current.hz==120
                    scan.return_value = data
                elif cause=="cross":
                    placed.return_value = False
                    assert not g.check()
                    placed.return_value = True
                elif cause=="hidden":
                    panel.hide()
                elif cause=="back":
                    click(b["back"])
                else:
                    panel.windowWillClose_(None)
                assert not g.session and not g.observer and panel.win.contentView() is panel.root
                if cause!="stale":
                    assert panel.selected==old
            owner.app.apply_display_index.assert_not_called()
            owner.onModeSelection_.assert_not_called()
        finally:
            panel.hide()
    print("PASS",style,"reference alignment, lock, same Hz, preview, stale screen and nine exits")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    folder = parser.parse_args().out
    if folder:
        folder.mkdir(exist_ok=True,parents=True)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with (patch.object(UI.A,"NSScreen") as screens,patch.object(D.DP,"apply") as apply,
          patch.object(D.DP,"switch") as switch):
        screens.screens.return_value = []
        for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            exercise(folder,style)
        apply.assert_not_called()
        switch.assert_not_called()


if __name__=="__main__":
    main()
