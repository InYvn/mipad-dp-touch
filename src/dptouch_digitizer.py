"""An opt-in, connection-scoped professional pen surface on the other display.

No windows, event capture, or preferences. The DP-in tablet keeps its existing
desktop and touch mapping. A session maps only the verified exclusive pen.
"""
from dataclasses import dataclass, field, replace
import math

import dptouch_arrangement as ARR
import dptouch_display as DP
import dptouch_mapping as MAP


SCALES = (100,80,60)
LEVELS = (1,2,4)
MIN_REGION = 96


def _whole(values):
    return all(type(x) in (int,float) and math.isfinite(x) and int(x)==x for x in values)


def _identity(info):
    return tuple(info.get(k) for k in ("vendor","model","serial","builtin"))


@dataclass(frozen=True)
class Binding:
    """Tie a draft to one HID registration, engine run, target and screen pair.

    Layout describes the tablet relative to the drawing display. Its reference
    screen (layout.primary) need not be the system primary. Regions and crops
    stay local to that display. Only the final pen event uses desktop points.
    """
    layout: ARR.Layout
    angle: int
    device: int
    started: float
    identity: tuple
    settings: tuple
    drawing_origin: tuple = (0,0)  # Quartz desktop, top left
    drawing_name: str = field(default="",compare=False)

    @property
    def full(self):
        return (0,0,*self.layout.main)

    @property
    def tablet_primary(self):
        return self.drawing_origin!=(0,0)

    @property
    def drawing_role(self):
        return "扩展屏" if self.tablet_primary else "主屏"

    @property
    def drawing_bounds(self):
        return (*self.drawing_origin,*self.layout.main)

    def drawing_frame(self,region=None):
        """Local top-left drawing region -> global bottom-left AppKit rect."""
        x,y,w,h = self.full if region is None else region
        ox,oy = self.drawing_origin
        height = self.layout.panel[1] if self.tablet_primary else self.layout.main[1]
        return (ox+x,height-oy-y-h,w,h)

    @property
    def tablet_frame(self):
        if self.tablet_primary:
            return (0,0,*self.layout.panel)
        x,y = self.layout.origin
        return (x,self.layout.main[1]-y-self.layout.panel[1],*self.layout.panel)


def _independent(info):
    return not any(info.get(k) for k in
                   ("sleeping","mirrored","mirror_unknown","mirror_of","passive"))


def tablet_only(infos):
    """Only describe a verified tablet driving the whole desktop as the sole display."""
    if not infos or len(infos)!=1:
        return False
    screen = infos[0]
    return (screen.get("main") is True and screen.get("builtin") is False
            and _independent(screen) and DP.match_kind(screen)=="known")


def bind(infos,cfg,device,started):
    return preview(infos,cfg,device,started)[0]


def preview(infos,cfg,device,started):
    """Resolve a pair or explain the failed check from the same snapshot."""
    if tablet_only(infos):
        return None,"tablet_only"
    if any(d.get("mirrored") or d.get("mirror_of") for d in infos or ()):
        return None,"mirror"
    if not infos or len(infos)<2:
        return None,"missing"
    if len(infos)>2:
        return None,"extra"
    if not all(_independent(d) for d in infos):
        return None,"layout"
    primary = [d for d in infos if d.get("main") is True]
    secondary = [d for d in infos if d.get("main") is False]
    if len(primary)!=1 or len(secondary)!=1:
        return None,"layout"
    drawing,tablet = primary[0],secondary[0]
    if DP.match_kind(drawing)=="known":
        drawing,tablet = tablet,drawing
    if (DP.match_kind(drawing) or tablet.get("builtin") is not False or
            DP.match_kind(tablet)!="known"):
        return None,"identity"
    try:
        a,b = tuple(drawing["bounds"]),tuple(tablet["bounds"])
        angles = drawing["rotation"],tablet["rotation"]
        if (len(a)!=4 or len(b)!=4 or (a if drawing["main"] else b)[:2]!=(0,0)
                or not _whole((*a,*b,*angles))):
            return None,"layout"
        relative = (int(b[0]-a[0]),int(b[1]-a[1]))
        layout = ARR.Layout(drawing["id"],tablet["id"],tuple(map(int,a[2:])),
                            tuple(map(int,b[2:])),relative,tuple(map(int,angles)))
    except (TypeError,ValueError,OverflowError,KeyError):
        return None,"layout"
    configured = MAP.rotation(cfg.get("panel_rotation"))
    angle = layout.rotations[1] if configured=="auto" else configured
    target = str(cfg.get("target_display") or "auto")
    if target not in ("auto","tablet",str(layout.primary),str(layout.tablet)):
        return None,"target"
    if type(device) is not int or device<=0:
        return None,"pen"
    name = "".join(c for c in str(drawing.get("name") or "") if c.isprintable()).strip()
    binding = Binding(layout,angle,device,started,(_identity(drawing),_identity(tablet)),
                      (target,configured,MAP.fit(cfg.get("panel_fit"))),tuple(map(int,a[:2])),name[:80])
    return binding,None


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
    level: int = 1
    center: tuple = (.5,.5)  # normalized within the originally selected canvas, top left
    mapping: MAP.PanelMap = field(init=False)

    def __post_init__(self):
        if (not isinstance(self.source,Binding) or type(self.percent) is not int or
                self.percent not in SCALES or not isinstance(self.region,tuple) or
                len(self.region)!=4 or any(type(n) is not int for n in self.region)):
            raise ValueError("请选择有效的书写范围。")
        x,y,w,h = self.region
        mw,mh = self.source.layout.main
        if min(x,y)<0 or x+w>mw or y+h>mh or min(w,h)<MIN_REGION:
            raise ValueError(f"请在绘图屏内选择至少 {MIN_REGION} × {MIN_REGION} 点的区域。")
        if (type(self.level) is not int or self.level not in LEVELS or
                not isinstance(self.center,tuple) or len(self.center)!=2 or
                not all(type(v) in (int,float) and .5/self.level<=v<=1-.5/self.level
                        for v in self.center)):
            raise ValueError("请选择绘图区内的有效范围。")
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
        x,y,w,h = self.spans
        ox,oy = self.source.drawing_origin
        return ox+x+sample.x/maximum*w,oy+y+sample.y/maximum*h

    @property
    def crop(self):
        """Top-left normalized inside the drawing, independent of panel rotation."""
        span = 1./self.level
        return self.center[0]-span/2,self.center[1]-span/2,span,span

    @property
    def spans(self):
        """Inclusive endpoint ranges. Keep subpixel precision at 2× and 4×."""
        x,y,w,h = self.region
        a,b,u,v = self.crop
        return x+a*(w-1),y+b*(h-1),u*(w-1),v*(h-1)

    def aim(self,level,point=None):
        """Move only the region addressed by the nib. The tablet guide is fixed."""
        point = self.center if point is None else point
        if (type(level) is not int or level not in LEVELS or
                not isinstance(point,tuple) or len(point)!=2 or
                not all(type(v) in (int,float) and math.isfinite(v) for v in point)):
            raise ValueError("无法定位笔尖范围。")
        half = .5/level
        return replace(self,level=level,center=tuple(max(half,min(1-half,v)) for v in point))

    def same_canvas(self,other):
        return (isinstance(other,Plan) and self.source==other.source and
                self.region==other.region and self.percent==other.percent)


def initial(source):
    """On an unusually long desktop, keep the picker usable without stretching."""
    try:
        return Plan(source,source.full)
    except ValueError:
        mw,mh = source.layout.main
        pw,ph = DP.PANEL_NATIVE
        if source.angle in (90,270):
            pw,ph = ph,pw
        w = min(mw,max(MIN_REGION,round(1+(mh-1)*pw/ph)))
        h = min(mh,max(MIN_REGION,round(1+(mw-1)*ph/pw)))
        return Plan(source,((mw-w)//2,(mh-h)//2,w,h))


def selected(size,start,end):
    """Local AppKit drag (bottom left) to an in-bounds Quartz target."""
    w,h = size
    if not _whole(size) or min(size)<MIN_REGION or not all(
            isinstance(k,(int,float)) and math.isfinite(k) for k in (*start,*end)):
        raise ValueError("无法确认绘图区。")
    def clipped(axis,extent):
        return sorted(max(0,min(int(extent),round(p[axis]))) for p in (start,end))
    x,u = clipped(0,w)
    y,v = clipped(1,h)
    if min(u-x,v-y)<MIN_REGION:
        raise ValueError(f"绘图区的宽和高都要至少 {MIN_REGION} 点。")
    return x,int(h)-v,u-x,v-y
