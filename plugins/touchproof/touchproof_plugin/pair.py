"""Shared registration, paired page sequence and camera for both displays.

All virtual coordinates have origin at the bottom left (AppKit/Quartz). The
camera always displays the same fraction of the page even if screen aspects
are dramatically different. Document B fits inside A without stretching.
"""
from dataclasses import dataclass, replace
import math


PAIR,WIPE,DIFF = "pair","wipe","diff"
MODES = PAIR,WIPE,DIFF
LEVELS = (1.,1.5,2.,3.,4.,6.,8.)


def clamp(v,lo=0.,hi=1.):
    return max(lo,min(v,hi))


def fit(size,box):
    w,h = size
    a,b,x,y = box
    scale = min(x/w,y/h)
    return a+(x-w*scale)/2,b+(y-h*scale)/2,w*scale,h*scale


def contains(box,p):
    x,y,w,h = box
    return x<=p[0]<=x+w and y<=p[1]<=y+h


def mismatch(first,second):
    a,b = first
    x,y = second
    return abs((a*y)/(b*x)-1)>.005


def local(box,p):
    x,y,w,h = box
    return clamp((p[0]-x)/w),clamp((p[1]-y)/h)


def screen(box,p):
    x,y,w,h = box
    return x+w*p[0],y+h*p[1]


def subrect(box,area):
    x,y = screen(box,area)
    return (x,y,box[2]*area[2],box[3]*area[3])


def panes(box,aspect):
    """Pick the more legible split. Preserve the same A/B reading order."""
    x,y,w,h = box
    a,b = (w-14)/2,(h-14)/2
    if min(a/aspect,h)>=min(w/aspect,b):
        return (x,y,a,h),(x+a+14,y,a,h)
    return (x,y+b+14,w,b),(x,y,w,b)


def targets(layout):
    """Only the recognized tablet and a distinct primary are destinations."""
    if not layout or layout.get("mirrored") is not False or layout.get("pen_area"):
        return None
    try:
        primary,tablet = layout["primary"],layout["tablet"]
        if (primary==tablet or layout["drawing"]!=tablet or min(primary,tablet)<=0
                or any(type(v) is not int for v in (primary,tablet))):
            return None
        displays = []
        for k in (primary,tablet):
            d, = [s for s in layout["screens"] if s["id"]==k]
            x,y,w,h = d["visible"]
            a,b,u,v = d["frame"]
            if (w<670 or h<450 or x<a or y<b or x+w>a+u or y+h>b+v
                    or d["rotation"] not in (0,90,180,270)
                    or any(type(t) not in (float,int) or not math.isfinite(t)
                           for t in (x,y,w,h,a,b,u,v))):
                return None
            displays.append(d)
        r,s = [item["frame"] for item in displays]
        overlap = all(max(r[k],s[k]) < min(r[k]+r[k+2],s[k]+s[k+2]) for k in (0,1))
        return None if overlap or displays[1]["builtin"] is not False else tuple(displays)
    except (KeyError,ValueError,TypeError):
        return None


@dataclass(frozen=True)
class Sequence:
    """Alignment maps an A page to a B page. Keep any unpaired ends visible."""
    counts: tuple
    cursor: int = 0
    shift: int = 0
    rows: tuple = ()

    @property
    def interval(self):
        if self.rows:
            return 0,len(self.rows)-1
        a,b = self.counts
        return min(0,-self.shift),max(a,b-self.shift)-1

    @property
    def pages(self):
        if self.rows:
            return self.rows[self.cursor]
        return tuple(k if 0<=k<n else None for k,n in
                     zip((self.cursor,self.cursor+self.shift),self.counts))

    @property
    def complete(self):
        return None not in self.pages

    def page_label(self,side):
        p = self.pages[side]
        n = self.counts[side]
        return "未选择" if not n else f"{p+1} / {n}" if p is not None else "无对应页"

    def advance(self,amount):
        if not any(self.counts):
            return self
        return replace(self,cursor=clamp(self.cursor+amount,*self.interval))

    def paired(self,a,b):
        if any(type(i) is not int or not 0<=i<n for i,n in zip((a,b),self.counts)):
            raise ValueError("请选择两份文件中实际存在的页码。")
        return Sequence(self.counts,a,b-a)

    def mapped(self,rows,index=None):
        """One continuous pass over both files. Never drop, repeat or reorder a page."""
        if (not isinstance(rows,tuple) or not 1<=len(rows)<sum(self.counts)
                or any(not isinstance(r,tuple) or len(r)!=2 or r==(None,None)
                       or any(i is not None and type(i)!=int for i in r) for r in rows)):
            raise ValueError("请至少配成一组，保留两版的所有页面。")
        for side,n in enumerate(self.counts):
            if tuple(r[side] for r in rows if r[side] is not None)!=tuple(range(n)):
                raise ValueError("配页必须保持完整的原有顺序。")
        if index is None:
            here = self.pages
            index = next((k for k,r in enumerate(rows) if r==here),None)
            if index is None:
                i = 0 if here[0] is not None else 1
                index = next(k for k,r in enumerate(rows) if r[i]==here[i])
        if type(index)!=int or not 0<=index<len(rows):
            raise ValueError("配页位置无效。")
        return Sequence(self.counts,index,0,rows)

    def item_order(self):
        """Describe just this spread with the original .mdpproof cursor/shift fields.

        For a one-sided spread, anchor the following page to the other side's
        first page, or the previous page to its last. With at least one matched
        pair the lone page always has such a neighbour. No page map is exported.
        """
        if not self.rows:
            return self
        a,b = self.pages
        n,m = self.counts
        if b is None:
            return Sequence(self.counts,a,-a-1 if a+1<n else m-a)
        if a is None:
            cursor = -1 if b+1<m else n
            return Sequence(self.counts,cursor,b-cursor)
        return self.paired(a,b)

    def locate(self,other):
        """Rejoin the active map when following a recorded A/B page pair."""
        if self.rows and other.counts==self.counts and other.pages in self.rows:
            return replace(self,cursor=self.rows.index(other.pages))
        return other

    def reset(self):
        current = next((n for n in self.pages if n is not None),0)
        return Sequence(self.counts,current)


@dataclass(frozen=True)
class Camera:
    zoom: float = 1.
    center: tuple = (.5,.5)

    @classmethod
    def at(cls,zoom,center):
        z = clamp(zoom,1.,LEVELS[-1])
        pad = .5/z
        return cls(z,tuple(clamp(v,pad,1-pad) for v in center))

    def frame(self,viewport):
        """Full page projection, clipped to viewport by the renderer."""
        x,y,w,h = viewport
        cx,cy = self.center
        return x+w*(.5-cx*self.zoom),y+h*(.5-cy*self.zoom),w*self.zoom,h*self.zoom

    def scale(self,zoom,anchor=(.5,.5)):
        """Keep the page point under the same normalized window location."""
        z = clamp(zoom,1.,LEVELS[-1])
        return Camera.at(z,tuple(c+(a-.5)*(1/self.zoom-1/z) for c,a in zip(self.center,anchor)))

    def move(self,du,dv):
        return Camera.at(self.zoom,(self.center[0]-du/self.zoom,self.center[1]-dv/self.zoom))

    def level(self,inward=True):
        options = [z for z in LEVELS if (z>self.zoom if inward else z<self.zoom)]
        return (min if inward else max)(options,default=self.zoom)

    @classmethod
    def focus(cls,region):
        x,y,w,h = region
        z = max((z for z in LEVELS if z*max(w,h)<=.72),default=1.)
        return cls.at(min(z,6.),(x+w/2,y+h/2))


class Session:
    """All displayed or derived material belongs to this in-memory session."""
    def __init__(self,docs):
        self.docs = tuple(docs)
        self.order = Sequence(tuple(len(d.sizes) if d else 0 for d in docs))
        self.chosen = PAIR
        self.sensitivity = 1
        self.reset_page()

    def reset_page(self):
        self.camera = Camera()
        self.line = .5
        self.marker = None
        self.found = None
        self.selected = None

    @property
    def mode(self):
        return self.chosen if self.order.complete else PAIR

    @mode.setter
    def mode(self,mode):
        self.chosen = mode

    @property
    def sizes(self):
        return tuple(doc.sizes[i] if i is not None else None for doc,i in
                     zip(self.docs,self.order.pages))

    @property
    def size(self):
        return self.sizes[0] or self.sizes[1] or (4,3)

    @property
    def mismatch(self):
        if not self.order.complete:
            return False
        return mismatch(*self.sizes)

    def navigate(self,order):
        if order!=self.order:
            self.order = order
            self.reset_page()
            return True
        return False

    def choose_region(self,delta):
        if not self.found or not self.found.regions:
            return
        zones = self.found.regions
        if self.selected is None:
            self.selected = 0 if delta>0 else len(zones)-1
        else:
            self.selected = (self.selected+delta)%len(zones)
        self.camera = Camera.focus(zones[self.selected])
        self.marker = None
