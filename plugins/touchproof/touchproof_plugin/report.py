"""Write a paired review report. Embed raster crops, not clipped source pages."""
import math
import os
from pathlib import Path
import stat
import tempfile

import AppKit as A
import Quartz as Q

from ._chrome import R,box,rgb,text
from . import pair as P
from . import review as Rv
from .compare import FORMAT


SIZE = (595,842)
INK,DIM,LINE = 0x21233B,0x586177,0xDCE1EB
PAPER,PLUM = 0xF5F6FA,0x66359A
MAX_OUTPUT = 128*1024*1024


def destination(path,docs,extension):
    if path.is_symlink() or path.suffix.lower()!=extension:
        raise ValueError("请使用新的文件名与正确的扩展名。")
    for d in docs:
        if d.source:
            src = Path(d.source)
            if src.resolve()==path.resolve() or (path.exists() and src.exists() and src.samefile(path)):
                raise ValueError("不能覆盖原稿或改稿，请另取文件名。")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请选择普通文件。")
    if any(d.identity==(info.st_dev,info.st_ino) for d in docs):
        raise ValueError("请勿覆盖已经改名的原稿或改稿。")
    return (info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size)


def save_draft(path,docs,data):
    if Rv.key(docs)!=data.identity:
        raise ValueError("文件已变动，请重新对照。")
    path = Path(path).absolute()
    target = destination(path,docs,".mdpproof")
    fd,name = tempfile.mkstemp(prefix=".mipad-proof-",suffix=".mdpproof",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data.encode())
            f.flush()
            os.fsync(f.fileno())
        if Rv.read(name,data.identity)!=data or destination(path,docs,".mdpproof")!=target:
            raise ValueError("文件已变动，未替换原文件。")
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)


def copy_allowed(doc):
    if doc.kind!="pdf":
        return True
    pdf = doc.payload
    catalog = Q.CGPDFDocumentGetCatalog(pdf)
    return bool(catalog and Q.CGPDFDocumentAllowsPrinting(pdf) and Q.CGPDFDocumentAllowsCopying(pdf)
                and not any(Q.CGPDFDictionaryGetDictionary(catalog,field,None)[0]
                            for field in (b"AcroForm",b"Perms")))


def crop(docs,item,side):
    """Apply the viewport's exact A-space registration before rendering.

    Source pixels outside the viewport are never embedded in the report.
    Limit the backing scale of an extremely thin or small selection.
    """
    pages = item.order.pages
    index = pages[side]
    if index is None:
        return None
    source = 0 if pages[0] is not None else 1
    width,height = docs[source].sizes[pages[source]]
    x,y,w,h = item.area
    scale = min(868/(width*w),594/(height*h),48000/max(width,height))
    fw,fh = width*scale,height*scale
    pw,ph = max(1,int(fw*w)),max(1,int(fh*h))
    if pw<2 or ph<2:
        raise ValueError("有一处选区过窄，请在校对单里重新框选。")
    cs = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)
    ctx = Q.CGBitmapContextCreate(None,pw,ph,8,pw*4,cs,FORMAT)
    if not ctx:
        raise ValueError("无法生成局部对照图。")
    docs[side].draw(ctx,index,(-fw*x,-fh*y,fw,fh))
    image = Q.CGBitmapContextCreateImage(ctx)
    if not image:
        raise ValueError("无法生成局部对照图。")
    return image


def _comment(value,x,y,w,h):
    content = value.strip() or "未填写意见"
    para = A.NSMutableParagraphStyle.alloc().init()
    para.setLineBreakMode_(A.NSLineBreakByCharWrapping)
    for size in (12.,11.,10.,9.):
        attrs = {A.NSFontAttributeName:A.NSFont.systemFontOfSize_(size),
                 A.NSForegroundColorAttributeName:rgb(INK if value.strip() else DIM),
                 A.NSParagraphStyleAttributeName:para}
        line = A.NSAttributedString.alloc().initWithString_attributes_(content,attrs)
        flag = A.NSStringDrawingUsesLineFragmentOrigin | A.NSStringDrawingUsesFontLeading
        used = line.boundingRectWithSize_options_((w,9999.),flag)
        if math.ceil(used.size.height)<=h:
            line.drawWithRect_options_(R(x,y,w,h),flag)
            return
    raise ValueError("某条意见排版空间不足，请缩短文字。")


def _row(ctx,docs,item,num,y):
    box(R(28,y,539,340),11,rgb(0xFFFFFF),rgb(LINE))
    color = Rv.COLORS[item.status]
    text(f"#{num:02d}",R(44,y+302,62,25),15,bold=True,mono=True,color=rgb(INK))
    box(R(96,y+303,69,24),7,rgb(color,.11))
    text(Rv.STATUS[item.status],R(96,y+303,69,24),11.5,bold=True,color=rgb(color),align="center")
    x0,y0,pw,ph = item.area
    col = min(2,int((x0+pw/2)*3))
    row = min(2,int((y0+ph/2)*3))
    at = (("左下","下方","右下"),("左侧","中间","右侧"),("左上","上方","右上"))[row][col]
    text("选区中心在页面"+at,R(314,y+304,195,22),10.5,color=rgb(DIM),align="right")
    size = next(d.sizes[p] for d,p in zip(docs,item.order.pages) if p is not None)
    outline = P.fit(size,(517,y+300,34,30))
    box(R(*outline),1,rgb(PAPER),rgb(LINE))
    a,b,w,h = P.subrect(outline,item.area)
    box(R(a+(w-max(w,2))/2,b+(h-max(h,2))/2,max(w,2),max(h,2)),.5,rgb(color))
    for side,offset in enumerate((44,306)):
        page = item.order.pages[side]
        tone = (0x117763,PLUM)[side]
        label = ("A   原稿","B   改稿")[side]
        text(label,R(offset,y+272,115,22),12,bold=True,color=rgb(tone))
        suffix = "无对应页" if page is None else f"第 {page+1} 页"
        text(suffix,R(offset+117,y+272,128,22),11,color=rgb(DIM),align="right")
        area = offset,y+96,245,170
        box(R(*area),6,rgb(PAPER),rgb(LINE))
        image = crop(docs,item,side)
        if image is None:
            text("此版本没有对应页",R(*area),12,color=rgb(DIM),align="center")
        else:
            size = Q.CGImageGetWidth(image),Q.CGImageGetHeight(image)
            target = P.fit(size,(offset+4,y+100,237,162))
            Q.CGContextDrawImage(ctx,Q.CGRectMake(*target),image)
    text("校对意见",R(44,y+65,190,22),10.5,bold=True,color=rgb(DIM))
    _comment(item.note,44,y+10,507,53)


def render(ctx,docs,data,start,total):
    """Compose two complete comparison cards per portrait page."""
    A.NSGraphicsContext.saveGraphicsState()
    try:
        gc = A.NSGraphicsContext.graphicsContextWithCGContext_flipped_(ctx,False)
        A.NSGraphicsContext.setCurrentContext_(gc)
        box(R(0,0,*SIZE),0,rgb(0xFFFFFF))
        text("校对单",R(29,783,166,37),24,bold=True,color=rgb(INK))
        text("TOUCHPROOF",R(425,788,141,25),11,bold=True,color=rgb(PLUM),align="right")
        counts = tuple(sum(i.status==s for i in data.items) for s in range(len(Rv.STATUS)))
        text("共 %d 条       待确认  %d       需修改  %d       已核对  %d" % (len(data.items),*counts),
             R(30,756,524,23),11.5,color=rgb(DIM))
        for j,item in enumerate(data.items[start:start+2]):
            _row(ctx,docs,item,start+j+1,404-j*352)
        text("仅含所选区域和校对意见，请对照原文件复核。",R(29,13,431,25),10,color=rgb(DIM))
        text("%d / %d" % (start//2+1,total),R(465,13,100,25),11,bold=True,mono=True,
             color=rgb(INK),align="right")
    finally:
        A.NSGraphicsContext.restoreGraphicsState()


class Export:
    """One page per tick. Only replace the chosen destination after verification."""

    def __init__(self,path,docs,data):
        if Rv.key(docs)!=data.identity:
            raise ValueError("文件已变动，请重新核对。")
        if not all(copy_allowed(d) for d in docs):
            raise ValueError("含表单、签名或复制限制的 PDF 不支持导出局部图。可保存草稿。")
        self.path = Path(path).absolute()
        self.target = destination(self.path,docs,".pdf")
        self.docs,self.data = docs,data
        self.index,self.total = 0,(len(data.items)+1)//2
        self.ctx = None
        fd,name = tempfile.mkstemp(prefix=".mipad-proof-",suffix=".pdf",dir=self.path.parent)
        os.close(fd)
        self.temp = Path(name)
        try:
            consumer = Q.CGDataConsumerCreateWithURL(A.NSURL.fileURLWithPath_(str(self.temp)))
            if consumer:
                self.ctx = Q.CGPDFContextCreate(consumer,Q.CGRectMake(0,0,*SIZE),None)
            if not self.ctx:
                raise OSError("无法创建 PDF。")
        except Exception:
            self.cancel()
            raise

    def finish(self):
        ctx,self.ctx = self.ctx,None
        if ctx is not None:
            Q.CGPDFContextClose(ctx)

    def cancel(self):
        try:
            self.finish()
        finally:
            self.temp.unlink(missing_ok=True)

    def verify(self):
        if not 0<self.temp.stat().st_size<=MAX_OUTPUT:
            raise ValueError("导出文件大小异常。")
        url = A.NSURL.fileURLWithPath_(str(self.temp))
        doc = Q.CGPDFDocumentCreateWithURL(url)
        if not doc or Q.CGPDFDocumentGetNumberOfPages(doc)!=self.total:
            raise ValueError("校对单页数异常，原文件已保留。")
        for i in range(self.total):
            page = Q.CGPDFDocumentGetPage(doc,i+1)
            if not page or tuple(Q.CGPDFPageGetBoxRect(page,Q.kCGPDFMediaBox).size)!=SIZE:
                raise ValueError("校对单页面异常，原文件已保留。")
        if destination(self.path,self.docs,".pdf")!=self.target:
            raise ValueError("目标文件发生变化，请另存。")

    def step(self):
        if not self.ctx:
            raise ValueError("导出已结束。")
        try:
            Q.CGContextBeginPage(self.ctx,Q.CGRectMake(0,0,*SIZE))
            try:
                render(self.ctx,self.docs,self.data,self.index*2,self.total)
            finally:
                Q.CGContextEndPage(self.ctx)
            self.index += 1
            if self.temp.stat().st_size>MAX_OUTPUT:
                raise ValueError("导出文件过大。")
            if self.index!=self.total:
                return False
            self.finish()
            self.verify()
            os.replace(self.temp,self.path)
            return True
        except Exception:
            self.cancel()
            raise
