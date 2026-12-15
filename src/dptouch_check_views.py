"""Off-screen-renderable input check controls and the key tablet exercise window."""
import AppKit as A
import objc
import Quartz as Q

import dptouch_input_check as C
from dptouch_surface_ui import R,_text,_box,_color,action


W,H = 602,574
BLUE,GREEN,ORANGE = 0x216CDC,0x088176,0xB7581A
ACCENT = {C.GRID:BLUE,C.LINE:0xDF7523,C.PAIR:GREEN,C.SPREAD:0x0987AC,C.PEN:0x7453BF}
DESCRIBE = {
    C.GRID: ("依次轻点平板上的九个靶心。","分开检查接口落点和窗口实际收到的点击。"),
    C.LINE: ("一笔连过六个圆，不要抬手。","对照接口轨迹与窗口拖动，查看分段与大跨度。"),
    C.PAIR: ("分开两根手指，同时轻按一秒。","查看同时出现的触点数和持续时间。"),
    C.SPREAD: ("在平板屏幕分开两指，再收拢。","只检查屏幕触点间距，系统手势仍会生效。"),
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


def _stroke(points,color,thickness):
    path = A.NSBezierPath.bezierPath()
    start = True
    for p in points:
        if p is None:
            start = True
        elif start:
            path.moveToPoint_(p)
            start = False
        else:
            path.lineToPoint_(p)
    path.setLineWidth_(thickness)
    path.setLineCapStyle_(A.NSLineCapStyleRound)
    path.setLineJoinStyle_(A.NSLineJoinStyleRound)
    color.setStroke()
    path.stroke()


def _icon(task,x,y):
    tone = ACCENT[task]
    _box(R(x-29,y-29,58,58),14,_color(tone,.11))
    if task==C.GRID:
        for i in (-12,0,12):
            for j in (-12,0,12):
                _dot(x+i,y+j,3,_color(tone,.86))
        _dot(x,y,6,_color(tone,.08),_color(tone),1.5)
    elif task==C.LINE:
        points = [(x+a,y+b) for a,b in ((-12,12),(12,12),(12,0),(-12,0),(-12,-12),(12,-12))]
        _stroke(points,_color(tone,.66),2.4)
        for p in points:
            _dot(*p,3,_color(tone))
    elif task==C.PAIR:
        for k in (-1,1):
            _dot(x+k*9,y+k*6,9,_color(tone,.15),_color(tone),1.5)
            _dot(x+k*9,y+k*6,4,_color(tone))
    elif task==C.SPREAD:
        for k in (1,-1):
            _dot(x+k*6,y,4.5,_color(tone))
            _stroke(((x+k*14,y+6),(x+k*20,y),(x+k*14,y-6)),_color(tone),2.2)
    else:
        for k,h in enumerate((8,14,24,32,19,14)):
            _box(R(x-18+k*6.6,y-h/2,4.2,h),2,_color(tone,.55+.09*k))


def _row(task,i):
    return H-166-82*i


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
            _box(R(19,y,W-38,76),14,_color(0x8699B8,.075),_color(0x7790AA,.17))
            _icon(task,63,y+38)
            primary,secondary = DESCRIBE[task]
            if result:
                primary,secondary = result.detail,result.advice
            elif reason:
                secondary = reason
            _text(C.NAMES[task],R(109,y+48,110,24),14,bold=True)
            if result:
                tone = GREEN if result.complete else ORANGE
                _box(R(210,y+49,178,22),7,_color(tone,.13))
                _text(result.title,R(214,y+49,170,22),12,bold=True,align="center")
            _text(primary,R(109,y+26,368,23),12.5)
            _text(secondary,R(109,y+5,373,22),12,fg=dim)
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
    buttons = {task:action(view,owner,R(W-117,_row(task,i)+20,85,36),task,"checkAction:")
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


def _line(e,w,h):
    model = e.motion
    a,b = model.sensor,model.window
    orange,blue = 0xF48624,0x2786F5
    route = [(x,h-y) for x,y in model.goals]
    _stroke(route,_color(0x87A0BF,.14),26)
    _stroke(route,_color(0x87A0BF,.36),2.)
    for i,(x,y) in enumerate(route):
        fg = GREEN if i<a.reached else BLUE
        active = i==a.reached
        radius = model.radius if active else 22
        _dot(x,y,radius,_color(fg,.95 if active else .12),_color(fg,.7),1.6)
        color = _color(0xFFFFFF) if active else A.NSColor.labelColor()
        if i>=a.reached:
            _text(str(i+1),R(x-14,y-15,28,30),18,fg=color,bold=True,align="center")
        else:
            # Visited labels sit outside the two trails so the user can see
            # whether they also pass through each corner.
            u = x-33 if i in (0,3,4) else x+33
            _dot(u,y,10,_color(GREEN))
            _text(str(i+1),R(u-9,y-10,18,20),11,fg=_color(0xFFFFFF),bold=True,align="center")
    for trail,tone,width in ((a,orange,7.),(b,blue,2.55)):
        _stroke(((p[0],h-p[1]) if p else None for p in trail.points),_color(tone,.80),width)
        for ends in trail.flags:
            for (x,y) in ends:
                _dot(x,h-y,9 if trail==a else 6,_color(tone,.15),_color(tone),2.2)
        if trail.last:
            _dot(trail.last[0],h-trail.last[1],6 if trail==a else 4,_color(tone))
    label = "从 1 开始，单指慢划到 6。小圆环标记分段处。"
    if model.overflow:
        label = "样本未收全，请点「重来」慢划一次。"
    elif a.done:
        label = "已到终点，抬手后点「查看结果」。"
    elif model.extra:
        label = "检测到额外触点，请移开手掌后点「重来」。"
    elif a.reached:
        label = f"沿引导线划到 {a.reached+1} 号圆。小圆环标记分段处。"
    _text(label,R(15,34,w-30,27),14,bold=True,align="center")
    for i,(trail,name,tone) in enumerate(((a,"接口",orange),(b,"窗口",blue))):
        x = w/2-157+i*167
        _stroke(((x,19),(x+19,19)),_color(tone,.9),5 if not i else 3)
        _text(f"{name}  {trail.reached}/6  ·  {trail.sections} 段",R(x+28,6,139,26),13)


def _spread(e,w,h):
    model = e.motion
    tone = GREEN if e.complete else ACCENT[C.SPREAD]
    cx,cy = w/2,h/2
    phase = model.phase
    label = ("两指放在内圈，同时按住。","保持接触，沿箭头向外分开。",
             "不要抬手，再向内收拢。","开合完成，抬手后查看结果。")[phase]
    if model.overflow:
        label = "样本未收全，请点「重来」慢试一次。"
    elif not phase and model.breaks:
        label = "请从两个内圈重新开始。"
    _text(label,R(15,h-116,w-30,38),18,bold=True,align="center")
    span = model.span
    for i,title in enumerate(("落位","分开","收拢")):
        x = cx+(i-1)*91
        lit = phase>i
        _box(R(x-42,cy-(h/2-66)*.69-15,84,30),10,_color(tone,.97 if lit else .105))
        _text(title,R(x-42,cy-(h/2-66)*.69-15,84,30),13,bold=True,
              fg=_color(0xFFFFFF) if lit else A.NSColor.secondaryLabelColor(),align="center")
    _stroke(((cx-span*.90,cy),(cx+span*.90,cy)),_color(tone,.2),2.4)
    for side in (-1,1):
        for i,k in enumerate((.5,.91)):
            x = cx+side*span*k
            target = (phase==1)==bool(i)
            r = min(32.,span*.155)*(1.1 if target else .78)
            _dot(x,cy,r,_color(tone,.21 if target else .07),_color(tone,.78 if target else .28),2.)
            _dot(x,cy,6,_color(tone,.7 if target else .21))
        if not model.done:
            x = cx+side*span*.713
            d = -side if phase==2 else side
            _stroke(((x-d*4,cy+8),(x+d*4,cy),(x-d*4,cy-8)),_color(tone),2.6)
    ratio = f"{model.ratio:.2f}×" if model.ratio else "—"
    _text(ratio,R(cx-47,cy-19,94,38),18,bold=True,align="center")
    _text(model.detail,R(12,34,w-24,27),14,bold=True,align="center")
    _text("只检查平板屏幕，两指开合仍可能触发系统手势。",R(10,7,w-20,25),12.5,
          fg=A.NSColor.secondaryLabelColor(),align="center")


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
        {C.GRID:_targets,C.LINE:_line,C.PAIR:_pair,C.SPREAD:_spread,C.PEN:_pen}[e.task](e,w,h)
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
