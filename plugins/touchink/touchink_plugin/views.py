"""TouchInk panels: separate interactive strip and click-through annotation layer."""
import AppKit as A
from . import _chrome as C
from . import _toolbar as T

KEYS = ("dock", *T.MARKS, "pass", "save", "close")


class MDPTouchInkButton(A.NSButton):
    def isFlipped(self):
        return False

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, dirty):
        T.draw_item(self)


class MDPTouchInkStrip(A.NSView):
    def drawRect_(self, dirty):
        C.box(A.NSInsetRect(self.bounds(), 1, 1), 16, C.rgb(0x242629 if C.dark() else 0xFAFBFD),
              A.NSColor.separatorColor())


class MDPTouchInkLayer(A.NSView):
    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        self.owner.input("begin", event)

    def mouseDragged_(self, event):
        self.owner.input("move", event)

    def tabletPoint_(self, event):
        if self.owner:
            self.owner.input("pressure",event)

    def mouseUp_(self, event):
        self.owner.input("end", event)

    def drawRect_(self, dirty):
        # Keep all the blank regions hittable only while actively marking.
        ctx = A.NSGraphicsContext.currentContext().CGContext()
        ctx_color = C.rgb(0x141B29, 0 if self.owner.passing else .012)
        ctx_color.setFill()
        A.NSRectFillUsingOperation(self.bounds(), A.NSCompositingOperationCopy)
        area = (0,0,*self.bounds().size)
        self.owner.renderer.draw(ctx,self.owner.board,area)
        self.owner.bar.selection.draw(ctx,self.owner.renderer,area)
        if self.owner.board.notice:
            x = (self.bounds().size.width-320)/2
            C.box(C.R(x, self.bounds().size.height/2-22, 320, 44), 12, C.rgb(0x262D3B,.91))
            C.text(self.owner.board.notice, C.R(x, self.bounds().size.height/2-22, 320, 44),
                   color=C.rgb(0xFFFFFF), align="center")


def panel(label, *, toolbar=False):
    flags = A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel
    window = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        C.R(0,0,780,73) if toolbar else C.R(0,0,900,600), flags, A.NSBackingStoreBuffered, False)
    window.setTitle_(label)
    window.setOpaque_(False)
    window.setBackgroundColor_(A.NSColor.clearColor())
    window.setReleasedWhenClosed_(False)
    window.setHasShadow_(toolbar)
    window.setHidesOnDeactivate_(False)
    window.setLevel_(A.NSFloatingWindowLevel + (3 if toolbar else 2))
    window.setCollectionBehavior_(A.NSWindowCollectionBehaviorMoveToActiveSpace |
                                  A.NSWindowCollectionBehaviorFullScreenAuxiliary)
    window.setIgnoresMouseEvents_(not toolbar)
    return window
