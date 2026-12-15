"""Light-table geometry in AppKit points. None of these functions act on a screen."""
from dataclasses import dataclass, replace
import math


def fit(size, rect):
    x,y,w,h = rect
    u,v = size
    factor = min(w/u,h/v)
    return (x+(w-u*factor)/2,y+(h-v*factor)/2,u*factor,v*factor)


def _valid(rect,minimum):
    return (len(rect)==4 and all(type(v) in (int,float) and math.isfinite(v) for v in rect)
            and min(rect[2:])>=minimum)


def contains(frame,rect):
    return all(frame[i] <= rect[i] and rect[i]+rect[i+2] <= frame[i]+frame[i+2] for i in (0,1))


def _rotate(x,y,deg):
    return {0:(x,y),90:(y,-x),180:(-x,-y),270:(-y,x)}[deg%360]


@dataclass(frozen=True)
class Surface:
    frame: tuple        # full tablet, in global AppKit coordinates
    area: tuple         # available area, in local bottom-left tablet coordinates
    size: tuple         # canvas axis lengths, before pen-to-screen rotation
    turn: int = 0
    pen: bool = False
    crop: tuple = (0.,0.,1.,1.)   # normalized from the root canvas's top left

    @property
    def center(self):
        x,y,w,h = self.crop
        return (x+w/2)*self.size[0],(1-y-h/2)*self.size[1]

    @property
    def level(self):
        return round(1/self.crop[2])

    @property
    def scale(self):
        a,b = self.size[::-1] if self.turn%180 else self.size
        return self.area[2]/a*self.level,self.area[3]/b*self.level

    def project(self,point):
        """Artwork -> tablet. The reverse is used for preview drags and zoom."""
        x,y,w,h = self.area
        sx,sy = self.scale
        cx,cy = self.center
        u,v = _rotate(point[0]-cx,point[1]-cy,self.turn)
        return x+w/2+u*sx,y+h/2+v*sy

    def unproject(self,point):
        x,y,w,h = self.area
        sx,sy = self.scale
        u,v = _rotate((point[0]-x-w/2)/sx,(point[1]-y-h/2)/sy,-self.turn)
        cx,cy = self.center
        return u+cx,v+cy

    def selection(self,p,q):
        if self.pen:
            raise ValueError("数位板模式自动使用书写区。")
        lo = []
        hi = []
        for i in (0,1):
            a,b = sorted(max(self.area[i], min(self.area[i]+self.area[i+2],round(t[i])))
                         for t in (p,q))
            lo.append(a)
            hi.append(b-a)
        if min(hi)<64:
            raise ValueError("请在平板范围内拖出更大的画布。")
        return Surface(self.frame,(*lo,*hi),tuple(hi))


EXAMPLE = Surface((0,0,1704,1136),(0,0,1704,1136),(1704,1136))


def target(layout):
    """Draw only on a verified *independent* tablet, never a shared desktop."""
    if not layout or layout.get("mirrored") is not False:
        return None
    try:
        tablet = layout["tablet"]
        if tablet!=layout["drawing"] or tablet==layout["primary"]:
            return None
        screen, = [s for s in layout["screens"] if s["id"]==tablet]
        frame,visible = tuple(screen["frame"]),tuple(screen["visible"])
        if (screen["builtin"] is not False or not _valid(frame,128) or
                not _valid(visible,96) or not contains(frame,visible)):
            return None
        x,y,w,h = frame
        if "pen_area" not in layout:
            area = (visible[0]-x,visible[1]-y,*visible[2:])
            return Surface(frame,area,area[2:])
        guide = layout["pen_area"]
        a,b,u,v = guide["view"]
        mw,mh = guide["size"]
        turn = guide["turn"]
        crop = tuple(guide.get("crop",(0.,0.,1.,1.)))
        if (not _valid((a,b,u,v),.07999) or min(a,b)<0 or
                not _valid(crop,.25) or crop[2]!=crop[3] or crop[2] not in (1.,.5,.25) or
                not contains((0.,0.,1.,1.),crop) or
                max(a+u,b+v)>1+1e-10 or turn not in (0,90,180,270) or
                not all(type(n) is int and 96<=n<=32768 for n in (mw,mh))):
            return None
        # Pen sample 0 and max land on the first and last pixel, inclusive.
        return Surface(frame,(a*w,(1-b-v)*h,u*w,v*h),(mw-1,mh-1),turn,True,crop)
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
        return None


def same_canvas(before,after):
    """Permit only a change of focus in an uninterrupted, numbered pen session."""
    old,new = (layout.get("pen_area") if layout else None for layout in (before,after))
    if not isinstance(old,dict) or not isinstance(new,dict):
        return False
    session = old.get("session")
    return (type(session) is int and session>0 and type(new.get("session")) is int and
            "crop" in old and "crop" in new and
            dict(before,pen_area=dict(old,crop=new["crop"]))==after)


@dataclass(frozen=True)
class Pose:
    zoom: int = 100
    angle: int = 0
    flip: bool = False
    cx: float = .5
    cy: float = .5

    def rect(self,source,size):
        wh = source[::-1] if self.angle%180 else source
        u,v = size
        factor = min(u/wh[0],v/wh[1])*self.zoom/100
        w,h = wh[0]*factor, wh[1]*factor
        return self.cx*u-w/2,self.cy*v-h/2,w,h

    def move(self,delta,source,size):
        """Leave at least a small handle in view, including at extreme ratios."""
        w,h = self.rect(source,size)[2:]
        def clamp(c,d,span,extent):
            limit = .5 + (extent/2-min(32.,extent*.28,span*.2))/span
            return max(.5-limit,min(.5+limit,c+d/span))
        return replace(self,cx=clamp(self.cx,delta[0],size[0],w),
                       cy=clamp(self.cy,delta[1],size[1],h))

    def scale(self,percent,source,size,anchor=None):
        zoom = max(10,min(400,round(percent)))
        delta = (0.,0.)
        if anchor:
            ratio = zoom/self.zoom
            delta = ((1-ratio)*(anchor[0]-self.cx*size[0]),
                     (1-ratio)*(anchor[1]-self.cy*size[1]))
        return replace(self,zoom=zoom).move(delta,source,size)

    def rotate(self,source,size):
        return replace(self,angle=(self.angle+90)%360).move((0.,0.),source,size)
