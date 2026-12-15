"""Manual DP-in picture inspection. Never changes display settings or captures pixels."""
import math
import time

import AppKit as A
import objc

import dptouch_check_ui as Check
import dptouch_display as DP
import dptouch_picture as P
import dptouch_picture_views as V
import dptouch_plugin_screens as Screens


def _screen(did):
    return next((s for s in A.NSScreen.screens() if
                 int(s.deviceDescription()["NSScreenNumber"])==did),None)


def binding(app):
    reason = Check.input_blocker(app)
    if reason:
        return None,reason
    if getattr(getattr(app,"_input_check_ui",None),"area",None):
        return None,"请先结束触控检查。"
    if getattr(getattr(app,"function_keys",None),"shade",None) is not None:
        return None,"软件调光会改变画面。请先在「亮度与声音」将平板画面调回 100%。"
    layout = Screens.current(app)
    if not layout or layout["mirrored"] or layout["primary"]==layout["tablet"]:
        return None,"可预览五张图。要实际检查，请把已识别的小米平板用作扩展副屏。"
    screen = _screen(layout["tablet"])
    if screen:
        source = P.target(layout,screen.backingScaleFactor(),DP.current(layout["tablet"]))
        if source:
            return source,""
    return None,"请等待平板显示档位稳定，需要至少 480 × 480 点。"


def _mac(win,source):
    screen = win.screen()
    return (screen and int(screen.deviceDescription()["NSScreenNumber"])==source.primary
            and A.NSContainsRect(V.R(*source.main),win.frame())
            and A.NSApp.isActive() and win.isKeyWindow() and win.isVisible())


def _located(panel):
    source = panel.session.live
    if not source or not panel.area or not panel.area.isVisible() or not _mac(panel.win,source):
        return False
    screen = panel.area.screen()
    return (screen and int(screen.deviceDescription()["NSScreenNumber"])==source.tablet
            and A.NSEqualRects(panel.area.frame(),V.R(*source.frame))
            and A.NSEqualRects(screen.frame(),panel.area.frame())
            and panel.area.backingScaleFactor()==source.scale)


def _center(win,source):
    frame = V.R(*source.main)
    w,h = win.frame().size
    if w>frame.size.width or h>frame.size.height:
        return False
    win.setFrameOrigin_(A.NSMakePoint(round(A.NSMidX(frame)-w/2),round(A.NSMidY(frame)-h/2)))
    return True


def _present(area):
    area.setIgnoresMouseEvents_(False)
    area.orderFront_(None)


def _copy(session,pasteboard=None):
    report = session.report()
    if not report:
        return False
    item = A.NSPasteboardItem.alloc().init()
    if not item.setString_forType_(report,A.NSPasteboardTypeString):
        return False
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    return bool(pasteboard.writeObjects_([item]))


class MDPPictureController(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.win,self.view,self.preview,self.buttons = V.make_panel(self)
        self.session = self.preview.session = P.Session()
        self.card,self.solid = 0,1
        self.source = self.area = self.output = self.guard = self.timer = None
        self.note = ""
        self.closed = False
        self.observing = False
        return self

    @objc.python_method
    def show(self):
        if self.area:
            self.finish()
        if not self.observing:
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification,
                         A.NSWorkspaceActiveSpaceDidChangeNotification):
                center.addObserver_selector_name_object_(self,"pausePicture:",name,None)
            self.observing = True
        if getattr(self.app,"win",None):
            self.app.win._focus_left = 0
        self.refresh()
        if not (self.source and _center(self.win,self.source)):
            self.win.center()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def sync_views(self):
        for view in (self.preview,self.output):
            if view is not None:
                state = self.card,self.solid
                if getattr(view,"image_state",None)!=state:
                    view.image_state = state
                    view.setNeedsDisplay_(True)

    @objc.python_method
    def refresh(self):
        if self.closed:
            return
        s = self.session
        now = time.monotonic()
        source,reason = binding(self.app)
        if self.area and (not s.running(now) or s.live!=source or not _located(self)):
            self.retire()
            self.note = "已结束平板显示，记录仍在下方。"
        self.source = source
        live = bool(self.area)
        if source and s.b and s.b.count() and s.b.source!=source:
            reason = "档位已变化，请先把本次存为 A 或清空本次。" if not s.a else "档位已变化，请先复制摘要或清空 B。"
        b = self.buttons
        for i,(label,*_) in enumerate(P.CARDS):
            b[f"card{i}"].update_label(label,True,i==self.card)
        for i,(label,_) in enumerate(P.COLORS):
            key = b[f"color{i}"]
            key.setHidden_(self.card!=P.SOLID)
            key.update_label(label,self.card==P.SOLID,i==self.solid)
        b["motion"].setHidden_(self.card!=P.MOVE)
        b["motion"].update_label("暂停移动" if self.timer else "开始移动 · 20 秒",self.card==P.MOVE)
        mark = s.b.marks[self.card] if s.b else 0
        for i,label in enumerate(("撤销记录","正常","有疑问")):
            b[f"mark{i}"].update_label(label,live and (i>0 or mark>0),i>0 and i==mark)
        any_b = bool(s.b and s.b.count())
        b["save"].update_label("存为 A",not s.a and any_b)
        b["save"].setToolTip_("结束平板显示，保留 A。换档后可再次检查，填入 B。")
        b["copy"].update_label("复制摘要",any_b or s.a)
        b["copy"].setToolTip_("用观察结果替换本机剪贴板，不含设备名或编号。")
        b["clear"].update_label("清空"+((" B" if any_b else " A") if s.a else "本次"),
                                not live and (any_b or s.a))
        b["done"].update_label("完成",True)
        b["apply"].update_label("结束平板显示" if live else "在平板上看",live or (source and not reason))
        tip = reason or "点击「在平板上看」铺满平板。点按平板或按 Esc 退出，最长两分钟。"
        if live:
            tip = f"点按平板或按 Esc 结束。切换窗口、换档或 {math.ceil(s.ends-now)} 秒后自动退出。"
        hint = ("请在平板上观察，再到这里逐项标记。可以随时结束，已记录的项目会保留。" if live else
                "可手动更改显示档位，再点「在平板上看」记录 B。两次都只反映目测结果。" if s.a else
                "只绘制检查图，不读取屏幕或修改显示设置。倍率为绘图倍率，刷新率为系统报告值。")
        state = self.card,source,s.a,s.b,live,tip,self.note or hint
        if getattr(self.view,"state",None)!=state:
            self.view.state = state
            self.view.setNeedsDisplay_(True)
        self.sync_views()

    @objc.python_method
    def begin(self,expected):
        if not expected or self.area or expected!=self.source or not self.buttons["apply"].isEnabled():
            return
        self.pause()
        if not _mac(self.win,expected):
            if not _center(self.win,expected) or not _mac(self.win,expected):
                self.note = "检查窗口需要完整放在 Mac 主屏。请调整位置后重试。"
                self.refresh()
                return
        if not self.session.begin(expected,time.monotonic()):
            return
        try:
            self.area,self.output = V.make_area(self,expected)
            self.sync_views()
            if binding(self.app)[0]!=expected or not _mac(self.win,expected):
                raise ValueError("画面已变化")
            _present(self.area)
            if not _located(self):
                raise ValueError("平板无法覆盖")
            self.guard = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                .25,self,"guardPicture:",None,True)
            A.NSRunLoop.mainRunLoop().addTimer_forMode_(self.guard,A.NSRunLoopCommonModes)
        except Exception:
            self.retire()
            self.note = "无法在平板上显示，请在扩展桌面稳定后重试。"
        self.refresh()

    def pictureAction_(self,sender):
        if self.closed or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if self.buttons.get(key) is not sender:
            return
        try:
            self.choose(key)
        except Exception:
            self.retire()
            self.note = "本次操作未完成，请检查屏幕状态。"
            self.refresh()

    @objc.python_method
    def choose(self,key):
        if key=="done":
            self.stop()
            return
        expected,live = self.source,bool(self.area)
        self.note = ""
        self.refresh()
        if live!=bool(self.area) or not self.buttons[key].isEnabled():
            return
        if key=="apply":
            if live:
                self.finish()
            elif expected==self.source:
                self.begin(expected)
            return
        if key.startswith("card"):
            self.pause()
            self.card = int(key[4:])
        elif key.startswith("color"):
            self.solid = int(key[5:])
        elif key.startswith("mark"):
            self.session.mark(self.card,int(key[4:]),time.monotonic())
        elif key=="motion":
            if self.timer:
                self.pause()
            else:
                self.session.started = time.monotonic()
                self.timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                    1/60,self,"movePicture:",None,True)
                A.NSRunLoop.mainRunLoop().addTimer_forMode_(self.timer,A.NSRunLoopCommonModes)
        elif key=="save":
            self.retire()
            self.session.save()
        elif key=="clear":
            self.session.clear()
        elif key=="copy":
            try:
                ok = _copy(self.session)
            except Exception:
                ok = False
            self.note = "已复制人工观察摘要到本机剪贴板。" if ok else "复制未完成。"
        self.refresh()

    def guardPicture_(self,timer):
        if timer is not self.guard or not self.area:
            return
        try:
            if not _located(self) or not self.session.running(time.monotonic()):
                self.finish("已自动结束平板显示。")
        except Exception:
            self.retire()

    def movePicture_(self,timer):
        if timer is not self.timer or self.closed:
            return
        try:
            now = time.monotonic()
            if self.area and not self.session.running(now):
                self.finish("已自动结束平板显示。")
            elif self.session.elapsed(now) is None:
                self.pause()
                self.refresh()
            else:
                self.preview.setNeedsDisplay_(True)
                if self.output:
                    self.output.setNeedsDisplay_(True)
        except Exception:
            self.retire()

    @objc.python_method
    def pause(self):
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        self.session.started = None
        self.preview.setNeedsDisplay_(True)
        if self.output:
            self.output.setNeedsDisplay_(True)

    @objc.python_method
    def retire(self):
        area,output = self.area,self.output
        self.area = self.output = None
        if area:
            output.owner = None
            try:
                area.setIgnoresMouseEvents_(True)
            finally:
                area.orderOut_(None)
        if self.guard:
            self.guard.invalidate()
            self.guard = None
        self.pause()
        self.session.stop()

    @objc.python_method
    def finish(self,message=""):
        self.retire()
        self.note = message
        self.refresh()

    def windowDidResignKey_(self,notice):
        if self.area or self.timer:
            self.finish("切换窗口后已停止检查图。")

    def pausePicture_(self,notice):
        self.retire()
        self.note = "已停止检查图，观察记录仍保留。"

    @objc.python_method
    def cancel(self):
        if self.area:
            self.finish()
        else:
            self.stop()

    def windowWillClose_(self,notice):
        self.stop()

    @objc.python_method
    def stop(self):
        if self.closed:
            return
        self.closed = True
        self.retire()
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.win.setDelegate_(None)
        self.win.orderOut_(None)
        self.session = self.preview.session = P.Session()
        self.view.state = None
        if getattr(self.app,"_picture_ui",None) is self:
            self.app._picture_ui = None


def open_panel(app):
    owner = getattr(app,"_picture_ui",None)
    if not owner:
        app._picture_ui = owner = MDPPictureController.alloc().init().configure(app)
    owner.show()


def interrupt(app):
    owner = getattr(app,"_picture_ui",None)
    if owner and (owner.area or owner.timer):
        owner.pausePicture_(None)


def close(app):
    owner = getattr(app,"_picture_ui",None)
    if owner:
        owner.stop()


def tick(app):
    owner = getattr(app,"_picture_ui",None)
    if owner:
        try:
            owner.refresh()
        except Exception:
            owner.stop()
