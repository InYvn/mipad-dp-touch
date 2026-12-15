"""A reversible layout draft. No processes, AX objects, or title lookups.

Rectangles use integer desktop points relative to each display's usable area.
Writing the workspace converts shared edges together to its standard format.
"""
from collections import deque
from dataclasses import dataclass,replace
import math

from . import layout as L
from . import workspace as W


MIN = (280,180)
HISTORY = 48
EXAMPLE = {"mac":(0,0,1440,830),"tablet":(0,0,1704,1110)}


def limit(n,lo,hi):
    if lo>hi:
        raise L.Refused("屏幕太小，请选择另一块屏幕。")
    return max(lo,min(round(n),hi))


def fit(rect,size):
    w,h = (limit(rect[i+2],MIN[i],size[i]) for i in (0,1))
    return limit(rect[0],0,size[0]-w),limit(rect[1],0,size[1]-h),w,h


def scaled(rect,old,size):
    edges = W.normalize(rect,(0,0,*old))
    if edges is None:
        raise L.Refused("请将分区完整放在屏幕内。")
    a,b,c,d = (round(n*s/W.UNIT) for n,s in zip(edges,size+size))
    return fit((a,b,c-a,d-b),size)


def nearest(n,targets,slack):
    close = min(targets,key=lambda t:abs(t-n),default=None)
    return close if close is not None and abs(close-n)<=slack else n


@dataclass(frozen=True)
class Tile:
    side: str
    rect: tuple
    app: tuple|None = None   # bundle id and localized app name, no process

    def member(self,areas):
        if not self.app:
            raise L.Refused("请为每个分区选择应用，或移除不用的分区。")
        return W.Member(*self.app,self.side,W.normalize(self.rect,areas[self.side]))


@dataclass(frozen=True)
class Divider:
    side: str
    axis: int
    center: tuple
    first: tuple
    second: tuple

    def shift(self,tiles,amount,extent,slack):
        a = self.axis
        pos = self.center[a]
        preferred = (extent/2,extent/3,extent*2/3)
        value = nearest(pos+amount,preferred,slack)-pos
        lo = max(MIN[a]-tiles[i].rect[a+2] for i in self.first)
        hi = min(tiles[i].rect[a+2]-MIN[a] for i in self.second)
        offset = limit(value,lo,hi)
        out = list(tiles)
        for index in self.first+self.second:
            r = list(tiles[index].rect)
            if index in self.first:
                r[a+2] += offset
            else:
                r[a] += offset
                r[a+2] -= offset
            out[index] = replace(tiles[index],rect=tuple(r))
        return tuple(out)


def dividers(tiles):
    """Connected pairs along a common gutter move together at a T junction."""
    for axis in (0,1):
        other = 1-axis
        lines = {}
        for i,tile in enumerate(tiles):
            edge = tile.rect[axis]+tile.rect[axis+2]
            for j,neighbor in enumerate(tiles):
                if i==j or neighbor.side!=tile.side:
                    continue
                r = neighbor.rect
                if not 0<=r[axis]-edge<=16:
                    continue
                a = max(tile.rect[other],r[other])
                b = min(tile.rect[other]+tile.rect[other+2],r[other]+r[other+2])
                if b-a>=50:
                    lines.setdefault((tile.side,edge,r[axis]),[]).append((i,j,a,b))
        for (side,start,end),pairs in lines.items():
            while pairs:
                i,j,low,high = pairs.pop()
                first,second = {i},{j}
                while True:
                    linked = [(a,b,u,v) for a,b,u,v in pairs if a in first or b in second]
                    if not linked:
                        break
                    for record in linked:
                        pairs.remove(record)
                        i,j,u,v = record
                        first.add(i)
                        second.add(j)
                        low,high = min(low,u),max(high,v)
                point = ((start+end)*.5,(low+high)*.5)
                yield Divider(side,axis,point if axis==0 else point[::-1],
                              tuple(sorted(first)),tuple(sorted(second)))


def distribute(tiles,areas,side,pattern):
    idx = [i for i,t in enumerate(tiles) if t.side==side]
    count = len(idx)
    if not count:
        return tiles
    work = areas[side]
    if pattern=="tile" or count==1:
        frames = W.tiles(work,count)
    elif pattern in ("rows","columns"):
        a = int(pattern=="rows")
        length = work[2+a]-8*(count-1)
        frames = []
        for n in range(count):
            pos = round(n*length/count)
            rect = list(work)
            rect[a] = pos+n*8
            rect[a+2] = round((n+1)*length/count)-pos
            frames.append(tuple(rect))
    elif pattern=="lead":
        tall = work[3]>work[2]
        head,tail = L.split(work,vertical=tall,lead=True)
        if count==2:
            frames = (head,tail)
        else:
            # The primary area is full height (or width on portrait).
            index = int(not tall)
            length = tail[2+index]-8*(count-2)
            frames = [head]
            for n in range(count-1):
                pos = round(n*length/(count-1))
                rect = list(tail)
                rect[index] += pos+n*8
                rect[index+2] = round((n+1)*length/(count-1))-pos
                frames.append(tuple(rect))
    else:
        raise L.Refused("请重新选择布局。")
    result = list(tiles)
    for i,box in zip(idx,frames):
        if min(box[2]-MIN[0],box[3]-MIN[1])<0:
            raise L.Refused("当前屏幕放不下这种分法，请换一种。")
        result[i] = replace(result[i],rect=box)
    return tuple(result)


def _areas(layout):
    try:
        areas = W.screens(layout)
        if all(r[2]>=MIN[0] and r[3]>=MIN[1] for r in areas.values()):
            return {s:(0,0,*area[2:]) for s,area in areas.items()},True
    except L.Refused:
        pass
    return dict(EXAMPLE),False


class Studio:
    def __init__(self,plan,layout,portrait=False):
        self.areas,self.connected = _areas(layout)
        if not self.connected and portrait:
            self.areas["tablet"] = (0,0,*self.areas["tablet"][2:][::-1])
        self.layout = layout
        self.old,self.future = deque(maxlen=HISTORY),deque(maxlen=HISTORY)
        self.start = plan
        self.selected = 0
        self.warning = ""
        if plan.members:
            try:
                rects = self.rectangles(plan)
            except L.Refused:
                try:
                    rects = self.rectangles(plan.tile(True))
                except L.Refused:
                    rects = tuple(self.areas[m.side] for m in plan.members)
                self.warning = "原布局有分区过小，暂按平铺预览。"
            self.tiles = tuple(Tile(m.side,r,(m.bundle,m.name)) for m,r in zip(plan.members,rects))
        else:
            self.tiles = tuple(Tile(s,self.areas[s]) for s in ("mac","tablet","tablet"))
            try:
                self.tiles = distribute(self.tiles,self.areas,"tablet","tile")
            except L.Refused:
                self.tiles = self.tiles[:2]
            self.selected = 1
        self.base = self.snapshot()
        self.drag = None

    def rectangles(self,plan):
        if plan.tiled:
            groups = {s:iter(W.tiles(self.areas[s],sum(t.side==s for t in plan.members)))
                      for s in W.SIDES}
            return tuple(next(groups[t.side]) for t in plan.members)
        return tuple(W._rectangle(self.areas[t.side],t.box) for t in plan.members)

    @property
    def current(self):
        return self.tiles[self.selected] if self.tiles else None

    @property
    def complete(self):
        return bool(self.tiles and all(t.app for t in self.tiles))

    @property
    def dirty(self):
        return self.snapshot()[:2]!=self.base[:2]

    def result(self):
        if not self.complete:
            raise L.Refused("请先选好应用。")
        # Opening and closing the designer must preserve adaptive auto-tiling.
        if not self.dirty and self.start.members and not self.warning:
            return self.start
        return W.Plan(tuple(t.member(self.areas) for t in self.tiles))

    def snapshot(self):
        return self.tiles,dict(self.areas),self.selected

    def restore(self,state):
        self.tiles,areas,self.selected = state
        self.areas = dict(areas)

    def record(self,before):
        if self.snapshot()[:2]!=before[:2]:
            self.old.append(before)
            self.future.clear()

    def history(self,back):
        self.cancel()
        source,target = (self.old,self.future) if back else (self.future,self.old)
        if source:
            target.append(self.snapshot())
            self.restore(source.pop())

    def edit(self,command,value=None):
        self.cancel()
        before = self.snapshot()
        tiles = self.tiles
        item = self.current
        selection = self.selected
        if command=="insert":
            if len(tiles)>=W.LIMIT:
                raise L.Refused("最多能摆放四个应用。")
            side = value if value in W.SIDES else item.side if item else "tablet"
            selection = len(tiles)
            tiles += (Tile(side,self.areas[side]),)
            tiles = distribute(tiles,self.areas,side,"tile")
        elif command=="rotate" and not self.connected:
            dims = self.areas["tablet"][2:]
            tiles = tuple(replace(t,rect=scaled(t.rect,dims,dims[::-1]))
                          if t.side=="tablet" else t for t in tiles)
            self.areas["tablet"] = (0,0,*dims[::-1])
        elif item:
            i = self.selected
            if command=="assign":
                bundle,name = value
                W.Member(bundle,name,item.side,"fit")
                if any(j!=i and t.app and t.app[0]==bundle for j,t in enumerate(tiles)):
                    raise L.Refused("同一应用只能放在一个分区。")
                next_tile = replace(item,app=(bundle,name))
                tiles = tiles[:i]+(next_tile,)+tiles[i+1:]
            elif command=="remove":
                tiles = tiles[:i]+tiles[i+1:]
                selection = max(0,min(i,len(tiles)-1))
            elif command=="switch":
                side = W.SIDES[int(item.side=="mac")]
                r = scaled(item.rect,self.areas[item.side][2:],self.areas[side][2:])
                tiles = tiles[:i]+(replace(item,side=side,rect=r),)+tiles[i+1:]
            elif command=="fill":
                tiles = tiles[:i]+(replace(item,rect=self.areas[item.side]),)+tiles[i+1:]
            elif command=="swap" and isinstance(value,int) and 0<=value<len(tiles):
                j = value
                temp = list(tiles)
                temp[i],temp[j] = replace(tiles[i],app=tiles[j].app),replace(tiles[j],app=item.app)
                tiles,selection = tuple(temp),j
            elif command in ("rows","columns","tile","lead"):
                tiles = distribute(tiles,self.areas,item.side,command)
        self.tiles,self.selected = tiles,selection
        self.record(before)

    def begin(self,operation,point,divider=None):
        self.cancel()
        if not self.current or operation not in ("move","resize","divider"):
            return
        if operation=="divider" and divider not in tuple(dividers(self.tiles)):
            return
        self.drag = (self.snapshot(),operation,point,divider)

    def place(self,side,point,slack=15):
        """Preview only. Dragging outside and releasing always cancels."""
        if not self.drag:
            return
        history,kind,source,divider = self.drag
        self.restore(history)
        original = self.current
        if (not point or side not in self.areas or not all(math.isfinite(k) for k in point)
                or any(not 0<=point[i]<=self.areas[side][i+2] for i in (0,1))):
            return
        if (side==(divider.side if divider else original.side)
                and math.dist(source,point)<max(2.,slack*.4)):
            return
        wh = self.areas[side][2:]
        if kind=="divider":
            if side==divider.side:
                a = divider.axis
                self.tiles = divider.shift(self.tiles,point[a]-source[a],wh[a],slack)
            return
        if side!=original.side and kind!="move":
            return
        old = original.rect
        x,y,w,h = old if side==original.side else scaled(old,self.areas[original.side][2:],wh)
        grab = tuple((source[i]-old[i])/old[i+2] for i in (0,1))
        values = [x,y,w,h]
        for a in (0,1):
            guides = [0,wh[a],round(wh[a]/2)]
            for j,tile in enumerate(self.tiles):
                if j!=self.selected and tile.side==side:
                    left = tile.rect[a]
                    right = left+tile.rect[a+2]
                    guides.extend((left,right,left-8,right+8))
            if kind=="move":
                pos = point[a] - grab[a]*values[a+2]
                stops = guides+[end-values[a+2] for end in guides]
                pos = nearest(pos,stops,slack)
                values[a] = limit(pos,0,wh[a]-values[a+2])
            else:
                extent = old[a+2]+point[a]-source[a]
                end = nearest(extent+old[a],guides,slack)
                values[a+2] = limit(end-old[a],MIN[a],wh[a]-old[a])
        self.tiles = tuple(Tile(side,tuple(values),t.app) if i==self.selected else t
                           for i,t in enumerate(self.tiles))

    def commit(self):
        if self.drag:
            before = self.drag[0]
            self.drag = None
            self.record(before)

    def cycle(self):
        """A single tap is enough on systems where a finger drag scrolls."""
        if not self.drag or self.drag[1]!="divider":
            return
        saved,_,_,line = self.drag
        self.restore(saved)
        a = line.axis
        extent = self.areas[line.side][2+a]
        pos = line.center[a]
        current = pos/extent
        candidates = (1/3,1/2,2/3)
        start = next((i for i,n in enumerate(candidates) if n>current+.03),0)
        for value in candidates[start:]+candidates[:start]:
            tiles = line.shift(self.tiles,extent*value-pos,extent,0)
            if tiles!=self.tiles:
                self.tiles = tiles
                return

    def cancel(self):
        if self.drag:
            self.restore(self.drag[0])
            self.drag = None
