"""Rebuild the bundled fictional practice PDF. Build tool only, never imported by the app."""
import argparse
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

W, H = 1280, 720
PAPER, INK, SEA = "#F8F3E7", "#112F38", "#087C82"
SKY, FOAM, SUN, POP = "#ACDEDE", "#E0F2E8", "#F5BB53", "#F05635"


def draw(output, font):
    pdfmetrics.registerFont(TTFont("NotoSC", str(font)))
    c = Canvas(str(output), pagesize=(W,H), pageCompression=1, invariant=1)
    c.setTitle("沿海慢行 · TouchStage")
    c.setAuthor("Mipad DP Touch")
    c.setCreator("TouchStage")
    def fill(color):
        c.setFillColor(HexColor(color))
    def rect(x,y,w,h,color,r=0):
        fill(color)
        c.roundRect(x,y,w,h,r,fill=1,stroke=0)
    def circle(x,y,r,color):
        fill(color)
        c.circle(x,y,r,fill=1,stroke=0)
    def label(x,y,s,size,color=INK,weight=.016,face="NotoSC",align="left"):
        c.saveState()
        if align=="center":
            x-=pdfmetrics.stringWidth(s,face,size)/2
        t = c.beginText(x,y)
        t.setFont(face,size)
        fill(color)
        c.setStrokeColor(HexColor(color))
        c.setLineJoin(1)
        c.setLineWidth(weight*size)
        if weight:
            t.setTextRenderMode(2)
        t.textLine(s)
        c.drawText(t)
        c.restoreState()
    def english(x,y,s,size,color=INK):
        label(x,y,s,size,color,.018)
    def path(points,color,width=0,closed=True):
        p=c.beginPath()
        p.moveTo(*points[0])
        for pt in points[1:]:
            if len(pt)==2:
                p.lineTo(*pt)
            else:
                p.curveTo(*pt)
        if closed:
            p.close()
        fill(color)
        c.setStrokeColor(HexColor(color))
        c.setLineWidth(width)
        c.drawPath(p,fill=int(not width),stroke=int(bool(width)))
    def bird(x,y,k=1):
        c.saveState()
        c.translate(x,y)
        c.scale(k,k)
        path([(-20,6),(-10,8,-3,4,0,0),(5,8,11,12,21,11)],INK,3,False)
        c.restoreState()
    def lighthouse(x,y,k):
        c.saveState()
        c.translate(x,y)
        c.scale(k,k)
        path([(-47,0),(-26,206),(26,206),(47,0)],PAPER)
        for yy,w in ((35,43),(117,35)):
            path([(-w,yy),(-w+4,yy+39),(w-4,yy+39),(w,yy)],POP)
        rect(-38,203,76,12,INK,1)
        rect(-22,215,44,36,PAPER)
        rect(-8,215,16,28,SUN)
        for xx in (-22,18):
            rect(xx,215,4,38,INK)
        path([(-34,249),(0,278),(34,249)],POP)
        rect(-3,272,6,18,INK)
        circle(0,292,4,INK)
        rect(-10,0,20,27,INK,2)
        rect(-6,167,12,19,INK,2)
        rect(-6,85,12,19,INK,2)
        c.restoreState()
    def waves(y, x=0, right=1280, color=FOAM):
        for r in range(5):
            for i in range(x+(r%3)*68,right-85,201):
                rect(i,y-r*22,83 if r%2 else 45,3,color,1.5)
    def stamp(num):
        rect(67,630,42,32,INK,7)
        english(78,640,"%02d"%num,15,PAPER)
        english(129,639,"TOUCHSTAGE   /   FIELD NOTES",16)
    def foil(x,y):
        path([(x-18,y),(x+20,y),(x+11,y-8),(x-10,y-8)],INK)
        path([(x-1,y+3),(x-1,y+41),(x-19,y+3)],PAPER)
        path([(x+3,y+3),(x+3,y+31),(x+17,y+3)],POP)

    # 1 · Cover, the coast arcs below the heading.
    rect(0,0,W,H,PAPER)
    circle(940,329,322,SKY)
    circle(975,430,130,SUN)
    bird(780,500)
    bird(835,545,.7)
    bird(1080,588,1.1)
    rect(0,0,W,243,SEA)
    path([(0,290),(158,314,344,211,565,241),(829,293,927,276,1280,313),(1280,0),(0,0)],SEA)
    waves(200)
    foil(509,225)
    foil(675,131)
    lighthouse(1061,270,1.03)
    path([(735,0),(891,101),(925,186),(1005,275),(1111,275),(1149,247),(1280,240),(1280,0)],INK)
    path([(923,186),(1005,281),(1108,281),(1170,255),(1280,265),(1280,221),(1110,243),(1011,241)],"#3B9C82")
    stamp(1)
    label(65,455,"沿海慢行",96,INK,.018)
    label(72,383,"沿着海风，走到灯塔。",31,INK,.010)
    label(73,333,"用激光笔找出海面上的两艘小船。",21,SEA,.004)
    english(71,53,"01   /   03",18,PAPER)
    c.showPage()

    # 2 · A stylized route with several distinct targets for the highlighter.
    rect(0,0,W,H,PAPER)
    stamp(2)
    label(64,510,"哪一段离海最近？",60,INK,.018)
    label(68,451,"用画笔连起三个站点，再圈出你最想停留的地方。",23,INK,.003)
    path([(0,305),(190,450,315,123,532,220),(830,364,884,70,1030,265),
          (1152,423,1215,392,1280,365),(1280,0),(0,0)],SKY)
    path([(0,260),(200,394,310,79,533,178),(815,314,897,44,1062,222),
          (1163,350,1209,341,1280,321),(1280,0),(0,0)],SEA)
    waves(114,197,680)
    waves(117,840,1265)
    labels=[(203,329,"白帆湾"),(612,268,"潮汐桥"),(938,355,"望海灯塔")]
    for i,(x,y,name) in enumerate(labels,1):
        circle(x,y,28,PAPER)
        circle(x,y,21,INK)
        label(x,y-7,str(i),20,PAPER,0,"NotoSC","center")
        label(x+38,y-8,name,24)
    circle(1160,480,88,SUN)
    lighthouse(1170,406,.72)
    path([(1119,397),(1140,411),(1199,411),(1253,391),(1280,392),(1280,364),
          (1233,379,1180,386,1126,361),(1150,387)],INK)
    bird(938,528,.9)
    bird(845,490,.5)
    foil(213,165)
    foil(806,98)
    english(71,53,"02   /   03",18,PAPER)
    c.showPage()

    # 3 · Two original postcards, a natural spotlight and comparison exercise.
    rect(0,0,W,H,PAPER)
    stamp(3)
    label(64,515,"选一张海边明信片",60,INK,.018)
    label(68,461,"按住聚光灯比较两处景色，再用箭头标出你的选择。",23,INK,.003)
    for i,x in enumerate((70,660)):
        c.saveState()
        c.translate(x,142)
        clip=c.beginPath()
        clip.roundRect(0,0,549,265,19)
        c.clipPath(clip,stroke=0,fill=0)
        rect(0,0,549,265,SKY if not i else "#F9B88D")
        circle(146 if not i else 370,157,66,SUN if not i else POP)
        rect(0,0,549,95,SEA if not i else "#324F65")
        waves(81,26,530,FOAM if not i else "#F5CF9C")
        if not i:
            bird(310,185,.8)
            bird(352,214,.5)
            foil(223,80)
            foil(380,71)
            path([(0,0),(85,47),(160,32),(211,0)],INK)
        else:
            bird(256,180,.65)
            lighthouse(106,88,.53)
            path([(0,113),(94,92),(153,91),(236,41),(336,0),(0,0)],INK)
        c.restoreState()
    label(70,91,"A    白帆湾的清晨",25)
    label(660,91,"B    灯塔下的黄昏",25)
    english(1124,53,"03   /   03",18,SEA)
    c.showPage()
    c.save()


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--font",type=Path,required=True,help="Noto Sans SC TrueType")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    draw(args.output, args.font)
