"""A printable, raster-only copy. Covered regions become numbered writing spaces.

This export never forwards the source PDF, vector ink, personal notes or the
current reveal state to the PDF writer. As always, review all pages before sharing.
"""
import math

import Quartz as Q

from . import _ink as I
from . import _paint as Paint
from . import document as D
from . import notebook as N
from .step_views import clip_uncovered


MAX_PIXELS = 3_200_000
MAX_SIDE = 2400


def resolution(size):
    w,h = size
    k = min(MAX_SIDE/max(w,h), math.sqrt(MAX_PIXELS/(w*h)))
    return max(1,int(w*k)),max(1,int(h*k))


# Simple printable labels. No dependence on a screen context or installed fonts.
_DIGITS = {
    "0": ((.5,0),(0,.12),(0,.88),(.5,1),(1,.88),(1,.12),(.5,0)),
    "1": ((.05,.75),(.62,1),(.62,0)),
    "2": ((0,.78),(.16,.94),(.52,1),(.85,.94),(1,.76),(.88,.57),(0,0),(1,0)),
    "3": ((0,.92),(.52,1),(.93,.88),(.96,.67),(.7,.52),(.4,.5),
          (.7,.5),(1,.35),(.96,.12),(.54,0),(0,.09)),
    "4": ((.78,0),(.78,1),(0,.32),(1,.32)),
    "5": ((.96,1),(.08,1),(.05,.54),(.48,.62),(.88,.51),(1,.31),(.86,.1),(.47,0),(0,.1)),
    "6": ((.95,.92),(.55,1),(.16,.87),(0,.45),(.06,.14),(.49,0),(.93,.12),(1,.37),(.78,.54),(.4,.58),(0,.4)),
    "7": ((0,1),(1,1),(.24,0)),
    "8": ((.5,.51),(.94,.68),(.94,.86),(.54,1),(.08,.9),(.08,.68),(.5,.51),
          (.98,.33),(.92,.13),(.56,0),(.08,.1),(0,.33),(.5,.51)),
    "9": ((.05,.08),(.45,0),(.84,.13),(1,.55),(.94,.86),(.51,1),(.07,.88),(0,.63),(.22,.46),(.6,.42),(1,.6)),
}


def _space(ctx,box,n,unit):
    x,y,w,h = box
    # Fill outward to whole pixels. A hairline from an antialiased clip
    # must not remain visible inside the writing space.
    l,b = math.floor(x)-1,math.floor(y)-1
    r,t = math.ceil(x+w)+1,math.ceil(y+h)+1
    Q.CGContextSetRGBFillColor(ctx,1.,1.,1.,1.)
    Q.CGContextFillRect(ctx,Q.CGRectMake(l,b,r-l,t-b))
    lw = max(1,unit)
    Q.CGContextSetLineWidth(ctx,lw)
    Q.CGContextSetRGBStrokeColor(ctx,.39,.43,.6,1.)
    Q.CGContextStrokeRect(ctx,Q.CGRectMake(l,b,r-l,t-b))
    size = min(13*unit,w*.23,h*.31)
    if size<3:
        return
    Q.CGContextSetRGBStrokeColor(ctx,.21,.24,.45,1.)
    Q.CGContextSetLineWidth(ctx,max(1.,size*.115))
    Q.CGContextSetLineJoin(ctx,Q.kCGLineJoinRound)
    Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
    for j,digit in enumerate(str(n)):
        Q.CGContextBeginPath(ctx)
        for i,(u,v) in enumerate(_DIGITS[digit]):
            draw = Q.CGContextAddLineToPoint if i else Q.CGContextMoveToPoint
            draw(ctx,x+(.56+j*.84+.58*u)*size,y+h-(1.53-v)*size)
        Q.CGContextStrokePath(ctx)


class Worksheet:
    def __init__(self,deck):
        if type(deck) not in (D.Deck,N.Notebook) or not deck.exportable or not deck.steps.count:
            raise ValueError("请先在允许导出的原稿或白板上添加讲解框。")
        self.path,self.identity = deck.path,deck.identity
        self.exportable = True
        self.sizes = tuple(deck.sizes)
        self.boxes = deck.steps.snapshot()
        self.marks = deck.snapshot()
        # A board can change paper type while a multi-page copy is rendering.
        # Snapshot it just like the frozen audience view.
        self.sheets = deck.sheets if deck.whiteboard else None
        self.draw_source = None if self.sheets else deck.paper

    def __len__(self):
        return len(self.sizes)

    def snapshot(self):
        return ((),)*len(self)

    def exported(self,marks):
        # A practice copy cannot replace an editable document or a full export.
        pass

    def paper(self,ctx,index,area):
        w,h = resolution(self.sizes[index])
        bitmap = Q.CGBitmapContextCreate(None,w,h,8,w*4,
                   Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),Q.kCGImageAlphaNoneSkipLast)
        if not bitmap:
            raise ValueError("练习页绘制失败，未导出。")
        Q.CGContextSetRGBFillColor(bitmap,1.,1.,1.,1.)
        Q.CGContextFillRect(bitmap,Q.CGRectMake(0,0,w,h))
        hidden = tuple(enumerate(self.boxes[index],1))
        rect = 0,0,w,h
        Q.CGContextSaveGState(bitmap)
        try:
            if hidden:
                clip_uncovered(bitmap,rect,hidden)
            if self.sheets:
                self.sheets[index].draw(bitmap,rect)
            else:
                self.draw_source(bitmap,index,rect)
            board = I.Board()
            board.strokes = self.marks[index]
            Paint.Renderer().draw(bitmap,board,rect,live=False)
        finally:
            Q.CGContextRestoreGState(bitmap)
        for n,box in hidden:
            _space(bitmap,box.rect(rect),n,max(1.,max(w,h)/1280))
        image = Q.CGBitmapContextCreateImage(bitmap)
        if not image:
            raise ValueError("练习页图像不可用，未导出。")
        Q.CGContextDrawImage(ctx,Q.CGRectMake(*area),image)
