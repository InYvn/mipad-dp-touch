"""PDF snapshots and page-local ink. All coordinates are in upright crop space.

Only Core Graphics draws the PDF. No links, actions, external resources, search
index or recent-document registration. Export draws a new static document and
never edits the source. A step writes at most one page.
"""
import math
import os
from pathlib import Path
import re
import stat
import tempfile

import AppKit as A
import Quartz as Q
from . import _ink as I
from . import _draft as Draft
from . import _paint as Paint
from . import focus as F
from . import steps as Steps
from . import outline as O

MAX_BYTES = 96 * 1024 * 1024
MAX_OUTPUT = 384 * 1024 * 1024
MAX_PAGES = Draft.MAX_PAGES
MAX_POINTS = Draft.MAX_POINTS
MAX_STROKES = Draft.MAX_STROKES
DEMO = Path(__file__).with_name("practice.pdf")


def fit(size, box):
    w, h = size
    x, y, bw, bh = box
    scale = min(bw / w, bh / h)
    return x + (bw - w*scale)/2, y + (bh - h*scale)/2, w*scale, h*scale


def dimensions(page):
    if not page:
        raise ValueError("文档中有无法读取的页面。")
    crop = Q.CGPDFPageGetBoxRect(page, Q.kCGPDFCropBox)
    media = Q.CGPDFPageGetBoxRect(page, Q.kCGPDFMediaBox)
    box = Q.CGRectIntersection(crop, media)
    w, h = box.size
    angle = int(Q.CGPDFPageGetRotationAngle(page)) % 360
    if (not all(math.isfinite(t) and abs(t) <= 1_000_000 for t in (*box.origin, w, h))
            or min(w,h) < 1 or max(w,h) > 20_000 or max(w,h)/min(w,h) > 100
            or angle % 90):
        raise ValueError("文档中的页面尺寸或旋转角度不受支持。")
    return (h,w) if angle in (90,270) else (w,h)


def _read(path):
    if not path.is_file():
        raise ValueError("请选择本地 PDF 文件。")
    with path.open("rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("请选择不超过 96 MB 的 PDF 文件。")
        data = f.read(MAX_BYTES+1)
        if len(data) != info.st_size or info.st_mtime_ns != os.fstat(f.fileno()).st_mtime_ns:
            raise ValueError("文件在打开时发生变化，请重新选择。")
    if b"%PDF-" not in data[:1024]:
        raise ValueError("无法识别此文件，请选择有效的 PDF。")
    return data, (info.st_dev, info.st_ino)


def _allow_export(doc):
    if not (Q.CGPDFDocumentAllowsPrinting(doc) and Q.CGPDFDocumentAllowsCopying(doc)):
        return False
    catalog = Q.CGPDFDocumentGetCatalog(doc)
    if not catalog:
        return False
    # Don't silently flatten the contents or signatures of a form.
    return not any(Q.CGPDFDictionaryGetDictionary(catalog, key, None)[0]
                   for key in (b"AcroForm", b"Perms"))


class Deck:
    whiteboard = False
    personal = False
    order = ()

    def __init__(self, path=DEMO):
        self.path = Path(path).resolve()
        self.title = "沿海慢行 · 练习稿" if self.path == DEMO.resolve() else self.path.stem
        if self.path == DEMO.resolve():
            # Read the embedded practice pages from the already verified package.
            self.data, self.identity = __loader__.get_data(str(DEMO)), None
        else:
            self.data, self.identity = _read(self.path)
        self.doc = Q.CGPDFDocumentCreateWithProvider(Q.CGDataProviderCreateWithCFData(self.data))
        if not self.doc or Q.CGPDFDocumentIsEncrypted(self.doc) or not Q.CGPDFDocumentIsUnlocked(self.doc):
            raise ValueError("无法打开加密或损坏的 PDF。")
        count = Q.CGPDFDocumentGetNumberOfPages(self.doc)
        if not 0 < count <= MAX_PAGES:
            raise ValueError("请选择包含 1 到 500 页的 PDF。")
        self.exportable = _allow_export(self.doc)
        self.sizes = tuple(dimensions(self.page(i)) for i in range(count))
        self.surface = Draft.document(self.data,count)
        self.boards = [I.Board() for _ in self.sizes]
        self.steps = Steps.Plan(count)
        self.index = 0
        self.saved = self.snapshot()

    def __len__(self):
        return len(self.sizes)

    def page(self, index):
        return Q.CGPDFDocumentGetPage(self.doc, index+1)

    @property
    def board(self):
        return self.boards[self.index]

    def snapshot(self):
        return tuple(b.strokes for b in self.boards)

    @property
    def dirty(self):
        return self.snapshot() != self.saved

    def exported(self,marks):
        self.saved = marks

    def frozen_paper(self):
        # The source PDF is immutable for the lifetime of this deck.
        return self.paper

    def limit_edit_history(self):
        """Moving many existing strokes bypasses begin(). Bound multi-page Undo too."""
        used = set()
        for b in self.boards:
            used.update(b.strokes)
            for group in (*b.past,*b.future):
                used.update(group)
        if len(used)>2*MAX_STROKES or sum(len(s.points) for s in used)>2*MAX_POINTS:
            for b in self.boards:
                if b is not self.board:
                    b.past.clear()
                    b.future.clear()

    def goto(self, index):
        if 0 <= index < len(self) and index != self.index and index in O.sequence(self):
            self.board.cancel()
            self.index = index
            return True
        return False

    def begin(self, pen, size, pt, pressure, now):
        board = self.board
        board.begin(pen, size, pt, pressure, now)
        if board.draft is None:
            return
        # Include undo, redo and the last export, so repeating write/clear
        # across hundreds of pages can't accumulate an unbounded history.
        used = {s for page in self.saved for s in page}
        for b in self.boards:
            used.update(b.strokes)
            for group in (*b.past, *b.future):
                used.update(group)
        room = MAX_POINTS - sum(len(s.points) for s in used)
        if room < 2 or len(used) >= MAX_STROKES:
            # Drop inactive history only. Never drop any current marks.
            for b in self.boards:
                if b is not board:
                    b.past.clear()
                    b.future.clear()
            used = {s for b in self.boards for s in b.strokes}
            room = MAX_POINTS - sum(len(s.points) for s in used)
            if room < 2 or len(used) >= MAX_STROKES:
                board.cancel()
                board.notice = "整份批注已满，请先导出或清理部分页面。"
                return
        board.room = min(board.room, room)

    def paper(self, ctx, index, area):
        page = self.page(index)
        rect = Q.CGRectMake(*area)
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextClipToRect(ctx,rect)
            Q.CGContextSetRGBFillColor(ctx,1,1,1,1)
            Q.CGContextFillRect(ctx,rect)
            # A preserve-aspect transform can leave a small source at native
            # size inside a larger target. Ask Quartz for the upright crop,
            # then use the very same explicit mapping as the ink layer.
            x,y,w,h = area
            width,height = self.sizes[index]
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextScaleCTM(ctx,w/width,h/height)
            native = Q.CGRectMake(0,0,width,height)
            transform = Q.CGPDFPageGetDrawingTransform(page,Q.kCGPDFCropBox,native,0,True)
            Q.CGContextConcatCTM(ctx,transform)
            Q.CGContextDrawPDFPage(ctx,page)
        finally:
            Q.CGContextRestoreGState(ctx)


class HeldPage:
    """One immutable visual snapshot for the audience while the presenter works."""
    def __init__(self, deck):
        self.index = deck.index
        self.sizes = deck.sizes
        self.paper = deck.frozen_paper()
        self.whiteboard = deck.whiteboard
        self.pending = deck.steps.pages[deck.index].pending
        board = I.Board()
        board.strokes = deck.board.strokes
        self.boards = {self.index:board}

    def __len__(self):
        return len(self.sizes)


class PageCache:
    """One background per viewport. Vector marks/effects remain independent."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.image = None
        self.renderer = Paint.Renderer()

    def draw(self, ctx, deck, index, area, scale, *, live=True, viewport=None, navigating=False):
        # During map dragging, pan a single modest full-page image. On release
        # redraw only the visible crop from the vector source, at Retina scale.
        # Never allocate an offscreen surface the size of a 4x enlarged PDF.
        x,y,w,h = area
        destination = F.intersect(area,viewport) if viewport and not navigating else area
        u,v,cw,ch = destination
        if min(cw,ch,w,h) <= 0:
            return
        limit = 1536 if navigating else 4096
        factor = min(max(1,scale), limit/max(cw,ch), math.sqrt(4_000_000/(cw*ch)))
        iw, ih = max(1,round(cw*factor)), max(1,round(ch*factor))
        paper = x-u,y-v,w,h
        key = deck, getattr(deck,"revision",0), index, iw, ih, paper
        if self.key != key:
            if not self.key or self.key[:3]!=key[:3]:
                self.reset()
            else:
                self.image = self.key = None
            raster = Q.CGBitmapContextCreate(None,iw,ih,8,iw*4,
                     Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),Q.kCGImageAlphaNoneSkipLast)
            if raster:
                # Use the exact same transform as vector export, even when
                # pixel dimensions have to be rounded to a whole number.
                Q.CGContextScaleCTM(raster,iw/cw,ih/ch)
                deck.paper(raster,index,paper)
                self.image = Q.CGBitmapContextCreateImage(raster)
                self.key = key
        if self.image is not None:
            Q.CGContextDrawImage(ctx,Q.CGRectMake(*destination),self.image)
        else:
            deck.paper(ctx,index,area)
        self.renderer.draw(ctx,deck.boards[index],area,live=live)


def _target(path, deck, suffix=".pdf"):
    if path.suffix.lower() != suffix or path.is_symlink() or path.resolve() == deck.path:
        raise ValueError("请使用新文件名保存，原稿将保留。")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    identity = info.st_dev, info.st_ino
    if (not stat.S_ISREG(info.st_mode) or identity == deck.identity or
            (deck.path is not None and deck.path.exists() and deck.path.samefile(path))):
        raise ValueError("不能覆盖原稿，请使用新文件名。")
    return identity, info.st_mtime_ns, info.st_size


def _has_empty_offset(path):
    """Only inspect the traditional cross-reference table of our own output."""
    with path.open("rb") as f:
        length = os.fstat(f.fileno()).st_size
        f.seek(max(0,length-4096))
        match = re.search(rb"startxref\s+(\d{1,12})\s+%%EOF\s*\Z",f.read())
        if not match or int(match[1])>=length:
            return False
        f.seek(int(match[1]))
        if f.read(4)!=b"xref":
            return False
        tail = b""
        while chunk := f.read(65536):
            block = tail+chunk
            if re.search(rb"(?:^|[\r\n])0000000000 00000 n\b",block):
                return True
            tail = block[-24:]
        return False


def _normalize_copy(path, count):
    # Quartz may reserve an unused font object as an in-use object at byte
    # zero. Some readers warn on that entry. PDFKit can rebuild the index
    # without flattening the artwork or editing the original document.
    if not _has_empty_offset(path):
        return
    doc = Q.PDFDocument.alloc().initWithURL_(A.NSURL.fileURLWithPath_(str(path)))
    if not doc or doc.pageCount()!=count:
        raise ValueError("导出页数不完整，已保留原文件。")
    fd,name = tempfile.mkstemp(prefix=".mipad-index-",suffix=".pdf",dir=path.parent)
    os.close(fd)
    new = Path(name)
    try:
        if (not doc.writeToURL_(A.NSURL.fileURLWithPath_(name))
                or not 0<new.stat().st_size<=MAX_OUTPUT or _has_empty_offset(new)):
            raise ValueError("未能核对导出文件的索引，已保留原文件。")
        new.chmod(0o600)
        os.replace(new,path)
    finally:
        new.unlink(missing_ok=True)


class Export:
    def __init__(self, deck, path, *, order=None):
        if getattr(deck,"personal",False):
            raise ValueError("请使用单独的对照导出。")
        if not deck.exportable:
            raise ValueError("含表单、签名或受限制的 PDF 不支持导出。")
        self.deck = deck
        self.order = tuple(range(len(deck))) if order is None else O.checked(order,len(deck))
        self.sizes = tuple(deck.sizes[i] for i in self.order)
        self.path = Path(path).absolute()
        self.target = _target(self.path, deck)
        self.marks = deck.snapshot()
        self.revision = getattr(deck,"revision",0)
        self.index = 0
        self.ctx = None
        fd, name = tempfile.mkstemp(prefix=".mipad-stage-", suffix=".pdf", dir=self.path.parent)
        os.close(fd)
        self.temp = Path(name)
        try:
            consumer = Q.CGDataConsumerCreateWithURL(A.NSURL.fileURLWithPath_(str(self.temp)))
            if consumer:
                self.ctx = Q.CGPDFContextCreate(consumer,Q.CGRectMake(0,0,*self.sizes[0]),None)
            if not self.ctx:
                raise OSError("无法创建 PDF。")
        except Exception:
            self.cancel()
            raise

    def _finish(self):
        ctx, self.ctx = self.ctx, None
        if ctx is not None:
            Q.CGPDFContextClose(ctx)

    def cancel(self):
        try:
            self._finish()
        finally:
            self.temp.unlink(missing_ok=True)

    def step(self):
        if self.ctx is None:
            raise ValueError("导出已经结束。")
        try:
            if self.revision != getattr(self.deck,"revision",0):
                raise ValueError("页面布局已更新，请重新导出。")
            page = self.order[self.index]
            area = (0,0,*self.sizes[self.index])
            Q.CGContextBeginPage(self.ctx,Q.CGRectMake(*area))
            try:
                self.deck.paper(self.ctx,page,area)
                board = I.Board()
                board.strokes = self.marks[page]
                Paint.Renderer().draw(self.ctx,board,area,live=False)
            finally:
                Q.CGContextEndPage(self.ctx)
            self.index += 1
            if self.temp.stat().st_size > MAX_OUTPUT:
                raise ValueError("导出文件过大，请分段演示。")
            if self.index < len(self.order):
                return False
            self._finish()
            if 0<self.temp.stat().st_size<=MAX_OUTPUT:
                _normalize_copy(self.temp,len(self.order))
            self._check()
            if _target(self.path,self.deck) != self.target:
                raise ValueError("目标文件发生变化，已停止导出。")
            os.replace(self.temp, self.path)
            # A partial copy cannot stand in for the original document's marks.
            if len(self.order)==len(self.deck):
                self.deck.exported(self.marks)
            return True
        except Exception:
            self.cancel()
            raise

    def _check(self):
        if not 0 < self.temp.stat().st_size <= MAX_OUTPUT:
            raise ValueError("导出大小异常。")
        url = A.NSURL.fileURLWithPath_(str(self.temp))
        copy = Q.CGPDFDocumentCreateWithURL(url)
        if not copy or Q.CGPDFDocumentGetNumberOfPages(copy) != len(self.order):
            raise ValueError("导出的页数不完整。")
        for i, size in enumerate(self.sizes):
            actual = dimensions(Q.CGPDFDocumentGetPage(copy,i+1))
            if any(abs(x-y) > .01 for x,y in zip(size,actual)):
                raise ValueError("导出页面的尺寸异常。")
