"""TouchPort · user-initiated DP-in window placement with guarded Undo."""
from collections import deque
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import layout as L
from . import window as W


VERSION = "0.1.0"
WIDTH, HEIGHT = 390, 288
ACCENT = 0x2768DE
LABELS = ("原尺寸", "铺满", "左半屏", "右半屏")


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
            rect = {"keep": (9, 6, 23, 15), "fit": (3, 3, 35, 21), "left": (3, 3, 16, 21),
                    "right": (22, 3, 16, 21)}[str(self.identifier())]
            a, b, c, d = rect
            C.box(C.R(x+a, y+b, c, d), 2, color)
            C.text(self.caption, C.R(2, 8, w-4, 20), 12, align="center", color=label)
        elif self.style == "picker":
            w, h = self.bounds().size
            C.box(C.R(1, 1, w-2, h-2), 10, C.rgb(0x888E97, .16 if self.isHighlighted() else .09))
            fg = A.NSColor.secondaryLabelColor()
            C.symbol("macwindow", C.R(9, 4, 26, h-8), 15, fg)
            C.text(self.caption, C.R(43, 0, w-76, h), 13, bold=True)
            C.symbol("chevron.down", C.R(w-30, 4, 20, h-8), 10, fg)
        else:
            C.draw_button(self)


class MDPTouchPortView(A.NSView):
    def drawRect_(self, dirty):
        C.rgb(0x242529 if C.dark() else 0xFAFAFC).setFill()
        A.NSRectFill(self.bounds())
        dim = A.NSColor.secondaryLabelColor()
        C.text("应用窗口", C.R(18, 255, 120, 22), 11.5, color=dim)
        C.text("移到", C.R(19, 153, 59, 36), 12.5, color=dim)
        C.box(C.R(18, 57, WIDTH-36, 1), 0, C.rgb(0x898F98, .21))
        C.text(getattr(self, "message", ""), C.R(19, 11, WIDTH-121, 34), 11.5, color=dim)


class MDPTouchPort(A.NSObject):
    @objc.python_method
    def configure(self, log, on_hide):
        self.log, self.on_hide = log, on_hide
        self.win = self.task = self.timer = self.selected = self.displayed = None
        self.target = "tablet"
        self.snapshot = None
        self.offerings = []
        self.history = deque(maxlen=10)
        self.message = ""
        return self

    @property
    def is_visible(self):
        return bool(self.win and self.win.isVisible())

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
        add("pick", "选择应用", (17, 205, WIDTH-34, 45), "picker")
        add("tablet", "平板", (72, 150, 145, 40))
        add("mac", "Mac", (224, 150, 149, 40))
        for i, mode in enumerate(L.MODES):
            add(mode, LABELS[i], (17+91*i, 71, 83, 73), "layout")
        add("undo", "撤回", (293, 10, 80, 36))
        self.refresh(None, None)

    @objc.python_method
    def refresh(self, layout, current):
        self.snapshot = layout
        self.displayed = self.selected or current
        busy = self.task is not None
        caption = "选择应用，或切换到目标窗口"
        if self.displayed:
            caption = ("已选  ·  " if self.selected else "当前  ·  ") + self.displayed.name
        C.state(self.controls["pick"], caption=caption, enabled=not busy)
        ready = False
        other = None
        try:
            L.panel(layout)
            other = L.mac(layout)
            ready = True
            info = "请选择要移动的应用。" if not self.displayed else "点选布局即可投送当前窗口。"
        except L.Refused as e:
            info = str(e)
        if not other:
            self.target = "tablet"
        C.state(self.controls["tablet"], active=self.target == "tablet", enabled=not busy)
        C.state(self.controls["mac"], active=self.target == "mac", enabled=bool(other and not busy),
                caption="Mac" if not other or other["builtin"] else other["name"])
        for mode in L.MODES:
            C.state(self.controls[mode], enabled=bool(not busy and ready and self.displayed))
        C.state(self.controls["undo"], enabled=bool(not busy and self.history and ready))
        self.controls["undo"].setToolTip_(
            "撤回 " + self.history[-1].window.app.name + " 的投送" if self.history else "尚无移动记录")
        self.view.message = self.message or info
        self.view.setToolTip_(self.view.message)
        self.view.setNeedsDisplay_(True)

    @objc.python_method
    def tick(self):
        if self.task:
            return
        layout, current = SDK.dp_layout(), W.front()
        if self.selected and not self.selected.live():
            self.selected = None
            self.message = "所选应用已退出。"
        if layout != self.snapshot:
            self.history.clear()
            self.message = ""
        if self.snapshot != layout or self.displayed != (self.selected or current):
            self.refresh(layout, current)

    @objc.python_method
    def show(self):
        self.build()
        layout = SDK.dp_layout()
        if self.snapshot != layout:
            self.history.clear()
        self.message = ""
        self.refresh(layout, W.front())
        if not getattr(self, "_placed", False):
            self.win.center()
            self._placed = True
        self.win.orderFrontRegardless()

    @objc.python_method
    def hide(self):
        self.stop_timer()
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
        self.history.clear()
        self.selected = self.displayed = None
        self.offerings = []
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
        self.offerings = [None, *W.choices()]
        for idx, item in enumerate(self.offerings):
            label = "跟随当前应用" if item is None else item.name
            mi = menu.addItemWithTitle_action_keyEquivalent_(label, "choose:", "")
            mi.setTarget_(self)
            mi.setTag_(idx)
            mi.setState_(int(item == self.selected))
            if not idx:
                menu.addItem_(A.NSMenuItem.separatorItem())
        menu.popUpMenuPositioningItem_atLocation_inView_(None, C.P(0, 0), sender)
        self.offerings = []

    def choose_(self, sender):
        if self.task or not 0 <= sender.tag() < len(self.offerings):
            return
        self.selected = self.offerings[sender.tag()]
        self.message = ""
        self.refresh(SDK.dp_layout(), W.front())

    def performAction_(self, sender):
        if self.task:
            return
        key = str(sender.identifier())
        if key == "pick":
            self.pick(sender)
            return
        layout, current = SDK.dp_layout(), W.front()
        self.message = ""
        try:
            if layout != self.snapshot:
                self.history.clear()
                raise L.Refused("屏幕布局刚刚变化，请重新选择。")
            if key in ("tablet", "mac"):
                self.target = key
            elif key == "undo" and self.history:
                try:
                    self.task = L.Move.restore(self.history[-1], layout)
                except L.Refused:
                    self.history.pop()
                    raise
            elif key in L.MODES:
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
        self.refresh(layout, current)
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
