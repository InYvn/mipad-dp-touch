#!/usr/bin/env python3
"""Offline AppKit workbench regression checks. Optional output directory for 2× PNGs."""
import os
import sys
from pathlib import Path
from unittest.mock import patch

import AppKit as A

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_host as HOST
import dptouch_window as W
import dptouch_workbench as WB


class App:
    cfg = {'pro_pen': True, 'debug_log': False}
    enabled = True
    _disp_tgt = None

    def target_choices(self):
        return [('auto', '自动')]

    def autostart_status(self):
        return {'enabled': False, 'needs_approval': False, 'mechanism': 'test'}

    def log(self, message):
        raise AssertionError(message)


def snapshot(win, path):
    view = win.contentView().superview()
    rect = view.bounds()
    pw, ph = round(rect.size.width * 2), round(rect.size.height * 2)
    rep = A.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, pw, ph, 8, 4, True, False, A.NSDeviceRGBColorSpace, 0, 0)
    ctx = A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    A.NSGraphicsContext.saveGraphicsState()
    try:
        A.NSGraphicsContext.setCurrentContext_(ctx)
        win.backgroundColor().setFill()
        A.NSBezierPath.fillRect_(A.NSMakeRect(0, 0, pw, ph))
    finally:
        A.NSGraphicsContext.restoreGraphicsState()
    rep.setSize_(rect.size)
    view.cacheDisplayInRect_toBitmapImageRep_(rect, rep)
    data = rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    assert data.writeToFile_atomically_(str(path), True)


def check_macbook_trackpad():
    # The trackpad stays dark and is distinguishable from the palm rest
    # even on the light appearance. Sample inside both surfaces at 2×.
    layer = A.NSBitmapImageRep.imageRepWithContentsOfFile_(W.asset_path('assets/workbench/mac-book.png'))
    assert (layer.pixelsWide(), layer.pixelsHigh()) == (1920, 600)
    def tone(x):
        color = layer.colorAtX_y_(x, 520).colorUsingColorSpace_(A.NSColorSpace.sRGBColorSpace())
        assert color.alphaComponent() > .98
        return (color.redComponent() + color.greenComponent() + color.blueComponent()) / 3
    assert tone(1540) + .055 < tone(1390) < .46


def exercise(family, theme, folder):
    os.environ['DPTOUCH_HOST_FAMILY'] = family
    HOST.family.cache_clear()
    appearance = A.NSAppearance.appearanceNamed_(
        A.NSAppearanceNameDarkAqua if theme == 'dark' else A.NSAppearanceNameAqua)
    A.NSApp.setAppearance_(appearance)
    app = App()
    w = W.SettingsWindow.alloc().initWithApp_appName_version_(app, 'Mipad DP Touch', '2.5.0')
    w.win.setAppearance_(appearance)
    w._sync_display = lambda: None
    art = w.c['wb_art']
    assert art.family == family and not art.fallback, family
    st = dict(ax=True, running=True, rc=0, selected_mode='native', touch_iface=True,
              pro_pen_ready=True, devices=[('小米平板 9 Pro Max', 1, 1, True)])
    for state, screen in [('off', 'off'), ('display', 'desk'), ('touch', 'touch'),
                          ('pen', 'pen'), ('connected', 'both'), ('paused', 'touch')]:
        app.enabled = state != 'paused'
        app._disp_tgt = None if state == 'off' else {'name': 'MI DISPLAY'}
        w._disp_wh = (1704, 1136) if app._disp_tgt else None
        changes = dict(st, touch_iface=state in ('touch', 'connected', 'paused'),
                       pro_pen_ready=state in ('pen', 'connected', 'paused'),
                       running=state not in ('off', 'paused'))
        w._refresh(changes, True)
        art = w.c['wb_art']  # Changing permissions can rebuild the whole page.
        assert not art.fallback and WB._plate('pad-' + screen) in art.pictures, (family, state)
        assert len(art.pictures) == (2 if state == 'off' else 3)
        assert all((p.size().width, p.size().height) == (1920, 600) for p in art.pictures)
        assert w.c['wb_pad'].frame().origin.x < art.captions[0][0].frame().origin.x
        old = art.pictures
        WB.refresh(w, changes)
        assert old is art.pictures
        problems = W.check_layout(w.win.contentView())
        assert not problems, problems
        if folder and (state == 'connected' or family == 'Mac mini'):
            name = family.replace(' ', '-').lower()
            snapshot(w.win, folder / f'{name}-{theme}-{state}.png')
    # A legacy bridge needs accessibility. A native touch interface can be
    # reported independently, even with a missing pen or paused bridge.
    app.enabled = True
    for mode, ax, pen, screen in [('legacy', False, True, 'desk'),
                                 ('legacy', True, False, 'touch'),
                                 ('native', False, True, 'touch'),
                                 ('pen_only', True, True, 'pen')]:
        WB.refresh(w, dict(st, selected_mode=mode, ax=ax, pro_pen_ready=pen))
        assert WB._plate('pad-' + screen) in art.pictures, (family, mode, ax, pen)
        assert not W.check_layout(w.win.contentView())
    # A missing exported layer should revert to the existing vector illustration.
    with patch.object(WB, '_plate', return_value=None):
        art.update((False, False, False))
        assert art.fallback and art.pictures[0] is not None
        assert w.c['wb_pad'].frame().origin.x > art.captions[0][0].frame().origin.x
    w.win.orderOut_(None)


if __name__ == '__main__':
    A.NSApplication.sharedApplication()
    check_macbook_trackpad()
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if dest:
        dest.mkdir(exist_ok=True, parents=True)
    for fam in HOST.FAMILIES:
        for mode in ('light', 'dark'):
            exercise(fam, mode, dest)
    print('PASS: host families, offline and input states, both appearances, layer reuse and SVG fallback')
