#!/usr/bin/env python3
"""Hidden AppKit rendering and simulated ordering. No desktop access or input events."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from preview_extensions_ui import A,SDK,LAYOUT,click,render,validate_buttons,plugin
from preview_test_support import TABLET_PRIMARY
from selftest_touchtrace import fixture,ink_layout


def event(view,x,y,clicks=1):
    left,bottom,w,h = view.preview()
    p = view.convertPoint_toView_(A.NSMakePoint(left+w*x,bottom+h*y),None)
    e = Mock()
    e.locationInWindow.return_value = p
    e.clickCount.return_value = clicks
    e.scrollingDeltaY.return_value = 3.
    e.hasPreciseScrollingDeltas.return_value = False
    return e


def check_form(c):
    keys = ("compactLive","expand")
    for view,small in ((c.view,False),(c.small,True)):
        group = {k:b for k,b in c.buttons.items() if (k in keys)==small}
        validate_buttons(group,view)
        for bar in c.sliders:
            if bar.superview()==view:
                assert bar.accessibilityLabel() and A.NSContainsRect(view.bounds(),bar.frame())
                assert not any(A.NSIntersectsRect(bar.frame(),b.frame()) for b in group.values())


def fake_present(c,layout,mod):
    # Replace both windows before every action that could order a panel.
    fake,control = Mock(),Mock()
    fake.ignoresMouseEvents.return_value = True
    fake.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":20}
    fake.frame.return_value = A.NSMakeRect(*LAYOUT["screens"][1]["frame"])
    fake.isVisible.return_value = True
    control.isVisible.return_value = True
    with patch.object(c,"win",control), patch.object(c,"overlay",fake):
        c.set_layout(LAYOUT)
        layout.return_value = LAYOUT
        click(c.buttons["live"])
        assert c.live and c.is_visible and fake.orderFrontRegardless.call_count==1
        calls = [str(v) for v in fake.mock_calls]
        assert calls.index("call.setAlphaValue_(0.0)")<calls.index("call.orderFrontRegardless()")
        assert calls.index("call.orderFrontRegardless()")<calls.index("call.setAlphaValue_(0.56)")
        fake.setIgnoresMouseEvents_.assert_not_called()
        fake.makeKeyAndOrderFront_.assert_not_called()
        click(c.buttons["compactLive"])
        assert not c.live
        click(c.buttons["compactLive"])
        assert c.live
        fake.frame.return_value = A.NSMakeRect(0,0,1704,1136)
        c.tick()
        assert not c.live
        fake.setAlphaValue_.assert_called_with(0.)
        click(c.buttons["live"])
        assert not c.live
        layout.return_value = TABLET_PRIMARY
        c.tick()
        click(c.buttons["live"])
        assert c.live and c.surface.area==(0,73,1704,1033)
        fake.setFrame_display_.assert_called_with(A.NSMakeRect(0,0,1704,1136),False)
        layout.return_value = LAYOUT
        c.tick()
        assert not c.live
        fake.setAlphaValue_.assert_called_with(0.)
        fake.frame.return_value = A.NSMakeRect(*LAYOUT["screens"][1]["frame"])
        fake.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":1}
        click(c.buttons["live"])
        assert not c.live
        fake.screen.return_value.deviceDescription.return_value = {"NSScreenNumber":20}
        layout.side_effect = [LAYOUT,None]
        click(c.buttons["live"])
        assert not c.live
        fake.setAlphaValue_.assert_called_with(0.)
        layout.side_effect = None
        layout.return_value = LAYOUT
        click(c.buttons["live"])
        assert c.live
        pen_layout,_ = ink_layout(0,90,80,(0,0,1024,768))
        layout.return_value = pen_layout
        c.tick()
        assert not c.live and c.surface.pen and not c.buttons["area"].isEnabled()
        click(c.buttons["live"])
        assert c.live
        click(c.buttons["flip"])
        original = c.pose
        layout.return_value,_ = ink_layout(0,90,80,(0,0,1024,768),4,(.3,.8))
        count = fake.orderFrontRegardless.call_count
        c.tick()
        assert c.live and c.pose==original and c.surface.level==4 and "4×" in c.caption()
        assert fake.orderFrontRegardless.call_count==count
        click(c.buttons["undo"])
        assert c.surface.level==4 and c.surface==c.target and not c.pose.flip
        layout.return_value=pen_layout
        c.tick()
        assert c.live and c.surface.level==1
        layout.return_value=dict(pen_layout,pen_area=dict(pen_layout["pen_area"],session=2))
        c.tick()
        assert not c.live and not c.history
        click(c.buttons["live"])
        assert c.live
        layout.return_value = None
        c.tick()
        assert not c.live and not c.buttons["live"].isEnabled()
        layout.return_value = LAYOUT
        c.tick()
        assert not c.live
        click(c.buttons["live"])
        c.suspend("display")
        assert not c.live and c.image is mod.I.DEMO and not c.layout
        control.orderOut_.assert_called()


def exercise(mod,out,style,folder):
    c = mod.create()
    with patch.object(SDK,"dp_layout",return_value=None) as layout, \
            patch.object(mod.C,"alert") as alert,patch.object(A,"NSOpenPanel") as opened:
        try:
            c.build()
            assert not c.win.isVisible() and not c.overlay.isVisible()
            assert c.overlay.ignoresMouseEvents() and c.overlay.alphaValue()==0.
            assert not c.overlay.isOpaque() and not c.overlay.hasShadow()
            assert c.overlay.styleMask()&A.NSWindowStyleMaskNonactivatingPanel
            assert not c.overlay.canBecomeKeyWindow()
            check_form(c)
            v,b = c.canvas,c.buttons
            assert not b["live"].isEnabled()
            render(c.view,out,"touchtraceOffline"+style)
            c.set_layout(LAYOUT)
            assert b["live"].isEnabled()
            render(c.view,out,"touchtrace"+style)
            v.mouseDown_(event(v,.12,.35))
            v.mouseDragged_(event(v,.31,.40))
            v.mouseUp_(event(v,.31,.40))
            assert c.pose.cx>.68 and c.pose.cy>.55
            click(b["undo"])
            assert c.pose==mod.G.Pose()
            click(b["area"])
            assert not b["live"].isEnabled()
            v.mouseDown_(event(v,.12,.19))
            v.mouseDragged_(event(v,.81,.85))
            render(c.view,out,"touchtraceChoosing"+style)
            v.mouseUp_(event(v,.81,.85))
            assert c.surface.area==(204,216,1176,750),c.surface
            click(b["grid"])
            click(b["flip"])
            c.sliders[0].setIntegerValue_(71)
            c.adjust_(c.sliders[0])
            v.scrollWheel_(event(v,.45,.40))
            assert c.pose.zoom==115 and c.pose.flip and c.grid and c.opacity==71
            render(c.view,out,"touchtraceArea"+style)
            click(b["rotate"])
            assert c.pose.angle==90
            click(b["reset"])
            assert c.pose.zoom==100 and c.pose.flip and c.pose.angle==90
            click(b["area"])
            assert c.surface==c.target
            click(b["small"])
            assert c.compact and c.win.contentView()==c.small and c.sliders[2].integerValue()==71
            check_form(c)
            c.sliders[2].setIntegerValue_(56)
            c.adjust_(c.sliders[2])
            render(c.small,out,"touchtraceCompact"+style)
            click(b["expand"])
            assert not c.compact and c.win.contentView()==c.view and c.sliders[0].integerValue()==56
            check_form(c)
            for n in range(42):
                click(b["rotate"])
            assert len(c.history)==30
            click(b["demo"])
            assert not c.history
            sheet = opened.openPanel.return_value
            source = Path(folder)/"synthetic-private-artwork.png"
            source.write_bytes(fixture())
            sheet.URL.return_value.path.return_value = str(source)
            sheet.URL.return_value.isFileURL.return_value = True
            sheet.runModal.return_value = A.NSModalResponseOK
            click(b["open"])
            image = c.image
            assert image.pixels and not c.live and not c.choosing
            assert source.name not in c.win.title() and source.name not in c.image.label
            source.write_bytes(b"not an image")
            click(b["open"])
            assert alert.call_count==1 and c.image is image
            sheet.runModal.return_value = A.NSModalResponseCancel
            click(b["open"])
            assert c.image is image and alert.call_count==1
            # The actual, hidden passive layer can paint without ever ordering a window.
            c.overlay.setFrame_display_(A.NSMakeRect(0,0,1704,1136),False)
            c.live = True
            render(c.overlay.contentView(),None,"layer")
            c.live = False
            click(b["demo"])
            pen_layout,_ = ink_layout(0,0,80,(32,44,1100,640))
            c.set_layout(pen_layout)
            assert not b["area"].isEnabled() and c.surface.pen
            render(c.view,out,"touchtracePen"+style)
            focus,_ = ink_layout(0,0,80,(32,44,1100,640),2,(.4,.32))
            c.set_layout(focus)
            render(c.view,out,"touchtraceFocus"+style)
            c.set_layout(dict(LAYOUT,mirrored=True,drawing=1))
            assert not b["live"].isEnabled()
            fake_present(c,layout,mod)
            assert not c.overlay.isVisible() and not c.win.isVisible()
        finally:
            c.close()
    print("PASS TouchTrace",style,"· preview, adjustments, import, pen area, ordering and unplug")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    app = A.NSApplication.sharedApplication()
    with tempfile.TemporaryDirectory() as root:
        mod = plugin("touchtrace",root)
        for title,style in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            exercise(mod,args.out,title,root)


if __name__=="__main__":
    main()
