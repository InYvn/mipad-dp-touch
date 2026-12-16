"""Same crop and transform for the control panel, real layer and pixel tests."""
import math
import Quartz as Q
from . import guides as G
from . import street


def lighthouse(c):
    """An original vector study, 660 × 440. The parts are open for pen practice."""
    ink,sea,sun = (0.06,.23,.28),(.07,.46,.47),(.87,.35,.19)
    def stroke(points,weight=4,color=ink,fill=None):
        Q.CGContextBeginPath(c)
        Q.CGContextMoveToPoint(c,*points[0])
        for p in points[1:]:
            if len(p)==6:
                Q.CGContextAddCurveToPoint(c,*p)
            else:
                Q.CGContextAddLineToPoint(c,*p)
        if fill:
            Q.CGContextClosePath(c)
            Q.CGContextSetRGBFillColor(c,*fill,1.)
        Q.CGContextSetLineWidth(c,weight)
        Q.CGContextSetRGBStrokeColor(c,*color,1.)
        Q.CGContextDrawPath(c,Q.kCGPathFillStroke if fill else Q.kCGPathStroke)
    def circle(x,y,r,color=ink,width=4):
        Q.CGContextSetLineWidth(c,width)
        Q.CGContextSetRGBStrokeColor(c,*color,1.)
        Q.CGContextStrokeEllipseInRect(c,((x-r,y-r),(2*r,2*r)))
    Q.CGContextSetLineJoin(c,Q.kCGLineJoinRound)
    Q.CGContextSetLineCap(c,Q.kCGLineCapRound)
    circle(443,275,67,sun,6)
    for x,y in ((410,237),(426,225),(446,215)):
        stroke([(x,y),(470,y)],2,sun)
    stroke([(40,257),(78,257),(94,288,127,282,135,259),(157,271,174,264,181,257),
            (199,257)],4,sea)
    stroke([(74,241),(139,241)],2.6,sea)
    stroke([(484,318),(519,318),(531,338,551,338,561,321),(587,330,602,322,604,318),
            (631,318)],3.5,sea)
    for x,y,r in [(101,327,20),(156,363,15),(380,353,14),(570,255,16)]:
        stroke([(x-r,y+7),(x-5,y+8,x-1,y+4,x,y-4),
                (x+3,y+3,x+7,y+8,x+r,y+10)],4)
    # Lantern room, gallery and tapering tower.
    stroke([(219,295),(219,338),(286,338),(286,295)],5)
    stroke([(207,338),(252,371),(298,338),(207,338)],5,ink,(1,.75,.62))
    stroke([(252,371),(252,388)],4)
    circle(252,394,5)
    for x in (232,273):
        stroke([(x,298),(x,338)],3)
    circle(252.5,317,10,sun)
    stroke([(198,281),(198,295),(307,295),(307,281),(198,281)],5)
    for x in range(208,308,15):
        stroke([(x,296),(x,308)],3)
    stroke([(198,309),(307,309)],3)
    stroke([(224,281),(205,143)],5)
    stroke([(280,281),(300,122)],5)
    for y in (244,185):
        d = (281-y)*.13
        stroke([(224-d,y),(280+d,y-13),(283+d,y-34),(221-d,y-21)],
               4,ink,(1,.74,.59))
    stroke([(242,131),(242,144),(242,155,263,155,263,144),(263,128)],4)
    for y in (258,195):
        stroke([(250,y),(250,y+9),(256,y+9),(256,y),(250,y)],3)
    stroke([(293,173),(333,199),(373,172),(293,172)],5,ink,(.7,.9,.89))
    stroke([(300,172),(300,122),(366,106),(366,172)],4)
    stroke([(325,138),(325,157),(344,157),(344,138),(325,138)],4)
    # Coastline and a distant boat.
    stroke([(31,112),(69,126),(84,121),(119,141),(162,136),(184,148),(233,137),
            (249,127),(280,130),(323,105),(384,101),(422,77),(436,60),(449,60)],5)
    for x,y in ((84,112),(127,132),(163,124),(213,123),(278,117),(370,90)):
        stroke([(x,y),(x-16,y-16),(x-12,y-24),(x-22,y-35)],3)
    stroke([(37,72),(95,72),(118,62),(169,62),(225,39),(362,39)],4,sea)
    stroke([(404,112),(626,112)],3,sea)
    stroke([(485,145),(572,145),(552,125),(501,125),(485,145)],4)
    stroke([(527,153),(527,222),(488,153),(527,153)],4,sea,(.75,.92,.9))
    stroke([(539,155),(539,200),(564,155),(539,155)],3.5)
    for x,y,w in [(392,148,48),(549,88,58),(467,66,47),(398,40,70),(194,83,42),
                  (523,40,69),(382,173,24),(48,49,35),(441,90,23),(309,66,24)]:
        stroke([(x,y),(x+w,y)],3,sea)


def _grid(c,w,h):
    Q.CGContextBeginPath(c)
    for t in (1/3,2/3):
        Q.CGContextMoveToPoint(c,t*w,0)
        Q.CGContextAddLineToPoint(c,t*w,h)
        Q.CGContextMoveToPoint(c,0,t*h)
        Q.CGContextAddLineToPoint(c,w,t*h)
    path = Q.CGContextCopyPath(c)
    for color,width in ((1.,4.),(.07,1.8)):
        Q.CGContextSetRGBStrokeColor(c,color,color,color,.92)
        Q.CGContextSetLineWidth(c,max(1.,min(w,h)/720)*width)
        Q.CGContextStrokePath(c)
        if color==1.:
            Q.CGContextAddPath(c,path)


def render(c,surface,image,pose,grid=False,alpha=1.):
    """The incoming CTM maps bottom-left tablet points to the destination."""
    Q.CGContextSaveGState(c)
    x,y,w,h = surface.area
    try:
        Q.CGContextClipToRect(c,((x,y),(w,h)))
        Q.CGContextTranslateCTM(c,x+w/2,y+h/2)
        Q.CGContextScaleCTM(c,*surface.scale)
        Q.CGContextRotateCTM(c,-math.radians(surface.turn))
        a,b = surface.size
        cx,cy = surface.center
        Q.CGContextTranslateCTM(c,pose.cx*a-cx,pose.cy*b-cy)
        Q.CGContextScaleCTM(c,-1. if pose.flip else 1.,1.)
        Q.CGContextRotateCTM(c,-math.radians(pose.angle))
        p,q = pose.rect(image.size,surface.size)[2:]
        if pose.angle%180:
            p,q = q,p
        Q.CGContextTranslateCTM(c,-p/2,-q/2)
        if alpha<1.:
            Q.CGContextSetAlpha(c,alpha)
            Q.CGContextBeginTransparencyLayer(c,None)
        try:
            if image.pixels is None:
                Q.CGContextSaveGState(c)
                Q.CGContextScaleCTM(c,p/image.size[0],q/image.size[1])
                if image is street.STORE:
                    street.corner(c)
                else:
                    lighthouse(c)
                Q.CGContextRestoreGState(c)
            else:
                Q.CGContextSetInterpolationQuality(c,Q.kCGInterpolationHigh)
                Q.CGContextDrawImage(c,((0,0),(p,q)),image.pixels)
            if grid:
                _grid(c,p,q)
        finally:
            if alpha<1.:
                Q.CGContextEndTransparencyLayer(c)
    finally:
        Q.CGContextRestoreGState(c)


def guides(c,surface,guide,alpha=1.,unit=1.):
    """Project the root geometry before stroking so 4× focus keeps thin lines."""
    if not guide.mode:
        return
    layers = [[],[],[],[],[]]
    for style,p,q in G.lines(guide,surface.size):
        layers[style].append((surface.project(p),surface.project(q)))
    Q.CGContextSaveGState(c)
    try:
        x,y,w,h = surface.area
        Q.CGContextClipToRect(c,((x,y),(w,h)))
        for i,tone in enumerate(((.08,.32,.80),(.93,.28,.12),(.05,.44,.36),
                                 (.06,.28,.33),(.68,.13,.41))):
            if not layers[i]:
                continue
            width = 1.1 if i<=G.AXIS else 1.75
            if i==G.HORIZON:
                Q.CGContextSetLineDash(c,0.,[7*unit,5*unit],2)
            for ink,thick,fade in (((1.,1.,1.),width+1.6,.72),(tone,width,.88 if i<G.MAIN else 1.)):
                Q.CGContextSetRGBStrokeColor(c,*ink,alpha*fade)
                Q.CGContextSetLineWidth(c,thick*unit)
                Q.CGContextBeginPath(c)
                for p,q in layers[i]:
                    Q.CGContextMoveToPoint(c,*p)
                    Q.CGContextAddLineToPoint(c,*q)
                Q.CGContextStrokePath(c)
    finally:
        Q.CGContextRestoreGState(c)


def composite(c,surface,image,pose,grid,guide,alpha=1.,unit=1.):
    if not guide.alone:
        render(c,surface,image,pose,grid,alpha)
    guides(c,surface,guide,alpha,unit)
