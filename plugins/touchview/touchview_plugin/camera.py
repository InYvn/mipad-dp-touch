"""One viewport in view points, with a top-left normalized focus in the source."""
from dataclasses import dataclass, replace
import math


SAMPLE = (1000, 620)
ZOOMS = (1, 1.5, 2, 3, 4)


def clamp(v, lo=0., hi=1.):
    return min(hi, max(lo, v))


def _numbers(values, n):
    return (isinstance(values, (tuple, list)) and len(values) == n and
            all(type(v) in (int, float) and math.isfinite(v) and abs(v) <= 100000 for v in values))


def _size(values):
    return _numbers(values, 2) and min(values) >= 1


def fit(source, box):
    scale = min(b / s for s, b in zip(source, box))
    w, h = [s*scale for s in source]
    return (box[0]-w)/2, (box[1]-h)/2, w, h


@dataclass(frozen=True)
class Camera:
    source: tuple
    box: tuple
    zoom: float = 1.
    center: tuple = (.5, .5)

    def __post_init__(self):
        if (not _size(self.source) or not _size(self.box) or not _numbers(self.center, 2) or
                type(self.zoom) not in (int,float) or not 1 <= self.zoom <= ZOOMS[-1]):
            raise ValueError("取景范围无效。")
        result = []
        for point, b, s in zip(self.center, self.box, self.size):
            margin = min(.5, b/(2*s))
            result.append(clamp(point, margin, 1-margin))
        object.__setattr__(self, "center", tuple(result))

    @property
    def size(self):
        return tuple(v*self.zoom for v in fit(self.source, self.box)[2:])

    @property
    def frame(self):
        w, h = self.size
        return self.box[0]/2-self.center[0]*w, self.box[1]/2-self.center[1]*h, w, h

    @property
    def layer(self):
        # AppKit and our nonflipped CALayer use the opposite vertical origin.
        x, y, w, h = self.frame
        return x, self.box[1]-y-h, w, h

    @property
    def crop(self):
        w, h = [min(1., b/s) for b,s in zip(self.box, self.size)]
        return self.center[0]-w/2, self.center[1]-h/2, w, h

    def locate(self, point):
        return replace(self, center=point)

    def pan(self, delta):
        return self.locate(tuple(c-d/s for c,d,s in zip(self.center, delta, self.size)))

    def scale(self, level, anchor=None):
        level = clamp(level, 1., ZOOMS[-1])
        if not anchor or level == 1:
            return replace(self, zoom=level)
        # Preserve the source coordinate below the finger unless a margin limits it.
        result = []
        for a, c, b, s in zip(anchor, self.center, self.box, self.size):
            u = clamp(c + (a - b/2) / s)
            result.append(u-(u-c)*self.zoom/level)
        return replace(self, zoom=level, center=tuple(result))

    def selection(self, start, end):
        points = []
        for a, b, offset, size, limit in zip(start, end, self.frame[:2], self.size, self.box):
            lo, hi = max(offset,0.), min(limit,offset+size)
            points.append(sorted((clamp(a, lo, hi), clamp(b, lo, hi))))
        (x,r), (y,d) = points
        return x, y, r-x, d-y

    def enclose(self, start, end):
        x, y, w, h = self.selection(start, end)
        if min(w,h) < 12:
            return self
        left, top, sw, sh = self.frame
        center = ((x+w/2-left)/sw, (y+h/2-top)/sh)
        return replace(self, zoom=min(ZOOMS[-1], self.zoom*min(self.box[0]/w,self.box[1]/h)),
                       center=center)


AXES = ("rows","columns")
GAP = 8


def regions(box,axis):
    """Local tablet viewports. The gap has no input target or image."""
    if not _size(box) or axis not in (None,*AXES):
        raise ValueError("取景分区无效。")
    w,h = box
    if axis is None:
        return ((0,0,w,h),)
    extent = h if axis=="rows" else w
    first = math.floor((extent-GAP)/2)
    next_edge = first+GAP
    if first<1:
        raise ValueError("取景区过小。")
    if axis=="rows":
        return ((0,0,w,first),(0,next_edge,w,h-next_edge))
    return ((0,0,first,h),(next_edge,0,w-next_edge,h))


class Framing:
    """One source and destination. Keep independent, in-memory views per layout."""
    def __init__(self,source,box):
        self.source,self.box = source,box
        self.axis = None
        self.held = False
        self._cameras = {None:[Camera(source,box)]}
        self._focus = {None:0}

    @property
    def panes(self):
        return regions(self.box,self.axis)

    @property
    def cameras(self):
        return tuple(self._cameras[self.axis])

    @property
    def active(self):
        return self._focus[self.axis]

    @property
    def current(self):
        return self._cameras[self.axis][self.active]

    def update(self,camera):
        if camera.box!=self.current.box or camera.source!=self.source:
            raise ValueError("取景区已经变化。")
        self._cameras[self.axis][self.active] = camera

    def toggle(self,axis):
        if axis not in AXES:
            raise ValueError("请选择上下或左右对照。")
        self.held = False
        if self.axis==axis:
            self.axis = None
            return
        if axis not in self._cameras:
            pair = []
            original = self._cameras[None][0]
            for i,(_,_,w,h) in enumerate(regions(self.box,axis)):
                # Start with complementary halves. A zoomed single view can also
                # serve as the first reference without manually framing it again.
                q = .25+.5*i
                focus = (.5,q) if axis=="rows" else (q,.5)
                zoom = 2.
                if i==0 and original.zoom>1:
                    focus = original.center
                    zoom = clamp(original.size[0]/fit(self.source,(w,h))[2],1.,ZOOMS[-1])
                pair.append(Camera(self.source,(w,h),zoom,focus))
            self._cameras[axis] = pair
            self._focus[axis] = 0
        self.axis = axis

    def hold(self,value):
        if not self.axis or type(value) is not bool:
            raise ValueError("请先选上下或左右对照。")
        self.held = value
        if value:
            self._focus[self.axis] = 1

    def pick(self,point):
        if _numbers(point,2):
            for index,(x,y,w,h) in enumerate(self.panes):
                if x<=point[0]<=x+w and y<=point[1]<=y+h:
                    if self.held and index==0:
                        return None
                    self._focus[self.axis] = index
                    return self.local(point)
        return None

    def local(self,point):
        x,y,_,_ = self.panes[self.active]
        return point[0]-x,point[1]-y

    def layers(self):
        """Pairs of lower-left pane bounds and image frames in pane coordinates."""
        return tuple(((x,self.box[1]-y-h,w,h),c.layer)
                     for (x,y,w,h),c in zip(self.panes,self.cameras))


def destination(layout):
    """Require two independent screens, with the tablet as secondary."""
    if (not isinstance(layout,dict) or layout.get("mirrored") is not False or "pen_area" in layout or
            any(type(layout.get(k)) is not int for k in ("tablet","primary","drawing")) or
            layout.get("drawing") != layout.get("tablet") or layout.get("primary") == layout.get("tablet")):
        return None
    screens = layout.get("screens") or ()
    if not isinstance(screens,(list,tuple)) or len(screens) != 2 or any(not isinstance(s,dict) for s in screens):
        return None
    if not all(type(s.get("id")) is int and s["id"] > 0 for s in screens):
        return None
    if {s["id"] for s in screens} != {layout.get("primary"),layout.get("tablet")}:
        return None
    tablet = next(s for s in screens if s["id"] == layout["tablet"])
    for s in screens:
        full, visible = s.get("frame"), s.get("visible")
        if not _numbers(full,4) or not _numbers(visible,4):
            return None
        if (min(visible[2:]) < 360 or visible[2] < 480 or
                any(full[i]>visible[i] or full[i]+full[i+2]<visible[i]+visible[i+2] for i in (0,1))):
            return None
    return tablet if tablet.get("builtin") is False else None
