"""Presenter-only page magnification in normalized, bottom-left page coordinates.

The full page remains the input coordinate system. Only its framing changes.
The audience, held frame, files and print/export paths never share this state.
"""
import math


LEVELS = (1,2,3,4)
CENTER = (.5,.5)


def intersect(area,size):
    """Visible part of an enlarged page, in presenter canvas points."""
    x,y,w,h = area
    u,v = max(0.,x),max(0.,y)
    return u,v,max(0.,min(size[0],x+w)-u),max(0.,min(size[1],y+h)-v)


def clamp(pt,rect):
    x,y,w,h = rect
    return max(x,min(x+w,pt[0])),max(y,min(y+h,pt[1]))


def projection(base,size,level,center):
    """Keep smaller axes centered and larger axes inside the page."""
    if type(level) is not int or level not in LEVELS:
        raise ValueError("精写倍率超出范围。")
    if level==1:
        return base
    w,h = base[2]*level,base[3]*level
    def offset(view,extent,f):
        if extent<=view:
            return (view-extent)/2
        return max(view-extent,min(0.,view/2-extent*f))
    return offset(size[0],w,center[0]),offset(size[1],h,center[1]),w,h


def locator(area,size,map_area):
    """Project just the visible part of the page onto its overview tile."""
    x,y,w,h = area
    sx,sy,sw,sh = map_area
    u,v,cw,ch = intersect(area,size)
    return sx+(u-x)*sw/w,sy+(v-y)*sh/h,cw*sw/w,ch*sh/h


def carry(origin,target,area,before,after,extent):
    """Keep the same paper point under the pair when a private pane also resizes."""
    return tuple(max(0.,min(1.,(origin[i]-area[i])/area[i+2] +
                    (.5-target[i]/before[i])*after[i]/extent[i])) for i in (0,1))


class Focus:
    def __init__(self):
        self.source = None
        self.reset()

    def reset(self):
        self.level = 1
        self.center = CENTER
        self.tracking = False

    @property
    def active(self):
        return self.level>1

    def sync(self,deck):
        # Inserting/removing or moving a sheet can change the visible page
        # without using the ordinary go-to-page action.
        current = (deck.board,deck.index,deck.sizes[deck.index])
        if current!=self.source:
            self.source = current
            self.reset()

    def change(self,key):
        self.tracking = False
        if key=="focus":
            if self.active:
                self.reset()
            else:
                self.level = 2
        elif self.active and key=="larger":
            self.level = min(LEVELS[-1],self.level+1)
        elif self.active and key=="smaller":
            self.level -= 1
            if not self.active:
                self.reset()

    def move(self,kind,point,area):
        if not self.active:
            return False
        if kind=="begin":
            self.tracking = False
        if not all(math.isfinite(v) for v in (*point,*area)) or min(area[2:])<=0:
            if kind=="end":
                self.tracking = False
            return False
        x,y,w,h = area
        u,v = clamp(point,area)
        if kind=="begin":
            self.tracking = (u,v)==tuple(point)
        if not self.tracking:
            return False
        self.center = ((u-x)/w,(v-y)/h)
        if kind=="end":
            self.tracking = False
        return True
