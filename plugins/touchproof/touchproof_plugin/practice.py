"""Three original typesetting examples. Three edits, two edits, then no edits."""
import AppKit as A
import Quartz as Q

from ._chrome import R,box,rgb,text


INK = 0x183934
PAPER = 0xFBF5E4
MINT = 0xAFD9BB
PINE = 0x176258
FIRE = 0xDF5F39


def rect(x,y,w,h,ink,r=0):
    box(R(x,y,w,h),r,rgb(ink))


def label(value,x,y,w,h,size,color=INK,bold=False,align="left"):
    text(value,R(x,y,w,h),size,bold=bold,color=rgb(color),align=align,mono=value[0].isdigit())


def shape(points,ink):
    path = A.NSBezierPath.bezierPath()
    for i,p in enumerate(points):
        (path.lineToPoint_ if i else path.moveToPoint_)(p)
    path.closePath()
    rgb(ink).setFill()
    path.fill()


def sun(x,y,r,ink):
    rgb(ink).setFill()
    A.NSBezierPath.bezierPathWithOvalInRect_(R(x-r,y-r,r*2,r*2)).fill()


def trees(x,y,s,ink):
    for i in (0,1,2):
        base = y+i*44*s
        r = (49-i*9)*s
        shape(((x-r,base),(x,base+94*s),(x+r,base)),ink)
    rect(x-s*4,y-s*23,s*8,s*30,ink)


def scene(edited):
    rect(42,316,616,330,0xF3DDA7)
    sun(533,552,58,0xCF593D if edited else 0xF7AA37)
    shape(((42,316),(42,434),(241,579),(322,506),(395,547),(658,412),(658,316)),MINT)
    shape(((198,548),(241,579),(285,539),(255,546),(238,532),(221,549)),PAPER)
    shape(((42,316),(42,384),(164,470),(364,364),(556,473),(658,441),(658,316)),0x3D9279)
    shape(((42,316),(42,360),(175,408),(323,380),(447,423),(658,383),(658,316)),PINE)
    shape(((240,316),(365,362),(315,379),(386,396),(367,380),(429,359),(359,316)),0xF9EEC3)
    for x,y,s,c in ((85,388,.66,PINE),(143,354,.94,INK),(197,361,.56,INK),
                    (490,366,.47,INK),(531,369,.59,INK),(599,361,1.02,INK)):
        trees(x,y,s,c)
    for x,y,r in ((56,623,4),(74,623,4),(92,623,4)):
        sun(x,y,r,PINE)


def sheet(page,edited):
    rect(0,0,700,900,PAPER)
    rect(42,822,616,2,PINE)
    label("F O R E S T    F A I R      /      山 谷 计 划",42,832,505,43,17,PINE,True)
    label(f"0{page+1}   /   03",530,832,128,43,17,PINE,True,"right")
    if page==0:
        label("山间小集",39,673,405,134,88,INK,True)
        label("11. 09" if edited else "11. 08",413,720,242,72,51,FIRE,True,"right")
        label("山 木   ·   纸 张   ·   日 常",398,677,257,46,19,INK,True,"right")
        scene(edited)
        label("沿着松林，去见手作的人。",42,225,616,77,38,INK,True)
        label("清溪谷  /  南侧草坪" if edited else "清溪谷  /  北侧草坪",44,164,409,48,25,PINE,True)
        label("10:00 — 17:30",439,164,217,48,25,PINE,True,"right")
        label("陶器、木作与手工书，三十个摊位和一场树下音乐会。",44,111,611,45,20,INK)
    elif page==1:
        label("林间一日",39,669,507,135,69,INK,True)
        sun(580,730,52,FIRE)
        trees(580,694,.41,PAPER)
        items = (("10:00","木器小铺","溪边木屋"),("11:30","纸上植物","风铃廊"),
                 ("13:30" if edited else "13:00","手缝一本书","西侧长桌"),
                 ("15:00","松针印染","小木桥" if edited else "溪石滩"),
                 ("16:30","树下音乐会","林间舞台"))
        for i,(tm,title,spot) in enumerate(items):
            y = 552-104*i
            rect(42,y+92,616,2,0xBFCFB8)
            label(tm,42,y+2,145,86,30,PINE,True)
            label(title,211,y+2,273,86,27,INK,True)
            label(spot,466,y+2,190,86,22,INK,False,"right")
    else:
        label("来访小记",39,669,507,135,69,INK,True)
        scene(False)
        label("留下脚印，带走自己的物品。",42,220,616,78,33,INK,True)
        label("请带上水杯、布袋和一件挡风外套。",44,164,602,48,22,PINE,True)
        label("小路只供步行，请在山谷入口停放自行车。",44,111,611,45,20,INK)
    rect(42,85,616,2,PINE)
    label("山 谷 计 划     /     纸 上 小 刊",42,27,385,46,16,PINE,True)
    label("TOUCHPROOF    •    练习稿",392,27,266,46,16,PINE,True,"right")


def draw(ctx,index,side):
    A.NSGraphicsContext.saveGraphicsState()
    try:
        A.NSGraphicsContext.setCurrentContext_(
            A.NSGraphicsContext.graphicsContextWithCGContext_flipped_(ctx,False))
        sheet(index,bool(side))
    finally:
        A.NSGraphicsContext.restoreGraphicsState()
