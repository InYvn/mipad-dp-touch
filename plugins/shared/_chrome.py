"""Local AppKit helpers. No per-package Objective-C classes in shared code."""
import AppKit as A

R = A.NSMakeRect
P = A.NSMakePoint


def rgb(code, alpha=1.):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        ((code >> 16) & 255)/255, ((code >> 8) & 255)/255, (code & 255)/255, alpha)


def dark():
    current = A.NSAppearance.currentDrawingAppearance()
    return current.bestMatchFromAppearancesWithNames_(
        [A.NSAppearanceNameAqua, A.NSAppearanceNameDarkAqua]) == A.NSAppearanceNameDarkAqua


def box(rect, radius, color, edge=None):
    path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius)
    color.setFill()
    path.fill()
    if edge is not None:
        edge.setStroke()
        path.setLineWidth_(1)
        path.stroke()


def text(value, rect, size=13, *, color=None, bold=False, align="left", mono=False):
    weight = .42 if bold else .04
    font = (A.NSFont.monospacedDigitSystemFontOfSize_weight_(size, weight) if mono else
            A.NSFont.systemFontOfSize_weight_(size, weight))
    style = A.NSMutableParagraphStyle.alloc().init()
    style.setAlignment_({"center": A.NSTextAlignmentCenter, "right": A.NSTextAlignmentRight,
                         "left": A.NSTextAlignmentLeft}[align])
    style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    attrs = {A.NSFontAttributeName: font, A.NSForegroundColorAttributeName: color or A.NSColor.labelColor(),
             A.NSParagraphStyleAttributeName: style}
    line = A.NSAttributedString.alloc().initWithString_attributes_(str(value), attrs)
    height = min(rect.size.height, line.size().height+1)
    line.drawInRect_(R(rect.origin.x, round(rect.origin.y + (rect.size.height-height)/2),
                       rect.size.width, height))


def symbol(name, rect, size, color):
    image = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
    if not image:
        return False
    config = A.NSImageSymbolConfiguration.configurationWithPointSize_weight_(size, .25)
    config = config.configurationByApplyingConfiguration_(
        A.NSImageSymbolConfiguration.configurationWithPaletteColors_([color]))
    image = image.imageWithSymbolConfiguration_(config)
    if not image:
        return False
    w, h = image.size()
    scale = min(1, rect.size.width/max(1, w), rect.size.height/max(1, h))
    w, h = w*scale, h*scale
    image.drawInRect_(R(round(A.NSMidX(rect)-w/2), round(A.NSMidY(rect)-h/2), w, h))
    return True


def button(cls, parent, owner, rect, key, title, *, action="performAction:", icon=None,
           tip=None, style="plain", accent=0x236AE8):
    b = cls.alloc().initWithFrame_(R(*rect))
    b.setTitle_("")
    b.setBordered_(False)
    b.setButtonType_(A.NSButtonTypeMomentaryChange)
    b.setFocusRingType_(A.NSFocusRingTypeNone)
    b.setTarget_(owner)
    b.setAction_(action)
    b.setIdentifier_(key)
    b.setAccessibilityLabel_(tip or title)
    b.setToolTip_(tip or title)
    b.caption, b.symbol, b.style, b.accent = title, icon, style, accent
    b.active = False
    parent.addSubview_(b)
    return b


def state(b, *, active=False, enabled=True, caption=None):
    if caption is not None and b.caption != caption:
        b.caption = caption
        b.setAccessibilityLabel_(caption)
        b.setNeedsDisplay_(True)
    if b.active != active:
        b.active = active
        b.setAccessibilityValue_("已选中" if active else "")
        b.setNeedsDisplay_(True)
    if bool(b.isEnabled()) != bool(enabled):
        b.setEnabled_(bool(enabled))
        b.setNeedsDisplay_(True)


def draw_button(b):
    w, h = b.bounds().size
    night = dark()
    on = b.active or b.style == "primary"
    fg = rgb(0xFFFFFF) if on else A.NSColor.labelColor()
    fill = rgb(b.accent) if on else rgb(0xFFFFFF if night else 0x1C2A4A, .095 if night else .052)
    if not b.isEnabled():
        fg = A.NSColor.disabledControlTextColor()
        fill = rgb(0x898F98, .09)
    elif b.isHighlighted():
        fill = fill.blendedColorWithFraction_ofColor_(.18, A.NSColor.labelColor())
    if b.style != "ghost" or on or b.isHighlighted():
        box(R(1, 1, w-2, h-2), min(10, h*.28), fill)
    if b.symbol:
        if b.style == "tile":
            symbol(b.symbol, R(4, h*.38, w-8, h*.56), 21, fg)
            text(b.caption, R(2, 6, w-4, 19), 11, color=fg, align="center")
        elif not symbol(b.symbol, R(6, 4, w-12, h-8), 16, fg):
            text(b.caption, R(1, 1, w-2, h-2), 10, color=fg, align="center")
    else:
        text(b.caption, R(4, 1, w-8, h-2), 12.5, bold=on, color=fg, align="center")


def alert(title, body, buttons=("好",)):
    panel = A.NSAlert.alloc().init()
    panel.setMessageText_(title)
    panel.setInformativeText_(body)
    for label in buttons:
        panel.addButtonWithTitle_(label)
    return int(panel.runModal())-1000


def panel_frame(screen, width, height, *, edge="center", padding=22):
    x, y, w, h = screen["visible"]
    px, py = x + (w-width)/2, y + (h-height)/2
    if edge == "bottom":
        py = y + padding
    elif edge == "top":
        py = y + h - height - padding
    return R(round(px), round(py), width, height)
