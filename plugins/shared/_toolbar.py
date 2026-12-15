"""Touch-sized AppKit tools used by both independent pen plugins."""
import AppKit as A
from . import _chrome as C
from . import _ink as I


ACTIONS = {
    "pen": ("画笔", "pencil.tip"), "marker": ("荧光笔", "highlighter"),
    "arrow": ("箭头", "arrow.up.right"), "box": ("方框", "rectangle"),
    "line": ("直线", "line.diagonal"), "ellipse": ("椭圆", "oval"),
    "erase": ("橡皮", "eraser"), "laser": ("激光笔", "laser.burst"),
    "spot": ("聚光灯", "circle.inset.filled"), "style": ("笔色", "paintpalette"),
    "weight": ("粗细", "lineweight"), "undo": ("撤回", "arrow.uturn.backward"),
    "redo": ("重做", "arrow.uturn.forward"), "clear": ("清屏", "trash"),
    "pass": ("穿透", "cursorarrow.rays"), "save": ("导出", "square.and.arrow.up"),
    "dock": ("上移", "chevron.up"), "close": ("收起", "xmark"),
}
MARKS = ("pen", "marker", "shape", "erase", "laser", "spot", "style", "weight",
         "undo", "redo", "clear")
ACCENT = 0xCE4736


def grid(keys, space, max_cell=51):
    columns = len(keys)
    if space < columns*42+16:
        columns = (columns+1)//2
    cell = min(max_cell, int((space-16)/columns))
    if cell < 38:
        raise ValueError("窗口太窄，无法显示工具栏。")
    rows = (len(keys)+columns-1)//columns
    width, height = columns*cell+16, rows*59+14
    frames = {}
    for i,key in enumerate(keys):
        row, col = divmod(i, columns)
        count = min(columns, len(keys)-columns*row)
        frames[key] = ((width-cell*count)/2+col*cell, height-7-(row+1)*59, cell, 58)
    return (width,height), frames


def draw_item(button):
    if str(button.identifier()) not in ("style", "weight"):
        C.draw_button(button)
        return
    w,h = button.bounds().size
    fg = A.NSColor.labelColor() if button.isEnabled() else A.NSColor.disabledControlTextColor()
    center = round(w/2)
    y = round(h*.65)
    if button.isHighlighted():
        C.box(C.R(1,1,w-2,h-2), 10, C.rgb(0x888E97,.16))
    if str(button.identifier()) == "style":
        C.box(C.R(center-10,y-10,20,20), 10, C.rgb(button.sample),
              A.NSColor.separatorColor())
    else:
        r = max(1, round(button.sample*.55))
        C.box(C.R(center-11,y-r,22,2*r), r, fg)
    C.text(button.caption, C.R(2,6,w-4,19),11,color=fg,align="center")


class Toolbar:
    def __init__(self, cls, parent, owner, keys, *, accent=ACCENT):
        self.owner = owner
        self.pen = I.Pen()
        self.shape = "arrow"
        self.buttons = {}
        self.keys = keys
        self.choices = []
        for key in keys:
            label, icon = ACTIONS["arrow" if key=="shape" else key]
            b = C.button(cls, parent, owner, (0,0,48,58), key, label, icon=icon, style="tile", accent=accent)
            b.sample = 0
            self.buttons[key] = b
        self.buttons["shape"].setToolTip_("选择箭头、直线、方框或椭圆")
        self.buttons["erase"].setToolTip_("划过笔迹以整笔擦除")
        self.buttons["laser"].setToolTip_("按住并移动，松开后自动消失")
        self.buttons["spot"].setToolTip_("按住聚焦，松开后恢复画面")

    def place(self, frames, dx=0, dy=0):
        for key, (x,y,w,h) in frames.items():
            self.buttons[key].setFrame_(C.R(x+dx,y+dy,w,h))

    def update(self, board, *, passing=False, top=False):
        for key,b in self.buttons.items():
            enabled = True
            active = False
            caption, symbol = ACTIONS[self.shape if key == "shape" else key]
            if key == "pass":
                active = passing
                if passing:
                    caption, symbol = "继续", "pencil.tip"
                b.setToolTip_("继续在屏幕上批注" if passing else "让点按穿过批注，操作下方应用")
            elif key == "dock" and top:
                caption, symbol = "下移", "chevron.down"
            elif key == "style":
                b.sample = I.COLORS[self.pen.color][0]
                enabled = self.pen.tool not in ("erase", "spot")
                b.setToolTip_("笔色 · "+I.COLORS[self.pen.color][1])
            elif key == "weight":
                b.sample = I.WIDTHS[self.pen.weight][0]
                enabled = self.pen.tool not in ("laser", "spot")
                b.setToolTip_("粗细 · "+I.WIDTHS[self.pen.weight][1])
            elif key in ("undo", "redo", "clear", "save"):
                enabled = bool(board.past if key=="undo" else board.future if key=="redo" else board.strokes)
            elif key in I.TOOLS or key == "shape":
                active = not passing and self.pen.tool == (self.shape if key == "shape" else key)
            b.symbol = symbol
            C.state(b, active=active, enabled=enabled, caption=caption)
            b.setNeedsDisplay_(True)

    def perform(self, sender, board):
        key = str(sender.identifier())
        if key in I.TOOLS:
            self.pen.select(key)
        elif key in ("undo","redo","clear"):
            board.edit(key)
        elif key in ("shape", "style", "weight"):
            self._menu(key, sender)
        else:
            return False
        return True

    def _menu(self, key, sender):
        menu = A.NSMenu.alloc().initWithTitle_("")
        if key == "shape":
            labels = [ACTIONS[k][0] for k in I.SHAPES]
            selected = I.SHAPES.index(self.shape)
        elif key == "style":
            labels = [n for _,n in I.COLORS]
            selected = self.pen.color
        else:
            labels = [n for _,n in I.WIDTHS]
            selected = self.pen.weight
        self.choices = [(key,i) for i in range(len(labels))]
        for i,title in enumerate(labels):
            item = menu.addItemWithTitle_action_keyEquivalent_(title, "pickTool:", "")
            item.setTarget_(self.owner)
            item.setTag_(i)
            item.setState_(int(i==selected))
            if key == "style":
                chip = A.NSImage.alloc().initWithSize_(A.NSMakeSize(18,18))
                chip.lockFocus()
                try:
                    C.box(C.R(2,2,14,14),7,C.rgb(I.COLORS[i][0]),A.NSColor.separatorColor())
                finally:
                    chip.unlockFocus()
                item.setImage_(chip)
        try:
            menu.popUpMenuPositioningItem_atLocation_inView_(None, C.P(0,0), sender)
        finally:
            self.choices = []

    def pick(self, index):
        if index < 0 or index >= len(self.choices):
            return
        key,i = self.choices[index]
        if key == "shape":
            self.shape = I.SHAPES[i]
            self.pen.select(self.shape)
        elif key == "style":
            self.pen.colors[self.pen.tool] = i
        elif key == "weight":
            self.pen.weights[self.pen.tool] = i
