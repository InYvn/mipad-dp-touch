"""Off-screen-renderable input check controls and the key tablet exercise window."""
import AppKit as A
import objc
import Quartz as Q

import dptouch_input_check as C
from dptouch_surface_ui import R,_text,_box,_color,action


W,H = 556,478
BLUE,GREEN,ORANGE = 0x216CDC,0x088176,0xB7581A
ACCENT = {C.GRID:BLUE,C.PAIR:GREEN,C.PEN:0x7453BF}
DESCRIBE = {
    C.GRID: ("依次轻点平板上的九个靶心。","分开检查接口落点和窗口实际收到的点击。"),
    C.PAIR: ("分开两根手指，同时轻按一秒。","查看同时出现的触点数和持续时间。"),
    C.PEN: ("在空白区轻写、慢写，再逐渐加重。","检查软件收到的压感变化，不需要用力。"),
}


def _dot(x,y,r,color,edge=None,width=1):
    p = A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r,y-r,r*2,r*2))
    color.setFill()
    p.fill()
    if edge:
        edge.setStroke()
        p.setLineWidth_(width)
        p.stroke()


def _icon(task,x,y):
    tone = ACCENT[task]
    _box(R(x-29,y-29,58,58),14,_color(tone,.11))
    if task==C.GRID:
        for i in (-12,0,12):
            for j in (-12,0,12):
                _dot(x+i,y+j,3,_color(tone,.86))
        _dot(x,y,6,_color(tone,.08),_color(tone),1.5)
    elif task==C.PAIR:
        for k in (-1,1):
            _dot(x+k*9,y+k*6,9,_color(tone,.15),_color(tone),1.5)
            _dot(x+k*9,y+k*6,4,_color(tone))
    else:
        for k,h in enumerate((8,14,24,32,19,14)):
            _box(R(x-18+k*6.6,y-h/2,4.2,h),2,_color(tone,.55+.09*k))


def _row(task,i):
    return 287-102*i


class MDPCheckSummary(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        if not hasattr(self,"picture"):
            return
        label,tip,rows,note = self.picture
        dim = A.NSColor.secondaryLabelColor()
        _text("检查平板输入",R(21,H-48,210,32),19,bold=True)
        _text(label,R(228,H-46,W-251,27),12.5,fg=dim,align="right")
        _text(tip,R(22,H-79,W-44,26),12.5,fg=dim)
        for i,(task,result,reason) in enumerate(rows):
            y = _row(task,i)
            _box(R(19,y,W-38,93),14,_color(0x8699B8,.075),_color(0x7790AA,.17))
            _icon(task,64,y+46)
            primary,secondary = DESCRIBE[task]
            if result:
                primary,secondary = result.detail,result.advice
            elif reason:
                secondary = reason
            _text(C.NAMES[task],R(109,y+60,110,24),14,bold=True)
            if result:
                tone = GREEN if result.complete else ORANGE
                _box(R(205,y+61,198,22),7,_color(tone,.13))
                _text(result.title,R(209,y+61,190,22),12,bold=True,align="center")
            _text(primary,R(109,y+34,326,24),12.5)
            _text(secondary,R(109,y+11,331,22),12,fg=dim)
        _text(note,R(22,43,W-40,28),12,fg=dim)


def make_panel(owner):
    flags = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_("触控检查")
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setFloatingPanel_(True)
    win.setDelegate_(owner)
    view = MDPCheckSummary.alloc().initWithFrame_(R(0,0,W,H))
    win.setContentView_(view)
    buttons = {task:action(view,owner,R(W-117,_row(task,i)+29,85,36),task,"checkAction:")
               for i,task in enumerate(C.NAMES)}
    for key,x,w in (("clear",19,90),("copy",115,107),("apply",W-108,89)):
        buttons[key] = action(view,owner,R(x,10,w,34),key,"checkAction:")
    return win,view,buttons


class MDPCheckWindow(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self,sender):
        if self.delegate():
            self.delegate().finish(False)

    def keyDown_(self,event):
        if event.keyCode()==53:
            self.cancelOperation_(None)
        else:
            objc.super(MDPCheckWindow,self).keyDown_(event)


def _targets(e,w,h):
    n = len(e.raw)
    for i,(x,b) in enumerate(e.targets):
        y = h-b
        radius = 26 if i==n else 16
        tone = GREEN if i<n else BLUE
        if i==n:
            _dot(x,y,38,_color(tone,.09),_color(tone,.43),1.)
        _dot(x,y,radius,_color(tone,1. if i==n else .05),_color(tone,.5),1.)
        if i>=n:
            fg = _color(0xFFFFFF) if i==n else A.NSColor.secondaryLabelColor()
            _text(str(i+1),R(x-17,y-14,34,28),17 if i==n else 13,fg=fg,bold=True,align="center")
    for j,p in enumerate(e.raw):
        x,b = e.position(p)
        x,y = max(5,min(w-5,x)),max(5,min(h-5,h-b))
        a,t = e.targets[j]
        if abs(x-a)+abs(y-(h-t))>14:
            path = A.NSBezierPath.bezierPath()
            path.moveToPoint_((a,h-t))
            path.lineToPoint_((x,y))
            path.setLineWidth_(1.6)
            _color(ORANGE,.66).setStroke()
            path.stroke()
        _dot(x,y,4.2,_color(0xFF892D),_color(0xFFFFFF),1.)
    for x,y in e.window_points:
        _dot(x,h-y,9,_color(BLUE,.035),_color(0x3484F4),2.3)
    text = ("已收到九个落点，点「查看结果」核对。" if e.complete else
            e.message or f"用手指轻点 {n+1} 号靶心，抬起再继续。")
    _text(text,R(12,36,w-24,25),14,bold=True,align="center")
    _dot(w/2-150,19,4.2,_color(0xFF892D))
    _text(f"接口落点  {n} / 9",R(w/2-135,7,115,25),13)
    _dot(w/2-19,19,6,_color(BLUE,.035),_color(0x3484F4),2.2)
    _text(f"窗口点击  {e.clicks} 次（含鼠标）",R(w/2-5,7,187,25),13)


def _pair(e,w,h):
    r = min(94.,w*.128,h*.14)
    for sign in (-1,1):
        x = w/2+sign*r*1.3
        _dot(x,h/2,r,_color(GREEN,.06),_color(GREEN,.31),2.)
        _dot(x,h/2,r*.72,_color(GREEN,.09),_color(GREEN,.41),1.)
        _dot(x,h/2,15,_color(GREEN,.30))
    label = "已收到持续双指，抬手后查看结果。" if e.complete else "两根手指分开，同时轻按一秒再抬起。"
    _text(label,R(10,h/2+r+20,w-20,34),17,bold=True,align="center")
    x = (w-282)/2
    _box(R(x,h/2-r-38,282,8),4,_color(GREEN,.16))
    length = min(1.,e.hold/C.HOLD)*282
    if length>1:
        _box(R(x,h/2-r-38,length,8),4,_color(GREEN))
    _text(f"最多收到 {e.peak} 点    ·    最长 {e.hold:.2f} 秒",
          R(10,h/2-r-89,w-20,36),16,bold=True,align="center")
    _text("只检查触点，系统手势仍按原设置工作。",R(10,15,w-20,31),12.5,
          fg=A.NSColor.secondaryLabelColor(),align="center")


def _pen(e,w,h):
    ctx = A.NSGraphicsContext.currentContext().CGContext()
    tone = ACCENT[C.PEN]
    if not e.samples:
        _text("在这里轻写一笔",R(0,h/2,w,37),25,bold=True,align="center")
        _text("从轻到重慢慢画，无需用力按压。",R(0,h/2-38,w,30),15,align="center",
              fg=A.NSColor.secondaryLabelColor())
    if e.trail:
        Q.CGContextSaveGState(ctx)
        Q.CGContextClipToRect(ctx,((16,75),(w-32,h-139)))
        Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
        Q.CGContextSetRGBStrokeColor(ctx,.39,.31,.83,.91)
        prev = None
        for sample in e.trail:
            if sample:
                x,y,p = sample
                Q.CGContextSetLineWidth(ctx,1.7+14*p)
                a,b = prev[:2] if prev else (x-.01,y)
                Q.CGContextMoveToPoint(ctx,a,h-b)
                Q.CGContextAddLineToPoint(ctx,x,h-y)
                Q.CGContextStrokePath(ctx)
            prev = sample
        Q.CGContextRestoreGState(ctx)
    caption = f"输出 {e.low:.0%}–{e.high:.0%}" if e.samples else "等待专业笔"
    _text(caption,R(22,19,162,37),14,bold=True)
    span = min(110,(w-202)/3)
    for i,label in enumerate(("轻","中","重")):
        x = w-19-(3-i)*span
        _box(R(x,20,span-7,34),9,_color(tone,1. if i in e.levels else .10))
        _text(label,R(x,20,span-7,34),13,bold=True,align="center",
              fg=_color(0xFFFFFF) if i in e.levels else A.NSColor.secondaryLabelColor())


class MDPCheckArea(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def mouseDown_(self,event):
        self.window().delegate().reading("down",event)

    def mouseDragged_(self,event):
        self.window().delegate().reading("drag",event)

    def mouseUp_(self,event):
        self.window().delegate().reading("up",event)

    def tabletPoint_(self,event):
        self.window().delegate().reading("pressure",event)

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        e = self.exercise
        if not e:
            return
        w,h = self.bounds().size
        _box(R(15,66,w-30,h-124),18,_color(0x759AC0,.045),_color(0x759AC0,.19))
        _text(C.NAMES[e.task],R(22,h-45,130,30),17,bold=True)
        if w>=542:
            _text("Esc 取消",R(154,h-45,100,30),12,fg=A.NSColor.secondaryLabelColor())
        {C.GRID:_targets,C.PAIR:_pair,C.PEN:_pen}[e.task](e,w,h)
        for i,x,y in e.contacts:
            tone = (BLUE,GREEN,ORANGE,0x7453BF)[i%4]
            _dot(x,h-y,21,_color(tone,.19),_color(tone,.85),2.)
            _dot(x,h-y,7,_color(tone))


def make_area(owner,exercise):
    x,y,w,h = exercise.source.screen.visible
    win = MDPCheckWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        R(x,y,w,h),A.NSWindowStyleMaskBorderless,A.NSBackingStoreBuffered,False)
    win.setTitle_("触控检查 · "+C.NAMES[exercise.task])
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setHasShadow_(False)
    win.setLevel_(A.NSFloatingWindowLevel+2)
    win.setDelegate_(owner)
    win.setFrame_display_(R(x,y,w,h),False)
    view = MDPCheckArea.alloc().initWithFrame_(R(0,0,w,h))
    view.exercise = exercise
    win.setContentView_(view)
    buttons = {}
    for key,title,dx,width in (("cancel","取消",284,68),("retry","重来",210,75),
                               ("apply","查看结果",129,110)):
        b = buttons[key] = action(view,owner,R(w-dx,h-47,width,35),key,"areaAction:")
        b.update_label(title,True)
    return win,view,buttons
