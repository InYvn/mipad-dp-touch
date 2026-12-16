"""Local views for choosing and outlining a pen area. No screen capture."""
import AppKit as A
import objc

import dptouch_digitizer as DIG
import dptouch_window_feed as Feed
from dptouch_surface_ui import _box,_color,_text,R,action


W,H = 522,460
LEFT = (31,253,203,129)
RIGHT = (288,253,203,129)
CONTROLS = {
    "practice": (397,418,104,34),
    "full": (121,156,180,36), "choose": (307,156,194,36),
    "100": (121,112,124,36), "80": (249,112,124,36), "60": (377,112,124,36),
    "cancel": (21,15,159,38), "apply": (187,15,314,38),
}


def fit(size,bounds):
    x,y,w,h = bounds
    k = min(w/size[0],h/size[1])
    rw,rh = size[0]*k,size[1]*k
    return x+(w-rw)/2,y+(h-rh)/2,rw,rh


def inner(rect,part):
    x,y,w,h = rect
    a,b,u,v = part
    return x+a*w,y+(1-b-v)*h,w*u,h*v


def _outline(rect,width,color):
    shape = A.NSBezierPath.bezierPathWithRect_(rect)
    color.setStroke()
    shape.setLineWidth_(width)
    shape.stroke()


def _active(area,part,color,*,mini=False):
    x,y,w,h = inner(area,part)
    target = R(x,y,w,h)
    if mini:
        _box(target,1,_color(color,.68))
        _outline(target,1.2,_color(0xFFFFFF,.93))
    else:
        path = A.NSBezierPath.bezierPathWithRect_(R(*area))
        path.appendBezierPathWithRect_(target)
        path.setWindingRule_(A.NSEvenOddWindingRule)
        _color(0x16202F,.24).setFill()
        path.fill()
        _outline(A.NSInsetRect(target,2,2),3.5,_color(0x112039,.68))
        _outline(A.NSInsetRect(target,2,2),2.,_color(color,.97))
    if min(w,h)>16:
        for offset in (-1,1):
            edge = A.NSBezierPath.bezierPath()
            for direction in (-1,1):
                u = x if offset<0 else x+w
                v = y if direction<0 else y+h
                length = min(6 if mini else 24,w/4,h/4)
                edge.moveToPoint_(A.NSMakePoint(u,v-direction*length))
                edge.lineToPoint_(A.NSMakePoint(u,v))
                edge.lineToPoint_(A.NSMakePoint(u-offset*length,v))
            _color(0xFFFFFF).setStroke()
            edge.setLineWidth_(2 if mini else 4)
            edge.stroke()


def _device(area,part,color):
    frame = A.NSInsetRect(R(*area),-5,-5)
    _box(frame,9,_color(0x252C38),_color(0x7F8DAB,.58))
    _box(R(*area),4,_color(0x445065))
    _active(area,part,color,mini=True)


def _rubber_band(start,end):
    x,y = start
    u,v = end
    frame = R(min(x,u),min(y,v),abs(x-u),abs(y-v))
    _box(frame,0,_color(0x4F95FF,.17))
    _outline(frame,2,_color(0x4894FF))
    return frame


class MDPDigitizerDiagram(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def resetCursorRects(self):
        plan = getattr(self,"plan",None)
        if plan:
            self.addCursorRect_cursor_(R(*fit(plan.source.layout.main,RIGHT)),A.NSCursor.crosshairCursor())

    def mouseDown_(self,event):
        self.window().delegate().drag_region("begin",self.convertPoint_fromView_(event.locationInWindow(),None))

    def mouseDragged_(self,event):
        self.window().delegate().drag_region("move",self.convertPoint_fromView_(event.locationInWindow(),None))

    def mouseUp_(self,event):
        self.window().delegate().drag_region("end",self.convertPoint_fromView_(event.locationInWindow(),None))

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        plan = getattr(self,"plan",None)
        if not plan:
            return
        dim = A.NSColor.secondaryLabelColor()
        _text(f"将专业笔映射到{self.role}",R(21,419,220,32),15,bold=True)
        _text(self.badge,R(244,419,141,32),12,fg=dim,align="right")
        _box(R(20,204,W-40,209),14,_color(0x8699B8,.09),_color(0x8699B8,.19))
        size = DIG.DP.PANEL_NATIVE
        if plan.source.angle in (90,270):
            size = size[::-1]
        left,right = fit(size,LEFT),fit(plan.source.layout.main,RIGHT)
        _device(left,plan.mapping.viewport,0x118F77)
        _text("→",R(W/2-18,286,36,60),24,bold=True,fg=dim,align="center")
        x,y,w,h = plan.region
        mw,mh = plan.source.layout.main
        _device(right,(x/mw,y/mh,w/mw,h/mh),0x2670DE)
        if self.drag:
            _rubber_band(*self.drag)
        _text("平板书写区",R(25,387,215,24),12,bold=True,align="center")
        title = "绘图区" + (" · "+self.drawing_name if self.drawing_name else "")
        _text(title,R(282,387,215,24),12,bold=True,align="center")
        _text(f"居中 {plan.percent}%  ·  等比映射",R(24,210,217,34),12,fg=dim,align="center")
        size_label = ("示例 · " if self.example else "")+f"{w} × {h} 点"
        _text(size_label,R(281,210,217,34),12,fg=dim,align="center")
        _text("绘图范围",R(22,156,94,36))
        _text("书写范围",R(22,112,94,36))
        _box(R(21,101,W-42,1),0,_color(0x8693A7,.21))
        _text(self.tip,R(17,77,W-34,23),12,fg=A.NSColor.labelColor() if self.detail else dim,align="center")
        subtitle = self.detail or ("默认只映射专业笔。需要看画布时，在平板底栏另开「画布返显」。"
                    if Feed.available() else "只改变专业笔的落点，手指仍按原设置工作。")
        _text(subtitle,R(17,54,W-34,23),11.5,fg=dim,align="center")


class MDPDigitizerOutline(A.NSView):
    """Click-through outline on the tablet, drawn in its system orientation."""
    def drawRect_(self,dirty):
        A.NSColor.clearColor().setFill()
        A.NSRectFillUsingOperation(self.bounds(),A.NSCompositingOperationCopy)
        if getattr(self,"plan",None):
            _active((0,0,*self.bounds().size),self.plan.guide,0x3EEDBF)


class MDPRegionWindow(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self,sender):
        self.delegate().finish_pick(None)

    def keyDown_(self,event):
        if event.keyCode()==53:
            self.cancelOperation_(None)
        else:
            objc.super(MDPRegionWindow,self).keyDown_(event)


class MDPRegionView(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def resetCursorRects(self):
        self.addCursorRect_cursor_(self.bounds(),A.NSCursor.crosshairCursor())

    def mouseDown_(self,event):
        self.start = self.end = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
        self.setNeedsDisplay_(True)

    def mouseDragged_(self,event):
        if self.start is not None:
            self.end = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
            self.setNeedsDisplay_(True)

    def mouseUp_(self,event):
        if self.start is None:
            return
        self.mouseDragged_(event)
        start,self.start = self.start,None
        try:
            region = DIG.selected(tuple(self.bounds().size),start,self.end)
        except ValueError as exc:
            self.message = str(exc)
            self.setNeedsDisplay_(True)
            return
        self.window().delegate().finish_pick(region)

    def rightMouseDown_(self,event):
        self.window().cancelOperation_(None)

    def cancelPick_(self,sender):
        self.window().cancelOperation_(None)

    def drawRect_(self,dirty):
        w,h = self.bounds().size
        _color(0x14213D,.22).setFill()
        A.NSRectFillUsingOperation(self.bounds(),A.NSCompositingOperationCopy)
        if self.start is not None:
            rect = _rubber_band(self.start,self.end)
            label = f"{round(rect.size.width)} × {round(rect.size.height)}"
            x = max(1,min(w-138,A.NSMaxX(rect)-134))
            y = max(1,min(h-34,A.NSMinY(rect)-34))
            _box(R(x,y,134,30),8,_color(0x17243A,.91))
            _text(label,R(x,y,134,30),13,fg=_color(0xFFFFFF),bold=True,align="center")
        else:
            width = min(475,w-32)
            _box(R((w-width)/2,h-107,width,66),13,_color(0x17243A,.91))
            _text(self.message,R((w-width)/2,h-77,width,31),15,bold=True,fg=_color(0xFFFFFF),align="center")
            _text("只记录位置和大小，按 Esc 或点右键取消。",R((w-width)/2,h-101,width,24),
                  12,fg=_color(0xE6E8F1),align="center")


def transparent(frame,key=False):
    cls = MDPRegionWindow if key else A.NSPanel
    style = A.NSWindowStyleMaskBorderless
    if not key:
        style |= A.NSWindowStyleMaskNonactivatingPanel
    win = cls.alloc().initWithContentRect_styleMask_backing_defer_(frame,style,A.NSBackingStoreBuffered,False)
    win.setReleasedWhenClosed_(False)
    win.setOpaque_(False)
    win.setHasShadow_(False)
    win.setBackgroundColor_(A.NSColor.clearColor())
    win.setLevel_(A.NSFloatingWindowLevel)
    win.setHidesOnDeactivate_(False)
    if not key:
        win.setCollectionBehavior_(A.NSWindowCollectionBehaviorCanJoinAllSpaces |
                                   A.NSWindowCollectionBehaviorFullScreenAuxiliary)
    win.setFrame_display_(frame,False)
    return win


def picker(owner,frame):
    window = transparent(frame,True)
    window.setDelegate_(owner)
    window.setTitle_("圈选绘图区")
    view = MDPRegionView.alloc().initWithFrame_(R(0,0,*frame.size))
    view.message = "在这块屏幕拖出绘图区，松手后回到预览"
    view.setAccessibilityLabel_(view.message+"，Esc 取消")
    view.start = view.end = None
    window.setContentView_(view)
    cancel = action(view,view,R(frame.size.width-107,18,88,36),"apply","cancelPick:")
    cancel.update_label("取消",True)
    return window


class MDPDigitizerBar(A.NSView):
    def drawRect_(self,dirty):
        _box(self.bounds(),11,A.NSColor.windowBackgroundColor(),_color(0x8194BB,.35))

    @objc.python_method
    def update_plan(self,plan):
        if self.navigation:
            detail = f" · {plan.level}×" if plan.level!=1 else ""
            self.navigation.update_label("画布导航"+detail,self.preview_phase in ("off","live"),plan.level!=1)
            self.navigation.setToolTip_("在平板上定位画布的精绘区域，手指或鼠标可操作")

    @objc.python_method
    def update_preview(self,plan,phase):
        self.preview_phase = phase
        if self.preview:
            role = plan.source.drawing_role
            name,tip = {
                "off":("画布返显…",f"手动选择{role}，在平板书写区显示画布。只看画面，不转发手指。"),
                "choosing":("取消选屏",f"请在系统选择器中选择{role}，或点这里取消。"),
                "starting":("停止连接","正在等待画布画面，点击可取消。"),
                "live":("停止返显","停止画布共享，保留当前数位板映射。"),
            }[phase]
            self.preview.update_label(name,True,phase!="off")
            self.preview.setToolTip_(tip)
        self.update_plan(plan)


def guides(owner,frame,visible,plan):
    outline = transparent(frame)
    outline.setTitle_("数位板书写范围")
    outline.setIgnoresMouseEvents_(True)
    area = MDPDigitizerOutline.alloc().initWithFrame_(R(0,0,*frame.size))
    area.plan = plan
    outline.setContentView_(area)
    can_navigate = visible.size.width>=360 and visible.size.height>=408
    can_show = can_navigate and visible.size.width>=462 and Feed.available()
    can_move = can_navigate and visible.size.width>=548 and visible.size.height>=474
    width = (438 if can_show else 294 if can_navigate else 160)+(83 if can_move else 0)
    badge = transparent(R(round(A.NSMidX(visible)-width/2),A.NSMinY(visible)+9,width,44))
    badge.setLevel_(A.NSFloatingWindowLevel+3)
    badge.setTitle_("结束数位板模式")
    bar = MDPDigitizerBar.alloc().initWithFrame_(R(0,0,width,44))
    badge.setContentView_(bar)
    button = action(bar,owner,R(width-152,3,149,38),"apply","stopDigitizer:")
    button.update_label("结束数位板模式",True)
    button.setToolTip_("将专业笔恢复到原有的光标基准屏")
    bar.navigation = (action(bar,owner,R(3,3,135,38),"navigate","toggleFocus:")
                      if can_navigate else None)
    bar.preview = (action(bar,owner,R(144,3,136,38),"canvas","toggleCanvas:")
                   if can_show else None)
    bar.move = (action(bar,owner,R(width-235,3,77,38),"edge","moveBar:")
                if can_move else None)
    if bar.move:
        bar.move.update_label("移到上方",True)
        bar.move.setToolTip_("移开控制栏，查看被遮住的画布边缘")
    bar.update_preview(plan,"off")
    return outline,badge
