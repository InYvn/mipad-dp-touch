#!/usr/bin/env python3
"""Off-screen AppKit checks. No live accessibility, Open panel or user content."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

from preview_test_support import plugin, LAYOUT
import AppKit as A
import dptouch_sdk as SDK


def click(button):
    assert button.isEnabled(), button.identifier()
    name = str(button.action()).replace(":", "_")
    getattr(button.target(), name)(button)


def render(view, folder, name, *, rect=None):
    rect = rect or view.bounds()
    rep = view.bitmapImageRepForCachingDisplayInRect_(rect)
    view.cacheDisplayInRect_toBitmapImageRep_(rect, rep)
    assert rep and rep.pixelsWide() > 0 and rep.pixelsHigh() > 0
    if folder:
        folder.mkdir(exist_ok=True, parents=True)
        (folder / (name+".png")).write_bytes(bytes(
            rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})))
    assert not view.window().isVisible()
    return rep


def validate_buttons(controls, view):
    values = [v for v in controls.values() if not v.isHidden()]
    for i, b in enumerate(values):
        assert b.accessibilityLabel() and b.action() and b.target() is not None
        assert A.NSContainsRect(view.bounds(), b.frame()), (b.identifier(), b.frame(), view.bounds())
        assert b.frame().size.height >= 30, b.identifier()
        for other in values[:i]:
            assert not A.NSIntersectsRect(other.frame(), b.frame()), (b.identifier(), other.identifier())


def port(base, out, suffix):
    mod = plugin("touchport", base)
    process = mod.W.App(771, 173., "预览")
    window = Mock(app=process)
    window.read.return_value = (16, 66, 1240, 712)
    def put(attr, data):
        current = window.read.return_value
        window.read.return_value = current[:2]+data if attr == "size" else data+current[2:]
    window.write.side_effect = put
    ctl = mod.create()
    with patch.object(SDK, "dp_layout", return_value=LAYOUT) as layout, \
            patch.object(mod.W, "front", return_value=process) as front, \
            patch.object(mod.W, "Window", return_value=window) as select:
        try:
            ctl.build()
            assert not ctl.is_visible
            ctl.tick()
            b = ctl.controls
            validate_buttons(b, ctl.view)
            assert not b["undo"].isEnabled()
            click(b["left"])
            for _ in range(5):
                ctl.advance_(ctl.timer)
            assert ctl.task is None and ctl.timer is None
            assert window.read() == (-1704, -210, 848, 1110)
            assert b["undo"].isEnabled() and ctl.history
            render(ctl.view, out, "touchport"+suffix)
            click(b["undo"])
            for _ in range(5):
                ctl.advance_(ctl.timer)
            assert window.read() == (16, 66, 1240, 712) and not ctl.history
            front.return_value = mod.W.App(772, 183., "新应用")
            click(b["right"])
            assert select.call_count == 1 and not ctl.task
            layout.return_value = dict(LAYOUT, mirrored=True)
            ctl.tick()
            assert not b["left"].isEnabled()
            ctl.suspend("display")
            assert not ctl.is_visible
        finally:
            ctl.close()
    print("PASS", "TouchPort", suffix)


def ink(base, out, suffix):
    mod = plugin("touchink", base)
    ctl = mod.create()
    with patch.object(SDK, "dp_layout", return_value=LAYOUT) as layout, \
            patch.object(mod.C, "alert", return_value=1) as alert, \
            patch.object(mod.Paint, "save_location", return_value=None) as save:
        try:
            ctl.build()
            ctl.layout = ctl.saved_layout = LAYOUT
            assert not ctl.is_visible
            controls = ctl.bar.buttons
            for width in (600, 960):
                ctl.place(dict(visible=(0,0,width,540)), resize=True)
                validate_buttons(controls, ctl.strip)
            render(ctl.strip,out,"touchink"+suffix)
            assert not controls["save"].isEnabled()
            def event(x,y):
                e = Mock()
                e.locationInWindow.return_value = ctl.layer.convertPoint_toView_(A.NSMakePoint(x,y),None)
                e.subtype.return_value = 0
                return e
            ctl.input("begin",event(60,40))
            ctl.input("move",event(430,310))
            ctl.input("end",event(430,310))
            assert len(ctl.board.strokes)==1 and controls["save"].isEnabled()
            click(controls["marker"])
            assert ctl.bar.pen.tool == "marker"
            ctl.input("begin",event(100,100))
            ctl.input("move",event(500,100))
            ctl.input("end",event(500,100))
            assert len(ctl.board.strokes)==2
            click(controls["pass"])
            assert ctl.passing and ctl.overlay.ignoresMouseEvents()
            ctl.input("begin",event(88,11))
            assert ctl.board.tool is None
            click(controls["undo"])
            assert len(ctl.board.strokes)==1 and ctl.overlay.ignoresMouseEvents()
            click(controls["redo"])
            assert len(ctl.board.strokes)==2
            click(controls["pen"])
            assert not ctl.passing and not ctl.overlay.ignoresMouseEvents()
            click(controls["dock"])
            assert ctl.top
            render(ctl.layer, None,"inkLayer")
            click(controls["laser"])
            ctl.input("begin",event(89,22))
            ctl.input("end",event(89,22))
            assert ctl.timer
            layout.return_value=None
            ctl.tick()
            assert ctl.overlay.ignoresMouseEvents() and not ctl.timer and not ctl.layout
            assert len(ctl.board.strokes)==2
            ctl.export()
            save.assert_called_once()
            assert not ctl.is_visible
            layout.return_value=dict(LAYOUT,mirrored=True,drawing=1)
            ctl.show()
            alert.assert_called_once()
            assert not ctl.is_visible and not ctl.layout
            assert ctl.overlay.ignoresMouseEvents()
        finally:
            ctl.close()
    print("PASS", "TouchInk", suffix)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    app = A.NSApplication.sharedApplication()
    with tempfile.TemporaryDirectory() as base:
        for title, style in (("Light", A.NSAppearanceNameAqua), ("Dark", A.NSAppearanceNameDarkAqua)):
            app.setAppearance_(A.NSAppearance.appearanceNamed_(style))
            port(base, args.out, title)
            ink(base, args.out, title)


if __name__ == "__main__":
    main()
