"""TouchInk · local drawing over a verified DP-in screen. No desktop capture."""
import time
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import _ink as I
from . import _paint as Paint
from . import _toolbar as T
from . import pages as B
from . import views as V

VERSION = "0.4.0"


def drawing_screen(layout):
    if layout is not None:
        return next((s for s in layout["screens"] if s["id"] == layout["drawing"]), None)
    return None


class MDPTouchInk(A.NSObject):
    @objc.python_method
    def configure(self, log, on_hide):
        self.log, self.on_hide = log, on_hide
        self.book = B.Pages()
        self.renderer = Paint.Renderer()
        self.win = self.overlay = self.timer = None
        self.layout = self.saved_layout = None
        self.browsing = self.dialog = False
        self.transcribing = False
        self.images = self.writer = None
        self.passing = self.top = self.exporting = self.observing = False
        self.size = (900,600)
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.overlay.isVisible()
                                  or (self.exporting and self.layout)))

    @property
    def unsaved(self):
        return self.exporting or self.book.dirty

    @property
    def board(self):
        return self.book.board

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
        self.bar = T.Toolbar(V.MDPTouchInkButton, self.strip, self, V.TOOLS)
        self.pages_button = C.button(V.MDPTouchInkButton,self.strip,self,(0,0,46,58),
                                     "pages","换页",icon="square.stack",style="tile",accent=T.ACCENT)
        self.pages_button.setToolTip_("暂时隐藏笔迹，让触摸穿过画面。选一页或新建批注页。")
        self.cards = V.shelf(self.strip,self)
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
        self.pages_button.setFrame_(C.R(*frames["pages"]))
        self.strip.setNeedsDisplay_(True)

    @objc.python_method
    def refresh(self):
        if self.browsing:
            return
        self.bar.update(self.board, passing=self.passing, top=self.top)
        if self.passing or (self.layout and self.layout["mirrored"]):
            C.state(self.bar.buttons["selText"],enabled=False)
        self.pages_button.setHidden_(self.bar.selection.active)
        caption = "换页" if len(self.book)==1 else f"{self.book.index+1}/{len(self.book)}"
        C.state(self.pages_button,caption=caption)
        self.pages_button.setAccessibilityLabel_(f"换页，当前第 {self.book.index+1} 页，共 {len(self.book)} 页")
        self.bar.buttons["draft"].setToolTip_(f"保存全部 {len(self.book)} 页，或打开本机笔迹文件")
        save = self.bar.buttons["save"]
        if len(self.book)>1 and not self.bar.selection.active:
            C.state(save,enabled=self.book.marked,caption="导出")
        save.setToolTip_("只导出选中的透明笔迹" if self.bar.selection.active else
                         "导出本页 PNG 或全部批注页的透明图片包" if len(self.book)>1 else
                         "仅导出透明 PNG 笔迹")
        if self.images:
            for b in self.bar.buttons.values():
                C.state(b,enabled=b==save)
            C.state(self.pages_button,enabled=False,caption=f"{self.images.index+1}/{len(self.book)}")
            save.symbol = "stop.circle"
            C.state(save,enabled=True,active=True,caption="取消")
            save.setToolTip_("取消导出透明图片包")
        self.layer.setNeedsDisplay_(True)

    @objc.python_method
    def show_pages(self,anchor):
        """While the thumbnails are up the desktop owns all input outside the shelf."""
        screen = drawing_screen(self.layout)
        if not screen:
            self.hide()
            return
        size,frames,title,start,capacity = V.page_layout(screen["visible"][2]-16,len(self.book),anchor)
        self.stop_draw()
        self.bar.selection.close()
        self.browsing = True
        self.overlay.setIgnoresMouseEvents_(True)
        self.layer.setNeedsDisplay_(True)
        self.layer.displayIfNeeded()
        for b in (*self.bar.buttons.values(),self.pages_button):
            b.setHidden_(True)
        frame = C.panel_frame(screen,*size,edge="top" if self.top else "bottom",padding=14)
        self.win.setFrame_display_(frame,False)
        self.strip.shelf_title = title,f"批注页   {self.book.index+1} / {len(self.book)}"
        self.first,self.capacity = start,capacity
        for key,b in self.cards.items():
            b.setHidden_(key not in frames)
            if key.isdigit():
                b.preview = None
            if key not in frames:
                continue
            b.setFrame_(C.R(*frames[key]))
            if key.isdigit():
                i = start+int(key)
                page = self.book.boards[i]
                b.setTag_(i)
                b.preview = page,self.size,i,Paint.Renderer()
                label = f"第 {i+1} 页，{len(page.strokes)} 笔"
                C.state(b,active=i==self.book.index,caption=label)
                b.setToolTip_(label)
                b.setNeedsDisplay_(True)
            elif key in ("copy","new"):
                C.state(b,enabled=len(self.book)<B.LIMIT)
            elif key=="earlier":
                C.state(b,enabled=start>0)
            elif key=="later":
                C.state(b,enabled=start+capacity<len(self.book))
            elif key=="delete":
                C.state(b,enabled=len(self.book)>1)
                b.setToolTip_(f"删除当前第 {self.book.index+1} 页及其撤回记录")
        self.strip.setNeedsDisplay_(True)

    @objc.python_method
    def hide_pages(self):
        if self.browsing:
            self.browsing = False
            self.strip.shelf_title = None
            for key,b in self.cards.items():
                b.setHidden_(True)
                if key.isdigit():
                    b.preview = None

    def pageAction_(self,sender):
        if (not self.layout or not self.browsing or self.dialog or self.exporting
                or sender.isHidden() or not sender.isEnabled()):
            return
        key = str(sender.identifier())
        if key=="hide" or SDK.dp_layout()!=self.layout:
            self.hide()
            return
        if key in ("earlier","later"):
            self.show_pages(self.first+self.capacity*(1 if key=="later" else -1))
            return
        try:
            if key=="delete":
                self.dialog = True
                try:
                    confirm = C.alert(f"删除第 {self.book.index+1} 页？",
                                      "删除后无法撤回，不影响底下的应用和其他页。",
                                      ("取消","删除"))
                finally:
                    self.dialog = False
                if not self.layout or not self.browsing or self.layout!=SDK.dp_layout():
                    self.hide()
                    return
                if confirm!=1:
                    return
                self.book.remove()
                self.renderer = Paint.Renderer()
                self.show_pages(self.book.index)
                return
            if key.isdigit():
                self.book.select(sender.tag())
            elif key in ("new","copy"):
                self.book.insert(copy=key=="copy")
            elif key!="back":
                return
            self.hide_pages()
            if key!="back":
                self.passing = False
            self.renderer = Paint.Renderer()
            self.place(drawing_screen(self.layout))
            self.refresh()
            self.overlay.setIgnoresMouseEvents_(self.passing)
        except ValueError as exc:
            C.alert("未能切换批注页",str(exc))


    @objc.python_method
    def show(self):
        if self.exporting or self.dialog:
            return
        self.build()
        layout = SDK.dp_layout()
        screen = drawing_screen(layout)
        if not screen:
            if len(self.book)>1:
                if C.alert("平板尚未就绪",f"仍保留上次的 {len(self.book)} 页批注，可以一次保存所有页。",
                           ("保存全部笔迹…","稍后"))==0:
                    self.export(draft=True)
            elif self.board.strokes:
                choice = C.alert("平板尚未就绪", "仍保有上次的批注，可单独保存笔迹。",
                                 ("导出透明 PNG…","保存可编辑笔迹…","稍后"))
                if choice in (0,1):
                    self.export(draft=choice==1)
            else:
                C.alert("请先连接平板", "请开启桥接，确认已识别平板并完成屏幕布局切换。")
            return
        if layout["mirrored"]:
            if C.alert("在镜像桌面上批注？", "两屏会同时显示工具栏、笔迹和换页缩略图。点「穿透」可操作桌面。",
                       ("在镜像画面批注","取消")) != 0:
                return
        if self.book.edited and self.saved_layout != layout:
            choice = C.alert("画面布局已变化", f"开始新批注会清除这次保留的 {len(self.book)} 页及其撤回记录。",
                             ("先保存笔迹…", "开始新批注", "取消"))
            if choice == 0:
                self.export(draft=True)
                return
            if choice != 1:
                return
        if SDK.dp_layout() != layout:
            return
        previous = self.book,self.saved_layout,self.size
        try:
            self.place(screen, resize=True)
            if self.saved_layout != layout:
                self.book = B.Pages()
            self.renderer = Paint.Renderer()
            self.layout = layout
            self.passing = False
            self.refresh()
            if not self.present(layout):
                raise RuntimeError("未能在平板上定位工具栏，已收起批注。")
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            center.addObserver_selector_name_object_(
                self, "spaceChanged:", A.NSWorkspaceActiveSpaceDidChangeNotification, None)
            self.observing = True
            self.saved_layout = layout
        except Exception:
            self.hide()
            self.book,self.saved_layout,self.size = previous
            raise

    @objc.python_method
    def present(self,layout):
        """Never expose stale ink or intercept input while ordering the panels."""
        self.overlay.setIgnoresMouseEvents_(True)
        for win in (self.overlay,self.win):
            win.setAlphaValue_(0.)
            win.orderFrontRegardless()
        if not self._located() or self.layout!=layout or SDK.dp_layout()!=layout:
            return False
        for win in (self.overlay,self.win):
            win.displayIfNeeded()
            win.setAlphaValue_(1.)
        self.overlay.setIgnoresMouseEvents_(self.passing or self.exporting)
        return True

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
        if self.transcribing:
            SDK.ink_text(self,"close")
        self.layout = None
        if self.images:
            self.end_images()
        if self.win:
            self.bar.selection.close()
            self.hide_pages()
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
        self.book = B.Pages()
        self.renderer = Paint.Renderer()

    @objc.python_method
    def suspend(self, reason):
        if self.layout:
            self.hide()

    @objc.python_method
    def input(self, kind, event):
        if self.transcribing or not self.layout or self.passing or self.exporting or self.browsing or self.dialog:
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
                self.book.trim()
                self.refresh()
            else:
                self.layer.setNeedsDisplay_(True)
            return
        if kind=="begin":
            self.book.begin(self.bar.pen, self.size, point, SDK.pen_pressure(event), now)
        elif kind == "move":
            self.board.move(point, SDK.pen_pressure(event), now)
        elif kind == "end":
            if self.board.tool in I.SHAPES or self.board.tool == "erase":
                self.board.move(point, None, now)
            self.board.end()
            self.book.trim()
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
        if not self.layout or self.exporting or self.browsing or self.dialog:
            return
        self.bar.pick(sender.tag())
        self.passing = False
        self.overlay.setIgnoresMouseEvents_(False)
        self.refresh()

    def performAction_(self, sender):
        if self.transcribing:
            return
        if self.images and sender==self.bar.buttons["save"]:
            self.end_images()
            return
        if (not self.layout or self.exporting or self.browsing or self.dialog
                or sender.isHidden() or not sender.isEnabled()):
            return
        key = str(sender.identifier())
        if key == "close" or self.layout != SDK.dp_layout():
            self.hide()
            return
        self.stop_draw()
        if key=="selText":
            self.board.notice = SDK.ink_text(self)
            self.refresh()
            return
        if key=="pages":
            self.show_pages(self.book.index)
            return
        if key == "pass":
            self.passing = not self.passing
            self.bar.selection.close()
        elif key in ("save","draft"):
            self.export(draft=key=="draft")
            return
        elif key == "dock":
            self.top = not self.top
            self.place(drawing_screen(self.layout))
        elif self.book.may_edit(key) and self.bar.perform(sender, self.board,self.size):
            if key in I.TOOLS or key=="select":
                self.passing = False
            if key in ("selShrink","selGrow"):
                self.book.trim()
        if self.layout:
            self.overlay.setIgnoresMouseEvents_(self.passing)
            self.refresh()

    @objc.python_method
    def draft(self,save_only):
        message = "保存全部批注页和画面比例，不含下方应用的画面、名称或文件。重开后请自行对齐底图。"
        can_save = self.book.marked or len(self.book)>1
        choice = 0 if save_only else 1
        if not save_only and can_save:
            choice = C.alert(f"可编辑的笔迹 · {len(self.book)} 页",message,("保存全部…","打开笔迹…","取消"))
        if choice==0:
            if not can_save:
                return
            path = Paint.save_location("屏幕批注.mdpink",T.Draft.EXT,message)
            if path:
                self.book.save(path,self.size)
            return
        if choice!=1:
            return
        panel = A.NSOpenPanel.openPanel()
        panel.setMessage_("打开屏幕批注的 .mdpink 文件，最多 24 页、8 MB。")
        panel.setAllowedFileTypes_([T.Draft.EXT])
        panel.setAllowsMultipleSelection_(False)
        panel.setCanChooseDirectories_(False)
        if (panel.runModal()!=A.NSModalResponseOK or not panel.URL()
                or not panel.URL().isFileURL()):
            return
        incoming = B.Pages.load(str(panel.URL().path()),self.size)
        if self.book.edited:
            if C.alert("替换当前批注？",f"将打开 {len(incoming)} 页。当前 {len(self.book)} 页和撤回记录会被替换。",
                       ("取消","替换"))!=1:
                return
        if self.layout and self.layout==SDK.dp_layout():
            self.bar.selection.close()
            self.book = incoming
            self.renderer = Paint.Renderer()
            self.refresh()

    @objc.python_method
    def begin_images(self):
        path = Paint.save_location("屏幕批注 · 透明图片.zip","zip",
                       "包含全部批注页，每页一张透明 PNG，空白页保留。不含桌面画面。可编辑笔迹请另存。")
        if not path or not self.layout or SDK.dp_layout()!=self.layout:
            return
        self.images = B.Images(self.book,self.size,path)
        try:
            self.writer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                .03,self,"writeImage:",None,True)
            if not self.writer:
                raise ValueError("未能启动图片导出。")
            self.refresh()
        except Exception:
            self.end_images()
            raise

    @objc.python_method
    def end_images(self):
        if self.writer:
            self.writer.invalidate()
            self.writer = None
        job,self.images = self.images,None
        self.exporting = False
        if job:
            try:
                job.cancel()
            finally:
                if self.layout:
                    self.refresh()
                    self.overlay.setIgnoresMouseEvents_(self.passing)

    def writeImage_(self,timer):
        if not self.images or timer!=self.writer:
            return
        if not self.layout or self.layout!=SDK.dp_layout() or not self._located():
            self.hide()
            return
        try:
            if self.images.step():
                self.end_images()
            else:
                self.refresh()
        except Exception as exc:
            self.end_images()
            C.alert("图片包未导出",str(exc) if isinstance(exc,ValueError) else
                    "请检查剩余空间和文件权限。原有批注已保留。")

    @objc.python_method
    def export(self, *, draft=False):
        if self.exporting or self.browsing or (not draft and not self.book.marked):
            return
        self.exporting = True
        layout = self.layout
        excerpt = self.bar.selection.marks if self.bar.selection.active else ()
        self.overlay.setIgnoresMouseEvents_(True)
        self.overlay.orderOut_(None)
        self.win.orderOut_(None)
        try:
            if draft:
                self.draft(not layout)
            elif excerpt:
                path = Paint.save_location("手写摘录.png","png","只导出选中笔迹，背景透明，不含桌面。")
                if path:
                    Paint.write_file(path,T.Edit.cutout(excerpt,self.size))
            else:
                if len(self.book)>1:
                    options = (("本页 PNG…","全部图片…","取消") if self.board.strokes else
                               ("取消","全部图片…"))
                    mode = C.alert("导出透明笔迹",f"共 {len(self.book)} 页。全部导出会将每页笔迹存成一张 PNG，"
                                   "包含其他页，打包为 ZIP。不含下方画面。",options)
                    if mode==1:
                        self.begin_images()
                        return
                    if mode!=0 or not self.board.strokes:
                        return
                name = f"屏幕批注 · 第 {self.book.index+1} 页.png" if len(self.book)>1 else "屏幕批注.png"
                path = Paint.save_location(name, "png", "仅保存本页透明笔迹，不包含桌面画面。全部页面请另存笔迹。")
                if path:
                    Paint.write_file(path, Paint.png(self.board,self.size))
                    if len(self.book)==1:
                        self.book.saved = self.book.snapshot()
        except ValueError as exc:
            C.alert("未能处理批注",str(exc))
        except Exception:
            C.alert("未能处理批注", "请检查文件、保存位置和可用空间。原有笔迹已保留。")
        finally:
            self.exporting = self.images is not None
            if layout and self.layout == layout and SDK.dp_layout() == layout:
                if not self.present(layout):
                    self.hide()
            elif self.layout:
                self.hide()


def create(on_hide=None, log=None):
    if not hasattr(SDK, "dp_layout"):
        raise RuntimeError("请先打开配套的 Mipad DP Touch 预览版。")
    return MDPTouchInk.alloc().init().configure(log, on_hide)
