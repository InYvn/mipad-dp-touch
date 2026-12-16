#!/usr/bin/env python3
"""Rectification in hidden windows. No actual overlay, input, files or pasteboard."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import patch

from preview_extensions_ui import A, SDK, LAYOUT, click, plugin, render, validate_buttons


def perform(root,out,tag):
    m = plugin("touchmeasure",root)
    c = m.create()
    def enter(a,b,slot=1):
        for field,value in zip(c.lengths,(a,b)):
            field.setStringValue_(value)
        c.plane_unit.selectItemAtIndex_(slot)
        c.planeUnit_(c.plane_unit)
    def tap(pt):
        c.pointer(c.layer,"begin",pt)
        c.pointer(c.layer,"end",pt)
    with (patch.object(m,"reveal") as reveal,patch.object(m,"publish") as publish,
          patch.object(SDK,"dp_layout",return_value=None) as screen):
        try:
            c.build()
            b,p,k = c.buttons,c.pad_buttons,c.plane_buttons
            dest = Path(root)/"sample.pdf"
            with patch.object(m.PDF,"choose",return_value=dest) as picker:
                click(b["pdf"])
                picker.assert_called_once_with(True)
            assert dest.read_bytes().startswith(b"%PDF-") and not c.choosing
            sample = dest.read_bytes()
            click(b["tilted"])
            s = c.session
            assert c.is_tilted and s.plan.plane and s.readout()==("240 cm²","周长 64 cm")
            validate_buttons(b,c.view)
            render(c.view,out,"tilted"+tag)
            click(b["front"])
            assert c.front
            before = s.plan.items
            c.pointer(c.canvas,"begin",(140,150))
            c.pointer(c.canvas,"end",(240,270))
            assert not s.pending and s.plan.items is before and "只读" in c.message
            click(b["line"])
            assert not c.front
            click(b["0"])
            click(b["base"])
            assert c.quad and not s.plan.scale and c.value.isHidden()
            click(b["base"])
            assert c.setup_open and c.proposal and k["stop"].isHidden()
            validate_buttons(k,c.setup)
            render(c.setup,out,"plane"+tag)
            enter("","3")
            assert not k["apply"].isEnabled() and not c.proposal
            enter("0","5")
            assert not c.proposal and c.problem
            enter("400","1")
            assert not c.proposal and c.problem
            click(k["cancel"])
            assert not c.setup_open and not s.plan.scale
            click(b["base"])
            c.lengths[0].setStringValue_("61")
            click(k["apply"])
            assert c.setup_open and c.problem and not s.plan.scale
            enter("60","40")
            click(k["apply"])
            assert s.plan.plane and not c.setup_open and not c.proposal
            click(b["1"])
            click(b["front"])
            render(c.view,out,"front"+tag)
            click(b["copy"])
            assert "240\tcm²\t64" in publish.call_args[0][0]
            click(b["undo"])
            assert not c.front and not s.plan.plane
            click(b["redo"])
            assert s.plan.plane
            screen.return_value = LAYOUT
            c.tick()
            with patch.object(c,"located",return_value=True):
                click(b["start"])
                assert c.live and not c.front
                assert not b["pdf"].isEnabled()
                reveal.assert_called_once()
                click(p["area"])
                for x,y in m.S.QUAD:
                    tap((x*2+100,y*2+150))
                click(p["finish"])
                assert c.quad
                click(b["base"])
                assert c.setup_open and not c.proposal and not k["stop"].isHidden()
                assert not p["area"].isEnabled()
                tap((400,320))
                assert not c.session.pending
                enter("60","40")
                click(k["apply"])
                click(b["front"])
                assert c.front and c.live
                click(p["line"])
                assert c.front and p["line"].isEnabled()
                for x,y in ((9,32),(33,32)):
                    tap(c.session.plan.plane.observed(x/60,y/40))
                assert c.front and c.session.readout()[0]=="24 cm",c.session.readout()
                render(c.view,out,"linked"+tag)
                click(b["0"])
                click(b["base"])
                click(b["base"])
                assert c.setup_open
                enter("60","40")
                if tag=="Light":
                    click(p["stop"])
                else:
                    screen.return_value = None
                    c.tick()
                assert not c.live and not c.setup_open and c.read_only and not c.proposal
                assert not c.last.plan.scale and len(c.last.plan.items)==2
                assert not c.observing and c.overlay.ignoresMouseEvents()
                assert c.unsaved and b["pdf"].isEnabled()
                with patch.object(m.PDF,"choose",return_value=None):
                    click(b["pdf"])
                assert c.unsaved and not c.choosing
                with patch.object(m.PDF,"choose",return_value=dest):
                    with patch.object(m.PDF,"save",side_effect=OSError):
                        click(b["pdf"])
                    assert c.warning and c.unsaved and dest.read_bytes()==sample
                    click(b["pdf"])
                assert not c.warning and not c.unsaved and dest.read_bytes()!=sample
                assert not c.choosing and not c.is_visible and not c.live
                def cancel(practice):
                    assert c.choosing and not practice
                    c.hide()
                    return Path(root)/"cancelled.pdf"
                with patch.object(m.PDF,"choose",side_effect=cancel):
                    click(b["pdf"])
                    assert not (Path(root)/"cancelled.pdf").exists()
                publish.assert_called_once()
        finally:
            c.close()
    print("PASS",tag,"oblique rectangle, guarded adoption, original vs front, pad input, exit")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as td:
        for tag,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            perform(td,args.out,tag)


if __name__=="__main__":
    main()
