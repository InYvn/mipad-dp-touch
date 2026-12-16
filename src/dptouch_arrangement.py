"""Relative geometry of a verified companion display and a DP-in tablet.

The reference display (primary/main) is always the non-tablet. Coordinates
are integral Quartz points relative to its upper left, even when the tablet
owns (0, 0). Send an edge and alignment to the worker, never a new origin.
"""
from dataclasses import dataclass, replace
import struct


SIDES = ("left","right","top","bottom")
LABELS = ("左侧","右侧","上方","下方")
ALIGN = (0,1,2)
OPERATION = 0x50
DETAILS = struct.Struct("!BBHHHHiiHHBB")
KEEP_OFFSET = 255


def _ints(values):
    return isinstance(values,tuple) and len(values)==2 and all(type(n) is int for n in values)


def _offset(first,second,alignment):
    return (first-second)*alignment//2


@dataclass(frozen=True)
class Layout:
    primary: int
    tablet: int
    main: tuple
    panel: tuple
    origin: tuple
    rotations: tuple
    tablet_primary: bool = False

    def __post_init__(self):
        if (type(self.tablet_primary) is not bool or
                not _ints((self.primary,self.tablet)) or self.primary==self.tablet or
                not all(0<i<=0xffffffff for i in (self.primary,self.tablet)) or
                not all(_ints(t) for t in (self.main,self.panel,self.origin,self.rotations)) or
                not all(100<=n<=32768 for n in (*self.main,*self.panel)) or
                not all(r in (0,90,180,270) for r in self.rotations) or not self.edge):
            raise ValueError("无法确认两屏的尺寸、方向或相邻边。")

    @property
    def secondary_origin(self):
        """Origin of the non-main display in the proposed coordinate system."""
        x,y = self.origin
        return (self.primary,-x,-y) if self.tablet_primary else (self.tablet,x,y)

    @property
    def main_id(self):
        return self.tablet if self.tablet_primary else self.primary

    def with_main(self,tablet_primary):
        """Translate the desktop as a unit, including any custom offset."""
        return replace(self,tablet_primary=tablet_primary)

    def proposed(self,edge,align,switch_main,*,panel=None):
        if type(switch_main) is not bool:
            raise ValueError("主屏选项无效。")
        if align is None:
            # An arbitrary origin can never be supplied by the client. A
            # main-only change reuses the independently verified geometry.
            if not switch_main or edge!=self.edge or panel is not None:
                raise ValueError("请选择边缘对齐方式。")
            target = self
        else:
            target = self.place(edge,align,panel=panel)
        return target.with_main(not self.tablet_primary) if switch_main else target

    @property
    def edge(self):
        x,y = self.origin
        w,h = self.panel
        mw,mh = self.main
        if -h<y<mh:
            if x+w==0:
                return "left"
            if x==mw:
                return "right"
        if -w<x<mw:
            if y+h==0:
                return "top"
            if y==mh:
                return "bottom"
        return None

    @property
    def name(self):
        return LABELS[SIDES.index(self.edge)]+"排列"

    @property
    def common(self):
        """Length of the edge available for moving the pointer between screens."""
        axis = int(self.edge in ("left","right"))
        p = self.origin[axis]
        return min(self.main[axis],p+self.panel[axis])-max(0,p)

    def place(self,edge,align,*,panel=None):
        if (edge not in SIDES or type(align) is not int or align not in ALIGN or
                (panel is not None and not _ints(panel))):
            raise ValueError("请选择平板位置和对齐方式。")
        w,h = self.panel if panel is None else panel
        mw,mh = self.main
        if edge in ("left","right"):
            origin = (-w if edge=="left" else mw),_offset(mh,h,align)
        else:
            origin = _offset(mw,w,align),(-h if edge=="top" else mh)
        return replace(self,panel=(w,h),origin=origin)

    @property
    def alignment(self):
        # Equal-sized edges have no separate start / end alignment.
        for i in (1,0,2):
            if self.place(self.edge,i).origin==self.origin:
                return i
        return None

    def diagram(self,rect):
        """Scale both displays together and flip Y for an AppKit view."""
        x,y,w,h = rect
        u,v = self.origin
        mw,mh = self.main
        pw,ph = self.panel
        left,top = min(0,u),min(0,v)
        width,height = max(mw,u+pw)-left,max(mh,v+ph)-top
        s = min(w/width,h/height)
        x0,y0 = x+(w-width*s)/2-left*s,y+(h+height*s)/2+top*s
        return ((x0,y0-mh*s,mw*s,mh*s),(x0+u*s,y0-(v+ph)*s,pw*s,ph*s))

    def snap(self,rect,point):
        """Interpret an AppKit drop in the fixed preview, not on a moving display.

        Four sectors around a small neutral center. Each sector has a center
        band and two ends. A canceled drag must not disturb a custom offset.
        """
        x,y,w,h = rect
        u,v = point
        if not (w>0 and h>0 and x<=u<=x+w and y<=v<=y+h):
            return None
        dx,dy = 2*(u-x)/w-1,1-2*(v-y)/h
        radius = max(abs(dx),abs(dy))
        if radius<.22:
            return None
        if abs(dx)>=abs(dy):
            edge,offset = ("left" if dx<0 else "right"),dy
        else:
            edge,offset = ("top" if dy<0 else "bottom"),dx
        return self.place(edge,0 if offset<-.33 else 2 if offset>.33 else 1)


def encode(layout,edge,align,switch_main):
    return DETAILS.pack(SIDES.index(edge),KEEP_OFFSET if align is None else align,
                        *layout.main,*layout.panel,*layout.origin,*layout.rotations,
                        layout.tablet_primary,switch_main)


def decode(primary,tablet,data):
    if len(data)!=DETAILS.size:
        raise ValueError("排列参数不完整。")
    side,align,mw,mh,pw,ph,x,y,r1,r2,role,switch = DETAILS.unpack(data)
    if (side>=len(SIDES) or align not in (*ALIGN,KEEP_OFFSET) or
            role not in (0,1) or switch not in (0,1)):
        raise ValueError("排列方向无效。")
    layout = Layout(primary,tablet,(mw,mh),(pw,ph),(x,y),(r1,r2),bool(role))
    return layout,SIDES[side],None if align==KEEP_OFFSET else align,bool(switch)


@dataclass(frozen=True)
class Change:
    before: Layout
    edge: str
    align: int | None
    switch_main: bool = False

    def __post_init__(self):
        if not isinstance(self.before,Layout) or self.before==self.opposite():
            raise ValueError("平板已经在所选位置。")

    @property
    def name(self):
        return "原排列"

    def opposite(self):
        return self.before.proposed(self.edge,self.align,self.switch_main)

    def encode(self):
        return encode(self.before,self.edge,self.align,self.switch_main)

    @classmethod
    def decode(cls,primary,tablet,data):
        return cls(*decode(primary,tablet,data))
