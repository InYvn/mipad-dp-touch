"""One explicitly started, reversible professional-pen drawing session."""
import AppKit as A
import objc

import dptouch_arrangement as ARR
import dptouch_canvas_preview as Canvas
import dptouch_digitizer as DIG
import dptouch_digitizer_nav as NAV
import dptouch_digitizer_views as V
from dptouch_surface_ui import R,action
from dptouch_display_plugins import DISPLAY_PLUGINS


EXAMPLE = DIG.Binding(ARR.Layout(1,2,(1920,1080),(1704,1136),(1920,-28),(0,0)),
                      0,0,0.,(),())
PREVIEW_HELP = {
    "tablet_only":("当前平板是唯一显示器，数位板模式需要两块屏幕。",
                   "请连接另一块显示器，用作扩展屏或主屏均可。"),
    "mirror":("当前屏幕正在镜像，无法单独指定绘图屏。",
              "请在「系统设置 → 显示器」中改用扩展桌面。"),
    "missing":("尚未检测到平板和绘图屏。",
               "请确认平板已进入 DP-in，并连接另一块显示器。"),
    "extra":("当前连接了两块以上的屏幕。",
             "请只保留小米平板和一块绘图屏。"),
    "identity":("无法确认哪块屏幕是小米平板。",
                "请检查平板的 DP-in 连接，并确认只连接了一块小米平板。"),
    "layout":("暂时无法确认两块屏幕的位置。",
              "请唤醒两块屏幕，并在「显示器 → 排列」中让两屏相邻。"),
    "target":("之前选择的光标基准屏已断开。",
              "请在「屏幕与光标」中重新选择光标基准屏。"),
    "pen":("两块屏幕已就绪，尚未确认专业笔接管。",
           "请在「诊断 → 接线回放」中检查笔接口和桥接状态。"),
}
CONTROL_HELP = {
    "choose":"在绘图屏上拖出矩形区域，不读取屏幕内容",
    "apply":"本次连接有效。用手指或鼠标点平板下方的按钮可退出",
}


def _blocker(app):
    if not app.enabled or app._quitting:
        return "桥接已暂停，当前仅供预览。"
    if not app.cfg.get("pro_pen"):
        return "请先启用触控笔的专业笔模式。"
    if getattr(app,"_pen_guide_window",None) is not None:
        return "请先完成笔尖对齐或黑边测量。"
    if app.mirror_preview.phase not in ("idle","kept"):
        return "请先确认或结束临时显示布局。"
    plugins = getattr(app,"_plug_ctls",{})
    if any(getattr(plugins.get(meta["id"]),"is_visible",False)
           for meta in DISPLAY_PLUGINS if meta["id"]!="touchtrace"):
        return "请先收起正在使用的双屏插件。"
    return ""


def _screens(binding):
    """Before ordering any window, compare AppKit and Quartz on both axes."""
    if not binding:
        return None
    items = {int(s.deviceDescription()["NSScreenNumber"]):s for s in A.NSScreen.screens()}
    d = binding.layout
    if set(items)!={d.primary,d.tablet}:
        return None
    main,tablet = items[d.primary],items[d.tablet]
    r = R(*binding.tablet_frame)
    if (not A.NSEqualRects(main.frame(),R(*binding.drawing_frame())) or
            not A.NSEqualRects(tablet.frame(),r) or
            not A.NSContainsRect(r,tablet.visibleFrame()) or
            min(tablet.visibleFrame().size)<180):
        return None
    return main,tablet


def _drop(window):
    if window:
        window.setDelegate_(None)
        window.orderOut_(None)
        window.close()


class MDPDigitizerPanel(A.NSObject):
    @property
    def routing(self):
        return bool(self.windows)

    @objc.python_method
    def configure(self,app):
        self.app = app
        self.source = self.picker = self.windows = None
        self.hidden_settings = None
        self.session = 0
        self.focus = self.practice = None
        self.canvas = None
        self.asking_canvas = False
        self.plan = DIG.Plan(EXAMPLE,EXAMPLE.full)
        self.message = ""
        self.observing = False
        flags = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
        self.win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            R(0,0,V.W,V.H),flags,A.NSBackingStoreBuffered,False)
        self.win.setTitle_("数位板模式")
        self.win.setReleasedWhenClosed_(False)
        self.win.setHidesOnDeactivate_(False)
        self.win.setFloatingPanel_(True)
        self.win.setDelegate_(self)
        self.view = V.MDPDigitizerDiagram.alloc().initWithFrame_(R(0,0,V.W,V.H))
        self.view.drag = None
        self.win.setContentView_(self.view)
        self.buttons = {key:action(self.view,self,R(*rect),key,"digitizerAction:")
                        for key,rect in V.CONTROLS.items()}
        self.buttons["cancel"].setKeyEquivalent_("\x1b")
        self.refresh()
        return self

    @objc.python_method
    def watch(self):
        if self.observing:
            return
        center = A.NSWorkspace.sharedWorkspace().notificationCenter()
        for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                     A.NSWorkspaceSessionDidResignActiveNotification):
            center.addObserver_selector_name_object_(self,"workspacePausing:",name,None)
        center.addObserver_selector_name_object_(self,"spaceChanged:",
                                                 A.NSWorkspaceActiveSpaceDidChangeNotification,None)
        self.observing = True

    def workspacePausing_(self,notification):
        self.stop()

    def spaceChanged_(self,notification):
        if self.canvas or self.asking_canvas:
            self.stop()
        else:
            self.close_focus()

    @objc.python_method
    def uncover(self,frame):
        """Move only our own settings out of the way. Do not inspect other apps."""
        owner = getattr(self.app,"win",None)
        settings = getattr(owner,"win",None)
        if settings and settings.isVisible() and A.NSIntersectsRect(settings.frame(),frame):
            owner._focus_left = 0
            settings.orderOut_(None)
            self.hidden_settings = settings

    @objc.python_method
    def restore_settings(self):
        settings,self.hidden_settings = self.hidden_settings,None
        if settings and not settings.isVisible() and not self.app._quitting:
            settings.orderFront_(None)

    @objc.python_method
    def can_probe(self):
        return self.app.enabled and not self.app._quitting and self.app.cfg.get("pro_pen")

    @objc.python_method
    def probe(self):
        return self.app.engine.digitizer_context() if self.can_probe() else None

    @objc.python_method
    def refresh(self):
        actual,issue = self.app.engine.digitizer_preview() if self.can_probe() else (None,None)
        if self.source!=actual:
            self.view.drag = None
            self.message = "连接或方向有变化，请重新确认。" if self.source else ""
            self.source = actual
            model = actual or EXAMPLE
            self.plan = DIG.initial(model)
            if self.plan.region!=model.full:
                self.message = "绘图屏过长，已选中央区域。可重新圈选画布。"
        reason = _blocker(self.app)
        ready = bool(actual and not reason)
        buttons = self.buttons
        buttons["practice"].update_label("导航练习",True)
        buttons["practice"].setToolTip_("在两张模拟画面上练习选区，不读取屏幕或改变笔尖落点")
        role = actual.drawing_role if actual else "绘图屏"
        buttons["choose"].update_label(f"在{role}圈选…",ready)
        buttons["full"].update_label(f"整个{role}",True,self.plan.region==self.plan.source.full)
        for n in DIG.SCALES:
            buttons[str(n)].update_label(f"{n}%",True,self.plan.percent==n)
        buttons["cancel"].update_label("取消",True)
        buttons["apply"].update_label("开启数位板模式",ready and not self.view.drag)
        badge = "本次连接有效" if ready else "仅供预览"
        detail = ""
        if reason:
            tip = reason
        elif issue in PREVIEW_HELP:
            tip,detail = PREVIEW_HELP[issue]
        elif self.message:
            tip = self.message
        elif ready:
            tip = "在右图拖出区域。开启后，用手指或鼠标点平板下方「画布导航」。"
        else:
            tip = "请确认专业笔已接管，并让平板与另一块屏幕使用扩展桌面。"
        name = actual.drawing_name if actual else ""
        picture = (self.plan,badge,tip,detail,actual is None,role,name)
        if getattr(self.view,"picture",None)!=picture:
            self.view.picture = picture
            (self.view.plan,self.view.badge,self.view.tip,self.view.detail,self.view.example,
             self.view.role,self.view.drawing_name) = picture
            help_text = tip+detail
            self.view.setToolTip_(help_text)
            for key,description in CONTROL_HELP.items():
                label = description if ready else help_text
                buttons[key].setToolTip_(label)
                buttons[key].setAccessibilityHelp_(label)
            self.win.invalidateCursorRectsForView_(self.view)
            self.view.setNeedsDisplay_(True)

    @objc.python_method
    def set_plan(self,region,percent):
        try:
            self.plan = DIG.Plan(self.source or EXAMPLE,region,percent)
            self.message = ""
        except ValueError as exc:
            self.message = str(exc)
        self.refresh()

    @objc.python_method
    def drag_region(self,phase,point):
        if self.windows or self.picker or self.practice:
            return
        size = self.plan.source.layout.main
        x,y,w,h = V.fit(size,V.RIGHT)
        if phase=="begin":
            if not A.NSPointInRect(point,R(x,y,w,h)):
                return
            self.view.drag = tuple(point),tuple(point)
            self.buttons["apply"].update_label("开启数位板模式",False)
        if not self.view.drag:
            return
        start = self.view.drag[0]
        end = (max(x,min(x+w,point[0])),max(y,min(y+h,point[1])))
        self.view.drag = start,end
        if phase=="end":
            self.view.drag = None
            def convert(p):
                return (p[0]-x)*size[0]/w,(p[1]-y)*size[1]/h
            try:
                region = DIG.selected(size,convert(start),convert(end))
            except ValueError as exc:
                self.message = str(exc)
                self.refresh()
            else:
                self.set_plan(region,self.plan.percent)
        self.view.setNeedsDisplay_(True)

    def digitizerAction_(self,sender):
        if not sender.isEnabled() or self.picker or self.windows or self.view.drag or self.practice:
            return
        key = str(sender.identifier())
        if key=="cancel":
            self.restore_settings()
            self.stop()
        elif key=="practice":
            card = NAV.MDPDigitizerMap.alloc().initWithFrame_(self.view.bounds())
            self.practice = card.setup(self,DIG.initial(EXAMPLE),demo=True)
            for button in self.buttons.values():
                button.setHidden_(True)
            self.view.addSubview_(self.practice)
            self.win.invalidateCursorRectsForView_(self.view)
        elif key=="full":
            self.set_plan(self.plan.source.full,self.plan.percent)
        elif key.isdigit():
            self.set_plan(self.plan.region,int(key))
        elif key in ("choose","apply"):
            try:
                self.prepare(key)
            except Exception:
                self.stop()
                self.message = "未能确认屏幕位置，已取消操作。"
                self.show()

    @objc.python_method
    def end_practice(self):
        view,self.practice = self.practice,None
        if view:
            view.owner = None
            view.removeFromSuperview()
            for button in self.buttons.values():
                button.setHidden_(False)
            self.win.invalidateCursorRectsForView_(self.view)

    @objc.python_method
    def prepare(self,key):
        before = self.source
        self.refresh()
        if not before or before!=self.source or _blocker(self.app):
            return
        pair = _screens(before)
        if not pair:
            self.message = "请等待两屏布局稳定后再试。"
            self.refresh()
            return
        main,tablet = pair
        if key=="choose":
            self.picker = V.picker(self,main.frame())
            self.uncover(main.frame())
            self.win.orderOut_(None)
            self.picker.makeKeyAndOrderFront_(None)
            if not self.picker.isKeyWindow() or not A.NSEqualRects(self.picker.frame(),main.frame()):
                self.finish_pick(None)
            return
        if not self.app.engine.ax_trusted():
            self.message = "请先在权限页确认辅助功能授权。"
            self.refresh()
            return
        self.windows = V.guides(self,tablet.frame(),tablet.visibleFrame(),self.plan)
        for window in self.windows:
            window.orderFrontRegardless()
        if (not self.located() or not self.app.engine.start_digitizer(self.plan)):
            self.clear_windows()
            self.message = "请抬起笔尖，并确认专业笔和两块屏幕均已就绪。"
            self.refresh()
            return
        self.session += 1
        self.sync_trace()
        self.uncover(R(*self.plan.source.drawing_frame(self.plan.region)))
        # On success, leave the artwork uncovered until settings are reopened.
        self.hidden_settings = None
        self.win.orderOut_(None)
        self.message = ""

    @objc.python_method
    def located(self):
        pair = _screens(self.source)
        if not pair or not self.windows:
            return False
        outline,badge = self.windows
        tablet = pair[1]
        return (outline.isVisible() and badge.isVisible() and
                A.NSEqualRects(outline.frame(),tablet.frame()) and
                A.NSContainsRect(tablet.visibleFrame(),badge.frame()))

    @objc.python_method
    def focus_located(self,pair):
        if not pair or not self.focus:
            return False
        outline,controls = self.focus
        return (outline.isVisible() and controls.isVisible() and outline.ignoresMouseEvents()
                and A.NSEqualRects(outline.frame(),pair[0].frame())
                and A.NSContainsRect(pair[1].visibleFrame(),controls.frame()))

    @objc.python_method
    def close_focus(self):
        old,self.focus = self.focus,None
        if old:
            old[1].contentView().owner = None
            for window in old:
                _drop(window)

    def moveBar_(self,sender):
        if (not self.windows or not sender or sender!=self.windows[1].contentView().move
                or not sender.isEnabled() or self.asking_canvas):
            return
        pair = _screens(self.source)
        if not pair or not self.located():
            self.stop()
            return
        badge = self.windows[1]
        work,old = pair[1].visibleFrame(),badge.frame()
        top = A.NSMidY(old)<A.NSMidY(work)
        y = A.NSMaxY(work)-9-old.size.height if top else A.NSMinY(work)+9
        badge.setFrame_display_(R(old.origin.x,y,*old.size),True)
        if not self.located():
            self.stop()
            return
        sender.update_label("移到下方" if top else "移到上方",True)

    def toggleCanvas_(self,sender):
        if (self.asking_canvas or not self.windows or not sender or
                sender!=self.windows[1].contentView().preview or not sender.isEnabled()):
            return
        if self.canvas:
            self.canvas.dismiss()
            return
        self.close_focus()
        plan,session = self.plan,self.session
        if (not self.located() or _blocker(self.app) or self.probe()!=plan.source
                or self.app.engine.active_digitizer() is not plan):
            self.stop()
            return
        self.asking_canvas = True
        try:
            role = plan.source.drawing_role
            answer = self.app._ask(f"把{role}画布显示在平板上？",Canvas.consent(plan),
                                   ["取消",f"选择{role}…"])
        finally:
            self.asking_canvas = False
        if (answer!=1 or not self.windows or self.session!=session or self.plan is not plan or
                self.canvas or self.focus or sender!=self.windows[1].contentView().preview):
            return
        if (not self.located() or _blocker(self.app) or self.probe()!=plan.source
                or self.app.engine.active_digitizer() is not plan):
            self.stop()
            return
        self.canvas = Canvas.MDPCanvasPreview.alloc().init().configure(self)
        self.canvas.begin()

    def toggleFocus_(self,sender):
        if not self.windows or self.asking_canvas or (self.canvas and self.canvas.phase!="live"):
            return
        if self.focus:
            self.close_focus()
            return
        try:
            pair = _screens(self.source)
            if (not pair or _blocker(self.app) or not self.located()
                    or self.app.engine.active_digitizer() is not self.plan
                    or self.probe()!=self.source):
                self.stop()
                return
            self.focus = NAV.windows(self,pair[0].frame(),pair[1].visibleFrame(),self.plan)
            for window in self.focus:
                window.orderFrontRegardless()
            if not self.focus_located(_screens(self.source)):
                self.close_focus()
        except Exception:
            self.close_focus()

    @objc.python_method
    def preview_focus(self,card):
        if self.focus and card==self.focus[1].contentView():
            target = self.focus[0].contentView()
            target.draft = card.draft
            target.setNeedsDisplay_(True)

    @objc.python_method
    def sync_trace(self):
        # A one-second tick would leave the old guide under the first stroke.
        # Notify only the already-open layer. Never start a plugin here.
        ctl = getattr(self.app,"_plug_ctls",{}).get("touchtrace")
        if ctl and ctl.is_visible:
            try:
                ctl.tick()
            except Exception:
                ctl.hide()

    @objc.python_method
    def apply_focus(self,card):
        if not self.focus or card!=self.focus[1].contentView() or card.original is not self.plan:
            return
        try:
            if (not self.located() or not self.focus_located(_screens(self.source))
                    or _blocker(self.app) or self.probe()!=self.source
                    or self.app.engine.active_digitizer() is not self.plan):
                self.stop()
                return
            if not self.app.engine.focus_digitizer(self.plan,card.draft):
                card.note = "请抬笔后再应用。当前落笔区域没有改变。"
                card.refresh()
                return
            self.plan = card.draft
            if self.canvas and not self.canvas.focus(self.plan):
                self.stop()
                return
            self.windows[1].contentView().update_plan(self.plan)
            self.close_focus()
            self.sync_trace()
        except Exception:
            self.stop()

    @objc.python_method
    def finish_pick(self,region,*,reopen=True):
        if not self.picker:
            return
        window,self.picker = self.picker,None
        _drop(window)
        self.restore_settings()
        if region is not None and self.source and self.source==self.probe():
            self.set_plan(region,self.plan.percent)
        if reopen:
            self.show()

    def windowDidResignKey_(self,notification):
        if notification.object()==self.picker:
            self.finish_pick(None,reopen=False)

    def windowWillClose_(self,notification):
        if notification.object()==self.win:
            self.view.drag = None
            self.end_practice()
            self.restore_settings()

    def stopDigitizer_(self,sender):
        self.stop()

    @objc.python_method
    def clear_windows(self):
        windows,self.windows = self.windows,None
        for window in windows or ():
            _drop(window)

    @objc.python_method
    def stop(self):
        routed = self.routing
        try:
            try:
                if self.canvas:
                    self.canvas.dismiss()
            finally:
                self.app.engine.stop_digitizer()
        finally:
            self.close_focus()
            self.end_practice()
            self.clear_windows()
            self.finish_pick(None,reopen=False)
            self.view.drag = None
            self.win.orderOut_(None)
            self.hidden_settings = None
            self.source = None
            self.plan = DIG.Plan(EXAMPLE,EXAMPLE.full)
            self.message = ""
            if routed:
                self.sync_trace()

    @objc.python_method
    def show(self):
        self.watch()
        owner = getattr(self.app,"win",None)
        if owner:
            owner._focus_left = 0
        self.refresh()
        self.win.center()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def tick(self):
        if self.windows:
            if (self.app.engine.active_digitizer() is not self.plan or
                    _blocker(self.app) or not self.located()):
                self.stop()
            elif self.focus and not self.focus_located(_screens(self.source)):
                self.close_focus()
        elif self.picker:
            if self.source!=self.probe() or _blocker(self.app) or not _screens(self.source):
                self.stop()
        elif self.win.isVisible():
            self.refresh()


def active(app):
    panel = getattr(app,"_digitizer_ui",None)
    return getattr(panel,"routing",False) is True


def toggle(app):
    panel = getattr(app,"_digitizer_ui",None)
    if panel is None:
        app._digitizer_ui = panel = MDPDigitizerPanel.alloc().init().configure(app)
    if panel.windows or panel.picker:
        panel.stop()
    else:
        panel.show()


def close(app):
    panel = getattr(app,"_digitizer_ui",None)
    if panel:
        panel.stop()


def tick(app):
    panel = getattr(app,"_digitizer_ui",None)
    if panel:
        try:
            panel.tick()
        except Exception:
            panel.stop()
            raise
