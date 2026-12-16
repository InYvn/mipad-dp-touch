"""Pointer tracking for the practice sheet and the independent tablet overlay."""
import math

from . import geometry as G

SAMPLE = (620.,370.)
QUAD = ((126.,309.),(483.,285.),(590.,51.),(36.,80.))
COLS = 4
NUDGE = {"left":(-1.,0.),"up":(0.,1.),"down":(0.,-1.),"right":(1.,0.)}


def example():
    sheet = G.Plan(SAMPLE)
    sheet.add("line",((65.,55.),(305.,55.)))
    sheet.calibrate("6","m")
    sheet.add("angle",((355.,178.),(355.,110.),(480.,182.)))
    sheet.add("area",((65.,111.),(305.,111.),(305.,271.),(65.,271.)))
    sheet.before.clear()
    return sheet


def tilted():
    """A desk mat, 60 × 40 cm, with an inset 20 × 12 cm memo."""
    sheet = G.Plan(SAMPLE)
    sheet.add("area",QUAD)
    frame = sheet.propose("60","40","cm")
    sheet.apply_plane(frame)
    def piece(kind,*points):
        sheet.add(kind,tuple(frame.observed(u/60,v/40) for u,v in points))
    piece("area",(7,8),(27,8),(27,20),(7,20))
    piece("line",(9,32),(33,32))
    piece("angle",(49,8),(39,8),(39,21))
    sheet.selected = 2
    sheet.before.clear()
    return sheet


def pair(layout):
    if not layout or layout.get("mirrored") or layout.get("pen_area"):
        return None
    screens = layout["screens"]
    ids = {s["id"]:s for s in screens}
    main,pad = ids.get(layout["primary"]),ids.get(layout["tablet"])
    if (len(screens)!=2 or not pad or not main or pad is main or layout["drawing"]!=pad["id"]
            or pad["visible"][2]<490 or pad["visible"][3]<350):
        return None
    for screen in (main,pad):
        x,y,w,h = screen["frame"]
        a,b,u,v = screen["visible"]
        if not (w>0 and h>0 and x<=a<a+u<=x+w and y<=b<b+v<=y+h):
            return None
    x,y,w,h = main["frame"]
    a,b,u,v = pad["frame"]
    if x<a+u and a<x+w and y<b+v and b<y+h:
        return None
    return main,pad


def frame(size,bounds):
    w,h = size
    width,height = bounds
    ratio = min(width/w,height/h)
    return (width-w*ratio)/2,(height-h*ratio)/2,ratio


def local(p,transform):
    x,y,k = transform
    return (p[0]-x)/k,(p[1]-y)/k


def project(p,transform):
    x,y,k = transform
    return x+p[0]*k,y+p[1]*k


class Session:
    def __init__(self,plan):
        self.plan = plan
        self.kind = "line"
        self.snap = True
        self.anchor = None
        self.notice = ""
        self.pending = ()
        self.abort()

    def abort(self):
        self.origin = self.first = self.cursor = self.proposed = self.handle = self.target = None
        self.snapped = False

    def reset(self,kind=None):
        self.abort()
        self.pending = ()
        self.notice = ""
        self.anchor = None
        if kind:
            self.kind = kind

    def set_tool(self,kind):
        if kind not in (*G.KINDS,"edit"):
            return
        self.reset(kind)

    @property
    def closable(self):
        return ((self.kind=="path" and len(self.pending)>=2)
                or (self.kind=="area" and len(self.pending)>=3))

    @property
    def focus(self):
        item = self.plan.chosen
        if (self.anchor and self.kind=="edit" and item and self.anchor[0]==item.no
                and self.anchor[1]<len(item.points) and not self.plan.locked(item.no)):
            return item.points[self.anchor[1]]

    @property
    def hint(self):
        if self.notice:
            return self.notice
        if self.kind=="edit":
            if self.plan.chosen and self.plan.locked(self.plan.selected):
                return "基准已锁定。可在 Mac 解除定标。"
            if self.focus is not None:
                return f"已选第 {self.anchor[1]+1} 个点。点方向键微调，每次 1 pt。"
            return "点选线条。拖端点微调，拖边线平移整项。"
        if self.kind=="line":
            if not self.pending and self.plan.scale:
                return "在四角框内拖出线段或点两端。" if self.plan.plane else "拖出线段或点两端，按基准线换算。"
            return "点终点完成线段。" if self.pending else "拖出线段或点两端。在 Mac 选线段定标。"
        if self.kind=="angle":
            return ("点第一条边上的点。","点角的顶点。","点另一条边上的点，测量较小夹角。")[len(self.pending)]
        if len(self.pending)>=G.MAX_POINTS:
            return "已达 32 点。点「完成」或「退点」。"
        if self.kind=="area":
            return "点回起点或点「完成」围合区域。" if self.closable else "依次点出边界，至少三个点。"
        return "继续沿路线点按，点「完成」结束。" if self.pending else "依次点出路径，至少两点。"

    def _snap(self,p,radius,origin=None):
        self.snapped = False
        if self.snap:
            candidates = [q for item in self.plan.items if item is not self.target for q in item.points]
            best = min(candidates,key=lambda q:math.dist(q,p),default=None)
            if best is not None and math.dist(best,p)<=radius:
                self.snapped = True
                return best
            if origin is not None and not self.plan.plane:
                dx,dy = map(abs,G.subtract(p,origin))
                small = min(radius,max(dx,dy)*.09)
                if min(dx,dy)<=small and max(dx,dy)>=G.MIN_EDGE:
                    self.snapped = True
                    return (origin[0],p[1]) if dx<=dy else (p[0],origin[1])
        return p

    def _commit(self,points):
        self.plan.add(self.kind,points)
        self.reset()

    def finish(self):
        if self.closable:
            try:
                self._commit(self.pending)
            except ValueError as err:
                self.notice = str(err)

    def _point(self,p,radius,ending):
        if self.kind=="edit":
            if not self.target or self.plan.locked(self.target.no):
                return
            item = self.target
            if math.dist(p,self.origin)<max(1.,radius*.2):
                self.proposed = item.points
            elif self.handle is not None:
                pts = list(item.points)
                pts[self.handle] = self._snap(p,radius)
                self.proposed = tuple(pts)
            else:
                self.proposed = self.plan.shift(item,G.subtract(p,self.origin))
            self.cursor = self.proposed[self.handle] if self.handle is not None else p
            if ending:
                self.plan.revise(self.proposed)
            return
        # Either tap successive points or draw the initial segment in one stroke.
        pts = self.pending
        if not pts and math.dist(self.origin,p)>=max(G.MIN_EDGE,radius*.65):
            pts = (self.first,)
        if self.kind=="area" and len(pts)>=3 and math.dist(p,pts[0])<=radius:
            self.cursor,self.proposed = pts[0],pts
            if ending:
                self._commit(pts)
            return
        if len(pts)>=G.MAX_POINTS:
            raise ValueError("一项最多 32 点，请先完成或退点。")
        q = self._snap(p,radius,pts[-1] if pts else None)
        self.cursor,self.proposed = q,pts+(q,)
        if not ending:
            return
        self.plan.check_points(self.proposed)
        if pts and math.dist(q,pts[-1])<G.MIN_EDGE:
            raise ValueError("点距过小，请换一点或关闭吸附。")
        if ((self.kind=="line" and len(pts)==1) or (self.kind=="angle" and len(pts)==2)):
            self._commit(self.proposed)
        else:
            self.pending = self.proposed

    def pointer(self,phase,p,ratio=1.):
        w,h = self.plan.size
        if (phase not in ("begin","move","end") or not math.isfinite(ratio) or ratio<=0 or
                not all(math.isfinite(c) for c in p)):
            self.abort()
            return
        radius = min(24.,10/ratio)
        x,y = p
        if phase=="begin":
            self.abort()
            self.notice = ""
            if not (0<=x<=w and 0<=y<=h):
                return
            if self.kind=="edit":
                self.anchor = None
                self.target,self.handle = self.plan.find(p,radius)
                if not self.target:
                    self.plan.selected = None
                    return
                self.plan.selected = self.target.no
                if self.handle is not None:
                    self.anchor = (self.target.no,self.handle)
            self.origin = p
            self.first = p if self.kind=="edit" or self.pending else self._snap(p,radius)
        if self.origin is None:
            return
        try:
            self._point((max(0.,min(x,w)),max(0.,min(y,h))),radius,phase=="end")
        except ValueError as err:
            self.notice = str(err)
        finally:
            if phase=="end":
                self.abort()

    def readout(self):
        if self.proposed:
            kind = self.target.kind if self.target else self.kind
            pts = self.proposed
        elif self.pending:
            kind,pts = self.kind,self.pending
        elif self.plan.chosen:
            item = self.plan.chosen
            return G.reading(item,self.plan.scale)
        else:
            return "—",""
        if len(pts)<(3 if kind in ("angle","area") else 2):
            return f"{len(pts)} 点",""
        try:
            G.validate(kind,pts,self.plan.size)
            self.plan.check_points(pts)
        except ValueError:
            return "待调整",""
        return G.reading(G.Figure(0,kind,pts),self.plan.scale)

    def command(self,key):
        self.abort()
        self.notice = ""
        plan = self.plan
        if key in (*G.KINDS,"edit"):
            self.set_tool(key)
        elif key in NUDGE and self.focus is not None:
            x,y = self.focus
            dx,dy = NUDGE[key]
            pts = list(plan.chosen.points)
            pts[self.anchor[1]] = (x+dx,y+dy)
            try:
                plan.revise(pts)
            except ValueError as err:
                self.notice = str(err)
        elif key=="snap":
            self.snap = not self.snap
        elif key=="finish":
            self.finish()
        elif key=="step":
            self.pending = self.pending[:-1]
        elif key in ("undo","redo") and not self.pending:
            plan.history(key=="redo")
        elif key=="delete" and not self.pending:
            try:
                plan.remove()
            except ValueError as err:
                self.notice = str(err)
        elif key=="clear":
            self.reset()
            plan.clear()
