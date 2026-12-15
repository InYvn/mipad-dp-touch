"""Vector test cards on a dedicated tablet surface and an independent Mac view."""
from functools import lru_cache
import time

import AppKit as A
import objc
import Quartz as Q

import dptouch_picture as P
from dptouch_surface_ui import R,_text as text,_box as box,_color as color,action

W,H = 838,560
NAVY,WHITE,BLUE,GRAY = 0x11213A,0xFFFFFF,0x2868D7,0x869AB8
AQUA,YELLOW,PINK = 0x4EDCCC,0xFFD677,0xFF857F
SUBTLE = 0x8892A2
GRID = 0x38506A
PREVIEW = (20,198,462,240)


def _fill(rect,value):
    color(value).setFill()
    A.NSRectFill(rect)


def _circle(x,y,r,value,width=0):
    shape = A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r,y-r,2*r,2*r))
    if width:
        color(value).setStroke()
        shape.setLineWidth_(width)
        shape.stroke()
    else:
        color(value).setFill()
        shape.fill()


def _edges(w,h,actual):
    _fill(R(0,0,w,h),NAVY)
    m = min(w,h)
    s = max(1,round(m/230))
    # Insets here are equal distances on all four sides, not percentages of each dimension.
    for pct,value in ((.03,GRAY),(.08,GRID)):
        d = round(m*pct)+.5
        edge = A.NSBezierPath.bezierPathWithRect_(R(d,d,w-d*2,h-d*2))
        color(value).setStroke()
        edge.setLineWidth_(1)
        edge.stroke()
    _fill(R(w//2,0,1,h),GRID)
    _fill(R(0,h//2,w,1),GRID)
    for i,value in enumerate((AQUA,YELLOW,PINK,0x7CACFF)):
        x = (0,w-s)[i in (1,2)]
        y = (0,h-s)[i in (0,1)]
        _fill(R(0 if not x else w/2,y,w/2,s),value)
        _fill(R(x,0 if not y else h/2,s,h/2),value)
        size = max(15,min(44,round(m*.056)))
        dx,dy = (1,-1)[bool(x)],(1,-1)[bool(y)]
        a = w if x else 0
        b = h if y else 0
        cx,cy = a+dx*.135*m,b+dy*.135*m
        text(str(i+1),R(cx-size,cy-size,size*2,size*2),size,
             bold=True,align="center",fg=color(value))
        for d in (.18,.23,.28,.33,.38,.43):
            _fill(R(a+dx*round(d*m),b if not y else h-s*4,s,4*s),value)
            _fill(R(a if not x else w-s*4,b+dy*round(d*m),4*s,s),value)
    for radius,stroke in ((.35,WHITE),(.24,GRID),(.129,AQUA)):
        _circle(w/2,h/2,radius*m,stroke,max(1,s/2))
    _circle(w/2,h/2,min(m*.046,18),NAVY)
    _circle(w/2,h/2,min(m*.018,8),AQUA)
    size = max(11,min(24,m*.031))
    caption = f"{int(w)} × {int(h)} pt" if actual else "边界示意"
    for label,y in (("DP-IN",h/2+.175*m),(caption,h/2-.176*m)):
        text(label,R(0,y-size,w,size*2),size,fg=color(WHITE),bold=True,align="center")


@lru_cache(maxsize=32)
def _stripes(x,y,w,h,n,vertical,scale):
    # All edges lie on backing pixel boundaries. Only fill the black runs.
    return tuple(R((x+(i if vertical else 0))/scale,(y+(0 if vertical else i))/scale,
                   min(n,w-i)/scale if vertical else w/scale,
                   h/scale if vertical else min(n,h-i)/scale)
                 for i in range(0,w if vertical else h,2*n))


def _detail(w,h,scale):
    _fill(R(0,0,w,h),WHITE)
    pw,ph = round(w*scale),round(h*scale)
    spacing = min(600,pw//5)
    height = min(420,ph//6)
    ctx = A.NSGraphicsContext.currentContext().CGContext()
    Q.CGContextSaveGState(ctx)
    try:
        Q.CGContextSetShouldAntialias(ctx,False)
        Q.CGContextSetRGBFillColor(ctx,0,0,0,1)
        for i in range(4):
            x = (pw-spacing*4)//2+i*spacing+spacing//16
            for vertical,y in ((False,ph//2+ph//12),(True,ph//2+ph//10+height)):
                runs = _stripes(x,y,spacing*7//8,height,i+1,vertical,scale)
                Q.CGContextFillRects(ctx,runs,len(runs))
    finally:
        Q.CGContextRestoreGState(ctx)
    for i in range(4):
        x = ((pw-spacing*4)//2+i*spacing)/scale
        text(f"{i+1} px",R(x,h*.482,spacing/scale,h*.092),min(18,max(11,h*.03)),
             fg=color(NAVY),bold=True,align="center")
    _fill(R(0,0,w,h*.46),0xEBF1F9)
    for i,(size,shade) in enumerate(((10,0),(12,0),(14,0x0055B8),(18,0xBB203F))):
        y = h*.23+min(34,h*.098)*(1.5-i)
        text(f"{size} pt    小米平板   清晰度   AaBb  1Il  0123456789",
             R(0,y-13,w,26),size,fg=color(shade),align="center")


def _levels(w,h):
    _fill(R(0,0,w,h),0x182434)
    size = min(17,max(10,h*.032))
    for top in (True,False):
        samples = (0,2,4,8,12,16,24,32) if top else (223,231,239,243,247,251,253,255)
        y = h*.74 if top else 0
        for i,v in enumerate(samples):
            x = round(i*w/8)
            width = round((i+1)*w/8)-x
            _fill(R(x,y,width,h*.26),v*0x010101)
            text(str(v),R(x,h*.64 if top else h*.26,width,h*.1),size,align="center",fg=color(WHITE))
    for i,value in enumerate((0xDD3449,0xFF9430,0xF9CF3A,0x19B673,0x13BDDB,0x2258DD,0xAC3FCA)):
        _fill(R(round(i*w/7),.36*h,round((i+1)*w/7)-round(i*w/7),.08*h),value)
    g = A.NSGradient.alloc().initWithStartingColor_endingColor_(color(0),color(WHITE))
    g.drawInRect_angle_(R(0,h*.44,w,h*.20),0)


def _moving(w,h,elapsed):
    _fill(R(0,0,w,h),NAVY)
    m = min(w,h)
    r = min(42,max(9,m*.043))
    for i,(v,value) in enumerate(((160,AQUA),(480,YELLOW))):
        y = h*(.68 if not i else .28)
        distance = w-4*r
        _fill(R(2*r,y-.5,distance,1),GRID)
        steps = max(4,int(distance/50))
        for k in range(steps+1):
            _fill(R(2*r+distance*k/steps,y-.4*r,1,.8*r),GRAY)
        size = max(11,min(20,m*.032))
        text(f"{v} pt/s",R(0,y+1.5*r,w,2*size),size,fg=color(value),bold=True,align="center")
        x = 2*r+(P.travel(elapsed,v,distance) if elapsed is not None else distance*(.32+.36*i))
        _circle(x,y,r,value)
        _circle(x,y,r*.48,NAVY)
        _circle(x,y,r*.15,WHITE)


class MDPPictureSurface(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def mouseDown_(self,event):
        owner = getattr(self,"owner",None)
        if owner and owner.output is self and owner.area is self.window():
            owner.finish("已从平板退出。")

    def rightMouseDown_(self,event):
        self.mouseDown_(event)

    def otherMouseDown_(self,event):
        self.mouseDown_(event)

    def drawRect_(self,dirty):
        w,h = self.bounds().size
        card,solid = getattr(self,"image_state",(0,0))
        if card==0:
            _edges(w,h,getattr(self,"owner",None) is not None)
        elif card==1:
            _detail(w,h,self.window().backingScaleFactor())
        elif card==2:
            _levels(w,h)
        elif card==P.SOLID:
            _fill(self.bounds(),P.COLORS[solid][1])
        else:
            _moving(w,h,self.session.elapsed(time.monotonic()))


class MDPPicturePanel(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self,sender):
        if self.delegate():
            self.delegate().cancel()

    def keyDown_(self,event):
        if event.keyCode()==53:
            self.cancelOperation_(None)
        else:
            objc.super(MDPPicturePanel,self).keyDown_(event)


class MDPPictureSummary(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        if not getattr(self,"state",None):
            return
        card,source,a,b,live,tip,note = self.state
        dim = A.NSColor.secondaryLabelColor()
        tint = A.NSColor.controlAccentColor()
        text("画面检查",R(21,507,142,36),23,bold=True)
        text("平板正在显示" if live else "在 Mac 上预览",R(157,511,170,25),13,
             fg=tint if live else dim,bold=True)
        text(source.label() if source else "未选中独立平板",R(330,511,W-352,25),13,
             fg=dim,align="right")
        text(tip,R(22,480,W-44,23),13,fg=dim)
        box(R(15,193,472,250),9,color(SUBTLE,.21))
        title,problem,line1,line2 = P.CARDS[card]
        x = 508
        text(f"{card+1:02}   {title}",R(x,405,302,32),18,bold=True)
        for i,line in enumerate((line1,line2)):
            text(line,R(x,378-i*23,310,24),13,fg=dim)
        if card not in (P.SOLID,P.MOVE):
            msg = ("从左上角开始，按顺时针看 1 到 4。","1 px 指绘图像素。请以平板实图为准。",
                   "数字是 0 到 255 之间的灰度值。")[card]
            box(R(x,309,306,34),8,color(SUBTLE,.1))
            text(msg,R(x+8,309,292,34),12,fg=dim,align="center")
        text("本项观察",R(x,271,310,27),13,bold=True)
        text("留意"+problem,R(x+78,271,227,27),12,fg=dim,align="right")
        text("仅在平板显示时记录。关闭窗口后清空。",R(x,198,306,28),12,fg=dim)
        box(R(20,96,W-40,90),11,color(SUBTLE,.088))
        text("两次观察" if a else "本次观察",R(36,154,168,26),13,bold=True)
        for i,(name,*_) in enumerate(P.CARDS):
            text(name,R(365+88*i,154,88,26),12,bold=i==card,
                 fg=tint if i==card else dim,align="center")
        for i,(key,row) in enumerate((("A",a),("B" if a else "本次",b))):
            y = 128-i*26
            if i==0 and not a:
                text("先记录一项，再点「存为 A」留作对照。",R(36,y,338,24),12,fg=dim)
                continue
            text(key,R(36,y,38,24),12.5,bold=True)
            text(row.source.label() if row else "等待观察",R(78,y,290,24),12,fg=None if row else dim)
            for j,mark in enumerate(row.marks if row else P.EMPTY):
                tone = (dim,A.NSColor.systemGreenColor(),A.NSColor.systemOrangeColor())[mark]
                text(P.LABELS[mark] if mark else "—",R(365+88*j,y,88,24),12.5,fg=tone,
                     bold=bool(mark),align="center")
        text(note,R(22,59,W-44,28),12.5,fg=dim)


def make_panel(owner):
    w = MDPPicturePanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable,A.NSBackingStoreBuffered,False)
    w.setTitle_("画面检查")
    w.setReleasedWhenClosed_(False)
    w.setHidesOnDeactivate_(False)
    w.setDelegate_(owner)
    root = MDPPictureSummary.alloc().initWithFrame_(R(0,0,W,H))
    w.setContentView_(root)
    preview = MDPPictureSurface.alloc().initWithFrame_(R(*PREVIEW))
    root.addSubview_(preview)
    controls = {}
    def add(key,x,y,width,height=34):
        controls[key] = action(root,owner,R(x,y,width,height),key,"pictureAction:")
    for i in range(len(P.CARDS)):
        add(f"card{i}",19+162*i,448,152)
    for i in range(len(P.COLORS)):
        add(f"color{i}",507+i*52,309,48)
    add("motion",507,309,308)
    for i in range(3):
        add(f"mark{i}",507+i*104,231,100)
    for key,x,width in (("clear",19,100),("save",126,98),("copy",231,105),("done",525,110),("apply",643,176)):
        add(key,x,15,width,38)
    return w,root,preview,controls


def make_area(owner,source):
    flags = A.NSWindowStyleMaskBorderless|A.NSWindowStyleMaskNonactivatingPanel
    panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(*source.frame),flags,A.NSBackingStoreBuffered,False)
    panel.setReleasedWhenClosed_(False)
    panel.setOpaque_(True)
    panel.setHasShadow_(False)
    panel.setIgnoresMouseEvents_(True)
    panel.setHidesOnDeactivate_(True)
    panel.setLevel_(A.NSMainMenuWindowLevel+1)
    panel.setFrame_display_(R(*source.frame),False)
    view = MDPPictureSurface.alloc().initWithFrame_(R(0,0,*source.frame[2:]))
    view.session,view.owner = owner.session,owner
    panel.setContentView_(view)
    return panel,view
