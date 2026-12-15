"""A separate, editable set of teaching pages for the presenter.

A board file contains paper codes, vector strokes and optional step covers. Frozen audience
pages retain their paper even if the instructor changes the grid or order.
"""
from dataclasses import dataclass, replace
import os
from pathlib import Path
import stat

import Quartz as Q

from . import _draft as Draft
from . import _ink as I
from . import _paint as Paint
from . import document as D
from . import steps as Steps


EXT = "mdpboard"
LIMIT = 100
PAPERS = {"g":"方格","n":"白纸","r":"横线","d":"点阵","b":"深色黑板"}
FORMATS = {"w":"宽屏 16∶9","s":"横向 4∶3","p":"竖向 3∶4"}
SIZES = {"w":(1280,720),"s":(1024,768),"p":(768,1024)}


@dataclass(frozen=True)
class Sheet:
    paper: str = "g"
    shape: str = "w"

    def __post_init__(self):
        if self.paper not in PAPERS or self.shape not in FORMATS:
            raise ValueError("无法识别白板纸张。")

    @property
    def size(self):
        return SIZES[self.shape]

    def draw(self,ctx,area):
        x,y,w,h = area
        width,height = self.size
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextClipToRect(ctx,Q.CGRectMake(*area))
            Q.CGContextTranslateCTM(ctx,x,y)
            Q.CGContextScaleCTM(ctx,w/width,h/height)
            paper = {"b":(.084,.157,.18),"r":(1.,.992,.961),
                     "g":(.982,.99,1.),"d":(.984,.988,1.)}.get(self.paper,(1.,1.,1.))
            Q.CGContextSetRGBFillColor(ctx,*paper,1.)
            Q.CGContextFillRect(ctx,Q.CGRectMake(0,0,width,height))
            if self.paper in ("n","b"):
                return
            # The same spacing, line weights and origin are used by each
            # independent view and by the static PDF exporter.
            step = 48 if self.paper=="r" else 40
            def guides(size):
                return range(size//2 % step,size,step)
            if self.paper=="d":
                Q.CGContextSetRGBFillColor(ctx,.64,.70,.81,1.)
                for i in guides(width):
                    for j in guides(height):
                        Q.CGContextFillEllipseInRect(ctx,Q.CGRectMake(i-1.6,j-1.6,3.2,3.2))
                return
            Q.CGContextSetLineWidth(ctx,1.15)
            Q.CGContextSetRGBStrokeColor(ctx,.805,.855,.929,1.)
            Q.CGContextBeginPath(ctx)
            for j in guides(height):
                Q.CGContextMoveToPoint(ctx,0,j)
                Q.CGContextAddLineToPoint(ctx,width,j)
            if self.paper=="g":
                for i in guides(width):
                    Q.CGContextMoveToPoint(ctx,i,0)
                    Q.CGContextAddLineToPoint(ctx,i,height)
            Q.CGContextStrokePath(ctx)
            if self.paper=="r":
                Q.CGContextSetRGBStrokeColor(ctx,.9,.65,.59,1.)
                Q.CGContextMoveToPoint(ctx,74,0)
                Q.CGContextAddLineToPoint(ctx,74,height)
                Q.CGContextStrokePath(ctx)
        finally:
            Q.CGContextRestoreGState(ctx)


def _sheets(count,codes):
    if not 1<=count<=LIMIT or len(codes)!=2*count:
        raise ValueError("白板页数或纸张与文件不符。")
    return tuple(Sheet(codes[i],codes[i+1]) for i in range(0,len(codes),2))


def _stamp(info):
    return info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size


def _check_target(path):
    if path.suffix.lower()!="."+EXT:
        raise ValueError("请使用 .mdpboard 文件名。")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请选择普通白板文件。")
    return _stamp(info)


class Notebook(D.Deck):
    whiteboard = True
    exportable = True

    def __init__(self):
        self.path = self.identity = self.stamp = None
        self.title = "讲解白板"
        self.index = self.revision = 0
        self.sheets = (Sheet(),)
        self.boards = [I.Board()]
        self.steps = Steps.Plan(1)
        self._remember()

    @property
    def sizes(self):
        return tuple(s.size for s in self.sheets)

    @property
    def sheet(self):
        return self.sheets[self.index]

    @property
    def surface(self):
        return ("board",len(self.sheets),"".join(s.paper+s.shape for s in self.sheets))

    @property
    def dirty(self):
        return self.saved_sheets!=self.sheets or self.saved!=self.snapshot() or self.steps.dirty

    def _remember(self):
        self.saved_sheets,self.saved = self.sheets,self.snapshot()
        self.steps.remember()

    def exported(self,marks):
        # A static PDF does not preserve separate strokes. Keep the unsaved
        # editable state until the user explicitly saves a notebook.
        pass

    def paper(self,ctx,index,area):
        self.sheets[index].draw(ctx,area)

    def frozen_paper(self):
        sheet = self.sheet
        return lambda ctx,index,area:sheet.draw(ctx,area)

    def _change(self,index,sheets,boards):
        self.board.cancel()
        self.sheets = tuple(sheets)
        self.boards = boards
        self.index = index
        self.revision += 1

    def style(self,*,paper=None,shape=None):
        target = replace(self.sheet,paper=self.sheet.paper if paper is None else paper,
                         shape=self.sheet.shape if shape is None else shape)
        if target==self.sheet:
            return
        if (target.shape!=self.sheet.shape and
                (self.board.strokes or self.board.past or self.board.future or self.steps.pages[self.index].boxes)):
            raise ValueError("已有笔迹或讲解框，请在新白板页上改变画幅。")
        sheets = list(self.sheets)
        sheets[self.index] = target
        self._change(self.index,sheets,self.boards)

    def insert(self,*,duplicate=False):
        if self.order:
            raise ValueError("请先退出清单，再增加白板页。")
        if len(self)>=LIMIT:
            raise ValueError("一本白板最多 100 页，请先保存。")
        other = I.Board()
        if duplicate:
            marks = [s for b in (*self.boards,self.board) for s in b.strokes]
            if len(marks)>Draft.MAX_STROKES or sum(len(s.points) for s in marks)>Draft.MAX_POINTS:
                raise ValueError("白板笔迹接近上限，无法复制这页。")
            # Count copies independently in the global drawing budget.
            other.strokes = tuple(replace(stroke) for stroke in self.board.strokes)
        index = self.index+1
        sheets,boards = list(self.sheets),list(self.boards)
        sheets.insert(index,self.sheet)
        boards.insert(index,other)
        self.steps.pages.insert(index,Steps.Page(self.steps.pages[self.index].boxes if duplicate else ()))
        self._change(index,sheets,boards)

    def remove(self):
        if self.order:
            raise ValueError("请先退出清单，再移除白板页。")
        if len(self)<=1:
            raise ValueError("请至少保留一页白板。")
        sheets,boards = list(self.sheets),list(self.boards)
        del sheets[self.index],boards[self.index]
        del self.steps.pages[self.index]
        self._change(min(self.index,len(sheets)-1),sheets,boards)

    def reorder(self,delta):
        if self.order:
            raise ValueError("请先退出清单，再移动白板页。")
        i = self.index
        j = i+delta
        if delta not in (-1,1) or not 0<=j<len(self):
            return False
        sheets,boards = list(self.sheets),list(self.boards)
        for group in sheets,boards,self.steps.pages:
            group[i],group[j] = group[j],group[i]
        self._change(j,sheets,boards)
        return True

    def _source(self,path,stamp):
        self.path = path
        self.stamp = stamp
        self.identity = stamp[:2]
        self.title = path.stem
        self._remember()

    def save(self,path):
        path = Path(path).absolute()
        existing = _check_target(path)
        if (self.path is not None and path.resolve()==self.path.resolve() and
                existing!=self.stamp):
            raise ValueError("原白板已在其他地方更改，请另存为新文件。")
        def verify():
            if _check_target(path)!=existing:
                raise ValueError("目标已更改，未替换文件。")
        raw = Steps.pack_board(self.steps,Draft.encode(self.surface,self.boards),Draft.MAX_BYTES)
        Paint.write_file(path,raw,verify=verify)
        self._source(path,_check_target(path))

    @classmethod
    def load(cls,path):
        path = Path(path).absolute()
        before = _check_target(path)
        if before is None or not 0<before[3]<=Draft.MAX_BYTES:
            raise ValueError("请选择 8 MB 以内的可编辑白板。")
        with path.open("rb") as stream:
            if _stamp(os.fstat(stream.fileno()))!=before:
                raise ValueError("文件正在变化，请重新选择。")
            sheets,boards,steps = Steps.unpack_board(stream,_sheets,Draft.MAX_BYTES)
            if _stamp(os.fstat(stream.fileno()))!=before or _check_target(path)!=before:
                raise ValueError("文件正在变化，请重新选择。")
        obj = cls()
        obj.sheets,obj.boards,obj.steps = sheets,boards,steps
        obj._source(path,before)
        return obj
