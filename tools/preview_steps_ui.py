#!/usr/bin/env python3
"""Exercise hidden TouchStage views with a public audience and a private presenter."""
from pathlib import Path
import argparse
import tempfile
from unittest.mock import patch,Mock

from preview_extensions_ui import A,SDK,LAYOUT,plugin,render,validate_buttons,click


def check(base,out,style):
    m = plugin("touchstage",base)
    ctl = m.create()
    def event(x,y):
        e = Mock()
        u,v,w,h = ctl.stage.paper()
        pt = A.NSMakePoint(u+w*x,v+h*y)
        e.locationInWindow.return_value = ctl.stage.convertPoint_toView_(pt,None)
        e.subtype.return_value = 0
        return e
    def drag(a,z):
        ctl.input("begin",event(*a))
        ctl.input("move",event(*z))
        ctl.input("end",event(*z))
    def size(w,h,name=None):
        ctl.win.setContentSize_(A.NSMakeSize(w,h))
        ctl.arrange()
        ctl.refresh()
        validate_buttons(b,ctl.view)
        for view in (ctl.stage,ctl.thumb):
            if not view.isHidden():
                assert A.NSContainsRect(ctl.view.bounds(),view.frame())
                for btn in b.values():
                    if not btn.isHidden():
                        assert not A.NSIntersectsRect(view.frame(),btn.frame()),btn.identifier()
        if name:
            render(ctl.view,out,"steps"+name+style)
    def pixels(name=None):
        rep = render(ctl.audience,out if name else None,"steps"+str(name)+style)
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    def layout_sweep():
        for dimensions in ((650,490),(744,1080),(790,504),(829,680),(830,490),(843,1250),
                           (976,615),(1024,680),(1280,800),(1698,1090)):
            size(*dimensions)
    with patch.object(SDK,"dp_layout",return_value=LAYOUT), \
            patch.object(m.C,"alert",return_value=2) as alert, \
            patch.object(m.Paint,"save_location",return_value=None) as save, \
            patch.object(m.MDPTouchStage,"located",return_value=True), \
            patch.object(m.MDPTouchStage,"board_menu",return_value="practice") as menu, \
            patch.object(A,"NSOpenPanel") as panel:
        try:
            ctl.build()
            ctl.tick()
            ctl.screen.setFrame_display_(A.NSMakeRect(0,0,800,450),False)
            b = {**ctl.bar.buttons,**ctl.controls}
            pdf = ctl.deck
            empty = pdf.snapshot()
            click(b["steps"])
            assert ctl.cues.active and b["pen"].isHidden() and not b["stepFile"].isHidden()
            layout_sweep()
            click(b["stepFile"])
            assert pdf.steps.count==8 and not ctl.unsaved and not ctl.live
            size(1080,710,"Practice")
            assert ctl.thumb.page_index(pdf)==pdf.index
            click(b["stepNext"])
            assert pdf.steps.pages[0].shown==1
            assert ctl.key(124,True) and pdf.steps.pages[0].shown==1
            assert ctl.key(49,False) and pdf.steps.pages[0].shown==2
            assert ctl.key(123,False) and pdf.steps.pages[0].shown==1
            click(b["stepReset"])
            assert pdf.steps.pages[0].shown==0
            click(b["next"])
            assert pdf.index==1
            size(650,490,"Compact")
            size(1080,710,"Map")
            if out and style=="Light":
                ctl.live = LAYOUT
                ctl.refresh()
                pixels("Stations")
                ctl.live = None
                ctl.refresh()
                preview = m.D.Export(m.Worksheet(pdf),out/"worksheet.pdf")
                while not preview.step():
                    pass
            size(755,1140,"Portrait")
            size(1100,730)
            page = ctl.cues.page
            assert page is pdf.steps.pages[1] and len(page.boxes)==3
            drag((.13,.09),(.37,.27))
            assert len(page.boxes)==4 and not pdf.dirty and pdf.steps.dirty and ctl.unsaved
            assert pdf.snapshot()==empty and ctl.cues.selected==3
            drag((.37,.27),(.39,.29))
            assert page.boxes[3].right==39000
            click(b["stepEarlier"])
            assert page.boxes[2].right==39000
            size(1080,710,"Editing")
            click(b["stepDelete"])
            assert len(page.boxes)==3
            click(b["stepUndo"])
            assert len(page.boxes)==4
            click(b["stepClear"])
            assert not page.boxes
            click(b["stepUndo"])
            assert len(page.boxes)==4
            menu.return_value = "open"
            p = panel.openPanel.return_value
            p.runModal.return_value = A.NSModalResponseCancel
            click(b["stepFile"])
            assert ctl.unsaved
            ctl.open_doc(True)
            assert "讲解步骤" in alert.call_args.args[0] and ctl.deck is pdf
            menu.return_value = "save"
            path = Path(base)/("steps-"+style+".mdpsteps")
            save.return_value = str(path)
            click(b["stepFile"])
            assert not ctl.unsaved and path.is_file() and pdf.steps.count==9
            click(b["stepClear"])
            menu.return_value = "open"
            p.runModal.return_value = A.NSModalResponseOK
            p.URL.return_value = A.NSURL.fileURLWithPath_(str(path))
            click(b["stepFile"])
            assert "未保存的讲解框" in alert.call_args.args[0] and not page.boxes
            alert.return_value = 1
            click(b["stepFile"])
            assert pdf.steps.count==9 and not ctl.unsaved and pdf.index==0
            alert.return_value = 2
            save.reset_mock()
            click(b["save"])
            assert not save.called and not ctl.job
            for reply in (0,1):
                alert.return_value = reply
                dest = Path(base if not out else out)/f"lecture-{style}-{reply}.pdf"
                save.return_value = str(dest)
                click(b["save"])
                assert ctl.job and ("练习版" if reply==0 else "含答案") in save.call_args.args[0]
                assert isinstance(ctl.job.deck,m.Worksheet)==(reply==0)
                for _ in range(len(pdf)):
                    ctl.writePage_(ctl.writer)
                assert not ctl.job and dest.is_file() and len(m.D.Deck(dest))==len(pdf)
                assert "失败" not in ctl.note and not ctl.unsaved
            alert.reset_mock()
            ctl.live = LAYOUT
            ctl.refresh()
            layout_sweep()
            assert b["stepFile"].isHidden() and b["stepDelete"].isHidden()
            size(1080,710,"Live")
            covered = pixels("Audience")
            drag((.1,.1),(.22,.28))
            assert pdf.steps.count==9 and pixels()==covered
            click(b["stepNext"])
            first = pixels("First")
            assert first!=covered
            click(b["hold"])
            click(b["stepNext"])
            assert pixels()==first and ctl.held.pending[0][0]==2
            click(b["blank"])
            black = pixels()
            assert black!=first
            click(b["stepReset"])
            assert pixels()==black
            click(b["blank"])
            assert pixels()==first
            click(b["hold"])
            assert pixels()==covered
            for _ in range(3):
                click(b["stepNext"])
            plain = pixels("All")
            assert plain!=first and not b["stepNext"].isEnabled()
            click(b["stepReset"])
            assert covered==pixels()
            click(b["steps"])
            assert not ctl.cues.active and not b["pen"].isHidden()
            click(b["focus"])
            assert b["steps"].isHidden() and pixels()==covered
            click(b["focus"])
            click(b["notes"])
            assert ctl.deck.personal and b["steps"].isHidden()
            drag((.14,.4),(.86,.52))
            assert len(ctl.deck.board.strokes)==1 and pixels()==covered
            click(b["notes"])
            assert ctl.deck is pdf
            click(b["board"])
            assert ctl.deck.whiteboard
            ctl.live = None
            ctl.refresh()
            click(b["steps"])
            drag((.13,.22),(.39,.7))
            assert ctl.deck.steps.count==1
            save.return_value = str(Path(base)/("board-"+style+".mdpboard"))
            click(b["stepFile"])
            assert m.N.Notebook.load(save.return_value).steps.count==1
            click(b["board"])
            click(b["steps"])
            click(b["next"])
            assert ctl.cues.page is pdf.steps.pages[1]
            click(b["stepNext"])
            click(b["prev"])
            assert pdf.steps.pages[1].shown==1 and ctl.cues.page.shown==0
            ctl.input("begin",event(.155,.44))
            assert ctl.cues.drag
            ctl.windowDidResize_(None)
            assert not ctl.cues.drag
            ctl.suspend("sleep")
            assert not ctl.cues.active and not ctl.live and not ctl.is_visible
            assert not alert.called,alert.call_args
        finally:
            ctl.close()
    print("PASS",style,"· 20 layouts, step edits, plan & board files, held / blackout / note isolation")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as base:
        for style,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            check(base,out,style)
