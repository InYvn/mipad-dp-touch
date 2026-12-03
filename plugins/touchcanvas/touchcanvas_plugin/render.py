"""Shared page-space (top-left origin) Quartz drawing and native export."""

from math import ceil, hypot, isfinite
from pathlib import Path

import Quartz as Q
from Foundation import NSMutableData

from .model import SIZES


def _rect(x, y, width, height):
    """PyObjC needs a real CGRect for the CGContext/CGPath rect arguments."""
    return Q.CGRectMake(float(x), float(y), float(width), float(height))


def _paper(context, kind, width, height):
    Q.CGContextSetRGBFillColor(context, 1, 1, 1, 1)
    Q.CGContextFillRect(context, _rect(0, 0, width, height))
    # Pattern dimensions are physical page points, independent of view zoom.
    pitch = 24
    if kind == 'dots':
        Q.CGContextSetRGBFillColor(context, .62, .68, .74, 1)
        for y in range(pitch, int(height), pitch):
            for x in range(pitch, int(width), pitch):
                Q.CGContextFillEllipseInRect(context, _rect(x - .75, y - .75, 1.5, 1.5))
    elif kind in ('ruled', 'grid'):
        Q.CGContextBeginPath(context)
        for y in range(pitch, int(height), pitch):
            Q.CGContextMoveToPoint(context, 0, y)
            Q.CGContextAddLineToPoint(context, width, y)
        if kind == 'grid':
            for x in range(pitch, int(width), pitch):
                Q.CGContextMoveToPoint(context, x, 0)
                Q.CGContextAddLineToPoint(context, x, height)
        Q.CGContextSetRGBStrokeColor(context, .81, .85, .89, 1)
        Q.CGContextSetLineWidth(context, .65)
        Q.CGContextStrokePath(context)


def _tilt(sample):
    # NSEvent tilt is normalized, not an angle in degrees.
    return min(1, hypot(sample.tx, sample.ty))


def _ribbon(points, radii):
    """A single nonzero-winding fill of tapered joins and circular caps."""
    path = Q.CGPathCreateMutable()
    previous = None
    for p, r in zip(points, radii):
        if r:
            Q.CGPathAddEllipseInRect(path, None, _rect(p.x - r, p.y - r, 2 * r, 2 * r))
        if previous is not None:
            a, ra = previous
            dx, dy = p.x - a.x, p.y - a.y
            length = hypot(dx, dy)
            if length and (ra or r):
                nx, ny = -dy / length, dx / length
                # Winding matches CGPathAddEllipseInRect, including at crossings.
                Q.CGPathMoveToPoint(path, None, a.x - nx * ra, a.y - ny * ra)
                Q.CGPathAddLineToPoint(path, None, p.x - nx * r, p.y - ny * r)
                Q.CGPathAddLineToPoint(path, None, p.x + nx * r, p.y + ny * r)
                Q.CGPathAddLineToPoint(path, None, a.x + nx * ra, a.y + ny * ra)
                Q.CGPathCloseSubpath(path)
        previous = p, r
    return path


def _spline(points):
    """Catmull-Rom through the samples, emitted as cubic Beziers."""
    path = Q.CGPathCreateMutable()
    count = len(points)
    Q.CGPathMoveToPoint(path, None, points[0].x, points[0].y)
    for index in range(count - 1):
        p0 = points[max(0, index - 1)]
        p1, p2 = points[index], points[index + 1]
        p3 = points[min(count - 1, index + 2)]
        Q.CGPathAddCurveToPoint(
            path, None,
            p1.x + (p2.x - p0.x) / 6.0, p1.y + (p2.y - p0.y) / 6.0,
            p2.x - (p3.x - p1.x) / 6.0, p2.y - (p3.y - p1.y) / 6.0,
            p2.x, p2.y)
    return path


def _ink_layers(stroke):
    points, radius = stroke.points, stroke.width / 2
    rgb = tuple(int(stroke.color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    if getattr(stroke, 'smooth', False) and stroke.tool != 'pencil' and len(points) > 2:
        # A quantized finger trace: follow a spline and stroke it, so the ink
        # reads as a curve instead of a staircase.
        outline = Q.CGPathCreateCopyByStrokingPath(
            _spline(points), None, 2 * radius,
            Q.kCGLineCapRound, Q.kCGLineJoinRound, 1)
        return [(outline, (*rgb, .34 if stroke.tool == 'highlighter' else 1))]
    if stroke.tool == 'highlighter':
        path = Q.CGPathCreateMutable()
        start = points[0]
        if all((p.x, p.y) == (start.x, start.y) for p in points):
            Q.CGPathAddEllipseInRect(path, None,
                                     _rect(start.x - radius, start.y - radius,
                                           2 * radius, 2 * radius))
        else:
            Q.CGPathMoveToPoint(path, None, start.x, start.y)
            for p in points[1:]:
                Q.CGPathAddLineToPoint(path, None, p.x, p.y)
            # Fill the outline once, so one gesture doesn't darken on itself.
            path = Q.CGPathCreateCopyByStrokingPath(path, None, 2 * radius,
                                                    Q.kCGLineCapRound, Q.kCGLineJoinRound, 1)
        return [(path, (*rgb, .34))]
    if stroke.tool == 'pencil':
        tilts = [_tilt(p) for p in points]
        base = _ribbon(points, (radius * (.28 + .32 * p.pressure + .85 * t)
                                for p, t in zip(points, tilts)))
        # Side shading widens the light footprint while the darker core narrows.
        core = _ribbon(points, (radius * (.14 + .32 * p.pressure) * max(0, 1 - 1.5 * t)
                                for p, t in zip(points, tilts)))
        return [(base, (*rgb, .36)), (core, (*rgb, .48))]
    minimum = .16 if stroke.tool == 'fountain' else .43
    exponent = 1 if stroke.tool == 'fountain' else .65
    path = _ribbon(points, (radius * (minimum + (1 - minimum) * p.pressure ** exponent)
                            for p in points))
    return [(path, (*rgb, 1))]


def _layers(stroke):
    opacity = getattr(stroke, 'opacity', 1.0)
    return [(path, (*rgba[:3], rgba[3] * opacity)) for path, rgba in _ink_layers(stroke)]


def draw_stroke(context, stroke):
    for path, rgba in _layers(stroke):
        Q.CGContextBeginPath(context)
        Q.CGContextAddPath(context, path)
        Q.CGContextSetRGBFillColor(context, *rgba)
        Q.CGContextFillPath(context)


def _page_dimensions(page):
    return page.dimensions if page.size == 'free' else SIZES[page.size]


def draw_page(context, page, *, include_paper=True, preview=None, cache=None):
    """Draw the page into a context already transformed into top-left page space.

    The optional cache is owned by the view, not the page or export. Only
    committed immutable strokes participate; a live preview is never exported.
    """
    width, height = _page_dimensions(page)
    rect = _rect(0, 0, width, height)
    Q.CGContextSaveGState(context)
    try:
        Q.CGContextClipToRect(context, rect)
        clip = Q.CGContextGetClipBoundingBox(context)
        if include_paper:
            _paper(context, page.paper, width, height)

        def draw(layers):
            for path, rgba in layers:
                if Q.CGRectIntersectsRect(clip, Q.CGPathGetPathBoundingBox(path)):
                    Q.CGContextBeginPath(context)
                    Q.CGContextAddPath(context, path)
                    Q.CGContextSetRGBFillColor(context, *rgba)
                    Q.CGContextFillPath(context)

        for stroke in page.strokes:
            key = id(stroke)
            entry = cache.get(key) if cache is not None else None
            if entry is None:
                entry = stroke, _layers(stroke)
                if cache is not None:
                    if len(cache) >= 256:
                        cache.pop(next(iter(cache)))
                    cache[key] = entry
            draw(entry[1])
        if preview is not None:
            draw(_layers(preview))
    finally:
        Q.CGContextRestoreGState(context)


def _draw_export_page(context, page, height, include_paper, scale=1):
    Q.CGContextSaveGState(context)
    try:
        Q.CGContextTranslateCTM(context, 0, height)
        Q.CGContextScaleCTM(context, scale, -scale)
        draw_page(context, page, include_paper=include_paper)
    finally:
        Q.CGContextRestoreGState(context)


def _png(page, data, include_paper, scale):
    width, height = _page_dimensions(page)
    if not isfinite(scale) or not 0 < scale <= 8:
        raise ValueError('PNG scale must be greater than zero and at most eight')
    w, h = ceil(width * scale), ceil(height * scale)
    if w * h > 80_000_000:
        raise ValueError('PNG 尺寸过大，请改用 PDF 导出')
    colors = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)
    context = Q.CGBitmapContextCreate(None, w, h, 8, 0, colors, Q.kCGImageAlphaPremultipliedLast)
    if context is None:
        raise OSError('Could not create the PNG bitmap')
    Q.CGContextClearRect(context, _rect(0, 0, w, h))
    if include_paper:
        # The outmost, fractional pixel on A4 is part of the paper too.
        Q.CGContextSetRGBFillColor(context, 1, 1, 1, 1)
        Q.CGContextFillRect(context, _rect(0, 0, w, h))
    _draw_export_page(context, page, h, include_paper, scale)
    destination = Q.CGImageDestinationCreateWithData(data, 'public.png', 1, None)
    if destination is None:
        raise OSError('Could not create the PNG encoder')
    Q.CGImageDestinationAddImage(destination, Q.CGBitmapContextCreateImage(context), None)
    if not Q.CGImageDestinationFinalize(destination):
        raise OSError('Could not encode the PNG')


def _pdf(pages, data, include_paper):
    consumer = Q.CGDataConsumerCreateWithCFData(data)
    context = Q.CGPDFContextCreate(consumer, None, None)
    if context is None:
        raise OSError('Could not create the PDF encoder')
    try:
        for page in pages:
            width, height = _page_dimensions(page)
            Q.CGContextBeginPage(context, _rect(0, 0, width, height))
            try:
                _draw_export_page(context, page, height, include_paper)
            finally:
                Q.CGContextEndPage(context)
    finally:
        Q.CGPDFContextClose(context)


def export_note(note, path, fmt, include_paper=True, page_index=None, scale=2):
    """Write one PNG page (default: first) or a vector PDF (default: all pages)."""
    if fmt not in ('png', 'pdf'):
        raise ValueError(f'Unknown export format: {fmt!r}')
    if not note.pages:
        raise ValueError('Cannot export an empty note')
    if page_index is not None and (type(page_index) is not int or not 0 <= page_index < len(note.pages)):
        raise IndexError('Export page index is out of range')
    data = NSMutableData.data()
    if fmt == 'png':
        _png(note.pages[0 if page_index is None else page_index], data, include_paper, scale)
    else:
        pages = note.pages if page_index is None else (note.pages[page_index],)
        _pdf(pages, data, include_paper)
    path = Path(path)
    if not data.length() or not data.writeToFile_atomically_(str(path), True):
        raise OSError(f'Could not write export: {path}')
