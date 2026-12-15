"""Shared native drawing and control layout for the two DP-in surface panels."""
import AppKit as A
import objc


R = A.NSMakeRect


def _color(value,alpha=1.):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        ((value>>16)&255)/255,((value>>8)&255)/255,(value&255)/255,alpha)


def _box(rect,radius,fill,stroke=None):
    shape = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect,radius,radius)
    fill.setFill()
    shape.fill()
    if stroke:
        stroke.setStroke()
        shape.setLineWidth_(1.)
        shape.stroke()
    return shape


def _text(label,rect,size=13,*,fg=None,bold=False,align="left"):
    style = A.NSMutableParagraphStyle.alloc().init()
    style.setAlignment_({"left":A.NSTextAlignmentLeft,"right":A.NSTextAlignmentRight,
                         "center":A.NSTextAlignmentCenter}[align])
    style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    attributes = {A.NSFontAttributeName:A.NSFont.systemFontOfSize_weight_(size,.43 if bold else .04),
                  A.NSForegroundColorAttributeName:fg or A.NSColor.labelColor(),
                  A.NSParagraphStyleAttributeName:style}
    line = A.NSAttributedString.alloc().initWithString_attributes_(label,attributes)
    height = min(rect.size.height,line.size().height+1)
    line.drawInRect_(R(rect.origin.x,round(A.NSMidY(rect)-height/2),rect.size.width,height))


class MDPSurfaceAction(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        w,h = self.bounds().size
        primary = str(self.identifier())=="apply"
        enabled = self.isEnabled()
        active = enabled and (primary or self.chosen)
        if active:
            color = _color(0x2868D7 if not self.isHighlighted() else 0x164690)
            text = _color(0xFFFFFF)
        elif not enabled and self.chosen:
            color = _color(0x508AEC,.21)
            text = A.NSColor.secondaryLabelColor()
        else:
            color = _color(0x8992A4,.20 if self.isHighlighted() else .10)
            text = A.NSColor.labelColor() if enabled else A.NSColor.disabledControlTextColor()
        _box(R(1,1,w-2,h-2),9,color)
        _text(str(self.title()),R(3,0,w-6,h),12.5,bold=active,fg=text,align="center")


    @objc.python_method
    def update_label(self,label,enabled,chosen=False):
        state = label,bool(enabled),chosen
        if getattr(self,"last_state",None)==state:
            return
        self.last_state = state
        if str(self.title())!=label:
            self.setTitle_(label)
            self.setAccessibilityLabel_(label)
        self.chosen = chosen
        self.setEnabled_(bool(enabled))
        self.setAccessibilityValue_("已选中" if chosen else "")
        self.setNeedsDisplay_(True)


def action(view,owner,frame,key,selector):
    b = MDPSurfaceAction.alloc().initWithFrame_(frame)
    b.setIdentifier_(key)
    b.setButtonType_(A.NSButtonTypeMomentaryChange)
    b.setBordered_(False)
    b.setTarget_(owner)
    b.setAction_(selector)
    b.chosen = False
    view.addSubview_(b)
    return b
