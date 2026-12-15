"""Two-finger page navigation for a single presenter paper, in AppKit points.

Keep one candidate pair in memory. Only the release after an unambiguous
gesture can change the page. Never re-arm on a finger left behind by a pinch.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Pane:
    view: tuple       # global AppKit rectangle
    paper: tuple      # local, possibly extending beyond the visible drawing area
    level: int
    page: tuple       # opaque identity, invalidated by a flip or document change

    def local(self,source,x,y):
        u,v,w,h = source.screen.frame
        a,b = source.mapping.point(x,y)
        return (u+a*w-self.view[0], v+(1-b)*h-self.view[1])

    def inside(self,point):
        x,y,w,h = self.paper
        return (max(0.,x) <= point[0] <= min(self.view[2],x+w) and
                max(0.,y) <= point[1] <= min(self.view[3],y+h))


@dataclass(frozen=True)
class Move:
    kind: str
    origin: tuple
    target: tuple


def _mid(a,b):
    return ((a[0]+b[0])/2,(a[1]+b[1])/2)


def _project(a,b,dx,dy):
    return (b[0]-a[0])*dx+(b[1]-a[1])*dy


def classify(start,end,pane):
    """Both contacts must contribute. A single moving finger plus a resting palm fails."""
    a,b = start
    c,d = end
    original,span = math.dist(a,b),math.dist(c,d)
    if min(original,span)<30:
        return None
    ux,uy = (b[0]-a[0])/original,(b[1]-a[1])/original
    if _project(c,d,ux,uy)<span*.85:  # crossed fingers or rotation
        return None
    origin,target = _mid(a,b),_mid(c,d)
    distance = math.dist(origin,target)
    delta = span-original
    if abs(delta)>=max(32.,original*.24):
        sign = 1 if delta>0 else -1
        if (min(-sign*_project(a,c,ux,uy),sign*_project(b,d,ux,uy))>=max(7.,.14*abs(delta))
                and distance<=abs(delta)*.85):
            if delta>0 and pane.level<4:
                return Move("in",origin,target)
            if delta<0 and pane.level>1:
                return Move("out",origin,target)
        return None
    if distance<22 or abs(delta)>distance*.48:
        return None
    ux,uy = (target[0]-origin[0])/distance,(target[1]-origin[1])/distance
    if min(_project(a,c,ux,uy),_project(b,d,ux,uy))<distance*.62:
        return None
    if pane.level>1:
        return Move("pan",origin,target)
    threshold = max(65.,min(134.,min(pane.view[2],pane.paper[2])*.16))
    if abs(uy)>.42 or distance*abs(ux)<threshold:
        return None
    return Move("next" if ux<0 else "prev",origin,target)


class Pair:
    """Consumes bounded snapshots on the main thread. No gesture or event injection."""
    def __init__(self):
        self.last = None
        self.deadline = 0.
        self.clear()

    def clear(self):
        self.armed = False
        self.pane = self.pending = self.ids = None
        self.first = self.both = self.releasing = None
        self.initial = self.start = self.previous = None
        self.frames = 0

    def block(self,now,delay=.16):
        self.clear()
        self.deadline = now + delay

    def consume(self,snapshot,source,pane,now,*,inhibited=False):
        """Return (visible hint, committed action). Flush on any interrupted sequence."""
        stale = self.last is not None and not 0<=now-self.last<.24
        self.last = now
        if (inhibited or stale or snapshot.overflow or self.pane and pane!=self.pane
                or len(snapshot.active)>2 or self.first is not None and now-self.first>2.5):
            self.block(now)
            return None,None
        if not self.armed:
            if now>=self.deadline and not snapshot.active and not any(snapshot.frames):
                self.armed = True
            return None,None
        if self.first is not None and self.ids is None and now-self.first>.28:
            self.block(now)
            return None,None
        if self.releasing is not None and now-self.releasing>.23:
            self.block(now)
            return None,None
        for points in snapshot.frames:
            if not points:
                if self.first is None:
                    continue
                # Ignore a second press in this batch. It did not start from a
                # verified idle state on the page we will be showing.
                move = self.pending if not snapshot.active else None
                self.block(now)
                return None,move
            ids = tuple(p[0] for p in points)
            pair = tuple(pane.local(source,x,y) for _,x,y in points)
            if (len(pair)>2 or len(set(ids))!=len(ids) or
                    not all(pane.inside(p) for p in pair)):
                self.block(now)
                return None,None
            if self.first is None:
                self.first = now
                self.pane = pane
                self.initial = dict(zip(ids,pair))
            if len(pair)==1:
                if self.ids:
                    if ids[0] not in self.ids or math.dist(
                            self.previous[self.ids.index(ids[0])],pair[0])>32.:
                        self.block(now)
                        return None,None
                    if self.releasing is None:
                        self.releasing = now
                elif ids[0] not in self.initial or math.dist(self.initial[ids[0]],pair[0])>22.:
                    self.block(now)
                    return None,None
                continue
            if self.releasing is not None:
                self.block(now)
                return None,None
            if self.ids is None:
                if (math.dist(*pair)<40. or
                        not all(i in ids and math.dist(p,pair[ids.index(i)])<=22.
                                for i,p in self.initial.items())):
                    self.block(now)
                    return None,None
                self.ids,self.start,self.previous,self.both = ids,pair,pair,now
            if ids!=self.ids or any(math.dist(a,b)>max(70.,min(pane.view[2:])*.28)
                                    for a,b in zip(pair,self.previous)):
                self.block(now)
                return None,None
            self.frames += 1
            self.previous = pair
            self.pending = (classify(self.start,pair,pane)
                            if self.frames>=3 and now-self.both>=.075 else None)
        return self.pending,None
