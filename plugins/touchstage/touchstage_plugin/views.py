"""TouchStage AppKit views. The output and next-page tile share only the
drawing primitive, never the presenter view hierarchy or its controls.
"""
import AppKit as A
import Quartz as Q
import objc
from . import _chrome as C
from . import _toolbar as T
from . import document as D
from . import focus as F
from . import notes as Notes
from . import outline as O
from . import step_views as SV

ACCENT = 0x6654CF
MIN_SIZE = (650,490)
SIZE = (1080,662)
ACTIONS = {
    **SV.ACTIONS,
    "demo": ("练习稿", "ghost"), "open": ("打开 PDF…", "plain"),
    "board": ("切到白板", "plain"),
    "notes": ("对照笔记", "plain"),
    "save": ("导出副本…", "plain"), "start": ("开始放映", "primary"),
    "prev": ("上一页", "plain"), "next": ("下一页", "plain"),
    "pages": ("跳至页面", "ghost"), "marked": ("批注索引", "plain"),
    "blank": ("暂黑", "plain"), "hold": ("定格", "plain"),
    "time": ("开始计时", "plain"), "reset": ("归零", "ghost"),
    "pace": ("复盘", "plain"),
    "focus": ("局部精写", "plain"),
    "hands": ("双指控页", "plain"),
    "smaller": ("−", "plain"), "larger": ("＋", "plain"),
}


def layout(w,h,zoom=False,*,mode="pdf",live=False,note_sizes=None,steps=False):
    top = h-68
    compact = w<790
    r = {}
    r["hands"] = 16,h-51,76 if w>=720 else 61,36
    cursor = w-16
    widths = (88,84,84,78,68,57) if compact else (110,100,100,88,79,65)
    for key,width in zip(("start","save","open","notes","board","demo"),widths):
        if (mode=="notes" and key in ("demo","board")) or (mode=="board" and key=="notes"):
            continue
        cursor -= width
        r[key] = cursor,h-51,width,36
        cursor -= 5 if compact else 8
    text = {}
    if h > w*1.12 or w < 830:
        sh = 142 if h > 600 else 114
        card = 16,16,w-32,sh
        shelf = 16,26+sh,w-32,73
        canvas = (16,sh+110,w-32,top-sh-110)
        pw = int((w-76)*.34)
        mid = pw+42
        mw = int((w-76)*.34)
        last = mid+mw+16
        rw = w-last-28
        header = 28,sh-20,pw
        thumb = 28,27,pw,sh-51
        text["timer"] = (last,sh-19,rw,30)
        text["hint"] = None
        r.update(pages=(mid,sh-19,mw,32),
                 prev=(mid,round(sh/2)+1,(mw-6)//2,32),
                 next=(mid+(mw-6)//2+6,round(sh/2)+1,(mw-6)//2,32),
                 blank=(mid,24,mw,32),
                 time=(last,round(sh/2)+1,rw,32), reset=(last,24,(rw-6)//2,32),
                 pace=(last+(rw-6)//2+6,24,(rw-6)//2,32))
    else:
        sw = max(206,min(278,round(w*.221)))
        sx = w-16-sw
        card = sx,16,sw,top-16
        shelf = 16,16,sx-30,73
        canvas = 16,101,sx-30,top-101
        ax,aw = sx+13,sw-26
        header = ax,top-37,aw
        th = max(62,min(round(aw*.68),top-353))
        ty = top-39-th
        thumb = ax,ty,aw,th
        r.update(pages=(ax,ty-44,aw,38),
                 prev=(ax,ty-87,(aw-6)//2,38),
                 next=(ax+(aw-6)//2+6,ty-87,(aw-6)//2,38),
                 blank=(ax,31,aw,40), time=(ax,86,aw-102,36),
                 reset=(ax+aw-100,86,46,36),pace=(ax+aw-52,86,52,36))
        text["timer"] = (ax,125,aw,40)
        text["hint"] = (ax,173,aw,32) if ty-87 > 212 else None
        if ty-87 > 262:
            r["marked"] = ax,ty-135,aw,36
    x,y,row = header
    if not steps:
        r["focus"] = x+row-77,y,77,32
    if zoom:
        r["smaller"] = x,y,31,32
        r["larger"] = x+65,y,31,32
        text["factor"] = x+31,y,34,32
    elif mode=="notes":
        text["peek"] = x,y,row-80,32
    else:
        r["steps"] = x,y,row-83,32
        if steps:
            text["public"] = x+row-80,y,80,32
            r.update(SV.row(shelf,live))
    x,y,bw,bh = r["blank"]
    r["hold"] = x,y,(bw-6)//2,bh
    r["blank"] = x+(bw-6)//2+6,y,(bw-6)//2,bh
    (bw,bh), frames = T.grid(T.MARKS, shelf[2], max_cell=68)
    reference,ink = None,canvas
    if mode=="notes" and not zoom:
        if live:
            reference = thumb
        else:
            reference,ink = Notes.split(canvas,note_sizes)
    return dict(controls=r,text=text,card=card,shelf=shelf,canvas=canvas,thumb=thumb,
                reference=reference,ink=ink,mode=mode,live=live,note_sizes=note_sizes,steps=steps,
                toolbar=(frames,round(shelf[0]+(shelf[2]-bw)/2),shelf[1]))


class MDPStageButton(A.NSButton):
    def isFlipped(self):
        return False

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, dirty):
        T.draw_item(self)


class MDPStageWindow(A.NSWindow):
    def sendEvent_(self, event):
        if (event.type() == A.NSEventTypeKeyDown and getattr(self,"owner",None)
                and not (event.modifierFlags() & (A.NSEventModifierFlagControl |
                         A.NSEventModifierFlagOption | A.NSEventModifierFlagCommand))
                and self.owner.key(int(event.keyCode()),bool(event.isARepeat()))):
            return
        objc.super(MDPStageWindow,self).sendEvent_(event)


class MDPStageWorkspace(A.NSView):
    def isOpaque(self):
        return True

    def drawRect_(self, dirty):
        ctl = getattr(self,"owner",None)
        night = C.dark()
        C.rgb(0x191A20 if night else 0xF1F2F7).setFill()
        A.NSRectFill(self.bounds())
        if not ctl or not ctl.geometry:
            return
        w,h = self.bounds().size
        g = ctl.geometry
        card = C.rgb(0x272931 if night else 0xFFFFFF)
        edge = C.rgb(0xA7A8BD,.16)
        quiet = A.NSColor.secondaryLabelColor()
        for k in ("card","shelf"):
            C.box(C.R(*g[k]),15,card,edge)
        x,y,cw,ch = g["canvas"]
        C.box(C.R(x,y,cw,ch),14,C.rgb(0x15171C if night else 0x222632))
        accent = C.rgb(0xF45E4A if ctl.live else ACCENT)
        edge_x = g["controls"]["hands"][2]+27
        title_end = min(g["controls"][k][0] for k in ("demo","board","notes","open")
                        if k in g["controls"] and not ctl.controls[k].isHidden())-6
        title = ("•  " if ctl.deck.dirty or ctl.public_page().steps.dirty else "")+ctl.deck.title
        C.text(title,C.R(edge_x,h-34,title_end-edge_x,23),16,bold=True)
        C.text(ctl.status(),C.R(edge_x,h-54,title_end-edge_x,20),11.5,
               color=accent if ctl.live and not night else quiet)
        text = g["text"]
        following = O.neighbor(ctl.deck,1)
        upcoming = following is not None
        caption = (f"下一页  {following+1:02d}" if upcoming else
                   "加一页" if ctl.can_append() else "已到最后一页")
        linked = bool(ctl.deck.personal and ctl.live and not ctl.focus.active)
        if linked:
            caption = "本页原稿"
        if ctl.focus.active:
            C.text(f"{ctl.focus.level}×",C.R(*text["factor"]),13,bold=True,mono=True,align="center")
        elif "public" in text:
            C.text("恢复后" if ctl.held or ctl.blank else "观众预览",C.R(*text["public"]),12,
                   bold=True,align="center")
            SV.instruction(ctl,g["shelf"])
        elif "peek" in text:
            C.text(caption,C.R(*text["peek"]),12,bold=True)
        if not upcoming and not ctl.focus.active and not linked and not ctl.cues.active:
            C.box(C.R(*g["thumb"]),8,C.rgb(0x8D8FA8,.09))
            C.symbol("plus.rectangle" if ctl.can_append() else "checkmark.circle",
                     C.R(*g["thumb"]),28,quiet)
        value,warning = ctl.pace.display(ctl.clock.elapsed())
        color = (A.NSColor.systemRedColor() if warning=="late" else
                 A.NSColor.systemOrangeColor() if warning=="soon" else None)
        C.text(value,C.R(*text["timer"]),18 if len(value)>8 else 22 if ctl.pace.minutes else 24,
               color=color,bold=True,mono=True,align="center")
        if text["hint"]:
            tip = (("双指移动  ·  捏合缩小" if ctl.focus.active else "双指翻页  ·  张开放大")
                   if ctl.hands.active else "← → 分步    翻页键换页" if ctl.cues.active else
                   "个人笔记不投屏" if ctl.deck.personal else
                   "拖动小图定位  ·  观众看整页" if ctl.focus.active else "← → 翻页    Esc 结束放映")
            C.text(tip,C.R(*text["hint"]),11,color=quiet,align="center")
        if "marked" in g["controls"]:
            x,y,w,_ = g["controls"]["marked"]
            pos,count = O.position(ctl.deck)
            C.box(C.R(x+3,y-13,w-6,4),2,C.rgb(0x8D8FA8,.18))
            C.box(C.R(x+3,y-13,max(4,(w-6)*(pos+1)/count),4),2,
                  C.rgb(0x9A91FF if night else ACCENT))


class MDPStagePage(A.NSView):
    @objc.python_method
    def setup(self, owner, role):
        self.owner,self.role,self.cache = owner,role,D.PageCache()
        self.setAccessibilityLabel_({"stage":"当前页，按住并移动来批注",
                                     "reference":"本页原稿与公开批注",
                                     "audience":"观众屏", "thumb":"下一页预览"}[role])
        return self

    @objc.python_method
    def page_index(self,deck):
        if self.role=="thumb" and not self.owner.focus.active and not self.owner.cues.active:
            target = O.neighbor(deck,1)
            return target if target is not None else len(deck)
        return deck.index

    @objc.python_method
    def content(self):
        if self.role=="audience":
            return self.owner.output()
        if self.role=="reference":
            return self.owner.public_page()
        return self.owner.deck

    @objc.python_method
    def paper(self):
        deck = self.content()
        index = self.page_index(deck)
        if index >= len(deck):
            return None
        size = tuple(self.bounds().size)
        base = D.fit(deck.sizes[index],(0,0,*size))
        if self.role!="stage":
            return base
        focus = self.owner.focus
        return F.projection(base,size,focus.level,focus.center)

    def drawRect_(self, dirty):
        ctl = getattr(self,"owner",None)
        output = self.role == "audience"
        if output:
            A.NSColor.blackColor().setFill()
            A.NSRectFill(self.bounds())
            if not ctl or not ctl.live or ctl.blank:
                return
        if not ctl:
            return
        area = self.paper()
        if not area:
            return
        scale = self.window().backingScaleFactor() if self.window() else 1.
        deck = self.content()
        index = self.page_index(deck)
        ctx = A.NSGraphicsContext.currentContext().CGContext()
        zoom = self.role=="stage" and ctl.focus.active
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextClipToRect(ctx,self.bounds())
            preview = self.role=="thumb" and ctl.cues.active
            hidden = SV.pending(deck,index) if output or preview else ()
            Q.CGContextSaveGState(ctx)
            try:
                if hidden:
                    SV.clip_uncovered(ctx,area,hidden)
                self.cache.draw(ctx,deck,index,area,scale,
                                live=self.role=="stage" or (output and deck is ctl.public_page()),
                                viewport=tuple(self.bounds().size) if zoom else None,
                                navigating=zoom and ctl.focus.tracking)
            finally:
                Q.CGContextRestoreGState(ctx)
            if hidden:
                SV.opaque(ctx,area,hidden)
            if self.role in ("stage","reference") and not deck.personal:
                SV.presenter(ctx,area,deck.steps.pages[index],ctl.cues,ctl.live)
            if self.role=="stage":
                ctl.bar.selection.draw(ctx,self.cache.renderer,area)
            if self.role=="thumb" and ctl.focus.active:
                stage = ctl.stage
                viewport = F.locator(stage.paper(),tuple(stage.bounds().size),area)
                _outline(ctx,area,viewport)
        finally:
            Q.CGContextRestoreGState(ctx)
        if self.role=="stage" and ctl.hands.hint:
            ctl.hands.draw_hint(self.bounds())
        elif self.role == "stage" and ctl.deck.board.notice:
            w,h = self.bounds().size
            width = min(w-10,330)
            box = C.R((w-width)/2,h/2-21,width,42)
            C.box(box,10,C.rgb(0x1B1E27,.92))
            C.text(ctl.deck.board.notice,box,12,color=C.rgb(0xFFFFFF),align="center")

    def acceptsFirstMouse_(self, event):
        return self.role in ("stage","thumb")

    def mouseDown_(self, event):
        if self.role == "stage" and self.owner:
            self.owner.input("begin", event)
        elif self.role=="thumb" and self.owner and self.owner.focus.active:
            self.owner.navigate("begin",event)
        elif self.role=="thumb" and self.owner and not self.owner.cues.active and event.clickCount()==1:
            self.owner.performAction_(self.owner.controls["next"])
        elif self.role == "audience" and self.owner and event.clickCount() == 2:
            self.owner.stop()

    def mouseDragged_(self, event):
        if self.role == "stage" and self.owner:
            self.owner.input("move", event)
        elif self.role=="thumb" and self.owner and self.owner.focus.active:
            self.owner.navigate("move",event)

    def tabletPoint_(self, event):
        if self.role == "stage" and self.owner:
            self.owner.input("pressure",event)

    def mouseUp_(self, event):
        if self.role == "stage" and self.owner:
            self.owner.input("end", event)
        elif self.role=="thumb" and self.owner and self.owner.focus.active:
            self.owner.navigate("end",event)


def _outline(ctx,paper,frame):
    """The translucent guide exists only on the presenter's navigation tile."""
    Q.CGContextClipToRect(ctx,Q.CGRectMake(*paper))
    Q.CGContextSetRGBFillColor(ctx,.018,.023,.078,.5)
    Q.CGContextBeginPath(ctx)
    Q.CGContextAddRect(ctx,Q.CGRectMake(*paper))
    Q.CGContextAddRect(ctx,Q.CGRectMake(*frame))
    Q.CGContextEOFillPath(ctx)
    for width,rgb in ((3.8,(1.,1.,1.)),(2.,(.34,.25,.87))):
        Q.CGContextSetRGBStrokeColor(ctx,*rgb,1.)
        Q.CGContextSetLineWidth(ctx,width)
        Q.CGContextStrokeRect(ctx,Q.CGRectMake(*frame))


def presenter():
    styles = (A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable |
              A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskResizable)
    win = MDPStageWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        C.R(0,0,*SIZE), styles, A.NSBackingStoreBuffered, False)
    win.setTitle_("双屏演示  ·  TouchStage")
    win.setContentMinSize_(A.NSMakeSize(*MIN_SIZE))
    win.setReleasedWhenClosed_(False)
    win.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenNone)
    win.setTabbingMode_(A.NSWindowTabbingModeDisallowed)
    return win


def audience():
    flags = A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        C.R(0,0,640,360),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_("观众屏")
    win.setOpaque_(True)
    win.setBackgroundColor_(A.NSColor.blackColor())
    win.setReleasedWhenClosed_(False)
    win.setHasShadow_(False)
    win.setHidesOnDeactivate_(False)
    win.setLevel_(A.NSMainMenuWindowLevel+1)
    win.setCollectionBehavior_(A.NSWindowCollectionBehaviorMoveToActiveSpace |
                               A.NSWindowCollectionBehaviorFullScreenAuxiliary)
    return win
