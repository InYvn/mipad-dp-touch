"""Original practice material. All graphics are vector paths and system text."""
import AppKit as A
from . import _chrome as C

R, P, box, rgb, text = C.R, C.P, C.box, C.rgb, C.text
INK = 0x193650
TEAL = 0x0B7777
CORAL = 0xE26237


def path(points, color, width=None):
    line = A.NSBezierPath.bezierPath()
    line.moveToPoint_(P(*points[0]))
    for p in points[1:]:
        line.lineToPoint_(P(*p))
    if width:
        color.setStroke()
        line.setLineWidth_(width)
        line.stroke()
    else:
        line.closePath()
        color.setFill()
        line.fill()


def spot(x, y, r, color):
    color.setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r, y-r, r*2, r*2)).fill()


def island(x, y, size, color):
    def points(vertices):
        return [(x+u*size, y+v*size) for u,v in vertices]
    path(points([(-1,0),(-.8,.16),(-.5,.21),(-.32,.38),(-.18,.4),(.03,.35),(.16,.25),
                 (.38,.24),(.72,.11),(1,0)]), color)
    path(points([(-1,0),(-.6,-.03),(.4,-.015),(1,0)]),rgb(0xFDF8EA))


def drawing():
    box(R(0,0,1000,620),0,rgb(0xFFFCF4))
    box(R(0,355,1000,265),0,rgb(0xC4E8F0))
    spot(814,520,54,rgb(0xFFBD62))
    island(886,430,196,rgb(0x68ADAE))
    island(652,408,128,rgb(0x88C8C0))
    island(795,405,107,rgb(0x35797A))
    box(R(0,355,1000,50),0,rgb(0x4FAABA))
    for x,y,length in [(723,391,60),(182,375,120),(842,377,60),(321,387,48),(82,387,53),
                       (904,392,74),(460,373,100),(636,385,38),(794,384,40)]:
        box(R(x,y,length,3),1.5,rgb(0xCEFAF8,.75))
    box(R(490,423,77,23),3,rgb(0xFCFDF2))
    box(R(499,444,46,14),2,rgb(INK))
    for x in (502,519,536,553):
        box(R(x,431,10,9),2,rgb(0x32809B))
    path([(465,426),(584,426),(566,401),(478,401)],rgb(INK))
    box(R(477,408,96,6),2,rgb(CORAL))
    path([(542,459),(542,490)],rgb(INK),3)
    path([(542,489),(520,482),(542,476)],rgb(CORAL))
    for x,y in [(594,525),(624,542),(663,519)]:
        path([(x-10,y+5),(x,y),(x+10,y+6)],rgb(INK),2.5)
    text("晴屿航线",R(47,478,420,86),68,bold=True,color=rgb(INK))
    text("岛屿慢游    /    周末渡船时刻表",R(50,434,415,45),26,color=rgb(INK))
    text("练习稿   01",R(50,558,226,36),18,bold=True,color=rgb(TEAL))

    text("东港往返",R(50,276,228,60),34,bold=True,color=rgb(INK))
    text("示例数据",R(739,280,211,46),20,align="right",color=rgb(0x587380))
    box(R(50,225,900,49),8,rgb(0xE7F2EF))
    columns = ((75,146),(234,137),(387,137),(543,151),(728,194))
    head = ("班次","东港出发","晴屿到达","晴屿返回","停靠站")
    data = (("A  01","08:30","09:10","10:15","白沙湾"),
            ("A  02","11:20","12:15","13:45","白沙湾、灯塔"),
            ("A  03","15:00","15:40","17:30","白沙湾"))
    for i, row in enumerate((head,*data)):
        y = (225,164,98,32)[i]
        if i == 2:
            box(R(50,y-5,900,59),8,rgb(0xFFEACE))
        for j,(title,(x,w)) in enumerate(zip(row,columns)):
            color = TEAL if not i else (0xAE481A if i == 2 and j == 1 else INK)
            text(title,R(x,y,w,49),20 if not i else 24,bold=(not i or i==2),
                 color=rgb(color),mono=bool(i and j<4))


def draw(rect):
    x,y,w,h = rect
    A.NSGraphicsContext.saveGraphicsState()
    try:
        t = A.NSAffineTransform.transform()
        t.translateXBy_yBy_(x,y)
        t.scaleXBy_yBy_(w/1000,h/620)
        t.concat()
        A.NSRectClip(R(0,0,1000,620))
        drawing()
    finally:
        A.NSGraphicsContext.restoreGraphicsState()
