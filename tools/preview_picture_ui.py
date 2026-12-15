#!/usr/bin/env python3
"""Draw off screen only. Simulated screen identity, display modes and clipboard."""
import argparse
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from preview_extensions_ui import A,click,render,validate_buttons,LAYOUT
import dptouch_picture as P
import dptouch_picture_ui as UI
import dptouch_picture_views as V
from selftest_picture import pair,mode


def intensity(rep,x,y):
    # colorAtX:y: tags the raw channels as calibrated RGB even in sRGB bitmaps.
    # Reattach the bitmap's profile before converting those samples.
    raw = rep.colorAtX_y_(int(x),int(y))
    values = (raw.redComponent(),raw.greenComponent(),raw.blueComponent(),raw.alphaComponent())
    c = A.NSColor.colorWithColorSpace_components_count_(rep.colorSpace(),values,4)
    c = c.colorUsingColorSpace_(A.NSColorSpace.sRGBColorSpace())
    assert c.alphaComponent()>.99
    return tuple(round(f*255) for f in (c.redComponent(),c.greenComponent(),c.blueComponent()))


def verify_lines(rep):
    w,h = rep.pixelsWide(),rep.pixelsHigh()
    scale = w/rep.size().width
    step = min(600,int(w//5))
    height = min(420,int(h//6))
    for i in range(4):
        x = (w-4*step)//2+i*step+step//16
        for vertical in (True,False):
            y = h-(h//2+(h//10+height if vertical else h//12))-1
            values = [intensity(rep,x+(k if vertical else 5),y-(5 if vertical else k))[0]
                      for k in range(min(72,height,int(step*.75)))]
            assert all(v<8 or v>247 for v in values),(values,scale,i)
            widths = [len(tuple(rows)) for k,rows in groupby(v<100 for v in values)]
            assert widths[:-1] and all(k==i+1 for k in widths[:-1]),(widths,scale,vertical,i)


def verify_solid(rep,value):
    w,h = rep.pixelsWide(),rep.pixelsHigh()
    rgb = tuple((value>>shift)&255 for shift in (16,8,0))
    for x in (0,w//2,w-1):
        for y in (0,h//2,h-1):
            actual = intensity(rep,x,y)
            assert max(abs(a-b) for a,b in zip(actual,rgb))<9,(actual,rgb)
    # Inspect the entire surface for extra labels or marks. Ignore row padding.
    stride = rep.bytesPerRow()
    data = bytes(rep.bitmapData())
    length = rep.bitsPerPixel()//8
    row = data[:length]*w
    assert all(data[k*stride:k*stride+w*length]==row for k in range(h)),rgb


def example_host():
    return SimpleNamespace(enabled=True,_quitting=False,_plug_ctls={},
                           mirror_preview=SimpleNamespace(phase="idle"),function_keys=SimpleNamespace(shade=None))


def blocked():
    host = example_host()
    with patch.object(UI.Screens,"current",return_value=LAYOUT) as layout, \
            patch.object(UI,"_screen",return_value=SimpleNamespace(backingScaleFactor=lambda:2)), \
            patch.object(UI.DP,"current",return_value=mode()) as get:
        assert UI.binding(host)[0].frame==(-1704,0,1704,1136)
        for name,value in (("_input_check_ui",SimpleNamespace(area=object())),("enabled",False),
                           ("_plug_ctls",{"touchview":SimpleNamespace(is_visible=True)}),
                           ("_digitizer_ui",SimpleNamespace(routing=True)),
                           ("mirror_preview",SimpleNamespace(phase="preview")),
                           ("function_keys",SimpleNamespace(shade=object()))):
            with patch.object(host,name,value,create=True):
                assert not UI.binding(host)[0]
        layout.return_value = dict(LAYOUT,mirrored=True)
        assert not UI.binding(host)[0]
        get.assert_called_once_with(20)


def test(out,suffix):
    source = P.target(pair(960,640),2,mode(960,640,59.94))
    later = P.target(pair(640,960,90),1,mode(640,960,120))
    host = example_host()
    clipboard = Mock()
    current = [None]
    control = host._picture_ui = UI.MDPPictureController.alloc().init().configure(host)
    btn = control.buttons
    def tap(key):
        assert not btn[key].isHidden(),key
        click(btn[key])
    def dump(name):
        validate_buttons(btn,control.view)
        render(control.view,out,name+suffix)
    def present(area):
        assert not area.isVisible()
        area.setIgnoresMouseEvents_(False)
    real_copy = UI._copy
    with patch.object(UI,"binding",side_effect=lambda a:(current[0],"" if current[0] else "请连接小米平板。")), \
            patch.object(UI,"_mac",return_value=True), patch.object(UI,"_located",return_value=True) as located, \
            patch.object(UI,"_present",side_effect=present) as show, \
            patch.object(UI,"_copy",side_effect=lambda s:real_copy(s,clipboard)):
        try:
            control.refresh()
            assert not btn["apply"].isEnabled()
            for i in range(5):
                tap("card%d"%i)
                dump("preview%d"%i)
                assert not btn["mark2"].isEnabled()
            tap("motion")
            t = control.timer
            assert t and t.isValid()
            control.session.started -= P.MOTION
            control.movePicture_(t)
            assert not t.isValid() and not control.timer
            current[0] = source
            control.refresh()
            tap("card0")
            dump("panel")
            tap("apply")
            assert control.area and not control.area.isVisible() and not control.area.ignoresMouseEvents()
            assert control.guard.isValid() and not btn["clear"].isEnabled()
            for i in range(5):
                tap("card%d"%i)
                image = render(control.output,out,"display%d"%i+suffix)
                if i==1:
                    verify_lines(image)
                if i==2:
                    w,h = image.pixelsWide(),image.pixelsHigh()
                    for y,levels in ((.1,(0,2,4,8,12,16,24,32)),(.9,(223,231,239,243,247,251,253,255))):
                        for n,value in enumerate(levels):
                            rgb = intensity(image,(n+.5)*w/8,h*y)
                            assert all(abs(v-value)<=1 for v in rgb),(rgb,value)
                if i==3:
                    for j,(_,v) in enumerate(P.COLORS):
                        tap("color%d"%j)
                        verify_solid(render(control.output,None,""),v)
                if i==4:
                    tap("motion")
                    timer = control.timer
                    control.movePicture_(timer)
                    render(control.output,None,"")
                tap("mark2" if i in (1,4) else "mark1")
                dump("check%d"%i)
            tap("mark0")
            tap("mark2")
            old = control.output
            area = control.area
            guard = control.guard
            tap("save")
            assert control.session.a.count()==5 and not control.session.b
            assert old.owner is None and not timer.isValid() and area.ignoresMouseEvents()
            assert not guard.isValid() and not btn["save"].isEnabled()
            current[0] = later
            tap("apply")
            assert not control.area       # stale press cannot show a new screen
            UI.tick(host)
            tap("apply")
            assert control.area and control.area.frame().size.width==640
            old.mouseDown_(None)
            control.guardPicture_(guard)
            assert control.area
            for i in range(5):
                tap("card%d"%i)
                rep = render(control.output,out,"portrait%d"%i+suffix)
                if i==1:
                    verify_lines(rep)
                tap("mark1")
            tap("card1")
            dump("compare")
            tap("copy")
            report = str(clipboard.writeObjects_.call_args.args[0][0].stringForType_(A.NSPasteboardTypeString))
            assert "A 有疑问" in report and "B 正常" in report and "120 Hz" in report
            clipboard.prepareForNewContentsWithOptions_.assert_called_once_with(A.NSPasteboardContentsCurrentHostOnly)
            control.output.mouseDown_(None)
            assert not control.area
            current[0] = source
            UI.tick(host)
            assert not btn["apply"].isEnabled()
            tap("clear")
            assert control.session.a and not control.session.b
            for reason in ("resign","esc","sleep","time","moved","unplug","display","mode"):
                current[0] = source
                UI.tick(host)
                tap("apply")
                assert control.area
                tap("card4")
                tap("motion")
                timer,guard,area = control.timer,control.guard,control.area
                if reason=="resign":
                    control.windowDidResignKey_(None)
                elif reason=="esc":
                    control.win.cancelOperation_(None)
                elif reason=="sleep":
                    control.pausePicture_(None)
                elif reason=="time":
                    control.session.ends -= P.LIMIT
                    control.guardPicture_(guard)
                elif reason=="moved":
                    located.return_value = False
                    control.guardPicture_(guard)
                    located.return_value = True
                elif reason=="unplug":
                    current[0] = None
                    UI.tick(host)
                elif reason=="display":
                    UI.interrupt(host)
                else:
                    current[0] = replace(source,hz=75)
                    UI.tick(host)
                assert area.ignoresMouseEvents() and not timer.isValid() and not guard.isValid(),reason
                assert control.session.a and not control.area and not control.session.live
            UI.tick(host)
            tap("clear")
            assert not control.session.a
            show.side_effect = RuntimeError("fixture")
            tap("apply")
            assert not control.area and not control.guard and not control.session.live
            show.side_effect = present
            tap("apply")
            tap("mark2")
            tap("done")
            assert not control.session.report() and not host._picture_ui
            assert not control.win.isVisible()
        finally:
            control.stop()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    A.NSApplication.sharedApplication()
    A.NSApp.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
    blocked()
    for name,modeName in (("Light",A.NSAppearanceNameAqua),("Dark",A.NSAppearanceNameDarkAqua)):
        A.NSApp.setAppearance_(A.NSAppearance.appearanceNamed_(modeName))
        with UI.objc.autorelease_pool():
            test(args.out,name)
    print("PASS: five cards, backing-pixel runs, six solid fills, A/B, mock clipboard and eight exits")
