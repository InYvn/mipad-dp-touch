"""Short-lived vector ink bound to one held view. No access to its pixels."""
import time

from . import _ink as I
from . import _paint as Paint
from . import camera as G


TOOLS = (("pen","画笔","pencil.tip"),("marker","荧光笔","highlighter"),
         ("arrow","箭头","arrow.up.right"),("box","方框","rectangle"),
         ("ellipse","画圈","circle"),("erase","橡皮","eraser"),
         ("color","笔色","paintpalette"),("weight","粗细","lineweight"),
         ("undo","撤回","arrow.uturn.backward"),("redo","重做","arrow.uturn.forward"),
         ("clear","清空","trash"),("done","完成","checkmark"))
TITLES = {key:title for key,title,_ in TOOLS}


def visible(camera):
    """Intersection of the image and the viewport in top-left pane coordinates."""
    x,y,w,h = camera.frame
    a,b = camera.box
    left,top = max(0.,x),max(0.,y)
    return left,top,min(a,x+w)-left,min(b,y+h)-top


class Sheet:
    """A and a single picture both use pane zero. The B view stays independent."""
    def __init__(self,framing,editing=False):
        self.source = framing
        self.camera = framing.cameras[0]
        self.pane = framing.panes[0]
        self.bounds = visible(self.camera)
        self.pen = I.Pen()
        self.board = I.Board()
        self.renderer = Paint.Renderer()
        self.editing = editing
        self.tracking = None

    def matches(self,framing):
        return (self.source is framing and self.pane==framing.panes[0]
                and self.camera is framing.cameras[0] and (not framing.axis or framing.held))

    def projection(self,rect):
        x,y,w,h = rect
        a,b = self.camera.box
        u,v,r,s = self.bounds
        return x+u*w/a,y+(b-v-s)*h/b,r*w/a,s*h/b

    def point(self,p,clamp=False):
        if not G._numbers(p,2):
            return None
        x,y,w,h = self.bounds
        u,v = p[0]-self.pane[0]-x,y+h-p[1]+self.pane[1]
        if not clamp and not (0<=u<=w and 0<=v<=h):
            return None
        return G.clamp(u,0,w),G.clamp(v,0,h)

    def abort(self):
        self.tracking = None
        self.board.cancel()

    def discard(self):
        self.abort()
        self.board.strokes = ()
        self.board.past.clear()
        self.board.future.clear()
        self.board.notice = ""
        self.renderer = self.source = None
        self.editing = False

    def tool(self,key):
        if not self.editing or key not in TITLES:
            return
        self.abort()
        self.board.notice = ""
        pen = self.pen
        if key in ("clear","undo","redo"):
            self.board.edit(key)
        elif key=="color" and pen.tool!="erase":
            pen.colors[pen.tool] = (pen.color+1)%len(I.COLORS)
        elif key=="weight":
            pen.weights[pen.tool] = (pen.weight+1)%len(I.WIDTHS)
        elif key=="done":
            self.editing = False
        else:
            pen.select(key)

    def stroke(self,surface,phase,point,pressure):
        if not self.editing or self.source is None:
            return False
        if phase=="down":
            self.abort()
            here = self.point(point)
            if here is None:
                return False
            self.tracking = surface
            self.board.begin(self.pen,self.bounds[2:],here,pressure,time.monotonic())
            if self.board.notice:
                self.board.notice = "批注已满，请先清空。"
            return True
        if self.tracking is not surface or surface is None:
            return False
        if phase=="pressure":
            self.board.stationary(pressure)
            return True
        here = self.point(point,True)
        if here is None:
            self.abort()
            return True
        if phase=="move":
            self.board.move(here,pressure,time.monotonic())
        if phase=="up":
            if self.pen.tool in I.SHAPES or self.pen.tool=="erase":
                self.board.move(here,None,time.monotonic())
            self.board.end()
            self.tracking = None
        return True
