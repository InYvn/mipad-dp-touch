"""Host-owned handwriting review. No document pixels or underlying windows."""
import AppKit as A
import objc
from objc import super
import Quartz as Q

import dptouch_ink_text as T
from dptouch_surface_ui import R, _box as box, _color as color, _text as text, action

BLUE = 0x2868D7


def source(host,owner):
    """Revalidate the active controller, sheet and exact selection, never a screenshot."""
    if host is None or owner is None or getattr(host,"_quitting",False):
        return None
    controllers = getattr(host,"_plug_ctls",{})
    if controllers.get("touchink") is owner:
        if (owner.passing or owner.dialog or owner.browsing or owner.exporting
                or not owner.layout or not owner._located()):
            return None
        board,size = owner.board,owner.size
    elif controllers.get("touchstage") is owner:
        if (owner.live or owner.modal or owner.job or owner.cues.active or owner.hands.guide
                or not owner.deck or not owner.deck.exportable or owner.win.isMiniaturized()):
            return None
        board,size = owner.deck.board,owner.stage.paper()[2:]
    else:
        return None
    if not owner.is_visible or (owner.layout and owner.layout["mirrored"]):
        return None
    selection = owner.bar.selection
    if (not selection.active or selection.board is not board or selection.base is not board.strokes
            or not selection.marks):
        return None
    return board,selection.marks,size


def publish(value,pasteboard=None):
    if not value.strip() or len(value)>T.MAX_TEXT:
        raise ValueError("请检查文字长度。")
    item = A.NSPasteboardItem.alloc().init()
    if not item.setString_forType_(value,A.NSPasteboardTypeString):
        raise ValueError("无法准备文字。")
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    if not pasteboard.writeObjects_([item]):
        raise ValueError("未能复制，请重试。")


def rect_inside(view,size):
    x,y,w,h = view
    scale = min((w-12)/size[0],(h-12)/size[1])
    a,b = size[0]*scale,size[1]*scale
    return x+(w-a)/2,y+(h-b)/2,a,b


def project(frame,part):
    x,y,w,h = frame
    left,bottom,width,height = part.box
    return R(x+left*w,y+bottom*h,width*w,height*h)


class MDPInkReviewView(A.NSView):
    def drawRect_(self,dirty):
        ctl = self.owner
        if not ctl:
            return
        w,h = self.bounds().size
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        sub = A.NSColor.secondaryLabelColor()
        text("笔迹取字",R(22,h-38,132,26),18,bold=True)
        snap = ctl.sample
        info = f"画笔 {snap.strokes} 笔" + (f"  ·  跳过 {snap.skipped} 笔" if snap.skipped else "")
        detail = info+"  ·  仅在本机处理" if w>=636 else f"本机识别  ·  {snap.strokes} 笔"
        text(detail,R(22,h-62,w-380,22),12,fg=sub)
        box(R(*ctl.paper),12,color(0xFFFFFF),color(0x81899D,.24))
        ctx = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextSaveGState(ctx)
        Q.CGContextSetInterpolationQuality(ctx,Q.kCGInterpolationHigh)
        Q.CGContextDrawImage(ctx,R(*ctl.image),snap.picture)
        Q.CGContextRestoreGState(ctx)
        parts = ctl.result.parts
        if parts:
            frame = project(ctl.image,parts[ctl.index])
            box(A.NSInsetRect(frame,-3,-2.5),4,color(BLUE,.10),color(BLUE,.85))
        if ctl.omitted:
            x,y,a,b = ctl.image
            for u,v in ctl.omitted:
                box(R(x+a*u-3,y+b*v-3,6,6),3,color(0xD6570C,.86))
            text(f"橙点 · {len(ctl.omitted)} 笔在识别框外",R(126,ctl.row-38,w-340,31),
                 12,fg=A.NSColor.systemOrangeColor())
        count = f"{ctl.index+1} / {len(parts)}" if parts else "—"
        text(count,R(84,ctl.row,76,34),12,bold=True,align="center")
        if not any(not ctl.buttons[k].isHidden() for k in ("0","1","2")):
            text("识别中…" if ctl.worker else "可在下方直接输入或校对文字",
                 R(242,ctl.row,w-262,34),12,fg=sub)
        text("可编辑文字",R(22,ctl.row-38,110,31),14,bold=True)
        text(ctl.count,R(140,ctl.row-38,w-264,31),12,fg=sub,align="right")
        box(A.NSInsetRect(ctl.scroll.frame(),-6,-6),9,
            A.NSColor.textBackgroundColor(),color(0x81899D,.26))
        text(ctl.message,R(22,14,w-248,38),12,
             fg=A.NSColor.systemOrangeColor() if ctl.warning else sub)

    def mouseDown_(self,event):
        if self.owner:
            self.owner.hit(self.convertPoint_fromView_(event.locationInWindow(),None))


class MDPInkEditor(A.NSTextView):
    # Do not let text-system copy/cut turn a local review into Universal Clipboard.
    def copy_(self,sender):
        r = self.selectedRange()
        if r.length and self.owner:
            value = self.textStorage().mutableString().substringWithRange_(r)
            self.owner.copy_text(str(value),False)

    def cut_(self,sender):
        if not self.owner or not self.isEditable():
            return
        r = self.selectedRange()
        if r.length:
            value = self.textStorage().mutableString().substringWithRange_(r)
            if self.owner.copy_text(str(value),False):
                self.delete_(sender)

    def performKeyEquivalent_(self,event):
        flags = int(event.modifierFlags()) & (A.NSEventModifierFlagCommand |
                    A.NSEventModifierFlagOption | A.NSEventModifierFlagControl | A.NSEventModifierFlagShift)
        if flags==A.NSEventModifierFlagCommand:
            op = {"a":self.selectAll_,"x":self.cut_,"c":self.copy_,"v":self.pasteAsPlainText_}.get(
                   str(event.charactersIgnoringModifiers() or "").lower())
            if op:
                op(None)
                return True
        return super().performKeyEquivalent_(event)


def make_editor(view,ctl,frame):
    scroll = A.NSScrollView.alloc().initWithFrame_(R(*frame))
    scroll.setHasVerticalScroller_(True)
    scroll.setAutohidesScrollers_(True)
    scroll.setDrawsBackground_(False)
    w,h = scroll.contentSize()
    editor = MDPInkEditor.alloc().initWithFrame_(R(0,0,w,h))
    editor.owner = ctl
    editor.setMaxSize_(A.NSMakeSize(100000.,100000.))
    editor.setMinSize_(A.NSMakeSize(0,h))
    editor.setVerticallyResizable_(True)
    editor.setHorizontallyResizable_(False)
    editor.setAutoresizingMask_(A.NSViewWidthSizable)
    editor.textContainer().setContainerSize_(A.NSMakeSize(w,100000.))
    editor.textContainer().setWidthTracksTextView_(True)
    editor.setRichText_(False)
    editor.setImportsGraphics_(False)
    editor.setDrawsBackground_(False)
    editor.setFont_(A.NSFont.systemFontOfSize_(16.))
    editor.setTextContainerInset_(A.NSMakeSize(3,3))
    editor.setAllowsUndo_(False)
    editor.setContinuousSpellCheckingEnabled_(False)
    editor.setGrammarCheckingEnabled_(False)
    editor.setAutomaticSpellingCorrectionEnabled_(False)
    editor.setAutomaticQuoteSubstitutionEnabled_(False)
    editor.setAutomaticDashSubstitutionEnabled_(False)
    editor.setAutomaticTextReplacementEnabled_(False)
    editor.setAutomaticLinkDetectionEnabled_(False)
    editor.setAutomaticDataDetectionEnabled_(False)
    if hasattr(editor,"setAutomaticTextCompletionEnabled_"):
        editor.setAutomaticTextCompletionEnabled_(False)
    editor.setDelegate_(ctl)
    scroll.setDocumentView_(editor)
    view.addSubview_(scroll)
    return scroll,editor


def present(ctl):
    ctl.win.makeKeyAndOrderFront_(None)
    A.NSApp.activateIgnoringOtherApps_(True)


class MDPInkTextController(A.NSObject):
    @objc.python_method
    def build(self,host,owner,snapshot,bounds):
        self.host,self.owner = host,owner
        self.layout = owner.layout
        self.board,self.marks,self.size = snapshot
        self.result = T.Result(())
        self.omitted = ()
        self.index = 0
        self.written = self.message = self.confirm = self.count = ""
        self.warning = self.closing = False
        self.copied = None
        self.next_sample = self.worker = self.timer = self.win = None
        x,y,width,height = bounds
        w,h = min(700,width-20),min(570,height-60)
        if w<546 or h<438:
            raise ValueError("可用画面太小，请调整显示空间。")
        self.sample = T.prepare(self.marks,self.size)
        flags = A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable
        self.win = win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            R(0,0,w,h),flags,A.NSBackingStoreBuffered,False)
        win.setTitle_("笔迹取字  ·  "+("TouchInk" if hasattr(owner,"book") else "TouchStage"))
        win.setReleasedWhenClosed_(False)
        win.setTabbingMode_(A.NSWindowTabbingModeDisallowed)
        win.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenAuxiliary)
        win.setLevel_(max(owner.win.level()+1,A.NSFloatingWindowLevel))
        win.setFrameOrigin_(A.NSMakePoint(round(x+(width-w)/2),round(y+(height-win.frame().size.height)/2)))
        self.view = view = MDPInkReviewView.alloc().initWithFrame_(R(0,0,w,h))
        view.owner = self
        win.setContentView_(view)
        self.row = max(191,175+round(.45*(h-438)))
        self.paper = (21,self.row+45,w-42,h-self.row-116)
        self.image = rect_inside(self.paper,(self.sample.width,self.sample.height))
        self.scroll,self.editor = make_editor(view,self,(27,74,w-54,self.row-124))
        self.language = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(R(w-345,h-52,153,32),False)
        self.language.addItemsWithTitles_(list(T.LANGUAGES.values()))
        self.language.setAccessibilityLabel_("识别语言")
        view.addSubview_(self.language)
        self.buttons = {}
        def add(key,frame):
            self.buttons[key] = action(view,self,R(*frame),key,"choose:")
        add("thick",(w-181,h-54,58,34))
        add("retry",(w-118,h-54,98,34))
        add("back",(20,self.row,64,34))
        add("next",(160,self.row,64,34))
        cell = (w-251)/3
        for n in range(3):
            add(str(n),(232+cell*n,self.row,cell-4,34))
        add("restore",(w-112,self.row-37,92,30))
        add("close",(w-218,14,78,38))
        add("apply",(w-135,14,115,38))
        self.buttons["thick"].setToolTip_("调整识别用的笔画粗细，点「重新识别」生效。原笔迹不变。")
        self.buttons["back"].setToolTip_("上一处笔迹")
        self.buttons["next"].setToolTip_("下一处笔迹")
        self.buttons["close"].setKeyEquivalent_("\x1b")
        self.thick = not self.sample.thin
        win.setDelegate_(self)
        self.refresh()
        return self

    @objc.python_method
    def current(self):
        if self.closing or getattr(self.host,"_ink_text_ui",None) is not self:
            return False
        try:
            data = source(self.host,self.owner)
            if (data and data[0] is self.board and data[1] is self.marks and
                    self.layout==self.owner.layout):
                return True
        except Exception:
            pass
        self.dispose()
        return False

    @objc.python_method
    def begin(self):
        self.owner.transcribing = True
        self.host._ink_text_ui = self
        self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            .12,self,"poll:",None,True)
        self.start(self.sample)
        present(self)

    @objc.python_method
    def start(self,sample):
        self.next_sample = sample
        key = tuple(T.LANGUAGES)[self.language.indexOfSelectedItem()]
        self.confirm = ""
        self.worker = T.Worker(sample.request,key)
        self.status("正在本机识别，可随时取消。")
        self.worker.start()

    def poll_(self,timer):
        if timer!=self.timer or not self.current() or not self.worker or not self.worker.done.is_set():
            return
        task,self.worker = self.worker,None
        sample,self.next_sample = self.next_sample,None
        if task.error or task.result is None:
            self.status(task.error or "识别中止，请重试。",True)
        elif not task.result.parts:
            self.status("没有读到文字，可换粗细、语言或缩小选区。",True)
        else:
            self.sample = sample
            self.image = rect_inside(self.paper,(sample.width,sample.height))
            self.index,self.result = 0,task.result
            self.omitted = self.result.outside(sample)
            self.replace("橙点附近可能漏字，请对照补全或重试。" if self.omitted else
                         "点上方笔迹切换候选，也可直接改字。")

    @objc.python_method
    def replace(self,message):
        self.written = self.result.text()
        self.editor.setString_(self.written)
        self.editor.scrollRangeToVisible_(A.NSMakeRange(0,0))
        self.confirm = ""
        self.status(message)

    @objc.python_method
    def status(self,message,warning=False):
        self.message,self.warning = message,warning
        self.refresh()

    @objc.python_method
    def refresh(self):
        idle = not self.worker
        parts,b = self.result.parts,self.buttons
        value = str(self.editor.string())
        edited = self.written!=value
        more = len(value)>T.MAX_TEXT
        self.count = f"{len(value)} 字"+(" · 超过上限" if more else " · 已修改" if edited else "")
        if self.editor.isEditable()!=idle:
            self.editor.setEditable_(idle)
        self.language.setEnabled_(idle)
        b["retry"].update_label("重新识别" if idle else "取消识别",True)
        b["thick"].update_label("粗线" if self.thick else "细线",idle)
        b["back"].update_label("上一项",idle and self.index>0)
        b["next"].update_label("下一项",idle and self.index+1<len(parts))
        b["restore"].update_label("恢复识别",idle and edited and bool(parts))
        b["apply"].update_label("复制文字",idle and bool(value.strip()) and not more)
        b["close"].update_label("关闭",True)
        choices = parts[self.index].candidates if parts else ()
        for n in range(3):
            btn = b[str(n)]
            avail = n<len(choices)
            btn.setHidden_(not avail)
            label = choices[n] if avail else ""
            btn.update_label(label,idle and avail and not edited,avail and self.result.choices[self.index]==n)
            btn.setToolTip_(label or None)
        self.view.setNeedsDisplay_(True)

    def textDidChange_(self,notice):
        if not self.closing:
            self.confirm = ""
            self.status("校对完成后点「复制文字」。" if self.written!=str(self.editor.string()) else
                        "点上方笔迹切换候选，也可直接改字。")

    @objc.python_method
    def hit(self,point):
        if not self.current() or self.worker:
            return
        for n,fragment in enumerate(self.result.parts):
            if A.NSPointInRect(point,A.NSInsetRect(project(self.image,fragment),-2,-2)):
                self.index = n
                self.confirm = ""
                self.refresh()
                return

    @objc.python_method
    def copy_text(self,value,whole):
        if not self.current() or self.worker:
            return False
        try:
            publish(value)
        except Exception:
            self.status("未能复制，请检查文字长度后重试。",True)
            return False
        if whole:
            self.copied = value
        self.confirm = ""
        self.status("文字已复制到这台 Mac。" if whole else "所选内容已复制到这台 Mac。")
        return True

    def choose_(self,sender):
        if not self.current() or not sender.isEnabled() or sender.isHidden():
            return
        key = str(sender.identifier())
        if key=="close":
            self.dismiss()
            return
        if self.worker:
            if key=="retry":
                self.worker.cancel()
                self.worker = self.next_sample = None
                self.status("已取消，原笔迹保持不变。")
            return
        if key in ("retry","restore") and not self.approved(key):
            return
        self.confirm = ""
        if key=="retry":
            try:
                self.start(T.prepare(self.marks,self.size,thin=not self.thick))
            except Exception:
                self.worker = self.next_sample = None
                self.status("未能开始识别，请稍后重试。",True)
        elif key=="thick":
            self.thick = not self.thick
            self.status("点「重新识别」应用所选的粗细和语言。")
        elif key=="apply":
            self.copy_text(str(self.editor.string()),True)
        elif key=="restore":
            self.replace("已恢复识别结果及当前候选。")
        elif key in ("back","next"):
            self.index += 1 if key=="next" else -1
            self.status("点候选切换结果，或直接校对。")
        elif key in ("0","1","2"):
            self.result.select(self.index,int(key))
            self.replace("已选择当前候选，原笔迹保持不变。")

    @objc.python_method
    def approved(self,key):
        value = str(self.editor.string())
        changed = value!=self.written or (key!="restore" and any(self.result.choices))
        if self.confirm!=key and changed and value!=self.copied and value:
            self.confirm = key
            self.status("再点一次将丢弃手动修改，建议先复制。",True)
            return False
        return True

    @objc.python_method
    def dismiss(self):
        if self.approved("close"):
            self.dispose()

    def windowShouldClose_(self,sender):
        self.dismiss()
        return False

    @objc.python_method
    def dispose(self):
        if self.closing:
            return
        self.closing = True
        if self.timer:
            self.timer.invalidate()
            self.timer = None
        if self.worker:
            self.worker.cancel()
        if self.win:
            self.win.setDelegate_(None)
            self.win.orderOut_(None)
            self.win.close()
        if getattr(self,"editor",None):
            self.editor.setDelegate_(None)
            self.editor.setString_("")
            self.editor.owner = self.view.owner = None
        if getattr(self.host,"_ink_text_ui",None) is self:
            self.owner.transcribing = False
            self.host._ink_text_ui = None
        self.owner = self.host = self.board = self.marks = self.sample = None
        self.worker = self.result = self.next_sample = self.copied = None
        self.omitted = ()
        self.written = ""
        self.buttons = self.scroll = self.editor = self.view = self.win = None


def request(host,owner,action):
    previous = getattr(host,"_ink_text_ui",None)
    if action=="close":
        if previous and previous.owner is owner:
            previous.dispose()
        return ""
    if action!="open":
        return "无法使用该操作。"
    if previous and previous.current():
        if previous.owner is owner:
            present(previous)
            return ""
        return "请先关闭另一处取字窗口。"
    panel = None
    try:
        data = source(host,owner)
        if not data:
            return "请停止放映或镜像后，重新框选手写字。"
        screen = owner.win.screen()
        if not screen:
            return "画面已变化，请重新框选。"
        frame = screen.visibleFrame()
        panel = MDPInkTextController.alloc().init()
        panel.build(host,owner,data,(*frame.origin,*frame.size))
        panel.begin()
        return ""
    except ValueError as e:
        reason = str(e)
    except Exception:
        reason = "无法打开笔迹取字窗口。"
    if panel:
        panel.dispose()
    return reason
