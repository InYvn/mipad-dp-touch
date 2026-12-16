"""An original two-point corner shop for practicing line extension, 900 × 600."""
import Quartz as Q

from .reference import Image


STORE = Image(None,(900,600),"街角练习")
INK = (.095,.225,.29)
BLUE = (.12,.47,.51)
SEA = (.65,.85,.82)
MIST = (.82,.92,.89)
PAPER = (1.,.977,.90)
SAND = (.96,.88,.72)
SUN = (.95,.37,.21)
LEFT,RIGHT,HORIZON = -198,1116,342
POST = 416
BASE,ROOF = 86,503


def at(vp,x,y):
    return x,HORIZON+(y-HORIZON)*(x-vp)/(POST-vp)


def corner(c):
    Q.CGContextSetLineJoin(c,Q.kCGLineJoinRound)
    Q.CGContextSetLineCap(c,Q.kCGLineCapRound)
    def path(points,width=3,fill=None,stroke=INK):
        Q.CGContextBeginPath(c)
        Q.CGContextMoveToPoint(c,*points[0])
        for q in points[1:]:
            Q.CGContextAddLineToPoint(c,*q)
        Q.CGContextSetRGBStrokeColor(c,*stroke,1.)
        Q.CGContextSetLineWidth(c,width)
        if fill:
            Q.CGContextClosePath(c)
            Q.CGContextSetRGBFillColor(c,*fill,1.)
        Q.CGContextDrawPath(c,Q.kCGPathFillStroke if fill else Q.kCGPathStroke)
    def circle(x,y,r,fill,stroke=INK):
        Q.CGContextSetRGBFillColor(c,*fill,1.)
        Q.CGContextSetRGBStrokeColor(c,*stroke,1.)
        Q.CGContextSetLineWidth(c,2.6)
        rect = ((x-r,y-r),(2*r,2*r))
        Q.CGContextFillEllipseInRect(c,rect)
        Q.CGContextStrokeEllipseInRect(c,rect)
    def panel(vp,a,b,low,high,fill,width=3):
        path([at(vp,x,y) for x,y in ((a,low),(a,high),(b,high),(b,low))],width,fill)
    def beam(vp,a,b,y,width=2):
        path([at(vp,a,y),at(vp,b,y)],width)

    circle(719,491,57,(1.,.77,.39),(1.,.77,.39))
    path([(66,482),(111,482),(118,499),(135,504),(148,501),(164,484),(206,484)],3,None,BLUE)
    path([(107,465),(155,465)],2,None,BLUE)
    for x,y in ((575,537),(624,508),(653,552)):
        path([(x-12,y+5),(x,y),(x+14,y+7)],3,None,BLUE)
    # Cobblestones and the continuous curb use the same two horizontal points.
    for v,end in ((LEFT,36),(RIGHT,870)):
        for y in (34,45,73):
            beam(v,POST,end,y,3 if y==45 else 2)
    for x in range(72,840,56):
        v = LEFT if x<POST else RIGHT
        path([at(v,x,45),at(v,x,73)],1.5)
    for v,end,light in ((LEFT,108,PAPER),(RIGHT,788,SAND)):
        sign = 1 if end>POST else -1
        panel(v,POST,end,BASE,ROOF,light,5)
        panel(v,POST,end,BASE,BASE+18,BLUE)
        panel(v,POST,end,ROOF-97,ROOF-84,SEA)
        panel(v,POST,end,ROOF-5,ROOF+17,INK)
        beam(v,POST,end,ROOF-21)
        for a in range(POST+sign*24,end-sign*30,sign*53):
            f = a+sign*33
            panel(v,a,f,ROOF-72,ROOF-35,MIST,2.5)
            beam(v,a,f,ROOF-52,1.7)
        if v==LEFT:
            panes = ((130,257),(271,386))
        else:
            panes = ((449,541),(556,636),(649,715),(725,775))
        for i,(a,b) in enumerate(panes):
            bottom = 107 if v==LEFT and i==1 else 159
            panel(v,a,b,bottom,352,BLUE)
            panel(v,a+6,b-6,bottom+9,339,MIST if i%2 else SEA,2.3)
            beam(v,a,b,293,3.5)
            u = (a+b)*.5
            path([at(v,u,bottom+9),at(v,u,339)],2.4)
            for dx in (0,11):
                path([at(v,a+12+dx,237),at(v,a+30+dx,267)],2,None,PAPER)
            if bottom==107:
                panel(v,a+9,b-9,118,173,PAPER)
                circle(*at(v,b-15,202),4,INK)
        # Alternating fabric stripes on the awning.
        for n in range(10):
            a = POST+(end-POST)*n/10
            b = POST+(end-POST)*(n+1)/10
            tone = SUN if n%2==0 else PAPER
            panel(v,a,b,327,384,tone,2.1)
            panel(v,a,b,309,327,tone,2.1)
        beam(v,POST,end,384,3.5)
    path([(POST,BASE),(POST,ROOF)],4)
    for x,y,r in ((94,210,26),(806,219,34),(762,190,17)):
        for dx,dy in ((-1,1.1),(.1,1.5),(1,1.2)):
            p = x+dx*r*.55,y+dy*r
            circle(*p,.61*r,BLUE if dx<0 else SEA)
            path([(x,y),p],2.2)
        path([(x-r*.8,y),(x+r*.8,y),(x+r*.47,y-r),(x-r*.47,y-r)],3,SUN)
