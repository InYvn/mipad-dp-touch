#!/usr/bin/env python3
"""Off-screen AppKit checks. No live accessibility, Open panel or user content."""
import argparse
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

from preview_test_support import plugin, LAYOUT
import AppKit as A
import Quartz as Q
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
    process = mod.W.App(771, 173., "预览","org.example.Preview")
    window = Mock(app=process)
    window.minimized.return_value = False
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
            click(b["pair"])
            assert ctl.paired and not b["columns"].isEnabled()
            second = mod.W.App(773,181.,"备忘录","org.example.Notes")
            ctl.picking_second = True
            ctl.offerings = [None,second]
            ctl.choose_(Mock(tag=lambda:1))
            ctl.offerings = []
            assert b["screens"].isEnabled()
            validate_buttons(b,ctl.view)
            render(ctl.view,out,"touchportPair"+suffix)
            click(b["swap"])
            assert ctl.displayed==second and ctl.second==process
            other = Mock(app=second)
            other.minimized.return_value = True
            other.read.return_value = (30,70,840,620)
            def put_second(attr,data):
                if attr=="minimized":
                    other.minimized.return_value = data
                    return
                assert not other.minimized()
                old = other.read.return_value
                other.read.return_value = old[:2]+data if attr=="size" else data+old[2:]
            other.write.side_effect = put_second
            select.side_effect = lambda app: other if app==second else window
            with patch.object(mod, "time") as clock:
                clock.monotonic.side_effect = iter(range(40))
                click(b["rows"])
                for _ in range(12):
                    ctl.advance_(ctl.timer)
                assert not other.minimized() and other.read()==(-1704,-210,1704,551)
                assert window.read()==(-1704,349,1704,551)
                assert len(ctl.history)==1 and "最小化" in b["undo"].toolTip()
                click(b["undo"])
                for _ in range(12):
                    ctl.advance_(ctl.timer)
            assert not ctl.history and other.minimized()
            assert window.read()==(16,66,1240,712) and other.read()==(30,70,840,620)
            other.minimized.return_value = False
            port_workspaces(mod,ctl,base,{process:window,second:other},out,suffix)
            select.reset_mock()
            click(b["single"])
            validate_buttons(b,ctl.view)
            ctl.selected = None
            ctl.refresh(LAYOUT,process)
            front.return_value = mod.W.App(772, 183., "新应用")
            click(b["right"])
            select.assert_not_called()
            assert not ctl.task
            layout.return_value = dict(LAYOUT, mirrored=True)
            ctl.tick()
            assert not b["left"].isEnabled()
            ctl.suspend("display")
            assert not ctl.is_visible
        finally:
            ctl.close()
    print("PASS", "TouchPort", suffix)


def port_workspaces(mod,ctl,base,windows,out,suffix):
    b,desk = ctl.controls,ctl.desk
    preview,notes = windows
    third = mod.W.App(774,182.,"Safari 浏览器","org.example.Safari")
    fourth = mod.W.App(775,183.,"访达","org.example.Finder")
    def synthetic(app,rect):
        target = Mock(app=app)
        target.minimized.return_value = False
        target.read.return_value = rect
        def assign(attr,data):
            prev = target.read.return_value
            target.read.return_value = prev[:2]+data if attr=="size" else data+prev[2:]
        target.write.side_effect = assign
        return target
    windows[third] = synthetic(third,(-1600,-30,860,600))
    windows[fourth] = synthetic(fourth,(-710,80,610,650))
    before = [w.read() for w in windows.values()]
    for w in windows.values():
        w.write.reset_mock()
    def finish():
        for _ in range(35):
            ctl.advance_(ctl.timer)
        assert not ctl.task and not ctl.timer, ctl.message
    with tempfile.TemporaryDirectory(dir=base) as data, \
            patch.object(SDK,"data_dir",return_value=data), \
            patch.object(mod.W,"choices",return_value=list(windows)) as choices, \
            patch.object(mod.W,"Window",side_effect=windows.__getitem__) as bind, \
            patch.object(desk,"menu") as pick, patch.object(mod.WV,"_prompt",return_value="资料与笔记"), \
            patch.object(mod.C,"alert",return_value=0) as alert:
        click(b["workspace"])
        validate_buttons(b,ctl.view)
        render(ctl.view,out,"touchportEmpty"+suffix)
        assert not b["apply"].isEnabled() and not b["save"].isEnabled()
        assert desk.options==(notes,preview)
        pick.return_value = desk.options
        click(b["add"])
        assert len(desk.plan.members)==2 and desk.dirty and ctl.unsaved
        click(b["new"])
        assert desk.dirty and alert.call_count==1
        for app in (third,fourth):
            pick.return_value = (app,)
            click(b["add"])
        click(b["tile"])
        assert len(desk.plan.members)==4 and not b["add"].isEnabled()
        click(b["save"])
        assert desk.name=="资料与笔记" and not ctl.unsaved and not b["save"].isEnabled(),ctl.message
        validate_buttons(b,ctl.view)
        render(ctl.view,out,"touchportSpace"+suffix)
        assert all(not w.write.called for w in windows.values())
        choices.reset_mock()
        bind.reset_mock()
        def drag(target):
            orig = next(r for _,r in mod.WV.diagram(18,"mac",desk.areas["mac"],desk.preview)[1])
            start = A.NSMakePoint(A.NSMidX(orig),A.NSMidY(orig))
            def event(position):
                return Mock(locationInWindow=lambda:ctl.view.convertPoint_toView_(position,None))
            ctl.view.mouseDown_(event(start))
            assert desk.drag==0
            ctl.view.mouseDragged_(event(target))
            if desk.hover:
                render(ctl.view,out,"touchportDrag"+suffix)
            ctl.view.mouseUp_(event(target))
        drag(A.NSMakePoint(215,20))
        assert not desk.dirty
        drag(A.NSMakePoint(304,396))
        assert desk.plan.members[0].side=="tablet" and desk.dirty
        pick.return_value = "side"
        click(b["entry0"])
        assert not desk.dirty
        ctl.tick()
        ctl.tick()
        click(b["new"])
        assert not desk.name and not desk.plan.members
        pick.return_value = "资料与笔记"
        click(b["plans"])
        assert len(desk.plan.members)==4
        choices.assert_not_called()
        bind.assert_not_called()
        click(b["apply"])
        assert ctl.task and not b["tile"].isEnabled() and not b["apply"].isEnabled()
        finish()
        assert len(ctl.history)==1 and len(ctl.history[0].records)==4,ctl.message
        for app,(_,rect) in zip((notes,preview,third,fourth),desk.preview):
            assert windows[app].read()==rect
        click(b["gather"])
        assert not b["save"].isEnabled()
        validate_buttons(b,ctl.view)
        render(ctl.view,out,"touchportGather"+suffix)
        click(b["apply"])
        finish()
        assert all(w.read()[0]>=0 for w in windows.values()) and len(ctl.history)==2
        for _ in range(2):
            click(b["undo"])
            finish()
        assert not ctl.history and [w.read() for w in windows.values()]==before
        click(b["gather"])
        click(b["tile"])
        pick.return_value = "side"
        click(b["entry1"])
        assert desk.plan.members[1].side=="tablet"
        pick.return_value = "left"
        click(b["entry1"])
        assert desk.plan.members[1].box=="left"
        pick.return_value = "capture"
        click(b["entry1"])
        assert desk.plan.members[1].side=="mac"
        click(b["remove3"])
        assert len(desk.plan.members)==3 and desk.dirty
        pick.return_value = "delete"
        click(b["more"])
        assert desk.name=="资料与笔记"
        alert.return_value=1
        click(b["more"])
        assert not desk.name and not mod.Library(data).plans
        assert not ctl.is_visible


def ink_example(ctl,mod,out,suffix,selected=False):
    """Render our practice page and the two real plugin layers without grabbing a desktop."""
    from io import BytesIO
    from zipfile import ZipFile
    from fetch_dp_plugins import verified
    with ZipFile(BytesIO(verified("touchstage"))) as z:
        pdf = z.read("touchstage_plugin/practice.pdf")
    doc = Q.CGPDFDocumentCreateWithProvider(Q.CGDataProviderCreateWithCFData(pdf))
    w,h = 960,540
    assert ctl.size==(w,h)
    board = mod.I.Board()
    ctl.book.boards[0] = board
    pen = ctl.bar.pen
    pen.select("pen")
    board.begin(pen,(w,h),(153,247),.55,0.)
    for x,y in [(193,211),(252,181),(319,173),(400,182),(459,201),(547,233),
                (622,254),(705,267)]:
        board.move((x,y),.68,0.)
    board.end()
    pen.select("ellipse")
    ctl.bar.shape = "ellipse"
    board.begin(pen,(w,h),(674,296),None,0.)
    board.move((819,234),None,0.)
    board.end()
    ctl.refresh()
    if selected:
        click(ctl.bar.buttons["select"])
        ctl.bar.selection.pointer("begin",(640,194),(w,h))
        ctl.bar.selection.pointer("end",(841,322),(w,h))
        assert len(ctl.bar.selection.marks)==1
        ctl.refresh()
    layer = render(ctl.layer,None,"ink")
    tools = render(ctl.strip,None,"tools")
    rep = A.NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None,w,h,8,4,True,False,A.NSDeviceRGBColorSpace,0,0)
    context = A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    A.NSGraphicsContext.saveGraphicsState()
    try:
        A.NSGraphicsContext.setCurrentContext_(context)
        ctx = context.CGContext()
        Q.CGContextSaveGState(ctx)
        Q.CGContextScaleCTM(ctx,.75,.75)
        Q.CGContextDrawPDFPage(ctx,Q.CGPDFDocumentGetPage(doc,2))
        Q.CGContextRestoreGState(ctx)
        Q.CGContextDrawImage(ctx,Q.CGRectMake(0,0,w,h),layer.CGImage())
        tw,th = ctl.strip.bounds().size
        Q.CGContextDrawImage(ctx,Q.CGRectMake(round((w-tw)/2),14,tw,th),tools.CGImage())
    finally:
        A.NSGraphicsContext.restoreGraphicsState()
    assert rep.colorAtX_y_(40,60).alphaComponent() > .99
    if out:
        name = "touchinkSelection" if selected else "touchinkExample"
        (out/(name+suffix+".png")).write_bytes(bytes(
            rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{})))
    ctl.book = mod.B.Pages()
    pen.select("pen")
    ctl.bar.shape = "arrow"
    ctl.refresh()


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
            ink_example(ctl,mod,out,suffix)
            ink_example(ctl,mod,out,suffix,True)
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
            ink_selection(ctl,mod,event,controls,out,suffix)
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
            assert ctl.unsaved
            save.return_value = str(Path(base)/"ink.mdpink")
            ctl.export(draft=True)
            assert not ctl.unsaved and not ctl.is_visible
            assert len(mod.T.Draft.load(save.return_value,mod.T.Draft.overlay(ctl.size))[0].strokes)==2
            layout.return_value=dict(LAYOUT,mirrored=True,drawing=1)
            ctl.show()
            alert.assert_called_once()
            assert not ctl.is_visible and not ctl.layout
            assert ctl.overlay.ignoresMouseEvents()
        finally:
            ctl.close()
    print("PASS", "TouchInk", suffix)


def ink_archive(ctl,mod,base,suffix,save,alert,source,layout):
    """Simulate ordering around a modal save panel, never order real panels."""
    from zipfile import ZipFile
    b = ctl.bar.buttons
    assert len(ctl.book)==4 and not ctl.board.strokes and ctl.unsaved
    dest = Path(base)/("pages-"+suffix+".zip")
    dest.write_bytes(b"previous")
    save.return_value = str(dest)
    alert.return_value = 1
    overlay,strip = Mock(),Mock()
    with patch.object(ctl,"win",strip),patch.object(ctl,"overlay",overlay), \
            patch.object(mod.MDPTouchInk,"_located",return_value=True):
        click(b["save"])
        timer = ctl.writer
        assert timer and ctl.images and ctl.exporting and b["save"].caption=="取消"
        assert not ctl.pages_button.isEnabled() and not b["select"].isEnabled()
        ctl.writeImage_(timer)
        assert ctl.images.index==1 and dest.read_bytes()==b"previous"
        click(b["save"])
        assert not ctl.writer and not ctl.images and ctl.pages_button.isEnabled()
        assert ctl.unsaved and not timer.isValid() and dest.read_bytes()==b"previous"
        click(b["save"])
        ctl.writeImage_(timer)
        assert ctl.images.index==0
        for _ in range(4):
            ctl.writeImage_(ctl.writer)
        assert not ctl.images and not ctl.writer and not ctl.exporting and ctl.unsaved
        with ZipFile(dest) as z:
            assert len(z.infolist())==4 and z.testzip() is None
        original = dest.read_bytes()
        click(b["save"])
        ctl.writeImage_(ctl.writer)
        source.return_value = None
        ctl.writeImage_(ctl.writer)
        assert not ctl.layout and not ctl.images and not ctl.exporting
        assert dest.read_bytes()==original
        ctl.layout = source.return_value = layout
        ctl.refresh()
        alert.return_value=0
        save.return_value=str(Path(base)/("draft-"+suffix+".mdpink"))
        click(b["draft"])
        assert not ctl.unsaved
        ctl.book.select(1)
        ctl.board.edit("clear")
        with patch.object(A,"NSOpenPanel") as panel:
            url = A.NSURL.fileURLWithPath_(save.return_value)
            panel.openPanel.return_value.URL.return_value = url
            panel.openPanel.return_value.runModal.return_value = A.NSModalResponseOK
            alert.side_effect=[1,0]
            click(b["draft"])
            assert ctl.unsaved and ctl.book.index==1
            alert.side_effect=[1,1]
            click(b["draft"])
            assert not ctl.unsaved and ctl.book.index==3 and ctl.book.boards[1].strokes
            alert.side_effect=None
        assert not ctl.exporting and not ctl.writer


def ink_pages(base,out,suffix):
    mod = plugin("touchink",base)
    ctl = mod.create()
    screen = dict(LAYOUT["screens"][1],visible=(-960,0,960,540),frame=(-960,0,960,540))
    layout = dict(LAYOUT,screens=[LAYOUT["screens"][0],screen])
    with patch.object(SDK,"dp_layout",return_value=layout) as source, \
            patch.object(mod.C,"alert",return_value=1) as alert, \
            patch.object(mod.Paint,"save_location",return_value=None) as save:
        try:
            ctl.build()
            ctl.saved_layout = ctl.layout = layout
            ctl.place(screen,resize=True)
            b,c = ctl.bar.buttons,ctl.cards
            def switch():
                click(ctl.pages_button)
                assert ctl.browsing and ctl.overlay.ignoresMouseEvents()
                assert all(btn.isHidden() for btn in (*b.values(),ctl.pages_button))
                validate_buttons(c,ctl.strip)
            def draw(tool,color,*pts):
                pen = mod.I.Pen()
                pen.select(tool)
                pen.colors[tool] = color
                pen.weights[tool] = 2
                ctl.book.begin(pen,ctl.size,pts[0],.8,0.)
                for q in pts[1:]:
                    ctl.board.move(q,.8,.03)
                ctl.board.end()
                ctl.refresh()
            draw("pen",3,(130,140),(749,140),(651,69),(221,69),(130,140))
            draw("line",3,(435,149),(435,488))
            draw("pen",2,(392,450),(154,181),(393,181),(392,450))
            draw("pen",0,(482,419),(483,182),(699,182),(482,419))
            first = ctl.board
            switch()
            assert not c["delete"].isEnabled()
            # A hidden collecting view must be empty and reject all input.
            ctl.input("begin",Mock())
            assert ctl.board.tool is None
            rep = render(ctl.layer,None,"clear")
            assert rep.hasAlpha() and not any(bytes(rep.bitmapData()))
            click(c["new"])
            assert not ctl.browsing and not ctl.passing and not ctl.overlay.ignoresMouseEvents()
            draw("marker",1,(102,214),(699,206))
            draw("arrow",0,(195,402),(427,233))
            draw("arrow",0,(480,234),(743,423))
            draw("ellipse",3,(656,326),(874,472))
            second = ctl.board
            switch()
            click(c["new"])
            draw("box",3,(94,405),(402,109))
            draw("box",3,(538,405),(846,109))
            draw("pen",2,(590,244),(682,168),(794,321))
            draw("line",0,(172,347),(340,171))
            draw("line",0,(340,347),(172,171))
            switch()
            render(ctl.strip,out,"touchinkPages"+suffix)
            click(c["1"])
            assert ctl.board is second and not ctl.browsing
            switch()
            click(c["copy"])
            assert ctl.book.index==2 and ctl.board is not second and ctl.board.strokes is second.strokes
            click(b["clear"])
            assert second.strokes and not ctl.board.strokes
            click(b["undo"])
            switch()
            alert.return_value = 0
            click(c["delete"])
            assert len(ctl.book)==4 and ctl.browsing
            alert.return_value = 1
            click(c["delete"])
            assert len(ctl.book)==3 and ctl.browsing
            click(c["0"])
            assert ctl.board is first
            click(b["pass"])
            switch()
            click(c["back"])
            assert ctl.passing and ctl.overlay.ignoresMouseEvents()
            switch()
            click(c["2"])
            assert not ctl.passing and not ctl.overlay.ignoresMouseEvents()
            click(b["select"])
            assert ctl.pages_button.isHidden()
            click(b["select"])
            assert not ctl.pages_button.isHidden()
            switch()
            click(c["new"])
            assert b["save"].isEnabled() and not ctl.board.strokes
            ink_archive(ctl,mod,base,suffix,save,alert,source,layout)
            while len(ctl.book)<24:
                ctl.book.insert()
            small = dict(screen,visible=(-390,0,390,520))
            source.return_value = ctl.layout = dict(layout,screens=[layout["screens"][0],small])
            ctl.place(small,resize=True)
            ctl.refresh()
            switch()
            assert not c["later"].isEnabled() and not c["new"].isEnabled()
            render(ctl.strip,out,"touchinkPagesSmall"+suffix)
            click(c["earlier"])
            assert c["later"].isEnabled()
            click(c["later"])
            source.return_value=None
            ctl.tick()
            assert not ctl.browsing and not ctl.layout and len(ctl.book)==24
            assert ctl.overlay.ignoresMouseEvents() and all(v.isHidden() for v in c.values())
            assert not ctl.win.isVisible() and not ctl.overlay.isVisible()
            alert.return_value=0
            save.return_value=str(Path(base)/("offline-"+suffix+".mdpink"))
            ctl.show()
            assert not ctl.unsaved
            loaded = mod.B.Pages.load(save.return_value,ctl.size)
            assert len(loaded)==24 and loaded.index==23 and loaded.marked
            # Failure after a user agrees to start fresh on a new layout
            # must preserve the old book and must not reveal its ink.
            overlay,strip = Mock(),Mock()
            previous = ctl.book,ctl.saved_layout,ctl.size
            with patch.object(ctl,"win",strip),patch.object(ctl,"overlay",overlay), \
                    patch.object(mod.MDPTouchInk,"_located",return_value=False):
                source.return_value = layout
                alert.return_value = 1
                try:
                    ctl.show()
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("ambiguous screen should not accept ink")
                assert previous==(ctl.book,ctl.saved_layout,ctl.size) and not ctl.layout
                overlay.setAlphaValue_.assert_called_once_with(0.)
                overlay.setIgnoresMouseEvents_.assert_called_with(True)
                overlay.orderOut_.assert_called()
        finally:
            ctl.close()
    print("PASS","TouchInk","24 transparent pages, passthrough, PNG set, unplug",suffix)


def ink_selection(ctl,mod,event,buttons,out,suffix):
    before = ctl.board.strokes
    click(buttons["select"])
    for width in (600,960):
        ctl.place(dict(visible=(0,0,width,540)),resize=True)
        validate_buttons(buttons,ctl.strip)
    assert not buttons["selCopy"].isEnabled() and buttons["clear"].isHidden()
    ctl.input("begin",event(34,20))
    ctl.input("move",event(450,350))
    render(ctl.layer,None,"picking")
    ctl.input("end",event(450,350))
    assert ctl.bar.selection.marks==(before[0],)
    assert buttons["save"].caption=="存选区"
    # Strictly a new, private pasteboard. Never sample or alter the user's one.
    isolated = A.NSPasteboard.pasteboardWithUniqueName()
    assert isolated is not None
    try:
        write = mod.T.Edit.publish
        expected = mod.T.Edit.cutout(ctl.bar.selection.marks,ctl.size)
        with patch.object(mod.T.Edit,"publish",side_effect=lambda data:write(data,pasteboard=isolated)):
            click(buttons["selCopy"])
        png = isolated.dataForType_(A.NSPasteboardTypePNG)
        assert png and bytes(png)==expected and bytes(png).startswith(b"\x89PNG")
        # AppKit can expose TIFF and legacy aliases for the same PNG.
        assert set(isolated.types())<={
            A.NSPasteboardTypePNG,A.NSPasteboardTypeTIFF,
            "Apple PNG pasteboard type","NeXT TIFF v4.0 pasteboard type"}
        assert ctl.unsaved and "已复制" in ctl.bar.selection.hint
    finally:
        isolated.releaseGlobally()
    ctl.input("begin",event(200,165))
    ctl.input("move",event(262,245))
    render(ctl.layer,out,"touchinkMoving"+suffix)
    assert ctl.board.strokes is before
    ctl.input("end",event(262,245))
    assert ctl.board.strokes is not before
    click(buttons["selGrow"])
    click(buttons["selDelete"])
    assert len(ctl.board.strokes)==1
    for _ in range(3):
        click(buttons["undo"])
    assert ctl.board.strokes is before
    click(buttons["select"])
    assert not ctl.bar.selection.active
    validate_buttons(buttons,ctl.strip)


def whiteboard_session(mod,ctl,b,event,base,out,suffix,save):
    """Use menu choices, a private local file and the two real off-screen buffers."""
    pdf = ctl.deck
    with patch.object(mod.MDPTouchStage,"board_menu") as choice:
        click(b["board"])
        assert ctl.other is pdf and ctl.deck.whiteboard and not ctl.unsaved
        assert b["draft"].caption=="保存" and b["next"].isEnabled()
        for width,height in (mod.V.MIN_SIZE,(744,1080),mod.V.SIZE):
            ctl.win.setContentSize_(A.NSMakeSize(width,height))
            ctl.arrange()
            validate_buttons(b,ctl.view)
            if width==650:
                render(ctl.view,out,"touchstageBoardSmall"+suffix)
        click(b["pen"])
        ctl.input("begin",event(.22,.3))
        ctl.input("move",event(.72,.7))
        ctl.input("end",event(.72,.7))
        assert ctl.unsaved and ctl.deck.dirty
        assert not ctl.thumb.isHidden()
        ctl.thumb.mouseDown_(Mock(clickCount=lambda:1))
        ctl.thumb.mouseDown_(Mock(clickCount=lambda:2))
        assert ctl.deck.index==1 and len(ctl.deck)==2
        choice.return_value="sizep"
        click(b["demo"])
        assert ctl.deck.sheet.shape=="p"
        choice.return_value="paperr"
        click(b["demo"])
        assert ctl.deck.sheet.paper=="r"
        click(b["board"])
        assert ctl.unsaved and ctl.deck is pdf and not ctl.deck.dirty
        click(b["board"])
        assert ctl.deck.index==1 and ctl.deck.boards[0].strokes
        save.return_value = str(Path(base)/("live-"+suffix+".mdpboard"))
        click(b["draft"])
        assert not ctl.unsaved and len(mod.N.Notebook.load(save.return_value))==2
        choice.return_value="copy"
        click(b["demo"])
        assert ctl.deck.index==2 and len(ctl.deck)==3 and ctl.unsaved
        with patch.object(mod.C,"alert",return_value=0):
            choice.return_value="new"
            click(b["open"])
            assert len(ctl.deck)==3 and not ctl.unsaved
        choice.return_value="new"
        click(b["open"])
        assert len(ctl.deck)==1 and not ctl.unsaved
        sample = Path(__file__).resolve().parents[1]/"assets/plugin-previews/勾股练习.mdpboard"
        panel = Mock()
        panel.runModal.return_value = A.NSModalResponseOK
        panel.URL.return_value = A.NSURL.fileURLWithPath_(str(sample))
        with patch.object(mod.A,"NSOpenPanel") as dialog:
            dialog.openPanel.return_value=panel
            choice.return_value="open"
            click(b["open"])
        assert len(ctl.deck)==3 and ctl.deck.sheet.paper=="g"
        validate_buttons(b,ctl.view)
        render(ctl.view,out,"touchstageBoard"+suffix)
        click(b["next"])
        render(ctl.view,out,"touchstageBoardNext"+suffix)
        click(b["board"])
        assert ctl.deck is pdf and ctl.other.index==1
        save.return_value = None


def selection_on_air(mod,ctl,b,event,out,suffix):
    """A presenter can move handwritten notes without broadcasting UI chrome."""
    def output():
        frame = render(ctl.audience,None,"selection")
        return bytes(frame.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    old = output()
    click(b["select"])
    click(b["selAll"])
    assert len(ctl.bar.selection.marks)==1
    validate_buttons(b,ctl.view)
    render(ctl.view,out,"touchstageSelect"+suffix)
    assert old==output()
    ctl.input("begin",event(.392,.325))
    ctl.input("move",event(.562,.45))
    render(ctl.view,None,"drag")
    assert old==output()
    ctl.input("end",event(.562,.45))
    assert old!=output()
    click(b["undo"])
    assert old==output()
    with patch.object(ctl.deck,"exportable",False):
        ctl.refresh()
        click(b["selAll"])
        assert not b["selCopy"].isEnabled()
    click(b["select"])
    assert not ctl.bar.selection.active and not ctl.deck.dirty


def board_on_air(mod,ctl,b,out,suffix):
    """An immutable hold survives a PDF/board switch in both directions."""
    original = ctl.deck
    click(b["hold"])
    frozen = ctl.output()
    assert not frozen.whiteboard
    click(b["board"])
    assert ctl.deck.whiteboard and ctl.output() is frozen and ctl.deck.index==1
    assert not any(b[k].isEnabled() for k in ("open","save","draft"))
    assert b["demo"].isEnabled()
    render(ctl.view,out,"touchstageTeaching"+suffix)
    click(b["hold"])
    assert ctl.output() is ctl.deck
    click(b["hold"])
    assert ctl.output().whiteboard
    before = render(ctl.audience,None,"frozen")
    with patch.object(mod.MDPTouchStage,"board_menu",return_value="papern"):
        click(b["demo"])
    assert ctl.deck.sheet.paper=="n"
    click(b["board"])
    assert ctl.output().whiteboard and ctl.deck is original
    after = render(ctl.audience,out,"touchstageBoardHeld"+suffix)
    def pixels(rep):
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))
    assert pixels(before)==pixels(after)
    click(b["blank"])
    click(b["board"])
    assert ctl.blank
    click(b["blank"])
    assert pixels(render(ctl.audience,None,"frozen"))==pixels(before)
    click(b["board"])
    click(b["hold"])
    assert ctl.output() is original and ctl.deck is original and ctl.unsaved


def focus_on_air(mod,ctl,b,event,out,suffix):
    """A zoom and a map drag must not change a single audience pixel."""
    def audience():
        rep = render(ctl.audience,None,"whole")
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))

    def overview(x,y):
        u,v,w,h = ctl.thumb.paper()
        pt = A.NSMakePoint(u+w*x,v+h*y)
        return Mock(locationInWindow=lambda:ctl.thumb.convertPoint_toView_(pt,None))

    initial = audience()
    original = ctl.deck.board.strokes
    before = ctl.stage.paper()
    size = ctl.audience.paper()
    click(b["focus"])
    assert ctl.stage.paper()[2]==before[2]*2 and not b["larger"].isHidden()
    for width,height in (mod.V.MIN_SIZE,(744,1080),(830,490),mod.V.SIZE):
        ctl.win.setContentSize_(A.NSMakeSize(width,height))
        ctl.arrange()
        validate_buttons(b,ctl.view)
        if width==650:
            render(ctl.view,out,"touchstageZoomSmall"+suffix)
    click(b["larger"])
    click(b["larger"])
    assert ctl.focus.level==4 and not b["larger"].isEnabled()
    ctl.thumb.mouseDown_(overview(.35,.6))
    assert ctl.focus.tracking
    ctl.thumb.mouseDragged_(overview(.66,.53))
    render(ctl.view,None,"moving")
    cache = ctl.stage.cache.image
    ctl.thumb.mouseDragged_(overview(.82,.58))
    render(ctl.view,None,"moved")
    assert ctl.stage.cache.image is cache
    ctl.thumb.mouseUp_(overview(.82,.58))
    render(ctl.view,out,"touchstageLighthouse"+suffix)
    assert not ctl.focus.tracking and ctl.stage.cache.image is not cache
    assert ctl.deck.board.strokes is original and audience()==initial and ctl.audience.paper()==size
    click(b["smaller"])
    ctl.thumb.mouseDown_(overview(.46,.30))
    ctl.thumb.mouseUp_(overview(.46,.30))
    click(b["pen"])
    ctl.input("begin",event(.49,.265))
    ctl.input("move",event(.495,.255))
    ctl.input("move",event(.51,.28))
    ctl.input("end",event(.51,.28))
    x,y,p = ctl.deck.board.strokes[-1].points[0]
    assert abs(x-.49)<1e-6 and abs(y-.265)<1e-6 and audience()!=initial
    render(ctl.view,out,"touchstageZoom"+suffix)
    edited = audience()
    click(b["hold"])
    click(b["undo"])
    assert audience()==edited and ctl.deck.board.strokes is original
    click(b["hold"])
    assert audience()==initial and ctl.focus.level==3
    # Edge guard: dragging into the controls must not mark the hidden paper.
    ctl.input("begin",event(.44,.28))
    ctl.input("move",event(5.,5.))
    ctl.input("end",event(5.,5.))
    x,y,_ = ctl.deck.board.strokes[-1].points[-1]
    u,v,w,h = ctl.stage.paper()
    assert abs(u+w*x-ctl.stage.bounds().size.width)<1e-5
    assert abs(v+h*y-ctl.stage.bounds().size.height)<1e-5
    click(b["undo"])
    click(b["focus"])
    assert ctl.stage.paper()==before and b["larger"].isHidden() and audience()==initial
    click(b["focus"])
    click(b["next"])
    assert not ctl.focus.active and ctl.deck.index==1
    click(b["prev"])
    click(b["focus"])
    click(b["board"])
    assert ctl.deck.whiteboard and not ctl.focus.active
    click(b["focus"])
    assert not ctl.thumb.isHidden()
    ctl.thumb.mouseDown_(overview(.35,.7))
    ctl.thumb.mouseUp_(overview(.35,.7))
    render(ctl.view,out,"touchstageZoomBoard"+suffix)
    click(b["board"])
    assert not ctl.focus.active and audience()==initial and ctl.deck.board.strokes is original


def stage(base, out, suffix):
    mod = plugin("touchstage",base)
    ctl = mod.create()
    with patch.object(SDK,"dp_layout",return_value=LAYOUT) as layout, \
            patch.object(mod.C,"alert",return_value=2) as alert, \
            patch.object(mod.Paint,"save_location",return_value=None) as save:
        try:
            ctl.build()
            assert not ctl.is_visible and not ctl.live
            b = {**ctl.bar.buttons,**ctl.controls}
            assert not b["start"].isEnabled() and not b["prev"].isEnabled()
            ctl.tick()
            assert b["start"].isEnabled()
            for width,height in (mod.V.MIN_SIZE,(744,1080),(805,520),(1160,790),mod.V.SIZE):
                ctl.win.setContentSize_(A.NSMakeSize(width,height))
                ctl.arrange()
                validate_buttons(b,ctl.view)
                for view in (ctl.stage,ctl.thumb):
                    assert A.NSContainsRect(ctl.view.bounds(),view.frame())
                    for button in b.values():
                        if not button.isHidden():
                            assert not A.NSIntersectsRect(view.frame(),button.frame()), button.identifier()
                if width == 744:
                    render(ctl.view,out,"touchstageVertical"+suffix)
            click(b["start"])
            alert.assert_called_once()
            assert not ctl.live
            def event(x,y):
                e = Mock()
                u,v,w,h = ctl.stage.paper()
                pt = A.NSMakePoint(u+w*x,v+h*y)
                e.locationInWindow.return_value = ctl.stage.convertPoint_toView_(pt,None)
                e.subtype.return_value = 0
                return e
            ctl.bar.pen.select("ellipse")
            ctl.bar.shape = "ellipse"
            ctl.bar.pen.colors["ellipse"] = 1
            ctl.input("begin",event(.366,.37))
            ctl.input("move",event(.427,.27))
            ctl.input("end",event(.427,.27))
            assert len(ctl.deck.board.strokes) == 1 and b["undo"].isEnabled()
            click(b["laser"])
            ctl.input("begin",event(.59,.32))
            ctl.input("move",event(.531,.203))
            render(ctl.view,out,"touchstage"+suffix)
            assert ctl.timer
            ctl.input("end",event(.531,.203))
            click(b["next"])
            assert not ctl.timer and ctl.deck.index==1 and not ctl.deck.board.strokes
            assert ctl.key(124,False) and ctl.deck.index==2 and ctl.thumb.isHidden()
            assert ctl.key(123,True) and ctl.deck.index==2 and not b["next"].isEnabled()
            assert not ctl.key(47,False)
            click(b["prev"])
            assert ctl.key(123,False) and ctl.deck.index==0
            click(b["undo"])
            assert not ctl.deck.dirty
            click(b["redo"])
            assert ctl.deck.dirty
            click(b["time"])
            assert ctl.clock.running
            click(b["reset"])
            assert ctl.clock.label()=="00:00"
            click(b["time"])
            assert not ctl.clock.running
            save.return_value = str(Path(base)/"annotated.pdf")
            click(b["save"])
            assert ctl.job and ctl.writer and not b["next"].isEnabled()
            ctl.writePage_(ctl.writer)
            assert not Path(save.return_value).exists()
            click(b["save"])
            assert not ctl.job and not ctl.writer and ctl.deck.dirty
            click(b["save"])
            for _ in range(3):
                ctl.writePage_(ctl.writer)
            assert not ctl.job and not ctl.writer and not ctl.deck.dirty
            assert len(mod.D.Deck(save.return_value))==3
            Path(save.return_value).unlink()
            before = ctl.deck.boards
            archive = mod.T.Draft.encode(ctl.deck.surface,before)
            draft_path = Path(base)/"deck.mdpink"
            draft_path.write_bytes(archive)
            click(b["clear"])
            assert ctl.unsaved
            with patch.object(mod.T,"draft_file",
                              return_value=mod.T.Draft.load(draft_path,ctl.deck.surface)):
                click(b["draft"])
            assert ctl.deck.boards is not before and ctl.deck.board.strokes and not ctl.unsaved
            whiteboard_session(mod,ctl,b,event,base,out,suffix,save)
            layout.return_value = dict(LAYOUT,mirrored=True)
            ctl.tick()
            assert not b["start"].isEnabled() and "镜像" in ctl.status()
            # All panel ordering remains disabled. Exercise two independent views.
            layout.return_value = LAYOUT
            ctl.tick()
            with patch.object(mod.MDPTouchStage,"located",return_value=True):
                ctl.live = LAYOUT
                ctl.refresh()
                assert not any(b[k].isEnabled() for k in ("open","save","draft"))
                focus_on_air(mod,ctl,b,event,out,suffix)
                selection_on_air(mod,ctl,b,event,out,suffix)
                click(b["hold"])
                click(b["next"])
                assert ctl.deck.index==1 and ctl.output().index==0
                render(ctl.audience,out,"touchstageHeld"+suffix)
                click(b["blank"])
                assert ctl.blank and not b["hold"].isEnabled()
                rep=render(ctl.audience,None,"black")
                pixel=rep.colorAtX_y_(rep.pixelsWide()//2,rep.pixelsHigh()//2)
                assert max(pixel.redComponent(),pixel.greenComponent(),pixel.blueComponent())<.01
                click(b["blank"])
                assert ctl.output().index==0
                click(b["hold"])
                assert ctl.output().index==1
                board_on_air(mod,ctl,b,out,suffix)
                assert ctl.key(53,False) and not ctl.live
                ctl.live = LAYOUT
                ctl.suspend("display")
                assert not ctl.live and not ctl.is_visible
                ctl.live = LAYOUT
                layout.return_value=None
                ctl.tick()
                assert not ctl.live and not ctl.is_visible and not ctl.held
            assert alert.call_count==1 and not ctl.screen.isVisible()
        finally:
            ctl.close()
    print("PASS","TouchStage",suffix)


def personal_notes(base, out, suffix):
    """Use real AppKit drawing with separate, hidden presenter and output views."""
    mod = plugin("touchstage",base)
    ctl = mod.create()
    sample = Path(__file__).resolve().parents[1]/"assets/plugin-previews/沿海笔记.mdpnotes"

    def event(x,y):
        e = Mock()
        u,v,w,h = ctl.stage.paper()
        e.locationInWindow.return_value = ctl.stage.convertPoint_toView_(A.NSMakePoint(u+w*x,v+h*y),None)
        e.subtype.return_value = 0
        return e

    def audience():
        rep = render(ctl.audience,None,"public")
        return bytes(rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG,{}))

    def resize(size):
        ctl.win.setContentSize_(A.NSMakeSize(*size))
        ctl.arrange()
        validate_buttons(b,ctl.view)
        visible = [v for v in (ctl.stage,ctl.thumb,ctl.reference) if not v.isHidden()]
        for i,v in enumerate(visible):
            assert A.NSContainsRect(ctl.view.bounds(),v.frame())
            for control in (*visible[:i],*b.values()):
                if not control.isHidden():
                    assert not A.NSIntersectsRect(v.frame(),control.frame()), (v.frame(),control.frame())

    with patch.object(SDK,"dp_layout",return_value=LAYOUT), \
            patch.object(mod.C,"alert",return_value=2) as alert, \
            patch.object(mod.Paint,"save_location",return_value=None) as save, \
            patch.object(A,"NSOpenPanel") as panel, \
            patch.object(mod.MDPTouchStage,"located",return_value=True):
        try:
            ctl.build()
            ctl.tick()
            ctl.screen.setFrame_display_(A.NSMakeRect(0,0,800,450),False)
            b = {**ctl.bar.buttons,**ctl.controls}
            pdf = ctl.deck
            click(b["notes"])
            assert ctl.deck.personal and ctl.output() is pdf
            assert b["board"].isHidden() and b["demo"].isHidden()
            p = panel.openPanel.return_value
            p.runModal.return_value = A.NSModalResponseOK
            p.URL.return_value = A.NSURL.fileURLWithPath_(str(sample))
            click(b["open"])
            notes = ctl.notes
            assert ctl.reference.content() is pdf and ctl.stage.content() is notes
            assert not ctl.unsaved and [len(bd.strokes) for bd in notes.boards]==[42,21,21]
            for size in (mod.V.MIN_SIZE,(808,530),(744,1080),(1220,714)):
                resize(size)
                if size[0]==744:
                    render(ctl.view,out,"touchstageNotesVertical"+suffix)
            render(ctl.view,out,"touchstageNotes"+suffix)
            click(b["start"])
            assert "个人笔记" in alert.call_args.args[1] and not ctl.live
            click(b["notes"])
            assert ctl.deck is pdf and not pdf.board.strokes
            # Keep one public mark. Only that layer may accompany the PDF.
            ctl.input("begin",event(.26,.308))
            ctl.input("move",event(.325,.299))
            ctl.input("end",event(.325,.299))
            assert pdf.dirty
            public = pdf.snapshot()
            ctl.live = LAYOUT
            ctl.refresh()
            original = audience()
            click(b["notes"])
            assert ctl.thumb.isHidden() and ctl.reference.content() is pdf
            assert ctl.output() is pdf and original==audience()
            assert not any(b[k].isEnabled() for k in ("open","save","draft"))
            resize((1120,725))
            render(ctl.view,out,"touchstageNotesLive"+suffix)
            for key in ("laser","spot","pen"):
                click(b[key])
                ctl.input("begin",event(.43,.52))
                ctl.input("move",event(.54,.58))
                with patch.object(SDK,"pen_pressure",return_value=.7):
                    ctl.input("pressure",event(.54,.58))
                assert audience()==original, key
                ctl.input("end",event(.54,.58))
                assert audience()==original and pdf.snapshot()==public
            assert notes.dirty and len(notes.board.strokes)==43
            click(b["focus"])
            resize(mod.V.MIN_SIZE)
            assert ctl.reference.isHidden() and not ctl.thumb.isHidden()
            assert audience()==original
            click(b["focus"])
            click(b["hold"])
            click(b["next"])
            assert ctl.deck.index==pdf.index==1 and ctl.output().index==0
            assert audience()==original
            click(b["blank"])
            black = audience()
            assert black!=original
            click(b["blank"])
            assert audience()==original
            click(b["hold"])
            assert ctl.output() is pdf and audience() not in (original,black)
            click(b["start"])
            assert ctl.deck is pdf and not ctl.live and ctl.notes is notes
            click(b["notes"])
            click(b["prev"])
            assert ctl.deck is notes and notes.dirty and notes.index==pdf.index==0
            save.return_value = str(Path(base)/("handout-"+suffix+".pdf"))
            click(b["save"])
            assert "个人笔记" in save.call_args.args[2] and ctl.job
            for _ in range(len(notes)):
                ctl.writePage_(ctl.writer)
            assert not ctl.job and notes.dirty and pdf.dirty
            assert len(mod.D.Deck(save.return_value))==len(notes)
            click(b["open"])  # cancel replacement of edited notes
            assert ctl.deck is notes and notes.dirty
            click(b["notes"])
            ctl.open_doc(True)
            assert ctl.deck is pdf and ctl.notes is notes and "个人笔记" in alert.call_args.args[0]
            click(b["notes"])
            save.return_value = str(Path(base)/("local-"+suffix+".mdpnotes"))
            click(b["draft"])
            assert not notes.dirty and pdf.dirty and pdf.snapshot()==public
            assert len(mod.Notes.Notes.load(pdf,save.return_value).board.strokes)==43
            ctl.suspend("display")
            assert ctl.deck is pdf and ctl.notes is notes and not ctl.is_visible
            click(b["notes"])
            ctl.live = LAYOUT
            ctl.suspend("sleep")
            assert ctl.deck is pdf and not ctl.live and not ctl.is_visible
            alert.return_value = 1
            ctl.open_doc(True)
            assert ctl.deck is not pdf and ctl.notes is None and not ctl.unsaved
        finally:
            ctl.close()
    print("PASS","TouchStage","notes + private audience pixels",suffix)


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
            ink_pages(base, args.out, title)
            stage(base, args.out, title)
            personal_notes(base, args.out, title)


if __name__ == "__main__":
    main()
