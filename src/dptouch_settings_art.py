"""AppKit artwork shared by the settings pages. All drawing uses top-left coordinates.

Only immutable images and colours are cached. Views own selection, accessibility
and state. Drawing never reads device state, changes preferences or starts a timer.
"""
from contextlib import contextmanager
from functools import lru_cache

import AppKit as A
import objc

import dptouch_workbench as WB


# Same family of colours as the workbench. Saturated ink is reserved for status
# and selection, so the accent is still readable with Increase Contrast on.
TINTS = {
    'general': (0x606E80, 0xABBACD), 'appearance': (0xBF6322, 0xFFB46C),
    'display': (0x5F5CC9, 0xACA7FF), 'touch': (0x087F80, 0x6EDDD4),
    'sound': (0x166C9A, 0x79CEFA),
    'gestures': (0xC94A36, 0xFF9480), 'keyboard': (0x306DB9, 0x86BFFF),
    'permissions': (0x167454, 0x61D9A9), 'runtime': (0x9C5279, 0xFFA9CD),
    'brand': (0xC5442D, 0xFF8D75),
}


@lru_cache(maxsize=128)
def rgb(value, alpha=1.0):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        (value >> 16) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255, alpha)


def dark():
    from dptouch_window import _is_dark
    return _is_dark()


def tint(key):
    return rgb(TINTS.get(key, TINTS['brand'])[int(dark())])


def surface():
    return rgb(0x302F32 if dark() else 0xFFFFFF)


def border():
    return rgb(0xFFFFFF, .105) if dark() else rgb(0x272435, .105)


def wash(color, amount=.105):
    return color.colorWithAlphaComponent_(amount)


@contextmanager
def saved():
    A.NSGraphicsContext.saveGraphicsState()
    try:
        yield
    finally:
        A.NSGraphicsContext.restoreGraphicsState()


def box(x, y, w, h, r=0):
    return A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        A.NSMakeRect(x, y, w, h), r, r)


def fill(color, x, y, w, h, r=0):
    color.setFill()
    box(x, y, w, h, r).fill()


def stroke(color, path, width=1):
    color.setStroke()
    path.setLineWidth_(width)
    path.stroke()


def line(color, width, *points):
    p = A.NSBezierPath.bezierPath()
    p.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    p.setLineCapStyle_(A.NSRoundLineCapStyle)
    p.moveToPoint_(points[0])
    for point in points[1:]:
        p.lineToPoint_(point)
    stroke(color, p, width)


def dot(color, x, y, radius):
    color.setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(
        A.NSMakeRect(x-radius, y-radius, 2*radius, 2*radius)).fill()


def gradient(path, start, end, angle=90):
    g = A.NSGradient.alloc().initWithStartingColor_endingColor_(start, end)
    g.drawInBezierPath_angle_(path, angle)


def text(value, x, y, width, size=12, color=None, bold=False, center=False):
    style = A.NSMutableParagraphStyle.alloc().init()
    style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    if center:
        style.setAlignment_(A.NSTextAlignmentCenter)
    font = A.NSFont.systemFontOfSize_weight_(size, .3 if bold else 0)
    title = A.NSAttributedString.alloc().initWithString_attributes_(str(value), {
        A.NSParagraphStyleAttributeName: style, A.NSFontAttributeName: font,
        A.NSForegroundColorAttributeName: color or A.NSColor.labelColor()})
    title.drawInRect_(A.NSMakeRect(x, y, width, size * 1.6))


def picture(image, x, y, w, h, opacity=1.0):
    if image is not None:
        image.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
            A.NSMakeRect(x, y, w, h), A.NSZeroRect,
            A.NSCompositingOperationSourceOver, opacity, True, None)


@lru_cache(maxsize=1)
def _wallpaper():
    from dptouch_window import asset_path
    return A.NSImage.alloc().initWithContentsOfFile_(asset_path('assets/workbench/wall.webp'))


def wallpaper(x, y, w, h, r=0):
    image = _wallpaper()
    frame = box(x, y, w, h, r)
    if image is None:
        gradient(frame, rgb(0x393350), rgb(0xE77C61), 24)
        return
    with saved():
        frame.addClip()
        scale = max(w / image.size().width, h / image.size().height)
        dw, dh = scale*image.size().width, scale*image.size().height
        picture(image, x+(w-dw)/2, y+(h-dh)/2, dw, dh)


def shadow(path, blur=8, opacity=.17):
    with saved():
        s = A.NSShadow.alloc().init()
        s.setShadowColor_(rgb(0x110E17, opacity))
        s.setShadowOffset_((0, -blur * .33))
        s.setShadowBlurRadius_(blur)
        s.set()
        rgb(0x2B2732).setFill()
        path.fill()


def tile(parent, rect, symbol, key, size=16, plain=False):
    """A decorative SF Symbol. The adjacent named control remains the hit target."""
    from dptouch_window import _fill_view, _icon
    ink = tint(key)
    holder = _fill_view(rect, wash(ink, .14 if dark() else .095), ident="line")
    holder.setWantsLayer_(True)
    holder.layer().setCornerRadius_(rect.size.width * .285)
    holder.layer().setMasksToBounds_(True)
    glyph = _icon(symbol, size, .11, ink)
    if glyph is None:
        return
    glyph.setFrameOrigin_(((rect.size.width-size)/2, (rect.size.height-size)/2))
    if plain:
        glyph.setFrameOrigin_((glyph.frame().origin.x+rect.origin.x,
                               glyph.frame().origin.y+rect.origin.y))
        parent.addSubview_(glyph)
    else:
        holder.addSubview_(glyph)
        parent.addSubview_(holder)


def auxiliary_origin(parent, child, visible, beside=False):
    """Choose a point on the host screen, including displays with negative origins."""
    px, py, pw, ph = parent
    w, h = child
    sx, sy, sw, sh = visible
    xmin, xmax = sx+10, sx+sw-w-10
    ymin, ymax = sy+10, sy+sh-h-10
    x, y = px+(pw-w)/2, py+(ph-h)/2
    if beside:
        right, left = px+pw+12, px-w-12
        if right <= xmax or left >= xmin:
            x, y = (right if right <= xmax else left), py+ph-h
        else:
            # Narrow displays cannot fit both windows side by side.
            x = px+pw-w-24
            y = py+ph-h-54
    return (round(max(xmin, min(xmax, x))) if xmin <= xmax else sx,
            round(max(ymin, min(ymax, y))) if ymin <= ymax else sy+sh-h)


def position_window(window, parent, beside=False):
    screen = parent.screen()
    if screen is None:
        window.center()
        return
    f, visible = parent.frame(), screen.visibleFrame()
    point = auxiliary_origin((*f.origin, *f.size), tuple(window.frame().size),
                             (*visible.origin, *visible.size), beside)
    window.setFrameOrigin_(point)


def check(x, y, selected, ink):
    if selected:
        dot(ink, x, y, 8)
        line(rgb(0xFFFFFF), 1.8, (x-3.6, y), (x-1, y+2.5), (x+3.9, y-3.3))
    else:
        stroke(A.NSColor.tertiaryLabelColor(), box(x-7, y-7, 14, 14, 7), 1.2)


def pointer(x, y, scale=1):
    p = A.NSBezierPath.bezierPath()
    p.moveToPoint_((x, y))
    for dx, dy in ((.2, 19), (5, 14), (9, 22), (13, 20), (9, 12), (16, 12)):
        p.lineToPoint_((x+dx*scale, y+dy*scale))
    p.closePath()
    p.setLineJoinStyle_(A.NSRoundLineJoinStyle)
    stroke(rgb(0xFFFFFF), p, 2.5*scale)
    rgb(0x1E1B26).setFill()
    p.fill()


def stylus(x, y, length, angle=-37):
    """Smooth barrel, tapered white nib and rounded end of the Inspiration Pen Pro."""
    with saved():
        t = A.NSAffineTransform.transform()
        t.translateXBy_yBy_(x, y)
        t.rotateByDegrees_(angle)
        t.concat()
        path = box(11, -5, length-11, 10, 5)
        shadow(path, 4, .25)
        nose = A.NSBezierPath.bezierPath()
        nose.moveToPoint_((0, 0))
        for pt in ((3, -1.8), (14, -5), (17, -5), (17, 5), (14, 5), (3, 1.8)):
            nose.lineToPoint_(pt)
        nose.closePath()
        gradient(nose, rgb(0xFFFFFF), rgb(0xB8AFAE))
        stroke(rgb(0x31272A, .18), nose, .55)
        gradient(path, rgb(0xFFFFFF), rgb(0xC3BFC2))
        stroke(rgb(0x31272A, .19), path, .55)
        line(rgb(0xFFFFFF, .9), 1.3, (15, -3.35), (length-5, -3.35))
        dot(rgb(0xFCF9F7), .5, 0, 1.05)


def _window(x, y, w, h, night, detailed=False):
    chrome = rgb(0x232226 if night else 0xFBFAF9)
    pane = rgb(0x312C30 if night else 0xF3EDE7)
    ink = rgb(0xFDFBFA if night else 0x211F25)
    r = max(4, w * .031)
    fill(chrome, x, y, w, h, r)
    stroke(rgb(0xFFFFFF, .25), box(x+.5, y+.5, w-1, h-1, r), .8)
    for i, color in enumerate((0xFF6259, 0xFFBD45, 0x28CA42)):
        dot(rgb(color), x+w*(.045+i*.034), y+h*.071, w*.0105)
    fill(wash(ink, .09), x+w*.35, y+h*.042, w*.3, h*.078, 4)
    fill(wash(ink, .22), x+w*.357, y+h*.05, w*.093, h*.062, 3)
    if detailed:
        text('设备工作台', x+.049*w, y+.165*h, w*.55, w*.038, ink, True)
    else:
        fill(wash(ink, .7), x+.053*w, y+.19*h, w*.22, h*.046, 2)
    area = (x+.05*w, y+.27*h, w*.90, h*.49)
    fill(pane, *area, r*.68)
    pw = min(area[2], area[3] * 3.2)
    for name in WB._layers(WB.HOST.family(), True, True, True):
        picture(WB._plate(name), x+(w-pw)/2, area[1]+(area[3]-pw/3.2)/2, pw, pw/3.2)
    for i, color in enumerate((0x7B72E2, 0x28B7BA, 0xF27659)):
        dx = x + (.065+i*.303)*w
        fill(rgb(color, .22), dx, y+h*.82, w*.053, w*.053, w*.014)
        dot(rgb(color), dx+w*.026, y+h*.82+w*.026, w*.011)
        if detailed:
            text(('显示器', '手指触控', '触控笔')[i], dx+w*.069, y+h*.825, w*.2, w*.029, ink, True)
        else:
            fill(wash(ink, .53), dx+w*.066, y+h*.839, w*.144, h*.03, 1.3)


def miniature(x, y, w, h, mode, detailed=False):
    shadow(box(x, y, w, h, w*.031), 12 if detailed else 5, .4)
    if mode == 'system':
        for i in range(2):
            with saved():
                box(x+w*i/2, y, w/2, h).addClip()
                _window(x, y, w, h, i == 1, detailed)
    else:
        _window(x, y, w, h, mode == 'dark', detailed)


class ThemeStage(A.NSView):
    def isFlipped(self):
        return True

    def drawRect_(self, rect):
        w, h = self.bounds().size
        wallpaper(0, 0, w, h, 17)
        # A miniature of the actual application, using the same host as Overview.
        miniature((w-302)/2, (h-208)/2, 302, 208, 'dark' if dark() else 'light', True)


class StatusPlate(A.NSView):
    """Shared status panel. Text and actions are regular, accessible siblings."""
    kind = 'access'
    status = 'waiting'

    def isFlipped(self):
        return True

    @objc.python_method
    def update(self, status):
        if self.status != status:
            self.status = status
            self.setNeedsDisplay_(True)

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        ready = self.status == 'ready'
        ink = tint('permissions' if ready else 'general' if self.status == 'waiting' else 'appearance')
        area = box(.5, .5, w-1, h-1, 16)
        surface().setFill()
        area.fill()
        with saved():
            area.addClip()
            gradient(area, wash(ink, .04), wash(ink, .18), 8)
            cx, cy = w-92, h/2
            for size in (50, 66, 84, 105):
                stroke(wash(ink, .115), box(cx-size, cy-size, size*2, size*2, size), .8)
            dot(wash(ink, .45), cx-55, cy-36, 2.7)
            dot(wash(ink, .61), cx+78, cy+31, 3.4)
            if self.kind == 'access':
                p = A.NSBezierPath.bezierPath()
                p.moveToPoint_((cx, cy-35))
                p.lineToPoint_((cx+29, cy-24))
                p.curveToPoint_controlPoint1_controlPoint2_((cx, cy+36), (cx+30, cy+8), (cx+23, cy+23))
                p.curveToPoint_controlPoint1_controlPoint2_((cx-29, cy-24), (cx-23, cy+23), (cx-30, cy+8))
                p.closePath()
                gradient(p, wash(ink, .53), ink, 56)
                stroke(wash(ink, .26), p)
                if ready:
                    line(surface(), 4.5, (cx-12, cy), (cx-4, cy+8), (cx+12, cy-10))
                else:
                    line(surface(), 4, (cx, cy-13), (cx, cy+2))
                    dot(surface(), cx, cy+11, 2.6)
            else:
                dot(wash(ink, .14), cx, cy, 38)
                line(ink, 3.2, (cx-52, cy), (cx-24, cy), (cx-15, cy-14),
                     (cx-7, cy+10), (cx+2, cy-28), (cx+12, cy+19),
                     (cx+20, cy), (cx+42, cy))
        stroke(border(), area)


def pen_sample(x, y, w, h, pro):
    """Two different actions, illustrated with the same buttonless pencil."""
    cx, cy = x+w/2, y+h/2
    area = box(x, y, w, h, 11)
    with saved():
        area.addClip()
        if pro:
            gradient(area, rgb(0xFFF5E6), rgb(0xF8E4D6), 30)
            for i in range(9):
                for j in range(26):
                    dot(rgb(0x96553B, .20), x+9+13*j, y+7+13*i, .72)
            # A continuous, pressure-shaped brush stroke.
            p = A.NSBezierPath.bezierPath()
            p.moveToPoint_((cx-117, cy+14))
            for end, a, b in (
                ((-36, -14), (-91, 16), (-61, -42)),
                ((33, 13), (-11, 14), (-6, 34)),
                ((58, 2), (42, 8), (49, 5)),
                ((24, 24), (44, 9), (41, 14)),
                ((-49, -11), (-24, 49), (-23, -12)),
                ((-117, 14), (-69, -13), (-87, 21)),
            ):
                p.curveToPoint_controlPoint1_controlPoint2_(
                    (cx+end[0],cy+end[1]), (cx+a[0],cy+a[1]), (cx+b[0],cy+b[1]))
            gradient(p, rgb(0xBE3C4E), rgb(0xFF8B31), 0)
            stylus(cx+58, cy+2, 115, -32)
        else:
            wallpaper(x, y, w, h)
            panel = box(cx-88, cy-30, 149, 73, 7)
            shadow(panel, 6)
            rgb(0xF6F4F5).setFill()
            panel.fill()
            fill(rgb(0xEBE9EC), cx-88, cy-30, 42, 73, 6)
            for i, color in enumerate((0xFF6059, 0xFFB937, 0x21BD50)):
                dot(rgb(color), cx-80+i*7, cy-22, 2)
            for i in range(3):
                fill(rgb(0xD2CFD6), cx-81, cy-9+i*10, 28-i*2, 3, 1.5)
                selected = i == 1
                fill(rgb(0xFFDCD2 if selected else 0xE8E7EA), cx-38, cy-20+i*18, 90, 15, 3)
                fill(rgb(0xD45435 if selected else 0xA9A7B0), cx-33, cy-14+i*18, 35+i*3, 3, 1.5)
            dot(rgb(0xEF6E42,.21), cx+30, cy+5, 13)
            dot(rgb(0xE05A3B), cx+30, cy+5, 6)
            pointer(cx+26, cy+6, .92)
            stylus(cx+32, cy+4, 138, -30)


class TouchRoute(A.NSView):
    """Render only the resolved route, never the user's preferred policy."""
    data = None

    def isFlipped(self):
        return True

    @objc.python_method
    def update(self, kind, data, description):
        if self.data != data:
            self.data = data
            self.setNeedsDisplay_(True)
        self.setAccessibilityElement_(True)
        self.setAccessibilityRole_("AXImage")
        self.setAccessibilityLabel_(description)

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        route, running = self.data or (None, False)
        live = running and route in ("native", "legacy")
        ink = tint("touch" if live else "general")
        panel = box(.5, .5, w-1, h-1, 16)
        surface().setFill()
        panel.fill()
        with saved():
            panel.addClip()
            gradient(panel, wash(ink, .035), wash(ink, .175), 5)
            # Plate source is 960x300 design points. Isolate the tablet, including
            # its original shadow, without exposing an unattached USB cable.
            width = 543
            left = w-141-width*276/960
            top = (h-width/3.2)/2+6
            source = "pad-touch" if live and route == "native" else "pad-desk" if live else "pad-off"
            if live:
                picture(WB._plate("lead-desktop"), left, top, width, width/3.2)
            picture(WB._plate(source), left, top, width, width/3.2)
            if live and route == "legacy":
                pointer(w-147, h/2-15, 1.15)
        stroke(border(), panel)
