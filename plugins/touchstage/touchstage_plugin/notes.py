"""A separate writing surface tied to an immutable PDF, never an audience deck."""
from pathlib import Path
import os
import stat

import Quartz as Q

from . import _draft as Draft
from . import _ink as I
from . import _paint as Paint
from . import document as D
from . import notebook as N


EXT = "mdpnotes"


def split(rect,sizes=None):
    """Choose the orientation that keeps both fitted pages easiest to read."""
    x,y,w,h = rect
    gap = 12
    bottom = round((h-gap)*.55)
    left = round((w-gap)*.48)
    stacked = (x,y+bottom+gap,w,h-bottom-gap),(x,y,w,bottom)
    adjacent = (x,y,left,h),(x+left+gap,y,w-gap-left,h)
    # The outer panel's aspect ratio ignores the shelf, presenter rail,
    # and mixed landscape/portrait PDFs. Compare the actual paper areas
    # after insets. A product penalizes layouts that shrink just one side.
    def score(pair):
        result = 1.
        for size,(_,_,width,height) in zip(sizes or ((16,9),(4,3)),pair):
            _,_,pw,ph = D.fit(size,(0,0,width-16,height-16))
            result *= pw*ph
        return result
    return max((adjacent,stacked),key=score)


def _stamp(path,source):
    return D._target(path,source,"."+EXT)


class Notes(D.Deck):
    """Use the PDF page cursor, with independent ink, undo and save state."""
    personal = True

    def __init__(self,source):
        if type(source) is not D.Deck or source.whiteboard or not source.exportable:
            raise ValueError("请先打开一份允许导出的 PDF。")
        self.source = source
        self.title = "对照笔记"
        self.path,self.identity = source.path,source.identity
        self.exportable = True
        self.sheets = tuple(N.Sheet("r","p" if h>w else "s") for w,h in source.sizes)
        self.sizes = tuple(sheet.size for sheet in self.sheets)
        self.boards = [I.Board() for _ in self.sheets]
        # The board decoder requires an exact paper key. This one cannot
        # pass a plain whiteboard's two-character-per-page sheet parser.
        self.surface = ("board",len(source),"TouchStage.notes.v1."+source.surface[2])
        self.saved = self.snapshot()
        self.file = self.stamp = None

    @property
    def index(self):
        return self.source.index

    @index.setter
    def index(self,index):
        self.source.goto(index)

    def paper(self,ctx,index,area):
        self.sheets[index].draw(ctx,area)

    def frozen_paper(self):
        raise ValueError("个人笔记不能作为观众页面。")

    def save(self,path):
        path = Path(path).absolute()
        before = _stamp(path,self.source)
        if self.file and path.resolve()==self.file.resolve() and before!=self.stamp:
            raise ValueError("原笔记文件已更改，请另存一份。")
        def verify():
            if _stamp(path,self.source)!=before:
                raise ValueError("目标已更改，未替换文件。")
        data = Draft.encode(self.surface,self.boards)
        Paint.write_file(path,data,verify=verify)
        self.file,self.stamp = path,_stamp(path,self.source)
        self.saved = self.snapshot()

    @classmethod
    def load(cls,source,path):
        notes = cls(source)
        path = Path(path).absolute()
        before = _stamp(path,source)
        if not before or not 0<before[-1]<=Draft.MAX_BYTES:
            raise ValueError("请选择不超过 8 MB 的 .mdpnotes 文件。")
        def match(count,key):
            if (count,key)!=notes.surface[1:]:
                raise ValueError("这份笔记与当前 PDF 不符，请先打开保存时使用的原稿。")
        fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or
                    ((info.st_dev,info.st_ino),info.st_mtime_ns,info.st_size)!=before):
                raise ValueError("笔记在读取时发生变化。")
            with os.fdopen(fd,"rb",closefd=False) as stream:
                _,boards = Draft.board_pages(stream,match)
        finally:
            os.close(fd)
        if _stamp(path,source)!=before:
            raise ValueError("笔记在读取时发生变化。")
        notes.boards = boards
        notes.file,notes.stamp = path,before
        notes.saved = notes.snapshot()
        return notes


def columns(size,paper):
    """Place both pages upright in one static, landscape handout."""
    height = 720
    left = max(400,min(1280,round(height*size[0]/size[1])))
    right = round(height*paper[0]/paper[1])
    return ((left+right+72,height+48),D.fit(size,(24,24,left,height)),
            (left+48,24,right,height))


class Handout:
    """Only the explicit personal export path ever constructs this composite."""
    def __init__(self,notes):
        if not isinstance(notes,Notes) or not notes.source.exportable:
            raise ValueError("无法导出对照页。")
        self.source = notes.source
        self.path,self.identity = self.source.path,self.source.identity
        self.exportable = True
        self.public,self.personal_marks = self.source.snapshot(),notes.snapshot()
        self.sheets = notes.sheets
        self.columns = tuple(columns(size,paper) for size,paper in zip(self.source.sizes,notes.sizes))
        self.sizes = tuple(c[0] for c in self.columns)

    def __len__(self):
        return len(self.columns)

    def snapshot(self):
        # Each side draws its own ink within its respective clip.
        return ((),)*len(self)

    def exported(self,marks):
        # A handout doesn't replace either editable document.
        pass

    def paper(self,ctx,index,area):
        size,left,right = self.columns[index]
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextTranslateCTM(ctx,*area[:2])
            Q.CGContextScaleCTM(ctx,area[2]/size[0],area[3]/size[1])
            Q.CGContextSetRGBFillColor(ctx,.925,.94,.965,1.)
            Q.CGContextFillRect(ctx,Q.CGRectMake(0,0,*size))
            for box,marks,original in ((left,self.public[index],True),(right,self.personal_marks[index],False)):
                Q.CGContextSaveGState(ctx)
                try:
                    Q.CGContextClipToRect(ctx,Q.CGRectMake(*box))
                    if original:
                        self.source.paper(ctx,index,box)
                    else:
                        self.sheets[index].draw(ctx,box)
                    board = I.Board()
                    board.strokes = marks
                    Paint.Renderer().draw(ctx,board,box,live=False)
                finally:
                    Q.CGContextRestoreGState(ctx)
        finally:
            Q.CGContextRestoreGState(ctx)
