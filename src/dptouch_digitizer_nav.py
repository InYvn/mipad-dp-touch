"""Tablet-side map for a pen canvas. No window enumeration or capture.

The map edits a draft while the engine retains its exact current mapping. A
separate, passive frame on the drawing display shows the pending area. Practice
uses two drawings of the same small vector scene in a regular settings view.
"""
import AppKit as A
import objc

import dptouch_digitizer as DIG
import dptouch_digitizer_views as V
from dptouch_surface_ui import R, _box, _color, _text, action


SIZE = (350,332)
PAD = (14,121,322,148)
PRACTICE = (23,167,222,180)
DETAIL = (277,167,222,180)


def _grid(area):
    x,y,w,h = area
    _box(R(*area),4,_color(0x253D56))
    for i in range(1,8):
        step = i/8
        width = 1.4 if i==4 else .7
        col = _color(0xC5DAFF,.42 if i==4 else .16)
        _box(R(x+step*w,y,width,h),0,col)
        _box(R(x,y+step*h,w,width),0,col)


def _demo(area,crop):
    """The same scene at two scales, clipped independently to each page."""
    x,y,w,h = area
    a,b,u,v = crop
    def xy(fx,fy):
        return A.NSMakePoint(x+(fx-a)*w/u,y+(fy-1+b+v)*h/v)
    def stroke(points,tint=0x245572,fill=None,weight=1.6):
        path = A.NSBezierPath.bezierPath()
        path.moveToPoint_(xy(*points[0]))
        for p in points[1:]:
            path.lineToPoint_(xy(*p))
        if fill:
            path.closePath()
            _color(fill).setFill()
            path.fill()
        _color(tint).setStroke()
        path.setLineWidth_(weight/u)
        path.setLineJoinStyle_(A.NSRoundLineJoinStyle)
        path.stroke()
    A.NSGraphicsContext.saveGraphicsState()
    try:
        A.NSBezierPath.clipRect_(R(*area))
        _color(0xFFF4DD).setFill()
        A.NSRectFill(R(*area))
        sx,sy = xy(.75,.73)
        r = .112*min(w,h)/u
        _color(0xFFAC42).setFill()
        A.NSBezierPath.bezierPathWithOvalInRect_(R(sx-r,sy-r,2*r,2*r)).fill()
        stroke([(-.1,.1),(.17,.55),(.29,.4),(.48,.84),(.64,.51),(.7,.56),(.89,.3),
                (1.1,.46),(1.1,-.1),(-.1,-.1)],0x348478,0x7CC1B3)
        stroke([(.37,.59),(.48,.84),(.59,.61),(.5,.65),(.46,.58),(.43,.66)],
               0x348478,0xFFFFFC,1.)
        stroke([(-.1,.05),(.15,.25),(.28,.23),(.6,.38),(.86,.2),(1.1,.27),
                (1.1,-.1),(-.1,-.1)],0x246258,0x297366)
        for q,t in ((.34,.29),(.7,.34),(.82,.22)):
            stroke([(q-.039,t+.04),(q,t+.225),(q+.039,t+.04)],0x164953,0x144F55,1.)
            stroke([(q,t+.08),(q,t)],0x164953,weight=1.6)
        for q,t in ((.2,.79),(.26,.72),(.125,.7)):
            stroke([(q-.033,t+.022),(q-.01,t+.014),(q,t),(q+.015,t+.021),(q+.036,t+.033)],
                   weight=1.)
    finally:
        A.NSGraphicsContext.restoreGraphicsState()


def _selection(area,crop,*,main=False):
    if main:
        a,b,u,v = area
        x,y,w,h = V.inner((a,b,u-1,v-1),crop)
        w,h = w+1,h+1
    else:
        x,y,w,h = V.inner(area,crop)
    box = R(x,y,w,h)
    path = A.NSBezierPath.bezierPathWithRect_(R(*area))
    path.appendBezierPathWithRect_(box)
    path.setWindingRule_(A.NSEvenOddWindingRule)
    _color(0x102138,.20 if main else .36).setFill()
    path.fill()
    inset = min(2.,w/6,h/6)
    frame = A.NSInsetRect(box,inset,inset)
    V._outline(frame,4 if main else 3,_color(0xFFFFFF,.96))
    V._outline(frame,2 if main else 1.7,_color(0x177BEE))
    if min(w,h)>22:
        for ww,hh in ((17,2),(2,17)):
            _box(R(x+(w-ww)/2-1,y+(h-hh)/2-1,ww+2,hh+2),1,_color(0xFFFFFF,.95))
            _box(R(x+(w-ww)/2,y+(h-hh)/2,ww,hh),1,_color(0x256CDD))


class MDPDigitizerTarget(A.NSView):
    """Transparent region-only outline. Never brought forward as a key window."""
    def drawRect_(self,dirty):
        A.NSColor.clearColor().setFill()
        A.NSRectFillUsingOperation(self.bounds(),A.NSCompositingOperationCopy)
        if getattr(self,"draft",None):
            x,y,w,h = self.draft.region
            _selection((x,self.bounds().size.height-y-h,w,h),self.draft.crop,main=True)


class MDPDigitizerMap(A.NSView):
    @objc.python_method
    def setup(self,owner,plan,demo=False):
        self.owner,self.original,self.demo = owner,plan,demo
        self.draft = plan.aim(2,(.48,.34)) if demo else plan
        self.tracking = False
        self.note = ""
        width = self.bounds().size.width
        frames = {}
        cell = (width-40)/3
        for i,level in enumerate(DIG.LEVELS):
            frames[str(level)] = (14+(cell+6)*i,69,cell,38)
        frames["cancel"] = (14,15,112,40)
        frames["apply"] = (132,15,width-146,40)
        self.buttons = {k:action(self,self,R(*frame),k,"mapAction:") for k,frame in frames.items()}
        if demo:
            self.buttons["apply"].setKeyEquivalent_("\x1b")
        self.setAccessibilityLabel_("画布导航 练习" if demo else "数位板画布导航")
        self.refresh()
        return self

    @objc.python_method
    def map_area(self):
        size = self.original.region[2:]
        return V.fit(size,PRACTICE if self.demo else PAD)

    @objc.python_method
    def refresh(self):
        for level in DIG.LEVELS:
            label = "整区" if level==1 else f"{level}× 精绘"
            self.buttons[str(level)].update_label(label,True,level==self.draft.level)
        self.buttons["cancel"].update_label("居中" if self.demo else "取消",True)
        self.buttons["apply"].update_label("结束练习" if self.demo else "应用到专业笔",
                                           self.demo or self.draft!=self.original)
        self.setNeedsDisplay_(True)
        if self.owner and not self.demo:
            self.owner.preview_focus(self)

    def mapAction_(self,sender):
        if not self.owner or self.tracking or not sender.isEnabled():
            return
        key = str(sender.identifier())
        self.note = ""
        if key.isdigit():
            self.draft = self.draft.aim(int(key))
            self.refresh()
        elif self.demo:
            if key=="cancel":
                self.draft = self.draft.aim(self.draft.level,(.5,.5))
                self.refresh()
            else:
                self.owner.end_practice()
        elif key=="cancel":
            self.owner.close_focus()
        elif key=="apply":
            self.owner.apply_focus(self)

    def acceptsFirstMouse_(self,event):
        return True

    def resetCursorRects(self):
        if getattr(self,"original",None):
            self.addCursorRect_cursor_(R(*self.map_area()),A.NSCursor.crosshairCursor())

    def mouseDown_(self,event):
        pt = self.convertPoint_fromView_(event.locationInWindow(),None)
        self.tracking = A.NSPointInRect(pt,R(*self.map_area()))
        self.mouseDragged_(event)

    def mouseDragged_(self,event):
        if self.tracking and self.owner:
            u,v = self.convertPoint_fromView_(event.locationInWindow(),None)
            x,y,w,h = self.map_area()
            try:
                self.draft = self.draft.aim(max(2,self.draft.level),((u-x)/w,1-(v-y)/h))
            except ValueError:
                self.tracking = False
                return
            self.note = ""
            self.refresh()

    def mouseUp_(self,event):
        self.mouseDragged_(event)
        self.tracking = False

    def drawRect_(self,dirty):
        if not getattr(self,"draft",None):
            return
        w,h = self.bounds().size
        dim = A.NSColor.secondaryLabelColor()
        area = self.map_area()
        level = self.draft.level
        if self.demo:
            A.NSColor.windowBackgroundColor().setFill()
            A.NSRectFill(self.bounds())
            _text("画布导航练习",R(22,h-51,316,34),17,bold=True)
            _text("仅供预览",R(336,h-51,w-358,34),12,fg=dim,align="right")
            _text("拖动左图，右侧模拟笔尖能画到的范围。实际画布保持原大小。",R(22,h-79,w-44,26),13,fg=dim)
            for i,label in enumerate(("模拟画布",f"笔尖范围  ·  {level}×")):
                x = 14+254*i
                _box(R(x,155,240,209),14,_color(0x8298B3,.15))
                _text(label,R(x,123,240,28),13,bold=True,align="center")
            _demo(area,(0,0,1,1))
            _selection(area,self.draft.crop)
            _demo(V.fit(self.original.region[2:],DETAIL),self.draft.crop)
        else:
            _box(self.bounds(),14,A.NSColor.windowBackgroundColor(),_color(0x99A6B4,.6))
            _text("画布导航",R(16,h-40,130,33),15,bold=True)
            _,_,sw,sh = self.draft.spans
            _text(f"{round(sw+1)} × {round(sh+1)} 点",R(148,h-40,w-164,33),12,fg=dim,align="right")
            hint = self.note or "拖动小图，对照另一屏的蓝框。应用后改变落笔区域。"
            _text(hint,R(16,h-64,w-32,26),12,fg=dim)
            _grid(area)
            _selection(area,self.draft.crop)


def windows(owner,main,tablet,plan):
    x = round(A.NSMidX(tablet)-SIZE[0]/2)
    frame = R(x,A.NSMinY(tablet)+61,*SIZE)
    if not A.NSContainsRect(tablet,frame):
        raise ValueError("平板可用区域太小。")
    outline = V.transparent(main)
    controls = None
    try:
        outline.setTitle_("精绘范围预览")
        outline.setIgnoresMouseEvents_(True)
        target = MDPDigitizerTarget.alloc().initWithFrame_(R(0,0,*main.size))
        target.draft = plan
        outline.setContentView_(target)
        controls = V.transparent(frame)
        controls.setTitle_("画布导航")
        controls.setLevel_(A.NSFloatingWindowLevel+3)
        card = MDPDigitizerMap.alloc().initWithFrame_(R(0,0,*SIZE)).setup(owner,plan)
        controls.setContentView_(card)
        return outline,controls
    except Exception:
        for win in (controls,outline):
            if win:
                win.close()
        raise
