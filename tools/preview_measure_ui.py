#!/usr/bin/env python3
"""Hidden measurement panels and generated points. Never opens an overlay on a real screen."""
import argparse
import copy
from pathlib import Path
import tempfile
from unittest.mock import patch, Mock

from preview_extensions_ui import A,SDK,LAYOUT,plugin,render,validate_buttons,click
from preview_test_support import TABLET_PRIMARY


def perform(root,out,style):
    M = plugin("touchmeasure",root)
    ctl = M.create()
    real = M.publish
    fake = Mock()
    def record(value):
        real(value,fake)
    def layout(w,h):
        info = copy.deepcopy(LAYOUT)
        info["screens"][1]["frame"] = (-w,-24,w,h+42)
        info["screens"][1]["visible"] = (-w,-24,w,h)
        return info
    def stroke(view,*pts):
        for i,p in enumerate(pts):
            event = Mock()
            event.locationInWindow.return_value = view.convertPoint_toView_(A.NSMakePoint(*p),None)
            if not i:
                view.mouseDown_(event)
            elif i<len(pts)-1:
                view.mouseDragged_(event)
            if i==len(pts)-1:
                view.mouseUp_(event)
    with (patch.object(M,"reveal") as reveal,
          patch.object(M,"publish",side_effect=record),
          patch.object(SDK,"dp_layout",return_value=None) as current):
        try:
            ctl.build()
            b,p = ctl.buttons,ctl.pad_buttons
            assert not ctl.is_visible and not ctl.live and not b["start"].isEnabled()
            assert b["base"].isEnabled() and ctl.example
            validate_buttons(b,ctl.view)
            for btn in b.values():
                for el in (ctl.value,ctl.unit):
                    assert not A.NSIntersectsRect(btn.frame(),el.frame()),(btn.identifier(),btn.frame())
            render(ctl.view,out,"measure"+style)
            assert ctl.session.readout()==("24 m²","周长 20 m")
            click(b["0"])
            assert not b["delete"].isEnabled()
            click(b["base"])
            assert b["delete"].isEnabled() and ctl.value.isEnabled()
            ctl.value.setStringValue_("abc")
            click(b["base"])
            assert not ctl.session.plan.scale and ctl.warning
            ctl.value.setStringValue_("600")
            ctl.unit.selectItemAtIndex_(1)
            click(b["base"])
            assert ctl.session.plan.scale.unit=="cm"
            click(b["2"])
            assert ctl.session.readout()==("240000 cm²","周长 2000 cm")
            click(b["undo"])
            assert not ctl.session.plan.scale
            click(b["undo"])
            assert ctl.session.plan.scale.unit=="m"
            click(b["clear"])
            assert not b["base"].isEnabled() and not b["copy"].isEnabled()
            click(b["undo"])
            click(b["line"])
            stroke(ctl.canvas,(21,180),(129,238),(146,270))
            assert len(ctl.session.plan.items)==4
            click(b["copy"])
            assert "练习图" in fake.writeObjects_.call_args.args[0][0].stringForType_(A.NSPasteboardTypeString)
            fake.reset_mock()
            for info in (None,dict(LAYOUT,mirrored=True),dict(LAYOUT,pen_area={"session":11}),
                         layout(489,635),layout(1030,349)):
                current.return_value = info
                ctl.tick()
                assert not b["start"].isEnabled()
            current.return_value = LAYOUT
            ctl.tick()
            assert b["start"].isEnabled()
            click(b["start"])
            assert ctl.overlay.ignoresMouseEvents() and not ctl.live
            assert ctl.warning and ctl.example and len(ctl.session.plan.items)==4
            reveal.assert_called_once()
            # Equal frames alone do not identify a display during a role change.
            control,overlay = Mock(),Mock()
            for win,screen in zip((control,overlay),reversed(TABLET_PRIMARY["screens"])):
                win.isVisible.return_value = True
                win.frame.return_value = A.NSMakeRect(*screen["visible"])
                win.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":screen["id"]}
            with (patch.object(ctl,"win",control),patch.object(ctl,"overlay",overlay),
                  patch.object(ctl,"live",TABLET_PRIMARY)):
                assert ctl.located()
                overlay.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":1}
                assert not ctl.located()
            with patch.object(ctl,"located",return_value=True) as visible:
                for i,(w,h) in enumerate(((490,350),(1050,660),(702,1100),(1704,1110),(1704,1033))):
                    current.return_value = TABLET_PRIMARY if h==1033 else layout(w,h)
                    ctl.tick()
                    click(b["start"])
                    if i:
                        assert ctl.confirm=="start"
                        click(b["start"])
                    assert ctl.live and ctl.session.plan.size==(w,h),ctl.message
                    if current.return_value is TABLET_PRIMARY:
                        assert A.NSEqualRects(ctl.overlay.frame(),A.NSMakeRect(0,73,1704,1033))
                        assert A.NSContainsRect(A.NSMakeRect(1704,-304,2560,1410),ctl.win.frame())
                    assert ctl.observing and not ctl.overlay.ignoresMouseEvents()
                    assert not ctl.overlay.isVisible() and not ctl.win.isVisible()
                    assert A.NSContainsRect(ctl.layer.bounds(),ctl.strip.frame())
                    validate_buttons(p,ctl.strip)
                    click(p["dock"])
                    assert A.NSContainsRect(ctl.layer.bounds(),ctl.strip.frame()) and ctl.top
                    click(p["dock"])
                    view = ctl.layer
                    stroke(view,(70,180),(165,180),(310,180))
                    assert len(ctl.session.plan.items)==1
                    assert ctl.unsaved and not fake.writeObjects_.called
                    ctl.value.setStringValue_("6")
                    ctl.unit.selectItemAtIndex_(2)
                    click(b["base"])
                    click(p["area"])
                    for pt in ((70,180),(310,180),(310,340),(70,340)):
                        stroke(view,pt)
                    assert ctl.session.pending and not p["undo"].isEnabled()
                    click(p["step"])
                    stroke(view,(70,340))
                    click(p["finish"])
                    assert ctl.session.readout()==("24 m²","周长 20 m")
                    assert b["delete"].isEnabled()
                    click(p["edit"])
                    validate_buttons(p,ctl.strip)
                    validate_buttons(b,ctl.view)
                    stroke(view,(310,340))
                    assert ctl.session.focus==(310,340)
                    click(p["left"])
                    assert ctl.session.focus==(309,340)
                    click(b["down"])
                    assert ctl.session.focus==(309,339)
                    click(p["undo"])
                    click(p["undo"])
                    assert ctl.session.focus==(310,340)
                    stroke(view,(310,340),(270,303),(260,301))
                    assert ctl.session.readout()[0]!="24 m²"
                    click(b["undo"])
                    assert ctl.session.readout()[0]=="24 m²"
                    click(b["redo"])
                    click(p["undo"])
                    if w==1050:
                        click(p["path"])
                        stroke(view,(417,514),(518,514))
                        stroke(view,(621,418))
                        stroke(view,(905,418))
                        click(p["finish"])
                        click(p["angle"])
                        for pt in ((510,360),(510,196),(711,306)):
                            stroke(view,pt)
                        click(p["line"])
                        stroke(view,(370,502),(370,200))
                        render(ctl.view,out,"measure-linked"+style)
                        render(ctl.layer,out,"measure-pad"+style)
                        assert not b["next"].isEnabled()
                        click(b["prev"])
                        assert not b["prev"].isEnabled()
                        click(b["next"])
                        click(b["0"])
                        click(b["delete"])
                        assert len(ctl.session.plan.items)==4
                        click(b["undo"])
                    click(b["copy"])
                    fake.prepareForNewContentsWithOptions_.assert_called_with(A.NSPasteboardContentsCurrentHostOnly)
                    value = fake.writeObjects_.call_args.args[0][0].stringForType_(A.NSPasteboardTypeString)
                    assert "24\tm²" in value and "1100" not in value and "练习图" not in value
                    assert not ctl.unsaved
                    fake.reset_mock()
                    if i==0:
                        click(p["stop"])
                    elif i==1:
                        ctl.spaceChanged_(None)
                    elif i==2:
                        visible.return_value = False
                        ctl.tick()
                        visible.return_value = True
                    else:
                        click(p["area"])
                        stroke(view,(150,558))
                        ctl.pointer(view,"begin",(540,700))
                        current.return_value = None
                        ctl.pointer(view,"end",(650,711))
                    assert not ctl.live and ctl.overlay.ignoresMouseEvents()
                    assert not ctl.observing and ctl.read_only and ctl.last
                    assert not ctl.last.pending and not ctl.last.origin
                    assert not b["line"].isEnabled() and not b["delete"].isEnabled()
                    before = ctl.last.plan.items
                    stroke(ctl.canvas,(30,30),(310,184))
                    assert ctl.last.plan.items is before
                    click(b["switch"])
                    assert ctl.example and len(ctl.session.plan.items)==4
                    click(b["switch"])
                    assert ctl.read_only and ctl.last.plan.items is before
        finally:
            ctl.close()
            assert not ctl.unsaved and not ctl.last and not ctl.is_visible
    print("PASS",style,"hidden practice, scale, tablet, point editing, read-only record, four exits")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as td:
        for title,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            perform(td,args.out,title)


if __name__=="__main__":
    main()
