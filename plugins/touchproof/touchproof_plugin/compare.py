"""Page-local visual hints. Operate on two opaque, identically sized sRGB papers.

The output is a bounded visual guide, not a semantic document diff. Only a
transparent overlay and the current page's coarse navigation boxes survive.
"""
from dataclasses import dataclass, replace
import math

import Quartz as Q
from . import pair as P


EDGE = 1440
TILE = 22
LIST_LIMIT = 96
LEVELS = (("细微",10),("常规",36),("明显",78))
FORMAT = Q.kCGImageAlphaPremultipliedLast | Q.kCGBitmapByteOrder32Big


@dataclass(frozen=True)
class Findings:
    overlay: object
    regions: tuple
    total: int
    pixels: int

    def label(self,selected):
        if not self.total:
            return "本页未标出差异"
        if selected is not None:
            return f"第 {selected+1} / {len(self.regions)} 处"
        if self.total>LIST_LIMIT:
            return f"仅列前 {LIST_LIMIT} 处"
        return f"标出 {self.total} 处"


def dimensions(size,edge=EDGE):
    if (type(edge) is not int or not 128<=edge<=EDGE or
            any(not math.isfinite(t) or t<=0 for t in size)):
        raise ValueError("页面尺寸异常。")
    return tuple(max(1,round(t*edge/max(size))) for t in size)


def differences(deltas,cut):
    """Any RGB channel above the chosen threshold. Never treat alpha as ink."""
    table = bytes(int(k>cut) for k in range(256))
    # One byte per pixel. Vector operations run inside CPython, including
    # the OR. No Python loop over millions of color components on page turns.
    channels = 0
    for offset in range(3):
        channels |= int.from_bytes(deltas[offset::4].translate(table),"little")
    return channels.to_bytes(len(deltas)//4,"little")


def outlines(mask,w,h):
    """Merge adjacent changed tiles, return normalized bottom-left rectangles.

    Every changed pixel is still drawn even if the navigation list is capped.
    """
    cells = set()
    for y in range(0,h,TILE):
        occupied = 0
        for v in range(y,min(y+TILE,h)):
            occupied |= int.from_bytes(mask[v*w:v*w+w],"little")
        if occupied:
            row = occupied.to_bytes(w,"little")
            for x in range(0,w,TILE):
                if row.find(b"\1",x,x+TILE)!=-1:
                    cells.add((x//TILE,y//TILE))
    boxes = []
    while cells:
        stack = [cells.pop()]
        x0,y0 = x1,y1 = stack[0]
        while stack:
            i,j = stack.pop()
            x0,y0 = min(i,x0),min(j,y0)
            x1,y1 = max(i,x1),max(j,y1)
            for a in range(i-1,i+2):
                for b in range(j-1,j+2):
                    if (a,b) in cells:
                        cells.remove((a,b))
                        stack.append((a,b))
        boxes.append((y0,x0,y1,x1))
    output = []
    for y0,x0,y1,x1 in sorted(boxes)[:LIST_LIMIT]:
        l,t = max(0,x0*TILE-5),max(0,y0*TILE-5)
        r,b = min(w,(x1+1)*TILE+5),min(h,(y1+1)*TILE+5)
        output.append((l/w,1-b/h,(r-l)/w,(b-t)/h))
    return tuple(output),len(boxes)


def heat(mask,w,h,space):
    rgba = bytearray(w*h*4)
    for i,v in enumerate((203,13,80,207)):
        rgba[i::4] = mask.translate(bytes((0,v))+bytes(254))
    provider = Q.CGDataProviderCreateWithCFData(bytes(rgba))
    return Q.CGImageCreate(w,h,8,32,w*4,space,FORMAT,provider,None,False,
                           Q.kCGRenderingIntentDefault)


def _mask(docs,pages,level,edge):
    if (len(pages)!=2 or len(docs)!=2 or any(
            not doc or type(i) is not int or not 0<=i<len(doc.sizes) for doc,i in zip(docs,pages))
            or type(level) is not int or not 0<=level<len(LEVELS)):
        raise ValueError("请选择两份文件中可对照的页面。")
    size = docs[0].sizes[pages[0]]
    w,h = dimensions(size,edge)
    space = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)
    raw = bytearray(w*h*4)
    a = Q.CGBitmapContextCreate(raw,w,h,8,w*4,space,FORMAT)
    b = Q.CGBitmapContextCreate(None,w,h,8,w*4,space,FORMAT)
    if not a or not b:
        raise ValueError("无法准备比较画面。")
    for doc,i,ctx in zip(docs,pages,(a,b)):
        doc.draw(ctx,i,(0.,0.,w,h))
    image = Q.CGBitmapContextCreateImage(b)
    if not image:
        raise ValueError("无法读取改稿画面。")
    Q.CGContextSetBlendMode(a,Q.kCGBlendModeDifference)
    Q.CGContextSetInterpolationQuality(a,Q.kCGInterpolationNone)
    Q.CGContextDrawImage(a,((0,0),(w,h)),image)
    Q.CGContextFlush(a)
    mask = differences(raw,LEVELS[level][1])
    return mask,w,h,space


def analyze(docs,pages,level=1,edge=EDGE):
    mask,w,h,space = _mask(docs,pages,level,edge)
    pixels = mask.count(1)
    if not pixels:
        return Findings(None,(),0,0)
    rects,total = outlines(mask,w,h)
    overlay = heat(mask,w,h,space)
    if not overlay:
        raise ValueError("无法标注变化位置。")
    return Findings(overlay,rects,total,pixels)


class PageFilter:
    """Process at most one spread per UI tick, retaining page numbers only."""
    def __init__(self,session):
        self.order = session.order
        self.threshold = session.sensitivity
        self.lo,self.hi = self.order.interval
        self.position = self.lo
        self.hits = []
        self.missing = 0

    @property
    def complete(self):
        return self.position>self.hi

    @property
    def total(self):
        return self.hi-self.lo+1

    def step(self,session):
        if self.complete:
            return
        if self.order!=session.order or self.threshold!=session.sensitivity:
            raise ValueError("对照条件已变。")
        row = replace(self.order,cursor=self.position)
        if not row.complete:
            self.hits.append(self.position)
            self.missing += 1
        else:
            if P.mismatch(*(doc.sizes[i] for doc,i in zip(session.docs,row.pages))):
                changed = True
            elif row==session.order and session.found:
                changed = session.found.total>0
            else:
                mask,_,_,_ = _mask(session.docs,row.pages,self.threshold,EDGE)
                changed = 1 in mask
            if changed:
                self.hits.append(self.position)
        self.position += 1

    def first(self):
        if self.complete and self.hits:
            i = next((i for i in self.hits if i>=self.order.cursor),self.hits[0])
            return replace(self.order,cursor=i)

    def nearby(self,order,delta):
        if self.complete and order.cursor in self.hits:
            n = self.hits.index(order.cursor)+delta
            if 0<=n<len(self.hits):
                return replace(order,cursor=self.hits[n])
        return order
