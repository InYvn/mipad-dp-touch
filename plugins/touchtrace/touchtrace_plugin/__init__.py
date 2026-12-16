"""TouchTrace · a click-through reference sheet on the verified DP-in display."""
from dataclasses import replace
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import geometry as G
from . import reference as I
from . import paint as Paint
from . import views as V
from . import guides as Guides
from . import guide_editor as Studio
from . import street as Street

VERSION = "0.3.0"


def _at(panel,target,screen_id):
    screen = panel.screen()
    return bool(panel.isVisible() and panel.ignoresMouseEvents() and screen and
                int(screen.deviceDescription()["NSScreenNumber"])==screen_id and
                A.NSEqualRects(panel.frame(),C.R(*target.frame)))


class MDPTouchTrace(A.NSObject):
    @objc.python_method
    def configure(self,log,on_hide):
        self.log,self.on_hide = log,on_hide
        self.win = self.overlay = self.dialog = None
        self.observing = self.live = self.compact = False
        self.layout = self.target = None
        self.image = I.DEMO
        self.surface,self.pose = G.EXAMPLE,G.Pose()
        self.opacity,self.grid = 56,False
        self.guide = Guides.Guide()
        self.draft = self.studio = None
        self.picking = False
        self.history = []
        self.drag = self.last_action = None
        self.note = ""
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.live))

    @property
    def choosing(self):
        return self.dialog is not None

    @objc.python_method
    def build(self):
        if self.win:
            return
        self.win = V.panel(self)
        self.view,self.small,self.canvas,self.buttons,self.sliders = V.controls(self)
        self.studio,self.paper,self.guide_buttons = Studio.create(self,V.MDPTraceButton)
        self.win.setContentView_(self.view)
        self.overlay = V.overlay(self)
        self.refresh()

    @objc.python_method
    def caption(self):
        if not self.target:
            return "仅供预览  ·  未连接扩展屏"
        prefix = (f"数位板 {self.surface.level}×" if self.surface.level>1 else
                  "数位板" if self.surface.pen else "平板")
        w,h = (self.layout["pen_area"]["size"] if self.surface.pen else self.surface.size)
        return f"{prefix}  ·  {round(w)} × {round(h)}"

    @objc.python_method
    def instruction(self):
        if self.note:
            return self.note
        if self.picking:
            return "在小图中拖出画布，按 Esc 取消。"
        if self.guide.mode:
            return ("当前只显示"+Guides.NAMES[self.guide.mode]+"辅助线。点下方画法可恢复参考图。" if self.guide.alone else
                    "辅助线留在画布上，可单独移动底图。点下方画法继续调整。")
        if self.image is Street.STORE:
            return "点「辅助线… → 街角示范」，沿两面墙的屋檐和墙脚找消点。"
        if self.surface.pen:
            if self.surface.level>1:
                return "底图跟随画布导航。要恢复整张图，请在平板上选择「画布导航 → 整区」。"
            return "已对齐数位板书写区。笔落在主屏画布，底图只显示在平板。"
        if self.layout and self.layout.get("mirrored"):
            return "当前是镜像画面。切换到扩展桌面后才能显示底图。"
        return "拖移小图，滚动缩放，方向键微调。双击小图可居中适配。"

    @objc.python_method
    def refresh(self,*,paint=True):
        if not self.win:
            return
        b = self.buttons
        C.state(b["area"],active=self.picking,enabled=not self.surface.pen,
                caption=("取消圈定" if self.picking else
                         "整个平板" if self.surface!=(self.target or G.EXAMPLE) else "圈定画布"))
        for key,on in (("flip",self.pose.flip),("grid",self.grid),("rotate",False),("reset",False)):
            C.state(b[key],active=on,enabled=not self.guide.alone)
        C.state(b["demo"],active=self.image is I.DEMO)
        C.state(b["street"],active=self.image is Street.STORE)
        C.state(b["guides"],active=bool(self.guide.mode),enabled=not self.picking,
                caption=Guides.NAMES[self.guide.mode]+"…" if self.guide.mode else "辅助线…")
        C.state(b["undo"],enabled=bool(self.history))
        for key in ("live","compactLive"):
            title = "隐藏底图" if self.live else "显示底图"
            if self.guide.alone:
                title = "隐藏辅助线" if self.live else "显示辅助线"
            C.state(b[key],caption=title,enabled=self.target is not None and not self.picking)
            b[key].setToolTip_(title if self.target else "请先连接已识别的小米扩展屏")
        for key in ("area","undo"):
            b[key].setToolTip_(b[key].caption)
        for slider in self.sliders:
            slider.setEnabled_(slider.identifier()=="opacity" or not self.guide.alone)
            value = self.opacity if slider.identifier()=="opacity" else self.pose.zoom
            if slider.integerValue()!=value:
                slider.setIntegerValue_(value)
        self.view.setNeedsDisplay_(True)
        self.small.setNeedsDisplay_(True)
        self.canvas.setNeedsDisplay_(True)
        self.win.invalidateCursorRectsForView_(self.canvas)
        if self.draft:
            Studio.refresh(self)
        if self.live:
            if paint:
                self.overlay.contentView().setNeedsDisplay_(True)
            self.overlay.setAlphaValue_(self.opacity/100.)

    @objc.python_method
    def conceal(self):
        self.live = False
        if self.overlay:
            self.overlay.setAlphaValue_(0.)
            self.overlay.orderOut_(None)
            self.overlay.contentView().setNeedsDisplay_(True)

    @objc.python_method
    def set_layout(self,layout):
        if self.layout==layout:
            return
        target = G.target(layout)
        if (target and target.pen and self.surface.pen and G.same_canvas(self.layout,layout)
                and (not self.live or _at(self.overlay,target,layout["tablet"]))):
            # An unfinished drag uses a different transform. Undo belongs
            # to the artwork and must never reapply a stale pen viewport.
            if self.drag:
                self.pose = self.drag[2]
            self.drag = self.last_action = None
            self.note = ""
            self.surface = self.target = target
            self.layout = layout
            self.history = [(target,*item[1:]) for item in self.history]
            self.refresh()
            if self.live:
                self.overlay.displayIfNeeded()
            return
        previous = self.live
        self.conceal()
        if self.draft:
            self.leave_guides(False)
        self.layout = layout
        self.target = target
        self.surface = self.target or G.EXAMPLE
        self.pose,self.drag,self.picking = G.Pose(),None,False
        self.guide = Guides.Guide()
        self.history.clear()
        self.last_action = None
        self.note = "连接或书写区有变化，已隐藏底图。请在确认后重新显示。" if previous else ""
        self.refresh()

    @objc.python_method
    def show_layer(self):
        if not self.target or self.picking or self.choosing:
            return
        before = self.layout
        self.set_layout(SDK.dp_layout())
        if self.layout!=before:
            return
        # Never order an opaque reference until both AppKit and the bridge
        # agree on the destination. A new cable or pen session never reopens it.
        window = self.overlay
        self.conceal()
        try:
            window.setFrame_display_(C.R(*self.target.frame),False)
            window.orderFrontRegardless()
            if (not _at(window,self.target,before["tablet"]) or SDK.dp_layout()!=before):
                raise ValueError("定位失败")
            self.live = True
            self.note = ""
            window.contentView().setNeedsDisplay_(True)
            window.displayIfNeeded()
            self.refresh()
        except Exception:
            self.conceal()
            self.note = "未能确认底图位置。请等屏幕布局稳定后重试。"
            self.refresh()

    def windowDidMove_(self,notification):
        if self.live and notification.object()==self.overlay:
            self.tick()

    def windowDidResize_(self,notification):
        self.windowDidMove_(notification)

    def windowShouldClose_(self,window):
        if window==self.win:
            self.hide()
        return False

    def spaceChanged_(self,notice):
        self.hide()

    @objc.python_method
    def tick(self):
        if self.live and not self.win.isVisible():
            self.hide()
            return
        self.set_layout(SDK.dp_layout())
        if self.live and not _at(self.overlay,self.target,self.layout["tablet"]):
            self.conceal()
            self.note = "平板位置已变化，底图已隐藏。"
            self.refresh()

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
            self.refresh()
            main = next((s for s in (self.layout or {}).get("screens",())
                         if s["id"]==self.layout["primary"]),None)
            if main:
                w,h = self.win.frame().size
                self.win.setFrame_display_(C.panel_frame(main,w,h),False)
            else:
                self.win.center()
            self.win.orderFrontRegardless()
            if not self.win.isVisible():
                self.hide()
        except Exception:
            self.hide()
            raise

    @objc.python_method
    def hide(self):
        if self.dialog:
            self.dialog.cancel_(None)
            self.dialog = None
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        self.conceal()
        if self.win:
            self.win.orderOut_(None)
            if self.draft:
                self.leave_guides(False)
            self.resize(False)
        self.layout = self.target = self.drag = self.last_action = None
        self.surface,self.pose,self.image = G.EXAMPLE,G.Pose(),I.DEMO
        self.grid,self.picking,self.note = False,False,""
        self.guide = Guides.Guide()
        self.history.clear()
        self.refresh()
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        if not self.choosing:
            self.hide() if self.is_visible else self.show()

    @objc.python_method
    def suspend(self,reason):
        if self.is_visible or self.choosing:
            self.hide()

    @objc.python_method
    def close(self):
        self.hide()
        if self.win:
            for view in (self.view,self.canvas,self.small,self.studio,self.paper,self.overlay.contentView()):
                view.owner = None
            for button in self.guide_buttons.values():
                button.setTarget_(None)
            for window in (self.overlay,self.win):
                window.setDelegate_(None)
                window.close()
            self.overlay = self.win = None

    @objc.python_method
    def resize(self,small):
        if self.compact==small:
            return
        self.compact = small
        self.switch_view(self.small if small else self.view,V.SMALL if small else (V.W,V.H))

    @objc.python_method
    def switch_view(self,view,dimensions):
        frame = self.win.frame()
        self.win.setContentView_(view)
        w,h = dimensions
        size = self.win.frameRectForContentRect_(C.R(0,0,w,h)).size
        screen = self.win.screen()
        x,y = frame.origin.x,A.NSMaxY(frame)-size.height
        if screen:
            visible = screen.visibleFrame()
            x = max(A.NSMinX(visible),min(x,A.NSMaxX(visible)-size.width))
            y = max(A.NSMinY(visible),min(y,A.NSMaxY(visible)-size.height))
        self.win.setFrame_display_(C.R(x,y,*size),True)
        self.refresh()

    @objc.python_method
    def edit_guides(self):
        if self.draft or self.picking or self.compact:
            return
        self.cancel_pick()
        self.draft = Guides.Draft(self.guide)
        self.switch_view(self.studio,(Studio.W,Studio.H))
        self.win.makeFirstResponder_(self.paper)

    @objc.python_method
    def leave_guides(self,apply):
        draft,self.draft = self.draft,None
        if not draft:
            return
        if apply and self.guide!=draft.now:
            self.remember()
            self.guide = draft.now
        self.switch_view(self.view,(V.W,V.H))

    def guideAction_(self,sender):
        key = str(sender.identifier())
        if (self.draft and self.guide_buttons.get(key) is sender and sender.isEnabled()
                and not sender.isHidden() and self.win.contentView() is self.studio):
            if key=="apply" and self.live:
                self.tick()
                if not self.draft:
                    return
            Studio.choose(self,key)

    @objc.python_method
    def remember(self,group=None):
        now = time.monotonic()
        before = self.surface,self.pose,self.opacity,self.grid,self.guide
        if (not self.history or (before!=self.history[-1] and
                (not group or not self.last_action or group!=self.last_action[0]
                 or now-self.last_action[1]>.47))):
            self.history = self.history[-29:]+[before]
        self.last_action = (group,now) if group else None

    @objc.python_method
    def cancel_pick(self):
        if self.drag and not self.picking:
            self.pose = self.drag[2]
        self.picking,self.drag,self.note = False,None,""
        self.refresh()

    @objc.python_method
    def drag_image(self,phase,point,clicks=1):
        if self.draft or (self.guide.alone and not self.picking):
            return
        surface = self.surface
        if phase=="begin":
            base = self.target or G.EXAMPLE
            if not G.contains(base.area,(*point,0,0)):
                return
            if clicks>=2 and not self.picking:
                self.performAction_(self.buttons["reset"])
                return
            self.note = ""
            self.drag = point,point,self.pose
        if self.drag is None:
            return
        start,_,pose = self.drag
        self.drag = start,point,pose
        if self.picking:
            if phase=="end":
                try:
                    chosen = (self.target or G.EXAMPLE).selection(start,point)
                    self.remember()
                    self.surface,self.pose = chosen,G.Pose(angle=pose.angle,flip=pose.flip)
                    self.picking = False
                except ValueError as exc:
                    self.note = str(exc)
        else:
            p,q = surface.unproject(start),surface.unproject(point)
            self.pose = pose.move((q[0]-p[0],q[1]-p[1]),self.image.size,surface.size)
            if phase=="end" and self.pose!=pose:
                final,self.pose = self.pose,pose
                self.remember()
                self.pose = final
        if phase=="end":
            self.drag = None
        self.refresh()

    @objc.python_method
    def nudge(self,delta):
        if self.draft or self.guide.alone or self.drag or self.picking:
            return
        self.remember("nudge")
        # Visually right always moves right, even for manually rotated pen axes.
        a,b = self.surface.unproject((0,0)),self.surface.unproject(delta)
        self.pose = self.pose.move((b[0]-a[0],b[1]-a[1]),self.image.size,self.surface.size)
        self.refresh()

    @objc.python_method
    def wheel(self,point,amount,precise):
        if (self.draft or self.guide.alone or not amount or self.picking or self.drag or
                not G.contains(self.surface.area,(*point,0,0))):
            return
        delta = min(40,max(-40,amount*(.45 if precise else 5)))
        candidate = self.pose.scale(self.pose.zoom+delta,self.image.size,
                                    self.surface.size,self.surface.unproject(point))
        if candidate!=self.pose:
            self.remember("zoom")
            self.pose = candidate
            self.refresh()

    def adjust_(self,sender):
        if self.draft or self.drag or not sender.isEnabled():
            return
        opacity = sender.identifier()=="opacity"
        self.note = ""
        self.remember("opacity" if opacity else "zoom")
        if opacity:
            self.opacity = max(10,min(90,sender.integerValue()))
        else:
            self.pose = self.pose.scale(sender.integerValue(),self.image.size,self.surface.size)
        self.refresh(paint=not opacity)

    @objc.python_method
    def replace_image(self,image):
        self.conceal()
        self.guide = Guides.Guide()
        self.image,self.pose = image,G.Pose()
        self.drag,self.picking,self.note = None,False,""
        self.history.clear()
        self.refresh()

    @objc.python_method
    def choose(self):
        panel = A.NSOpenPanel.openPanel()
        panel.setTitle_("选择透写底图")
        panel.setMessage_("单张 PNG 或 JPEG，最大 32 MB。关闭透写台即清除底图。")
        panel.setPrompt_("用作底图")
        panel.setAllowedFileTypes_(["png","jpg","jpeg"])
        panel.setAllowsMultipleSelection_(False)
        panel.setCanChooseDirectories_(False)
        panel.setCanChooseFiles_(True)
        panel.setResolvesAliases_(False)
        self.dialog = panel
        try:
            if panel.runModal()!=A.NSModalResponseOK or self.dialog is not panel:
                return
            url = panel.URL()
            if not url or not url.isFileURL():
                raise ValueError("请选择一张本地图片。")
            image = I.read(str(url.path()))
            if self.dialog is panel:
                self.replace_image(image)
        except ValueError as exc:
            C.alert("未能载入底图",str(exc))
        except Exception:
            C.alert("未能载入底图","请检查图片格式和读取权限。")
        finally:
            self.dialog = None

    def performAction_(self,sender):
        if self.draft or self.choosing or not sender.isEnabled():
            return
        key = str(sender.identifier())
        self.note = ""
        if key in ("live","compactLive"):
            if self.live:
                self.conceal()
            else:
                self.show_layer()
        elif key in ("small","expand"):
            self.cancel_pick()
            self.resize(key=="small")
        elif key=="open":
            self.choose()
        elif key=="demo":
            self.replace_image(I.DEMO)
        elif key=="street":
            self.replace_image(Street.STORE)
        elif key=="guides":
            self.edit_guides()
        elif key=="area":
            if self.surface!=(self.target or G.EXAMPLE):
                self.remember()
                self.surface = self.target or G.EXAMPLE
                self.pose = G.Pose(angle=self.pose.angle,flip=self.pose.flip)
            else:
                self.picking = not self.picking
            self.drag = None
        else:
            self.picking = False
            self.drag = self.last_action = None
            if key=="undo":
                if self.history:
                    self.surface,self.pose,self.opacity,self.grid,self.guide = self.history.pop()
            else:
                self.remember()
                if key=="reset":
                    self.pose = G.Pose(angle=self.pose.angle,flip=self.pose.flip)
                elif key=="rotate":
                    self.pose = self.pose.rotate(self.image.size,self.surface.size)
                elif key=="flip":
                    self.pose = replace(self.pose,flip=not self.pose.flip)
                elif key=="grid":
                    self.grid = not self.grid
        self.refresh()


def create(on_hide=None,log=None):
    if not hasattr(SDK,"dp_layout"):
        raise RuntimeError("请先打开配套的 Mipad DP Touch 预览版。")
    return MDPTouchTrace.alloc().init().configure(log,on_hide)
