"""Compare a single physical reference on two small windows. No display writes."""
import AppKit as A
import objc

import dptouch_plugin_screens as Screens
import dptouch_scale_compare as D
import dptouch_same_size as M
from dptouch_surface_ui import R,action,_text as text,_box as box,_color as color

HUES = (0x2166CD,0xB04C09)
FIELDS = (("less", -10),("minus",-1),("plus",1),("more",10))
START = 34


def binding(panel):
    if not panel.plan.device:
        return None
    app = panel.owner.app
    if D.read(app)!=panel.plan:
        return None
    return M.pair(panel.plan,Screens.current(app))


def _present(win):
    win.orderFront_(None)


def _center(win,frame):
    area = R(*frame)
    w,h = win.frame().size
    if w>frame[2] or h>frame[3]:
        return False
    win.setFrameOrigin_(A.NSMakePoint(round(A.NSMidX(area)-w*.5),round(A.NSMidY(area)-h*.5)))
    return True


def _placed(win,did,frame):
    screen = win.screen()
    return bool(win.isVisible() and screen and int(screen.deviceDescription()["NSScreenNumber"])==did
                and A.NSContainsRect(R(*frame),win.frame()))


class MDPMatchLine(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        s = self.guide.session
        if not s:
            return
        w,h = self.bounds().size
        shade = color(HUES[self.side])
        end = START+s.span[self.side]
        box(self.bounds(),9,color(0xFAFCFE),color(0x92A1B6,.46))
        mid = int(h*.5)+3
        box(R(START,mid-1,M.HI,2),1,color(0xA3B8C9,.43))
        box(R(START,mid-2,end-START,4),1,shade)
        for x in (START,end):
            box(R(x-1,mid-17,2,34),1,shade)
        if not s.locked[self.side]:
            box(R(end-8,mid-8,16,16),8,shade)
            box(R(end-3,mid-3,6,6),3,color(0xFFFFFF))
        text("起点",R(START-25,0,50,18),10,fg=shade,bold=True,align="center")
        text("终点" if s.locked[self.side] else "拖动",R(end-25,0,50,18),10,fg=shade,
             bold=True,align="center")
        text("已确认" if s.locked[self.side] else "可调整",R(w-96,h-23,84,20),
             10.5,fg=color(0x4B606F),align="right")

    @objc.python_method
    def send(self,event):
        c = self.guide
        if (self.isHidden() or not c.session or
                (self.side and (self is c.extra)!=bool(c.session.source))):
            return
        p = self.convertPoint_fromView_(event.locationInWindow(),None)
        c.session.adjust(self.side,p.x-START)
        c.refresh()

    def mouseDown_(self,event):
        self.send(event)

    def mouseDragged_(self,event):
        self.send(event)

    def mouseUp_(self,event):
        self.send(event)


def _status(s,side,x,y):
    text(("主屏","平板")[side],R(x,y,55,34),16,bold=True)
    text(f"{s.span[side]} pt",R(x+54,y,90,34),14,fg=A.NSColor.secondaryLabelColor())
    if s.locked[side]:
        text("已确认",R(x+135,y,76,34),12,fg=A.NSColor.systemGreenColor(),bold=True)


def _results(s):
    dim = A.NSColor.secondaryLabelColor()
    box(R(20,70,720,143),13,A.NSColor.controlBackgroundColor(),color(0x7A8DAE,.2))
    best = s.suggestion()
    for column,(label,mode) in enumerate((("平板当前",s.plan.current),("最接近主屏",best))):
        x = 39+342*column
        text(label,R(x,176,126,28),12.5,bold=True,fg=dim)
        result = M.delta(s.ratio(mode)) if best else "等待两屏确认" if column else "对齐后计算"
        text(result,R(x,141,320,36),18,bold=True,fg=(A.NSColor.controlAccentColor()
             if best and column else None))
        title = mode.label if mode else "从平板当前档位和可选 HiDPI 档位中比较"
        text(title,R(x,117,324,25),12.5,fg=dim)
    box(R(39,109,682,1),0,color(0x8193AD,.25))
    text(s.note(),R(39,76,673,27),12,fg=dim)


class MDPMatchScreen(A.NSView):
    def drawRect_(self,dirty):
        guide = self.guide
        s = guide.session
        if not s:
            return
        box(self.bounds(),0,A.NSColor.windowBackgroundColor())
        dim = A.NSColor.secondaryLabelColor()
        if self.remote:
            text("平板参照线",R(22,248,300,42),21,bold=True)
            text("把尺子的零点对准左侧竖线，拖动右端圆点，对齐主屏用过的同一段长度。",
                 R(23,215,594,30),13,fg=dim)
            _status(s,1,24,62)
            text("也可在主屏微调。两屏都确认后，在主屏查看建议。",R(24,14,587,29),12,fg=dim)
            return
        text("两屏等大",R(21,512,143,40),23,bold=True)
        demo = not s.source
        text("单屏示例" if demo else "两屏对照",R(141,514,115,34),13,bold=True,
             fg=A.NSColor.controlAccentColor())
        text("示例只演示算法，数值不用于实际显示。请连接平板扩展副屏，开启桥接后再进入。" if demo else
             "用直尺同一段长度（建议 5 cm），分别对齐主屏蓝线和平板橙线的两端。无需输入毫米数。",
             R(22,481,717,29),12.5,fg=dim)
        for i,y in enumerate((356,226)):
            box(R(20,y,720,121),13,A.NSColor.controlBackgroundColor(),color(0x7A8DAE,.2))
            _status(s,i,40,y+80)
        if not demo:
            box(R(39,239,682,60),9,color(0xD77B28,.10))
            text("请看平板上的橙线",R(52,264,644,28),14,bold=True)
            text("此处的按钮也能调节平板上的线段。确认后可点「重新调整」修改。",R(52,241,648,25),12,fg=dim)
        _results(s)
        text("只估算相同内容的物理大小。不会自动切换档位。",R(22,16,345,34),12,fg=dim)


def _controls(guide,root,buttons,side,x,y):
    for i,(key,amount) in enumerate(FIELDS):
        key += str(side)
        buttons[key] = action(root,guide,R(x+i*56,y,53,34),key,"adjust:")
    key = "lock"+str(side)
    buttons[key] = action(root,guide,R(x+230,y,107,34),key,"adjust:")


def _line(guide,root,side,rect):
    line = MDPMatchLine.alloc().initWithFrame_(R(*rect))
    line.guide,line.side = guide,side
    line.setAccessibilityLabel_(("主屏","平板")[side]+"参照线")
    root.addSubview_(line)
    return line


def _make(guide):
    guide.root = v = MDPMatchScreen.alloc().initWithFrame_(R(0,0,M.WIDTH,M.HEIGHT))
    v.guide,v.remote = guide,False
    guide.buttons = b = {}
    guide.lines = []
    for side,y in enumerate((356,226)):
        _controls(guide,v,b,side,384,y+79)
        guide.lines.append(_line(guide,v,side,(39,y+10,682,64)))
    for key,x,y,w in (("same",579,173,141),("back",392,15,89),("reset",486,15,81),("apply",574,15,166)):
        b[key] = action(v,guide,R(x,y,w,34),key,"adjust:")
    b["back"].setKeyEquivalent_("\x1b")
    guide.extra = guide.pad = guide.pad_root = None
    guide.pad_buttons = {}


def _remote(guide):
    if guide.pad:
        return
    frame = R(0,0,M.PAD_W,M.PAD_H)
    v = guide.pad_root = MDPMatchScreen.alloc().initWithFrame_(frame)
    v.guide,v.remote = guide,True
    style = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
    pad = guide.pad = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        frame,style,A.NSBackingStoreBuffered,False)
    pad.setTitle_("两屏等大  ·  平板参照线")
    pad.setHidesOnDeactivate_(False)
    pad.setTabbingMode_(A.NSWindowTabbingModeDisallowed)
    pad.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenNone)
    pad.setReleasedWhenClosed_(False)
    pad.setMovable_(False)
    pad.setDelegate_(guide)
    pad.setContentView_(v)
    guide.extra = _line(guide,v,1,(23,112,594,93))
    _controls(guide,v,guide.pad_buttons,1,280,62)
    back = guide.pad_buttons["back"] = action(v,guide,R(519,253,98,34),"back","adjust:")
    back.setKeyEquivalent_("\x1b")


class MDPMatchGuide(A.NSObject):
    @objc.python_method
    def configure(self,panel):
        self.panel,self.session,self.observer = panel,None,None
        _make(self)
        return self

    @objc.python_method
    def enter(self):
        c = self.panel
        if self.session:
            return
        if not c.example and not c.check():
            return
        source = binding(c)
        if not source and not c.example:
            c.note = "请开启桥接，只保留主屏和小米平板扩展屏，并先结束数位板模式。需要足够的桌面空间。"
            c.refresh()
            return
        self.session = M.Session(c.plan,source)
        try:
            if source:
                _remote(self)
                if not _center(c.win,source.main) or not _center(self.pad,source.pad):
                    self.leave("主屏或平板空间不足，请先调整可用桌面大小。")
                    return
            c.win.setContentView_(self.root)
            self.refresh()
            if source:
                _present(self.pad)
                if not self.check():
                    return
                self.observer = A.NSWorkspace.sharedWorkspace().notificationCenter()
                for topic in (A.NSWorkspaceWillSleepNotification,A.NSWorkspaceScreensDidSleepNotification,
                              A.NSWorkspaceSessionDidResignActiveNotification,
                              A.NSWorkspaceActiveSpaceDidChangeNotification):
                    self.observer.addObserver_selector_name_object_(self,"interrupt:",topic,None)
        except Exception:
            self.leave("无法同时放置两条参照线，已收回平板窗口。")

    @objc.python_method
    def refresh(self):
        s = self.session
        if not s:
            return
        self.lines[1].setHidden_(bool(s.source))
        self.root.setNeedsDisplay_(True)
        for line in self.lines:
            line.setNeedsDisplay_(True)
        if s.source:
            self.pad_root.setNeedsDisplay_(True)
            self.extra.setNeedsDisplay_(True)
        for side,buttons in ((0,self.buttons),(1,self.buttons),(1,self.pad_buttons)):
            if not buttons:
                continue
            locked = s.locked[side]
            for key,step in FIELDS:
                active = not locked and (s.span[side]<M.HI if step>0 else s.span[side]>M.LO)
                btn = buttons[key+str(side)]
                btn.update_label(("−" if step<0 else "+")+str(abs(step)),active)
                btn.setAccessibilityLabel_(("主屏","平板")[side]+("缩短" if step<0 else "加长")+str(abs(step))+" 点")
            lock = buttons["lock"+str(side)]
            lock.update_label("重新调整" if locked else "已对齐",True,locked)
            lock.setAccessibilityLabel_(("主屏","平板")[side]+("重新调整" if locked else "确认对齐"))
        b = self.buttons
        b["back"].update_label("返回",True)
        b["reset"].update_label("重置",True)
        b["same"].update_label("保持刷新率",s.can_filter,s.keep)
        b["same"].setToolTip_("仅与当前刷新率相同的档位比较。刷新率未知或没有其他刷新率时不可用。")
        b["apply"].update_label("看示例档位" if not s.source else "带回档位对照",
                                s.ready and s.suggestion()!=s.plan.current)
        if self.pad_buttons:
            self.pad_buttons["back"].update_label("结束对照",True)

    @objc.python_method
    def check(self):
        if not self.session:
            return False
        s = self.session.source
        if not s:
            return True
        if (_placed(self.panel.win,s.primary,s.main) and _placed(self.pad,s.tablet,s.pad)
                and self.panel.plan==self.session.plan and binding(self.panel)==s):
            return True
        self.leave("连接、档位或窗口位置改变，已清除本轮数据。请重新对照。")
        return False

    @objc.python_method
    def accept(self):
        session,c = self.session,self.panel
        if not session.ready:
            return
        if session.source:
            if not c.check() or not self.check():
                return
            selected = session.forward(c.plan,binding(c))
            if not selected:
                self.leave("未能确认两屏和档位，请重新对照。")
                return
            note = "两屏等大建议  ·  此档位的字与按钮预计"+M.delta(session.ratio(selected))+"。还没有切换。"
        elif c.example:
            selected = session.suggestion()
            note = "两屏等大示例  ·  已带回示例档位，仅供练习。"
        else:
            self.leave()
            return
        c.selected = selected
        self.leave(note)
        c.matched = session.source
        c.refresh(True)

    def adjust_(self,sender):
        if not self.session or not sender.isEnabled() or sender.isHidden():
            return
        key = str(sender.identifier())
        if (self.buttons.get(key) is not sender and
                (not self.session.source or self.pad_buttons.get(key) is not sender)):
            return
        session = self.session
        if key=="back":
            self.leave()
            return
        if key=="apply":
            self.accept()
            return
        if key=="reset":
            self.session = M.Session(session.plan,session.source)
        elif key=="same":
            session.keep = not session.keep
        elif key.startswith("lock"):
            if not self.check():
                return
            side = int(key[-1])
            session.locked[side] = not session.locked[side]
        else:
            side = int(key[-1])
            session.adjust(side,session.span[side]+dict(FIELDS)[key[:-1]])
        self.refresh()

    def windowShouldClose_(self,window):
        self.leave()
        return False

    def interrupt_(self,notification):
        if self.session and self.session.source:
            self.leave("已结束两屏等大对照，参照长度未保存。")

    @objc.python_method
    def leave(self,note=""):
        if not self.session:
            return
        self.session = None
        if self.observer:
            self.observer.removeObserver_(self)
            self.observer = None
        if self.pad:
            self.pad.orderOut_(None)
        self.panel.win.setContentView_(self.panel.root)
        self.panel.matched = None
        self.panel.note = note
        self.panel.refresh()
