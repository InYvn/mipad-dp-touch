"""Control panel, local navigator and a tablet surface. Only the latter receives a feed."""
import math
import AppKit as A
import objc
from . import _chrome as C
from . import camera as G
from . import sample


R, text, rgb, box = C.R, C.text, C.rgb, C.box
W, H = 752, 500
PREVIEW = (480, 298)
BAR = 66
ACCENT = 0x1966C4
DARK = 0x101B2A


def layer_rect(rect, bounds):
    x,y,w,h = rect
    return x, bounds[1]-y-h, w,h


def inside(bounds, content):
    x,y,w,h = bounds
    return x+content[0]*w, y+(1-content[1]-content[3])*h, content[2]*w, content[3]*h


def grid(rect):
    x,y,w,h = rect
    box(R(*rect),0,rgb(0x213C55))
    for n in range(1,10):
        color = rgb(0xA5D6FF,.26 if n==5 else .095)
        box(R(x+n*w/10,y,1,h),0,color)
        box(R(x,y+n*h/10,w,1),0,color)
    C.symbol("macwindow",R(x+w/2-21,y+h/2-19,42,38),30,rgb(0xA1CCF6))


class MDPViewButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPViewPanel(A.NSView):
    def drawRect_(self,dirty):
        c = self.owner
        night = C.dark()
        box(self.bounds(),0,rgb(0x1E242D if night else 0xF3F6FA))
        box(R(20,428,48,48),13,rgb(ACCENT))
        C.symbol("macwindow.on.rectangle",R(28,436,32,32),25,rgb(0xFFFFFF))
        text("单窗镜像",R(81,451,192,30),21,bold=True)
        text(c.caption(),R(81,425,386,24),12,color=A.NSColor.secondaryLabelColor())
        edge = rgb(0x8193AD,.22)
        box(R(18,99,494,312),13,rgb(DARK))
        box(R(526,99,208,312),13,rgb(0x262E39 if night else 0xFFFFFF),edge)
        text("取景范围",R(542,368,102,33),14,bold=True)
        text("%d%%" % round(c.camera.zoom*100),R(646,368,72,33),14,mono=True,
             align="right",bold=True,color=rgb(0x77C6FF if night else ACCENT))
        text("在小图上拖动定位",R(540,229,180,25),12,align="center",
             color=A.NSColor.secondaryLabelColor())
        C.symbol("hand.draw",R(20,53,24,24),17,rgb(0x57A9FA if night else ACCENT))
        text(c.hint(),R(52,49,680,30),13,bold=True)
        text("仅在本机显示，不传声音。切换标签或文件后，同一窗口里的新内容也会显示。",
             R(21,16,710,26),12,color=A.NSColor.secondaryLabelColor())


class MDPViewScreen(A.NSView):
    def drawRect_(self,dirty):
        w,h = self.bounds().size
        box(self.bounds(),0,rgb(DARK))
        box(R(0,0,w,BAR),0,rgb(0xF5F7FB if not C.dark() else 0x202731))
        c = self.owner
        margin = (w-self.tools)/2
        if margin > 175:
            text("内置练习" if c.mode=="lesson" else "单窗镜像",
                 R(19,27,margin-24,27),14,bold=True)
            text("框选中" if c.mark else f"取景  {round(c.camera.zoom*100)}%",
                 R(19,9,margin-24,23),12,color=A.NSColor.secondaryLabelColor())


class MDPViewNavigator(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    @objc.python_method
    def picture(self):
        return G.fit(self.owner.camera.source,tuple(self.bounds().size))

    def drawRect_(self,dirty):
        c = self.owner
        r = self.picture()
        box(self.bounds(),6,rgb(DARK))
        if c.feed:
            grid(r)
        else:
            sample.draw(r)
        region = R(*inside(r,c.camera.crop))
        if c.camera.zoom>1:
            shadow = A.NSBezierPath.bezierPathWithRect_(R(*r))
            shadow.appendBezierPathWithRect_(region)
            shadow.setWindingRule_(A.NSEvenOddWindingRule)
            rgb(DARK,.58).setFill()
            shadow.fill()
        line = A.NSBezierPath.bezierPathWithRect_(A.NSInsetRect(region,1.5,1.5))
        line.setLineWidth_(2.5)
        rgb(0x24C9E5).setStroke()
        line.stroke()

    def mouseDown_(self,event):
        self.mouseDragged_(event)

    def mouseDragged_(self,event):
        x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
        left,bottom,w,h = self.picture()
        self.owner.locate(((x-left)/w, 1-(y-bottom)/h))


class MDPViewSurface(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def mouseDownCanMoveWindow(self):
        return False

    @objc.python_method
    def sheet(self):
        return G.fit(self.owner.camera.box,tuple(self.bounds().size))

    @objc.python_method
    def pointer(self,event):
        x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
        left,bottom,w,h = self.sheet()
        return ((x-left)/w*self.owner.camera.box[0], (1-(y-bottom)/h)*self.owner.camera.box[1])

    def mouseDown_(self,event):
        self.owner.drag(self,"down",self.pointer(event),event.clickCount())

    def mouseDragged_(self,event):
        self.owner.drag(self,"move",self.pointer(event))

    def mouseUp_(self,event):
        self.owner.drag(self,"up",self.pointer(event))

    def magnifyWithEvent_(self,event):
        amount = event.magnification()
        if math.isfinite(amount):
            self.owner.zoom(self.owner.camera.zoom*(1+amount),self.pointer(event))

    def scrollWheel_(self,event):
        dy = event.scrollingDeltaY()
        if math.isfinite(dy):
            scale = dy*(.009 if event.hasPreciseScrollingDeltas() else .09)
            self.owner.zoom(self.owner.camera.zoom*math.exp(G.clamp(scale,-.6,.6)),self.pointer(event))

    def drawRect_(self,dirty):
        c = self.owner
        box(self.bounds(),0,rgb(DARK))
        if self.tablet and c.feed:
            return  # the native sublayer is the only place the live image is drawn
        A.NSGraphicsContext.saveGraphicsState()
        try:
            x,y,w,h = self.sheet()
            A.NSRectClip(R(x,y,w,h))
            sx,sy,sw,sh = c.camera.layer
            a,b = c.camera.box
            r = (x+sx*w/a,y+sy*h/b,sw*w/a,sh*h/b)
            if c.feed:
                grid(r)
                message = "正在选择窗口…" if c.mode=="choosing" else "画面只在平板上显示"
                box(R(x+w/2-89,y+18,178,32),10,rgb(DARK,.86))
                text(message,R(x+w/2-88,y+18,176,32),13,align="center",color=rgb(0xFFFFFF))
            else:
                sample.draw(r)
        finally:
            A.NSGraphicsContext.restoreGraphicsState()

class MDPViewSelection(A.NSView):
    def hitTest_(self,point):
        return None

    def isOpaque(self):
        return False

    def drawRect_(self,dirty):
        c = self.owner
        if not c.selection:
            return
        x,y,w,h = self.surface.sheet()
        a,b = c.camera.box
        l,t,r,d = c.selection
        rect = R(x+l*w/a, y+(1-(t+d)/b)*h, r*w/a,d*h/b)
        box(rect,3,rgb(0x63D7FF,.26),rgb(0x1BC5EE))


def window(owner, tablet=False):
    mask = A.NSWindowStyleMaskNonactivatingPanel
    if not tablet:
        mask |= A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),mask,A.NSBackingStoreBuffered,False)
    win.setTitle_("平板取景" if tablet else "单窗镜像  ·  TouchView")
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setFloatingPanel_(True)
    win.setBecomesKeyOnlyIfNeeded_(True)
    win.setLevel_(A.NSFloatingWindowLevel)
    if tablet:
        win.setBackgroundColor_(rgb(DARK))
        win.setHasShadow_(False)
        win.setCollectionBehavior_(A.NSWindowCollectionBehaviorIgnoresCycle)
        win.setMovable_(False)
        win.setAlphaValue_(0.)
    win.setDelegate_(owner)
    return win


def surface(c,view,rect,tablet):
    s = MDPViewSurface.alloc().initWithFrame_(rect)
    s.owner,s.tablet = c,tablet
    s.setWantsLayer_(True)
    s.layer().setMasksToBounds_(True)
    s.setAccessibilityLabel_("平板取景区" if tablet else "取景练习与定位")
    view.addSubview_(s)
    overlay = MDPViewSelection.alloc().initWithFrame_(rect)
    overlay.setWantsLayer_(True)
    overlay.owner,overlay.surface = c,s
    view.addSubview_(overlay)
    s.outline = overlay
    return s


def controls(c):
    panel = MDPViewPanel.alloc().initWithFrame_(R(0,0,W,H))
    panel.owner = c
    canvas = surface(c,panel,R(25,106,*PREVIEW),False)
    nav = MDPViewNavigator.alloc().initWithFrame_(R(542,255,176,108))
    nav.owner = c
    nav.setAccessibilityLabel_("取景小图，拖动定位")
    panel.addSubview_(nav)
    buttons = {}
    entries = [
        ("lesson","平板练习",495,431,102),
        ("select","选择窗口…",605,431,129),
        ("mark","框选放大",542,113,176),
        ("z0","整窗",542,194,86), ("z1","1.5×",632,194,86),
        ("z2","2×",542,155,56), ("z3","3×",602,155,56), ("z4","4×",662,155,56)]
    for key,label,x,y,width in entries:
        buttons[key] = C.button(MDPViewButton,panel,c,(x,y,width,34),key,label,
                                accent=ACCENT,style="primary" if key=="select" else "plain")
    c.win.setContentView_(panel)
    return panel,canvas,nav,buttons


def screen(c,size):
    w,h = size
    view = MDPViewScreen.alloc().initWithFrame_(R(0,0,w,h))
    view.owner = c
    canvas = surface(c,view,R(0,BAR,w,h-BAR),True)
    count = 7
    view.tools = min(600,w-20)
    x,step = (w-view.tools)/2, view.tools/8
    buttons = {}
    for i,(key,title) in enumerate((("z0","整窗"),("z1","1.5×"),("z2","2×"),("z3","3×"),
                                   ("z4","4×"),("mark","框选"),("stop","结束镜像"))):
        width = step if i<count-1 else step*2
        buttons[key] = C.button(MDPViewButton,view,c,(x+2,11,width-4,44),key,title,
                                style="primary" if key=="stop" else "plain",
                                accent=0xC54A3C if key=="stop" else ACCENT)
        x += width
    c.output.setContentView_(view)
    return view,canvas,buttons
