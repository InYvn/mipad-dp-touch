"""Draw our example plan or just measurement vectors. No screen pixels."""
import math
import AppKit as A
from . import _chrome as C
from . import geometry as G
from . import session as S

CODES = {"line":0x145BC7,"area":0x00775E,"angle":0xAC4616,"path":0x7144AE}
BASE = 0x1154BC


def line(points,color,width,close=False,fill=None):
    path = A.NSBezierPath.bezierPath()
    path.moveToPoint_(C.P(*points[0]))
    for pt in points[1:]:
        path.lineToPoint_(C.P(*pt))
    if close:
        path.closePath()
    if fill:
        fill.setFill()
        path.fill()
    color.setStroke()
    path.setLineWidth_(width)
    path.setLineCapStyle_(A.NSLineCapStyleRound)
    path.setLineJoinStyle_(A.NSLineJoinStyleRound)
    path.stroke()


def dot(p,radius,col):
    col.setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(C.R(p[0]-radius,p[1]-radius,2*radius,2*radius)).fill()


def garden(t):
    """A fictional courtyard, 40 drawing points per metre."""
    ox,oy,k = t
    def r(x,y,w,h):
        return C.R(ox+x*k,oy+y*k,k*w,k*h)
    def place(x,y):
        return ox+x*k,oy+y*k
    def patch(x,y,w,h,color):
        C.box(r(x,y,w,h),0,C.rgb(color))
    def edge(x,y,u,v,width=1,color=0xACB4A9):
        line((place(x,y),place(u,v)),C.rgb(color),width*k)
    patch(0,0,620,370,0xFCFBF5)
    patch(31,76,558,253,0xE4ECD9)
    patch(38,83,544,239,0xF1F2E5)
    patch(50,98,270,186,0xDFDBCE)
    patch(65,111,240,160,0xF8F6EC)
    for i in range(1,12):
        edge(65+i*20,111,65+i*20,271,.7,0xD4D3C6)
    for i in range(1,8):
        edge(65,111+i*20,305,111+i*20,.7,0xD4D3C6)
    for x in (65,305):
        edge(x,44,x,97,.8)
    edge(355,110,537,215,39,0xE0DACC)
    edge(355,110,537,215,26,0xF9F6EA)
    edge(355,110,355,280,10,0xD2D5C7)
    edge(31,76,31,329,3,0x687260)
    edge(589,76,589,329,3,0x687260)
    edge(31,329,589,329,3,0x687260)
    for x,u in ((31,316),(381,589)):
        edge(x,76,u,76,3,0x687260)
    patch(393,226,154,72,0xC2DDDD)
    for n in range(4):
        edge(399+n*27,249,421+n*27,249,.65,0x84B8BD)
    for x,y,radius in ((384,277,14),(380,238,16),(337,290,19),(55,299,16),
            (121,308,12),(169,306,14),(251,305,17),(285,302,13),(558,106,19),
            (543,152,16),(479,118,23),(436,96,10),(574,244,12),(558,300,16)):
        dot(place(x,y),radius*k,C.rgb(0xABBF96))
        dot(place(x-2,y+2),(radius-3)*k,C.rgb(0xD0DFC0))
        dot(place(x,y),1.8*k,C.rgb(0x7C9773))
    for x,y,w,label in ((65,222,240,"露  台"),(392,258,154,"浅  池"),(65,12,240,"基准线  6 m"),
                         (445,10,134,"庭院平面   /   01")):
        C.text(label,r(x,y,w,28),max(10.,14*k),color=C.rgb(0x495C53),bold=True,align="center")


def sector(pts,col):
    a,o,b = pts
    start,end = (math.atan2(p[1]-o[1],p[0]-o[0]) for p in (a,b))
    delta = math.remainder(end-start,2*math.pi)
    radius = min(41.,math.dist(o,a)*.62,math.dist(o,b)*.62)
    pts = [o]
    for i in range(31):
        t = start+delta*i/30
        pts.append((o[0]+radius*math.cos(t),o[1]+radius*math.sin(t)))
    line(pts,C.rgb(col),1.2,True,C.rgb(col,.20))


def pill(title,location,size,col,occupied,*,below=False):
    w,h = size
    x,y = location
    a = min(w-8,max(64,len(title)*7.8+24))
    b = 24
    left = max(4,min(w-a-4,x-a/2))
    for dist in (10,-34,38,-62,66,-90):
        pos = -24-dist if below else dist
        frame = C.R(left,max(4,min(h-b-4,y+pos)),a,b)
        if not any(A.NSIntersectsRect(frame,z) for z in occupied):
            break
    occupied.append(frame)
    C.box(frame,6,C.rgb(col,.97),C.rgb(0xFFFFFF,.9))
    C.text(title,A.NSInsetRect(frame,4,0),12,color=C.rgb(0xFFFFFF),bold=True,mono=True,align="center")


def figure(item,t,size,scale,active=False,preview=False,simple=False):
    points = tuple(S.project(p,t) for p in item.points)
    kind = item.kind
    color = CODES[kind]
    if len(points)>1:
        close = kind=="area" and len(points)>2
        if kind=="angle" and len(points)==3:
            sector(points,color)
        line(points,C.rgb(0xFFFFFF,.94),5.8 if active else 4.5,close)
        line(points,C.rgb(color),2.9 if active else 2,close,C.rgb(color,.17) if close else None)
    for p in (() if simple and not active else points):
        dot(p,5.5 if active else 4,C.rgb(0xFFFFFF))
        dot(p,4.1 if active else 2.8,C.rgb(color))
        if active:
            dot(p,1.7,C.rgb(0xFFFFFF))
    if preview:
        return
    if kind=="area":
        location = tuple(math.fsum(values)/len(points) for values in zip(*points))
        location = location[0],location[1]-20
    elif kind=="angle":
        location = points[1][0]+78,points[1][1]+51
    else:
        a,b = max(G.edges(kind,points),key=lambda ab:math.dist(*ab))
        location = (a[0]+b[0])/2,(a[1]+b[1])/2
    value,_ = G.reading(item,scale)
    title = ("基准" if scale and scale.no==item.no else "")+f"#{item.no}  {value}"
    return title,location,size,color


def draw(view,owner):
    if not owner or view.overlay and not owner.live:
        A.NSColor.clearColor().setFill()
        A.NSRectFillUsingOperation(view.bounds(),A.NSCompositingOperationCopy)
        return
    size = tuple(view.bounds().size)
    s = owner.session
    plan = s.plan
    t = S.frame(plan.size,size)
    bg = C.rgb(0x0A1830,.012) if view.overlay else C.rgb(0x142436 if not owner.example else 0xE9EBE2)
    bg.setFill()
    A.NSRectFillUsingOperation(view.bounds(),A.NSCompositingOperationCopy)
    x,y,k = t
    paper = C.R(x,y,plan.size[0]*k,plan.size[1]*k)
    if owner.example:
        garden(t)
    elif not view.overlay:
        C.box(paper,0,C.rgb(0x203447),C.rgb(0x476072))
        if not plan.items and not s.pending and not s.cursor:
            C.text("平板上点两处，测点会显示在这里",paper,13,
                   color=C.rgb(0xC5D7E6),align="center")
    order = sorted(plan.items,key=lambda i:i.no==plan.selected)
    labels = []
    for item in order:
        if item is s.target and s.proposed:
            continue
        badge = figure(item,t,size,plan.scale,item.no==plan.selected,simple=len(plan.items)>9)
        if item.no==plan.selected or len(plan.items)<=9 or plan.locked(item.no):
            labels.append(badge)
    if s.proposed or s.pending:
        part = G.Figure(0,s.target.kind if s.target else s.kind,s.proposed or s.pending)
        figure(part,t,size,plan.scale,True,True)
    occupied = []
    if not s.cursor and s.focus is not None:
        center = S.project(s.focus,t)
        dot(center,10.,C.rgb(0xFFFFFF))
        dot(center,8.,C.rgb(0xE65B18))
        dot(center,4.,C.rgb(0xFFFFFF))
    if s.cursor:
        x,y = S.project(s.cursor,t)
        value = s.readout()[0]
        for u,v in ((1,0),(0,1)):
            seg = ((x-16*u,y-16*v),(x+16*u,y+16*v))
            line(seg,C.rgb(0xFFFFFF),3.)
            line(seg,C.rgb(0xB33D0E if s.snapped else 0x142233),1.3)
        pill(("吸附  " if s.snapped else "")+value,(x,y+(14 if y<size[1]-52 else -14)),
             size,0x132B40,occupied,below=y>=size[1]-52)
    for badge in reversed(labels):
        pill(*badge,occupied)
