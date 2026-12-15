"""Read-only HiDPI comparison. Presentation and modeset are separate operations."""
from dataclasses import dataclass
import math

import dptouch_display as DP


@dataclass(frozen=True)
class Mode:
    w: int
    h: int
    pw: int
    ph: int
    hz: float
    hidpi: bool

    @property
    def area(self):
        return self.w*self.h

    @property
    def rate(self):
        return ("%g Hz" % self.hz) if self.hz else "未报告"

    @property
    def label(self):
        return f"{self.w} × {self.h}   ·   {self.rate}"

    @classmethod
    def read(cls, raw):
        if not isinstance(raw,dict):
            return None
        dimensions = [raw.get(k) for k in ("w","h","pw","ph")]
        rate,hidpi = raw.get("hz"),raw.get("hidpi")
        if (any(type(d) is not int or not 240 <= d <= 16384 for d in dimensions)
                or type(rate) not in (int,float) or not 0 <= rate <= 1000 or type(hidpi) is not bool
                or hidpi != (dimensions[2:]==[v*2 for v in dimensions[:2]])):
            return None
        return cls(*dimensions,round(rate,1),hidpi)


def identity(target):
    if (not isinstance(target,dict) or DP.match_kind(target)!="known" or
            type(target.get("id")) is not int or target["id"]<=0 or target.get("builtin") is not False
            or any(target.get(k) for k in ("mirrored","mirror_unknown","mirror_of","sleeping","passive"))
            or target.get("rotation",0) not in (0,90,180,270)):
        return None
    return (target["id"],target["vendor"],target["model"],DP.panel_key(target),
            target.get("rotation",0))


@dataclass(frozen=True)
class Comparison:
    device: tuple
    panel: tuple
    current: Mode
    choices: tuple

    def initial(self,preferred=None):
        if preferred and preferred in self.choices and preferred!=self.current:
            return preferred
        # Prefer a moderate increase on a small, high-density display.
        larger = [m for m in self.choices if m.area < self.current.area]
        smaller = [m for m in self.choices if m.area > self.current.area]
        pool = larger or smaller
        if pool:
            target = 1.22 if larger else 1/1.22
            return min(pool,key=lambda m:(abs(self.factor(m)-target),m.hz!=self.current.hz,-m.hz))
        return next((m for m in self.choices if m!=self.current),self.choices[0])

    def factor(self,selected):
        # Same physical panel. Geometric mean tolerates rounding and rotated modes.
        return math.sqrt(self.current.area/selected.area)

    def metrics(self,selected):
        factor = self.factor(selected)
        space = selected.area / self.current.area
        def delta(q,above,below):
            p = round(abs(q-1)*100)
            return (above if q>1 else below)+str(p)+"%" if p else "基本不变"
        return (delta(factor,"约大 ","约小 "),delta(space,"约多 ","约少 "),
                self.current.rate+" → "+selected.rate)

    def scales(self,selected):
        # Only unusual, extreme mode pairs need to shrink both previews.
        factor = self.factor(selected)
        base = min(1.,3.0/factor)
        return base,base*factor

    def step(self,selected,larger):
        candidates = [m for m in self.choices if (m.area<selected.area if larger else m.area>selected.area)]
        if not candidates:
            return None
        return min(candidates,key=lambda m:(abs(m.area-selected.area),m.hz!=selected.hz,-m.hz))

    def native(self,selected):
        return next((m for m in self.choices if (m.pw,m.ph)==self.panel and m.hz==selected.hz),
                    next((m for m in self.choices if (m.pw,m.ph)==self.panel),None))


def comparison(target,current,options):
    device,now = identity(target),Mode.read(current)
    if not device or not now or not isinstance(options,(tuple,list)):
        return None
    panel = tuple(DP.panel_native(target))
    def aspect(m):
        return abs(m.w/m.h - panel[0]/panel[1]) <= DP.ASPECT_TOL
    if not aspect(now):
        return None
    modes = tuple(Mode.read(item) for item in options)
    if (not modes or any(m is None or not m.hidpi or not aspect(m) for m in modes)
            or len(set(modes))!=len(modes)):
        return None
    return Comparison(device,panel,now,modes)


def read(app):
    """Refresh the host list at user actions, then bind it to a fresh identity."""
    target = getattr(app,"_disp_tgt",None)
    if app.mirror_preview.busy or not identity(target):
        return None
    try:
        actual,_ = DP.pick_target()
        if identity(target)!=identity(actual):
            return None
        return comparison(actual,DP.current(actual["id"]),app._disp_opts)
    except (KeyError,TypeError,ValueError,RuntimeError,OSError):
        return None


def selection(before,after,selected):
    """Return only a row in a freshly scanned table. No mode references escape."""
    if not before or not after or not before.device or before.device!=after.device:
        return None
    if before.current!=after.current or before.panel!=after.panel or selected==after.current:
        return None
    if selected not in before.choices or selected not in after.choices:
        return None
    return after.choices.index(selected)


EXAMPLES = tuple(Mode(w,h,w*2,h*2,hz,True) for w,h,hz in
                 ((1704,1136,60),(1536,1024,60),(1368,912,60),(1152,768,60)))
DEMO = Comparison((),DP.PANEL_NATIVE,EXAMPLES[0],EXAMPLES)


COLUMNS = (84,78,78,90,79,81,80,78,78,80,80,80,80)
ROW = 31


def table_size(width,height):
    """Count complete cells only, excluding the header row."""
    count,used = 0,0
    for span in COLUMNS:
        if used+span>width+1e-8:
            break
        used += span
        count += 1
    return max(0,int((height+1e-8)/ROW)-1),count


class Trial:
    """Six point targets per side. Keep counts, never the location of a touch."""
    dots = (0,5,7,2,3,8)

    def __init__(self):
        self.hits = self.misses = 0

    @property
    def done(self):
        return self.hits==len(self.dots)

    def target(self,box,scale):
        w,h = box
        index = self.dots[min(self.hits,len(self.dots)-1)]
        return ((index%3+.5)*w/3,(2-index//3+.5)*h/3,11*scale)

    def tap(self,box,scale,point):
        if self.done:
            return
        x,y,r = self.target(box,scale)
        if math.hypot(point[0]-x,point[1]-y) <= r:
            self.hits += 1
        else:
            self.misses += 1
