#!/usr/bin/env python3
"""TouchCanvas design/dispatch smoke test. Operates on an isolated note library."""
import math

from pathlib import Path
import sys
import tempfile

import AppKit as A
import Quartz as Q

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / 'src')]
from touchcanvas_plugin import design as D
from touchcanvas_plugin.model import Library, Sample, Stroke
from touchcanvas_plugin.render import export_note
from touchcanvas_plugin.window import TouchController


def send(button):
    target, action = button.target(), button.action()
    assert target is not None and action is not None
    assert A.NSApplication.sharedApplication().sendAction_to_from_(action, target, button), action


def rows(panel):
    return {v.command: v for v in panel.subviews() if hasattr(v, 'command')}


def capture(view, path):
    bounds = view.bounds()
    bitmap = view.bitmapImageRepForCachingDisplayInRect_(bounds)
    assert bitmap is not None, path
    view.cacheDisplayInRect_toBitmapImageRep_(bounds, bitmap)
    png = bitmap.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    if path:
        assert png.writeToFile_atomically_(str(path), True), path
    return bytes(png)


def verify(c):
    assert c.warning_button.isHidden()
    assert c.drawer.isHidden()
    assert not hasattr(c, 'width_slider')
    for kind in ('mouse', 'pen'):
        send(c.mode)
        menu = c.popover.contentViewController().view()
        assert c._panel_key == 'mode' and set(rows(menu)) == {('mode', 'pen'), ('mode', 'mouse')}
        send(rows(menu)['mode', kind])
        assert c.view.mode == kind and c.popover is None
    send(c.tool_buttons['highlighter'])
    assert c.view.tool == 'highlighter' and c.popover is None
    send(c.tool_buttons['highlighter'])
    assert c._panel_key == 'brush'
    before = capture(c.brush_preview, None)
    for key, value in (('width', 14.), ('opacity', 55.)):
        metric, slider = c.brush_metrics[key]
        assert slider.frame().size.height >= 44
        slider.setDoubleValue_(value)
        send(slider)
    assert c.brush_preview.stroke.opacity == .55 and c.view.width == 14
    assert before != capture(c.brush_preview, None)
    c.dismiss_panel()
    send(c.swatches['#1F6FEB'])
    assert c.view.color == '#1F6FEB' and c.swatches['#1F6FEB'].selected
    send(c.tool_buttons['eraser'])
    send(c.tool_buttons['eraser'])
    assert not c.brush_metrics['opacity'][1].isEnabled()
    c.dismiss_panel()
    send(c.tool_buttons['highlighter'])
    assert c.view.width == 14 and c.view.opacity == .55
    send(c.more_button)
    assert all('手指书写' not in row.label for row in rows(c.popover.contentViewController().view()).values())
    send(rows(c.popover.contentViewController().view())['submenu', 'paper'])
    send(rows(c.popover.contentViewController().view())['paper', 'dots'])
    assert c.lib.page.paper == 'dots'
    send(c.more_button)
    send(rows(c.popover.contentViewController().view())['submenu', 'size'])
    send(rows(c.popover.contentViewController().view())['size', 'free'])
    assert c.lib.page.size == 'free' and c.lib.page.dimensions[0] > 1000
    assert c.lib.view[0] == 1
    dims = c.lib.page.dimensions
    c.lib.add_stroke(Stroke('fountain', '#262839', 12, [Sample(700, 80, .8)], opacity=.55))
    png, pdf = Path(c.root)/'free.png', Path(c.root)/'free.pdf'
    export_note(c.lib.note, png, 'png', include_paper=False, scale=1)
    export_note(c.lib.note, pdf, 'pdf')
    image = A.NSBitmapImageRep.imageRepWithData_(A.NSData.dataWithContentsOfFile_(str(png)))
    assert (image.pixelsWide(), image.pixelsHigh()) == dims
    assert abs(image.colorAtX_y_(700, 80).alphaComponent() - .55) < .015
    doc = Q.CGPDFDocumentCreateWithURL(A.NSURL.fileURLWithPath_(str(pdf)))
    media = Q.CGPDFPageGetBoxRect(Q.CGPDFDocumentGetPage(doc, 1), Q.kCGPDFMediaBox)
    assert (media.size.width, media.size.height) == dims
    for width, height in ((720, 520), (920, 600), (1080, 760), (1400, 820)):
        c.win.setContentSize_(A.NSMakeSize(width, height))
        c.layout()
        assert c.lib.page.dimensions[0] >= dims[0]
        assert not A.NSIntersectsRect(c.brush_bar.frame(), c.page_pill.frame())
        assert not A.NSIntersectsRect(c.brush_bar.frame(), c.zoom_pill.frame())
        for container in (c.caption, c.brush_bar, c.page_pill, c.zoom_pill):
            for button in (b for b in container.subviews() if isinstance(b, D.Control) and not b.isHidden()):
                f = button.frame()
                assert f.size.width >= 44 and f.size.height >= 44, button.label
                assert A.NSContainsRect(container.bounds(), f), button.label
                if button.isEnabled():
                    for x, y in ((2, 2), (f.size.width-2, f.size.height-2)):
                        point = container.convertPoint_toView_(A.NSPoint(f.origin.x+x, f.origin.y+y), c.body)
                        assert c.body.hitTest_(point) == button, (button.label, point)
        p = c.canvas.convertPoint_fromView_(A.NSPoint(A.NSMidX(c.brush_bar.frame()),
                                                      A.NSMidY(c.brush_bar.frame())), c.body)
        assert not c._contact_on_canvas(p.x, p.y)
    send(c.drawer_button)
    assert not c.drawer.isHidden() and c.drawer_button.selected
    assert c.note_thumbnail(c.lib.note).size().width > 0
    c.changed()
    assert c.save()
    c.win.close()
    assert c.win is None and c._poll is None
    c.build()
    assert c.win is not None and c._poll.isValid()
    assert Library(c.root).page.strokes[0].opacity == .55
    print('PASS: AppKit dispatch, mode/parameters, pressure ink export, free size, compact controls, close/rebuild')


def previews(c, destination):
    c.win.setContentSize_(A.NSMakeSize(1080, 700))
    c.lib.create('随手记')
    c.lib.set_size('free', c._free_dimensions())
    c.lib.set_paper('dots')
    for tool, hue, width, start, y, length, rise in (
            ('fountain', '#262839', 7, 88, 104, 422, 22),
            ('highlighter', '#F9A825', 18, 88, 142, 265, 2),
            ('ballpoint', '#4B69AD', 3.4, 128, 252, 322, 28),
            ('fountain', '#262839', 9, 132, 360, 552, 37)):
        points = [Sample(start+length*i/88, y+rise*math.sin(i/88*math.tau),
                         .50+.42*math.sin(i/88*math.pi)) for i in range(89)]
        c.lib.add_stroke(Stroke(tool, hue, width, points))
    for x in (596, 764):
        pts = [Sample(x+dx, 182+dy) for dx, dy in ((0,0),(124,0),(123,65),(1,65),(0,0))]
        c.lib.add_stroke(Stroke('ballpoint', '#4B69AD', 2.6, pts))
    c.lib.add_stroke(Stroke('ballpoint', '#4B69AD', 2.6, [Sample(x,y) for x,y in
                         ((729,214),(755,214),(746,207),(755,214),(746,221))]))
    c.view.set_brush('fountain', '#111111', 6.2, .85)
    c.drawer_open = False
    c.drawer.setHidden_(True)
    c.drawer_button.set_selected(False)
    c.canvas.fit_page()
    c.layout()
    c.refresh()
    for label, app_theme in (('light', A.NSAppearanceNameAqua), ('dark', A.NSAppearanceNameDarkAqua)):
        appearance = A.NSAppearance.appearanceNamed_(app_theme)
        c.win.setAppearance_(appearance)
        c.body.setAppearance_(appearance)
        c.canvas.setNeedsDisplay_(True)
        capture(c.body, destination/f'TouchCanvas-{label}.png')
        panel = c.brush_panel()
        panel.setAppearance_(appearance)
        capture(panel, destination/f'TouchCanvas-brush-{label}.png')
        modes = c.option_panel('输入模式', c.mode_options())
        modes.setAppearance_(appearance)
        capture(modes, destination/f'TouchCanvas-modes-{label}.png')
    c.win.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameAqua))
    c.body.setAppearance_(c.win.effectiveAppearance())
    c.onToggleDrawer_(None)
    capture(c.body, destination/'TouchCanvas-library.png')
    print('Renders:', destination)


def main():
    A.NSApplication.sharedApplication()
    with tempfile.TemporaryDirectory() as folder:
        c = TouchController(data_root=folder)
        c.build()
        verify(c)
        if len(sys.argv) > 1:
            dest = Path(sys.argv[1])
            dest.mkdir(parents=True, exist_ok=True)
            previews(c, dest)
        c.close()


if __name__ == '__main__':
    main()
