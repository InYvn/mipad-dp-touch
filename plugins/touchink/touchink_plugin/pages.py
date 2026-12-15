"""Transparent annotation pages. Only the marks and canvas aspect are portable."""
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile

from objc import autorelease_pool

from . import _draft as Draft
from . import _ink as I
from . import _paint as Paint


LIMIT = 24
FULL = "批注页已满，请先保存或删减笔迹。"
PREFIX = "TouchInk.pages.v1."


def _stamp(path,ext=Draft.EXT):
    if path.suffix.lower()!="."+ext:
        raise ValueError(f"请选择 .{ext} 文件。")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("请选择本地笔迹文件。")
    return info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size


def _budget(groups):
    count = points = 0
    for group in groups:
        count += len(group)
        points += sum(len(s.points) for s in group)
    return Draft.MAX_STROKES-count,Draft.MAX_POINTS-points


class Pages:
    def __init__(self):
        self.boards = [I.Board()]
        self.index = 0
        self.file = self.stamp = None
        self.saved = self.snapshot()

    def __len__(self):
        return len(self.boards)

    @property
    def board(self):
        return self.boards[self.index]

    def snapshot(self):
        return tuple(b.strokes for b in self.boards)

    @property
    def marked(self):
        return any(b.strokes for b in self.boards)

    @property
    def edited(self):
        return len(self)>1 or any(b.strokes or b.past or b.future for b in self.boards)

    @property
    def dirty(self):
        # A completely empty single sheet has no portable ink file.
        return self.snapshot()!=self.saved and (len(self)>1 or self.marked)

    def select(self,index):
        if type(index) is not int or not 0<=index<len(self):
            raise ValueError("该批注页已不存在。")
        self.board.cancel()
        self.index = index
        self.board.notice = ""

    def insert(self,copy=False):
        if len(self)>=LIMIT:
            raise ValueError(f"最多保留 {LIMIT} 页批注。")
        board = I.Board()
        if copy:
            # Stroke is immutable. Shared strokes are separate rows on disk.
            board.strokes = self.board.strokes
            if min(_budget((*self.snapshot(),board.strokes)))<0:
                raise ValueError(FULL)
        self.boards.insert(self.index+1,board)
        self.select(self.index+1)

    def remove(self):
        if len(self)<2:
            raise ValueError("请保留至少一页。")
        self.board.cancel()
        self.boards.pop(self.index)
        self.index = min(self.index,len(self)-1)
        self.board.notice = ""

    def begin(self,pen,size,point,pressure,now):
        board = self.board
        board.begin(pen,size,point,pressure,now)
        if board.draft is None or len(self)==1:
            return
        strokes,points = _budget(self.snapshot())
        if strokes<1 or points<2:
            board.cancel()
            board.notice = FULL
        else:
            board.room = min(board.room,points)

    def may_edit(self,key):
        # A different page might have used the freed space since Clear.
        if key not in ("undo","redo") or len(self)==1:
            return True
        history = self.board.past if key=="undo" else self.board.future
        if not history:
            return False
        if min(_budget(history[-1] if b is self.board else b.strokes for b in self.boards))<0:
            self.board.notice = FULL
            return False
        return True

    def trim(self):
        """Bound retained Undo samples even across repeated clear-and-refill."""
        if len(self)==1:
            return
        used = set()
        for board in self.boards:
            used.update(board.strokes)
            for group in (*board.past,*board.future):
                used.update(group)
        if (len(used)>2*Draft.MAX_STROKES or
                sum(len(s.points) for s in used)>2*Draft.MAX_POINTS):
            for board in self.boards:
                if board is not self.board:
                    board.past.clear()
                    board.future.clear()

    def encode(self,size):
        surface = Draft.overlay(size)
        if len(self)>1:
            # Use the checked multi-page envelope. A distinct paper key
            # keeps PDF notes, whiteboards and overlays mutually exclusive.
            surface = "board",len(self),f"{PREFIX}{surface[2]}.{self.index}"
        return Draft.encode(surface,self.boards)

    def save(self,path,size):
        path = Path(path).absolute()
        before = _stamp(path)
        if self.file and path.resolve()==self.file.resolve() and before!=self.stamp:
            raise ValueError("原笔迹文件已被更改，请另存。")
        def verify():
            if _stamp(path)!=before:
                raise ValueError("目标已更改，未替换笔迹文件。")
        Paint.write_file(path,self.encode(size),verify=verify)
        self.file,self.stamp = path,_stamp(path)
        self.saved = self.snapshot()

    @classmethod
    def load(cls,path,size):
        path = Path(path).absolute()
        before = _stamp(path)
        if not before or not 0<before[-1]<=Draft.MAX_BYTES:
            raise ValueError("请选择不超过 8 MB 的本地笔迹文件。")
        surface = Draft.overlay(size)
        book = cls()
        def identify(count,key):
            matched = re.fullmatch(re.escape(PREFIX)+r"([1-9][0-9]{0,11})\.([0-9]{1,2})",key)
            if not matched or not 2<=count<=LIMIT:
                raise ValueError("请选择由屏幕批注保存的笔迹文件。")
            ratio,index = map(int,matched.groups())
            if index>=count:
                raise ValueError(Draft.INVALID)
            if abs(ratio-surface[2])>max(1,surface[2]//200):
                raise ValueError("平板画面比例不同，请恢复保存时的方向和显示档位。")
            return index
        fd = os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or
                    (info.st_dev,info.st_ino,info.st_mtime_ns,info.st_size)!=before):
                raise ValueError("笔迹文件在读取时发生变化。")
            with os.fdopen(fd,"rb",closefd=False) as stream:
                row = Draft._array(stream.readline(1024))
                stream.seek(0)
                if len(row)==5 and row[2]=="board":
                    book.index,book.boards = Draft.board_pages(stream,identify)
                else:
                    book.boards = Draft._decode(stream,surface)
        finally:
            os.close(fd)
        if _stamp(path)!=before:
            raise ValueError("笔迹文件在读取时发生变化。")
        book.file,book.stamp = path,before
        book.saved = book.snapshot()
        return book


class Images:
    """One fixed-size transparent PNG per page, including blanks to preserve order."""
    MAX_BYTES = 192*1024*1024

    def __init__(self,book,size,path):
        if not book.marked:
            raise ValueError("请先写下批注。")
        self.pages,self.size = book.snapshot(),size
        self.path = Path(path).absolute()
        self.before = _stamp(self.path,"zip")
        self.index = 0
        self.archive = None
        fd,self.tmp = tempfile.mkstemp(prefix=".mipad-pages-",dir=self.path.parent)
        self.stream = os.fdopen(fd,"wb")
        try:
            self.archive = zipfile.ZipFile(self.stream,"w",allowZip64=False)
        except Exception:
            self.cancel()
            raise

    def step(self):
        if not self.archive:
            raise ValueError("导出已结束。")
        try:
            board = I.Board()
            board.strokes = self.pages[self.index]
            with autorelease_pool():
                image = Paint.png(board,self.size)
            if self.stream.tell()+len(image)+4096>self.MAX_BYTES:
                raise ValueError("图片包超过 192 MB，请分开导出。")
            # Fixed, path-free names. Don't embed paths, filenames or timestamps.
            member = zipfile.ZipInfo(f"page-{self.index+1:02d}.png")
            self.archive.writestr(member,image)
            self.index += 1
            if self.index<len(self.pages):
                return False
            self.archive.close()
            self.archive = None
            self.stream.flush()
            os.fsync(self.stream.fileno())
            self.stream.close()
            if _stamp(self.path,"zip")!=self.before:
                raise ValueError("目标文件已更改，未替换文件。")
            os.replace(self.tmp,self.path)
            self.tmp = None
            return True
        except Exception:
            self.cancel()
            raise

    def cancel(self):
        archive,self.archive = self.archive,None
        try:
            if archive:
                archive.close()
        finally:
            try:
                self.stream.close()
            finally:
                if self.tmp:
                    Path(self.tmp).unlink(missing_ok=True)
                    self.tmp = None
