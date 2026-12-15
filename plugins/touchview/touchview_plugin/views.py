"""Control panel, local navigator and a tablet surface. Only the latter receives a feed."""
import math
import AppKit as A
import objc
from . import _chrome as C
from . import camera as G
from . import sample
from . import annotation as Ink


R, text, rgb, box = C.R, C.text, C.rgb, C.box
W, H = 752, 500
PREVIEW = (480, 298)
BAR = 66
ACCENT = 0x1966C4
DARK = 0x101B2A
COLORS = (0x17C5E3,0xFD9940)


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
        if str(self.identifier())=="color" and self.isEnabled():
            w,h = self.bounds().size
            box(R(w-14,h-14,11,11),5.5,rgb(self.tint),A.NSColor.separatorColor())


class MDPViewPanel(A.NSView):
    def drawRect_(self,dirty):
        c = self.owner
        night = C.dark()
        box(self.bounds(),0,rgb(0x1E242D if night else 0xF3F6FA))
        box(R(20,428,48,48),13,rgb(ACCENT))
        C.symbol("macwindow.on.rectangle",R(28,436,32,32),25,rgb(0xFFFFFF))
        text("单窗镜像",R(81,451,192,30),21,bold=True)
        text(c.caption(),R(81,425,202,24),12,color=A.NSColor.secondaryLabelColor())
        edge = rgb(0x8193AD,.22)
        box(R(18,99,494,312),13,rgb(DARK))
        box(R(526,99,208,312),13,rgb(0x262E39 if night else 0xFFFFFF),edge)
        text(("批注 A 区" if c.area else "定格批注") if c.editing else
             c.area+" 取景" if c.area else "已定格" if c.frozen else "取景范围",R(542,368,102,33),14,bold=True)
        text(f"{len(c.ink.board.strokes)} 笔" if c.editing else "%d%%" % round(c.camera.zoom*100),
             R(646,368,72,33),14,mono=True,
             align="right",bold=True,color=rgb(0x77C6FF if night else ACCENT))
        if not c.editing:
            text("恢复后可调整取景" if c.frozen else "在小图上拖动定位",R(540,229,180,25),12,align="center",
                 color=A.NSColor.secondaryLabelColor())
        C.symbol("hand.draw",R(20,53,24,24),17,rgb(0x57A9FA if night else ACCENT))
        text(c.hint(),R(52,49,680,30),13,bold=True)
        text("定格不会暂停共享。恢复后会显示这个窗口的最新内容，请先检查原窗口。" if c.feed and c.ink else
             "仅在本机显示，不传声音。切换标签或文件后，同一窗口里的新内容也会显示。",
             R(21,16,710,26),12,color=A.NSColor.secondaryLabelColor())


class MDPViewScreen(A.NSView):
    def drawRect_(self,dirty):
        w,h = self.bounds().size
        box(self.bounds(),0,rgb(DARK))
        box(R(0,0,w,BAR),0,rgb(0xF5F7FB if not C.dark() else 0x202731))
        c = self.owner
        margin = (w-self.tools)/2
        if c.ink:
            left = "A 定格批注  ·  B 可取景" if c.area else "定格批注"
            right = "共享仍在继续，恢复会显示最新内容" if c.feed else "内置练习，恢复后会清除临时笔迹"
            text(left+"  ·  "+right,R(10,47,w-20,18),11.5,align="center",
                 color=A.NSColor.secondaryLabelColor())
        if margin > 175:
            text("定格批注" if c.editing else "内置练习" if c.mode=="lesson" else "单窗镜像",
                 R(19,27,margin-24,27),14,bold=True)
            text("共享仍在继续" if c.feed and c.ink else "框选中" if c.mark else f"{c.area or '取景'}  {round(c.camera.zoom*100)}%",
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
        if c.area:
            other = 1-c.framing.active
            frame = R(*inside(r,c.framing.cameras[other].crop))
            line = A.NSBezierPath.bezierPathWithRect_(A.NSInsetRect(frame,.8,.8))
            line.setLineWidth_(1.4)
            rgb(COLORS[other],.8).setStroke()
            line.stroke()
        line = A.NSBezierPath.bezierPathWithRect_(A.NSInsetRect(region,1.5,1.5))
        line.setLineWidth_(2.5)
        rgb(COLORS[c.framing.active]).setStroke()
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
        return G.fit(self.owner.framing.box,tuple(self.bounds().size))

    @objc.python_method
    def panes(self):
        x,y,w,h = self.sheet()
        a,b = self.owner.framing.box
        return tuple((x+u*w/a,y+(b-v-s)*h/b,r*w/a,s*h/b)
                     for u,v,r,s in self.owner.framing.panes)

    @objc.python_method
    def pointer(self,event):
        x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
        left,bottom,w,h = self.sheet()
        a,b = self.owner.framing.box
        return ((x-left)/w*a, (1-(y-bottom)/h)*b)

    def mouseDown_(self,event):
        if self.owner:
            self.owner.drag(self,"down",self.pointer(event),event.clickCount(),event)

    def mouseDragged_(self,event):
        if self.owner:
            self.owner.drag(self,"move",self.pointer(event),event=event)

    def mouseUp_(self,event):
        if self.owner:
            self.owner.drag(self,"up",self.pointer(event),event=event)

    def tabletPoint_(self,event):
        if self.owner and self.owner.editing:
            self.owner.drag(self,"pressure",self.pointer(event),event=event)

    def magnifyWithEvent_(self,event):
        amount = event.magnification()
        if self.owner and math.isfinite(amount):
            self.owner.zoom_at(self,1+amount,self.pointer(event))

    def scrollWheel_(self,event):
        dy = event.scrollingDeltaY()
        if self.owner and math.isfinite(dy):
            scale = dy*(.009 if event.hasPreciseScrollingDeltas() else .09)
            self.owner.zoom_at(self,math.exp(G.clamp(scale,-.6,.6)),self.pointer(event))

    def drawRect_(self,dirty):
        c = self.owner
        box(self.bounds(),0,rgb(DARK))
        if self.tablet and c.feed:
            return  # the native sublayer is the only place the live image is drawn
        for camera,(x,y,w,h) in zip(c.framing.cameras,self.panes()):
            A.NSGraphicsContext.saveGraphicsState()
            try:
                A.NSRectClip(R(x,y,w,h))
                sx,sy,sw,sh = camera.layer
                a,b = camera.box
                r = (x+sx*w/a,y+sy*h/b,sw*w/a,sh*h/b)
                if c.feed:
                    grid(r)
                else:
                    sample.draw(r)
            finally:
                A.NSGraphicsContext.restoreGraphicsState()
        if c.feed:
            x,y,w,h = self.sheet()
            message = "正在选择窗口…" if c.mode=="choosing" else "画面只在平板上显示"
            box(R(x+w/2-89,y+18,178,32),10,rgb(DARK,.86))
            text(message,R(x+w/2-88,y+18,176,32),13,align="center",color=rgb(0xFFFFFF))

class MDPViewSelection(A.NSView):
    def hitTest_(self,point):
        return None

    def isOpaque(self):
        return False

    def drawRect_(self,dirty):
        c = self.owner
        if not c or not self.surface:
            return
        panes = self.surface.panes()
        if c.ink and c.ink.matches(c.framing) and c.ink_surface(self.surface):
            area = c.ink.projection(panes[0])
            c.ink.renderer.draw(A.NSGraphicsContext.currentContext().CGContext(),c.ink.board,area)
            if c.ink.board.notice:
                x,y,w,h = panes[0]
                amt = min(280,w-6)
                r = R(x+(w-amt)/2,y+h/2-17,amt,34)
                box(r,10,rgb(DARK,.9))
                text(c.ink.board.notice,r,12,align="center",color=rgb(0xFFFFFF))
        if c.area:
            for i,(x,y,w,h) in enumerate(panes):
                active = c.framing.active==i
                color = rgb(COLORS[i],1. if active else .60)
                if min(w,h)>8:
                    border = A.NSBezierPath.bezierPathWithRect_(A.NSInsetRect(R(x,y,w,h),1.5,1.5))
                    border.setLineWidth_(3. if active else 1.)
                    color.setStroke()
                    border.stroke()
                k = 28 if self.surface.tablet else 20
                if min(w,h)>=k+12 and not (i==0 and c.editing and self.surface.tablet):
                    held = i==0 and c.framing.held
                    wide = held and w>=k+74
                    badge = R(x+5,y+h-k-5,k+58 if wide else k,k)
                    box(badge,6,rgb(COLORS[i]) if active else rgb(DARK,.82))
                    caption = ("A 已定格" if wide else "停") if held else "AB"[i]
                    text(caption,badge,12 if k==20 else 15,bold=True,align="center",
                         color=rgb(DARK if active else COLORS[i]))
        if not c.selection:
            return
        x,y,w,h = panes[c.framing.active]
        a,b = c.camera.box
        l,t,r,d = c.selection
        rect = R(x+l*w/a, y+(1-(t+d)/b)*h, r*w/a,d*h/b)
        tone = COLORS[c.framing.active]
        box(rect,3,rgb(tone,.26),rgb(tone))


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
    panel.dual = False
    canvas = surface(c,panel,R(25,106,*PREVIEW),False)
    nav = MDPViewNavigator.alloc().initWithFrame_(R(542,255,176,108))
    nav.owner = c
    nav.setAccessibilityLabel_("取景小图，拖动定位")
    panel.addSubview_(nav)
    buttons = {}
    entries = [
        ("rows","上下对照",295,431,92),("columns","左右对照",395,431,92),
        ("lesson","平板练习",495,431,102),
        ("select","选择窗口…",605,431,129),
        ("mark","框选放大",542,113,176),
        ("freeze","定格批注",632,113,86),
        ("ink","批注 A",602,113,56),
        ("hold","定格 A",632,113,86),
        ("z0","整窗",542,194,86), ("z1","1.5×",632,194,86),
        ("z2","2×",542,155,56), ("z3","3×",602,155,56), ("z4","4×",662,155,56)]
    for key,label,x,y,width in entries:
        buttons[key] = C.button(MDPViewButton,panel,c,(x,y,width,34),key,label,
                                accent=ACCENT,style="primary" if key=="select" else "plain")
    buttons["hold"].setHidden_(True)
    add_ink_tools(panel,c,buttons,False)
    c.win.setContentView_(panel)
    return panel,canvas,nav,buttons


TOOLS = (("rows","上下"),("columns","左右"),("z0","整窗"),("z1","1.5×"),
         ("z2","2×"),("z3","3×"),("z4","4×"),("mark","框选"),("hold","定格 A"),
         ("ink","批注 A"),("freeze","定格批注"),("stop","结束镜像"))


def add_ink_tools(view,c,buttons,tablet):
    for i,(key,label,icon) in enumerate(Ink.TOOLS):
        frame = (542+(i%2)*90,323-(i//2)*42,86,34)
        compact = tablet and view.bounds().size.width<730
        b = C.button(MDPViewButton,view,c,frame,key,label,icon=icon if compact else None,
                     accent=ACCENT,style="primary" if key=="done" else "plain")
        b.tint = 0
        b.setHidden_(True)
        buttons[key] = b


def arrange(c):
    dual = bool(c.area)
    c.view.dual = dual
    c.view.tool_mode = dual,bool(c.ink),c.editing
    c.nav.setHidden_(c.editing)
    for key in Ink.TITLES:
        c.buttons[key].setHidden_(not c.editing)
    for i in range(len(G.ZOOMS)):
        c.buttons["z"+str(i)].setHidden_(c.editing)
    bottom = (("mark","ink","hold") if dual and c.ink else ("mark","hold") if dual else
              ("ink","freeze") if c.frozen else ("mark","freeze"))
    for key in ("mark","ink","hold","freeze"):
        c.buttons[key].setHidden_(c.editing or key not in bottom)
    width = 180//len(bottom)
    for i,key in enumerate(bottom):
        c.buttons[key].setFrame_(R(542+i*width,113,width-4,34))
    if c.tools:
        layout_tools(c.screen,c.tools,dual,c.frozen,c.framing.held,c.editing)


def layout_tools(view,buttons,dual,frozen=False,held=False,editing=False):
    w = view.bounds().size.width
    if editing:
        keys = (*Ink.TITLES,"stop")
    elif frozen:
        keys = ("rows","columns","ink","freeze","stop")
    else:
        keys = ("rows","columns","z0","z1","z2","z3","z4","mark")
        keys += ("ink","hold") if held else ("hold",) if dual else ("freeze",)
        keys += ("stop",)
    for key,b in buttons.items():
        b.setHidden_(key not in keys)
    stop = 1.65 if editing else 2.
    x,step = (w-view.tools)/2,view.tools/(len(keys)-1+stop)
    for key in keys:
        width = step*stop if key=="stop" else step
        buttons[key].setFrame_(R(x+2,3 if frozen or held else 11,width-4,44))
        x += width


def screen(c,size):
    w,h = size
    view = MDPViewScreen.alloc().initWithFrame_(R(0,0,w,h))
    view.owner = c
    canvas = surface(c,view,R(0,BAR,w,h-BAR),True)
    view.tools = min(738,w-16)
    buttons = {}
    for key,title in TOOLS:
        buttons[key] = C.button(MDPViewButton,view,c,(0,11,40,44),key,title,
                                style="primary" if key=="stop" else "plain",
                                accent=0xC54A3C if key=="stop" else ACCENT)
    add_ink_tools(view,c,buttons,True)
    layout_tools(view,buttons,False)
    c.output.setContentView_(view)
    return view,canvas,buttons
