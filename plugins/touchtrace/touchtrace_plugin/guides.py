"""Construction lines in the root artwork. Origin at the lower left.

The light table can move the reference image under the guides. A digitizer
navigation crop and rotation apply to the two layers together.
"""
from dataclasses import dataclass,replace
from functools import lru_cache
import math


OFF,ONE,TWO,ISO,SQUARE = range(5)
NAMES = ("关闭","一点透视","两点透视","等距轴测","方格")
SPACING = (4,8,12,16)
LEFT,RIGHT,AXIS,MAIN,HORIZON = range(5)


def clamp(x,lo=0.,hi=1.):
    return min(hi,max(lo,x))


def intersection(first,second):
    """Lines may meet outside the sheet. Reject short or nearly parallel drags."""
    (x,y),(u,v) = first
    (a,b),(s,t) = second
    values = (x,y,u,v,a,b,s,t)
    if not all(type(q) in (int,float) and 0<=q<=1 for q in values):
        raise ValueError("取线位置无效。")
    dx,dy = u-x,v-y
    ex,ey = s-a,t-b
    l,r = math.hypot(dx,dy),math.hypot(ex,ey)
    if min(l,r)<.055:
        raise ValueError("边线太短，请沿清晰的长边重新取线。")
    determinant = dx*ey-dy*ex
    if abs(determinant)<.028*l*r:
        raise ValueError("两条边接近平行，请换一对方向差别更大的边。")
    scale = ((a-x)*ey-(b-y)*ex)/determinant
    return x+scale*dx,y+scale*dy


def clip(p,direction,size):
    low,high = -math.inf,math.inf
    for x,d,limit in zip(p,direction,size):
        if abs(d)<1e-10:
            if x<0 or x>limit:
                return None
            continue
        a,b = -x/d,(limit-x)/d
        low,high = max(low,min(a,b)),min(high,max(a,b))
    if low>=high or not math.isfinite(low+high):
        return None
    return tuple(tuple(clamp(v+d*t,0,limit) for v,d,limit in zip(p,direction,size))
                 for t in (low,high))


@dataclass(frozen=True)
class Guide:
    mode: int = OFF
    density: int = 8
    center: float = .5
    left: float = -.32
    right: float = 1.32
    height: float = .61
    pin: tuple = (.5,.28)
    alone: bool = False

    def change(self,mode):
        return replace(self,mode=mode,alone=self.alone if mode else False)

    def drag(self,handle,point):
        x,y = point
        if not all(type(v) in (int,float) and math.isfinite(v) for v in point):
            return self
        if handle=="pin":
            return replace(self,pin=(clamp(x),clamp(y)))
        if handle=="height":
            return replace(self,height=clamp(y))
        if handle=="center":
            return replace(self,center=clamp(x),height=clamp(y))
        if handle=="left":
            return replace(self,left=clamp(x,-2.,.45),height=clamp(y))
        if handle=="right":
            return replace(self,right=clamp(x,.55,3.),height=clamp(y))
        return self

    def estimate(self,segments):
        x,y = intersection(*segments)
        if not 0<=y<=1:
            raise ValueError("交点超出画布高度。请沿同一组边重新取线。")
        if self.mode==ONE:
            if not 0<=x<=1:
                raise ValueError("消点在画布外，可切到两点透视再取线。")
            return self.drag("center",(x,y))
        if self.mode==TWO and (-2<=x<=.45 or .55<=x<=3):
            return self.drag("left" if x<.5 else "right",(x,y))
        raise ValueError("请取左侧或右侧消点，最多可伸出两倍画宽。")

    def spacing(self,size):
        # Bound off-canvas lines even on very narrow images.
        return max(min(size)/self.density,max(size)/72)

    def handles(self):
        if self.mode==OFF:
            return {}
        result = {"pin":self.pin}
        if self.mode==ONE:
            result.update(center=(self.center,self.height))
        if self.mode==TWO:
            result.update(left=(self.left,self.height),right=(self.right,self.height),
                          height=(.5,self.height))
        return result


def _offsets(y,low,high,delta):
    return range(math.ceil((low-y)/delta),math.floor((high-y)/delta)+1)


@lru_cache(maxsize=24)
def lines(s,size):
    """Return clipped segments grouped by direction and emphasis, in artwork points."""
    if s.mode==OFF:
        return ()
    w,h = size
    step = s.spacing(size)
    x,y = s.pin[0]*w,s.pin[1]*h
    horizon = s.height*h
    segments = []
    def line(p,d,style):
        ends = clip(p,d,size)
        if ends:
            segments.append((style,*ends))
    def through(p,q,style):
        line(p,(q[0]-p[0],q[1]-p[1]),style)

    if s.mode in (ISO,SQUARE):
        dx = step*math.sqrt(3)/2 if s.mode==ISO else step
        for i in _offsets(x,0,w,dx):
            line((x+i*dx,y),(0,1),AXIS if i else MAIN)
        for slope,style in (((0,LEFT),) if s.mode==SQUARE else
                            ((1/math.sqrt(3),LEFT),(-1/math.sqrt(3),RIGHT))):
            lower,upper = sorted((-slope*x,slope*(w-x)))
            for i in _offsets(y,-upper,h-lower,step):
                line((x,y+i*step),(1,slope),style if i else MAIN)
    elif s.mode==ONE:
        point = s.center*w,horizon
        # A regular fan through the vanishing point, plus the user's reference ray.
        count = s.density*2
        for i in range(1,count):
            angle = math.pi*i/count
            line(point,(math.cos(angle),math.sin(angle)),LEFT)
        line((x,y),(1,0),AXIS)
        line((x,y),(0,1),AXIS)
        through(point,(x,y),MAIN)
    elif s.mode==TWO:
        for side,tone in ((s.left,LEFT),(s.right,RIGHT)):
            point = side*w,horizon
            spine = x if abs(x-point[0])>.12*w else .5*w
            for i in _offsets(0,-h,h,step):
                if i and abs(y+i*step-horizon)>step*.08:
                    through(point,(spine,y+i*step),tone)
            through(point,(x,y),MAIN)
        line((x,y),(0,1),AXIS)
    if s.mode in (ONE,TWO):
        line((0,horizon),(1,0),HORIZON)
    return tuple(segments)


class Draft:
    """Edits stay private to the control view until they are applied."""
    def __init__(self,current):
        self.start = current
        self.now = current if current.mode else current.change(TWO)
        self.stack,self.redo = [],[]
        self.drag = self.sample = None
        self.selected = "pin"
        self.overview = False
        self.note = ""

    def cancel_drag(self):
        if self.drag:
            self.now = self.drag[0]
            self.drag = None
        self.sample = None
        self.note = ""

    def accept(self,guide):
        self.cancel_drag()
        if self.now!=guide:
            self.stack.append(self.now)
            del self.stack[:-36]
            self.redo.clear()
            self.now = guide

    def undo(self,reapply=False):
        self.cancel_drag()
        before,after = (self.redo,self.stack) if reapply else (self.stack,self.redo)
        if before:
            after.append(self.now)
            self.now = before.pop()

    def trace(self,segment):
        if self.sample is None:
            return
        if math.dist(*segment)<.055:
            self.note = "边线太短，请沿长边重画这一条。"
        elif not self.sample:
            self.sample.append(segment)
            self.note = ""
        else:
            try:
                self.accept(self.now.estimate((self.sample[0],segment)))
                self.note = "已按两条边的交点调整消点和水平线。"
            except ValueError as e:
                self.sample = []
                self.note = str(e)
