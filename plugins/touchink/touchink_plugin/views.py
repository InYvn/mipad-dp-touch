"""TouchInk panels: separate interactive strip and click-through annotation layer."""
import AppKit as A
from . import _chrome as C
from . import _paint as Paint
from . import _toolbar as T
from . import pages as B

TOOLS = ("dock", *T.MARKS, "pass", "save", "close")
KEYS = ("dock", "pages", *T.MARKS, "pass", "save", "close")


def page_layout(space,count,anchor):
    """Keep the shelf on the toolbar's edge, including on a narrow tablet."""
    w = min(868,int(space))
    if w<358:
        raise ValueError("画面太窄，无法显示批注页。")
    compact = w<645
    h = 192 if compact else 153
    widths = (65,80,50,77,40) if compact else (77,88,56,90,45)
    right = w-12
    frames = {}
    labels = ("new","copy","delete","back","hide")
    for key,width in reversed(tuple(zip(labels,widths))):
        right -= width
        frames[key] = right,103,width,38
        right -= 5
    title = (16,h-46,w-32 if compact else right-27,38)
    capacity = min(6,max(2,(w-106)//110))
    start = min(count-1,max(0,anchor))//capacity*capacity
    shown = min(capacity,count-start)
    if count>capacity:
        frames["earlier"] = 10,26,38,56
        frames["later"] = w-48,26,38,56
    cell = min(142,(w-106)/shown)
    for k in range(shown):
        frames[str(k)] = round(w/2+(k-shown/2)*cell)+3,11,int(cell)-6,84
    return (w,h),frames,title,start,capacity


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
        title = getattr(self,"shelf_title",None)
        if title:
            rect,label = title
            x,y,w,h = rect
            C.text(label,C.R(x,y+17,w,22),13,bold=True)
            C.text("已隐藏笔迹，可操作下方应用",C.R(x,y-1,w,20),11.5,
                   color=A.NSColor.secondaryLabelColor())


class MDPTouchInkPage(MDPTouchInkButton):
    def drawRect_(self,dirty):
        if not getattr(self,"preview",None):
            return
        board,size,index,renderer = self.preview
        w,h = self.bounds().size
        accent = C.rgb(0xFF715E if C.dark() else T.ACCENT)
        active = self.active or self.isHighlighted()
        edge = accent if active else A.NSColor.separatorColor()
        C.box(A.NSInsetRect(self.bounds(),1,1),10,C.rgb(0x8B93AB,.12),edge)
        scale = min((w-14)/size[0],(h-30)/size[1])
        u,v = size[0]*scale,size[1]*scale
        area = ((w-u)/2,23+(h-24-v)/2,u,v)
        C.box(C.R(*area),3,C.rgb(0xCBD2DF))
        if board.strokes:
            renderer.draw(A.NSGraphicsContext.currentContext().CGContext(),board,area)
        else:
            C.symbol("rectangle.dashed",C.R(*area),18,C.rgb(0x70809D))
        label = f"第 {index+1} 页"+("  ·  空白" if not board.strokes else "")
        C.text(label,C.R(2,2,w-4,21),11,bold=active,color=accent if active else None,align="center")


def shelf(strip,owner):
    items = [("earlier","前一组","chevron.left"),("later","后一组","chevron.right"),
             ("new","＋ 新页",None),("copy","复制本页",None),("delete","删除",None),
             ("back","回到本页",None),("hide","收起","xmark")]
    items.extend((str(i),"批注页",None) for i in range(6))
    buttons = {}
    for key,label,icon in items:
        cls = MDPTouchInkPage if key.isdigit() else MDPTouchInkButton
        b = C.button(cls,strip,owner,(0,0,48,38),key,label,icon=icon,action="pageAction:",
                     style="primary" if key=="new" else "plain",accent=T.ACCENT)
        b.setHidden_(True)
        buttons[key] = b
    buttons["new"].setToolTip_(f"在本页之后插入空白批注页，最多 {B.LIMIT} 页")
    buttons["copy"].setToolTip_("复制本页笔迹到新页，两页独立修改")
    buttons["delete"].setToolTip_("删除当前的批注页及其撤回记录")
    return buttons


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
        if not self.owner or self.owner.browsing:
            A.NSColor.clearColor().setFill()
            A.NSRectFillUsingOperation(self.bounds(),A.NSCompositingOperationCopy)
            return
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
