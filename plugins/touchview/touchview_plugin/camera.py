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
