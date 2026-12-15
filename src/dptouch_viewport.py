"""Measure a centered mirror image from local, professional pen events.

Only the two fitted spans are saved. The display IDs bind a running guide,
never a later connection. This code has no display or input side effects.
"""
from dataclasses import dataclass
import math


def _size(w, h):
    return all(type(n) is int and 600 <= n <= 8192 for n in (w, h))


def _valid(x, y):
    return all(type(v) in (int, float) and .25 <= v <= 1 for v in (x, y))


@dataclass(frozen=True)
class Mirror:
    display: int  # drawable mirror primary
    tablet: int
    angle: int
    width: int
    height: int


def surface(target, angle):
    rect = target.get("rect")
    source, tablet = target.get("mirror_of"), target.get("id")
    if (not target.get("panel") or not target.get("takeover") or
            target.get("kind") not in ("tablet", "display") or target.get("mirrored") is not True or
            type(source) is not int or type(tablet) is not int or source <= 0 or tablet <= 0 or
            source == tablet or type(angle) is not int or angle not in (0, 90, 180, 270) or
            not rect or len(rect) != 4):
        return None
    if not all(type(n) in (int, float) and 600 <= n <= 8192 and int(n) == n for n in rect[2:]):
        return None
    return Mirror(source, tablet, angle, int(rect[2]), int(rect[3]))


def clean(records):
    out = {}
    if isinstance(records, dict):
        for key in ("0", "90", "180", "270"):
            item = records.get(key)
            if (isinstance(item, list) and len(item) == 4 and _size(*item[:2])
                    and _valid(*item[2:])):
                out[key] = list(item)
    return out


def lookup(records, screen):
    if screen is not None:
        item = clean(records).get(str(screen.angle))
        if item and item[:2] == [screen.width, screen.height]:
            w, h = item[2:]
            return ((1-w)/2, (1-h)/2, w, h)
    return None


def store(records, screen, spans):
    updated = clean(records)
    key = str(screen.angle)
    if spans is None:
        updated.pop(key, None)
    elif _size(screen.width, screen.height) and _valid(*spans):
        updated[key] = [screen.width, screen.height, *spans]
    else:
        raise ValueError("invalid mirror viewport")
    return updated


def describe(width, height):
    parts = []
    if width < 1:
        parts.append("左右各 %.1f%%" % (50 * (1-width)))
    if height < 1:
        parts.append("上下各 %.1f%%" % (50 * (1-height)))
    return "，".join(parts) or "铺满屏幕"


class Guide:
    """Fit centered bars with two independent baselines and a held-out center."""
    def __init__(self, screen, previous):
        self.screen = screen
        self.width, self.height = previous[2:]
        # If the old estimate excluded too much, a target in the hypothetical
        # bar would be unreachable. Keep the targets inside both candidate
        # viewports even when the actual picture fills the whole panel.
        dx, dy = .32 * self.width, .32 * self.height
        self.anchors = ((.5-dx, .5-dy), (.5+dx, .5-dy), (.5+dx, .5+dy),
                        (.5-dx, .5+dy), (.5, .5))
        self.restart()

    def restart(self):
        self.samples = []
        self.message = ""
        self.result = None

    @property
    def target(self):
        n = len(self.samples)
        return self.anchors[n] if n < len(self.anchors) else None

    def tap(self, x, y):
        if self.target is None:
            return
        tx, ty = self.target
        if not (0 <= x <= 1 and 0 <= y <= 1):
            return
        # Invert the current projection before inferring physical spans.
        px, py = (x-.5)*self.width, (y-.5)*self.height
        if tx != .5 and ((tx-.5)*px <= 0 or (ty-.5)*py <= 0):
            self.message = "请检查输入方向，再轻点当前十字中心"
            return
        if tx == .5 and max(abs(px), abs(py)) > .035:
            self.message = "请轻点画面正中央的十字"
            return
        self.samples.append((px, py))
        self.message = ""
        if self.target is None:
            self._evaluate()

    def _evaluate(self):
        screen = self.screen
        spans = []
        for axis in (0, 1):
            # Project each measured displacement onto the known displacement
            # of its target. Each edge is sampled twice. Do not fit a shift:
            # pen offset must not move the picture for fingers or the canvas.
            offsets = [point[axis]-.5 for point in self.anchors[:4]]
            v = sum(point[axis]*offset for point, offset in zip(self.samples, offsets))
            v /= sum(offset*offset for offset in offsets)
            if not .25 <= v <= 1.015:
                self.message = "无法确认画面边界，请检查方向和镜像比例"
                return
            spans.append(1. if v >= .995 else round(v, 6))
        w, h = spans

        def errors(sx, sy):
            return [math.hypot((x/sx+.5-tx) * screen.width,
                               (y/sy+.5-ty) * screen.height)
                    for (x, y), (tx, ty) in zip(self.samples, self.anchors)]

        before, after = errors(self.width, self.height), errors(w, h)
        tolerance = max(6., min(12., .004 * min(screen.width, screen.height)))
        if max(after) > tolerance:
            self.message = "五个落点不一致，或黑边不对称，请重试"
        elif sum(before) - sum(after) < 10:
            self.message = "当前画面范围已较准，保留原设置"
        else:
            self.result = (w, h)
            self.message = "实测结果 · " + describe(w, h)
