"""TouchPort · user-initiated DP-in window placement with guarded Undo."""
from collections import deque
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import layout as L
from . import window as W
from . import workspace as Space
from . import workspace_view as WV
from . import studio_view as Studio
from .library import Library


VERSION = "0.3.2"
WIDTH, HEIGHT = 430, 306
ACCENT = 0x2768DE
LABELS = ("原尺寸", "铺满", "左半屏", "右半屏", "上半屏", "下半屏")
PAIRS = ("左右对半", "上下对半", "主次分屏", "各用一屏")


class MDPTouchPortButton(A.NSButton):
    def isFlipped(self):
        return False

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, dirty):
        if self.style == "layout":
            w, h = self.bounds().size
            color = C.rgb(ACCENT if not C.dark() else 0x83B8FF)
            label = A.NSColor.labelColor()
            if not self.isEnabled():
                color = label = A.NSColor.disabledControlTextColor()
            C.box(C.R(1, 1, w-2, h-2), 11, color.colorWithAlphaComponent_(.15 if self.isHighlighted() else .07))
            x, y = round((w-41)/2), h-40
            C.box(C.R(x, y, 41, 27), 4, color.colorWithAlphaComponent_(.05),
                  color.colorWithAlphaComponent_(.7))
            rects = {"keep": [(9,6,23,15)], "fit": [(3,3,35,21)], "left": [(3,3,16,21)],
                     "right": [(22,3,16,21)], "top": [(3,15,35,9)], "bottom": [(3,3,35,9)],
                     "columns": [(3,3,16,21),(22,3,16,21)],
                     "rows": [(3,15,35,9),(3,3,35,9)],
                     "lead": ([(3,11,35,13),(3,3,35,6)] if self.vertical else
                              [(3,3,22,21),(28,3,10,21)]),
                     "screens": [(4,10,22,14),(19,3,18,12)]}
            for i,(a,b,c,d) in enumerate(rects[str(self.identifier())]):
                C.box(C.R(x+a,y+b,c,d),2,color if not i else color.colorWithAlphaComponent_(.50))
            C.text(self.caption, C.R(2, 8, w-4, 20), 12, align="center", color=label)
        elif self.style == "picker":
            w, h = self.bounds().size
            C.box(C.R(1, 1, w-2, h-2), 10, C.rgb(0x888E97, .16 if self.isHighlighted() else .09))
            fg = A.NSColor.secondaryLabelColor()
            icon = "rectangle.split.2x1" if str(self.identifier())=="plans" else "macwindow"
            C.symbol(icon, C.R(9, 4, 26, h-8), 15, fg)
            C.text(self.caption, C.R(43, 0, w-76, h), 13, bold=True)
            C.symbol("chevron.down", C.R(w-30, 4, 20, h-8), 10, fg)
        elif self.style == "member":
            WV.draw_row(self)
        else:
            C.draw_button(self)


class MDPTouchPortView(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    @objc.python_method
    def point(self,phase,event):
        owner = self.window().delegate()
        if not getattr(self,"desk",None) or not owner or owner.task:
            return
        location = self.convertPoint_fromView_(event.locationInWindow(),None)
        if self.desk.pointer(phase,location):
            owner.message = ""
            owner.refresh(owner.snapshot,None)
        self.setNeedsDisplay_(True)

    def mouseDown_(self,event):
        self.point("down",event)

    def mouseDragged_(self,event):
        self.point("move",event)

    def mouseUp_(self,event):
        self.point("up",event)

    def drawRect_(self, dirty):
        C.rgb(0x242529 if C.dark() else 0xFAFAFC).setFill()
        A.NSRectFill(self.bounds())
        dim = A.NSColor.secondaryLabelColor()
        if getattr(self,"desk",None):
            self.desk.draw()
            C.text(self.message,C.R(19,51,WIDTH-38,35),11.5,color=dim)
            return
        C.text("移到", C.R(19, 153, 59, 36), 12.5, color=dim)
        C.box(C.R(18, 57, WIDTH-36, 1), 0, C.rgb(0x898F98, .21))
        C.text(getattr(self, "message", ""), C.R(19, 11, WIDTH-121, 34), 11.5, color=dim)


class MDPTouchPort(A.NSObject):
    @objc.python_method
    def configure(self, log, on_hide):
        self.log, self.on_hide = log, on_hide
        self.win = self.task = self.timer = self.selected = self.displayed = None
        self.paired = self.picking_second = False
        self.workspace = False
        self.desk = WV.Desk()
        self.editor = None
        self.second = None
        self.target = "tablet"
        self.snapshot = None
        self.offerings = []
        self.history = deque(maxlen=10)
        self.message = ""
        return self

    @property
    def is_visible(self):
        return bool(self.win and self.win.isVisible())

    @property
    def unsaved(self):
        return bool(self.desk.dirty or self.editor and self.editor.model.dirty)

    @objc.python_method
    def build(self):
        if self.win is not None:
            return
        style = (A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable |
                 A.NSWindowStyleMaskNonactivatingPanel)
        win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            C.R(0, 0, WIDTH, HEIGHT), style, A.NSBackingStoreBuffered, False)
        win.setTitle_("窗口投送  ·  TouchPort")
        win.setReleasedWhenClosed_(False)
        win.setFloatingPanel_(True)
        win.setHidesOnDeactivate_(False)
        win.setBecomesKeyOnlyIfNeeded_(True)
        win.setDelegate_(self)
        self.win = win
        self.view = view = MDPTouchPortView.alloc().initWithFrame_(C.R(0, 0, WIDTH, HEIGHT))
        win.setContentView_(view)
        self.controls = {}
        def add(key, label, box, style="plain"):
            self.controls[key] = C.button(MDPTouchPortButton, view, self, box, key,
                                          label, style=style, accent=ACCENT)
        for i,(key,label) in enumerate((("single","单窗口"),("pair","双窗口"),("workspace","工作区"))):
            add(key,label,(17+i*134,258,128,36))
        add("pick", "选择应用", (17, 205, WIDTH-34, 45), "picker")
        add("pick2","选择第二个应用",(17,205,WIDTH-85,45),"picker")
        add("swap","交换",(369,205,44,97))
        self.controls["swap"].symbol = "arrow.up.arrow.down"
        self.controls["swap"].setToolTip_("交换两个窗口的顺序")
        add("tablet", "平板", (72, 150, 166, 40))
        add("mac", "Mac", (244, 150, 169, 40))
        for i, mode in enumerate(L.MODES):
            add(mode, LABELS[i], (17+67*i, 71, 61, 73), "layout")
        for i, mode in enumerate(L.PAIRS):
            add(mode, PAIRS[i], (17+101*i, 71, 93, 73), "layout")
        for mode in L.MODES + L.PAIRS:
            self.controls[mode].vertical = False
        self.controls["lead"].setToolTip_("第一个窗口占约三分之二，竖屏自动上下排列")
        self.controls["screens"].setToolTip_("第一个窗口铺满所选屏幕，第二个铺满另一块")
        add("undo", "撤回", (333, 10, 80, 36))
        self.desk.build(add,self.controls)
        self.refresh(None, None)

    @objc.python_method
    def switch(self, paired, workspace=False):
        if (paired,workspace)==(self.paired,self.workspace):
            return
        if workspace:
            picks = (self.displayed,self.second) if self.paired else (self.displayed,)
            self.desk.options = tuple(a for a in picks if a)
        self.paired,self.workspace = paired,workspace
        frame = self.win.frame()
        height = WV.HEIGHT if workspace else HEIGHT+52*paired
        dy = height - self.view.bounds().size.height
        rect = C.R(frame.origin.x,frame.origin.y-dy,frame.size.width,frame.size.height+dy)
        self.win.setFrame_display_(self.win.constrainFrameRect_toScreen_(rect,self.win.screen()),False)
        for i,key in enumerate(("single","pair","workspace")):
            self.controls[key].setFrame_(C.R(17+134*i,height-48,128,36))
        self.controls["undo"].setFrame_(C.R(17 if workspace else 333,11,80,36))
        self.controls["pick"].setFrame_(C.R(17,205+52*paired,WIDTH-34-51*paired,45))
        if paired and not self.selected:
            self.selected = self.displayed
        if workspace:
            self.desk.open()

    @objc.python_method
    def refresh(self, layout, current):
        self.snapshot = layout
        self.displayed = self.selected if self.paired else self.selected or current
        busy = self.task is not None
        caption = "选择应用，或切换到目标窗口"
        if self.displayed:
            caption = ("主窗口  ·  " if self.paired else "已选  ·  " if self.selected else
                       "当前  ·  ") + self.displayed.name
        for key in ("swap","pick2"):
            self.controls[key].setHidden_(not self.paired)
        C.state(self.controls["pick2"],caption="搭配  ·  "+self.second.name if self.second
                else "选择第二个应用",enabled=not busy)
        different = bool(self.displayed and self.second and self.displayed.pid != self.second.pid)
        C.state(self.controls["swap"],enabled=different and not busy)
        C.state(self.controls["single"],active=not self.paired and not self.workspace,enabled=not busy)
        C.state(self.controls["pair"],active=self.paired,enabled=not busy)
        C.state(self.controls["workspace"],active=self.workspace,enabled=not busy)
        for key in self.desk.keys:
            self.controls[key].setHidden_(not self.workspace)
        for key in ("pick","tablet","mac"):
            self.controls[key].setHidden_(self.workspace)
        C.state(self.controls["pick"], caption=caption, enabled=not busy)
        ready = False
        other = None
        try:
            L.panel(layout)
            other = L.mac(layout)
            ready = True
            info = "请选择要移动的应用。" if not self.displayed else "点选布局即可投送当前窗口。"
            if self.paired:
                info = "可将两个窗口一起投送、一起撤回。" if different else "请选择两个不同的应用。"
        except L.Refused as e:
            info = str(e)
        if not other:
            self.target = "tablet"
        C.state(self.controls["tablet"], active=self.target == "tablet", enabled=not busy)
        C.state(self.controls["mac"], active=self.target == "mac", enabled=bool(other and not busy),
                caption="Mac" if not other or other["builtin"] else other["name"])
        for mode in L.MODES:
            self.controls[mode].setHidden_(self.paired or self.workspace)
            C.state(self.controls[mode], enabled=bool(not busy and ready and self.displayed))
        for mode in L.PAIRS:
            b = self.controls[mode]
            b.setHidden_(not self.paired)
            available = ready and different
            if ready:
                work = L.destination(layout,self.target)["work"]
                b.vertical = work[3] > work[2]
                try:
                    L.pair_placement(layout,self.target,mode)
                except L.Refused:
                    available = False
            C.state(b,enabled=available and not busy)
            b.setNeedsDisplay_(True)
        tip = "尚无移动记录"
        if self.history:
            record = self.history[-1]
            tip = ("撤回上次" + record.title if isinstance(record,L.GroupRecord)
                   else "撤回 " + record.window.app.name + " 的投送")
            records = record.records if isinstance(record,L.GroupRecord) else (record,)
            if any(item.before_minimized for item in records):
                tip += "，并将原先最小化的窗口重新最小化"
        C.state(self.controls["undo"], enabled=bool(not busy and self.history and ready))
        self.controls["undo"].setToolTip_(tip)
        self.view.desk = self.desk if self.workspace else None
        if self.workspace:
            info = self.desk.refresh(layout,self.controls,busy)
        self.view.message = self.message or info
        self.view.setToolTip_(self.view.message)
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def tick(self):
        if self.task:
            return
        layout = SDK.dp_layout()
        if self.editor:
            self.editor.update(layout)
            return
        if self.workspace:
            if self.snapshot != layout:
                self.history.clear()
                self.desk.gather = False
                self.message = ""
                self.refresh(layout,None)
            return
        current = W.front()
        changed = False
        if self.selected and not self.selected.live():
            self.selected = None
            changed = True
            self.message = "所选应用已退出。"
        if self.second and not self.second.live():
            self.second = None
            changed = True
            self.message = "所选应用已退出。"
        if layout != self.snapshot:
            self.history.clear()
            self.message = ""
        active = self.selected if self.paired else self.selected or current
        if changed or self.snapshot != layout or self.displayed != active:
            self.refresh(layout, current)

    @objc.python_method
    def show(self):
        self.build()
        layout = SDK.dp_layout()
        if self.snapshot != layout:
            self.history.clear()
            self.desk.gather = False
        self.message = ""
        if self.editor:
            self.editor.update(layout)
        else:
            self.refresh(layout, None if self.workspace else W.front())
        if not getattr(self, "_placed", False):
            self.win.center()
            self._placed = True
        self.win.orderFrontRegardless()

    @objc.python_method
    def hide(self):
        self.stop_timer()
        if self.editor:
            self.editor.model.cancel()
        if self.win:
            self.win.orderOut_(None)
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def close(self):
        self.stop_timer()
        if self.editor:
            self.editor.detach()
        self.history.clear()
        self.selected = self.displayed = self.second = None
        self.offerings = []
        self.workspace = self.paired = False
        self.desk = WV.Desk()
        if self.win:
            self.win.setDelegate_(None)
            self.win.close()
            self.win = None

    def windowWillClose_(self, notice):
        self.hide()

    @objc.python_method
    def suspend(self, reason):
        self.history.clear()
        self.snapshot = None
        self.desk.gather = False
        self.desk.options = ()
        self._placed = False
        if self.is_visible or self.task:
            self.hide()

    @objc.python_method
    def stop_timer(self):
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        self.task = None

    @objc.python_method
    def pick(self, sender):
        menu = A.NSMenu.alloc().initWithTitle_("选择应用")
        self.picking_second = str(sender.identifier()) == "pick2"
        selected = self.second if self.picking_second else self.selected
        opposite = self.displayed if self.picking_second else self.second
        self.offerings = [None, *W.choices()]
        menu.setAutoenablesItems_(False)
        for idx, item in enumerate(self.offerings):
            label = ("清除选择" if self.paired else "跟随当前应用") if item is None else item.name
            mi = menu.addItemWithTitle_action_keyEquivalent_(label, "choose:", "")
            mi.setTarget_(self)
            mi.setTag_(idx)
            mi.setState_(int(item == selected))
            mi.setEnabled_(not (self.paired and item and item==opposite))
            if not idx:
                menu.addItem_(A.NSMenuItem.separatorItem())
        menu.popUpMenuPositioningItem_atLocation_inView_(None, C.P(0, 0), sender)
        self.offerings = []

    def choose_(self, sender):
        if self.task or not 0 <= sender.tag() < len(self.offerings):
            return
        if self.picking_second:
            self.second = self.offerings[sender.tag()]
        else:
            self.selected = self.offerings[sender.tag()]
        self.message = ""
        self.refresh(SDK.dp_layout(), W.front())

    def chooseWorkspace_(self,sender):
        self.desk.choice = sender.tag()

    def design_(self,sender):
        if self.editor and not self.task:
            self.editor.action(sender)

    def performAction_(self, sender):
        if self.task or self.editor or sender.isHidden() or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if key=="design" and self.workspace and sender==self.controls["design"]:
            try:
                self.editor = Studio.Editor(self,MDPTouchPortButton,SDK.dp_layout())
                self.editor.show()
            except Exception as exc:
                if self.editor:
                    self.editor.detach()
                self.message = str(exc) if isinstance(exc,L.Refused) else "无法打开分屏设计。"
                self.refresh(self.snapshot,None)
            return
        if key in ("pick","pick2"):
            self.pick(sender)
            return
        layout, current = SDK.dp_layout(), W.front()
        self.message = ""
        try:
            if layout != self.snapshot:
                self.history.clear()
                raise L.Refused("屏幕布局刚刚变化，请重新选择。")
            if key in ("single","pair","workspace"):
                self.switch(key=="pair",key=="workspace")
            elif key=="swap" and self.paired and self.second and self.displayed:
                self.selected,self.second = self.second,self.displayed
            elif key in ("tablet", "mac"):
                self.target = key
            elif key == "undo" and self.history:
                try:
                    entry = self.history[-1]
                    if isinstance(entry,L.GroupRecord):
                        self.task = L.Group.restore(entry,layout,keep_changes=True)
                    else:
                        self.task = L.Move.restore(entry,layout)
                except L.Refused:
                    self.history.pop()
                    raise
            elif self.workspace:
                self.message = self.desk.action(self,key,sender,layout)
            elif key in L.PAIRS and self.paired:
                if not self.second or not self.displayed or self.displayed != self.selected:
                    raise L.Refused("请重新核对两个应用。")
                if self.displayed.pid == self.second.pid:
                    raise L.Refused("请选择两个不同的应用。")
                self.task = L.Pair.begin(W.Window(self.displayed),W.Window(self.second),
                                         layout,self.target,key)
            elif key in L.MODES and not self.paired:
                L.destination(layout, self.target)
                if not self.displayed or self.displayed != (self.selected or current):
                    raise L.Refused("应用刚刚切换，请核对后再点一次。")
                self.task = L.Move.begin(W.Window(self.displayed), layout, self.target, key)
        except L.Refused as e:
            self.message = str(e)
        except Exception:
            self.message = "无法读取窗口，请检查辅助功能权限。"
        if self.task:
            self.message = "正在核对窗口位置…"
            self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                .065, self, "advance:", None, True)
        # A modal menu or a naming prompt can outlive the display snapshot.
        verified = SDK.dp_layout()
        if verified != layout:
            self.history.clear()
            self.stop_timer()
            self.desk.gather = False
            self.message = "屏幕布局已改变，请核对预览。"
        self.refresh(verified, current)
        if self.task:
            self.advance_(self.timer)

    def advance_(self, timer):
        if self.task is None or timer != self.timer:
            return
        layout = SDK.dp_layout()
        self.task.step(layout, time.monotonic())
        if not self.task.done:
            return
        self.message = self.task.message
        if self.task.ok:
            if self.task.undo:
                self.history.pop()
            else:
                self.history.append(self.task.record)
        if layout != self.snapshot:
            self.history.clear()
        self.stop_timer()
        self.refresh(layout, W.front())


def create(on_hide=None, log=None):
    if not hasattr(SDK, "dp_layout"):
        raise RuntimeError("请先打开配套的 Mipad DP Touch 预览版。")
    return MDPTouchPort.alloc().init().configure(log, on_hide)
