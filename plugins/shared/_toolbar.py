"""Touch-sized AppKit tools used by both independent pen plugins."""
from pathlib import Path
import AppKit as A
from . import _chrome as C
from . import _ink as I
from . import _draft as Draft
from . import _paint as Paint
from . import _selection as Edit


ACTIONS = {
    "pen": ("画笔", "pencil.tip"), "marker": ("荧光笔", "highlighter"),
    "arrow": ("箭头", "arrow.up.right"), "box": ("方框", "rectangle"),
    "line": ("直线", "line.diagonal"), "ellipse": ("椭圆", "oval"),
    "erase": ("橡皮", "eraser"), "laser": ("激光笔", "laser.burst"),
    "spot": ("聚光灯", "circle.inset.filled"), "style": ("笔色", "paintpalette"),
    "weight": ("粗细", "lineweight"), "undo": ("撤回", "arrow.uturn.backward"),
    "redo": ("重做", "arrow.uturn.forward"), "clear": ("清屏", "trash"),
    "pass": ("穿透", "cursorarrow.rays"), "save": ("导出", "square.and.arrow.up"),
    "draft": ("笔迹", "folder"),
    "select": ("框选","rectangle.dashed"),
    "selAll": ("全选","checkmark.square"), "selNone": ("重选","square"),
    "selCopy": ("复制","doc.on.doc"), "selDelete": ("删除","trash"),
    "selText": ("取字","text.viewfinder"),
    "selShrink": ("缩小","minus.magnifyingglass"), "selGrow": ("放大","plus.magnifyingglass"),
    "dock": ("上移", "chevron.up"), "close": ("收起", "xmark"),
}
MARKS = ("pen", "marker", "shape", "erase", "laser", "spot", "select", "style", "weight",
         "undo", "redo", "clear", "draft")
EDIT = ("select","selAll","selNone","selCopy","selText","selShrink","selGrow","selDelete","undo","redo")
ACCENT = 0xCE4736


def draft_file(surface, boards, *, save_only=False, protect=None):
    """Return the saved or imported boards after the entire operation succeeds."""
    pdf = surface[0] == "pdf"
    message = ("只保存各页笔迹和原稿校验值，不含 PDF 正文。下次请先打开同一份原稿。" if pdf
               else "只保存笔迹和画面比例，不含截图。下次请先对齐底图。")
    choice = 0 if save_only else 1
    if not save_only and any(b.strokes for b in boards):
        choice = C.alert("可编辑的笔迹",message,("保存笔迹…","打开笔迹…","取消"))
    if choice == 0:
        path = Paint.save_location(("演示笔迹." if pdf else "屏幕笔迹.")+Draft.EXT,
                                   Draft.EXT,message)
        if not path:
            return None
        target = Path(path)
        if target.suffix.lower()!="."+Draft.EXT or target.is_symlink():
            raise ValueError("请使用新的 .mdpink 文件名。")
        if protect:
            protect(target)
        Paint.write_file(path,Draft.encode(surface,boards))
        return boards
    if choice != 1:
        return None
    panel = A.NSOpenPanel.openPanel()
    panel.setMessage_(message)
    panel.setAllowedFileTypes_([Draft.EXT])
    panel.setAllowsMultipleSelection_(False)
    panel.setCanChooseDirectories_(False)
    if (panel.runModal()!=A.NSModalResponseOK or not panel.URL()
            or not panel.URL().isFileURL()):
        return None
    incoming = Draft.load(str(panel.URL().path()),surface)
    if any(b.strokes or b.past or b.future for b in boards):
        count = sum(len(b.strokes) for b in incoming)
        if C.alert("替换当前批注？",f"将打开 {count} 笔批注。当前的批注和撤回记录会被替换。",
                   ("取消","替换")) != 1:
            return None
    return incoming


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
        self.selection = Edit.Selection()
        self.frames = {}
        self.editing = False
        self.choices = []
        for key in (*keys,*(key for key in EDIT if key not in keys)):
            label, icon = ACTIONS["arrow" if key=="shape" else key]
            b = C.button(cls, parent, owner, (0,0,48,58), key, label, icon=icon, style="tile", accent=accent)
            b.sample = 0
            b.setHidden_(key not in keys)
            self.buttons[key] = b
        self.buttons["shape"].setToolTip_("选择箭头、直线、方框或椭圆")
        self.buttons["erase"].setToolTip_("划过笔迹以整笔擦除")
        self.buttons["laser"].setToolTip_("按住并移动，松开后自动消失")
        self.buttons["spot"].setToolTip_("按住聚焦，松开后恢复画面")
        self.buttons["draft"].setToolTip_("保存或打开可继续编辑的笔迹文件")
        self.buttons["select"].setToolTip_("轻点选择一笔，也可拖框选择后移动、缩放或复制")
        self.buttons["selCopy"].setToolTip_("复制选中的透明笔迹，可在这台 Mac 的其他应用里粘贴")
        self.buttons["selText"].setToolTip_("在本机识别选中的画笔字迹，可校对和复制文字。放映或镜像时停用。")
        self.buttons["selDelete"].setToolTip_("删除所选笔迹，可撤回")

    def place(self, frames, dx=0, dy=0):
        self.frames = {k:(x+dx,y+dy,w,h) for k,(x,y,w,h) in frames.items()}
        self._layout()

    def _layout(self):
        self.editing = self.selection.active
        frames = self.frames
        if not frames:
            return
        if self.editing:
            # Reuse the same shelf and row count. The toolbar never moves
            # under a finger when entering selection on a narrow display.
            keys = (("dock",*EDIT,"pass","save","close") if "dock" in self.keys else EDIT)
            heights = sorted({r[1] for r in frames.values()},reverse=True)
            width,h = frames["select"][2:]
            center = (min(r[0] for r in frames.values())+max(r[0]+r[2] for r in frames.values()))/2
            per_row = (len(keys)+len(heights)-1)//len(heights)
            frames = {}
            for i,key in enumerate(keys):
                row,col = divmod(i,per_row)
                count = min(per_row,len(keys)-row*per_row)
                frames[key] = center+(col-count/2)*width,heights[row],width,h
        for key,b in self.buttons.items():
            b.setHidden_(key not in frames)
            if key in frames:
                b.setFrame_(C.R(*frames[key]))

    def update(self, board, *, passing=False, top=False):
        self.selection.sync(board)
        if self.editing!=self.selection.active:
            self._layout()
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
            elif key == "select":
                active = self.editing
                enabled = active or bool(board.strokes)
                if active:
                    caption,symbol = "完成","checkmark"
                b.setToolTip_("结束框选" if active else "点选或框选笔迹，可整体移动、缩放和复制")
            elif key=="selText":
                enabled = self.editing and any(m.tool=="pen" for m in self.selection.marks)
            elif key in ("selNone","selCopy","selDelete","selShrink","selGrow"):
                enabled = bool(self.selection.marks)
            elif key=="selAll":
                enabled = bool(board.strokes)
            elif key=="save" and self.editing:
                enabled = bool(self.selection.marks)
                caption = "存选区"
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

    def perform(self, sender, board, size=None):
        key = str(sender.identifier())
        if key=="select" or key.startswith("sel"):
            self.selection.action(key,board,size)
        elif key in I.TOOLS:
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
