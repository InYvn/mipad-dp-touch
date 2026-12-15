"""Local selection over vector marks only. Never read a screen or the clipboard."""
from dataclasses import replace
import math
import AppKit as A
import Quartz as Q
from . import _chrome as C
from . import _ink as I
from . import _paint as Paint


def bounds(marks,size):
    """Visible ink bounds in points, including arrow wings and round caps."""
    w,h = size
    left,bottom,right,top = w,h,0.,0.
    for mark in marks:
        a,b,c,d = mark.bounds
        x,y,u,v = a*w,b*h,c*w,d*h
        if mark.tool=="arrow":
            points = [pt for group in I.outline(mark,size) for pt in group]
            x,y = min(p[0] for p in points),min(p[1] for p in points)
            u,v = max(p[0] for p in points),max(p[1] for p in points)
        margin = mark.width(size)*(.75 if mark.tool=="pen" else .5)
        left,bottom = min(left,x-margin),min(bottom,y-margin)
        right,top = max(right,u+margin),max(top,v+margin)
    return max(0.,left),max(0.,bottom),min(w,right),min(h,top)


def cutout(marks,size):
    if not marks:
        raise ValueError("请先选中笔迹。")
    a,b,c,d = bounds(marks,size)
    w,h = size
    x,y = max(0,math.floor(a)-6),max(0,math.floor(b)-6)
    width,height = min(w,math.ceil(c)+6)-x,min(h,math.ceil(d)+6)-y
    board = I.Board()
    board.strokes = tuple(replace(s,weight=s.width(size)/min(width,height),
                                  points=tuple(((u*w-x)/width,(v*h-y)/height,p)
                                               for u,v,p in s.points)) for s in marks)
    return Paint.png(board,(width,height),scale=max(2.,min(4.,1400/max(width,height))))


def publish(data,*,pasteboard=None):
    """Prepare the PNG completely before touching the explicit copy destination."""
    item = A.NSPasteboardItem.alloc().init()
    if not data or not item.setData_forType_(data,A.NSPasteboardTypePNG):
        raise ValueError("无法创建透明笔迹图片。")
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    if not pasteboard.writeObjects_([item]):
        raise ValueError("未能复制笔迹，请重试。")


class Selection:
    def __init__(self):
        self.close()

    @property
    def active(self):
        return self.board is not None

    def close(self):
        self.board = self.base = None
        self.marks = ()
        self.hint = ""
        self.abort()

    def abort(self):
        self.origin = self.tip = None
        self.preview = None
        self.moving = False
        self.offset = (0.,0.)

    def _choose(self,marks):
        self.base = self.board.strokes
        self.marks = tuple(marks)
        if self.marks==self.base:
            self.marks = self.base
        self.hint = ""
        self.abort()

    def toggle(self,board):
        if self.active:
            self.close()
        else:
            board.cancel()
            board.notice = ""
            self.board = board
            self._choose(())

    def sync(self,board):
        if self.board is not board:
            self.close()
        elif self.base is not board.strokes:
            self._choose(())

    def _pick(self,size):
        x,y = self.origin
        u,v = self.tip
        if math.hypot(x-u,y-v)<5:
            hit = next((m for m in reversed(self.base) if I.hit(m,size,(u,v),(u,v),6)),None)
            return (hit,) if hit else ()
        w,h = size
        left,bottom = (min(x,u)-1)/w,(min(y,v)-1)/h
        right,top = (max(x,u)+1)/w,(max(y,v)+1)/h
        return tuple(m for m in self.base if m.bounds[0]>=left and m.bounds[1]>=bottom
                     and m.bounds[2]<=right and m.bounds[3]<=top)

    def pointer(self,phase,point,size):
        """A drag only commits on release. Page switches and cancellation discard it."""
        if not self.active or phase not in ("begin","move","end"):
            return
        if self.base is not self.board.strokes:
            self._choose(())
            return
        if not all(math.isfinite(p) for p in point):
            self.abort()
            return
        w,h = size
        x,y = point
        if phase=="begin":
            self.abort()
            self.hint = ""
            if not (0<=x<=w and 0<=y<=h):
                return
            self.origin,self.size = point,size
            if self.marks:
                self.extent = a,b,c,d = bounds(self.marks,size)
                self.moving = a-6<=x<=c+6 and b-6<=y<=d+6
        if self.origin is None or self.size!=size:
            self.abort()
            return
        self.tip = min(max(x,0.),w),min(max(y,0.),h)
        if self.moving:
            a,b,c,d = self.extent
            self.offset = (min(w-c,max(-a,self.tip[0]-self.origin[0])),
                           min(h-d,max(-b,self.tip[1]-self.origin[1])))
        if phase=="end":
            if not self.moving:
                self._choose(self._pick(size))
                if not self.marks:
                    self.hint = "未选中 · 请框住完整笔迹"
            elif math.hypot(*self.offset)>=1:
                self._transform(size,1.,*self.offset)
            else:
                self.abort()

    def _transform(self,size,factor,dx,dy):
        selected = set(self.marks)
        w,h = size
        def project(x,y,p):
            return (min(1.,max(0.,x*factor+dx/w)),min(1.,max(0.,y*factor+dy/h)),p)
        new = {s:replace(s,weight=s.weight*factor,points=tuple(project(*pt) for pt in s.points))
               for s in self.marks}
        self.board._replace(tuple(new[s] if s in selected else s for s in self.base))
        self._choose(new[s] for s in self.marks)

    def scale(self,size,factor):
        a,b,c,d = bounds(self.marks,size)
        w,h = size
        if factor>1:
            factor = min(factor,w/max(c-a,1.),h/max(d-b,1.))
            if factor<1.001 or max(m.weight*factor for m in self.marks)>8:
                self.hint = "已经放到最大"
                return
        elif max(c-a,d-b)*factor<6 or min(m.weight*factor for m in self.marks)<.0001:
            self.hint = "已经缩到最小"
            return
        dx = min(w-c*factor,max(-a*factor,(a+c)*(1-factor)/2))
        dy = min(h-d*factor,max(-b*factor,(b+d)*(1-factor)/2))
        self._transform(size,factor,dx,dy)

    def action(self,key,board,size):
        self.sync(board)
        if key=="select":
            self.toggle(board)
        elif not self.active:
            return
        elif key=="selAll":
            self._choose(board.strokes)
        elif key=="selNone":
            self._choose(())
        elif not self.marks:
            return
        elif key=="selCopy":
            try:
                publish(cutout(self.marks,size))
                self.hint = "已复制透明笔迹 · 可在 Mac 上粘贴"
            except Exception:
                self.hint = "无法复制笔迹，请重试"
        elif key=="selDelete":
            selected = set(self.marks)
            board._replace(tuple(s for s in board.strokes if s not in selected))
            self._choose(())
            self.hint = "已删除选中笔迹 · 可撤回"
        elif key in ("selShrink","selGrow"):
            self.scale(size,1/1.15 if key=="selShrink" else 1.15)

    def draw(self,ctx,renderer,area):
        """Never called for the audience, next slide, printed or exported artwork."""
        if not self.active or self.base is not self.board.strokes:
            return
        x,y,w,h = area
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextClipToRect(ctx,Q.CGRectMake(0,0,w,h))
            if self.origin and not self.moving:
                a,b = self.origin
                c,d = self.tip
                a,b,c,d = min(a,c),min(b,d),max(a,c),max(b,d)
            elif self.marks:
                a,b,c,d = self.extent if self.moving else bounds(self.marks,(w,h))
                dx,dy = self.offset
                a,b,c,d = a+dx-4,b+dy-4,c+dx+4,d+dy+4
                if self.moving and math.hypot(dx,dy)>1:
                    if self.preview is None:
                        self.preview = Paint.Renderer()
                    Q.CGContextSaveGState(ctx)
                    try:
                        Q.CGContextTranslateCTM(ctx,dx,dy)
                        Q.CGContextSetAlpha(ctx,.72)
                        renderer.show_selection(ctx,self.marks,(w,h),self.preview)
                    finally:
                        Q.CGContextRestoreGState(ctx)
            else:
                a=b=c=d=0
            if c>a and d>b:
                box = Q.CGRectMake(a,b,c-a,d-b)
                Q.CGContextSetRGBFillColor(ctx,.13,.42,.95,.085)
                Q.CGContextFillRect(ctx,box)
                Q.CGContextSetRGBStrokeColor(ctx,1,1,1,.85)
                Q.CGContextSetLineWidth(ctx,2.6)
                Q.CGContextStrokeRect(ctx,box)
                Q.CGContextSetRGBStrokeColor(ctx,.12,.36,.90,1)
                Q.CGContextSetLineWidth(ctx,1.6)
                Q.CGContextSetLineDash(ctx,0,(6.,4.),2)
                Q.CGContextStrokeRect(ctx,box)
            if self.origin is None:
                hint = self.hint or (f"已选 {len(self.marks)} 笔 · 拖动可移动" if self.marks
                                     else "点选一笔，或拖框选中完整笔迹")
                width = min(w-8,245)
                if width>40 and h>46:
                    left = min(max(4,(a+c-width)/2),w-width-4) if self.marks else (w-width)/2
                    low = (d+10 if d+42<=h else max(4,b-40)) if self.marks else h-42
                    C.box(C.R(left,low,width,29),9,C.rgb(0x17294C,.93))
                    C.text(hint,C.R(left+4,low,width-8,29),11.5,color=C.rgb(0xFFFFFF),align="center")
        finally:
            Q.CGContextRestoreGState(ctx)
