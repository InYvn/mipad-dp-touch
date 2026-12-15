#!/usr/bin/env python3
"""Exercise a hidden presenter, independent audience and in-memory page overview."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import patch

from preview_extensions_ui import A,SDK,LAYOUT,plugin,render,validate_buttons,click
from selftest_touchstage import fixture


def check(root,out,style):
    m = plugin("touchstage",root)
    ctl = m.create()
    def picture(view):
        rep = render(view,None,"proof")
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    def capture(name):
        return render(ctl.view,out,"atlas"+name+style)
    def layout(dim):
        ctl.win.setContentSize_(A.NSMakeSize(*dim))
        ctl.arrange()
        ctl.refresh()
    def settle():
        sheet = ctl.atlas
        limit = 13
        while sheet.timer:
            ctl.atlasTick_(sheet.timer)
            limit -= 1
            assert limit>0
        check_buttons(sheet)
        assert not sheet.pending and len(sheet.cache)==len(sheet.model.visible)<=12
        assert all(b.picture and not b.failed for b in sheet.cards if not b.isHidden())
        return sheet
    def check_buttons(sheet):
        items = {**sheet.buttons,**{i:b for i,b in enumerate(sheet.cards)}}
        validate_buttons(items,sheet.view)
        for field in (sheet.number,sheet.sequence):
            if field.isHidden():
                continue
            assert A.NSContainsRect(sheet.view.bounds(),field.frame())
            for key,b in items.items():
                assert b.isHidden() or not A.NSIntersectsRect(field.frame(),b.frame()),(field.frame(),key,b.frame())
        assert not any(b.isFlipped() for b in sheet.cards)
    def open_sheet():
        click(b["pages"])
        assert ctl.atlas
        return settle()
    def look(sheet,page):
        button = next(x for x in sheet.cards if not x.isHidden() and x.tag()==page-1)
        click(button)
    with (patch.object(SDK,"dp_layout",return_value=LAYOUT) as screens,
          patch.object(m.MDPTouchStage,"located",return_value=True),
          patch.object(m.Paint,"save_location",return_value=None) as save,
          patch.object(m.C,"alert",return_value=2) as alert):
        try:
            ctl.build()
            ctl.tick()
            ctl.screen.setFrame_display_(A.NSMakeRect(0,0,800,450),False)
            b = {**ctl.bar.buttons,**ctl.controls}
            pdf = ctl.deck
            pdf.board.begin(m.I.Pen(),pdf.sizes[0],(46,71),.5,0)
            pdf.board.move((85,87),.7,.2)
            pdf.board.end()
            ctl.notes = m.Notes.Notes(pdf)
            ctl.notes.boards[1].strokes = pdf.board.strokes
            ctl.refresh()
            ctl.live = LAYOUT
            ctl.refresh()
            before = picture(ctl.audience)
            layout((895,612))
            a = open_sheet()
            v = a.buttons
            assert a.model.selected==0
            for form in (m.V.MIN_SIZE,(744,1080),(795,520),(840,500),(1698,1090),(890,574)):
                layout(form)
                settle()
                assert picture(ctl.audience)==before
            capture("Intro")
            click(v["private"])
            settle()
            assert a.model.visible==(1,)
            assert picture(ctl.audience)==before
            click(v["marks"])
            settle()
            assert a.model.visible==(0,)
            click(v["all"])
            settle()
            look(a,3)
            click(b["next"])
            assert not ctl.key(124,False)
            assert pdf.index==0 and picture(ctl.audience)==before
            click(v["edit"])
            look(a,3)
            look(a,1)
            click(v["list"])
            settle()
            assert a.model.draft==(2,0)
            check_buttons(a)
            capture("Playlist")
            click(v["left"])
            assert a.model.draft==(0,2)
            click(v["undo"])
            assert a.model.draft==(2,0)
            click(v["remove"])
            assert a.model.draft==(2,)
            click(v["undo"])
            assert a.model.draft==(2,0)
            a.sequence.setStringValue_("1,2,1")
            click(v["read"])
            assert a.problem and a.model.draft==(2,0)
            click(v["run"])
            assert ctl.atlas and a.problem and not pdf.order and picture(ctl.audience)==before
            a.sequence.setStringValue_("３， １")
            click(v["read"])
            assert a.model.draft==(2,0)
            assert not a.problem
            click(v["run"])
            assert pdf.order==(2,0) and pdf.index==2 and not ctl.atlas and not a.cache
            assert all(tile.picture is None for tile in a.cards)
            assert not b["prev"].isEnabled() and b["next"].isEnabled()
            assert ctl.thumb.page_index(pdf)==0
            page3 = picture(ctl.audience)
            assert page3!=before
            capture("Play")
            click(b["next"])
            assert pdf.index==0 and not b["next"].isEnabled() and ctl.thumb.isHidden()
            assert picture(ctl.audience)==before
            assert ctl.key(123,False)
            assert pdf.index==2
            ctl.hands.apply({"command":"next"})
            assert pdf.index==0
            ctl.hands.apply({"command":"next"})
            assert pdf.index==0
            ctl.go(1)
            assert pdf.index==0
            ctl.hands.apply({"command":"prev"})
            assert pdf.index==2
            click(b["hold"])
            a = open_sheet()
            assert a.model.visible==(2,0)
            a.number.setStringValue_("2")
            click(a.buttons["locate"])
            assert a.model.selected==1 and not a.buttons["jump"].isEnabled()
            look(a,1)
            click(a.buttons["jump"])
            assert pdf.index==0 and picture(ctl.audience)==page3
            click(b["hold"])
            assert picture(ctl.audience)==before
            click(b["blank"])
            black = picture(ctl.audience)
            click(b["notes"])
            a = open_sheet()
            look(a,3)
            click(a.buttons["jump"])
            assert ctl.deck.personal and pdf.index==2 and picture(ctl.audience)==black
            click(b["blank"])
            assert picture(ctl.audience)==page3
            click(b["notes"])
            ctl.live = None
            ctl.refresh()
            # A subset PDF must preserve the missing page's original dirty state.
            path = Path(root)/("order"+style+".pdf")
            save.return_value = path
            click(b["save"])
            assert ctl.job.order==(2,0) and "2 页" in save.call_args.args[2]
            while ctl.writer:
                ctl.writePage_(ctl.writer)
            assert len(m.D.Deck(path))==2 and pdf.dirty
            click(b["board"])
            assert ctl.deck.whiteboard and not ctl.deck.order
            board = ctl.deck
            for _ in range(33):
                board.insert()
            ctl.refresh()
            a = open_sheet()
            assert 1<=len(a.cache)<=12
            click(a.buttons["prev"])
            old = a.timer
            click(a.buttons["prev"])
            stale = a.pending[:]
            ctl.atlasTick_(old)
            assert a.pending==stale
            settle()
            assert ctl.key(121,False)
            settle()
            for dim in ((650,490),(690,1024),(820,780),(1664,1080)):
                layout(dim)
                settle()
            click(a.buttons["edit"])
            a.sequence.setStringValue_("34, 5-8, 3")
            click(a.buttons["read"])
            settle()
            click(a.buttons["run"])
            assert board.index==33 and b["next"].isEnabled()
            assert not ctl.can_append() and not b["demo"].isEnabled()
            click(b["next"])
            assert board.index==4
            click(b["board"])
            assert ctl.deck is pdf and pdf.order==(2,0)
            a = open_sheet()
            click(a.buttons["release"])
            assert not pdf.order and pdf.index==2
            a = open_sheet()
            click(a.buttons["edit"])
            look(a,1)
            assert ctl.key(53,False)
            assert not ctl.atlas and not pdf.order and pdf.index==2
            long = Path(root)/"long.pdf"
            long.write_bytes(fixture((0,90,180,270)*125))
            ctl.deck = large = m.D.Deck(long)
            ctl.notes = None
            layout((1640,1000))
            a = open_sheet()
            assert len(a.model.visible)==12
            assert len(a.cache)==12
            a.number.setStringValue_("500")
            click(a.buttons["locate"])
            settle()
            assert a.model.selected==499 and len(a.cache)==8
            click(a.buttons["edit"])
            a.sequence.setStringValue_("499, 21, 7-12")
            click(a.buttons["read"])
            settle()
            click(a.buttons["run"])
            assert large.index==498 and large.order==(498,20,6,7,8,9,10,11)
            assert ctl.thumb.page_index(large)==20
            assert ctl.key(121,False) and large.index==20
            assert not ctl.key(47,False)
            click(b["pages"])
            stale = ctl.atlas
            timer = stale.timer
            ctl.hide()
            assert not ctl.atlas and not timer.isValid() and not stale.cache
            ctl.atlasTick_(timer)
            assert not ctl.live
            alert.assert_not_called()
        finally:
            ctl.close()
    print("PASS",style,"overview filters, audience separation, ordered export, 34 boards, 500-page deck and disposal")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as td:
        for title,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            check(td,args.out,title)


if __name__=="__main__":
    main()
