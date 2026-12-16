"""Planar measurement in the tablet's local (unflipped) logical points."""
from dataclasses import dataclass
import math
import re
from .plane import Plane

KINDS = {"line":"线段","path":"折线","angle":"夹角","area":"面积"}
UNITS = ("mm","cm","m")
MAX_POINTS = 32
MAX_ITEMS = 32
HISTORY = 48
MIN_EDGE = 3.


def subtract(a,b):
    return a[0]-b[0],a[1]-b[1]


def cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def signed(a,b,p):
    return cross(subtract(b,a),subtract(p,a))


def segment_distance(p,a,b):
    ab = subtract(b,a)
    t = max(0.,min(1.,dot(subtract(p,a),ab)/max(1.e-15,dot(ab,ab))))
    return math.dist(p,(a[0]+ab[0]*t,a[1]+ab[1]*t))


def intersects(a,b,c,d):
    for axis in (0,1):
        if (max(a[axis],b[axis])+1.e-6<min(c[axis],d[axis]) or
                max(c[axis],d[axis])+1.e-6<min(a[axis],b[axis])):
            return False
    if any(segment_distance(p,x,y)<1.e-6 for p,x,y in
           ((a,c,d),(b,c,d),(c,a,b),(d,a,b))):
        return True
    return signed(a,b,c)*signed(a,b,d)<0 and signed(c,d,a)*signed(c,d,b)<0


def polygon_area(pts):
    return abs(math.fsum(signed(pts[0],pts[i-1],pts[i]) for i in range(2,len(pts))))*.5


def angle_radians(pts):
    a,o,b = pts
    u,v = subtract(a,o),subtract(b,o)
    return math.atan2(abs(cross(u,v)),dot(u,v))


def edges(kind,pts):
    yield from zip(pts,pts[1:])
    if kind=="area" and len(pts)>=3:
        yield pts[-1],pts[0]


def length(kind,pts):
    return math.fsum(math.dist(a,b) for a,b in edges(kind,pts))


def validate(kind,pts,size):
    low = 3 if kind in ("angle","area") else 2
    limit = {"line":2,"angle":3}.get(kind,MAX_POINTS)
    if kind not in KINDS or not low<=len(pts)<=limit:
        raise ValueError("请检查测点数量。")
    if not all(0<=x<=size[0] and 0<=y<=size[1] for x,y in pts):
        raise ValueError("测点需留在画面内。")
    if any(math.dist(a,b)<MIN_EDGE for a,b in edges(kind,pts)):
        raise ValueError("两点太近，请拉开间距。")
    if kind=="area":
        segments = tuple(edges(kind,pts))
        count = len(segments)
        for i,(a,b) in enumerate(segments):
            c = segments[(i+1)%count][1]
            if abs(signed(a,b,c))<1.e-6 and dot(subtract(a,b),subtract(c,b))>0:
                raise ValueError("边线重叠，请调整测点。")
            for j in range(i+2,count):
                if i==0 and j==count-1:
                    continue
                if intersects(a,b,*segments[j]):
                    raise ValueError("边界交叉，请调整测点。")
        if polygon_area(pts)<1.:
            raise ValueError("未围出有效面积。")


def numeric(value):
    s = str(value).strip()
    if not re.fullmatch(r"(?:[0-9]{1,7}(?:\.[0-9]{0,4})?|\.[0-9]{1,4})",s):
        raise ValueError("请输入正数，保留最多四位小数。")
    f = float(s)
    if not .0001<=f<=1000000:
        raise ValueError("已知长度须在 0.0001 到 1000000 之间。")
    return f


def number(value):
    if 0<abs(value)<1 or value>=1.e7:
        return f"{value:.6g}"
    return f"{value:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class Figure:
    no: int
    kind: str
    points: tuple


@dataclass(frozen=True)
class Scale:
    no: int
    length: float
    unit: str
    factor: float


def measured(points,scale):
    if isinstance(scale,Plane):
        return scale.points(points)
    if not scale:
        return points
    return tuple((x*scale.factor,y*scale.factor) for x,y in points)


def quantities(item,scale):
    kind,pts = item.kind,measured(item.points,scale)
    unit = scale.unit if scale else "pt"
    if kind=="angle":
        return math.degrees(angle_radians(pts)),"°",None
    distance = length(kind,pts)
    if kind=="area":
        return polygon_area(pts),unit+"²",distance
    return distance,unit,None


def reading(item,scale):
    n,unit,perimeter = quantities(item,scale)
    value = number(n)+("" if unit=="°" else " ")+unit
    return value,(f"周长 {number(perimeter)} {unit[:-1]}" if perimeter is not None else "")


def report(items,scale,example=False):
    if not items:
        raise ValueError("请先完成一次测量。")
    # Plain TSV, numeric columns without units. Every label comes from a fixed
    # vocabulary and each number is derived from validated, non-negative values.
    unit = scale.unit if scale else "pt"
    rows = ["编号\t类型\t数值\t单位\t周长\t周长单位\t说明"]
    detail,distances,areas = [],[],[]
    for item in items:
        n,suffix,perimeter = quantities(item,scale)
        base = scale and scale.no==item.no
        rows.append("\t".join((str(item.no),KINDS[item.kind],f"{n:.10g}",suffix,
                              f"{perimeter:.10g}" if perimeter is not None else "",
                              unit if perimeter is not None else "","定标基准" if base else "")))
        if item.kind in ("line","path") and not base:
            distances.append(n)
        if item.kind=="area" and not base:
            areas.append(n)
        if item.kind in ("path","area"):
            for i,(a,b) in enumerate(edges(item.kind,measured(item.points,scale)),1):
                d = math.dist(a,b)
                detail.append(f"{item.no}\t第 {i} 段\t{d:.10g}\t{unit}")
    if len(distances)>1:
        rows.append(f"合计\t线段和折线\t{math.fsum(distances):.10g}\t{unit}\t\t\t不含基准")
    if len(areas)>1:
        rows.append(f"合计\t面积\t{math.fsum(areas):.10g}\t{unit}²\t\t\t含重叠部分")
    if detail:
        rows += ["","原编号\t分段\t长度\t单位",*detail]
    rows += ["","双屏量尺"+(" · 练习图" if example else " · 平板")]
    if isinstance(scale,Plane):
        rows.append(f"四角定标 #{scale.no} = {scale.label()}，仅估算框内同一平面。分类合计不含基准。")
    else:
        rows.append(f"基准 #{scale.no} = {scale.length:.12g} {scale.unit}，仅适用于同一图面及缩放。"
                    if scale else "pt 为 macOS 逻辑点，与像素和物理尺寸不同。")
    return "\n".join(rows)


class Plan:
    def __init__(self,size):
        if not all(math.isfinite(n) and 32<=n<=100000 for n in size) or len(size)!=2:
            raise ValueError("无效画面尺寸。")
        self.size = tuple(size)
        self.items = ()
        self.scale = self.selected = None
        self.before,self.after = [],[]
        self.next_id = 1

    @property
    def chosen(self):
        return next((s for s in self.items if s.no==self.selected),None)

    @property
    def plane(self):
        return self.scale if isinstance(self.scale,Plane) else None

    def check_points(self,pts):
        if self.plane:
            self.plane.points(pts)

    def locked(self,no):
        return self.scale is not None and no==self.scale.no

    def _state(self):
        return self.items,self.scale,self.selected

    def _save(self):
        self.before = self.before[-(HISTORY-1):]+[self._state()]
        self.after.clear()

    def history(self,redo=False):
        src,dst = (self.after,self.before) if redo else (self.before,self.after)
        if src:
            dst.append(self._state())
            self.items,self.scale,self.selected = src.pop()

    def add(self,kind,pts):
        if len(self.items)>=MAX_ITEMS:
            raise ValueError(f"一轮最多记录 {MAX_ITEMS} 项。请先复制或删除。")
        pts = tuple(tuple(p) for p in pts)
        validate(kind,pts,self.size)
        self.check_points(pts)
        self._save()
        self.selected = self.next_id
        self.next_id += 1
        self.items += (Figure(self.selected,kind,pts),)

    def revise(self,pts):
        old = self.chosen
        if not old or old.points==pts:
            return
        if self.locked(old.no):
            raise ValueError("基准已锁定。请先解除定标。")
        pts = tuple(tuple(p) for p in pts)
        validate(old.kind,pts,self.size)
        self.check_points(pts)
        self._save()
        new = Figure(old.no,old.kind,pts)
        self.items = tuple(new if item is old else item for item in self.items)

    def remove(self):
        item = self.chosen
        if not item:
            return
        if self.locked(item.no):
            raise ValueError("请先解除定标，再删除基准。")
        self._save()
        index = self.items.index(item)
        self.items = tuple(s for s in self.items if s is not item)
        self.selected = self.items[min(index,len(self.items)-1)].no if self.items else None

    def clear(self):
        if self.items:
            self._save()
            self.items = ()
            self.selected = self.scale = None

    def calibrate(self,value,unit):
        item = self.chosen
        if self.scale:
            raise ValueError("请先解除原有定标。")
        if not item or item.kind!="line" or unit not in UNITS:
            raise ValueError("请选中一条线段作为基准。")
        d = length(item.kind,item.points)
        if d<24:
            raise ValueError("基准过短，请选一条至少 24 pt 的线段。")
        real = numeric(value)
        self._save()
        self.scale = Scale(item.no,real,unit,real/d)

    def reset_scale(self):
        if self.scale:
            self._save()
            self.scale = None

    def propose(self,width,height,unit):
        item = self.chosen
        if self.scale:
            raise ValueError("请先解除原有定标。")
        if not item or item.kind!="area" or len(item.points)!=4:
            raise ValueError("请选择沿矩形四角量出的四边形。")
        plane = Plane.build(item.no,item.points,numeric(width),numeric(height),unit)
        for figure in self.items:
            try:
                plane.points(figure.points)
            except ValueError:
                raise ValueError(f"第 {figure.no} 项在框外。请先调整该项或改选更大的矩形。") from None
        return plane

    def apply_plane(self,proposal):
        if not isinstance(proposal,Plane) or self.propose(
                format(proposal.width,".4f"),format(proposal.height,".4f"),proposal.unit)!=proposal:
            raise ValueError("基准已变，请重新确认四角。")
        self._save()
        self.scale = proposal

    def find(self,p,radius):
        """Prefer selected handles at shared vertices, then nearest movable edge."""
        ordered = sorted(reversed(self.items),key=lambda f:f.no!=self.selected)
        best = (math.inf,None,None)
        for figure in ordered:
            for i,q in enumerate(figure.points):
                d = math.dist(p,q)
                if d<=radius and d<best[0]:
                    best = d,figure,i
        if best[1]:
            return best[1:]
        for figure in ordered:
            d = min(segment_distance(p,a,b) for a,b in edges(figure.kind,figure.points))
            if d<=radius and d<best[0]:
                best = d,figure,None
        return best[1:]

    def shift(self,item,offset):
        x,y = zip(*item.points)
        dx = min(self.size[0]-max(x),max(-min(x),offset[0]))
        dy = min(self.size[1]-max(y),max(-min(y),offset[1]))
        return tuple((a+dx,b+dy) for a,b in item.points)
