"""Non-activating controls, plus a strictly passive drawing surface."""
import AppKit as A
import Quartz as Q
from objc import super
from . import _chrome as C
from . import geometry as G
from . import paint as Paint

W,H = 490,562
SMALL = 332,54
TEAL = 0x087C78
R = C.R


def overlay(owner):
    mask = A.NSWindowStyleMaskBorderless|A.NSWindowStyleMaskNonactivatingPanel
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,200,140),mask,A.NSBackingStoreBuffered,False)
    win.setReleasedWhenClosed_(False)
    win.setTitle_("透写底图")
    win.setHidesOnDeactivate_(False)
    win.setIgnoresMouseEvents_(True)
    win.setOpaque_(False)
    win.setHasShadow_(False)
    win.setBackgroundColor_(A.NSColor.clearColor())
    win.setLevel_(A.NSFloatingWindowLevel)
    win.setCollectionBehavior_(A.NSWindowCollectionBehaviorMoveToActiveSpace |
                               A.NSWindowCollectionBehaviorFullScreenAuxiliary |
                               A.NSWindowCollectionBehaviorIgnoresCycle)
    win.setAlphaValue_(0.)
    layer = MDPTraceLayer.alloc().initWithFrame_(R(0,0,200,140))
    layer.owner = owner
    win.setContentView_(layer)
    win.setDelegate_(owner)
    return win


def panel(owner):
    mask = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable|A.NSWindowStyleMaskNonactivatingPanel
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),mask,A.NSBackingStoreBuffered,False)
    win.setTitle_("透写台  ·  TouchTrace")
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setFloatingPanel_(True)
    win.setBecomesKeyOnlyIfNeeded_(True)
    win.setLevel_(A.NSFloatingWindowLevel+2)
    win.setDelegate_(owner)
    return win


class MDPTraceButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPTraceLayer(A.NSView):
    def drawRect_(self,dirty):
        c = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextClearRect(c,self.bounds())
        if self.owner and self.owner.live:
            m = self.owner
            Paint.composite(c,m.surface,m.image,m.pose,m.grid,m.guide)


class MDPTraceCanvas(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def acceptsFirstResponder(self):
        return True

    def needsPanelToBecomeKey(self):
        return True

    def resetCursorRects(self):
        if self.owner:
            cursor = A.NSCursor.crosshairCursor() if self.owner.picking else A.NSCursor.openHandCursor()
            self.addCursorRect_cursor_(R(*self.preview()),cursor)

    def preview(self):
        w,h = self.bounds().size
        return G.fit(self.owner.surface.frame[2:],(14,13,w-28,h-26))

    def point_(self,event):
        x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
        a,b,w,h = self.preview()
        tw,th = self.owner.surface.frame[2:]
        return (x-a)*tw/w,(y-b)*th/h

    def mouseDown_(self,event):
        self.window().makeFirstResponder_(self)
        self.owner.drag_image("begin",self.point_(event),clicks=event.clickCount())

    def mouseDragged_(self,event):
        self.owner.drag_image("move",self.point_(event))

    def mouseUp_(self,event):
        self.owner.drag_image("end",self.point_(event))

    def scrollWheel_(self,event):
        self.owner.wheel(self.point_(event),event.scrollingDeltaY(),
                         bool(event.hasPreciseScrollingDeltas()))

    def keyDown_(self,event):
        # Only the focused miniature handles arrows. Other shortcuts go to AppKit.
        dirs = {123:(-1,0),124:(1,0),125:(0,-1),126:(0,1)}
        mask = event.modifierFlags()
        if mask & (A.NSEventModifierFlagCommand|A.NSEventModifierFlagControl|
                   A.NSEventModifierFlagOption):
            return super().keyDown_(event)
        if event.keyCode()==53:
            self.owner.cancel_pick()
        elif event.keyCode() in dirs:
            n = 10 if mask&A.NSEventModifierFlagShift else 1
            self.owner.nudge(tuple(k*n for k in dirs[event.keyCode()]))
        else:
            super().keyDown_(event)

    def drawRect_(self,dirty):
        m = self.owner
        if not m:
            return
        C.box(A.NSInsetRect(self.bounds(),1,1),14,C.rgb(0x1D2428 if C.dark() else 0xE4EAE9))
        x,y,w,h = self.preview()
        edge = 0x119E91 if m.live else 0x485452
        C.box(R(x-4,y-4,w+8,h+8),7,C.rgb(edge))
        C.box(R(x,y,w,h),3,C.rgb(0x97A8A8))
        ctx = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextTranslateCTM(ctx,x,y)
            scale = w/m.surface.frame[2]
            Q.CGContextScaleCTM(ctx,scale,scale)
            Q.CGContextClipToRect(ctx,((0,0),m.surface.frame[2:]))
            C.rgb(0xFCFBF5).setFill()
            A.NSRectFill(R(*m.surface.area))
            Paint.composite(ctx,m.surface,m.image,m.pose,m.grid,m.guide,m.opacity/100.,.8/scale)
            if m.picking and m.drag:
                p,q = m.drag[0],m.drag[1]
                region = R(min(p[0],q[0]),min(p[1],q[1]),abs(p[0]-q[0]),abs(p[1]-q[1]))
                path = A.NSBezierPath.bezierPathWithRect_(region)
                C.rgb(TEAL,.16).setFill()
                path.fill()
                C.rgb(TEAL).setStroke()
                path.setLineWidth_(1.8/scale)
                path.stroke()
        finally:
            Q.CGContextRestoreGState(ctx)


class MDPTraceControllerView(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        m = self.owner
        if not m:
            return
        main = C.rgb(0x69D7C9 if C.dark() else TEAL)
        second = A.NSColor.secondaryLabelColor()
        if self.bounds().size.height<=SMALL[1]:
            C.text(f"{m.opacity}%",R(9,9,39,36),12,mono=True,bold=True,align="center")
            return
        C.box(R(21,505,39,39),11,C.rgb(0x0A756E))
        C.symbol("square.on.square",R(24,508,33,33),19,C.rgb(0xFFFFFF))
        C.text(m.image.label if not m.guide.alone else "仅辅助线",R(71,523,151,24),15,bold=True)
        C.text(m.caption(),R(71,501,157,23),11,mono=True,color=main)
        for y,label,n in ((173,"不透明度",m.opacity),(132,"图像缩放",m.pose.zoom)):
            C.text(label,R(22,y,80,34),13,bold=True)
            C.box(R(406,y+3,62,28),8,C.rgb(TEAL,.11 if not C.dark() else .24))
            C.text(f"{n}%",R(406,y+3,62,28),13,bold=True,align="center",color=main,mono=True)
        C.text(m.instruction(),R(22,97,446,27),12,color=A.NSColor.labelColor(),bold=True)
        C.text("底图不接收操作。屏幕共享或截屏时，别人可能看到底图。",
               R(22,73,446,25),12,color=second)
        C.box(R(21,62,448,1),.5,A.NSColor.separatorColor())


def _slider(parent,owner,key,rect,minimum,maximum):
    bar = A.NSSlider.alloc().initWithFrame_(R(*rect))
    bar.setIdentifier_(key)
    bar.setMinValue_(minimum)
    bar.setMaxValue_(maximum)
    bar.setContinuous_(True)
    bar.setAccessibilityLabel_("不透明度" if key=="opacity" else "图像缩放")
    bar.setTarget_(owner)
    bar.setAction_("adjust:")
    if hasattr(bar,"setTrackFillColor_"):
        bar.setTrackFillColor_(C.rgb(TEAL))
    parent.addSubview_(bar)
    return bar


def controls(owner):
    view = MDPTraceControllerView.alloc().initWithFrame_(R(0,0,W,H))
    view.owner = owner
    small = MDPTraceControllerView.alloc().initWithFrame_(R(0,0,*SMALL))
    small.owner = owner
    canvas = MDPTraceCanvas.alloc().initWithFrame_(R(20,255,W-40,236))
    canvas.owner = owner
    canvas.setAccessibilityLabel_("平板底图预览")
    canvas.setToolTip_("拖动底图，滚动缩放，双击居中。选中小图后可用方向键微调。")
    view.addSubview_(canvas)
    buttons = {}
    for key,name,x,y,w in (
            ("demo","灯塔",232,508,55),("street","街角",292,508,55),("open","选择图片…",352,508,118),
            ("area","圈定画布",20,209,100),("reset","居中适配",125,209,100),
            ("rotate","转 90°",230,209,75),("flip","翻转",310,209,70),
            ("grid","九宫格",385,209,85),("small","精简工具",20,15,102),
            ("undo","撤销调整",128,15,96),("guides","辅助线…",230,15,99),
            ("live","显示底图",335,15,135)):
        buttons[key] = C.button(MDPTraceButton,view,owner,(x,y,w,35),key,name,
            style="primary" if key=="live" else "plain",accent=TEAL)
    buttons["rotate"].setToolTip_("顺时针旋转图片 90°")
    buttons["flip"].setToolTip_("沿画布水平方向翻转")
    buttons["reset"].setToolTip_("将底图按原比例适配画布，保留旋转和翻转")
    buttons["demo"].setToolTip_("移除选入的参考图，恢复内置练习")
    buttons["street"].setToolTip_("换用街角练习，打开辅助线试两点透视")
    buttons["guides"].setToolTip_("设置一点、两点透视、等距轴测或方格辅助线")
    buttons["compactLive"] = C.button(MDPTraceButton,small,owner,(166,10,89,34),
                                      "compactLive","显示底图",style="primary",accent=TEAL)
    buttons["expand"] = C.button(MDPTraceButton,small,owner,(260,10,63,34),"expand","展开",accent=TEAL)
    sliders = (_slider(view,owner,"opacity",(113,175,280,30),10,90),
               _slider(view,owner,"zoom",(113,134,280,30),10,400),
               _slider(small,owner,"opacity",(49,12,108,30),10,90))
    return view,small,canvas,buttons,sliders
