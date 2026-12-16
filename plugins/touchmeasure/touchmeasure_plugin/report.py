"""Vector-only A4 measurement report. No screen, window, or source image access."""
import math
import os
from pathlib import Path
import stat
import tempfile

import AppKit as A
import Quartz as Q

from . import geometry as G
from . import session as S
from . import paint as P
from . import paper as D
from ._chrome import R,rgb,box,text

INK,SUB,GREEN,LINE = 0x142D36,0x465F66,0x086956,0xCFDEDF
WHITE,TINT,PALE = 0xFFFFFF,0xEFF7F5,0xF3F6F8
MAX_BYTES = 16*1024*1024


def label(value,x,y,w,h,size=10,ink=INK,*,heavy=False,align="left"):
    text(value,R(x,y,w,h),size,color=rgb(ink),bold=heavy,align=align,mono=True)


def _fit(pts,rect):
    xs,ys = zip(*pts)
    x0,y0 = min(xs),min(ys)
    w,h = max(xs)-x0,max(ys)-y0
    x,y,r,t = rect
    k = min(r/(w or 1.e-20),t/(h or 1.e-20))
    return tuple((x+(r-w*k)*.5+(a-x0)*k,y+(t-h*k)*.5+(b-y0)*k) for a,b in pts)


def _shape(item,pts,*,tiny=False):
    color = P.CODES[item.kind]
    if item.kind=="angle" and not tiny:
        P.sector(pts,color)
    P.line(pts,rgb(color),1.35 if tiny else 1.65,item.kind=="area",
           rgb(color,.12) if item.kind=="area" else None)
    if not tiny:
        for p in pts:
            P.dot(p,1.9,rgb(color))
    segmented = item.kind in ("path","area")
    if segmented:
        a,b = pts[:2]
        d = math.dist(a,b)
        if d>=11:
            u,v = (b[0]-a[0])/d,(b[1]-a[1])/d
            x,y = a[0]+(b[0]-a[0])*.59,a[1]+(b[1]-a[1])*.59
            l = 2.1 if tiny else 3.2
            P.line(((x-l*u-l*v,y-l*v+l*u),(x,y),(x-l*u+l*v,y-l*v-l*u)),
                   rgb(color),1.2 if tiny else 1.55)
    P.dot(pts[0],2.85 if tiny else 3.3,rgb(WHITE))
    P.dot(pts[0],2.05 if tiny else 2.45,rgb(0xC3540B if segmented else color))


def _diagram(rows,scale,size,rect,title,front,mini=False):
    x,y,w,h = rect
    plane = scale if isinstance(scale,G.Plane) else None
    dims = (plane.width,plane.height) if front else size
    box(R(*rect),10,rgb(PALE if mini else TINT))
    label(title,x+13,y+h-31,w-26,22,10.5,GREEN,heavy=True)
    ox,oy,k = S.frame(dims,(w-54,h-69))
    t = x+27+ox,y+22+oy,k
    def convert(pts):
        coords = plane.points(pts) if front else pts
        return tuple(S.project(p,t) for p in coords)
    if plane:
        P.line(convert(plane.corners),rgb(0x6C9D93),1.1,True,rgb(WHITE))
        for edge in plane.guide():
            P.line(convert(edge),rgb(0xD7E7E2),.7)
    else:
        box(R(t[0],t[1],dims[0]*k,dims[1]*k),1,rgb(WHITE),rgb(LINE))
    anchors = []
    for r in rows:
        item = r.item
        pts = convert(item.points)
        _shape(item,pts,tiny=mini)
        anchors.append(pts[0])
    if mini:
        return
    locs = D.badges(anchors,(x+3,y+3,w-6,h-34))
    for (u,v),p,r in zip(locs,anchors,rows):
        color = P.CODES[r.item.kind]
        P.line((p,(u,v)),rgb(color),.85)
    for (u,v),r in zip(locs,rows):
        color = P.CODES[r.item.kind]
        box(R(u-11,v-8,22,16),6,rgb(color))
        label(str(r.item.no),u-10,v-8,20,16,9 if r.item.no<100 else 7,WHITE,heavy=True,align="center")


def _entry(r,scale,top):
    a = r.item
    color = P.CODES[a.kind]
    box(R(32,top-.5,531,.6),0,rgb(LINE))
    pts = _fit(G.measured(a.points,scale),(83,top-41,59,29))
    _shape(a,pts,tiny=True)
    label(f"#{a.no}",33,top-43,48,34,12,color,heavy=True)
    base = bool(scale and scale.no==a.no)
    kind = G.KINDS[a.kind]+("    ·    定标基准" if base else "")
    label(kind,165,top-31,166,25,13,INK,heavy=True)
    extra = r.extra or (f"共 {len(r.sides)} 段" if r.sides else
                         "两边的较小夹角" if a.kind=="angle" else "两点间距离")
    label(extra,165,top-47,192,19,10,SUB)
    label(r.main,340,top-44,222,35,15 if len(r.main)>16 else 17,color,heavy=True,align="right")
    unit = scale.unit if scale else "pt"
    for i,distance in enumerate(r.sides):
        col,row = i%D.COLS,i//D.COLS
        left,bottom = 33+134*col,top-50-(row+1)*D.STEP
        box(R(left,bottom,127,17),3,rgb(PALE))
        label(f"{i+1:02}",left+6,bottom,18,17,8.5,SUB,heavy=True)
        label(distance+" "+unit,left+23,bottom,97,17,9.3,INK,align="right")


def _page(rows,scale,size,source,count,totals,number,pages):
    box(R(0,0,*D.SIZE),0,rgb(WHITE))
    box(R(32,784,5,26),2,rgb(GREEN))
    label("图上测量单",46,778,205,38,23,INK,heavy=True)
    label("TOUCHMEASURE",387,788,176,26,11,GREEN,heavy=True,align="right")
    label(source,369,768,194,21,10,SUB,align="right")
    label(D.legend(scale),33,754,515,22,10,SUB)
    box(R(32,679,531,63),9,rgb(INK))
    for i,(heading,val) in enumerate(zip(("全部记录","线段与折线合计","面积合计"),(str(count)+" 项",*totals))):
        x = (48,175,369)[i]
        if i:
            box(R(x-16,694,.65,33),0,rgb(0x538283))
        label(heading,x,715,160,18,9.5,0xB1D9D1)
        label(val,x,686,177,30,14 if len(val)>13 else 17,WHITE,heavy=True)
    if isinstance(scale,G.Plane):
        _diagram(rows,scale,size,(32,409,327,257),"正视图    /    本页测点",True)
        _diagram(rows,scale,size,(369,409,194,257),"原始测点",False,True)
    else:
        _diagram(rows,scale,size,(32,409,531,257),"本页测点    /    原始位置",False)
    label("测量明细",33,375,174,29,13,INK,heavy=True)
    label("折线和面积从橙点起算，分段按落点顺序排列。",211,376,352,27,9.5,SUB,align="right")
    y = D.TOP
    for r in rows:
        _entry(r,scale,y)
        y -= r.height
    box(R(32,53,531,.8),0,rgb(LINE))
    label("合计按原值计算，不含定标基准。面积重叠部分重复计算。",32,31,455,18,9,SUB)
    label("只含测点与计算结果。图形为示意，估算结果请对照原图复核。",32,16,455,18,9,SUB)
    label(f"{number}   /   {pages}",470,15,92,35,11,GREEN,heavy=True,align="right")


def _identity(path):
    if path.suffix.lower()!=".pdf":
        raise ValueError("请选择 PDF 文件名。")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请选择普通 PDF 文件。")
    return (info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size)


def _write(temp,pages,scale,size,source,items):
    url = A.NSURL.fileURLWithPath_(str(temp))
    sink = Q.CGDataConsumerCreateWithURL(url)
    ctx = Q.CGPDFContextCreate(sink,Q.CGRectMake(0,0,*D.SIZE),None) if sink else None
    if not ctx:
        raise OSError("无法创建测量单。")
    try:
        totals = D.totals(items,scale)
        for i,rows in enumerate(pages):
            Q.CGContextBeginPage(ctx,Q.CGRectMake(0,0,*D.SIZE))
            A.NSGraphicsContext.saveGraphicsState()
            try:
                gc = A.NSGraphicsContext.graphicsContextWithCGContext_flipped_(ctx,False)
                A.NSGraphicsContext.setCurrentContext_(gc)
                _page(rows,scale,size,source,len(items),totals,i+1,len(pages))
            finally:
                A.NSGraphicsContext.restoreGraphicsState()
                Q.CGContextEndPage(ctx)
    finally:
        Q.CGPDFContextClose(ctx)


def save(path,plan,practice=False):
    """Replace only after all pages are readable and the selected target is unchanged."""
    path = Path(path).absolute()
    target = _identity(path)
    items,scale = plan.items,plan.scale
    pages = D.paginate(items,scale)
    fd,name = tempfile.mkstemp(prefix=".mipad-measure-",suffix=".pdf",dir=path.parent)
    os.close(fd)
    temp = Path(name)
    try:
        _write(temp,pages,scale,plan.size,"内置练习" if practice else "平板记录",items)
        if not 0<temp.stat().st_size<=MAX_BYTES:
            raise ValueError("测量单大小异常，原文件已保留。")
        pdf = Q.CGPDFDocumentCreateWithURL(A.NSURL.fileURLWithPath_(str(temp)))
        if not pdf or Q.CGPDFDocumentGetNumberOfPages(pdf)!=len(pages):
            raise ValueError("测量单页数异常，原文件已保留。")
        for i in range(1,len(pages)+1):
            page = Q.CGPDFDocumentGetPage(pdf,i)
            if not page or tuple(Q.CGPDFPageGetBoxRect(page,Q.kCGPDFMediaBox).size)!=D.SIZE:
                raise ValueError("测量单页面异常，原文件已保留。")
        if _identity(path)!=target:
            raise ValueError("目标文件发生变化，请另存。")
        os.replace(temp,path)
        return len(pages)
    finally:
        temp.unlink(missing_ok=True)


def choose(practice):
    panel = A.NSSavePanel.savePanel()
    panel.setAllowedFileTypes_(["pdf"])
    panel.setNameFieldStringValue_("量尺练习.pdf" if practice else "平板测量单.pdf")
    panel.setMessage_("保存所有测点图、定标、结果和分段明细。不含底图。")
    if panel.runModal()==A.NSModalResponseOK:
        url = panel.URL()
        if url and url.isFileURL():
            return str(url.path())
