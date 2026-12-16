"""Physical-size matching on two independent desktops, without EDID dimensions.

One physical reference span is expressed in AppKit points on each screen. Their
ratio relates identical UI elements. The physical unit cancels. A mode can
only be forwarded to the existing comparison, never applied by this module.
"""
from dataclasses import dataclass

LO,HI = 80,528
WIDTH,HEIGHT = 760,566
PAD_W,PAD_H = 640,304
DEFAULTS = (220,275)


def _rect(values):
    return (isinstance(values,(tuple,list)) and len(values)==4 and
            all(type(n) in (int,float) and -100000<=n<=100000 for n in values)
            and min(values[2:])>0)


def _usable(screen,minimum):
    frame,area = screen.get("frame"),screen.get("visible")
    return (_rect(frame) and _rect(area)
            and all(frame[i]<=area[i] and area[i]+area[i+2]<=frame[i]+frame[i+2]
                    and area[i+2]>=minimum[i] for i in (0,1)))


@dataclass(frozen=True)
class Pair:
    primary: int
    tablet: int
    main: tuple
    pad: tuple
    frames: tuple
    turns: tuple


def pair(plan,layout):
    if (not plan or not plan.device or not isinstance(layout,dict)
            or layout.get("mirrored") is not False or layout.get("pen_area")):
        return None
    p,t = layout.get("primary"),layout.get("tablet")
    if (any(type(i)!=int or i<1 for i in (p,t)) or p==t or layout.get("drawing")!=t
            or t!=plan.device[0] or layout.get("rotation")!=plan.device[-1]):
        return None
    screens = layout.get("screens")
    if (not isinstance(screens,(list,tuple)) or len(screens)!=2
            or not all(isinstance(s,dict) and type(s.get("id"))==int for s in screens)):
        return None
    main,pad = sorted(screens,key=lambda s:s["id"]!=p)
    if (main["id"]!=p or pad["id"]!=t or pad.get("builtin") is not False
            or not _usable(main,(WIDTH,HEIGHT+24)) or not _usable(pad,(PAD_W,PAD_H+24))):
        return None
    a,b = tuple(main["frame"]),tuple(pad["frame"])
    turns = main.get("rotation"),pad.get("rotation")
    if (a[:2]!=(0,0) or sorted(b[2:])!=sorted((plan.current.w,plan.current.h))
            or any(type(n) not in (int,float) or n not in (0,90,180,270) for n in turns)
            or turns[1]!=layout["rotation"]
            or all(a[i]<b[i]+b[i+2] and b[i]<a[i]+a[i+2] for i in (0,1))):
        return None
    return Pair(p,t,tuple(main["visible"]),tuple(pad["visible"]),(a,b),turns)


def delta(ratio):
    pct = round(abs(ratio-1)*100,1)
    if not pct:
        return "与主屏接近"
    return ("比主屏大 " if ratio>1 else "比主屏小 ")+f"{pct:g}%"


class Session:
    def __init__(self,plan,source=None):
        self.plan,self.source = plan,source
        self.span = list(DEFAULTS)
        self.locked = [False,False]
        self.keep = False

    def adjust(self,side,value):
        if (type(side)!=int or side not in (0,1) or self.locked[side]
                or type(value) not in (int,float) or not -1.e8<=value<=1.e8):
            return
        self.span[side] = max(LO,min(HI,round(value)))

    @property
    def ready(self):
        return all(self.locked)

    @property
    def can_filter(self):
        hz = self.plan.current.hz
        return bool(hz and any(mode.hz!=hz for mode in self.plan.choices))

    def ratio(self,mode):
        return self.span[0]/self.span[1]*self.plan.factor(mode)

    def nearest(self):
        now = self.plan.current
        modes = [now,*[m for m in self.plan.choices if m!=now and
                        (not self.keep or not self.can_filter or m.hz==now.hz)]]
        # A resolution has one physical size regardless of its refresh rate.
        # Keep the current mode for exact ties, then prefer its refresh rate.
        return min(modes,key=lambda m:(round(abs(self.ratio(m)-1),10),
                                       m!=now,m.hz!=now.hz,-m.hz))

    def suggestion(self):
        if self.ready:
            return self.nearest()

    def note(self):
        if not self.ready:
            return "两条线各自对齐同一段实物后，分别点「已对齐」。"
        candidate = self.nearest()
        now = self.plan.current
        if candidate==now:
            return "当前档位已经最接近主屏。"+("可取消刷新率限制，再比较其他档位。" if self.keep else "无需更改。")
        if abs(self.ratio(now)-1)-abs(self.ratio(candidate)-1)<.02:
            return "差别很小，容易受对齐误差影响。可保留当前档位。"
        loss = 1-candidate.area/now.area
        return ("桌面空间约"+("少" if loss>0 else "多")+f" {abs(loss)*100:.0f}%。"+
                ("请留意刷新率也会变化。" if now.hz!=candidate.hz else "刷新率不变。" if now.hz else "刷新率未知。"))

    def forward(self,current,pair):
        """A stale suggestion, example, or no-op must never preselect a mode."""
        if (not self.ready or not self.source or not pair or self.source!=pair
                or not self.plan.device or self.plan!=current):
            return None
        choice = self.suggestion()
        if choice!=current.current and choice in current.choices:
            return choice
