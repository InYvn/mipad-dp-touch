"""Bounded five-point alignment, exclusive to the verified professional pen.

Coordinates are normalized after rotation and before clipping to the desktop.
The center is kept out of the fit. Only the final coefficients are persisted.
"""
from dataclasses import dataclass
import math


ANCHORS = ((.14, .14), (.86, .14), (.86, .86), (.14, .86), (.5, .5))
ANGLES = (0, 90, 180, 270)
MAX_EDGE_PT = 18.
MAX_TAP_PT = 34.
MAX_ERROR_PT = 5.


def _size(w, h):
    return all(type(n) is int and 600 <= n <= 8192 for n in (w, h))


@dataclass(frozen=True)
class Surface:
    display: int
    angle: int
    width: int
    height: int

    def distance(self, a, b):
        return math.hypot((a[0]-b[0]) * (self.width-1), (a[1]-b[1]) * (self.height-1))


def surface(target, panel):
    """Never apply tablet tuning to the Mac, a fallback cursor or a mirror."""
    rect = target.get('rect')
    did = target.get('id')
    if (not target.get('panel') or not target.get('takeover') or
            target.get('kind') not in ('tablet', 'display') or
            target.get('mirrored') or panel.mirrored or panel.bars or
            type(did) is not int or did <= 0 or not rect or len(rect) != 4):
        return None
    if not all(type(i) in (int, float) and 600 <= i <= 8192 and int(i) == i for i in rect[2:]):
        return None
    return Surface(did, panel.angle, int(rect[2]), int(rect[3]))


@dataclass(frozen=True)
class Correction:
    sx: float = 1.
    sy: float = 1.
    dx: float = 0.
    dy: float = 0.

    def valid(self, w, h):
        # Limit both scale and displacement at all four panel edges.
        return (_size(w, h) and all(type(n) in (int, float) and -2 <= n <= 2
                                    for n in (self.sx, self.sy, self.dx, self.dy))
                and .975 <= self.sx <= 1.025 and .975 <= self.sy <= 1.025
                and max(abs(self.dx), abs(self.dx + self.sx - 1)) * (w-1) <= MAX_EDGE_PT
                and max(abs(self.dy), abs(self.dy + self.sy - 1)) * (h-1) <= MAX_EDGE_PT)

    def point(self, x, y):
        return (min(1., max(0., self.sx*x + self.dx)),
                min(1., max(0., self.sy*y + self.dy)))

    def undo(self, x, y):
        # All anchors are well inside the panel. A clipped value is rejected
        # by the aim-distance check before inversion.
        return (x-self.dx)/self.sx, (y-self.dy)/self.sy


IDENTITY = Correction()


def clean(value):
    """Keep at most one known-size profile per orientation."""
    if not isinstance(value, dict):
        return {}
    records = {}
    for angle in ANGLES:
        item = value.get(str(angle))
        if isinstance(item, list) and len(item) == 6 and Correction(*item[2:]).valid(*item[:2]):
            records[str(angle)] = list(item)
    return records


def lookup(records, screen):
    if screen is not None:
        item = clean(records).get(str(screen.angle))
        if item and item[:2] == [screen.width, screen.height]:
            return Correction(*item[2:])
    return IDENTITY


def store(records, screen, correction):
    data = clean(records)
    if correction is None:
        data.pop(str(screen.angle), None)
    elif correction.valid(screen.width, screen.height):
        data[str(screen.angle)] = [screen.width, screen.height, correction.sx, correction.sy,
                                   correction.dx, correction.dy]
    else:
        raise ValueError("unsafe pen correction")
    return data


class Guide:
    """One explicit, local alignment attempt. No HID polling or global taps."""
    def __init__(self, screen, previous=IDENTITY):
        self.screen = screen
        self.previous = previous
        self.restart()

    def restart(self):
        self.samples = []
        self.result = None
        self.message = ""

    @property
    def target(self):
        return ANCHORS[len(self.samples)] if len(self.samples) < len(ANCHORS) else None

    def tap(self, x, y):
        if self.target is None:
            return
        if not (0 <= x <= 1 and 0 <= y <= 1) or self.screen.distance((x, y), self.target) > MAX_TAP_PT:
            self.message = "离靶心较远，请重试这一点"
            return
        self.samples.append(self.previous.undo(x, y))
        self.message = ""
        if self.target is None:
            self._evaluate()

    def _evaluate(self):
        # Fit each axis independently from opposite pairs. Do not introduce
        # shear, rotate axes or let one accidental tap define an edge.
        a, b, c, d = self.samples[:4]
        left, right = (a[0]+d[0])/2, (b[0]+c[0])/2
        top, bottom = (a[1]+b[1])/2, (c[1]+d[1])/2
        self.message = "偏差过大，请先检查画面方向和范围"
        if right <= left or bottom <= top:
            return
        sx = (ANCHORS[1][0] - ANCHORS[0][0]) / (right-left)
        sy = (ANCHORS[3][1] - ANCHORS[0][1]) / (bottom-top)
        correction = Correction(sx, sy, ANCHORS[0][0]-sx*left, ANCHORS[0][1]-sy*top)
        if not correction.valid(self.screen.width, self.screen.height):
            return

        def errors(transform):
            return [self.screen.distance(transform.point(*p), anchor)
                    for p, anchor in zip(self.samples, ANCHORS)]
        old, new = errors(self.previous), errors(correction)
        if max(new) > MAX_ERROR_PT or new[-1] > old[-1] + 1:
            self.message = "五个落点不一致，请保持自然握笔并重试"
            return
        before, after = sum(old)/5, sum(new)/5
        if after + .5 >= before:
            self.message = "当前落点已较准，保留原设置"
            return
        self.result = correction
        self.message = "预计平均偏差从 %.1f pt 降至 %.1f pt" % (before, after)
