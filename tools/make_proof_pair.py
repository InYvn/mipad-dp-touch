#!/usr/bin/env python3
"""Two original, locally drawn practice booklets with known insertions and edits."""
import argparse
from pathlib import Path
import tempfile

import AppKit as A
import Quartz as Q

from preview_test_support import plugin


FILES = ("沿江漫步-A.pdf","沿江漫步-B.pdf")
LISTS = (("cover","trip","bridge","path","plant","end"),
         ("cover","ferry","trip","path","plant","stamp","end"))
EXPECTED = ((0,0),(None,1),(1,2),(2,None),(3,3),(4,4),(None,5),(5,6))
INK,TEAL,SAND,SEA,SUN,SKY,WHITE = 0x12364D,0x0D7071,0xFFFAEB,0x7FC4BC,0xF3714C,0xC3E6E8,0xFFFFFF


def page(p,key,b):
    rect,label,circle,shape = p.rect,p.label,p.sun,p.shape
    def h1(title):
        label(title,45,679,616,111,62,INK,True)
    def footer(caption):
        rect(46,91,608,2,INK)
        label(caption,46,28,400,54,18,INK,True)
        label("沿江漫步     /     练习册",430,28,223,54,17,INK,True,"right")
    def sail(x,y,h,c):
        shape(((x,y),(x+.39*h,y),(x+.39*h,y+h)),c)
        shape(((x+.45*h,y),(x+.86*h,y),(x+.45*h,y+.7*h)),c)
        shape(((x-.065*h,y-.06*h),(x+.91*h,y-.06*h),(x+.73*h,y-.205*h),(x+.08*h,y-.205*h)),c)
    def branch(x,y,scale,c):
        rect(x,y,5*scale,155*scale,c)
        for i in range(4):
            dy = y+i*30*scale
            direction = -1 if i%2 else 1
            shape(((x,dy),(x+direction*51*scale,dy+21*scale),
                   (x+direction*68*scale,dy+58*scale),(x+direction*24*scale,dy+44*scale)),c)
    rect(0,0,700,900,SAND)
    label("R I V E R    W A L K      /      慢 游 手 册",46,821,584,51,18,TEAL,True)
    rect(46,810,608,2,INK)
    if key=="cover":
        label("沿江漫步",41,633,603,162,90,INK,True)
        label("从旧码头走到芦苇滩",48,574,556,61,31,TEAL,True)
        rect(46,145,608,394,SKY)
        circle(482,401,94,SUN)
        shape(((46,239),(46,343),(178,408),(336,288),(450,342),(654,308),(654,221)),TEAL)
        rect(46,145,608,133,INK)
        sail(192,267,194,SAND)
        for x,y,w in ((422,225,119),(492,187,83),(76,201,116)):
            rect(x,y,w,5,SEA)
        footer("10. 25    周日" if b else "10. 24    周六")
    elif key=="trip":
        h1("半日行程")
        rows = (("08:30","钟楼下集合","南门" if b else "西门"),
                ("09:10","古渡看船","旧码头"),("10:20" if b else "10:00","走过石桥","东堤"),
                ("11:15","观察水鸟","观景台"),("12:00","沿岸野餐","芦苇滩"))
        for i,(t,name,place) in enumerate(rows):
            y = 557-i*99
            rect(46,y+75,608,1,SEA)
            label(t,46,y,150,76,36,SUN,True)
            label(name,219,y,267,76,26,INK,True)
            label(place,453,y,198,76,22,TEAL,False,"right")
        footer("行前留半小时整理装备")
    elif key=="bridge":
        rect(0,0,700,900,INK)
        label("石桥剪影",62,707,580,104,61,SAND,True)
        label("在桥面上找一找拱形的影子。",65,625,551,63,24,SKY)
        circle(520,514,40,SUN)
        rect(61,292,578,144,SAND)
        for x in (168,350,532):
            circle(x,301,78,INK)
        rect(0,0,700,289,TEAL)
        for x in (168,350,532):
            circle(x,276,78,SEA)
        rect(0,275,700,14,TEAL)
        label("写生小课   /   练习册",65,52,560,47,19,SAND,True)
    elif key=="path":
        h1("沿着水走")
        for i,(x,y) in enumerate(((103,570),(343,503),(252,344),(491,225))):
            if i:
                a,d = previous
                strip = ((a-10,d),(a+10,d),(x+10,y),(x-10,y))
                shape(strip,SEA)
            previous = x,y
        for i,(x,y,labeltext) in enumerate(((103,570,"起点"),(343,503,"旧码头"),
                                            (252,344,"石桥"),(491,225,"芦苇滩"))):
            circle(x,y,33,SUN if i==3 else INK)
            label(str(i+1),x-30,y-20,60,40,24,SAND,True,"center")
            label(labeltext,x+46,y-19,137,38,22,INK,True)
        footer("路线示意图    ·    不按比例绘制")
    elif key=="plant":
        h1("岸边手记")
        rect(46,306,282,305,TEAL,16)
        rect(349,306,305,305,SKY,16)
        branch(181,350,1.35,SAND)
        for n in range(6):
            x = 396+n*42
            h = 123+n%3*35
            rect(x,351,4,h,TEAL)
            rect(x-6,328+h,16,61,SUN,8)
        label("柳枝",47,213,280,75,34,INK,True)
        label("香蒲" if b else "芦苇",352,213,280,75,34,INK,True)
        label("把你看到的轮廓画在随身的小本子上。",48,120,582,80,22,TEAL)
        footer("观察练习")
    elif key=="ferry":
        rect(0,0,700,900,SEA)
        rect(54,66,592,768,SAND,28)
        rect(90,530,520,254,TEAL,17)
        sail(252,614,142,WHITE)
        label("渡口通行券",98,366,510,125,52,INK,True,"center")
        label("F E R R Y    P A S S     /     仅供练习",90,306,520,68,19,INK,True,"center")
        for k in range(12):
            rect(97+43*k,267,28,3,TEAL)
        label("单程",105,128,186,96,37,SUN,True)
        label("NO.   023",343,128,244,96,31,INK,True,"right")
    elif key=="stamp":
        h1("集章留念")
        for i,(x,y,c) in enumerate(((190,502,INK),(507,502,SUN),(190,234,TEAL),(507,234,SEA))):
            circle(x,y,105,c)
            circle(x,y,98,SAND)
            circle(x,y,90,c)
            if i==1:
                sail(x-39,y-28,89,SAND)
            elif i==2:
                branch(x,y-52,.71,SAND)
            elif i==3:
                circle(x,y+8,37,SAND)
                rect(x-55,y-28,110,9,c)
            else:
                label("江",x-65,y-66,130,132,66,SAND,True,"center")
        footer("带走一枚纪念章")
    else:
        label("下次见",47,427,564,140,78,INK,True)
        label("带走随身物品，把江风留给后来的人。",49,340,606,76,26,TEAL)
        circle(570,210,35,SUN)
        footer("回程    /    练习结束")


def make(folder,mod,side):
    target = folder/FILES[side]
    consumer = Q.CGDataConsumerCreateWithURL(A.NSURL.fileURLWithPath_(str(target)))
    media = Q.CGRectMake(0,0,700,900)
    ctx = Q.CGPDFContextCreate(consumer,media,{Q.kCGPDFContextTitle:"沿江漫步 · 配页练习"})
    if not ctx:
        raise ValueError("无法生成练习文件")
    try:
        for key in LISTS[side]:
            Q.CGContextBeginPage(ctx,media)
            A.NSGraphicsContext.saveGraphicsState()
            try:
                A.NSGraphicsContext.setCurrentContext_(
                    A.NSGraphicsContext.graphicsContextWithCGContext_flipped_(ctx,False))
                page(mod.S.practice,key,side)
            finally:
                A.NSGraphicsContext.restoreGraphicsState()
                Q.CGContextEndPage(ctx)
    finally:
        Q.CGPDFContextClose(ctx)
    return target


def demo(mod,folder):
    return mod.P.Session(tuple(mod.S.read(str(folder/f)) for f in FILES))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,default=Path("build/proof-pair"))
    directory = parser.parse_args().out
    directory.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as root:
        mod = plugin("touchproof",root)
        for side in (0,1):
            print(make(directory,mod,side))
        session = demo(mod,directory)
        job = mod.Align.M.Job(session)
        while not job.ready:
            job.step(session)
        print(job.rows,job.summary)
        for row in job.scores:
            print(row)
        assert job.rows==EXPECTED
