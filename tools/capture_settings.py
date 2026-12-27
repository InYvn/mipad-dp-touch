#!/usr/bin/env python3
"""Regenerate the guide and README screenshots on macOS.

Run .venv/bin/python tools/capture_settings.py with ffmpeg (libwebp) on PATH.
Reuse the isolated AppKit test host. Never launch the input service or updater.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from selftest_settings_studio import A, D, DP, Host, W
from dptouch_sound import Sound

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
PAGES = ("overview", "plugins", "general", "appearance", "display", "sound", "touch",
         "gestures", "professional", "keyboard", "permissions", "runtime")


def encode(view, path):
    rect = view.bounds()
    size = [round(rect.size.width * 2), round(rect.size.height * 2)]
    bitmap = A.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, *size, 8, 4, True, False, A.NSDeviceRGBColorSpace, 0, 0)
    bitmap.setSize_(rect.size)
    view.cacheDisplayInRect_toBitmapImageRep_(rect, bitmap)
    png = bytes(bitmap.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {}))
    # Keep flat controls lossless. High-quality WebP is smaller for the artwork.
    quality = ["-quality", "95"] if len(png) > 500_000 else ["-lossless", "1"]
    subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-c:v", "libwebp",
                    "-pix_fmt", "bgra", *quality, "-compression_level", "5", "-y", str(path)],
                   input=png, check=True)
    data = path.read_bytes()
    return dict(file=path.name, dimensions=size, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def capture(folder, theme, name):
    appearance = A.NSAppearance.appearanceNamed_(name)
    A.NSApp.setAppearance_(appearance)
    host = Host()
    host.cfg.update(smooth_scroll=True)
    host.sound = Sound(print)
    assert host.sound._test
    host.sound.update(dict(available=True, mac=True, tablet=True, pair=True, hasPair=True,
                           device="Capture Inactive", mic="OFF", micBusy=False,
                           mode=3, level=70, muted=False, tabletRight=False,
                           current="平板左 · Mac mini 右", splitMS=76, togetherMS=76))
    host.st.update(pen_interfaces=(1, 1))
    host.edid.status = lambda: dict(state="applied", helper_ok=True, readback_after=(280, 190))
    host._quick_screen = "extended"
    pages = PAGES + ("quick",)
    with patch.object(DP, "displays", lambda: host.screens), \
            patch.object(DP, "current", lambda did: host._disp_modes[1]):
        w = W.SettingsWindow.alloc().initWithApp_appName_version_(host, D.APP_NAME, D.APP_VERSION)
        w.win.setAppearance_(appearance)
        w._last_st = host.st
        w._disp_wh = (1704, 1136)
        for page in pages:
            w.page = {"professional": "gestures", "quick": "overview"}.get(page, page)
            w._quick_active = page == "quick"
            w._quick_section = "desk"
            w._quick_text = ""
            w._quick_page = 0
            host.cfg["pro_pen"] = page in ("overview", "professional")
            w._scroll_page = None
            w._relayout(animate=False)
            w._refresh(host.st, True)
            content = w.win.contentView()
            content.layoutSubtreeIfNeeded()
            views = [content] + [w.c[k].documentView() for k in ("settings_scroll", "market_scroll") if k in w.c]
            views.extend(v for k, v in w.c.items() if k.startswith("display_section_"))
            issues = [issue for view in views for issue in W.check_layout(view)]
            if issues or host.log_errors:
                raise RuntimeError((page, theme, issues, host.log_errors))
            suffix = "-dark" if theme == "dark" else ""
            info = encode(content.superview(), folder / f"settings-{page}{suffix}.webp")
            print(theme, page, info["bytes"])
            yield dict(page=page, theme=theme, **info)
        w.win.orderOut_(None)


def main():
    os.environ["DPTOUCH_HOST_FAMILY"] = "MacBook"
    A.NSApplication.sharedApplication()
    A.NSApp.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    themes = (("light", A.NSAppearanceNameAqua), ("dark", A.NSAppearanceNameDarkAqua))
    with tempfile.TemporaryDirectory(dir=ASSETS) as tmp:
        folder = Path(tmp)
        images = [image for theme, name in themes for image in capture(folder, theme, name)]
        manifest = dict(version=D.APP_VERSION, renderer="tools/capture_settings.py",
                        fixture="AppKit at 2x with example displays, input and permissions. No live devices.",
                        images=images)
        (folder / "settings-manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for asset in folder.iterdir():
            asset.replace(ASSETS / asset.name)


if __name__ == "__main__":
    main()
