"""Edit construction marks on the Mac. The tablet layer never takes events."""
from dataclasses import replace
import math

import AppKit as A
import Quartz as Q
import objc

from . import _chrome as C
from . import geometry as Geo
from . import guides as G
from . import paint as Paint
from . import street as Art

R,text,box,rgb = C.R,C.text,C.box,C.rgb
W,H = 834,562
TEAL = 0x087B74
BLUE,RED,BERRY = 0x235DBB,0xCF522D,0xAA3565
X = 584
PREVIEW = (17,105,550,340)
KNOB = dict(left=BLUE,right=RED,center=BLUE,height=BERRY,pin=TEAL)


def frame(view):
    """Stabilize the transform during a drag, including off-canvas points."""
    draft = view.owner.draft
    if draft.drag:
        return draft.drag[4]
    s = draft.now
    width,height = view.bounds().size
    w,h = view.owner.surface.size
    if draft.overview and s.mode==G.TWO:
        lo,hi = min(-.4,s.left),max(1.4,s.right)
    else:
        lo,hi = 0,1
    x,y,a,b = Geo.fit((w*(hi-lo),h),(18,18,width-36,height-36))
    return x-a*lo/(hi-lo),y,a/(hi-lo),b


def screen(area,p):
    x,y,w,h = area
    return x+p[0]*w,y+p[1]*h


def handle_points(guide,area):
    return {k:screen(area,(G.clamp(p[0]),p[1]) if guide.mode==G.TWO else p)
            for k,p in guide.handles().items()}


def _point(p,shade,r=7):
    x,y = p
    for radius,color in ((r+2,0xFFFFFF),(r,shade),(r*.37,0xFFFFFF)):
        rgb(color).setFill()
        A.NSBezierPath.bezierPathWithOvalInRect_(R(x-radius,y-radius,radius*2,radius*2)).fill()


def _segment(p,q,color,width=2):
    path = A.NSBezierPath.bezierPath()
    path.moveToPoint_(p)
    path.lineToPoint_(q)
    rgb(color).setStroke()
    path.setLineWidth_(width)
    path.stroke()


def _demo(c):
    if c.image is not Art.STORE or c.pose!=Geo.Pose():
        return None
    w,h = c.surface.size
    x,y,a,b = c.pose.rect(Art.STORE.size,c.surface.size)
    return G.Guide(G.TWO,left=(x+Art.LEFT*a/900)/w,right=(x+Art.RIGHT*a/900)/w,
                   height=(y+Art.HORIZON*b/600)/h,pin=((x+Art.POST*a/900)/w,(y+Art.BASE*b/600)/h))


class MDPTraceGuidePaper(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def acceptsFirstResponder(self):
        return True

    def needsPanelToBecomeKey(self):
        return True

    @objc.python_method
    def points(self):
        draft = self.owner.draft
        area = frame(self)
        if draft.overview:
            return {k:screen(area,p) for k,p in draft.now.handles().items()}
        return handle_points(draft.now,area)

    def mouseDown_(self,event):
        if not self.owner or not self.owner.draft:
            return
        self.window().makeFirstResponder_(self)
        self.pointer("begin",event)

    def mouseDragged_(self,event):
        self.pointer("move",event)

    def mouseUp_(self,event):
        self.pointer("end",event)

    @objc.python_method
    def pointer(self,phase,event):
        c = self.owner
        d = c and c.draft
        if not d or d.now.mode==G.OFF:
            return
        point = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
        if not all(math.isfinite(t) for t in point):
            return
        area = frame(self)
        x,y,w,h = area
        pos = (point[0]-x)/w,(point[1]-y)/h
        if phase=="begin":
            if d.drag:
                return
            d.note = ""
            inside = Geo.contains(area,(*point,0,0))
            key = "edge" if d.sample is not None else "pin"
            if d.sample is None:
                dist,handle = min((math.dist(p,point),k) for k,p in self.points().items())
                if dist<14:
                    if (not d.overview and handle in ("left","right") and
                            not 0<=getattr(d.now,handle)<=1):
                        d.overview = True
                        d.note = "已展开画外视野，现在可以拖动左右消点。"
                        refresh(c)
                        return
                    key = handle
                elif not inside:
                    return
            elif not inside:
                return
            d.drag = d.now,key,pos,pos,area
            d.selected = key if key!="edge" else "pin"
            refresh(c)
            return
        if not d.drag:
            return
        before,key,start,_,area = d.drag
        if key=="edge":
            pos = tuple(G.clamp(t) for t in pos)
            if phase=="end":
                d.drag = None
                d.trace((start,pos))
            else:
                d.drag = before,key,start,pos,area
        else:
            updated = before.drag(key,pos)
            if phase=="end":
                d.accept(updated)
            else:
                d.now = updated
        refresh(c)

    def keyDown_(self,event):
        c = self.owner
        d = c and c.draft
        if not d:
            return
        if event.keyCode()==53:
            if d.drag or d.sample is not None:
                d.cancel_drag()
                refresh(c)
            else:
                c.leave_guides(False)
            return
        dirs = {123:(-1,0),124:(1,0),125:(0,-1),126:(0,1)}
        if (event.keyCode() not in dirs or event.modifierFlags() & (
                A.NSEventModifierFlagCommand|A.NSEventModifierFlagControl|A.NSEventModifierFlagOption)):
            return objc.super(MDPTraceGuidePaper,self).keyDown_(event)
        if d.drag or d.sample is not None or not d.now.mode:
            return
        delta = dirs[event.keyCode()]
        n = 10 if event.modifierFlags()&A.NSEventModifierFlagShift else 1
        key = d.selected if d.selected in d.now.handles() else "pin"
        origin = d.now.handles()[key]
        d.accept(d.now.drag(key,tuple(x+v*n/limit for x,v,limit in zip(origin,delta,c.surface.size))))
        refresh(c)

    def drawRect_(self,dirty):
        c = self.owner
        d = c and c.draft
        if not d:
            return
        s = d.now
        w,h = self.bounds().size
        box(R(1,1,w-2,h-2),13,rgb(0x243134 if C.dark() else 0xDDE6E5))
        area = frame(self)
        box(R(*area),0,rgb(0xFCFBF6),rgb(0x526568,.4))
        ctx = A.NSGraphicsContext.currentContext().CGContext()
        surface = Geo.Surface((0,0,w,h),area,c.surface.size)
        tracing = d.sample is not None
        if not s.alone or tracing:
            Paint.render(ctx,surface,c.image,c.pose,c.grid,.94 if tracing else .68)
        if not tracing:
            Paint.guides(ctx,surface,s,.77,.86)
        if c.surface.level>1:
            x,y,u,v = c.surface.crop
            a,b = screen(area,(x,1-y-v))
            frame_rect = R(a,b,u*area[2],v*area[3])
            box(frame_rect,0,rgb(TEAL,.09))
            for value,width in ((0xFFFFFF,4.),(TEAL,2.)):
                outline = A.NSBezierPath.bezierPathWithRect_(frame_rect)
                outline.setLineWidth_(width)
                rgb(value).setStroke()
                outline.stroke()
        if tracing:
            segments = d.sample+([d.drag[2:4]] if d.drag else [])
            for i,(p,q) in enumerate(segments):
                ink = (BLUE,RED)[i]
                a,b = screen(area,p),screen(area,q)
                _segment(a,b,0xFFFFFF,4)
                _segment(a,b,ink,2)
                for end in (a,b):
                    _point(end,ink,4)
            return
        if d.overview and s.mode==G.TWO:
            _segment(screen(area,(s.left,s.height)),screen(area,(s.right,s.height)),BERRY,1.1)
        for key,point in reversed(tuple(self.points().items())):
            _point(point,KNOB[key],8 if key==d.selected else 6)
            if key in ("left","right") and not d.overview and not 0<=getattr(s,key)<=1:
                text("‹" if key=="left" else "›",R(point[0]-7,point[1]-10,14,20),15,
                     color=rgb(0xFFFFFF),bold=True,align="center")


class MDPTraceGuideView(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        c = self.owner
        d = c and c.draft
        if not d:
            return
        s = d.now
        dim = A.NSColor.secondaryLabelColor()
        accent = rgb(0x6CD8D0 if C.dark() else TEAL)
        text("绘画辅助线",R(21,H-56,163,43),22,bold=True)
        text("整张画布   ·   "+c.caption(),R(168,H-53,360,36),13,color=dim)
        text("平板仍显示原设置" if c.live else "正在预览",R(W-267,H-53,245,36),13,
             color=accent,bold=True,align="right")
        text("线条密度",R(X,411,220,28),14,bold=True)
        caption = ("选一个画法开始。","拖动蓝点确定消点。",
                   "蓝、橙两点分别控制两侧方向。","两组斜线与水平成 30°。","横线、竖线间距相等。")[s.mode]
        text(caption,R(X,225,237,25),13,bold=True)
        more = ("关闭后只绘制原底图。","绿点标出要对齐的参考位置。",
                "拖动紫点调整共同的水平线。","拖动绿点对齐三条主轴。","拖动绿点移动网格原点。")[s.mode]
        text(more,R(X,201,231,24),12,color=dim)
        if s.mode==G.TWO:
            detail = f"左 {s.left:.0%}    右 {s.right:.0%}    高 {s.height:.0%}"
        elif s.mode==G.ONE:
            detail = f"横向 {s.center:.1%}    高度 {s.height:.1%}"
        elif s.mode:
            detail = f"间距约 {s.spacing(c.surface.size):.1f} 画布点"
        else:
            detail = "不显示辅助线"
        text(detail,R(X,168,232,26),12.5,bold=True,mono=True,color=accent)
        hint = ("沿第一条边从头到尾拖一条线。按 Esc 取消取线。" if d.sample==[] else
                "再沿指向同一消点的另一条边拖线，例如同一面墙的屋顶和墙脚。" if d.sample else
                "绿色方框表示平板当前的精绘区。辅助线锚定在整张画布上。" if c.surface.level>1 else
                "点画布可移动绿色参考点，方向键微调。辅助线留在画布上，移动底图不会带动它。")
        text(d.note or hint,R(21,64,W-42,33),13,color=dim)
        text("辅助线只作参考，不改变笔尖落点或作品。",R(20,14,384,36),12.5,color=dim)


def create(owner,cls):
    view = MDPTraceGuideView.alloc().initWithFrame_(R(0,0,W,H))
    view.owner = owner
    paper = MDPTraceGuidePaper.alloc().initWithFrame_(R(*PREVIEW))
    paper.owner = owner
    paper.setAccessibilityLabel_("原始画布与可拖动消点")
    view.addSubview_(paper)
    buttons = {}
    def add(key,title,x,y,w,tip=None):
        buttons[key] = C.button(cls,view,owner,(x,y,w,36),key,title,accent=TEAL,
                                style="primary" if key=="apply" else "plain",
                                action="guideAction:",tip=tip)
    for i,name in enumerate(G.NAMES):
        add(f"mode{i}",name,18+161*i,457,154)
    for i,n in enumerate(G.SPACING):
        add(f"step{n}",("疏","标准","密","细密")[i],X+i*59,370,55)
    add("trace","沿图取线",X,317,110,"沿同一面墙的两条边拖线，用延长线的交点定位消点")
    add("wide","画外消点",X+117,317,114,"展开画布两侧，调整画面以外的消点")
    add("alone","只看线",X,270,110,"隐藏底图，保留画布辅助线")
    add("study","街角示范",X+117,270,114,"使用居中街角练习图的实际消点")
    add("undo","撤销",X,113,69)
    add("redo","重做",X+74,113,69)
    add("reset","复位",X+148,113,83)
    add("hide","隐藏平板底图",W-369,14,126)
    add("cancel","取消",W-235,14,84)
    add("apply","采用辅助线",W-144,14,126)
    return view,paper,buttons


def refresh(c):
    d = c.draft
    if not d:
        return
    s = d.now
    buttons = c.guide_buttons
    for i in range(len(G.NAMES)):
        C.state(buttons[f"mode{i}"],active=s.mode==i)
    for n in G.SPACING:
        C.state(buttons[f"step{n}"],active=s.density==n,enabled=bool(s.mode))
    C.state(buttons["trace"],enabled=s.mode in (G.ONE,G.TWO),active=d.sample is not None,
            caption="取消取线" if d.sample is not None else "沿图取线")
    C.state(buttons["wide"],enabled=s.mode==G.TWO,active=d.overview)
    C.state(buttons["alone"],enabled=bool(s.mode),active=s.alone)
    C.state(buttons["study"],enabled=bool(_demo(c)))
    C.state(buttons["undo"],enabled=bool(d.stack))
    C.state(buttons["redo"],enabled=bool(d.redo))
    C.state(buttons["hide"],enabled=c.live)
    buttons["hide"].setHidden_(not c.live)
    C.state(buttons["apply"],caption=("确认并更新平板" if c.live else "采用辅助线" if s.mode else "关闭辅助线"))
    c.studio.setNeedsDisplay_(True)
    c.paper.setNeedsDisplay_(True)


def choose(c,key):
    d = c.draft
    if key=="hide":
        c.conceal()
        c.refresh()
    elif key in ("apply","cancel"):
        c.leave_guides(key=="apply")
        return
    elif not d.drag:
        s = d.now
        if key.startswith("mode"):
            d.accept(s.change(int(key[4:])))
            d.overview = False
            d.selected = "pin"
        elif key.startswith("step"):
            d.accept(replace(s,density=int(key[4:])))
        elif key=="wide":
            d.cancel_drag()
            d.overview = not d.overview
        elif key=="trace":
            active = d.sample is not None
            d.cancel_drag()
            d.overview = False
            if not active:
                d.sample = []
        elif key=="alone":
            d.accept(replace(s,alone=not s.alone))
        elif key=="study":
            candidate = _demo(c)
            if candidate:
                d.accept(candidate)
                d.overview = True
                d.note = "蓝、橙消点分别位于两面墙的延长线上。回到正常视野，试试沿图取线。"
        elif key in ("undo","redo"):
            d.undo(key=="redo")
            if d.now.mode!=G.TWO:
                d.overview = False
        elif key=="reset":
            d.accept(G.Guide(s.mode))
            d.overview = False
    refresh(c)
    if c.draft:
        c.win.makeFirstResponder_(c.paper)
