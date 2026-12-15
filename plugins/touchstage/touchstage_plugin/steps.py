"""Presenter-ordered covers. No image, page text, or display coordinates are saved.

Coordinates use the upright, cropped public page, with the bottom left at (0,0).
The audience's pending rectangles are immutable and can be held independently.
"""
from dataclasses import dataclass
import hashlib
import io
import json
import math
import os
from pathlib import Path


EXT = "mdpsteps"
MAX_STEPS = 12
MAX_BYTES = 256*1024
SCALE = 100_000
MIN = SCALE//200
PREFIX = b"MipadDPTouch.steps/1 "
BOARD_HEADER = b"MipadDPTouch.board/2\n"
INVALID = "无法读取分步讲解。请确认文件完整，并选择同一份原稿。"


@dataclass(frozen=True)
class Cover:
    left: int
    bottom: int
    right: int
    top: int

    def __post_init__(self):
        if (not all(type(v) is int and 0<=v<=SCALE for v in self.values) or
                self.right-self.left<MIN or self.top-self.bottom<MIN):
            raise ValueError("遮挡框太小，请重新拖出一个较大的区域。")

    @property
    def values(self):
        return self.left,self.bottom,self.right,self.top

    def overlaps(self,other):
        return (min(self.right,other.right)>max(self.left,other.left)
                and min(self.top,other.top)>max(self.bottom,other.bottom))

    def rect(self,paper):
        x,y,w,h = paper
        return (x+w*self.left/SCALE,y+h*self.bottom/SCALE,
                w*(self.right-self.left)/SCALE,h*(self.top-self.bottom)/SCALE)

    def shift(self,dx,dy):
        dx = min(SCALE-self.right,max(-self.left,dx))
        dy = min(SCALE-self.top,max(-self.bottom,dy))
        return Cover(self.left+dx,self.bottom+dy,self.right+dx,self.top+dy)

    def handles(self,paper):
        x,y,w,h = self.rect(paper)
        return (((x,y),(self.right,self.top)),((x+w,y),(self.left,self.top)),
                ((x,y+h),(self.right,self.bottom)),((x+w,y+h),(self.left,self.bottom)))


def _validate(boxes):
    if len(boxes)>MAX_STEPS:
        raise ValueError(f"每页最多 {MAX_STEPS} 步。请移除不需要的框。")
    for i,box in enumerate(boxes):
        if not isinstance(box,Cover):
            raise ValueError(INVALID)
        if any(box.overlaps(b) for b in boxes[:i]):
            raise ValueError("遮挡框不能重叠。请移开一点再试。")
    return tuple(boxes)


class Page:
    def __init__(self,boxes=()):
        self.boxes = _validate(boxes)
        self.shown = 0
        self.history = []

    @property
    def pending(self):
        return tuple(enumerate(self.boxes[self.shown:],self.shown+1))

    def advance(self,delta):
        target = max(0,min(len(self.boxes),self.shown+delta))
        if self.shown==target:
            return False
        self.shown = target
        return True

    def edit(self,boxes):
        boxes = _validate(boxes)
        if boxes==self.boxes:
            return False
        self.history = self.history[-23:]+[self.boxes]
        self.boxes,self.shown = boxes,0
        return True

    def undo(self):
        if self.history:
            self.boxes,self.shown = self.history.pop(),0
            return True
        return False


class Plan:
    def __init__(self,count):
        self.pages = [Page() for _ in range(count)]
        self.file = self.stamp = None
        self.remember()

    def snapshot(self):
        return tuple(page.boxes for page in self.pages)

    def remember(self):
        self.saved = self.snapshot()

    def rewind(self):
        for page in self.pages:
            page.shown = 0

    @property
    def dirty(self):
        return self.saved!=self.snapshot()

    @property
    def count(self):
        return sum(len(p.boxes) for p in self.pages)

    def encode(self,surface):
        if len(self.pages)!=surface[1]:
            raise ValueError(INVALID)
        data = [[b.values for b in _validate(page.boxes)] for page in self.pages]
        raw = json.dumps([*surface,data],separators=(",",":"),allow_nan=False).encode("ascii")
        encoded = PREFIX+hashlib.sha256(raw).hexdigest().encode("ascii")+b" "+raw+b"\n"
        if len(encoded)>MAX_BYTES:
            raise ValueError(INVALID)
        return encoded

    @classmethod
    def decode(cls,encoded,surface):
        if (len(encoded)>MAX_BYTES or not encoded.startswith(PREFIX) or
                not encoded.endswith(b"\n") or encoded.count(b"\n")!=1):
            raise ValueError(INVALID)
        checksum,_,raw = encoded[len(PREFIX):-1].partition(b" ")
        if checksum!=hashlib.sha256(raw).hexdigest().encode("ascii"):
            raise ValueError(INVALID)
        try:
            obj = json.loads(raw.decode("ascii"))
            if (type(obj) is not list or len(obj)!=4 or type(obj[1]) is not int or
                    tuple(obj[:3])!=surface or type(obj[3]) is not list or len(obj[3])!=surface[1]):
                raise ValueError(INVALID)
            pages = []
            for row in obj[3]:
                if (type(row) is not list or len(row)>MAX_STEPS or
                        any(type(r) is not list or len(r)!=4 for r in row)):
                    raise ValueError(INVALID)
                pages.append(Page(tuple(Cover(*r) for r in row)))
        except (RecursionError,TypeError,ValueError,OverflowError) as e:
            raise ValueError(INVALID) from e
        plan = cls(0)
        plan.pages = pages
        plan.remember()
        return plan

    def save(self,source,path):
        from . import _paint as Paint
        path = Path(path).absolute()
        before = _stamp(source,path)
        if self.file and path.resolve()==self.file.resolve() and before!=self.stamp:
            raise ValueError("讲解文件已在其他地方更改，请另存一份。")
        def verify():
            if _stamp(source,path)!=before:
                raise ValueError("目标文件已更改，请另存一份。")
        Paint.write_file(path,self.encode(source.surface),verify=verify)
        self.stamp,self.file = _stamp(source,path),path
        self.remember()

    @classmethod
    def load(cls,source,path):
        path = Path(path).absolute()
        before = _stamp(source,path)
        if not before or not 0<before[2]<=MAX_BYTES:
            raise ValueError("请选择 256 KB 以内的 .mdpsteps 文件。")
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            if ((info.st_dev,info.st_ino),info.st_mtime_ns,info.st_size)!=before:
                raise ValueError(INVALID)
            plan = cls.decode(stream.read(MAX_BYTES+1),source.surface)
            if _stamp(source,path)!=before:
                raise ValueError("文件已更改，请重新打开。")
        plan.file,plan.stamp = path,before
        return plan


def _stamp(source,path):
    from . import document as D
    if type(source) is not D.Deck or not source.exportable:
        raise ValueError("请使用允许导出的 PDF。")
    return D._target(path,source,"."+EXT)


def _identity(raw,count):
    return "board",count,hashlib.sha256(raw).hexdigest()


def pack_board(plan,raw,limit):
    if not plan.count:
        return raw
    data = BOARD_HEADER+plan.encode(_identity(raw,len(plan.pages)))+raw
    if len(data)>limit:
        raise ValueError("含分步讲解的白板超过 8 MB。请先减少页面或笔迹。")
    return data


def unpack_board(stream,read_paper,limit):
    from . import _draft as Draft
    if stream.readline(128)!=BOARD_HEADER:
        stream.seek(0)
        sheets,boards = Draft.board_pages(stream,read_paper)
        return sheets,boards,Plan(len(sheets))
    encoded = stream.readline(MAX_BYTES+1)
    raw = stream.read(limit+1)
    if len(BOARD_HEADER)+len(encoded)+len(raw)>limit:
        raise ValueError(INVALID)
    sheets,boards = Draft.board_pages(io.BytesIO(raw),read_paper)
    plan = Plan.decode(encoded,_identity(raw,len(sheets)))
    return sheets,boards,plan


def _point(x,y,paper,clamp):
    a,b,w,h = paper
    if not all(math.isfinite(v) for v in (x,y,a,b,w,h)) or min(w,h)<=0:
        return None
    if not clamp and not (a<=x<=a+w and b<=y<=b+h):
        return None
    return tuple(round(max(0.,min(1.,frac))*SCALE) for frac in ((x-a)/w,(y-b)/h))


class Editor:
    """One local drag at a time. Discard stale geometry or a changed page."""
    def __init__(self):
        self.active = False
        self.bind(None)

    def bind(self,page):
        self.page = page
        self.selected = self.drag = self.preview = None
        self.message = ""

    def close(self):
        self.bind(None)
        self.active = False

    def abort(self):
        self.drag = self.preview = None

    def command(self,key):
        self.abort()
        self.message = ""
        page,i = self.page,self.selected
        if not page:
            return
        if key=="stepUndo":
            page.undo()
            self.selected = None
        elif key=="stepClear":
            page.edit(())
            self.selected = None
        elif i is not None and 0<=i<len(page.boxes):
            boxes = list(page.boxes)
            if key=="stepDelete":
                del boxes[i]
                self.selected = None
            elif key in ("stepEarlier","stepLater"):
                j = i+(-1 if key=="stepEarlier" else 1)
                if not 0<=j<len(boxes):
                    return
                boxes[i],boxes[j] = boxes[j],boxes[i]
                self.selected = j
            page.edit(boxes)

    def pointer(self,kind,point,paper):
        if not self.active or not self.page:
            return
        if kind=="begin":
            self.abort()
            self.message = ""
            start = _point(*point,paper,False)
            prior = self.selected
            self.selected = None
            if start is None:
                return
            mode = "create"
            if prior is not None and 0<=prior<len(self.page.boxes):
                box = self.page.boxes[prior]
                radius = min(12.,min(box.rect(paper)[2:])*.32)
                for corner,anchor in box.handles(paper):
                    if math.dist(point,corner)<=radius:
                        self.selected = prior
                        self.drag = (self.page.boxes,paper,point,anchor,"resize")
                        return
            for i,box in enumerate(self.page.boxes):
                a,b,w,h = box.rect(paper)
                if a<=point[0]<=a+w and b<=point[1]<=b+h:
                    self.selected = i
                    mode = "move"
                    break
            self.drag = (self.page.boxes,paper,point,start,mode)
            return
        if not self.drag:
            return
        boxes,old,initial,start,mode = self.drag
        current = _point(*point,paper,True)
        if current is None or boxes is not self.page.boxes or old!=paper:
            self.abort()
            return
        if mode in ("create","resize"):
            left,right = sorted((start[0],current[0]))
            bottom,top = sorted((start[1],current[1]))
            small = (min(right-left,top-bottom)<MIN or
                     min((right-left)*paper[2],(top-bottom)*paper[3])<9*SCALE)
            self.preview = None if small else Cover(left,bottom,right,top)
        else:
            small = math.dist(initial,point)<4
            self.preview = (None if small else
                            boxes[self.selected].shift(current[0]-start[0],current[1]-start[1]))
        if kind=="end":
            preview,self.drag,self.preview = self.preview,None,None
            if preview:
                updated = list(boxes)
                index = self.selected
                if mode=="create":
                    index = len(updated)
                    updated.append(preview)
                else:
                    updated[index] = preview
                try:
                    self.page.edit(updated)
                    self.selected = index
                except ValueError as exc:
                    self.message = str(exc)
            elif mode in ("create","resize") and math.dist(initial,point)>=9:
                self.message = "请拖出一个稍大一些的区域。"


def practice():
    """Three pages matching the verified built-in 1280 × 720 lesson."""
    plan = Plan(3)
    regions = (((444,206,580,298),(607,111,742,199),(959,245,1162,595)),
               ((233,295,345,370),(642,235,756,303),(968,320,1080,393)),
               ((68,64,620,413),(658,64,1210,413)))
    for i,row in enumerate(regions):
        plan.pages[i] = Page(tuple(Cover(*(round(v*SCALE/d) for v,d in zip(box,(1280,720,1280,720))))
                                   for box in row))
    plan.remember()
    return plan
