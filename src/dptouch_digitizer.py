"""An opt-in, connection-scoped professional pen surface on the other display.

No windows, event capture, or preferences. The DP-in tablet keeps its existing
desktop and touch mapping. A session maps only the verified exclusive pen.
"""
from dataclasses import dataclass, field
import math

import dptouch_arrangement as ARR
import dptouch_display as DP
import dptouch_mapping as MAP


SCALES = (100,80,60)
MIN_REGION = 96


def _whole(values):
    return all(type(x) in (int,float) and math.isfinite(x) and int(x)==x for x in values)


def _identity(info):
    return tuple(info.get(k) for k in ("vendor","model","serial","builtin"))


@dataclass(frozen=True)
class Binding:
    """Tie a draft to one HID registration, engine run, target and screen pair."""
    layout: ARR.Layout
    angle: int
    device: int
    started: float
    identity: tuple
    settings: tuple

    @property
    def full(self):
        return (0,0,*self.layout.main)


def bind(infos,cfg,device,started):
    """Resolve exactly one verified active secondary. Never guess a target."""
    if (not infos or len(infos)!=2 or type(device) is not int or device<=0 or
            any(d.get(k) for d in infos for k in
                ("sleeping","mirrored","mirror_unknown","mirror_of","passive"))):
        return None
    primary = [d for d in infos if d.get("main") is True]
    secondary = [d for d in infos if d.get("main") is False]
    if len(primary)!=1 or len(secondary)!=1:
        return None
    first,second = primary[0],secondary[0]
    if (DP.match_kind(first) or second.get("builtin") is not False or
            DP.match_kind(second)!="known"):
        return None
    try:
        a,b = tuple(first["bounds"]),tuple(second["bounds"])
        angles = first["rotation"],second["rotation"]
        if (len(a)!=4 or len(b)!=4 or a[:2]!=(0,0) or not _whole((*a,*b,*angles))):
            return None
        layout = ARR.Layout(first["id"],second["id"],tuple(map(int,a[2:])),
                            tuple(map(int,b[2:])),tuple(map(int,b[:2])),tuple(map(int,angles)))
    except (TypeError,ValueError,OverflowError,KeyError):
        return None
    configured = MAP.rotation(cfg.get("panel_rotation"))
    angle = layout.rotations[1] if configured=="auto" else configured
    target = str(cfg.get("target_display") or "auto")
    if target not in ("auto","tablet",str(layout.primary),str(layout.tablet)):
        return None
    return Binding(layout,angle,device,started,(_identity(first),_identity(second)),
                   (target,configured,MAP.fit(cfg.get("panel_fit"))))


def _view(angle,region,percent):
    """Isotropic physical motion even on displays with very different shapes."""
    w,h = region[2:]
    # The last logical pixel lives at width-1, height-1. Use the same spans
    # when calculating the active physical rectangle and emitting positions.
    pw,ph = DP.PANEL_NATIVE
    if angle in (90,270):
        pw,ph = ph,pw
    ratio = (w-1)*ph/((h-1)*pw)
    width = min(1.,ratio)*percent/100.
    height = min(1.,1/ratio)*percent/100.
    return ((1.-width)/2,(1.-height)/2,width,height)


@dataclass(frozen=True)
class Plan:
    source: Binding
    region: tuple
    percent: int = 100
    mapping: MAP.PanelMap = field(init=False)

    def __post_init__(self):
        if (not isinstance(self.source,Binding) or type(self.percent) is not int or
                self.percent not in SCALES or not isinstance(self.region,tuple) or
                len(self.region)!=4 or any(type(n) is not int for n in self.region)):
            raise ValueError("请选择有效的书写范围。")
        x,y,w,h = self.region
        mw,mh = self.source.layout.main
        if min(x,y)<0 or x+w>mw or y+h>mh or min(w,h)<MIN_REGION:
            raise ValueError(f"请在主屏内选择至少 {MIN_REGION} × {MIN_REGION} 点的区域。")
        view = _view(self.source.angle,self.region,self.percent)
        if min(view[2:])<.08:
            raise ValueError("绘图区太窄，请扩大短边或使用更大的书写范围。")
        object.__setattr__(self,"mapping",MAP.PanelMap(self.source.angle,view))

    @property
    def guide(self):
        """On-screen bounds of the physical active area in system orientation."""
        x,y,w,h = self.mapping.viewport
        if (self.source.angle-self.source.layout.rotations[1])%180:
            return y,x,h,w
        return x,y,w,h

    def position(self,sample,maximum):
        x,y,w,h = self.region
        return x+sample.x/maximum*(w-1),y+sample.y/maximum*(h-1)


def selected(size,start,end):
    """Local AppKit drag (bottom left) to an in-bounds Quartz target."""
    w,h = size
    if not _whole(size) or min(size)<MIN_REGION or not all(
            isinstance(k,(int,float)) and math.isfinite(k) for k in (*start,*end)):
        raise ValueError("无法确认主屏绘图区。")
    def clipped(axis,extent):
        return sorted(max(0,min(int(extent),round(p[axis]))) for p in (start,end))
    x,u = clipped(0,w)
    y,v = clipped(1,h)
    if min(u-x,v-y)<MIN_REGION:
        raise ValueError(f"绘图区的宽和高都要至少 {MIN_REGION} 点。")
    return x,int(h)-v,u-x,v-y
