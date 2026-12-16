"""Paginate complete measurements, keeping each shape with all of its sides."""
from dataclasses import dataclass
import math

from . import geometry as G

SIZE = (595,842)
TOP,BOTTOM = 370,58
ROW,STEP,COLS = 54,19,4


@dataclass(frozen=True)
class Row:
    item: G.Figure
    main: str
    extra: str
    sides: tuple

    @property
    def height(self):
        return ROW+STEP*((len(self.sides)+COLS-1)//COLS)


def row(item,scale):
    main,extra = G.reading(item,scale)
    sides = ()
    if item.kind in ("path","area"):
        edges = G.edges(item.kind,G.measured(item.points,scale))
        sides = tuple(G.number(math.dist(a,b)) for a,b in edges)
    return Row(item,main,extra,sides)


def paginate(items,scale):
    if not 0<len(items)<=G.MAX_ITEMS:
        raise ValueError("请先完成一项测量。")
    pages,rows,space = [],[],TOP-BOTTOM
    for item in items:
        entry = row(item,scale)
        if entry.height>TOP-BOTTOM:
            raise ValueError("测点数量超出单页排版范围。")
        if space<entry.height:
            pages.append(tuple(rows))
            rows,space = [],TOP-BOTTOM
        rows.append(entry)
        space -= entry.height
    return tuple([*pages,tuple(rows)])


def totals(items,scale):
    lengths,areas = [],[]
    unit = scale.unit if scale else "pt"
    for item in items:
        if scale and scale.no==item.no:
            continue
        if item.kind in ("line","path"):
            lengths.append(G.quantities(item,scale)[0])
        elif item.kind=="area":
            areas.append(G.quantities(item,scale)[0])
    return (G.number(math.fsum(lengths))+" "+unit if lengths else "—",
            G.number(math.fsum(areas))+" "+unit+"²" if areas else "—")


def legend(scale):
    if isinstance(scale,G.Plane):
        return f"四角定标  #{scale.no}     {scale.label()}     ·     仅估算框内同平面"
    if scale:
        return f"线段定标  #{scale.no}     {scale.length:.12g} {scale.unit}     ·     两轴同比例换算"
    return "未定标     ·     pt 为 macOS 逻辑点，与像素和实际尺寸不同"


def badges(anchors,rect):
    """Short leaders, with non-overlapping labels even for coincident starts."""
    x,y,w,h = rect
    taken = []
    for ax,ay in anchors:
        options = []
        for distance in (13.,24.,38.,53.,74.,98.):
            for i in (2,6,14,10,4,12,0,8,1,3,5,7,9,11,13,15):
                t = math.pi*i/8
                u,v = ax+distance*math.cos(t),ay+distance*math.sin(t)
                if not (x+12<=u<=x+w-12 and y+10<=v<=y+h-10):
                    continue
                if any(abs(a-u)<25 and abs(b-v)<20 for a,b in taken):
                    continue
                penalty = 40 if any(abs(a-u)<13 and abs(b-v)<11 for a,b in anchors) else 0
                options.append((distance+penalty,(u,v)))
            if options and min(a for a,_ in options)<=distance:
                break
        if not options:
            raise ValueError("测点过于集中，请减少记录后导出。")
        taken.append(min(options,key=lambda a:a[0])[1])
    return tuple(taken)
