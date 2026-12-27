"""Isolated real AppKit dispatch tests. Caller guards Quartz and config."""
from unittest.mock import patch
from AppKit import NSApplication, NSImageView, NSSegmentedControl, NSSlider, NSMakePoint
import hid_bridge as HB
import dptouch_display as DP
import dptouch_engine as E
import dptouch_window as UI


def verify_preview_files(pid, mod, ctl):
    """Exercise the frozen interpreter, PyObjC bridges and one disposable export."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    if pid=="touchmeasure":
        assert ctl.example and not ctl.is_visible and not ctl.live
        plan = ctl.session.plan
        assert mod.G.reading(plan.chosen,plan.scale)==("24 m²","周长 20 m")
        ctl.performAction_(ctl.buttons["base"])
        assert not plan.scale
        ctl.performAction_(ctl.buttons["undo"])
        assert "24\tm²" in mod.G.report(plan.items,plan.scale,True)
        view = ctl.view
        rep = view.bitmapImageRepForCachingDisplayInRect_(view.bounds())
        view.cacheDisplayInRect_toBitmapImageRep_(view.bounds(),rep)
        assert rep and rep.pixelsWide()>=mod.V.SIZE[0]
        for key in ("tilted","front","0","base","base"):
            ctl.performAction_(ctl.buttons[key])
        assert ctl.setup_open and ctl.proposal
        ctl.planeAction_(ctl.plane_buttons["apply"])
        assert not ctl.setup_open and ctl.session.plan.plane
        ctl.performAction_(ctl.buttons["1"])
        assert ctl.session.readout()==("240 cm²","周长 64 cm")
        with TemporaryDirectory() as tmp:
            output = Path(tmp)/"measurement.pdf"
            assert mod.PDF.save(output,ctl.session.plan,True)==1
            assert output.read_bytes().startswith(b"%PDF-")
        ctl.performAction_(ctl.buttons["tilted"])
        assert ctl.session.plan is plan
        return "courtyard, rectangle preview, rectified memo area and PDF export"
    if pid == "touchproof":
        assert not ctl.is_visible and not ctl.live
        assert not any(w.isVisible() for w,v in ctl.surfaces)
        v = ctl.view
        assert not v.controls["start"].isEnabled()
        ctl.performAction_(v.controls["match"])
        for _ in range(10):
            if not ctl.align_timer:
                break
            ctl.alignFrame_(ctl.align_timer)
        assert ctl.alignment.ready and ctl.alignment.rows==((0,0),(1,1),(2,2))
        ctl.performAction_(v.controls["m_row0"])
        ctl.performAction_(v.controls["m_split"])
        assert ctl.alignment.summary[:3]==(2,1,1)
        ctl.performAction_(v.controls["m_undo"])
        ctl.performAction_(v.controls["m_apply"])
        assert not ctl.alignment and ctl.session.order.rows==((0,0),(1,1),(2,2))
        ctl.performAction_(v.controls["diff"])
        assert ctl.session.found.total==3
        ctl.performAction_(v.controls["after"])
        assert ctl.session.selected==0 and ctl.session.camera.zoom>1
        rep = v.bitmapImageRepForCachingDisplayInRect_(v.bounds())
        v.cacheDisplayInRect_toBitmapImageRep_(v.bounds(),rep)
        assert rep and rep.pixelsWide()>=mod.V.W
        ctl.performAction_(v.controls["book"])
        ctl.performAction_(v.controls["rspot"])
        book = ctl.review.book
        assert len(book.items)==1
        batch = mod.Rv.Batch(ctl.session,book,True)
        while not batch.step():
            pass
        assert len(batch.pending)==4 and batch.duplicate==1
        batch.commit(book)
        with TemporaryDirectory() as td:
            draft,pdf = Path(td)/"probe.mdpproof",Path(td)/"probe.pdf"
            mod.report.save_draft(draft,ctl.session.docs,book.snapshot())
            assert mod.Rv.read(draft,book.identity)==book.snapshot()
            book.saved = book.items
            job = mod.report.Export(pdf,ctl.session.docs,book.snapshot())
            while not job.step():
                pass
            assert job.total==3 and pdf.read_bytes().startswith(b"%PDF")
        ctl.performAction_(v.controls["rback"])
        for count in (2,0):
            ctl.performAction_(v.controls["next"])
            assert ctl.session.found.total==count
        ctl.performAction_(v.controls["wipe"])
        assert ctl.session.mode==mod.P.WIPE and not ctl.live
        ctl.performAction_(v.controls["clear"])
        assert not any(ctl.session.docs) and not ctl.session.found
        return "3 / 2 / 0 visual changes, 5 records, draft round trip, 3-page crop report, wipe and clear"
    if pid == "touchview":
        assert not ctl.is_visible and not ctl.output.isVisible()
        assert not ctl.buttons["select"].isEnabled() and not ctl.feed and not mod.Feed._handle
        ctl.zoom(3)
        ctl.locate((.74,.47))
        assert ctl.camera.zoom == 3 and ctl.camera.center[0] > .7
        ctl.performAction_(ctl.buttons["rows"])
        reference = ctl.camera
        ctl.performAction_(ctl.buttons["hold"])
        ctl.zoom(4)
        assert ctl.framing.held and ctl.framing.cameras[0]==reference
        assert ctl.framing.active==1 and ctl.camera.zoom==4
        ctl.performAction_(ctl.buttons["ink"])
        sheet = ctl.ink
        left,top,w,h = sheet.bounds
        for phase,u in (("down",.1),("move",.6),("up",.8)):
            ctl.drag(ctl.canvas,phase,(left+w*u,top+h/2))
        assert ctl.editing and len(sheet.board.strokes)==1 and not ctl.feed
        rep = ctl.view.bitmapImageRepForCachingDisplayInRect_(ctl.view.bounds())
        ctl.view.cacheDisplayInRect_toBitmapImageRep_(ctl.view.bounds(),rep)
        assert rep and rep.pixelsWide() >= mod.V.W
        ctl.performAction_(ctl.buttons["done"])
        ctl.performAction_(ctl.buttons["rows"])
        assert not ctl.ink and not sheet.renderer and not sheet.board.strokes
        ctl.performAction_(ctl.buttons["freeze"])
        assert ctl.frozen and ctl.editing and not ctl.feed
        ctl.performAction_(ctl.buttons["done"])
        ctl.performAction_(ctl.buttons["freeze"])
        assert not ctl.ink
        if ctl.supported:
            feed = mod.Feed.create()
            assert feed.state() == "idle" and not feed.startInView_displayNumber_(None,0)
            frame = mod.V.R(0,0,100,72)
            assert not feed.showFirstPane_frame_secondPane_frame_(frame,frame,frame,frame)
            assert feed.respondsToSelector_("selectWindowForDisplay:controlDisplay:primaryDisplay:")
            assert feed.respondsToSelector_("selectCanvasOnDisplay:bounds:region:")
            assert not feed.showCanvasIn_crop_clockwise_(frame,mod.V.R(0,0,1,1),0)
            assert not feed.setFirstPaneHeld_(True)
            assert not feed.setPictureHeld_(True)
            feed.stop()
            assert feed.state() == "stopped"
            return "single / dual practice + held ink + cleanup + idle native layer (no picker)"
        return "practice only (no native component)"
    if pid == "touchtrace":
        from Foundation import NSMutableData
        import Quartz as Q
        assert not ctl.live and ctl.overlay.ignoresMouseEvents()
        assert not ctl.win.isVisible() and not ctl.overlay.isVisible()
        ctl.performAction_(ctl.buttons["street"])
        ctl.performAction_(ctl.buttons["guides"])
        ctl.guideAction_(ctl.guide_buttons["study"])
        assert ctl.draft.overview and ctl.guide.mode==0
        ctl.guideAction_(ctl.guide_buttons["apply"])
        assert ctl.guide.mode==mod.Guides.TWO and not ctl.draft and not ctl.live
        ctl.performAction_(ctl.buttons["demo"])
        assert not ctl.guide.mode
        ctx = Q.CGBitmapContextCreate(None,660,440,8,2640,Q.CGColorSpaceCreateDeviceRGB(),
                                      Q.kCGImageAlphaPremultipliedLast)
        sheet = mod.G.Surface((0,0,660,440),(0,0,660,440),(660,440))
        mod.Paint.render(ctx,sheet,mod.I.DEMO,mod.G.Pose(),True,.7)
        data = NSMutableData.data()
        dest = Q.CGImageDestinationCreateWithData(data,"public.png",1,None)
        Q.CGImageDestinationAddImage(dest,Q.CGBitmapContextCreateImage(ctx),{})
        assert Q.CGImageDestinationFinalize(dest)
        with TemporaryDirectory(prefix="mipad-trace-") as tmp:
            path = Path(tmp)/"study.png"
            path.write_bytes(bytes(data))
            ctl.replace_image(mod.I.read(path))
            assert ctl.image.size==(660,440) and ctl.image.pixels
            ctl.performAction_(ctl.buttons["rotate"])
            assert ctl.pose.angle==90 and not ctl.live
            mod.Paint.render(ctx,sheet,ctl.image,ctl.pose)
        return "passive layer + vector study + bounded PNG round trip"
    if pid == "touchport":
        work = (-1024,35,1024,701)
        first,second = mod.L.split(work,vertical=True)
        assert first[1]+first[3]+8==second[1] and second[1]+second[3]==736
        with TemporaryDirectory(prefix="mipad-workspace-check-") as tmp:
            plan = mod.Space.Plan((mod.Space.Member("demo.reader","资料","tablet","fit"),
                                   mod.Space.Member("demo.notes","笔记","mac","left")),True)
            book = mod.Library(tmp)
            book.save("练习",plan)
            assert mod.Library(tmp).plans=={"练习":plan}
            book.delete("练习")
            assert not mod.Library(tmp).plans
        studio = mod.Studio.D.Studio(mod.Space.Plan(),None)
        line, = mod.Studio.D.dividers(studio.tiles)
        before = studio.tiles
        studio.begin("divider",line.center,line)
        studio.cycle()
        studio.commit()
        assert studio.tiles!=before
        studio.history(True)
        assert studio.tiles==before and not studio.complete
        return "two-window geometry + saved workspace round trip + offline divider"
    if pid not in ("touchink","touchstage"):
        return ""
    pen = mod.I.Pen()
    stage = pid == "touchstage"
    board = ctl.deck.board if stage else ctl.board
    size = ctl.deck.sizes[0] if stage else (640,480)
    board.begin(pen,size,(40,60),.22,0.)
    board.move((320,240),.9,.32)
    board.end()
    with TemporaryDirectory(prefix="mipad-preview-files-") as tmp:
        draft = mod.T.Draft
        surface = ctl.deck.surface if stage else draft.overlay(size)
        notes = Path(tmp)/"notes.mdpink"
        points = ctl.deck.boards if stage else [board]
        notes.write_bytes(draft.encode(surface,points))
        assert len(draft.load(notes,surface)[0].strokes)==1
        selection = mod.T.Edit.Selection()
        selection.toggle(board)
        selection.action("selAll",board,size)
        import dptouch_ink_text as T
        import dptouch_ink_text_ui as Review
        sample = T.prepare(selection.marks,size)
        assert T.binary().is_file() and sample.strokes==1 and sample.request[:4]==b"INK1"
        assert "selText" in ctl.bar.buttons and Review.source(None,ctl) is None
        task = T.Worker(sample.request,"zh")
        task.cancel()
        task.run()
        assert task.done.is_set() and task.cancelled and not task.result
        crop = mod.T.Edit.cutout(selection.marks,size)
        # Exercise the frozen PyObjC PNG bridge without using the system clipboard.
        isolated = mod.A.NSPasteboard.pasteboardWithUniqueName()
        if isolated is None:
            raise RuntimeError("private pasteboard unavailable")
        try:
            mod.T.Edit.publish(crop,pasteboard=isolated)
            assert bytes(isolated.dataForType_(mod.A.NSPasteboardTypePNG))==crop
            Review.publish("一行\nLine 2",pasteboard=isolated)
            assert isolated.stringForType_(mod.A.NSPasteboardTypeString)=="一行\nLine 2"
        finally:
            isolated.releaseGlobally()
        if stage:
            path = Path(tmp)/"annotated.pdf"
            job = mod.D.Export(ctl.deck,path)
            while not job.step():
                pass
            result = mod.D.Deck(path)
            assert result.sizes==ctl.deck.sizes and not mod.D._has_empty_offset(path)
            paper = mod.N.Notebook()
            paper.board.strokes = board.strokes
            paper.insert()
            paper.style(shape="p",paper="d")
            editable = Path(tmp)/"lesson.mdpboard"
            paper.save(editable)
            book = mod.N.Notebook.load(editable)
            assert book.board.strokes and len(book)==2 and book.sheets==paper.sheets
            static = Path(tmp)/"lesson.pdf"
            publish = mod.D.Export(book,static)
            while not publish.step():
                pass
            assert mod.D.Deck(static).sizes==paper.sizes
            source = ctl.deck
            ctl.performAction_(ctl.controls["notes"])
            assert ctl.deck.personal and ctl.output() is source
            ctl.deck.board.strokes = board.strokes
            personal = Path(tmp)/"lesson.mdpnotes"
            ctl.deck.save(personal)
            notes = mod.Notes.Notes.load(source,personal)
            assert notes.board.strokes and notes.source is source and not notes.dirty
            handout = mod.Notes.Handout(notes)
            facing = Path(tmp)/"personal.pdf"
            job = mod.D.Export(handout,facing)
            while not job.step():
                pass
            assert mod.D.Deck(facing).sizes==handout.sizes and handout.sizes!=source.sizes
            ctl.performAction_(ctl.controls["notes"])
            assert ctl.deck is source and not ctl.unsaved
            source.steps = mod.Steps.practice()
            ctl.performAction_(ctl.controls["steps"])
            ctl.performAction_(ctl.controls["stepNext"])
            assert source.steps.count==8 and source.steps.pages[0].shown==1
            key = Path(tmp)/"guide.mdpsteps"
            source.steps.save(source,key)
            source.steps = mod.Steps.Plan.load(source,key)
            assert source.steps.pages[0].shown==0
            exercise = Path(tmp)/"exercise.pdf"
            job = mod.D.Export(mod.Worksheet(source),exercise)
            while not job.step():
                pass
            assert mod.D.Deck(exercise).sizes==source.sizes
            ctl.performAction_(ctl.controls["steps"])
            assert not ctl.unsaved
            with patch.object(mod.SDK._PLUG,"host",return_value=None):
                ctl.performAction_(ctl.controls["hands"])
                guide = ctl.hands.guide
                assert guide and not guide.ready and not guide.buttons["enable"].isEnabled()
                ctl.guideHands_(guide.buttons["zoom"])
                assert guide.key=="zoom"
                ctl.guideHands_(guide.buttons["exit"])
                assert not ctl.hands.guide and not ctl.hands.active
            ctl.performAction_(ctl.controls["pages"])
            atlas = ctl.atlas
            for _ in range(3):
                ctl.atlasTick_(atlas.timer)
            assert len(atlas.cache)==3 and all(atlas.cache.values()) and not atlas.timer
            ctl.atlasAction_(atlas.buttons["edit"])
            atlas.sequence.setStringValue_("3, 2")
            ctl.atlasAction_(atlas.buttons["read"])
            ctl.atlasAction_(atlas.buttons["run"])
            assert not ctl.atlas and source.order==(2,1) and source.index==2
            assert ctl.thumb.page_index(source)==1
            ctl.clock.seconds = 77
            ctl.performAction_(ctl.controls["pace"])
            review = ctl.review
            assert review and ctl.pace.total()==77
            ctl.paceAction_(review.buttons["plus5"])
            ctl.paceAction_(review.buttons["pick0"])
            ctl.paceAction_(review.buttons["replay"])
            assert ctl.atlas.model.draft==(2,) and source.order==(2,1)
            ctl.atlas.close()
            return "ink copy + PDF + whiteboard + notes + handout + 8 steps + raster worksheet + hand guide + order + rehearsal"
        data = mod.Paint.png(board,size)
        image = mod.Paint.A.NSBitmapImageRep.imageRepWithData_(data)
        assert image and image.pixelsWide()==1280 and image.pixelsHigh()==960
        assert image.colorAtX_y_(8,8).alphaComponent()==0
        from zipfile import ZipFile
        ctl.book.insert()
        ctl.book.insert()
        ctl.board.strokes = board.strokes
        editable = Path(tmp)/"overlay.mdpink"
        ctl.book.save(editable,size)
        pages = mod.B.Pages.load(editable,size)
        assert [len(b.strokes) for b in pages.boards]==[1,0,1] and pages.index==2
        photos = Path(tmp)/"illustrations.zip"
        job = mod.B.Images(pages,size,photos)
        while not job.step():
            pass
        with ZipFile(photos) as z:
            assert z.namelist()==["page-01.png","page-02.png","page-03.png"]
            assert z.read("page-01.png")==z.read("page-03.png") and z.testzip() is None
        return "ink draft + isolated copy + 3 transparent pages + PNG archive"


def _verify_pen_guide(app, module, fire):
    import AppKit as A
    import Quartz as Q
    import dptouch_pen_alignment as PA
    import dptouch_pen_guide as PG
    import dptouch_pro_pen as PP
    from unittest.mock import Mock
    win = app.win
    initial = app.enabled
    surface = PA.Surface(721, 90, 720, 1080)
    expected = (surface, PA.IDENTITY, 123., 44)
    panel = PG.PenGuideWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        A.NSMakeRect(0, 0, 720, 1080), A.NSWindowStyleMaskBorderless, A.NSBackingStoreBuffered, False)
    panel.setReleasedWhenClosed_(False)
    view = PG.PenGuideView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 720, 1080))
    try:
        app.enabled = True
        with patch.object(app.engine, 'alignment_context', return_value=expected) as current:
            UI.PEN.refresh_alignment(win)
            assert win.c['pen_align'].isEnabled() and not win.c['pen_align_reset'].isEnabled()
            with patch.object(PG, 'start', return_value=True) as opening:
                fire(win.c['pen_align'])
                opening.assert_called_once_with(app)
            view.configure(app, expected)
            panel.setContentView_(view)
            app._pen_guide_window = panel
            assert not panel.isVisible() and not view.is_current()
            view.is_current = lambda: True  # The panel stays off screen throughout.
            other = Mock()
            other.subtype.return_value = 0
            view.mouseDown_(other)
            other.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint
            other.deviceID.return_value = PP.DEVICE_ID+1
            view.mouseDown_(other)
            assert not view.guide.samples and view.apply_button.isHidden()

            def pen_down(point):
                event = Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseDown, (11, 22), 0)
                for field, value in ((Q.kCGMouseEventSubtype, Q.kCGEventMouseSubtypeTabletPoint),
                                     (Q.kCGTabletEventDeviceID, PP.DEVICE_ID),
                                     (Q.kCGTabletEventPointX, round((point[0]+.006)*PP.XY_MAX)),
                                     (Q.kCGTabletEventPointY, round((point[1]-.004)*PP.XY_MAX))):
                    Q.CGEventSetIntegerValueField(event, field, value)
                view.mouseDown_(A.NSEvent.eventWithCGEvent_(event))

            pen_down(PA.ANCHORS[0])
            assert len(view.guide.samples) == 1
            fire(view.retry_button)
            assert not view.guide.samples
            for point in PA.ANCHORS:
                rep = view.bitmapImageRepForCachingDisplayInRect_(view.bounds())
                view.cacheDisplayInRect_toBitmapImageRep_(view.bounds(), rep)
                assert rep.pixelsWide() > 0
                pen_down(point)
            assert view.guide.result and not view.apply_button.isHidden()
            assert app.cfg.get('pen_alignment') == {}
            fire(view.apply_button)
            assert not view.guide.samples and app._pen_guide_window is None
            profile = PA.lookup(module.load_cfg()['pen_alignment'], surface)
            assert abs(profile.dx+.006) < .0001 and abs(profile.dy-.004) < .0001
            current.return_value = (surface, profile, 123., 44)
            UI.PEN.refresh_alignment(win)
            assert win.c['pen_align_reset'].isEnabled()
            fire(win.c['pen_align_reset'])
            assert not module.load_cfg()['pen_alignment']
            current.return_value = None
            UI.PEN.refresh_alignment(win)
            assert not win.c['pen_align'].isEnabled() and not PG.start(app)
    finally:
        PG.discard(app)
        app.enabled = initial


def _verify_mirror_guide(app, module, fire):
    import AppKit as A
    import Quartz as Q
    import dptouch_mapping as MAP
    import dptouch_pen_guide as PG
    import dptouch_pro_pen as PP
    import dptouch_viewport as VP
    win, enabled = app.win, app.enabled
    target = dict(kind='tablet', panel=True, takeover=True, id=721, mirrored=True,
                  mirror_of=301, rect=(0, 0, 1280, 800))
    pair = module.MIRROR.Pair(301, 721, True)
    screen = VP.surface(target, 0)
    initial = MAP.for_target(target, {}).viewport
    expected = (screen, initial, 55., 42)
    rect = A.NSMakeRect(0, 0, 1280, 800)
    panel = PG.PenGuideWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        rect, A.NSWindowStyleMaskBorderless, A.NSBackingStoreBuffered, False)
    panel.setReleasedWhenClosed_(False)
    view = PG.PenGuideView.alloc().initWithFrame_(rect)
    try:
        app.enabled = True
        with (patch.dict(app.cfg, pro_pen=True, mirror_viewports={}, panel_rotation='auto', panel_fit='auto'),
              patch.object(app.engine, 'target', target),
              patch.object(app.engine, 'update'),
              patch.object(module.MIRROR, 'current', return_value=pair),
              patch.object(app.engine, 'alignment_context', return_value=expected) as current):
            UI.PANEL.refresh_mapping(win)
            button, reset = win.c['mirror_measure'], win.c['mirror_reset']
            assert not button.isHidden() and button.isEnabled() and reset.isHidden()
            with patch.object(PG, 'start', return_value=True) as opening:
                fire(button)
                opening.assert_called_once_with(app, mirror=True)
            view.configure(app, expected)
            panel.setContentView_(view)
            app._pen_guide_window = panel
            assert view.mirror and not panel.isVisible() and not view.is_current()
            view.is_current = lambda: True
            for x, y in view.guide.anchors:
                event = Q.CGEventCreateMouseEvent(None, Q.kCGEventLeftMouseDown, (3, 4), 0)
                for field, value in ((Q.kCGMouseEventSubtype, Q.kCGEventMouseSubtypeTabletPoint),
                                     (Q.kCGTabletEventDeviceID, PP.DEVICE_ID),
                                     (Q.kCGTabletEventPointX, round(x*PP.XY_MAX)),
                                     (Q.kCGTabletEventPointY, round((.5+(y-.5)*.8/initial[3])*PP.XY_MAX))):
                    Q.CGEventSetIntegerValueField(event, field, value)
                view.mouseDown_(A.NSEvent.eventWithCGEvent_(event))
            assert view.guide.result and not view.apply_button.isHidden()
            assert not app.cfg.get("mirror_viewports")
            fire(view.apply_button)
            cfg = module.load_cfg()
            assert not cfg.get("pen_alignment")
            viewport = VP.lookup(cfg['mirror_viewports'], screen)
            assert abs(viewport[3]-.8) < .0001
            current.return_value = (screen, viewport, 55., 42)
            UI.PANEL.refresh_mapping(win)
            assert "实测" in win.c['panel_detail'].stringValue() and not reset.isHidden()
            assert not UI.check_layout(win.c['settings_scroll'].documentView())
            current.return_value = None
            UI.PANEL.refresh_mapping(win)
            assert reset.isEnabled() and not button.isEnabled()
            fire(reset)
            assert not module.load_cfg()['mirror_viewports'] and reset.isHidden()
    finally:
        PG.discard(app)
        app.enabled = enabled
        module.save_cfg(app.cfg)
        UI.PANEL.refresh_mapping(win)


def _verify_plugin_market(app, fire):
    import dptouch_plugin as P
    import dptouch_extensions as X
    from unittest.mock import Mock
    win = app.win
    win.page = "plugins"
    import threading
    db = {}
    def read(pid=P.DEFAULT_ID, base=None):
        return db.get(pid)

    def cancel_check(control, item):
        # Exercise the native buttons and real confirmation. Replace the worker
        # boundary only, so this never needs the network or writes a package.
        pid = item["id"]
        release = dict(ok=True, id=pid, page=P.releases_page(pid), version="v9.0.1", size=1024)
        with patch.object(threading, "Thread") as worker, patch.object(app, "_ask", return_value=1) as cancel:
            fire(control)
            assert worker.call_args.kwargs["args"] == (pid,)
            worker.return_value.start.assert_called_once()
            assert app._plug_busy == "check"
            assert app._plug_pending.get("pid") == pid
            app._plug_in = ("check", release, pid)
            app._plug_tick()
            cancel.assert_called_once()
            body = cancel.call_args.args[1]
            assert release["page"] in body and item["access"] in body and "v9.0.1" in body
            assert not app._plug_busy and app._plug_pending is None
            worker.return_value.start.assert_called_once()

    with (patch.object(P, "installed", side_effect=read),
          patch.object(P, "load") as load, patch.object(P, "install_from_zip") as put,
          patch.object(win, "_market_later_"), patch.object(app, "_sync_kb_item"),
          patch.object(app, "_plug_versions", {}),
          patch.object(P, "download") as download):
        for step in ("new", "upgrade", "legacy", "installed"):
            for item in P.DISPLAY_PLUGINS:
                pid = item["id"]
                version, digest, _ = P.LEGACY_INSTALLS[pid]
                if step == "upgrade":
                    db[pid] = dict(id=pid, version="0.0.1", source="preview")
                elif step == "legacy":
                    db[pid] = dict(id=pid, version=version, sha256=digest, source="preview")
                elif step == "installed":
                    db[pid] = dict(id=pid, version="1.2.3", sha256="a"*64, tree_sha256="b"*64,
                                   source=P.releases_page(pid))
            win._relayout(animate=False)
            win.market_changed(full=False)
            X.sync_menu(app)
            doc = win.c["market_scroll"].documentView()
            assert not UI.check_layout(doc), UI.check_layout(doc)
            if step in ("new", "installed"):
                with patch.object(threading, "Thread") as worker, patch.object(app, "_warn") as message:
                    fire(win.c["head_btn"])
                    if step == "new":
                        worker.assert_not_called()
                        message.assert_called_once()
                    else:
                        assert worker.call_args.kwargs["args"] == (tuple(db),)
                        assert not win.c["head_btn"].isEnabled()
                        results = dict.fromkeys(db, "v1.2.3")
                        results.update(touchport="v2.1.0", touchtrace=None)
                        app._plug_in = ("updates", results, None)
                        app._plug_tick()
                        assert win.c["head_btn"].isEnabled()
                        title, body = message.call_args.args
                        assert title == "1 个插件可更新" and "窗口投送" in body and "透写台" in body
                        assert "v2.1.0" in win._plugin_status(P.get("touchport"), db["touchport"])[0]
            for item in P.DISPLAY_PLUGINS:
                pid = item["id"]
                button = win.c["mk_%s_main" % pid]
                menu = app._display_plugin_menu[pid]
                if step == "new":
                    import dptouch_gallery as gallery
                    tile = win.c["mk_%s_preview" % pid]
                    assert tile.target() == win and str(tile.action()) == "onPluginPreview:"
                    # Check the real gallery panel offscreen. Intercept only its
                    # presentation when dispatching the actual thumbnail action.
                    panel = gallery.preview_panel(win, pid)
                    assert not panel.isVisible() and item["name"] in panel.title()
                    assert not UI.check_layout(panel.contentView())
                    art = next(v.image() for v in panel.contentView().subviews()
                               if isinstance(v, NSImageView))
                    assert art.isValid() and 360 <= art.size().width <= 800
                    with patch.object(gallery, "preview_panel") as build:
                        fire(tile)
                        build.assert_called_once_with(win, pid)
                        build.return_value.makeKeyAndOrderFront_.assert_called_once_with(None)
                        win._preview_win = None
                    assert button.title() == "安装" and menu.isHidden()
                    assert str(win.c["mk_%s_open" % pid].action()) == "onMarketOpenPid:"
                    cancel_check(button, item)
                elif step == "upgrade":
                    assert button.title() == "更新" and menu.isHidden()
                    cancel_check(button, item)
                else:
                    assert button.title() == "打开" and not menu.isHidden()
                    update = win.c["mk_%s_upd" % pid]
                    assert update.title() == "更新"
                    cancel_check(update, item)
                    ctl = Mock(is_visible=True)
                    with patch.dict(app._plug_ctls, {pid: ctl}):
                        fire(button)
                        assert button.title() == "收起" and "收起" in menu.title()
                        fire(menu)
                        assert ctl.toggle.call_count == 2
        download.assert_not_called()
        # Verify two installed cards on one row and straddling a row break.
        # Installed extension data and menu actions are all synthetic.
        for other in ((), ("touchkeys",)):
            ids = (*other, "touchcanvas", "aiworkshop")
            records = {pid: dict(version="0.0.1") for pid in ids}
            with (patch.object(P, "installed", side_effect=lambda pid=P.DEFAULT_ID, base=None: records.get(pid)),
                  patch.object(app, "actPluginToggle_") as toggle,
                  patch.object(app, "actPluginUpdate_") as update):
                win._relayout(animate=False)
                buttons = [win.c["mk_"+pid+"_main"] for pid in ids]
                coords = [(-b.frame().origin.y, b.frame().origin.x) for b in buttons]
                assert coords == sorted(set(coords)), coords
                assert (coords[-2][0] == coords[-1][0]) == (not other), coords
                for pid, button in zip(ids, buttons):
                    fire(button)
                    toggle.assert_called_with(pid)
                fire(win.c["mk_touchcanvas_upd"])
                update.assert_called_once_with("touchcanvas")
        load.assert_not_called()
        put.assert_not_called()
    X.sync_menu(app)


def verify_native_controls(app, report):
    win = app.win
    saved_cfg = dict(app.cfg)
    saved_page = win.page
    saved_tgt = getattr(app, '_disp_tgt', None)
    saved_opts = getattr(app, '_disp_opts', [])
    dispatch = NSApplication.sharedApplication().sendAction_to_from_
    def fire(control):
        assert dispatch(control.action(), control.target(), control)
    try:
        import sys
        module = sys.modules[app.__class__.__module__]
        _verify_plugin_market(app, fire)
        report('独立插件 AppKit 预览、在线安装与更新确认、取消零下载、旧版兼容、菜单栏及打开与收起派发通过')
        defaults = module.DEFAULTS
        assert defaults['edid_correct'] is True, 'verified geometry must default to automatic'
        import tempfile, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            config = Path(td) / 'config.json'
            for raw, expected in (({}, True), ({'edid_correct': False}, False), ({'edid_correct': True}, True)):
                config.write_text(json.dumps(raw))
                with patch.object(module, 'CFG_PATH', str(config)), patch.object(module, '_migrate_legacy_paths'):
                    assert module.load_cfg()['edid_correct'] is expected
                assert json.loads(config.read_text()) == raw
        win.page = 'display'
        win._relayout(animate=False)
        with patch.object(module, 'open_prefs') as opening, patch.object(DP, 'apply') as changing:
            preview = win.c['panel_preview']
            for idx, angle in enumerate(('auto', 0, 90, 180, 270)):
                rotation = win.c['panel_rotation']
                rotation.setSelectedSegment_(idx)
                fire(rotation)
                assert module.load_cfg()['panel_rotation'] == angle
                for index, policy in enumerate(('auto', 'full', 'fit')):
                    fit = win.c['panel_fit']
                    fit.setSelectedSegment_(index)
                    fire(fit)
                    assert module.load_cfg()['panel_fit'] == policy
                    assert preview is win.c['panel_preview']
                    if angle != 'auto':
                        assert preview.panel.angle == angle
                    if policy == 'full':
                        assert not preview.panel.bars
                    rep = preview.bitmapImageRepForCachingDisplayInRect_(preview.bounds())
                    preview.cacheDisplayInRect_toBitmapImageRep_(preview.bounds(), rep)
            rotation.setSelectedSegment_(0)
            fit.setSelectedSegment_(0)
            fire(rotation)
            issues = UI.check_layout(win.c['settings_scroll'].documentView())
            assert not issues, issues
            changing.assert_not_called()
            opening.assert_not_called()
            fire(win.c['panel_settings'])
            opening.assert_called_once_with(module.DISPLAY_PREFS_URLS)
        report('方向与镜像 AppKit 预览、开关组合及只读边界通过')
        placement = module.PLACEMENT
        with (patch.object(placement, 'open_panel') as opening,
              patch.object(placement.M, 'placement', return_value=None),
              patch.object(placement.M, '_launch') as launching):
            fire(win.c['display_placement'])
            opening.assert_called_once_with(app)
            floating = placement.MDPPlacementPanel.alloc().init().configure(app)
            try:
                fire(floating.buttons['left'])
                assert not floating.win.isVisible()
                assert floating.proposal == placement.DEMO.place('left', 1)
                assert not floating.buttons['apply'].isEnabled()
                floating.menu.selectItemAtIndex_(2)
                floating.chooseMode_(floating.menu)
                assert floating.proposal.panel == (1368, 912)
                assert floating.proposal.origin == (-1368, -6)
                assert not any(floating.buttons[k].isEnabled() for k in ('apply','save','recall','forget'))
                assert not UI.check_layout(floating.view, placement.W, placement.H)
                launching.assert_not_called()
            finally:
                floating.win.setDelegate_(None)
                floating.win.close()
        report('平板摆放入口、档位和位置组合离线模拟通过 · 未保存或触发显示进程')
        import dptouch_audio as audio
        from unittest.mock import Mock
        layout = module.MIRROR
        pair = layout.Pair(301, 721, False)
        proc, channel = Mock(), Mock()
        proc.poll.return_value = None
        channel.recv.side_effect = (b'R', b'K')
        original_enabled = app.enabled
        original_tick = app._disp_tick
        try:
            app.enabled = True
            with (patch.object(app, 'mirror_preview', layout.Preview()) as preview,
                  patch.object(layout, 'current', return_value=None) as screens,
                  patch.object(layout, '_launch', return_value=(proc, channel)) as launching,
                  patch.object(DP, 'apply') as changing):
                UI.PANEL.refresh_mirror(win)
                start, keep = win.c['mirror_action'], win.c['mirror_keep']
                assert not start.isEnabled() and keep.isHidden()
                screens.return_value = pair
                UI.PANEL.refresh_mirror(win)
                assert start.isEnabled() and start.title() == '试用镜像'
                launching.assert_not_called()
                fire(start)
                launching.assert_called_once_with(pair)
                assert not win.c['mode_change'].isEnabled()
                assert not app.apply_display_index(0)
                app.actDisplayRestore_(None)
                changing.assert_not_called()
                screens.return_value = pair.opposite()
                preview.tick()
                UI.PANEL.refresh_mirror(win)
                assert not keep.isHidden() and keep.isEnabled()
                assert '秒后' in win.c['mirror_detail'].stringValue()
                fire(keep)
                preview.tick()
                UI.PANEL.refresh_mirror(win)
                assert preview.phase == 'kept' and start.title() == '恢复原模式'
                fire(start)
                channel.close.assert_called_once()
                proc.poll.return_value = 0
                screens.return_value = pair
                preview.tick()
                UI.PANEL.refresh_mirror(win)
                assert not preview.busy and '已恢复扩展' in win.c['mirror_detail'].stringValue()
                changing.assert_not_called()
        finally:
            app.enabled, app._disp_tick = original_enabled, original_tick
        report('临时镜像 AppKit 试用、确认、恢复与档位互斥通过 · 进程及显示写入已拦截')
        _verify_mirror_guide(app, module, fire)
        report('镜像黑边 AppKit 五点测量、显式保存及独立重置通过 · 显示器与笔均为模拟')
        speaker = audio.Output(10, 'a' * 64, '系统扬声器', b'bltn')
        screen = audio.Output(11, 'b' * 64, 'MI DISPLAY', b'dprt')
        tablet = dict(id=721, vendor=25001, model=4, name='MI DISPLAY', builtin=False)
        backend = Mock()
        backend.current.return_value = speaker.key
        backend.outputs.return_value = (speaker, screen)
        backend.request.return_value = True
        original_enabled = app.enabled
        with patch.object(app, 'dp_audio', audio.AudioFollow(backend)), \
                patch.object(DP, 'input_displays', return_value=[tablet]) as panels:
            try:
                app.enabled = True
                assert defaults['dp_audio_follow'] is False
                toggle = win.c['dp_audio_follow']
                menu = UI.PANEL.audio_menu(win)
                assert menu.numberOfItems() == 2
                fire(menu.itemAtIndex_(1))
                assert module.load_cfg()['dp_audio_output'] == screen.key
                backend.request.assert_not_called()
                toggle.setState_(1)
                fire(toggle)
                assert module.load_cfg()['dp_audio_follow'] is True
                backend.request.assert_not_called()
                app._tick_panel_audio()
                backend.request.assert_called_once_with(screen, speaker.key)
                backend.current.return_value = screen.key
                app._tick_panel_audio()
                UI.PANEL.refresh_audio(win)
                assert '已切换' in win.c['dp_audio_status'].stringValue()
                panels.return_value = []
                app._tick_panel_audio()
                backend.request.assert_called_once_with(screen, speaker.key)
                app._tick_panel_audio()
                backend.request.assert_called_with(speaker, screen.key)
                toggle.setState_(0)
                fire(toggle)
                fire(menu.itemAtIndex_(0))
                assert module.load_cfg()['dp_audio_output'] == audio.AUTO
                assert not module.load_cfg()['dp_audio_follow']
                backend.outputs.return_value = ()
                assert not UI.PANEL.audio_menu(win).itemAtIndex_(1).isEnabled()
            finally:
                app.enabled = original_enabled
        report('DP 音频 AppKit 选择、保存、接入和断开恢复通过 · CoreAudio 已拦截')
        simulated = Mock(level=100)
        simulated.panel_display_id.return_value = 721
        def adjust(level, expected):
            assert expected == 721
            simulated.level = level
            return True
        simulated.set_panel_level.side_effect = adjust
        try:
            app.enabled = True
            with patch.object(app, 'function_keys', simulated):
                UI.PANEL.refresh_dimming(win)
                slider, reset = win.c['dp_dim'], win.c['dp_dim_reset']
                assert slider.isEnabled() and not reset.isEnabled()
                slider.setIntegerValue_(37)
                fire(slider)
                simulated.set_panel_level.assert_called_once_with(37, 721)
                assert reset.isEnabled() and win.c['dp_dim_level'].stringValue() == '37%'
                fire(reset)
                assert slider.integerValue() == 100 and not reset.isEnabled()
                check = win.c['dp_brightness_check']
                with patch.object(app.brightness_probe, 'start') as start:
                    assert check.isEnabled()
                    start.assert_not_called()
                    fire(check)
                    start.assert_called_once_with(721, 721)
                    assert simulated.set_panel_level.call_count == 2
                app.brightness_probe.target = 721
                app.brightness_probe.message = "上次读数 57 / 100 · 仅确认可读"
                UI.PANEL.refresh_dimming(win)
                assert '57 / 100' in win.c['dp_brightness_status'].stringValue()
                simulated.panel_display_id.return_value = None
                UI.PANEL.refresh_dimming(win)
                assert not slider.isEnabled() and not check.isEnabled()
                assert not app.brightness_probe.message
                app.enabled = False
                UI.PANEL.refresh_dimming(win)
                assert '暂停' in win.c['dp_dim_hint'].stringValue()
        finally:
            app.enabled = original_enabled
        report('平板软件调光 AppKit 滑杆、恢复、亮度查询和断开重置通过 · 调光及读取已拦截')
        assert '设备位置修正' in win.c['edid_status'].stringValue()
        correction = win.c['edid_correct']
        assert correction.target().respondsToSelector_(correction.action())
        for state in ('applied', 'disabled', 'checking', 'unsupported', 'ambiguous', 'failed', 'restore_pending'):
            status = dict(state=state, helper_ok=True, detail='fixture', readback_after=(282, 188))
            with patch.object(type(app), 'edid_status', return_value=status):
                win.refresh(force=True)
                main, detail, _ = win._edid_status_text(app, status)
                assert win.c['edid_status'].stringValue() == main
                assert win.c['edid_status2'].stringValue() == detail
                assert not UI.check_layout(win.win.contentView(), UI.W, win._H), state
        report('位置修正 AppKit 七种状态显示和布局通过')
        # No system writes or external navigation. Use the real settings page and button.
        import CoreFoundation as CF
        with patch.object(CF, 'CFPreferencesCopyValue', return_value=False) as read, \
                patch.object(module, 'open_prefs', return_value=True) as open_settings:
            win.refresh(force=True)
            read.assert_not_called()
            win.page = 'keyboard'
            win._relayout(animate=False)
            read.assert_called_with('closeViewScrollWheelToggle', 'com.apple.universalaccess',
                                    CF.kCFPreferencesCurrentUser, CF.kCFPreferencesAnyHost)
            hint = win.c['scroll_zoom_hint']
            button = win.c['open_zoom_settings']
            scroll = win.c['settings_scroll']
            doc = scroll.documentView()
            center = NSMakePoint(button.bounds().size.width / 2, button.bounds().size.height / 2)
            point = button.convertPoint_toView_(center, doc)
            assert hint.isHidden() and button.isHiddenOrHasHiddenAncestor()
            for value, visible in ((True, True), (False, False), (1, True), (0, False),
                                   (None, False), ('false', False), (True, True)):
                read.return_value = value
                win.refresh(force=True)
                assert bool(hint.isHidden()) != visible
                assert bool(button.isHiddenOrHasHiddenAncestor()) != visible
                assert (doc.hitTest_(point) == button) == visible
                assert win.c['settings_scroll'] is scroll
            assert not UI.check_layout(hint), UI.check_layout(hint)
            assert not UI.check_layout(doc), UI.check_layout(doc)
            open_settings.assert_not_called()
            fire(button)
            open_settings.assert_called_once_with(module.ZOOM_PREFS_URLS)
            assert module.ZOOM_PREFS_URLS[0].endswith('Accessibility-Settings.extension?AX_ZOOM_ENABLE_GESTURE')
            open_settings.return_value = False
            with patch.object(win, 'toast') as toast:
                fire(button)
                toast.assert_called_once_with("请打开「系统设置 → 无障碍 → 缩放」")
            read.side_effect = OSError('unavailable')
            win.refresh(force=True)
            assert hint.isHidden() and button.isHiddenOrHasHiddenAncestor()
        report('悬浮键盘 AppKit 缩放提示随系统开关更新，读取失败隐藏，跳转按钮派发通过')
        assert defaults['keyboard_fn_icons'] is False
        assert scroll.documentVisibleRect().origin.y > 0
        fire(win.c['head_btn'])
        assert scroll.documentVisibleRect().origin.y == 0
        check_btn = win.c['icon_check_button']
        point = check_btn.convertPoint_toView_(NSMakePoint(50, 12), doc)
        assert doc.hitTest_(point) == check_btn
        assert 0 <= point.y <= scroll.documentVisibleRect().size.height
        with patch.object(type(app), 'icon_check_ready', return_value=True) as ready, \
                patch.object(app.function_keys, 'perform') as perform:
            win.refresh(force=True)
            fire(check_btn)
            token = app.icon_check.snapshot()[0]
            assert token and str(check_btn.title()) == '结束检测'
            assert not win.c['keyboard_fn_icons'].isEnabled() and not win.c['check_focus'].isEnabled()
            assert app.icon_check.consume(token, 6, False)
            win.refresh(force=True)
            assert 'Fn 备用' in win.c['icon_check_detail'].stringValue()
            for k in range(1, 7):
                assert app.icon_check.consume(token, k, True)
                win.refresh(force=True)
                assert str(win.c['icon_check_title'].stringValue()).count('✓') == k
            assert '全部六个' in win.c['icon_check_detail'].stringValue()
            assert not UI.check_layout(doc), UI.check_layout(doc)
            fire(check_btn)
            assert win.c['keyboard_fn_icons'].isEnabled() and win.c['check_focus'].isEnabled()
            assert app.icon_check.snapshot() == (None, 0, False)
            fire(check_btn)
            from AppKit import NSWindowDidResignKeyNotification
            from Foundation import NSNotificationCenter
            NSNotificationCenter.defaultCenter().postNotificationName_object_(
                NSWindowDidResignKeyNotification, win.win)
            assert app.icon_check.snapshot() == (None, 0, False)
            fire(check_btn)
            ready.return_value = False
            win.refresh(force=True)
            assert app.icon_check.snapshot() == (None, 0, False) and not check_btn.isEnabled()
            perform.assert_not_called()
        report('功能键单按检测、Fn 提示、失焦与断开清理通过')
        with patch.object(app.function_keys.focus, 'start') as start:
            fire(win.c['check_focus'])
            start.assert_called_once_with(check_only=True)
        icons = win.c['keyboard_fn_icons']
        point = icons.convertPoint_toView_(NSMakePoint(18, 11), doc)
        assert doc.hitTest_(point) == icons
        assert 0 <= point.y <= scroll.documentVisibleRect().size.height
        with tempfile.TemporaryDirectory() as td:
            config = Path(td) / 'config.json'
            with patch.object(module, 'CFG_PATH', str(config)), patch.object(module, '_migrate_legacy_paths'):
                smooth = app.cfg['smooth_scroll']
                saved_feel = app.smoother.feel
                try:
                    app.cfg['smooth_scroll'] = True
                    win.refresh(force=True)
                    profile, speed = win.c['smooth_profile'], win.c['smooth_speed']
                    profile.setSelectedSegment_(2)
                    fire(profile)
                    speed.selectItemAtIndex_(1)
                    fire(speed)
                    assert app.smoother.feel == ('glide', .75)
                    saved = module.load_cfg()
                    assert (saved['smooth_profile'], saved['smooth_speed']) == app.smoother.feel
                    fire(win.c['smooth_reset'])
                    assert app.smoother.feel == ('smooth', 1.)
                    assert not app.smoother._running
                finally:
                    app.cfg['smooth_scroll'] = smooth
                    app.set_scroll_feel(*saved_feel)
                    win.refresh(force=True)
                report('双指滚动手感、速度、恢复默认与保存通过')
                for on in (True, False):
                    icons.setState_(int(on))
                    fire(icons)
                    assert module.load_cfg()['keyboard_fn_icons'] is on
                    assert bool(icons.state()) == on
                    assert app.cfg['smooth_scroll'] == smooth
                    assert win.c['settings_scroll'] is scroll
                    assert scroll.documentVisibleRect().origin.y == 0
        report('悬浮键盘功能键跳转与 Fn 备用开关派发、持久化通过')
        forbidden = ('测量', '标定', '校准', '无需逐人')
        def audit_view(view):
            for method in ('title', 'stringValue', 'toolTip'):
                try:
                    text = str(getattr(view, method)() or '')
                except (AttributeError, TypeError):
                    continue
                assert not any(word in text for word in forbidden), (method, text)
            if hasattr(view, 'action'):
                assert 'calibrat' not in str(view.action()).lower()
            for child in view.subviews():
                audit_view(child)
        for page in UI.PAGES:
            win.page = page[0]
            win._relayout(animate=False)
            assert not {'calibrate', 'calibration_hint'} & win.c.keys()
            audit_view(win.win.contentView())
        audit_view(win.adv.win.contentView())
        def audit_menu(menu):
            for item in menu.itemArray():
                assert not any(word in str(item.title()) for word in forbidden), item.title()
                assert 'calibrat' not in str(item.action()).lower()
                if item.submenu():
                    audit_menu(item.submenu())
        audit_menu(app.item.menu())
        with patch.object(app, 'start_calibration') as retired:
            assert dispatch('onCalibrate:', win, None)
            retired.assert_not_called()
        import dptouch_calibration as CAL
        with patch.object(CAL, 'launch_calibration') as launch, patch.object(CAL, 'analyze_completed') as analyze:
            assert app.start_calibration() is False
            app._calibration_path = 'must-not-analyze.json'
            app._poll_calibration()
            launch.assert_not_called()
            analyze.assert_not_called()
            app._calibration_path = None
        win.page = 'touch'
        win._relayout(animate=False)
        for state in ('disabled', 'unsupported', 'ambiguous', 'checking', 'failed', 'restore_pending'):
            text = win._edid_status_text(app, dict(state=state, detail='fixture'))[0]
            assert '已生效' not in text, (state, text)
        text = win._edid_status_text(app, dict(state='applied', readback_after=(282,188)))[0]
        assert '已生效' in text and '282.0' in text
        _, detail, _ = win._edid_status_text(app, dict(state='applied', readback_after=(282,188),
                                                       native_apply={'adopted_existing': True}))
        assert '重新连接' in detail
        report('位置修正 AppKit: 默认自动/真实状态/测量入口全部撤除且启动/分析 fail-closed 通过')
        win.page = 'overview'
        win._relayout(animate=False)
        fire(win.c["wb_quick"])
        fire(win.c["quick_check"])
        with patch.object(module.LINK,"open_panel") as opening:
            fire(win.c["quick_open0"])
            opening.assert_called_once_with(app,module.APP_VERSION)
        fire(win.c["quick_back"])
        assert "wb_quick" in win.c and "quick_art" not in win.c
        report("设备工作台快速开始与分类入口通过 · 回放已拦截")
        win.page = 'runtime'
        win._relayout(animate=False)
        assert not UI.check_layout(win.c['settings_scroll'].documentView())
        with patch.object(module.LINK,"open_panel") as opening:
            fire(win.c['link_check'])
            opening.assert_called_once_with(app,module.APP_VERSION)
        report('接线回放设置入口通过 · 未开始真实采样')
        with patch.object(module.INPUT_CHECK,"open_panel") as opening:
            fire(win.c['input_check'])
            fire(app.mi_input_check)
            assert opening.call_count==2 and all(c.args==(app,) for c in opening.call_args_list)
            assert app.engine._input_check is None
        report('触控检查设置与菜单入口通过 · 检查窗口和输入读取均已拦截')
        win.page = 'gestures'
        win._relayout(animate=False)
        if app.cfg.get('pro_pen') is True:
            fire(win.c['prefs_pen_nav'])
        assert 'pen_pad' not in win.c
        fire(win.c['prefs_pen_pro'])
        assert app.cfg['pro_pen'] is True
        pad = win.c['pen_pad']
        with patch.object(module.PRESSURE,'open_panel') as opening:
            fire(win.c['pen_guide'])
            opening.assert_called_once_with(app)
        with patch.object(module.DIGITIZER,'toggle') as opening:
            fire(win.c['digitizer'])
            assert not app.mi_digitizer.isHidden()
            fire(app.mi_digitizer)
            assert opening.call_count==2 and all(c.args==(app,) for c in opening.call_args_list)
            assert app.engine.active_digitizer() is None
        digitizer = module.DIGITIZER
        with patch.object(digitizer.MDPDigitizerPanel,"probe",return_value=None), \
                patch.object(app.engine,"start_digitizer") as starting, \
                patch.object(app.engine,"focus_digitizer") as applying:
            panel = digitizer.MDPDigitizerPanel.alloc().init().configure(app)
            try:
                fire(panel.buttons["practice"])
                demo = panel.practice
                assert demo.demo and demo.draft.level==2 and not panel.win.isVisible()
                fire(demo.buttons["4"])
                assert demo.draft.level==4 and panel.plan.level==1
                bitmap = demo.bitmapImageRepForCachingDisplayInRect_(demo.bounds())
                demo.cacheDisplayInRect_toBitmapImageRep_(demo.bounds(),bitmap)
                assert bitmap.pixelsWide()>0 and bitmap.pixelsHigh()>0
                fire(demo.buttons["apply"])
                assert not panel.practice and not panel.windows and not panel.focus
                starting.assert_not_called()
                applying.assert_not_called()
            finally:
                digitizer._drop(panel.win)
        report('数位板模式设置、菜单、画布导航练习与离屏渲染通过 · 开启与应用已拦截')
        assert not UI.check_layout(win.c['settings_scroll'].documentView())
        for key, values in (('pen_pressure', range(-4, 5)), ('pen_steady', range(5))):
            for value in values:
                slider = win.c[key]
                slider.setIntegerValue_(value)
                fire(slider)
                assert app.cfg[key] == value == module.load_cfg()[key]
                assert app.engine.cfg[key] == value
                assert win.c['pen_pad'] is pad
        assert win.c['pen_reset'].isEnabled()
        import Quartz as Q
        evt = Mock()
        evt.locationInWindow.return_value = pad.convertPoint_toView_(NSMakePoint(70, 45), None)
        evt.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint
        evt.pressure.return_value = .45
        evt.deviceID.return_value = module.PP.DEVICE_ID
        evt.tilt.return_value = NSMakePoint(-.5, 1/3)
        pad.mouseMoved_(evt)
        assert not pad.ink and pad.hover_tip and "悬停" in pad.caption
        assert "-30°" in pad.caption and "+20°" in pad.caption
        assert win.c['pen_curve'].output == .45
        pad.mouseDown_(evt)
        assert pad.ink[-1][2] == .45, 'tablet pressure must not pass through the curve twice'
        evt.pressure.return_value = .80
        pad.tabletPoint_(evt)
        assert pad.ink[-1][0] == pad.ink[-1][1] and win.c['pen_curve'].output == .80
        pad.mouseUp_(evt)
        pad.tabletPoint_(evt)
        assert len(pad.ink) == 2 and pad.hover_tip
        pad.mouseExited_(evt)
        assert not pad.hover_tip and win.c['pen_curve'].output is None
        fire(win.c['pen_clear'])
        evt.subtype.return_value = 0
        evt.timestamp.return_value = 1.
        pad.mouseMoved_(evt)
        assert not pad.ink and pad.hover_tip and "模拟输入" in pad.caption
        pad.mouseDown_(evt)
        assert 0 < pad.ink[-1][2] < .05
        pad.mouseUp_(evt)
        assert len(pad.ink) == 1
        for child in (pad, win.c['pen_curve']):
            rep = child.bitmapImageRepForCachingDisplayInRect_(child.bounds())
            child.cacheDisplayInRect_toBitmapImageRep_(child.bounds(), rep)
            assert rep.pixelsWide() > 0
        fire(win.c['pen_clear'])
        assert not pad.ink
        app._apply(pen_pressure=0,pen_steady=0,pen_response=[125,345,625])
        import dptouch_pen_settings as pen_settings
        pen_settings.refresh(win)
        assert win.c['pen_pressure_value'].stringValue()=='个人' and win.c['pen_reset'].isEnabled()
        win.c['pen_pressure'].setIntegerValue_(-2)
        fire(win.c['pen_pressure'])
        assert win.c['pen_pressure_value'].stringValue()=='个人偏软 2'
        assert module.load_cfg()['pen_response']==[125,345,625]
        assert app.engine._stroke_filter.feel.response.levels==(125,345,625)
        fire(win.c['pen_reset'])
        assert app.cfg['pen_pressure'] == app.cfg['pen_steady'] == 0
        assert app.cfg['pen_response'] is None and app.engine._stroke_filter.feel.response is None
        assert not win.c['pen_reset'].isEnabled()
        report('笔感向导入口、软硬微调和恢复默认值通过 · 使用临时配置、未采集输入')
        _verify_pen_guide(app, module, fire)
        report('专业笔五点对齐 AppKit 过滤、取点、重试、应用与重置通过 · 未显示窗口或投递事件')
        fire(win.c['prefs_pen_nav'])
        assert 'pen_pad' not in win.c
        report('专业笔笔感、试写、持久化与默认值通过')
        assert isinstance(win.c['nat'], NSSegmentedControl)
        assert isinstance(win.c['gain'], NSSlider)
        for index, gain in enumerate(E.GAINS):
            win.c['gain'].selectItemAtIndex_(index)
            fire(win.c['gain'])
            assert app.cfg['gain'] == gain[0]
            assert win.c['gain_value'].stringValue().startswith('%g×' % gain[0])
        fire(win.c['gain_default'])
        assert app.cfg['gain'] == 1.0
        assert not win.c['gain_default'].isEnabled()
        assert '默认' in win.c['gain_value'].stringValue()
        from AppKit import NSMenuItem
        for row, (gesture, _, options, _) in enumerate(HB.BIND_GESTURES):
            for index, action in enumerate(options):
                ctrl = win.c['bind_' + gesture]
                assert not ctrl.isBordered()
                # 菜单项是真实入口: 用 AppKit 派发选中的那一项, 不是直接调 Python
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('', 'onBindPick:', '')
                item.setTarget_(win)
                item.setRepresentedObject_('%s|%s' % (gesture, action))
                assert dispatch(item.action(), item.target(), item)
                assert app.cfg[HB.bind_key(gesture)] == action
                assert ctrl.title() == HB.action_title(gesture, action)
        # 专业笔**真的接管**时, 下方触控动作才停用并变灰
        app.cfg['pro_pen'] = True
        win._last_st = dict(win._last_st or {}, pro_pen_ready=True)
        win._apply_gesture_lock()
        assert not win.c['bind_tap'].isEnabled()
        assert win.c['bind_tap'].alphaValue() < 0.6
        fallback_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('', 'onBindPick:', '')
        fallback_item.setTarget_(win)
        fallback_item.setRepresentedObject_('tap|left')
        with patch.object(type(app), 'set_bind') as set_binding:
            fire(fallback_item)
            set_binding.assert_not_called()
        # 选中专业笔但未接管 -> 引擎回退导航, 手势必须仍然可用, 文案要如实说
        win._last_st = dict(win._last_st or {}, pro_pen_ready=False)
        win._apply_gesture_lock()
        assert win.c['bind_tap'].isEnabled() and win.c['bind_tap'].alphaValue() > 0.9
        with patch.object(type(app), 'set_bind') as set_binding, patch.object(type(win), 'refresh_all'):
            fire(fallback_item)
            set_binding.assert_called_once_with('tap', 'left')
        import dptouch_preferences as PRF
        PRF._refresh_pen(win, dict(win._last_st, devices=[('小米平板', 1, 2, True)]))
        assert win.c['prefs_pen_hint'].stringValue().startswith('专业笔未接管，已回退至导航交互')
        app.cfg['pro_pen'] = False
        win._apply_gesture_lock()
        assert not UI.check_layout(win.win.contentView(), UI.W, UI.H)
        report('原生控件 AppKit: 方向分段/全部增益/精确默认/全部分组动作保存 通过')
        win.page = 'display'
        win._relayout(animate=False)
        screens = [dict(id=701,name='离线 fixture A',bounds=(-1920,0,1920,1080),main=True,builtin=True,logical=(1920,1080)),
                   dict(id=702,name='离线 fixture B',bounds=(0,-200,2560,1440),main=False,builtin=False,logical=(2560,1440))]
        with patch.object(DP, 'displays', return_value=screens), patch.object(app.edid, 'tick'), patch.object(app.edid, 'reconfigure'), patch.object(app.edid, 'set_desired'):
            win.refresh(force=True)
            preview = win.c['monitor_preview']
            assert len(preview.subviews()) == 2
            for ctrl in list(preview.subviews()):
                point = ctrl.convertPoint_toView_(NSMakePoint(ctrl.bounds().size.width/2, ctrl.bounds().size.height/2), win.win.contentView())
                hit = win.win.contentView().hitTest_(point)
                assert hit is ctrl, (hit, ctrl)
                fire(ctrl)
                assert app.cfg['target_display'] == str(ctrl.tag())
                assert app.engine.target['id'] == ctrl.tag()
            fire(win.c['target_auto'])
            assert app.cfg['target_display'] == 'auto'
            screens.clear()
            app.engine._sync_target()
            win.refresh(force=True)
            assert not preview.subviews()
            assert preview.data == ([],None)
        report('屏幕排列 AppKit: 原生按钮 hitTest/目标 A B/自动/离线删除/菜单键盘等价入口 通过')
        # All display changes stay behind the existing app method and a fixture.
        current = dict(w=1704,h=1136,pw=3408,ph=2272,hz=60,hidpi=True)
        app._disp_tgt = dict(id=999,name='离线 fixture 平板屏')
        app._disp_opts = [dict(current), dict(current, hz=120),
                          dict(w=1280,h=800,pw=2560,ph=1600,hz=60,hidpi=True)]
        with patch.object(app, '_sync_display'), patch.object(DP,'current',side_effect=lambda _:dict(current)), patch.object(DP,'panel_native',return_value=(3408,2272)), patch.object(app,'apply_display_index') as apply:
            with patch.object(UI.SCALE, "open_panel") as compare:
                fire(win.c["scale_compare"])
                compare.assert_called_once_with(win,None)
            board = UI.SCALE.MDPScaleComparison.alloc().init().configure(win)
            board.prepare(None)
            assert board.example and not board.buttons["apply"].isEnabled()
            for idx in range(3):
                fire(board.buttons["s"+str(idx)])
                assert board.scene==idx
                rep = board.root.bitmapImageRepForCachingDisplayInRect_(board.root.bounds())
                board.root.cacheDisplayInRect_toBitmapImageRep_(board.root.bounds(),rep)
                assert rep and rep.pixelsWide()>=UI.SCALE.W
            assert not board.win.isVisible() and not UI.check_layout(board.root)
            fire(board.buttons["match"])
            guide = board.guide
            assert guide.session and not guide.session.source and guide.pad is None
            for key in ("lock0","lock1"):
                fire(guide.buttons[key])
            assert guide.session.ready and not UI.check_layout(guide.root)
            layer = guide.root
            rep = layer.bitmapImageRepForCachingDisplayInRect_(layer.bounds())
            layer.cacheDisplayInRect_toBitmapImageRep_(layer.bounds(),rep)
            assert rep and rep.pixelsWide()>=UI.SCALE.W
            fire(guide.buttons["apply"])
            assert not guide.session and board.example and not board.buttons["apply"].isEnabled()
            board.hide()
            report("分辨率档位对照 AppKit 阅读、表格、点按与两屏等大示例通过 · 未切换档位")
            fire(win.c['mode_change'])
            assert win.mode_panel.isVisible()
            assert '1704 × 1136' in win.c['disp_summary'].stringValue()
            assert all(title.count('Hz') == 1 for title in win.c['disp'].titles), win.c['disp'].titles
            assert not win.c['mode_apply'].isEnabled()
            assert not win.c['mode_trial'].isEnabled()
            win.c['disp'].selectItemAtIndex_(1)
            fire(win.c['disp'])
            assert apply.call_count == 0
            assert win.c['mode_apply'].isEnabled()
            assert '待应用' in win.c['mode_status'].stringValue()
            assert not win.c['mode_trial'].isEnabled()  # an unidentified display cannot request a trial
            assert win.c['mode_help'].stringValue()==UI.MODE_TRIAL.REQUIRE
            with patch.object(UI.SCALE, "open_panel") as compare:
                fire(win.c["mode_compare"])
                compare.assert_called_once_with(win,app._disp_opts[1])
            win._sync_display()
            assert win.c['disp'].indexOfSelectedItem() == 1
            fire(win.c['mode_apply'])
            apply.assert_called_once_with(1)
            assert '未应用' in win.c['mode_status'].stringValue()
            apply.side_effect = lambda index: current.update(app._disp_opts[index])
            fire(win.c['mode_apply'])
            assert not win.c['mode_apply'].isEnabled()
            assert '当前已应用' in win.c['mode_status'].stringValue()
            assert win.c['mode_apply'].keyEquivalent() == '\r'
            assert win.c['mode_cancel'].keyEquivalent() == '\x1b'
            assert not UI.check_layout(win.mode_panel.contentView(),560,410)
            fire(win.c['mode_cancel'])
            assert not win.mode_panel.isVisible()
            app._disp_tgt = None
            win._sync_display()
            assert not win.c['mode_change'].isEnabled()
            assert not win.c['mode_apply'].isEnabled()
        report('分辨率面板 AppKit: 实际原生列表/选择零切档/待应用保持/失败/成功回读/禁用/Return Escape/布局 通过 · 切档边界 fixture 拦截')
    finally:
        app._disp_tgt, app._disp_opts = saved_tgt, saved_opts
        app.cfg = saved_cfg
        app.engine.update(**saved_cfg)
        win.page = saved_page
        if getattr(win,'mode_panel',None): win.mode_panel.orderOut_(None)
        win._relayout(animate=False)
