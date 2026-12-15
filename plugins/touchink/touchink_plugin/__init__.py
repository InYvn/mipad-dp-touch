"""TouchInk · local drawing over a verified DP-in screen. No desktop capture."""
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import _ink as I
from . import _paint as Paint
from . import _toolbar as T
from . import views as V

VERSION = "0.2.0"


def drawing_screen(layout):
    if layout is not None:
        return next((s for s in layout["screens"] if s["id"] == layout["drawing"]), None)
    return None


class MDPTouchInk(A.NSObject):
    @objc.python_method
    def configure(self, log, on_hide):
        self.log, self.on_hide = log, on_hide
        self.board = I.Board()
        self.renderer = Paint.Renderer()
        self.win = self.overlay = self.timer = None
        self.layout = self.saved_layout = None
        self.saved_strokes = ()
        self.passing = self.top = self.exporting = self.observing = False
        self.size = (900,600)
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.overlay.isVisible()))

    @property
    def unsaved(self):
        return bool(self.exporting or self.board.strokes and self.board.strokes != self.saved_strokes)

    @objc.python_method
    def build(self):
        if self.win is not None:
            return
        self.win = V.panel("屏幕批注  ·  TouchInk", toolbar=True)
        self.strip = V.MDPTouchInkStrip.alloc().initWithFrame_(C.R(0,0,780,73))
        self.win.setContentView_(self.strip)
        self.overlay = V.panel("批注图层")
        self.layer = V.MDPTouchInkLayer.alloc().initWithFrame_(C.R(0,0,*self.size))
        self.layer.owner = self
        self.overlay.setContentView_(self.layer)
        self.bar = T.Toolbar(V.MDPTouchInkButton, self.strip, self, V.KEYS)
        self.bar.buttons["close"].setToolTip_("收起批注，本次运行期间保留笔迹")
        self.bar.buttons["save"].setToolTip_("仅导出透明 PNG 笔迹")
        self.place(dict(visible=(0,0,*self.size)), resize=True)
        self.refresh()

    @objc.python_method
    def place(self, screen, *, resize=False):
        x,y,w,h = screen["visible"]
        (width,height), frames = T.grid(V.KEYS, w-16)
        if h < height + 120:
            raise ValueError("屏幕可用高度过小，请更换显示档位。")
        if resize:
            self.overlay.setFrame_display_(C.R(x,y,w,h), False)
            self.size = (w,h)
        rect = C.panel_frame(screen, width, height, edge="top" if self.top else "bottom", padding=14)
        self.win.setFrame_display_(rect, False)
        self.bar.place(frames)
        self.strip.setNeedsDisplay_(True)

    @objc.python_method
    def refresh(self):
        self.bar.update(self.board, passing=self.passing, top=self.top)
        self.bar.buttons["save"].setToolTip_("只导出选中的透明笔迹" if self.bar.selection.active
                                            else "仅导出透明 PNG 笔迹")
        self.layer.setNeedsDisplay_(True)

    @objc.python_method
    def show(self):
        if self.exporting:
            return
        self.build()
        layout = SDK.dp_layout()
        screen = drawing_screen(layout)
        if not screen:
            if self.board.strokes:
                choice = C.alert("平板尚未就绪", "仍保有上次的批注，可单独保存笔迹。",
                                 ("导出透明 PNG…","保存可编辑笔迹…","稍后"))
                if choice in (0,1):
                    self.export(draft=choice==1)
            else:
                C.alert("请先连接平板", "请开启桥接，确认已识别平板并完成屏幕布局切换。")
            return
        if layout["mirrored"]:
            if C.alert("在镜像桌面上批注？", "主屏和平板会同时显示工具栏和笔迹。点「穿透」可继续操作桌面。",
                       ("在镜像画面批注","取消")) != 0:
                return
        if (self.board.strokes or self.board.past or self.board.future) and self.saved_layout != layout:
            choice = C.alert("画面布局已变化", "上次的笔迹只在本次运行期间保留。开始新批注会清除上次的内容。",
                             ("先导出…", "开始新批注", "取消"))
            if choice == 0:
                self.export()
                return
            if choice != 1:
                return
        if SDK.dp_layout() != layout:
            return
        self.place(screen, resize=True)
        if self.saved_layout != layout:
            self.board = I.Board()
            self.saved_strokes = ()
            self.renderer = Paint.Renderer()
        self.layout = self.saved_layout = layout
        self.passing = False
        self.refresh()
        try:
            self.overlay.setIgnoresMouseEvents_(False)
            self.overlay.orderFrontRegardless()
            self.win.orderFrontRegardless()
            if not self._located():
                raise RuntimeError("未能在平板上定位工具栏，已收起批注。")
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            center.addObserver_selector_name_object_(
                self, "spaceChanged:", A.NSWorkspaceActiveSpaceDidChangeNotification, None)
            self.observing = True
        except Exception:
            self.hide()
            raise

    @objc.python_method
    def _located(self):
        screen = drawing_screen(self.layout)
        return bool(self.win.isVisible() and self.overlay.isVisible() and screen and
                    A.NSEqualRects(self.overlay.frame(), C.R(*screen["visible"])) and
                    A.NSContainsRect(self.overlay.frame(), self.win.frame()))

    def spaceChanged_(self, notice):
        self.hide()

    @objc.python_method
    def tick(self):
        if self.layout and (self.layout != SDK.dp_layout() or
                            (not self.exporting and not self._located())):
            self.hide()

    @objc.python_method
    def stop_draw(self):
        self.board.cancel()
        if self.win:
            self.bar.selection.abort()
        if self.timer:
            self.timer.invalidate()
            self.timer = None

    @objc.python_method
    def hide(self):
        self.layout = None
        if self.win:
            self.bar.selection.close()
        if self.overlay:
            self.overlay.setIgnoresMouseEvents_(True)
            self.overlay.orderOut_(None)
        if self.win:
            self.win.orderOut_(None)
        self.stop_draw()
        if self.observing:
            A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
            self.observing = False
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def close(self):
        self.hide()
        if self.win:
            self.layer.owner = None
            self.overlay.close()
            self.win.close()
            self.overlay = self.win = None
        self.board = I.Board()
        self.saved_strokes = ()
        self.renderer = Paint.Renderer()

    @objc.python_method
    def suspend(self, reason):
        if self.layout:
            self.hide()

    @objc.python_method
    def input(self, kind, event):
        if not self.layout or self.passing or self.exporting:
            return
        if kind=="pressure":
            if self.board.stationary(SDK.pen_pressure(event)):
                self.layer.setNeedsDisplay_(True)
            return
        point = tuple(self.layer.convertPoint_fromView_(event.locationInWindow(), None))
        now = time.monotonic()
        if kind == "begin":
            if self.layout != SDK.dp_layout():
                self.hide()
                return
            self.stop_draw()
        if self.bar.selection.active:
            if kind=="end" and self.layout!=SDK.dp_layout():
                self.hide()
                return
            self.bar.selection.pointer(kind,point,self.size)
            if kind=="end":
                self.refresh()
            else:
                self.layer.setNeedsDisplay_(True)
            return
        if kind=="begin":
            self.board.begin(self.bar.pen, self.size, point, SDK.pen_pressure(event), now)
        elif kind == "move":
            self.board.move(point, SDK.pen_pressure(event), now)
        elif kind == "end":
            if self.board.tool in I.SHAPES or self.board.tool == "erase":
                self.board.move(point, None, now)
            self.board.end()
            self.refresh()
        if self.board.trace and self.timer is None:
            self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1./30, self, "fade:", None, True)
        self.layer.setNeedsDisplay_(True)

    def fade_(self, timer):
        if timer == self.timer:
            if not self.board.age(time.monotonic()):
                timer.invalidate()
                self.timer = None
            self.layer.setNeedsDisplay_(True)

    def pickTool_(self, sender):
        if not self.layout or self.exporting:
            return
        self.bar.pick(sender.tag())
        self.passing = False
        self.overlay.setIgnoresMouseEvents_(False)
        self.refresh()

    def performAction_(self, sender):
        if not self.layout or self.exporting or sender.isHidden() or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if key == "close" or self.layout != SDK.dp_layout():
            self.hide()
            return
        self.stop_draw()
        if key == "pass":
            self.passing = not self.passing
            self.bar.selection.close()
        elif key in ("save","draft"):
            self.export(draft=key=="draft")
            return
        elif key == "dock":
            self.top = not self.top
            self.place(drawing_screen(self.layout))
        elif self.bar.perform(sender, self.board,self.size):
            if key in I.TOOLS or key=="select":
                self.passing = False
        if self.layout:
            self.overlay.setIgnoresMouseEvents_(self.passing)
            self.refresh()

    @objc.python_method
    def export(self, *, draft=False):
        if self.exporting or (not draft and not self.board.strokes):
            return
        self.exporting = True
        layout = self.layout
        excerpt = self.bar.selection.marks if self.bar.selection.active else ()
        self.overlay.setIgnoresMouseEvents_(True)
        self.overlay.orderOut_(None)
        self.win.orderOut_(None)
        try:
            if draft:
                result = T.draft_file(T.Draft.overlay(self.size),[self.board],save_only=not layout)
                if result:
                    self.board = result[0]
                    self.saved_strokes = self.board.strokes
                    self.renderer = Paint.Renderer()
                    self.refresh()
            elif excerpt:
                path = Paint.save_location("手写摘录.png","png","只导出选中笔迹，背景透明，不含桌面。")
                if path:
                    Paint.write_file(path,T.Edit.cutout(excerpt,self.size))
            else:
                path = Paint.save_location("屏幕批注.png", "png", "仅保存透明笔迹，不包含桌面画面。")
                if path:
                    Paint.write_file(path, Paint.png(self.board,self.size))
                    self.saved_strokes = self.board.strokes
        except ValueError as exc:
            C.alert("未能处理批注",str(exc))
        except Exception:
            C.alert("未能处理批注", "请检查文件、保存位置和可用空间。原有笔迹已保留。")
        finally:
            self.exporting = False
            if layout and self.layout == layout and SDK.dp_layout() == layout:
                self.overlay.setIgnoresMouseEvents_(self.passing)
                self.overlay.orderFrontRegardless()
                self.win.orderFrontRegardless()
                if not self._located():
                    self.hide()
            elif self.layout:
                self.hide()


def create(on_hide=None, log=None):
    if not hasattr(SDK, "dp_layout"):
        raise RuntimeError("请先打开配套的 Mipad DP Touch 预览版。")
    return MDPTouchInk.alloc().init().configure(log, on_hide)
