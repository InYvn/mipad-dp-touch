"""TouchMeasure. Measure an unmoving plane on a verified DP-in desktop."""
import AppKit as A
import objc
import dptouch_sdk as SDK

from . import _chrome as C
from . import geometry as G
from . import session as S
from . import views as V
from . import plane_ui as Setup
from . import report as PDF

VERSION = "0.3.1"


def publish(text,pasteboard=None):
    item = A.NSPasteboardItem.alloc().init()
    if not text or not item.setString_forType_(text,A.NSPasteboardTypeString):
        raise ValueError("无法准备测量记录。")
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    if not pasteboard.writeObjects_([item]):
        raise ValueError("未能复制记录，请稍后重试。")


def reveal(overlay):
    overlay.orderFrontRegardless()


class MDPTouchMeasure(A.NSObject):
    @objc.python_method
    def configure(self,log,on_hide):
        self.log,self.on_hide = log,on_hide
        self.practice = self.session = S.Session(S.example())
        self.tilted = S.Session(S.tilted())
        self.front = self.setup_open = False
        self.choosing = False
        self.proposal = self.plane_start = None
        self.problem = ""
        self.layout = self.live = self.last = self.recorded = self.observing = None
        self.win = self.overlay = None
        self.page = 0
        self.top = self.warning = False
        self.message = self.confirm = ""
        return self

    @property
    def is_visible(self):
        return bool(self.win and (self.win.isVisible() or self.overlay.isVisible()))

    @property
    def example(self):
        return self.session is self.practice or self.is_tilted

    @property
    def is_tilted(self):
        return self.session is self.tilted

    @property
    def quad(self):
        item = self.session.plan.chosen
        return bool(item and item.kind=="area" and len(item.points)==4)

    @property
    def read_only(self):
        return not self.example and not self.live

    @property
    def unsaved(self):
        s = self.session if self.live and self.session.plan.items else self.last
        return bool(s and s.plan.items and self.recorded!=(s.plan.items,s.plan.scale))

    @objc.python_method
    def build(self):
        if self.win:
            return
        self.win,self.view,self.canvas,self.buttons = V.controls(self)
        self.setup,self.lengths,self.plane_unit,self.plane_buttons = Setup.create(self,V.MDPMeasureButton)
        self.overlay,self.layer,self.strip,self.pad_buttons = V.overlay(self)
        V.place(self)
        self.refresh()

    @objc.python_method
    def refresh(self,*,follow=True):
        if not self.win:
            return
        b,s = self.buttons,self.session
        plan = s.plan
        if not plan.plane:
            self.front = False
        count = len(plan.items)
        item = plan.chosen
        if item and follow:
            self.page = plan.items.index(item)//S.COLS
        self.page = min(self.page,max(0,count-1)//S.COLS)
        pair,reason = S.displays(self.layout,self.win.frame().size)
        ready = bool(pair)
        active = bool(self.live)
        b["start"].setToolTip_("结束平板测量，保留本轮结果。" if active else reason or V.HELP["start"])
        edit = not self.read_only
        current = bool(s.pending or s.origin is not None)
        b["tilted"].setHidden_(not self.example)
        C.state(b["tilted"],caption="庭院练习" if self.is_tilted else "斜拍练习",enabled=not current and self.example)
        b["front"].setHidden_(not bool(plan.plane))
        C.state(b["front"],enabled=not current and bool(plan.plane),active=self.front,
                caption="原测点" if self.front else "正视图")
        stable = edit and not current
        adjust = edit and s.kind=="edit"
        V.edit_row(b,False,0,adjust)
        V.edit_row(self.pad_buttons,True,self.strip.bounds().size.width,adjust)
        for group in (b,self.pad_buttons):
            for key in (*G.KINDS,"edit"):
                C.state(group[key],active=key==s.kind and edit,enabled=edit)
            C.state(group["snap"],active=s.snap and edit,enabled=edit)
            C.state(group["step"],enabled=edit and bool(s.pending))
            for key in S.NUDGE:
                C.state(group[key],enabled=stable and s.focus is not None)
            C.state(group["finish"],enabled=edit and s.closable)
            C.state(group["undo"],enabled=stable and bool(plan.before))
            C.state(group["redo"],enabled=stable and bool(plan.after))
            C.state(group["delete"],enabled=stable and item is not None and not plan.locked(item.no))
        C.state(self.pad_buttons["dock"],caption="下移" if self.top else "上移")
        C.state(b["clear"],enabled=stable and bool(count))
        C.state(b["copy"],enabled=not current and bool(count))
        C.state(b["pdf"],enabled=not active and not current and bool(count),
                caption="结束后导出" if active else "测量单 PDF…")
        C.state(b["prev"],enabled=not current and self.page>0)
        C.state(b["next"],enabled=not current and (self.page+1)*S.COLS<count)
        C.state(b["switch"],enabled=not active and bool(self.last),caption="看记录" if self.example else "看练习")
        C.state(b["start"],enabled=active or ready,caption="结束平板测量" if active else
                "新一轮测量" if ready and self.last else "平板测量" if ready else "等待双屏")
        can = stable and bool(item and item.kind=="line")
        wide = bool(plan.plane or (self.quad and not plan.scale))
        C.state(b["base"],enabled=stable and (can or bool(plan.scale) or self.quad),
                caption="解除定标" if plan.scale else "四角定标…" if self.quad else "设为基准")
        b["base"].setFrame_(C.R(569,114,242,36) if wide else C.R(718,114,93,36))
        for ctrl in (self.value,self.unit):
            ctrl.setHidden_(wide)
            ctrl.setEnabled_(can and not plan.scale)
        if plan.scale and not plan.plane:
            self.value.setStringValue_(f"{plan.scale.length:.12f}".rstrip("0").rstrip("."))
            self.unit.selectItemAtIndex_(G.UNITS.index(plan.scale.unit))
        if self.setup_open:
            for key,button in self.pad_buttons.items():
                if key not in ("stop","dock"):
                    C.state(button,enabled=False)
        for i in range(S.COLS):
            n = self.page*S.COLS+i
            btn = b[str(i)]
            btn.setHidden_(n>=count)
            if n<count:
                f = plan.items[n]
                name = "基准" if plan.locked(f.no) else G.KINDS[f.kind]
                caption = f"#{f.no}    {name}      {G.reading(f,plan.scale)[0]}"
                C.state(btn,active=item is f,enabled=not current,caption=caption)
                btn.setToolTip_(caption+"   "+G.reading(f,plan.scale)[1])
        self.redraw()

    @objc.python_method
    def redraw(self):
        self.view.setNeedsDisplay_(True)
        self.canvas.setNeedsDisplay_(True)
        if self.live:
            self.layer.setNeedsDisplay_(True)
            self.strip.setNeedsDisplay_(True)

    @objc.python_method
    def note(self,message="",warning=False):
        self.confirm = ""
        self.message,self.warning = message,warning

    @objc.python_method
    def show(self):
        self.build()
        self.layout = SDK.dp_layout()
        w,h = self.win.frame().size
        pair,_ = S.displays(self.layout,(w,h))
        if pair:
            self.win.setFrame_display_(C.panel_frame(pair[0],w,h),False)
        else:
            self.win.center()
        self.refresh()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def hide(self):
        self.choosing = False
        if self.win:
            self.stop()
            self.session.reset()
            self.win.orderOut_(None)
        if self.on_hide:
            self.on_hide()

    @objc.python_method
    def close(self):
        self.hide()
        if self.win:
            for view in (self.layer,self.canvas,self.view,self.strip,self.setup):
                view.owner = None
            for field in self.lengths:
                field.setDelegate_(None)
            self.plane_unit.setTarget_(None)
            for button in self.plane_buttons.values():
                button.setTarget_(None)
            self.win.setDelegate_(None)
            self.win.close()
            self.overlay.close()
            self.win = self.overlay = None
        self.practice = self.session = S.Session(S.example())
        self.tilted = S.Session(S.tilted())
        self.last = self.recorded = None

    @objc.python_method
    def toggle(self):
        self.hide() if self.is_visible else self.show()

    @objc.python_method
    def suspend(self,reason):
        if self.live:
            self.hide()

    def windowShouldClose_(self,win):
        self.hide()
        return False

    def spaceChanged_(self,notice):
        if self.live:
            self.hide()

    def windowDidMove_(self,notice):
        if self.live and not self.located():
            self.stop("量尺面板离开原屏幕，已停止本轮测量。")

    @objc.python_method
    def located(self):
        pair = S.pair(self.live)
        return bool(pair and self.win.isVisible() and self.overlay.isVisible()
                    and all(win.screen() and win.screen().deviceDescription()["NSScreenNumber"]==dest["id"]
                            for win,dest in zip((self.win,self.overlay),pair))
                    and A.NSEqualRects(C.R(*pair[1]["visible"]),self.overlay.frame())
                    and A.NSContainsRect(C.R(*pair[0]["frame"]),self.win.frame()))

    @objc.python_method
    def tick(self):
        layout = SDK.dp_layout()
        if self.live and (layout!=self.live or not self.located()):
            self.hide()
        if layout!=self.layout:
            self.layout = layout
            self.confirm = ""
            self.refresh()

    @objc.python_method
    def start(self):
        sw,sh = self.win.frame().size
        pair,reason = S.displays(self.layout,(sw,sh))
        if not pair or self.layout!=SDK.dp_layout():
            self.note(reason or "显示器排列已变化，请确认后重试。",True)
            return
        mac,pad = pair
        if self.last and self.last.plan.items and self.confirm!="start":
            self.note("完成新测量后会替换上次记录。请先复制，或再点一次继续。",True)
            self.confirm = "start"
            return
        old = self.session
        self.note()
        try:
            self.win.setFrame_display_(C.panel_frame(mac,sw,sh),True)
            self.overlay.setFrame_display_(C.R(*pad["visible"]),False)
            self.top = False
            V.place(self)
            self.session = S.Session(G.Plan(pad["visible"][2:]))
            self.value.setStringValue_("")
            self.unit.selectItemAtIndex_(0)
            self.page = 0
            self.live = self.layout
            self.refresh()
            self.overlay.setIgnoresMouseEvents_(True)
            reveal(self.overlay)
            if not self.located() or self.live!=SDK.dp_layout():
                raise ValueError("屏幕位置变化")
            self.observing = A.NSWorkspace.sharedWorkspace().notificationCenter()
            self.observing.addObserver_selector_name_object_(self,"spaceChanged:",
                                           A.NSWorkspaceActiveSpaceDidChangeNotification,None)
            self.overlay.setIgnoresMouseEvents_(False)
            self.note("请保持底图静止。在平板上标点，或在左图调整已有测点。")
        except Exception:
            self.stop()
            self.session = old
            self.note("无法确认平板位置，已收回测量图层。",True)

    @objc.python_method
    def stop(self,message=""):
        if self.setup_open:
            Setup.leave(self)
        if self.overlay:
            self.overlay.setIgnoresMouseEvents_(True)
            self.overlay.orderOut_(None)
        if self.observing:
            self.observing.removeObserver_(self)
            self.observing = None
        if self.live:
            self.live = None
            self.session.reset()
            if self.session.plan.items:
                self.last = self.session
            self.session = self.last or self.practice
            self.note(message or ("已结束。退出前请复制结果，或保存测量单 PDF。" if self.last
                                  else "测量已结束，回到练习图。"))
            self.refresh()

    @objc.python_method
    def pointer(self,view,phase,position):
        if (self.setup_open or self.read_only or view not in (self.layer,self.canvas)
                or view is self.layer and not self.live):
            return
        if view is self.canvas and self.front:
            if phase=="begin":
                self.note("正视图只读。请回到原测点编辑，或在平板上操作。")
                self.redraw()
            return
        if self.live and (not self.located() or phase!="move" and SDK.dp_layout()!=self.live):
            self.hide()
            return
        s = self.session
        if phase=="begin":
            self.note()
            if view is self.canvas and self.live and s.kind!="edit":
                self.note("请在平板上落点，在 Mac 选择「编辑」可微调。")
                self.refresh()
                return
            s.abort()
            self.tracking = view
        elif getattr(self,"tracking",None) is not view:
            return
        t = S.frame(s.plan.size,tuple(view.bounds().size))
        s.pointer(phase,S.local(position,t),t[2])
        if phase=="end":
            self.tracking = None
            self.refresh()
        elif phase=="move":
            self.redraw()
        else:
            self.refresh()

    def controlTextDidChange_(self,notification):
        if self.setup_open and notification.object() in self.lengths:
            Setup.update(self)

    def planeUnit_(self,sender):
        if self.setup_open and sender is self.plane_unit:
            Setup.update(self)

    def planeAction_(self,sender):
        key = str(sender.identifier())
        if (not self.setup_open or self.plane_buttons.get(key) is not sender or
                not sender.isEnabled() or sender.isHidden()):
            return
        if key=="stop":
            self.stop()
        elif self.live and (self.live!=SDK.dp_layout() or not self.located()):
            self.hide()
        else:
            Setup.leave(self,key=="apply")

    @objc.python_method
    def save_pdf(self):
        if self.live or self.choosing or self.setup_open:
            return
        plan = self.session.plan
        before = plan.items,plan.scale
        self.choosing = True
        try:
            path = PDF.choose(self.example)
            if not self.choosing or not path:
                return
            if self.live or plan is not self.session.plan or (plan.items,plan.scale)!=before:
                self.note("测量记录已变动，请重新导出。",True)
                return
            total = PDF.save(path,plan,self.example)
            if not self.example:
                self.recorded = before
            self.note(f"已保存 {total} 页测量单，只含测点图与计算结果。")
        except ValueError as e:
            self.note(str(e),True)
        except Exception:
            self.note("文件未保存，请检查目标位置或另取文件名。",True)
        finally:
            self.choosing = False

    def performAction_(self,sender):
        if self.choosing or sender.isHidden() or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if self.setup_open and key not in ("stop","dock"):
            return
        if sender not in self.buttons.values() and (not self.live or sender not in self.pad_buttons.values()):
            return
        if self.live and key not in ("stop","start") and (
                self.live!=SDK.dp_layout() or not self.located()):
            self.hide()
            return
        s,plan = self.session,self.session.plan
        if key=="start" and not self.live:
            self.start()
            self.refresh()
            return
        self.note()
        if key in ("start","stop"):
            self.stop()
            return
        s.abort()
        self.tracking = None
        if key=="dock":
            self.top = not self.top
            V.place(self)
        elif key in ("switch","tilted"):
            s.reset()
            self.front = False
            if key=="tilted" and self.example:
                self.session = self.practice if self.is_tilted else self.tilted
            else:
                self.session = self.last if self.example else self.practice
            self.page = 0
        elif key=="front":
            self.front = not self.front
        elif key in ("prev","next"):
            self.page += 1 if key=="next" else -1
            self.refresh(follow=False)
            return
        elif key.isdigit():
            row = self.page*S.COLS+int(key)
            if row<len(plan.items):
                plan.selected = plan.items[row].no
                if not self.read_only:
                    s.set_tool("edit")
        elif key=="base":
            try:
                if plan.scale:
                    plan.reset_scale()
                    self.note("已恢复逻辑点，可重新选择线段或四边形定标。")
                elif self.quad:
                    Setup.enter(self)
                    return
                else:
                    plan.calibrate(self.value.stringValue(),str(self.unit.titleOfSelectedItem()))
                    self.note("已按所选线段定标。基准线锁定，所有记录已换算。")
            except ValueError as e:
                self.note(str(e),True)
        elif key=="pdf":
            self.save_pdf()
        elif key=="copy":
            try:
                publish(G.report(plan.items,plan.scale,self.example))
                if not self.example:
                    self.recorded = plan.items,plan.scale
                self.note(f"已复制 {len(plan.items)} 项记录和分段，可粘贴到表格。")
            except Exception:
                self.note("复制没有完成，请重试。",True)
        elif not self.read_only:
            if self.example and key in (*G.KINDS,"edit"):
                self.front = False
            s.command(key)
        self.refresh()


def create(on_hide=None,log=None):
    return MDPTouchMeasure.alloc().init().configure(log,on_hide)
