"""TouchCanvas chrome: semantic tokens, native actions and original vector glyphs."""

import AppKit as A
import Quartz as Q
import objc
from dataclasses import dataclass
from math import sin, tau

from .model import Sample, Stroke
from .render import draw_stroke, draw_page

HIT = 44
WIDE_BREAK = 1040
SPACE_TIGHT, SPACE_SMALL, SPACE_GROUP, SPACE_GUTTER, SPACE_SECTION = (4, 8, 12, 16, 24)
R_CONTROL, R_TILE, R_SURFACE = 10, 13, 19
TYPE = {'title': 15, 'body': 13, 'caption': 11, 'metric': 12}
SHADOW = (.12, 12, -3)
PALETTE = {
    'desk': ('#EFEEF1', '#25262C'), 'chrome': ('#F9F8FB', '#303137'),
    'panel': ('#FCFBFD', '#35363E'), 'ink': ('#262839', '#F1F0F7'),
    'secondary': ('#5D5E71', '#BBBACB'), 'disabled': ('#757688', '#9292A5'),
    'line': ('#DBDBE5', '#4D4F5D'), 'hover': ('#EDECF4', '#43444F'),
    'pressed': ('#DCD9F1', '#54516C'), 'selected': ('#E6E2F6', '#484264'),
    'accent': ('#534291', '#CEC2FF'), 'warning': ('#8A5218', '#FFD098'),
    'preview': ('#F3F1F6', '#ECEAF2'), 'shadow': ('#221B3B', '#080810'),
}


def is_dark(view):
    return view.effectiveAppearance().bestMatchFromAppearancesWithNames_(
        [A.NSAppearanceNameAqua, A.NSAppearanceNameDarkAqua]) == A.NSAppearanceNameDarkAqua


def rgb(hex_value):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        *(int(hex_value[i:i+2], 16) / 255 for i in (1, 3, 5)), 1.0)


def color(view, role):
    return rgb(PALETTE[role][is_dark(view)])


def rect(x, y, width, height):
    return A.NSMakeRect(x, y, width, height)


def rounded(box, radius, fill=None, border=None):
    path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(box, radius, radius)
    if fill is not None:
        fill.setFill()
        path.fill()
    if border is not None:
        border.setStroke()
        path.setLineWidth_(1)
        path.stroke()


def typeface(role, strong=False):
    return A.NSFont.systemFontOfSize_weight_(TYPE[role], A.NSFontWeightSemibold
                                             if strong else A.NSFontWeightRegular)


def text(view, value, box, role='body', ink='ink', *, align=A.NSTextAlignmentLeft, strong=False):
    style = A.NSMutableParagraphStyle.alloc().init()
    style.setAlignment_(align)
    style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    attrs = {A.NSFontAttributeName: typeface(role, strong),
             A.NSForegroundColorAttributeName: color(view, ink),
             A.NSParagraphStyleAttributeName: style}
    A.NSAttributedString.alloc().initWithString_attributes_(value, attrs).drawInRect_(box)


def symbol(view, name, title, x, y, *, tint=None, size=17):
    if not name:
        return
    image = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, title)
    if image is None:
        text(view, title[:1], rect(x-9, y-9, 18, 18), align=A.NSTextAlignmentCenter)
        return
    config = A.NSImageSymbolConfiguration.configurationWithPointSize_weight_(size, A.NSFontWeightMedium)
    palette = A.NSImageSymbolConfiguration.configurationWithPaletteColors_([tint or color(view, 'ink')])
    image = image.imageWithSymbolConfiguration_(config.configurationByApplyingConfiguration_(palette))
    w, h = image.size().width, image.size().height
    image.drawInRect_(rect(x-w/2, y-h/2, w, h))


def polygon(vertices, fill):
    p = A.NSBezierPath.bezierPath()
    p.moveToPoint_(vertices[0])
    for v in vertices[1:]:
        p.lineToPoint_(v)
    p.closePath()
    fill.setFill()
    p.fill()


def brush(tool, x, y):
    """Original brush silhouettes; one material edge, one light edge, no image assets."""
    if tool == 'eraser':
        transform = A.NSAffineTransform.transform()
        A.NSGraphicsContext.saveGraphicsState()
        try:
            transform.translateXBy_yBy_(x, y)
            transform.rotateByDegrees_(-17)
            transform.concat()
            rounded(rect(-9, 0, 18, 29), 5, rgb('#DAA4B1'))
            rounded(rect(-9, 0, 18, 12), 4, rgb('#E1DDE7'))
            rounded(rect(-6, 13, 2, 12), 1, rgb('#F2C7D0'))
        finally:
            A.NSGraphicsContext.restoreGraphicsState()
        return
    barrel, edge, ferrule = {
        'fountain': ('#33384D', '#72788D', '#B7BDCB'),
        'ballpoint': ('#465B90', '#879DD6', '#C3CDE3'),
        'pencil': ('#777A87', '#BFC0CB', '#E6C6A2'),
        'highlighter': ('#CBA141', '#F1D177', '#F8E8AA'),
    }[tool]
    width = 17 if tool == 'highlighter' else 13
    rounded(rect(x-width/2, y, width, 21), 3, rgb(barrel))
    rounded(rect(x-width/2+2, y+4, 2.5, 14), 1, rgb(edge))
    rounded(rect(x-width/2, y+18, width, 6), 2, rgb(ferrule))
    if tool == 'fountain':
        polygon([(x-5.5,y+24),(x+5.5,y+24),(x+4,y+30),(x,y+36),(x-4,y+30)], rgb('#4E5368'))
        polygon([(x-1,y+31),(x,y+35),(x+1,y+30),(x,y+27)], rgb('#CED4E2'))
    elif tool == 'ballpoint':
        polygon([(x-5,y+24),(x+5,y+24),(x+1.6,y+33),(x-1.6,y+33)], rgb('#91A5D2'))
        rounded(rect(x-1.4,y+32,2.8,3.6), 1, rgb('#263F77'))
    elif tool == 'pencil':
        polygon([(x-6.5,y+23),(x+6.5,y+23),(x,y+36)], rgb('#DCB58A'))
        polygon([(x-2.3,y+31),(x+2.3,y+31),(x,y+36)], rgb('#454556'))
    elif tool == 'highlighter':
        polygon([(x-6.5,y+24),(x+6.5,y+24),(x+6.5,y+35),(x-6.5,y+31)], rgb('#E9B737'))


class Surface(A.NSView):
    def initWithFrame_(self, frame):
        self = objc.super(Surface, self).initWithFrame_(frame)
        if self is not None:
            self.radius, self.fill_role, self.outlined = R_SURFACE, 'chrome', True
        return self

    @objc.python_method
    def float_above(self):
        alpha, blur, offset = SHADOW
        shade = A.NSShadow.alloc().init()
        shade.setShadowColor_(color(self, 'shadow').colorWithAlphaComponent_(alpha))
        shade.setShadowOffset_(A.NSMakeSize(0, offset))
        shade.setShadowBlurRadius_(blur)
        self.setShadow_(shade)
        self._floating = True

    def drawRect_(self, dirty):
        rounded(A.NSInsetRect(self.bounds(), .5, .5), self.radius, color(self, self.fill_role),
                color(self, 'line') if self.outlined else None)

    def viewDidChangeEffectiveAppearance(self):
        objc.super(Surface, self).viewDidChangeEffectiveAppearance()
        if getattr(self, '_floating', False):
            self.float_above()
        self.setNeedsDisplay_(True)


class Control(A.NSButton):
    """Painted chrome over NSButton: keep native focus, action and accessibility."""

    def initWithFrame_(self, frame):
        self = objc.super(Control, self).initWithFrame_(frame)
        if self is not None:
            self.setBordered_(False)
            self.setTitle_('')
            self._hover = False
            self._tracking = None
            self.kind, self.glyph, self.label, self.value = 'icon', None, '', None
            self.selected = False
        return self

    @objc.python_method
    def configure(self, kind, glyph, label, value=None):
        self.kind, self.glyph, self.label, self.value = kind, glyph, label, value
        self.setAccessibilityLabel_(label)
        self.setToolTip_(label)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def set_selected(self, chosen):
        self.selected = bool(chosen)
        self.setState_(A.NSControlStateValueOn if chosen else A.NSControlStateValueOff)
        self.setNeedsDisplay_(True)

    def acceptsFirstMouse_(self, event):
        return True

    def isFlipped(self):
        # Match the panel coordinate system: nibs up, captions below.
        return False

    def updateTrackingAreas(self):
        objc.super(Control, self).updateTrackingAreas()
        tracking = getattr(self, '_tracking', None)
        if tracking is not None:
            self.removeTrackingArea_(tracking)
        flags = (A.NSTrackingMouseEnteredAndExited | A.NSTrackingActiveInKeyWindow |
                 A.NSTrackingInVisibleRect)
        self._tracking = A.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            self.bounds(), flags, self, None)
        self.addTrackingArea_(self._tracking)

    def mouseEntered_(self, event):
        self._hover = True
        self.setNeedsDisplay_(True)

    def mouseExited_(self, event):
        self._hover = False
        self.setNeedsDisplay_(True)

    def viewDidChangeEffectiveAppearance(self):
        objc.super(Control, self).viewDidChangeEffectiveAppearance()
        self.setNeedsDisplay_(True)

    def drawRect_(self, dirty):
        b = self.bounds().size
        x, y = b.width / 2, b.height / 2
        enabled = self.isEnabled()
        ink = ('disabled' if not enabled else 'accent' if self.selected else
               'warning' if self.kind == 'warning' else 'ink')
        fill = ('pressed' if self.isHighlighted() else 'selected' if self.selected else
                'hover' if self._hover else None) if enabled else None
        if fill:
            rounded(A.NSInsetRect(self.bounds(), 2, 2), R_TILE if self.kind == 'brush' else R_CONTROL,
                    color(self, fill))
        elif self.kind in ('mode', 'top'):
            rounded(A.NSInsetRect(self.bounds(), 2, 2), R_CONTROL, color(self, 'chrome'), color(self, 'line'))
        if self.kind == 'brush':
            brush(self.value, x, 23)
            text(self, self.label, rect(0, 4, b.width, 15), 'caption', ink,
                 align=A.NSTextAlignmentCenter, strong=self.selected)
            if self.selected:
                symbol(self, 'ellipsis', '', b.width-8, b.height-9, tint=color(self, 'accent'), size=9)
        elif self.kind == 'swatch':
            if self.selected:
                rounded(rect(x-12.5,y-12.5,25,25), 12.5, None, color(self, 'accent'))
            rounded(rect(x-8.5,y-8.5,17,17), 8.5, rgb(self.value), color(self, 'line'))
        elif self.kind == 'row':
            shift = 39 if self.glyph else 12
            symbol(self, self.glyph, self.label, 19, y, tint=color(self, ink), size=15)
            text(self, self.label, rect(shift, y-9, b.width-shift-36, 18), 'body', ink,
                 strong=self.selected)
            if self.selected:
                symbol(self, 'checkmark', '', b.width-19, y, tint=color(self, 'accent'), size=12)
            elif self.value == 'submenu':
                symbol(self, 'chevron.right', '', b.width-19, y, tint=color(self, 'secondary'), size=12)
        elif self.kind == 'metric':
            text(self, self.label, rect(0, y-9, b.width, 18), 'metric', ink,
                 align=A.NSTextAlignmentCenter, strong=True)
        else:
            if self.kind == 'mode':
                symbol(self, self.glyph, self.label, x-5, y, tint=color(self, ink))
                symbol(self, 'chevron.down', '', x+11, y, tint=color(self, 'secondary'), size=8)
            else:
                symbol(self, self.glyph, self.label, x, y, tint=color(self, ink))


def control(kind, glyph, label, target=None, action=None, value=None, frame=None):
    button = Control.alloc().initWithFrame_(frame or rect(0, 0, HIT, HIT))
    button.configure(kind, glyph, label, value)
    if action is not None:
        button.setTarget_(target)
        button.setAction_(action)
    return button


class TrackCell(A.NSSliderCell):
    def drawBarInside_flipped_(self, box, flipped):
        view = self.controlView()
        if view is None:
            return
        x, w = box.origin.x, box.size.width
        y = A.NSMidY(box) - 2
        value = (self.doubleValue()-self.minValue()) / max(.001, self.maxValue()-self.minValue())
        rounded(rect(x, y, w, 4), 2, color(view, 'line'))
        if value > 0 and self.isEnabled():
            rounded(rect(x, y, w*value, 4), 2, color(view, 'accent'))

    def drawKnob_(self, box):
        view = self.controlView()
        if view is not None:
            rounded(rect(A.NSMidX(box)-7, A.NSMidY(box)-7, 14, 14), 7,
                    color(view, 'accent' if self.isEnabled() else 'disabled'))


class Track(A.NSSlider):
    @classmethod
    def cellClass(cls):
        return TrackCell

    def acceptsFirstMouse_(self, event):
        return True


@dataclass(frozen=True)
class PreviewSettings:
    tool: str
    color: str
    width: float
    opacity: float


class BrushPreview(Surface):
    def drawRect_(self, dirty):
        objc.super(BrushPreview, self).drawRect_(dirty)
        stroke = getattr(self, 'stroke', None)
        if stroke is None:
            return
        size = self.bounds().size
        context = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextSaveGState(context)
        try:
            Q.CGContextClipToRect(context, Q.CGRectMake(5, 5, size.width-10, size.height-10))
            if stroke.tool == 'eraser':
                # Eraser changes footprint only, never an ink alpha.
                rounded(rect(size.width/2-stroke.width/2, size.height/2-stroke.width/2,
                             stroke.width, stroke.width), stroke.width/2, rgb('#DAA4B1'))
            else:
                points = [Sample(18 + (size.width-36)*i/32,
                                 size.height/2 + 11 * sin(i/32*tau),
                                 .30 + .66 * i/32, .35 * i/32, .10) for i in range(33)]
                draw_stroke(context, Stroke(stroke.tool, stroke.color, stroke.width, points,
                                            opacity=stroke.opacity))
        finally:
            Q.CGContextRestoreGState(context)


def thumbnail(page):
    """Render a small immutable image for a note's first page (real ink and ruling)."""
    w, h = page.dimensions
    scale = min(46/w, 46/h)
    width, height = max(1, round(w*scale)), max(1, round(h*scale))
    image = A.NSImage.alloc().initWithSize_((width, height))
    image.lockFocus()
    try:
        context = A.NSGraphicsContext.currentContext().CGContext()
        Q.CGContextTranslateCTM(context, 0, height)
        Q.CGContextScaleCTM(context, scale, -scale)
        draw_page(context, page)
    finally:
        image.unlockFocus()
    return image
