"""TouchView. Select one window, revalidate the DP-in target, display locally."""
import AppKit as A
import objc

import dptouch_sdk as SDK
import dptouch_window_feed as Feed
from . import camera as G
from . import views as V
from . import _chrome as C
from . import annotation as Ink

VERSION = "0.3.1"
ENDED = {
    "cancelled": "已取消选择。没有共享窗口。",
    "busy": "系统选择器正在使用中，请稍后再试。",
    "rejected": "请选择其他应用的一个普通窗口。不能选择整屏或多窗口。",
    "failed": "系统未提供所选窗口的画面。请检查共享提示或改选其他窗口。",
    "changed": "屏幕、桌面或连接有变化，已结束镜像。请重新选择。",
    "ended": "系统已停止提供画面。需要继续时，请重新选择窗口。",
    "timeout": "等待选择或画面超时，已结束。可以重新选择。",
}


def _placed(panel,target):
    screen = panel.screen()
    return bool(panel.isVisible() and screen and not panel.ignoresMouseEvents() and
                int(screen.deviceDescription()["NSScreenNumber"])==target["id"] and
                A.NSEqualRects(panel.frame(),C.R(*target["visible"])) and
                A.NSEqualRects(screen.frame(),C.R(*target["frame"])))


class MDPTouchView(A.NSObject):
    @objc.python_method
    def configure(self,on_hide):
        self.on_hide = on_hide
        self.layout = self.target = self.win = self.output = self.timer = None
        self.feed = self.screen = self.picture = None
        self.tools = {}
        self.mode,self.note = "sample",""
        self.framing = G.Framing(G.SAMPLE,V.PREVIEW)
        self.observing = self.mark = self.placing = False
        self.ink = None
        self.gesture = self.selection = None
        self.supported = Feed.available()
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.mode!="sample"))

    @property
    def camera(self):
        return self.framing.current

    @property
    def area(self):
        return ("A 区" if self.framing.active==0 else "B 区") if self.framing.axis else ""

    @property
    def choosing(self):
        return self.mode=="choosing"

    @property
    def editing(self):
        return bool(self.ink and self.ink.editing)

    @property
    def frozen(self):
        return bool(self.ink and not self.framing.axis)

    @objc.python_method
    def build(self):
        if self.win:
            return
        self.win = V.window(self)
        self.output = V.window(self,True)
        self.view,self.canvas,self.nav,self.buttons = V.controls(self)
        self.refresh()

    @objc.python_method
    def caption(self):
        if self.mode=="lesson":
            return "平板练习中  ·  内置示例"
        if self.feed:
            return {"choosing":"等待系统选择器","starting":"正在连接所选窗口"}.get(
                self.mode,"正在镜像一个窗口  ·  无声音")
        if not self.supported:
            return "内置练习  ·  系统选择器不可用"
        if self.target:
            return "内置练习  ·  平板已就绪"
        return "内置练习  ·  等待双屏"

    @objc.python_method
    def hint(self):
        if self.note:
            return self.note
        if self.choosing:
            return "在系统选择器里选一个窗口。窗口内可见的内容会同步到平板。"
        if self.editing:
            where = "在平板" if self.mode!="sample" else "在左侧"
            return (where+" A 区批注，B 区仍可拖动取景。点「完成」保留，恢复 A 时清除。" if self.area else
                    where+"定格画面上批注。「完成」保留笔迹，恢复、换布局或结束会清除。")
        if self.frozen:
            return "画面已定格。可继续批注。「恢复」会清除定格画面和全部临时笔迹。"
        if self.mark:
            return "在取景区拖出要放大的范围。再点一次「框选」可取消。"
        if self.framing.held:
            return ("A 区已定格，B 区继续显示窗口。恢复 A 或切换排列会清除定格。" if self.feed else
                    "A 区已定格。试试拖动 B 区。恢复 A 或切换排列会清除定格。")
        if self.framing.axis:
            return f"正在调整 {self.area}。轻点另一区切换，拖动和倍率只影响选中的一边。两边来自同一个窗口。"
        if self.feed:
            return "在平板拖动取景。手势只调整镜像，原窗口仍在 Mac 上操作。"
        if self.layout and not self.target:
            return G.displays(self.layout)[1]
        return "试试框选一行时间。滚动或捏合可以缩放，拖动查看细节，双击回到整窗。"

    @objc.python_method
    def refresh(self):
        if not self.win:
            return
        b = self.buttons
        busy = self.mode!="sample"
        C.state(b["lesson"],enabled=bool(self.target and not busy))
        reason = G.displays(self.layout)[1]
        b["lesson"].setToolTip_(reason or "在平板上练习，不共享窗口。")
        b["select"].setToolTip_("结束当前操作" if busy else
                                reason or "通过系统选择器共享一个窗口。")
        C.state(b["select"],enabled=busy or bool(self.target and self.supported),
                caption={"sample":"选择窗口…","choosing":"取消选择","lesson":"结束练习"}.get(
                    self.mode,"结束镜像"))
        b["select"].accent = 0xC54A3C if busy else V.ACCENT
        b["select"].setNeedsDisplay_(True)
        if getattr(self.view,"tool_mode",None)!=(bool(self.area),bool(self.ink),self.editing):
            V.arrange(self)
        for group in (b,self.tools):
            if group:
                compact = group is not b and self.screen.bounds().size.width<680
                C.state(group["mark"],active=self.mark,enabled=not self.choosing and not self.frozen,
                        caption="框选" if group is not b or self.ink else "框选放大")
                holding = self.framing.held
                title = "恢复 A" if holding else "定格 A"
                button = group["hold"]
                C.state(button,active=holding,caption=title[:2] if compact else title,
                        enabled=bool(self.area and self.mode in ("sample","lesson","live") and
                                     (not self.feed or hasattr(self.feed,"setFirstPaneHeld_"))))
                button.setAccessibilityLabel_(title+" 区")
                button.setToolTip_("清除定格和临时批注，恢复 A 区" if holding else "只定格 A 区可见画面，B 区继续更新")
                title = ("恢复实时" if self.feed else "恢复练习") if self.frozen else "定格批注"
                C.state(group["freeze"],active=self.frozen,caption=title[:2] if compact else title,
                        enabled=bool(not self.area and self.mode in ("sample","lesson","live") and
                                     (not self.feed or hasattr(self.feed,"setPictureHeld_"))))
                group["freeze"].setAccessibilityLabel_(title)
                group["freeze"].setToolTip_("恢复当前窗口的最新画面，清除临时批注" if self.frozen else
                                             "定格当前可见区域并开始批注。共享仍会继续。")
                label = "批注 A" if self.area else "继续批注"
                C.state(group["ink"],enabled=bool(self.ink),caption="批注" if compact else label)
                group["ink"].setToolTip_("只在 A 区的定格画面上批注" if holding else "继续在定格画面上批注")
                if self.editing:
                    self.update_ink(group)
                for axis,title in zip(G.AXES,("上下","左右")):
                    selected = axis==self.framing.axis
                    label = ("回到单区" if selected else title+"对照") if group is b else (
                        "单区" if selected else title)
                    C.state(group[axis],active=selected,caption=label,enabled=not self.choosing and
                            (not self.feed or hasattr(self.feed,"showFirstPane_frame_secondPane_frame_")))
                    group[axis].setToolTip_(("回到单区" if selected else title+"对照")+
                                            ("，并清除定格" if holding else ""))
                for i,value in enumerate(G.ZOOMS):
                    C.state(group["z"+str(i)],enabled=not self.choosing and not self.frozen,
                            active=abs(value-self.camera.zoom)<.004)
        if self.tools:
            label = "结束练习" if self.mode=="lesson" else "结束镜像"
            short = self.tools["stop"].frame().size.width<63
            C.state(self.tools["stop"],caption="结束" if short else label)
            self.tools["stop"].setAccessibilityLabel_(label)
        for view in (self.view,self.canvas,self.canvas.outline,self.nav,self.screen,self.picture,
                     self.picture.outline if self.picture else None):
            if view:
                view.setNeedsDisplay_(True)
        if self.feed and self.picture:
            try:
                if self.framing.axis:
                    (a,first),(b,second) = self.framing.layers()
                    if not self.feed.showFirstPane_frame_secondPane_frame_(
                            C.R(*a),C.R(*first),C.R(*b),C.R(*second)):
                        self.end(ENDED["changed"])
                elif not self.frozen:
                    self.feed.setPictureFrame_(C.R(*self.camera.layer))
            except Exception:
                self.end(ENDED["failed"])

    @objc.python_method
    def update_ink(self,group):
        pen,board = self.ink.pen,self.ink.board
        for key in Ink.TITLES:
            C.state(group[key],active=key==pen.tool)
        C.state(group["undo"],enabled=bool(board.past))
        C.state(group["redo"],enabled=bool(board.future))
        C.state(group["clear"],enabled=bool(board.strokes))
        color,name = Ink.I.COLORS[pen.color]
        width = Ink.I.WIDTHS[pen.weight][1]
        group["color"].tint = color
        group["color"].setNeedsDisplay_(True)
        C.state(group["color"],enabled=pen.tool!="erase",caption=name if pen.tool!="erase" else "笔色")
        C.state(group["weight"],caption=width+"线" if pen.tool!="erase" else width+"橡皮")
        for key,tip in (("color",name+"，点击切换颜色"),("weight",width+"，点击切换粗细"),
                        ("clear","清空临时笔迹，可以撤回"),("done","收起画笔，保留定格和笔迹")):
            group[key].setToolTip_(tip)
            group[key].setAccessibilityLabel_(tip)

    @objc.python_method
    def drop_ink(self):
        if self.ink:
            self.ink.discard()
            self.ink = None

    @objc.python_method
    def ink_surface(self,surface):
        # The Mac's live control diagram never shows a frame or handwritten marks.
        return (surface is self.canvas if self.mode=="sample" else
                self.mode in ("lesson","live") and surface is self.picture and surface is not None)

    @objc.python_method
    def annotate(self,surface,phase,point,event):
        sheet = self.ink
        if not self.editing or not self.ink_surface(surface):
            return False
        if not sheet.matches(self.framing):
            self.end(ENDED["changed"])
            return True
        if phase!="down" and sheet.tracking is not surface:
            return False
        if phase=="down":
            sheet.abort()
            if sheet.point(point) is None:
                return False
            self.gesture = self.selection = None
        if self.mode!="sample" and phase in ("down","up"):
            if not self.current() or not _placed(self.output,self.target):
                self.end(ENDED["changed"])
                return True
        pressure = SDK.pen_pressure(event) if event is not None else None
        if sheet.stroke(surface,phase,point,pressure):
            # A pressure update never reconfigures the native stream or moves B.
            surface.outline.setNeedsDisplay_(True)
            if phase=="up":
                self.view.setNeedsDisplay_(True)
                for group in self.buttons,self.tools:
                    if group:
                        self.update_ink(group)
            return True
        return False


    @objc.python_method
    def cancel_gesture(self):
        self.mark = False
        self.gesture = self.selection = None
        if self.ink:
            self.ink.abort()

    @objc.python_method
    def hold(self,value):
        if self.mode not in ("sample","lesson","live") or type(value) is not bool:
            return False
        if value==bool(self.ink):
            return True
        self.cancel_gesture()
        self.note = ""
        if self.feed:
            try:
                setter = self.feed.setFirstPaneHeld_ if self.framing.axis else self.feed.setPictureHeld_
                if not setter(value):
                    if value and self.feed.state()=="live":
                        self.note = "暂时无法定格。请等待窗口画面稳定后再试。"
                        self.refresh()
                    else:
                        self.end(ENDED["changed"])
                    return False
            except Exception:
                self.end(ENDED["failed"])
                return False
        if self.framing.axis:
            self.framing.hold(value)
        if value:
            self.ink = Ink.Sheet(self.framing,editing=not self.framing.axis)
        else:
            self.drop_ink()
        return True

    @objc.python_method
    def zoom(self,level,anchor=None):
        if self.choosing or self.frozen:
            return
        self.cancel_gesture()
        self.note = ""
        self.framing.update(self.camera.scale(level,anchor))
        self.refresh()

    @objc.python_method
    def zoom_at(self,surface,factor,point):
        if self.choosing or self.frozen or (surface is not self.canvas and surface is not self.picture):
            return
        anchor = self.framing.pick(point)
        if anchor is not None:
            self.zoom(self.camera.zoom*factor,anchor)

    @objc.python_method
    def locate(self,point):
        if self.choosing or self.frozen:
            return
        self.cancel_gesture()
        self.note = ""
        camera = self.camera
        if camera.zoom==1:
            camera = camera.scale(2)
        self.framing.update(camera.locate(point))
        self.refresh()

    @objc.python_method
    def drag(self,surface,phase,point,clicks=1,event=None):
        if self.choosing or (surface is not self.canvas and surface is not self.picture):
            return
        if self.annotate(surface,phase,point,event) or phase=="pressure" or self.frozen:
            return
        if phase=="down":
            self.gesture = self.selection = None
            local = self.framing.pick(point)
            if local is None:
                self.refresh()
                return
            if clicks>=2:
                self.zoom(1)
                return
            self.gesture = (surface,local,self.camera)
            self.note = ""
        if not self.gesture or self.gesture[0] is not surface:
            return
        _,start,original = self.gesture
        point = self.framing.local(point)
        if self.mark:
            self.selection = original.selection(start,point)
            if phase=="up":
                self.framing.update(original.enclose(start,point))
                if self.camera is original:
                    self.note = "范围太小。请重新框选较大的区域。"
                self.cancel_gesture()
        else:
            delta = tuple(b-a for a,b in zip(start,point))
            self.framing.update(original.pan(delta))
            if phase=="up":
                self.cancel_gesture()
        self.refresh()

    @objc.python_method
    def clear_screen(self):
        if self.output:
            self.output.setAlphaValue_(0.)
            self.output.orderOut_(None)
        if self.screen:
            for b in self.tools.values():
                b.setTarget_(None)
            self.screen.owner = self.picture.owner = self.picture.outline.owner = None
            self.picture.outline.surface = self.picture.outline = None
            self.screen = self.picture = None
            self.tools = {}
            self.output.setContentView_(None)

    @objc.python_method
    def end(self,note=""):
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        feed,self.feed = self.feed,None
        self.mode,self.note = "sample",note
        self.cancel_gesture()
        self.drop_ink()
        try:
            if feed:
                feed.stop()
        finally:
            self.clear_screen()
            self.framing = G.Framing(G.SAMPLE,V.PREVIEW)
            self.refresh()

    @objc.python_method
    def set_layout(self,layout):
        if layout==self.layout:
            return
        busy = self.mode!="sample"
        self.layout,self.target = layout,G.destination(layout)
        if busy:
            self.end(ENDED["changed"])
        else:
            self.refresh()

    @objc.python_method
    def current(self):
        return bool(self.win.isVisible() and self.target and self.layout==SDK.dp_layout())

    @objc.python_method
    def place(self):
        if not self.current():
            self.end(ENDED["changed"])
            return
        self.placing = True
        try:
            # Stage a blank, invisible output first. Verify the actual window
            # position and fresh display identity before attaching any image.
            self.output.setAlphaValue_(0.)
            self.output.setFrame_display_(C.R(*self.target["visible"]),False)
            view = self.target["visible"][2:]
            self.screen,self.picture,self.tools = V.screen(self,view)
            self.output.orderFrontRegardless()
            if not _placed(self.output,self.target) or not self.current():
                self.end(ENDED["changed"])
                return
            source = tuple(self.feed.imageSize()) if self.feed else G.SAMPLE
            self.framing = G.Framing(source,(view[0],view[1]-V.BAR))
            if self.feed:
                self.mode = "starting"
                if not self.feed.startInView_displayNumber_(self.picture,self.target["id"]):
                    self.end(ENDED.get(self.feed.state(),ENDED["failed"]))
                    return
            if not self.current() or not _placed(self.output,self.target):
                self.end(ENDED["changed"])
                return
            self.refresh()
            if self.picture:
                self.output.setAlphaValue_(1.)
        except Exception:
            self.end(ENDED["failed"])
        finally:
            self.placing = False

    @objc.python_method
    def select(self,lesson):
        if self.mode!="sample" or not self.current():
            self.set_layout(SDK.dp_layout())
            return
        self.cancel_gesture()
        if self.ink:
            self.drop_ink()
            self.framing = G.Framing(G.SAMPLE,V.PREVIEW)
        self.note = ""
        if lesson:
            self.mode = "lesson"
            self.place()
        elif self.supported:
            try:
                self.feed = Feed.create()
                self.mode = "choosing"
                self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    .15,self,"poll:",None,True)
                self.refresh()
                pair,_ = G.displays(self.layout)
                self.feed.selectWindowForDisplay_controlDisplay_primaryDisplay_(
                    self.target["id"],pair[0]["id"],self.layout["primary"])
            except Exception:
                self.end(ENDED["failed"])

    def poll_(self,timer):
        if timer is not self.timer or not self.feed or self.placing:
            return
        try:
            state = str(self.feed.state())
            if state=="ready" and self.choosing:
                self.place()
            elif state=="live" and self.mode=="starting":
                self.mode = "live"
                self.refresh()
            elif state!=self.mode:
                self.end(ENDED.get(state,ENDED["failed"]))
        except Exception:
            self.end(ENDED["failed"])

    def performAction_(self,sender):
        key = str(sender.identifier())
        if ((sender is not self.buttons.get(key) and sender is not self.tools.get(key)) or
                not sender.isEnabled() or sender.isHidden()):
            return
        if key=="select":
            if self.mode=="sample":
                self.select(False)
            else:
                self.end("已结束本次显示。重新开始时请选择窗口。")
        elif key=="stop":
            self.end()
        elif key=="lesson":
            self.select(True)
        elif key in G.AXES:
            if self.ink and not self.hold(False):
                return
            self.cancel_gesture()
            self.framing.toggle(key)
            self.note = ""
            self.refresh()
        elif key in ("hold","freeze"):
            if self.hold(not self.ink):
                self.refresh()
        elif key=="ink" and self.ink:
            self.cancel_gesture()
            self.ink.editing = True
            self.note = ""
            self.refresh()
        elif key in Ink.TITLES and self.editing:
            self.cancel_gesture()
            self.ink.tool(key)
            self.refresh()
        elif key=="mark":
            was = self.mark
            self.cancel_gesture()
            self.mark = not was
            self.note = ""
            self.refresh()
        elif key.startswith("z"):
            self.zoom(G.ZOOMS[int(key[1:])])

    def windowShouldClose_(self,window):
        self.hide()
        return False

    def windowDidMove_(self,notification):
        if self.screen and not self.placing and notification.object()==self.output:
            self.tick()

    def windowDidResize_(self,notification):
        self.windowDidMove_(notification)

    def spaceChanged_(self,notification):
        self.hide()

    @objc.python_method
    def tick(self):
        if self.placing:
            return
        if self.mode!="sample" and not self.win.isVisible():
            self.hide()
            return
        self.set_layout(SDK.dp_layout())
        if self.screen and not _placed(self.output,self.target):
            self.end(ENDED["changed"])

    @objc.python_method
    def show(self):
        self.build()
        self.set_layout(SDK.dp_layout())
        self.note = ""
        try:
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            center.addObserver_selector_name_object_(
                self,"spaceChanged:",A.NSWorkspaceActiveSpaceDidChangeNotification,None)
            self.observing = True
            pair,_ = G.displays(self.layout)
            if pair:
                self.win.setFrame_display_(C.panel_frame(pair[0],*self.win.frame().size),False)
            else:
                self.win.center()
            self.refresh()
            self.win.orderFrontRegardless()
            if not self.win.isVisible():
                self.hide()
        except Exception:
            self.hide()
            raise

    @objc.python_method
    def hide(self):
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.layout = self.target = None
        self.end()
        if self.win:
            self.win.orderOut_(None)
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def suspend(self,reason):
        if self.is_visible:
            self.hide()

    @objc.python_method
    def close(self):
        self.hide()
        if self.win:
            for b in self.buttons.values():
                b.setTarget_(None)
            self.view.owner = self.canvas.owner = self.nav.owner = self.canvas.outline.owner = None
            self.canvas.outline.surface = self.canvas.outline = None
            for w in (self.output,self.win):
                w.setDelegate_(None)
                w.close()
            self.win = self.output = self.view = self.canvas = self.nav = None
            self.buttons = {}


def create(on_hide=None,log=None):
    return MDPTouchView.alloc().init().configure(on_hide)
