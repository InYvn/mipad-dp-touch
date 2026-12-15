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


def _extent(stroke,size):
    """Conservative coverage of a mark, including arrow wings and round caps."""
    x,y,x2,y2 = stroke.bounds
    w,h = size
    margin = stroke.width(size)*(5.5 if stroke.tool=="arrow" else .8)
    return (x*w-margin,y*h-margin,x2*w+margin,y2*h+margin)


def _effects(ctx, board, w, h, now):
    if board.trace:
        Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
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
        self._fixed = self._surface = self._pixels = self._image = None
        self._partial = False

    def _plot(self,ctx,strokes,size,*,remember=True):
        Q.CGContextSetLineJoin(ctx,Q.kCGLineJoinRound)
        Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
        for stroke in strokes:
            paths = self.cache.get(stroke)
            if paths is None:
                paths = tuple(_paths(stroke,size))
                if remember:
                    self.cache[stroke] = paths
            alpha = .34 if stroke.tool == "marker" else 1.
            Q.CGContextSetRGBStrokeColor(ctx,*_rgb(stroke.color),alpha)
            for width,path in paths:
                Q.CGContextSetLineWidth(ctx,width)
                Q.CGContextAddPath(ctx,path)
                Q.CGContextStrokePath(ctx)

    def _repair(self,before,fixed,size,pixels):
        """Repaint only the damage from erasing / undoing a few strokes.

        Snap outwards to a whole device pixel. This matters for translucent
        highlighter marks crossing the boundary of the repaired area.
        """
        if not before or len(before)<=len(fixed) or len(before)-len(fixed)>48:
            return False
        current = set(fixed)
        if tuple(s for s in before if s in current)!=fixed:
            return False
        changed = [_extent(s,size) for s in before if s not in current]
        if not changed:
            return False
        w,h = size
        sx,sy = pixels[0]/w,pixels[1]/h
        left = max(0,(math.floor(min(r[0] for r in changed)*sx)-2)/sx)
        low = max(0,(math.floor(min(r[1] for r in changed)*sy)-2)/sy)
        right = min(w,(math.ceil(max(r[2] for r in changed)*sx)+2)/sx)
        high = min(h,(math.ceil(max(r[3] for r in changed)*sy)+2)/sy)
        if (right-left)*(high-low)>w*h*.75:
            return False
        def intersects(s):
            x,y,u,v = _extent(s,size)
            return x<right and y<high and u>left and v>low
        area = Q.CGRectMake(left,low,right-left,high-low)
        Q.CGContextSaveGState(self._surface)
        try:
            Q.CGContextClipToRect(self._surface,area)
            Q.CGContextClearRect(self._surface,area)
            self._plot(self._surface,(s for s in fixed if intersects(s)),size)
        finally:
            Q.CGContextRestoreGState(self._surface)
        return True

    def _backing(self,ctx,fixed,size,erasing):
        """One bounded transparent layer for finished marks during interaction.

        Pressure runs can contain thousands of paths. An append needs to paint
        only the new mark. Undo, erase or replacement invalidates the image.
        Never flatten vector exports, pointer effects or an uncommitted draft.
        """
        w,h = size
        transform = Q.CGContextGetCTM(ctx)
        scale = max(1.,math.hypot(transform.a,transform.b),math.hypot(transform.c,transform.d))
        scale = min(scale,4096/max(w,h),math.sqrt(5_000_000/(w*h)))
        pixels = max(1,round(w*scale)),max(1,round(h*scale))
        # Clipping can round the antialiased edge of a curve differently by
        # 1–2 levels. Use the fast partial path only during the active drag.
        # The final frame always has the same coverage as a fresh repaint.
        settle = self._partial and not erasing
        if self._pixels != pixels or self._fixed is not fixed or settle:
            before,self._fixed = self._fixed,fixed
            self._image = None
            self._partial = False
            if len(fixed)<90 and sum(len(s.points) for s in fixed)<1500:
                self._surface = None
            else:
                fresh = self._surface is None or self._pixels!=pixels
                if fresh:
                    iw,ih = pixels
                    self._surface = Q.CGBitmapContextCreate(
                        None,iw,ih,8,iw*4,Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),
                        Q.kCGImageAlphaPremultipliedLast)
                    if self._surface:
                        Q.CGContextScaleCTM(self._surface,iw/w,ih/h)
                if self._surface:
                    if not fresh and not settle and before and fixed[:len(before)]==before:
                        self._plot(self._surface,fixed[len(before):],size)
                    elif not fresh and erasing and self._repair(before,fixed,size,pixels):
                        self._partial = True
                    else:
                        Q.CGContextClearRect(self._surface,Q.CGRectMake(0,0,w,h))
                        self._plot(self._surface,fixed,size)
                    self._image = Q.CGBitmapContextCreateImage(self._surface)
            self._pixels = pixels
        if self._image:
            Q.CGContextDrawImage(ctx,Q.CGRectMake(0,0,w,h),self._image)
            return True
        return False

    def show_selection(self,ctx,marks,size,preview):
        """Drawing a drag ghost must not evict the committed layer.

        Reuse an existing bitmap for Select All. For a dense subset, keep at
        most one separate layer until release. Short selections share paths.
        """
        if self._fixed is marks and self._image is not None and not self._partial:
            Q.CGContextDrawImage(ctx,Q.CGRectMake(0,0,*size),self._image)
        elif not preview._backing(ctx,marks,size,False):
            self._plot(ctx,marks,size)

    def draw(self, ctx, board, area, *, live=True, now=None):
        x, y, w, h = area
        if min(w,h) <= 0:
            return
        size = (w,h)
        if self.size != size:
            self.cache.clear()
            self._fixed = self._surface = self._pixels = self._image = None
            self._partial = False
            self.size = size
        strokes = board.remaining if live and board.remaining is not None else board.strokes
        if len(self.cache) > len(strokes)+12:
            self.cache = {s:self.cache[s] for s in strokes if s in self.cache}
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextClipToRect(ctx,Q.CGRectMake(0,0,w,h))
            if not live or not self._backing(ctx,strokes,size,board.remaining is not None):
                self._plot(ctx,strokes,size)
            if live:
                if board.draft:
                    self._plot(ctx,(board.draft,),size,remember=False)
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


def write_file(path, data, *, verify=None):
    """Commit only a complete, nonempty export to the selected path."""
    if not data:
        raise ValueError("无法写入空文件")
    fd, tmp = tempfile.mkstemp(prefix=".mipad-", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if verify:
            verify()
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
