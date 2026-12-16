"""A voluntary, time-limited test in a foreground window on the known tablet."""
import time

import AppKit as A
import objc

import dptouch_check_views as V
import dptouch_input_check as C
import dptouch_plugin_screens as Screens
from dptouch_sdk import pen_pressure
from dptouch_display_plugins import DISPLAY_PLUGINS


def input_blocker(app):
    if not app.enabled or app._quitting:
        return "请先开启输入桥接。"
    if getattr(app,"_pen_guide_window",None) is not None:
        return "请先结束笔尖对齐或黑边测量。"
    pen = getattr(app,"_digitizer_ui",None)
    if getattr(pen,"routing",False) or getattr(pen,"picker",None):
        return "请先结束数位板模式。"
    if app.mirror_preview.phase not in ("idle","kept"):
        return "请先确认或恢复临时显示布局。"
    tools = getattr(app,"_plug_ctls",{})
    if any(getattr(tools.get(meta["id"]),"is_visible",False) for meta in DISPLAY_PLUGINS):
        return "请先收起双屏插件，以免遮住检查区。"
    return ""


def _located(window,source):
    if not (A.NSApp.isActive() and window.isVisible() and window.isKeyWindow()):
        return False
    screen = window.screen()
    return bool(screen and int(screen.deviceDescription()["NSScreenNumber"])==source.screen.tablet and
                A.NSEqualRects(window.frame(),V.R(*source.screen.visible)) and
                A.NSEqualRects(screen.frame(),V.R(*source.screen.frame)) and
                A.NSEqualRects(screen.visibleFrame(),window.frame()))


def copy_summary(source,results,*,pasteboard=None):
    report = C.summary(source,results)
    if not report:
        return False
    item = A.NSPasteboardItem.alloc().init()
    if not item.setString_forType_(report,A.NSPasteboardTypeString):
        return False
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    return bool(pasteboard.writeObjects_([item]))


class MDPCheckController(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.source = self.exercise = self.token = self.timer = self.area = None
        self.stage = self.actions = None
        self.results,self.note = {},""
        self.observing = False
        self.win,self.view,self.buttons = V.make_panel(self)
        return self

    @objc.python_method
    def binding(self):
        if getattr(getattr(self.app,"_picture_ui",None),"area",None):
            return None,"请先结束画面检查。"
        reason = input_blocker(self.app)
        if reason:
            return None,reason
        layout = Screens.current(self.app)
        if layout and layout["mirrored"]:
            return None,"请切到扩展桌面，避免在镜像的两屏上同时显示检查区。"
        screen = C.screen(layout)
        if not screen:
            return None,"请连接已识别的平板，检查区需要至少 460 × 460 点的独立画面。"
        source = self.app.engine.input_check_source(screen)
        if not source:
            return None,"输入服务正在变化，请稍后重试。"
        return source,""

    @objc.python_method
    def refresh(self):
        source,reason = self.binding()
        if source!=self.source:
            self.source = source
            self.results.clear()
            self.note = ""
        caption = "等待连接"
        if source:
            w,h = source.screen.frame[2:]
            caption = f"{C.mode_name(source)}  ·  {int(w)} × {int(h)} 点"
        rows = []
        for task in C.NAMES:
            blocked = reason or source.blocker(task)
            result = self.results.get(task)
            button = self.buttons[task]
            title = "重测" if result else "开始"
            button.update_label(title,not blocked)
            button.setAccessibilityLabel_(title+C.NAMES[task])
            button.setToolTip_(blocked or title+C.NAMES[task])
            rows.append((task,result,"" if reason else blocked))
        self.buttons["clear"].update_label("清空结果",bool(self.results))
        self.buttons["copy"].update_label("复制摘要",bool(self.results))
        self.buttons["copy"].setToolTip_("仅把检查摘要复制到本机，替换剪贴板当前内容")
        self.buttons["apply"].update_label("完成",True)
        tip = reason or "点击「开始」在平板上检查。按 Esc 取消，切换窗口或两分钟后自动结束。"
        note = self.note or "结果只在本窗口保留。「复制摘要」不含原始点位、笔迹或设备编号。"
        picture = caption,tip,tuple(rows),note
        if getattr(self.view,"picture",None)!=picture:
            self.view.picture = picture
            self.view.setNeedsDisplay_(True)
            self.view.setToolTip_(tip)

    @objc.python_method
    def show(self):
        if self.area:
            self.stop()
            return
        if not self.observing:
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification,
                         A.NSWorkspaceActiveSpaceDidChangeNotification):
                center.addObserver_selector_name_object_(self,"checkPaused:",name,None)
            self.observing = True
        owner = getattr(self.app,"win",None)
        if owner:
            owner._focus_left = 0
        self.refresh()
        self.win.center()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    def checkAction_(self,sender):
        if self.area or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if key=="apply":
            self.stop()
            return
        if key=="clear":
            self.results.clear()
            self.note = ""
        elif key=="copy":
            try:
                success = copy_summary(self.source,self.results)
            except Exception:
                success = False
            self.note = "已复制检查摘要到本机剪贴板。" if success else "未能复制摘要，请稍后重试。"
        elif key in C.NAMES:
            self.begin(key)
            return
        self.refresh()

    @objc.python_method
    def begin(self,task):
        expected = self.source
        self.refresh()
        if not expected or self.source!=expected or expected.blocker(task):
            return
        self.note = ""
        self.exercise = C.Exercise(expected,task)
        try:
            self.area,self.stage,self.actions = V.make_area(self,self.exercise)
            self.win.orderOut_(None)
            self.area.makeKeyAndOrderFront_(None)
            if not self.valid() or not self.arm():
                raise RuntimeError("检查区无法激活")
            self.timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                1/30,self,"checkFrame:",None,True)
            A.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer,A.NSRunLoopCommonModes)
        except Exception:
            self.retire()
            self.note = "检查区未就绪。请等平板和输入模式稳定后再试。"
            self.restore()

    @objc.python_method
    def arm(self):
        self.started = time.monotonic()
        self.last_tap = 0.
        if self.exercise.task==C.PEN:
            return True
        self.token = self.app.engine.start_input_check(self.source,self.exercise.task)
        return self.token is not None

    @objc.python_method
    def valid(self):
        return bool(self.area and _located(self.area,self.source) and
                    self.source==self.binding()[0])

    def checkFrame_(self,timer):
        if self.timer!=timer or not self.area:
            return
        try:
            self.frame_update()
        except Exception:
            self.stop()

    @objc.python_method
    def frame_update(self):
        if (not _located(self.area,self.source) or input_blocker(self.app) or
                time.monotonic()-self.started>=C.LIMIT):
            self.stop()
            return
        if self.token is None:
            if self.app.engine.input_check_source(self.source.screen)!=self.source:
                self.stop()
            return
        snap = self.app.engine.read_input_check(self.token)
        if snap is None:
            self.stop()
            return
        e = self.exercise
        previous = e.contacts,e.hold,e.peak,len(e.raw),e.rejected,e.message
        self.accept_snapshot(snap)
        if snap.frames or snap.overflow or previous!=(e.contacts,e.hold,e.peak,len(e.raw),e.rejected,e.message):
            self.stage.setNeedsDisplay_(True)

    @objc.python_method
    def accept_snapshot(self,snap):
        before = len(self.exercise.raw)
        self.exercise.observe(snap)
        if len(self.exercise.raw)>before:
            self.last_tap = time.monotonic()

    @objc.python_method
    def exclude_finish(self):
        # A finger can activate Finish too. Exclude only that last release,
        # never classify a displaced target as a toolbar action mid-exercise.
        e = self.exercise
        if e.task==C.GRID and e.raw and time.monotonic()-self.last_tap<.15:
            x,y = e.position(e.raw[-1])
            hit = A.NSInsetRect(self.actions["apply"].frame(),-5,-5)
            if A.NSPointInRect((x,self.source.screen.size[1]-y),hit):
                e.raw.pop()

    @objc.python_method
    def reading(self,kind,event):
        if not self.area or not _located(self.area,self.source):
            return
        e = self.exercise
        if e.task==C.GRID and kind=="down":
            x,y = self.stage.convertPoint_fromView_(event.locationInWindow(),None)
            e.click((x,self.source.screen.size[1]-y))
            self.stage.setNeedsDisplay_(True)
        elif e.task==C.LINE and kind in ("down","drag","up"):
            x,y = self.stage.convertPoint_fromView_(event.locationInWindow(),None)
            e.motion.mouse(kind,(x,self.source.screen.size[1]-y))
            self.stage.setNeedsDisplay_(True)
        elif e.task==C.PEN:
            if kind=="up":
                if e.trail and e.trail[-1]:
                    e.trail.append(None)
                return
            amount = pen_pressure(event)
            if not amount:
                return
            x,y = self.stage.convertPoint_fromView_(event.locationInWindow(),None)
            w,h = self.source.screen.size
            if 16<=x<w-16 and 75<=y<h-64:
                e.pressure((x,h-y),amount)
                self.stage.setNeedsDisplay_(True)
            elif e.trail and e.trail[-1]:
                e.trail.append(None)

    def areaAction_(self,sender):
        if not self.area or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if key=="retry":
            try:
                if self.token is not None:
                    self.app.engine.stop_input_check(self.token)
                    self.token = None
                self.exercise = C.Exercise(self.source,self.exercise.task)
                self.stage.exercise = self.exercise
                if not self.valid() or not self.arm():
                    self.stop()
                    return
                self.stage.setNeedsDisplay_(True)
            except Exception:
                self.stop()
        else:
            self.finish(key=="apply")

    @objc.python_method
    def retire(self):
        # Detach the reader before window operations can deliver notifications.
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        if self.token is not None:
            self.app.engine.stop_input_check(self.token)
            self.token = None
        win,self.area = self.area,None
        self.exercise = None
        if self.stage:
            self.stage.exercise = None
        self.actions = self.stage = None
        if win:
            win.setDelegate_(None)
            win.orderOut_(None)
            win.close()

    @objc.python_method
    def restore(self):
        if not self.app._quitting:
            self.refresh()
            self.win.makeKeyAndOrderFront_(None)

    @objc.python_method
    def finish(self,keep):
        if not self.area:
            return
        try:
            if keep and self.valid() and time.monotonic()-self.started<C.LIMIT:
                snap = self.app.engine.read_input_check(self.token) if self.token else None
                if snap is not None or not self.token:
                    if snap is not None:
                        self.accept_snapshot(snap)
                    self.exclude_finish()
                    self.results[self.exercise.task] = self.exercise.result()
        finally:
            self.retire()
        self.restore()

    def windowDidResignKey_(self,notification):
        if self.area and notification.object()==self.area:
            self.stop()

    def windowWillClose_(self,notification):
        if notification.object()==self.win:
            self.stop()

    def checkPaused_(self,notification):
        self.stop()

    @objc.python_method
    def stop(self):
        self.retire()
        self.win.orderOut_(None)
        self.source = None
        self.results.clear()
        self.note = ""
        self.view.picture = ("","",(),"")
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False


def open_panel(app):
    panel = getattr(app,"_input_check_ui",None)
    if panel is None:
        app._input_check_ui = panel = MDPCheckController.alloc().init().configure(app)
    panel.show()


def close(app):
    panel = getattr(app,"_input_check_ui",None)
    if panel:
        panel.stop()


def tick(app):
    panel = getattr(app,"_input_check_ui",None)
    if panel:
        try:
            if panel.area:
                if not panel.valid():
                    panel.stop()
            elif panel.win.isVisible():
                panel.refresh()
        except Exception:
            panel.stop()
