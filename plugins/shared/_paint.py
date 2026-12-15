"""Core Graphics drawing for the screen, transparent PNG and vector PDF."""
import math
import os
import tempfile
import time
import AppKit as A
import Quartz as Q
from . import _ink as I


def _rgb(code):
    return tuple(((code >> i) & 255)/255. for i in (16, 8, 0))


def _path(points):
    path = Q.CGPathCreateMutable()
    if len(points) == 1:
        x, y = points[0]
        points = [(x, y), (x+.001, y)]
    Q.CGPathAddLines(path, None, points, len(points))
    return path


def _paths(stroke, size):
    width = stroke.width(size)
    for group in I.outline(stroke, size):
        if stroke.tool != "pen" or len(group) < 2:
            yield width*I.thickness(stroke.tool, group[0][2]), _path([(x,y) for x,y,_ in group])
            continue
        # Use one path for adjacent samples with similar pressure. This keeps
        # constant-pressure strokes (incl. mouse) compact in vector exports.
        start = group[0]
        current = None
        points = [start[:2]]
        for sample in group[1:]:
            factor = I.thickness("pen", (sample[2]+start[2])*.5)
            if current is not None and abs(factor-current) > .045:
                yield width*current, _path(points)
                points = [start[:2]]
                current = None
            if current is None:
                current = factor
            points.append(sample[:2])
            start = sample
        yield width*current, _path(points)


def _dot(ctx, x, y, size, code, alpha):
    Q.CGContextSetRGBFillColor(ctx, *_rgb(code), alpha)
    Q.CGContextFillEllipseInRect(ctx, Q.CGRectMake(x-size/2, y-size/2, size, size))


def _effects(ctx, board, w, h, now):
    if board.trace:
        old = None
        for x, y, stamp in board.trace:
            x, y = x*w, y*h
            alpha = min(1., max(0., 1.-(now-stamp)/.45))
            if old is not None and alpha > 0:
                Q.CGContextSetRGBStrokeColor(ctx, *_rgb(board.rgb), .87*alpha)
                Q.CGContextSetLineWidth(ctx, 4.*alpha)
                Q.CGContextBeginPath(ctx)
                Q.CGContextMoveToPoint(ctx, *old)
                Q.CGContextAddLineToPoint(ctx, x, y)
                Q.CGContextStrokePath(ctx)
            old = x,y
        if board.pointer is None and old:
            _dot(ctx, *old, 12, board.rgb, alpha)
    if board.pointer is None:
        return
    x, y = board.pointer[0]*w, board.pointer[1]*h
    if board.tool == "spot":
        radius = min(w,h)*.145
        Q.CGContextSetRGBFillColor(ctx, .018, .03, .065, .70)
        Q.CGContextBeginPath(ctx)
        Q.CGContextAddRect(ctx, Q.CGRectMake(0,0,w,h))
        Q.CGContextAddEllipseInRect(ctx, Q.CGRectMake(x-radius, y-radius, radius*2, radius*2))
        Q.CGContextEOFillPath(ctx)
    elif board.tool == "laser":
        for diameter, alpha in ((42,.08),(28,.23),(14,1.)):
            _dot(ctx, x, y, diameter, board.rgb, alpha)
        _dot(ctx, x, y, 6, 0xFFFFFF, 1.)
    elif board.tool == "erase":
        radius = board.radius * min(w,h)/min(board.size)
        _dot(ctx, x, y, 2*radius, 0xFFFFFF, .67)
        Q.CGContextSetRGBStrokeColor(ctx,.18,.22,.27,.85)
        Q.CGContextSetLineWidth(ctx, 1.25)
        Q.CGContextStrokeEllipseInRect(ctx, Q.CGRectMake(x-radius,y-radius,2*radius,2*radius))


class Renderer:
    def __init__(self):
        self.size = None
        self.cache = {}

    def draw(self, ctx, board, area, *, live=True, now=None):
        x, y, w, h = area
        if min(w,h) <= 0:
            return
        size = (w,h)
        if self.size != size:
            self.cache.clear()
            self.size = size
        strokes = board.preview() if live else board.strokes
        if len(self.cache) > len(strokes)+12:
            self.cache = {s:self.cache[s] for s in strokes if s in self.cache}
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextClipToRect(ctx,Q.CGRectMake(0,0,w,h))
            Q.CGContextSetLineJoin(ctx,Q.kCGLineJoinRound)
            Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
            for stroke in strokes:
                paths = self.cache.get(stroke)
                if paths is None:
                    paths = tuple(_paths(stroke, size))
                    if stroke is not board.draft:
                        self.cache[stroke] = paths
                alpha = .34 if stroke.tool == "marker" else 1.
                Q.CGContextSetRGBStrokeColor(ctx, *_rgb(stroke.color), alpha)
                for width, path in paths:
                    Q.CGContextSetLineWidth(ctx,width)
                    Q.CGContextAddPath(ctx,path)
                    Q.CGContextStrokePath(ctx)
            if live:
                _effects(ctx,board,w,h,time.monotonic() if now is None else now)
        finally:
            Q.CGContextRestoreGState(ctx)


def png(board, size, scale=2.):
    """Bound memory to 16 MP. No window, wallpaper or desktop is sampled."""
    if not all(math.isfinite(n) and 0 < n <= 100000 for n in (*size, scale)):
        raise ValueError("无效的画面尺寸")
    ratio = min(scale, 4096/max(size), math.sqrt(16_000_000/(size[0]*size[1])))
    w,h = (max(1, int(n*ratio)) for n in size)
    ctx = Q.CGBitmapContextCreate(None,w,h,8,w*4,Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),
                                  Q.kCGImageAlphaPremultipliedLast)
    if not ctx:
        raise RuntimeError("未能创建导出画布")
    Q.CGContextClearRect(ctx,Q.CGRectMake(0,0,w,h))
    Renderer().draw(ctx, board, (0,0,w,h), live=False)
    bitmap = A.NSBitmapImageRep.alloc().initWithCGImage_(Q.CGBitmapContextCreateImage(ctx))
    data = bitmap.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    if not data:
        raise RuntimeError("导出笔迹失败")
    return bytes(data)


def save_location(default, kind, message):
    panel = A.NSSavePanel.savePanel()
    panel.setAllowedFileTypes_([kind])
    panel.setNameFieldStringValue_(default)
    panel.setMessage_(message)
    if panel.runModal() == A.NSModalResponseOK and panel.URL() and panel.URL().isFileURL():
        return str(panel.URL().path())
    return None


def write_file(path, data):
    """Commit only a complete, nonempty export to the selected path."""
    if not data:
        raise ValueError("无法写入空文件")
    fd, tmp = tempfile.mkstemp(prefix=".mipad-", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
