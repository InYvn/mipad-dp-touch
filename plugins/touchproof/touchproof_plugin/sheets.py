"""Read-only, bounded snapshots of user-selected files. No document registration."""
from dataclasses import dataclass
import hashlib
import math
import os
import stat

import Quartz as Q

from . import _raster as Raster
from . import pair as P
from . import practice

MAX_FILE = 64*1024*1024
MAX_PAGES = 300
EDGE = 20000


def _dimensions(page):
    if not page:
        raise ValueError("PDF 中有无法读取的页面。")
    media = Q.CGPDFPageGetBoxRect(page,Q.kCGPDFMediaBox)
    crop = Q.CGPDFPageGetBoxRect(page,Q.kCGPDFCropBox)
    box = Q.CGRectIntersection(media,crop)
    w,h = box.size
    turn = int(Q.CGPDFPageGetRotationAngle(page))%360
    if (turn%90 or min(w,h)<1 or max(w,h)>EDGE or max(w,h)>100*min(w,h)
            or not all(math.isfinite(v) and abs(v)<=1e6 for v in (*box.origin,w,h))):
        raise ValueError("PDF 页面尺寸或旋转角度不支持校对。")
    return (h,w) if turn in (90,270) else (w,h)


def _read(path):
    fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=MAX_FILE:
            raise ValueError("请选择不超过 64 MB 的本地 PDF 或 32 MB 的图片。")
        with os.fdopen(fd,"rb",closefd=False) as f:
            data = f.read(MAX_FILE+1)
        after = os.fstat(fd)
        if (len(data)!=before.st_size or after.st_size!=before.st_size or
                after.st_mtime_ns!=before.st_mtime_ns):
            raise ValueError("读取时文件已变动，请重新选择。")
        return data,(before.st_dev,before.st_ino)
    finally:
        os.close(fd)


def read(path):
    try:
        data,identity = _read(path)
    except OSError:
        raise ValueError("文件无法读取，请选择可访问的本地文件。") from None
    if data.startswith((Raster.PNG,Raster.JPEG)):
        image = Raster.decode(data)
        if max(image.size)>100*min(image.size):
            raise ValueError("图片的长宽比例不适合校对。")
        return Sheet(os.path.basename(path),"image",(image.size,),image.pixels,
                     hashlib.sha256(data).hexdigest(),os.path.abspath(path),identity)
    if not data.lstrip()[:10].startswith(b"%PDF-"):
        raise ValueError("请选择 PDF、PNG 或 JPEG 文件。")
    doc = Q.CGPDFDocumentCreateWithProvider(Q.CGDataProviderCreateWithCFData(data))
    if not doc or Q.CGPDFDocumentIsEncrypted(doc) or not Q.CGPDFDocumentIsUnlocked(doc):
        raise ValueError("无法打开加密或损坏的 PDF。")
    count = Q.CGPDFDocumentGetNumberOfPages(doc)
    if not 0<count<=MAX_PAGES:
        raise ValueError("请选择 1 至 300 页的 PDF。")
    sizes = tuple(_dimensions(Q.CGPDFDocumentGetPage(doc,i+1)) for i in range(count))
    return Sheet(os.path.basename(path),"pdf",sizes,doc,hashlib.sha256(data).hexdigest(),os.path.abspath(path),identity)


@dataclass(frozen=True,eq=False)
class Sheet:
    title: str
    kind: str
    sizes: tuple
    payload: object
    digest: str = ""
    source: str = ""
    identity: tuple = ()

    def draw(self,ctx,index,box):
        """Opaque paper, independent of viewer appearance. Clip to printable area."""
        if index is None or not 0<=index<len(self.sizes):
            return
        w,h = self.sizes[index]
        x,y,width,height = P.fit((w,h),box)
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextSetRGBFillColor(ctx,1.,1.,1.,1.)
            Q.CGContextFillRect(ctx,Q.CGRectMake(*box))
            Q.CGContextClipToRect(ctx,Q.CGRectMake(x,y,width,height))
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextScaleCTM(ctx,width/w,height/h)
            dest = Q.CGRectMake(0,0,w,h)
            if self.kind=="image":
                Q.CGContextSetInterpolationQuality(ctx,Q.kCGInterpolationHigh)
                Q.CGContextDrawImage(ctx,dest,self.payload)
            elif self.kind=="pdf":
                page = Q.CGPDFDocumentGetPage(self.payload,index+1)
                if not page:
                    raise ValueError("PDF 页面无法读取。")
                transform = Q.CGPDFPageGetDrawingTransform(page,Q.kCGPDFCropBox,dest,0,True)
                Q.CGContextConcatCTM(ctx,transform)
                Q.CGContextDrawPDFPage(ctx,page)
            else:
                practice.draw(ctx,index,self.payload)
        finally:
            Q.CGContextRestoreGState(ctx)


def practice_pair():
    return tuple(Sheet("山间小集 · "+label,"demo",((700,900),)*3,side,
                       hashlib.sha256(b"TouchProof-demo-1:"+bytes([side])).hexdigest())
                 for side,label in enumerate(("初稿","改稿")))
