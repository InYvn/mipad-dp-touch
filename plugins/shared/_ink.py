"""Resolution-independent local ink. No global input, window or file APIs.

Store samples in page coordinates with a bottom-left origin. Width is relative
to the shorter side of the sheet, so notes can be replayed on a different
screen or in a PDF. Transient tools are deliberately outside the document.
"""
from collections import deque
from dataclasses import dataclass
from functools import cached_property
import math

COLORS = ((0xF34D3F, "朱红"), (0xFFBB16, "琥珀"), (0x16B486, "青绿"),
          (0x2674FC, "海蓝"), (0x8756EE, "紫罗兰"), (0xFFFFFF, "白色"), (0x192332, "墨黑"))
WIDTHS = ((2.2, "细"), (4.1, "中"), (7., "粗"))
SHAPES = ("arrow", "line", "box", "ellipse")
TOOLS = ("pen", "marker", *SHAPES, "erase", "spot", "laser")
POINT_LIMIT = 60_000
STROKE_LIMIT = 1200
HISTORY = 32


@dataclass(frozen=True, eq=False)
class Stroke:
    tool: str
    color: int
    weight: float
    points: tuple

    def width(self, size):
        return self.weight * min(size)

    @cached_property
    def bounds(self):
        xs, ys = zip(*[(x,y) for x,y,_ in self.points])
        return min(xs), min(ys), max(xs), max(ys)


def thickness(tool, pressure):
    return .25 + 1.25*pressure if tool == "pen" else 1.


def outline(stroke, size):
    """Line groups shared by rendering and hit testing. Return (x,y,p) points."""
    w, h = size
    samples = [(x*w, y*h, p) for x, y, p in stroke.points]
    if stroke.tool not in SHAPES:
        return (samples,)
    a, b = samples[0], samples[-1]
    x, y, _ = a
    u, v, _ = b
    if stroke.tool == "box":
        return ([a, (u,y,1.), b, (x,v,1.), a],)
    if stroke.tool == "ellipse":
        dx, dy = (x-u)/2, (y-v)/2
        return ([((x+u)/2 + dx*math.cos(i*math.pi/32),
                  (y+v)/2 + dy*math.sin(i*math.pi/32), 1.) for i in range(65)],)
    if stroke.tool == "arrow":
        length = min(.48*math.hypot(u-x, v-y), 4.8*stroke.width(size))
        angle = math.atan2(y-v, x-u)
        wings = [(u+length*math.cos(angle+t), v+length*math.sin(angle+t), 1.) for t in (-.54,.54)]
        return ([a, b], [wings[0], b, wings[1]])
    return ([a,b],)


def _dist2(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    den = dx*dx+dy*dy
    t = min(1., max(0., ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/den)) if den else 0.
    return (p[0]-a[0]-t*dx)**2+(p[1]-a[1]-t*dy)**2


def _cross(a, b, p):
    return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])


def hit(stroke, size, a, b, radius):
    """Sweep the eraser along the entire drag, including sparse samples."""
    reach = radius + stroke.width(size)*(.75 if stroke.tool == "pen" else .5)
    margin = reach + (5*stroke.width(size) if stroke.tool == "arrow" else 0)
    limits = stroke.bounds
    if any(max(a[i],b[i])+margin < limits[i]*size[i] or
           limits[i+2]*size[i]+margin < min(a[i],b[i]) for i in (0,1)):
        return False
    limit = reach ** 2
    for group in outline(stroke, size):
        if len(group) == 1 and _dist2(group[0], a, b) <= limit:
            return True
        for u, v in zip(group, group[1:]):
            if any(max(a[i],b[i])+reach < min(u[i],v[i]) or
                   max(u[i],v[i])+reach < min(a[i],b[i]) for i in (0,1)):
                continue
            if (_cross(a,b,u)*_cross(a,b,v) < 0 and _cross(u,v,a)*_cross(u,v,b) < 0 or
                    min(_dist2(u,a,b), _dist2(v,a,b), _dist2(a,u,v), _dist2(b,u,v)) <= limit):
                return True
    return False


class Pen:
    """Toolbar selection. Each tool keeps its own color and size."""
    def __init__(self):
        self.tool = "pen"
        self.colors = {"marker": 1}
        self.weights = {}

    @property
    def color(self):
        return self.colors.get(self.tool, 0)

    @property
    def weight(self):
        return self.weights.get(self.tool, 1)

    def select(self, tool):
        if tool in TOOLS:
            self.tool = tool


class Board:
    def __init__(self):
        self.strokes = ()
        self.past = deque(maxlen=HISTORY)
        self.future = []
        self.notice = ""
        self.cancel()

    def cancel(self):
        self.tool = None
        self.points = []
        self.draft = None
        self.remaining = None
        self.pointer = None
        self.trace = deque(maxlen=42)

    def _replace(self, strokes):
        if strokes == self.strokes:
            return
        self.past.append(self.strokes)
        self.strokes = strokes
        self.future.clear()
        # Bound unique retained samples, including repeated clear + write.
        live = set(self.strokes)
        count = sum(len(s.points) for s in live)
        for i, old in enumerate(reversed(self.past)):
            count += sum(len(s.points) for s in old if s not in live)
            if count > 2*POINT_LIMIT:
                while len(self.past) > i:
                    self.past.popleft()
                break
            live.update(old)

    def edit(self, op):
        self.cancel()
        self.notice = ""
        if op == "clear":
            self._replace(())
        elif op == "undo" and self.past:
            self.future.append(self.strokes)
            self.strokes = self.past.pop()
        elif op == "redo" and self.future:
            self.past.append(self.strokes)
            self.strokes = self.future.pop()

    def begin(self, pen, size, pt, pressure, now):
        self.cancel()
        self.notice = ""
        if not (min(size) > 0 and all(math.isfinite(v) for v in size) and
                all(0 <= pt[i] <= size[i] for i in (0, 1))):
            return
        self.tool = pen.tool
        self.from_pen = pressure is not None
        self.size = size
        self.rgb = COLORS[pen.color][0]
        self.weight = WIDTHS[pen.weight][0] * (4.7 if pen.tool == "marker" else 1.) / min(size)
        self.room = min(6000, POINT_LIMIT - sum(len(s.points) for s in self.strokes))
        if pen.tool == "erase":
            self.remaining = self.strokes
            self.radius = (8., 14., 24.)[pen.weight]
            self.previous = pt
        elif pen.tool not in ("laser", "spot") and (len(self.strokes) >= STROKE_LIMIT or self.room < 2):
            self.notice = "批注已满，请导出或清屏。"
            self.cancel()
            return
        self.move(pt, pressure, now)

    def move(self, pt, pressure, now):
        if not self.tool or not all(math.isfinite(t) for t in pt):
            return
        w, h = self.size
        x, y = max(0.,min(w,pt[0])), max(0.,min(h,pt[1]))
        if self.tool in ("spot", "laser", "erase"):
            self.pointer = (x/w, y/h)
            if self.tool == "erase":
                kept = tuple(s for s in self.remaining
                             if not hit(s, self.size, self.previous, (x,y), self.radius))
                if len(kept) != len(self.remaining):
                    self.remaining = kept
                self.previous = x, y
            elif self.tool == "laser":
                self.trace.append((x/w, y/h, now))
            return
        p = pressure if pressure is not None and 0 <= pressure <= 1 else .60
        sample = (x/w, y/h, p)
        if self.tool in SHAPES and self.points:
            self.points[1:] = [sample]
        elif self.points:
            ax, ay, old = self.points[-1]
            if math.hypot(ax*w-x, ay*h-y) < .55:
                self.points[-1] = (x/w, y/h, max(old, p))
            elif len(self.points) >= self.room:
                self.notice = "这一笔已达上限，请抬笔。"
                return
            else:
                self.points.append(sample)
        else:
            self.points.append(sample)
        self.draft = Stroke(self.tool, self.rgb, self.weight, tuple(self.points))

    def stationary(self, pressure):
        """A pressure-only event can broaden an existing dot, never start a stroke."""
        if (self.tool!="pen" or not self.from_pen or not self.points or pressure is None
                or not self.points[-1][2]<pressure<=1):
            return False
        x,y,_ = self.points[-1]
        self.points[-1] = (x,y,pressure)
        self.draft = Stroke(self.tool,self.rgb,self.weight,tuple(self.points))
        return True

    def end(self):
        if self.tool == "laser":
            self.tool, self.pointer = None, None  # tail expires via the view timer
            return
        if self.draft:
            self._replace((*self.strokes, self.draft))
        if self.remaining is not None:
            self._replace(self.remaining)
        self.cancel()

    def age(self, now):
        while self.trace and now - self.trace[0][2] > .45:
            self.trace.popleft()
        return bool(self.trace)

    def preview(self):
        if self.remaining is not None:
            return self.remaining
        return (*self.strokes, self.draft) if self.draft else self.strokes
