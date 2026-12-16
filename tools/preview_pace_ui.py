"""Use a deterministic clock and hidden presenter/audience. No actual broadcast or clipboard."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,plugin,render,validate_buttons


def run(root,out,tag):
    m = plugin("touchstage",root)
    c = m.create()
    now = [0.]
    c.clock = m.S.Timer(lambda:now[0])
    fake = Mock()
    publish = m.PaceUI.publish
    def copied(value):
        publish(value,fake)
    def advance(s):
        now[0] += s
        c.tick()
    def draw(name):
        if c.review:
            validate_buttons(c.review.buttons,c.review.view)
        render(c.view,out,name+tag)
    def picture():
        rep = render(c.audience,None,"audience")
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    with (patch.object(SDK,"dp_layout",return_value=LAYOUT) as screens,
          patch.object(m.MDPTouchStage,"located",return_value=True),
          patch.object(m.PaceUI,"publish",side_effect=copied),
          patch.object(m.C,"alert",return_value=2) as alert):
        try:
            c.build()
            c.tick()
            c.screen.setFrame_display_(m.C.R(0,0,800,450),False)
            b,s = c.controls,c.pace
            validate_buttons(b,c.view)
            click(b["pace"])
            assert c.review and not c.clock.running
            k = c.review.buttons
            assert not k["new"].isEnabled() and not k["copy"].isEnabled()
            draw("empty")
            click(k["plus5"])
            assert s.minutes==5 and s.display(0)==("余 05:00",None)
            assert c.key(53,False) and not c.review
            click(b["time"])
            advance(76)
            click(b["next"])
            advance(148)
            click(b["next"])
            advance(110)
            click(b["pace"])
            assert not c.clock.running and s.total()==334
            assert not c.live and s.display(c.clock.elapsed())==("超时 00:34","late")
            assert not fake.writeObjects_.called
            assert [r.current.seconds for r in c.review.rows]==[76,148,110]
            click(c.review.buttons["new"])
            assert s.total(True)==334 and s.total()==0
            assert c.key(123,False) and c.deck.index==2
            c.go(0)
            assert c.deck.index==2
            click(c.review.buttons["back"])
            c.go(0)
            c.live = LAYOUT
            c.refresh()
            assert not b["pace"].isEnabled()
            original = picture()
            click(b["time"])
            advance(62)
            assert picture()==original
            click(b["hold"])
            advance(12)
            click(b["next"])
            assert c.output().index==0 and c.deck.index==1
            assert picture()==original
            advance(16)
            click(b["blank"])
            black = picture()
            assert black!=original
            advance(20)
            click(b["blank"])
            assert original==picture()
            advance(5)
            click(b["hold"])
            assert picture()!=original
            click(b["notes"])
            advance(80)
            click(b["notes"])
            advance(38)
            click(b["next"])
            advance(65)
            assert s.display(c.clock.elapsed())==("余 00:02","soon")
            draw("countdown")
            advance(20)
            assert s.display(c.clock.elapsed())==("超时 00:18","late")
            draw("overtime")
            c.stop()
            assert not c.clock.running and s.total()==318 and b["pace"].isEnabled()
            click(b["pace"])
            assert c.review
            k = c.review.buttons
            assert s.current=={("PDF",1):m.Pace.Use(95,2,33),("PDF",2):m.Pace.Use(118,1,0),
                               ("PDF",3):m.Pace.Use(85,1,0),m.Pace.BLACK:m.Pace.Use(20,1,0)}
            draw("review")
            click(k["sort"])
            assert c.review.rows[0].key==("PDF",2)
            draw("rank")
            click(k["copy"])
            text = str(fake.writeObjects_.call_args[0][0][0].stringForType_(A.NSPasteboardTypeString))
            assert "95.00\t2\t33.00\t76.00" in text and "318.00" in text
            assert "334.00" in text and "练习" not in text and "practice" not in text
            fake.prepareForNewContentsWithOptions_.assert_called_once_with(A.NSPasteboardContentsCurrentHostOnly)
            click(k["pick0"])
            click(k["pick2"])
            assert c.review.selected==[1,2]
            click(k["pick2"])
            click(k["pick1"])
            assert c.review.selected==[1,0]
            draw("picked")
            click(k["replay"])
            assert not c.review and c.atlas.model.editing and c.atlas.model.draft==(1,0)
            assert not c.deck.order and not c.clock.running
            click(c.atlas.buttons["back"])
            assert not c.deck.order and not c.atlas
            click(b["pace"])
            k = c.review.buttons
            click(k["pick2"])
            click(k["pick0"])
            click(k["replay"])
            assert not c.deck.order and c.atlas.model.draft==(1,0)
            while c.atlas.timer:
                c.atlasTick_(c.atlas.timer)
            draw("playlist")
            click(c.atlas.buttons["run"])
            assert c.deck.order==(1,0) and c.deck.index==1 and not c.clock.running
            click(b["pace"])
            k = c.review.buttons
            with patch.object(m.PaceUI,"publish",side_effect=OSError):
                click(k["copy"])
                assert "没有复制" in c.review.message
            click(k["sort"])
            for w,h in ((650,490),(760,950),(1580,926),(890,564),(830,490)):
                c.win.setContentSize_(A.NSMakeSize(w,h))
                c.arrange()
                draw("compact"+str(w))
            c.win.setContentSize_(A.NSMakeSize(650,490))
            c.arrange()
            for i in range(4,321):
                s.previous[("PDF",i)] = m.Pace.Use(100+i,1,0)
            c.review.refresh()
            click(k["next"])
            assert c.review.page==1
            assert c.key(116,False) and c.review.page==0
            click(k["off"])
            assert not s.minutes
            c.windowWillMiniaturize_(None)
            assert not c.review
            click(b["board"])
            click(b["reset"])
            click(b["time"])
            advance(44)
            click(b["next"])
            advance(73)
            c.live = LAYOUT
            c.refresh()
            screens.return_value = None
            advance(13)
            assert not c.live and not c.clock.running and not c.review
            assert s.current=={("白板",1):m.Pace.Use(44,1,0),("白板",2):m.Pace.Use(86,1,0)}
            click(b["pace"])
            c.hide()
            assert not c.review
            alert.assert_not_called()
        finally:
            c.close()
            assert not c.pace.current and not c.pace.previous
    print("PASS",tag,"two rounds, pause, held and blank frames, private notes, audience pixels, exit")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    out = p.parse_args().out
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    with tempfile.TemporaryDirectory() as root:
        for tag,name in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(name))
            run(root,out,tag)


if __name__=="__main__":
    main()
