"""Convert only an explicit vector pen selection into local text candidates."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import threading
import unicodedata

import Quartz as Q


LANGUAGES = {"zh":"简体中文 + 英文","tw":"繁体中文 + 英文","en":"英文与数字"}
MAX_TEXT = 16384
MAX_OUTPUT = 196608
LIMIT = 35


def binary():
    root = (Path(sys.executable).parent.parent/"Frameworks" if getattr(sys,"frozen",False)
            else Path(__file__).resolve().parents[1]/"build/native")
    return root/"ink-text"


@dataclass(frozen=True)
class Sample:
    width: int
    height: int
    picture: object
    request: bytes
    strokes: int
    skipped: int
    thin: bool
    centers: tuple


def prepare(marks,size,*,thin=None,em=48):
    """Original sheet coordinates point up. CoreGraphics rows begin at the top."""
    if type(em) is not int or not 32<=em<=192 or not marks or len(marks)>1200 or len(size)!=2 or not all(
            math.isfinite(v) and 0<v<=200000 for v in size):
        raise ValueError("请先选择可用的手写笔迹。")
    paths,heights = [],[]
    left,bottom = w,h = size
    top = right = total = 0
    for mark in marks:
        if mark.tool!="pen":
            continue
        total += len(mark.points)
        if total>60000:
            raise ValueError("选区过大，请缩小到几行手写字。")
        path = []
        for x,y,_ in mark.points:
            if not (0<=x<=1 and 0<=y<=1):
                raise ValueError("笔迹超出范围，请重新框选。")
            pt = (x*w,y*h)
            if not path or pt!=path[-1]:
                path.append(pt)
        if not path:
            continue
        xs,ys = zip(*path)
        left,bottom = min(left,min(xs)),min(bottom,min(ys))
        right,top = max(right,max(xs)),max(top,max(ys))
        heights.append(max(ys)-min(ys))
        paths.append(path)
    if not paths:
        raise ValueError("只识别画笔笔迹，请选中手写文字。")
    wide,tall = right-left,top-bottom
    if min(wide,tall)<.001:
        raise ValueError("请框选完整的手写文字。")
    useful = sorted(v for v in heights if v>=max(tall,wide)/240)
    letter = useful[int((len(useful)-1)*.78)] if useful else tall
    scale = min(em/letter,3000/max(wide,tall),math.sqrt(3950000/(wide*tall)))
    margin = max(20,min(58,round(letter*scale*.45)))
    width,height = (math.ceil(v*scale)+2*margin for v in (wide,tall))
    if width*height>4800000 or letter*scale<9:
        raise ValueError("文字太密，请分几次框选。")
    pixels = bytearray(width*height)
    ctx = Q.CGBitmapContextCreate(pixels,width,height,8,width,
                                  Q.CGColorSpaceCreateDeviceGray(),Q.kCGImageAlphaNone)
    if not ctx:
        raise ValueError("无法准备笔迹，请缩小选区。")
    Q.CGContextSetGrayFillColor(ctx,1.,1.)
    Q.CGContextFillRect(ctx,Q.CGRectMake(0,0,width,height))
    Q.CGContextSetGrayFillColor(ctx,0.,1.)
    Q.CGContextSetGrayStrokeColor(ctx,0.,1.)
    Q.CGContextSetLineCap(ctx,Q.kCGLineCapRound)
    Q.CGContextSetLineJoin(ctx,Q.kCGLineJoinRound)
    if thin is None:
        # Tight or multi-line crops tend to merge characters with heavy stems.
        thin = width<=1.4*height
    weight = max(1.8,min(10.,letter*scale*(.039 if thin else .062)))
    Q.CGContextSetLineWidth(ctx,weight)
    centers = []
    for path in paths:
        xy = [(margin+(x-left)*scale,margin+(y-bottom)*scale) for x,y in path]
        xs,ys = zip(*xy)
        centers.append(((min(xs)+max(xs))/(2*width),(min(ys)+max(ys))/(2*height)))
        if len(xy)==1:
            a,b = xy[0]
            Q.CGContextFillEllipseInRect(ctx,Q.CGRectMake(a-weight/2,b-weight/2,weight,weight))
        else:
            Q.CGContextBeginPath(ctx)
            Q.CGContextAddLines(ctx,xy,len(xy))
            Q.CGContextStrokePath(ctx)
    picture = Q.CGBitmapContextCreateImage(ctx)
    if not picture:
        raise ValueError("无法绘制手写选区。")
    return Sample(width,height,picture,struct.pack(">4sHH",b"INK1",width,height)+pixels,
                  len(paths),len(marks)-len(paths),thin,tuple(centers))


@dataclass(frozen=True)
class Fragment:
    box: tuple
    candidates: tuple


def _read_order(pieces):
    """Sort horizontal handwriting into rows. Keep separate candidates selectable."""
    groups = []
    for part in sorted(pieces,key=lambda p:-(p.box[1]+p.box[3]/2)):
        x,y,w,h = part.box
        row = next((g for g in groups if (abs(y+h/2-g[0])<=.48*max(h,g[1])
                     and min(y+h,g[0]+g[1]/2)-max(y,g[0]-g[1]/2)>.42*min(h,g[1]))),None)
        if row is None:
            groups.append((y+h/2,h,[part]))
        else:
            row[2].append(part)
    return tuple(tuple(sorted(row,key=lambda p:p.box[0])) for _,_,row in groups)


def decode(response):
    if not isinstance(response,bytes) or len(response)>MAX_OUTPUT:
        raise ValueError("识别结果过长，请缩小选区。")
    try:
        obj = json.loads(response)
        if type(obj) is not dict or type(obj.get("schema")) is not int or obj["schema"]!=1:
            raise TypeError
        raw = obj["lines"]
        if not isinstance(raw,list) or len(raw)>160:
            raise TypeError
        parts = []
        count = 0
        for line in raw:
            box,choices = line["box"],line["choices"]
            if (not isinstance(box,list) or len(box)!=4 or not all(type(n) in (int,float)
                    and 0<=n<=1 for n in box) or min(box[2:])<=0
                    or box[0]+box[2]>1.000001 or box[1]+box[3]>1.000001
                    or not isinstance(choices,list) or not 1<=len(choices)<=3):
                raise TypeError
            clean = []
            for value in choices:
                if type(value) is not str or len(value)>1024:
                    raise TypeError
                value = " ".join("".join(c if unicodedata.category(c) not in
                                 ("Cc","Cs","Cf") else " " for c in value).split())
                if value and value not in clean:
                    clean.append(value)
            if clean:
                count += max(map(len,clean))
                parts.append(Fragment(tuple(box),tuple(clean)))
        if count>MAX_TEXT-200:
            raise TypeError
        return _read_order(parts)
    except (TypeError,KeyError,ValueError,OverflowError,RecursionError) as exc:
        raise ValueError("无法读取识别结果，请缩小范围后再试。") from exc


class Result:
    def __init__(self,lines):
        self.lines = lines
        self.parts = tuple(p for row in lines for p in row)
        self.choices = [0]*len(self.parts)

    def text(self):
        indices = iter(self.choices)
        return "\n".join(" ".join(p.candidates[next(indices)] for p in row) for row in self.lines)

    def outside(self,sample):
        """Centers outside every text box. A cue for review, never an accuracy score."""
        bounds = []
        for part in self.parts:
            x,y,w,h = part.box
            dx,dy = .07*h*sample.height/sample.width,.07*h
            bounds.append((x-dx,y-dy,x+w+dx,y+h+dy))
        return tuple((a,b) for a,b in sample.centers
                     if not any(l<=a<=r and d<=b<=u for l,d,r,u in bounds))

    def select(self,index,choice):
        if (0<=index<len(self.parts) and
                0<=choice<len(self.parts[index].candidates)):
            self.choices[index] = choice


class Worker:
    """One cancellable process per explicit request. Never put user data in argv."""
    def __init__(self,request,language):
        if language not in LANGUAGES:
            raise ValueError("请选择识别语言。")
        self.language = language
        self._request = request
        self._lock = threading.Lock()
        self.done = threading.Event()
        self.cancelled = False
        self._proc = None
        self.error,self.result = "",None

    def start(self):
        threading.Thread(target=self.run,daemon=True,name="Ink selection").start()

    def cancel(self):
        with self._lock:
            self.cancelled = True
            self.result = self._request = None
            if self._proc is not None:
                try:
                    self._proc.kill()
                except OSError:
                    pass

    def run(self):
        try:
            path = binary()
            if not path.is_absolute() or path.is_symlink() or not path.is_file():
                raise ValueError("这份 App 未包含配套的取字组件。")
            with self._lock:
                if self.cancelled:
                    return
                msg,self._request = self._request,None
                proc = self._proc = subprocess.Popen([str(path),self.language],stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True)
            with proc:
                try:
                    out,_ = proc.communicate(msg,timeout=LIMIT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise ValueError("识别超时，请缩小选区后再试。")
            if proc.returncode!=0:
                raise ValueError({2:"取字组件无法读取笔迹。",3:"系统不支持该选项，请切换语言。",
                                  5:"文字较多，请缩小选区。"}.get(
                                 proc.returncode,"系统识别未完成，可切换语言或稍后重试。"))
            result = Result(decode(out))
            with self._lock:
                if not self.cancelled:
                    self.result = result
        except ValueError as e:
            self.error = str(e)
        except Exception:
            self.error = "无法在本机完成取字，请稍后再试。"
        finally:
            with self._lock:
                self._proc = self._request = None
            self.done.set()
