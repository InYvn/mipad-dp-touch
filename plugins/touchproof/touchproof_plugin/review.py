"""A bounded review sheet in A-page coordinates. Never holds rendered content."""
from dataclasses import dataclass,replace
import json
import math
import os
import re
import stat

from . import pair as P
from . import compare as D


MAX_ITEMS = 100
MAX_TEXT = 96
MAX_DATA = 128*1024
HISTORY = 80
STATUS = ("待确认","需修改","已核对")
COLORS = (0x8553B7,0xBE4150,0x13806A)
FORMAT = "mipad-touchproof"
VERSION = 1


def message(value):
    if not isinstance(value,str) or len(value)>MAX_TEXT:
        raise ValueError("每条意见最多 96 字。")
    if not all(c.isprintable() or c in ("\u3000","\u00a0","\u200d") for c in value):
        raise ValueError("请使用单行文字，不含控制字符。")
    return value


def region(box):
    if (not isinstance(box,(list,tuple)) or len(box)!=4 or
            any(type(v) not in (int,float) or not 0<=v<=1 for v in box)):
        raise ValueError("框选范围无效。")
    x,y,w,h = box
    if x+w>1.0000001 or y+h>1.0000001 or min(w,h,1-x,1-y)<1/10000:
        raise ValueError("框选范围无效。")
    return x,y,min(1-x,w),min(1-y,h)


def rectangle(a,b):
    x,y = a
    u,v = b
    return min(x,u),min(y,v),abs(x-u),abs(y-v)


def key(docs):
    pair = tuple((d.digest,len(d.sizes)) for d in docs if d)
    if (len(pair)!=2 or not all(re.fullmatch("[0-9a-f]{64}",s) and 0<n<=300 for s,n in pair)):
        raise ValueError("请先打开原稿 A 和改稿 B。")
    return pair


@dataclass(frozen=True)
class Item:
    order: P.Sequence
    area: tuple
    status: int = 0
    note: str = ""

    def __post_init__(self):
        o = self.order.item_order()
        object.__setattr__(self,"order",o)
        a,b = o.counts
        if (type(o.cursor) is not int or type(o.shift) is not int or
                not 1-a<=o.shift<b or not o.interval[0]<=o.cursor<=o.interval[1] or
                o.pages==(None,None) or type(self.status) is not int or not 0<=self.status<len(STATUS)):
            raise ValueError("校对条目的页码或状态无效。")
        object.__setattr__(self,"area",region(self.area))
        message(self.note)

    def same(self,order,area):
        return self.order.pages==order.pages and max(abs(v-w) for v,w in zip(self.area,area))<1e-6


@dataclass(frozen=True)
class SheetData:
    """The only material eligible for in-memory recovery or a .mdpproof file."""
    identity: tuple
    items: tuple

    def __post_init__(self):
        counts = tuple(n for _,n in self.identity)
        if not 0<len(self.items)<=MAX_ITEMS or any(i.order.counts!=counts for i in self.items):
            raise ValueError("校对单条目数或页数不正确。")

    def encode(self):
        return json.dumps(dict(format=FORMAT,version=VERSION,files=self.identity,
            items=[[i.order.cursor,i.order.shift,*i.area,i.status,i.note] for i in self.items]),
            ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")


def _strict(pairs):
    data = dict(pairs)
    if len(pairs)!=len(data):
        raise ValueError("重复字段")
    return data


def decode(blob,identity):
    if not isinstance(blob,bytes) or not 1<=len(blob)<=MAX_DATA:
        raise ValueError("校对草稿超过 128 KB 或无法读取。")
    try:
        data = json.loads(blob.decode("utf-8"),object_pairs_hook=_strict)
        if (type(data) is not dict or set(data)!={"format","version","files","items"}
                or data["format"]!=FORMAT or type(data["version"]) is not int or data["version"]!=VERSION):
            raise ValueError
        files = data["files"]
        rows = data["items"]
        if (type(files) is not list or len(files)!=2 or any(
                type(r) is not list or len(r)!=2 or type(r[1]) is not int for r in files) or
                type(rows) is not list or not 1<=len(rows)<=MAX_ITEMS or
                any(type(r) is not list or len(r)!=8 for r in rows)):
            raise ValueError
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise ValueError("校对草稿损坏或格式不支持。") from None
    if tuple(tuple(r) for r in files)!=identity:
        raise ValueError("与当前两份文件不匹配。请检查文件内容、版本以及 A、B 的顺序。")
    counts = tuple(n for _,n in identity)
    return SheetData(identity,tuple(Item(P.Sequence(counts,r[0],r[1]),tuple(r[2:6]),r[6],r[7]) for r in rows))


def read(path,identity):
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=MAX_DATA:
            raise ValueError("请选择不超过 128 KB 的本地校对草稿。")
        return decode(f.read(MAX_DATA+1),identity)


class Book:
    """Entries are immutable. Consecutive typing occupies one history slot."""
    def __init__(self,identity):
        self.identity = identity
        self.items = self.saved = ()
        self.index = None
        self.past,self.future = [],[]
        self.typing = False

    @property
    def current(self):
        return self.items[self.index] if self.index is not None else None

    @property
    def dirty(self):
        return self.saved!=self.items

    @property
    def remaining(self):
        return sum(row.status!=2 for row in self.items)

    def snapshot(self):
        return SheetData(self.identity,self.items)

    def _set(self,items,index,typing=False):
        if self.items==items:
            self.index = index
            return
        if not (typing and self.typing):
            self.past.append((self.items,self.index))
            del self.past[:-HISTORY]
        self.items,self.index,self.typing = items,index,typing
        self.future.clear()

    def restore(self,data,saved=True):
        if self.identity!=data.identity:
            raise ValueError("文件内容不匹配。")
        self._set(data.items,0)
        if saved:
            self.saved = data.items

    def undo(self,redo=False):
        source,target = (self.future,self.past) if redo else (self.past,self.future)
        self.typing = False
        if source:
            target.append((self.items,self.index))
            self.items,self.index = source.pop()
            return True
        return False

    def select(self,index):
        if index is not None and not 0<=index<len(self.items):
            return
        self.index,self.typing = index,False

    def move(self,delta,remaining=False):
        n = len(self.items)
        start = self.index if self.index is not None else (-1 if delta>0 else 0)
        for k in range(1,n+1):
            i = (start+delta*k)%n
            if not remaining or self.items[i].status!=2:
                self.select(i)
                return

    def insert(self,order,area):
        item = Item(order,area)
        if order.counts!=tuple(n for _,n in self.identity):
            raise ValueError("请重新核对文档。")
        for i,row in enumerate(self.items):
            if row.same(order,item.area):
                self.select(i)
                return False
        if len(self.items)>=MAX_ITEMS:
            raise ValueError("一份校对单最多有 100 条。请先保存或删除不需要的条目。")
        self._set(self.items+(item,),len(self.items))
        return True

    def update(self,*,note=None,status=None):
        current = self.current
        if current is None:
            return
        item = replace(current,note=current.note if note is None else note,
                       status=current.status if status is None else status)
        self._set(self.items[:self.index]+(item,)+self.items[self.index+1:],self.index,note is not None)

    def delete(self):
        i = self.index
        if i is not None:
            rows = self.items[:i]+self.items[i+1:]
            self._set(rows,min(i,len(rows)-1) if rows else None)

    def at(self,order,point):
        # Prefer the tightest box. Buttons still reach fully overlapping marks.
        return min((i for i,row in enumerate(self.items) if row.order.pages==order.pages
                    and P.contains(row.area,point)),
                   key=lambda i:math.prod(self.items[i].area[2:]),default=None)


class Batch:
    """Collect candidates one spread per tick. No mutation before confirmation."""
    def __init__(self,session,book,whole):
        if book.identity!=key(session.docs):
            raise ValueError("文件发生了变化。")
        self.docs,self.order,self.level = session.docs,session.order,session.sensitivity
        self.before = book.items
        lo,hi = self.order.interval if whole else (self.order.cursor,)*2
        self.first,self.total,self.index = lo,hi-lo+1,0
        self.pending = []
        self.skipped = self.duplicate = self.overflow = 0
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.pending.clear()
        self.docs = ()

    def step(self):
        if self.cancelled or self.index>=self.total:
            raise ValueError("收集已结束。")
        row = replace(self.order,cursor=self.first+self.index)
        if not row.complete or P.mismatch(*(d.sizes[p] for d,p in zip(self.docs,row.pages))):
            # An unpaired page must not be added to a shareable report as
            # a page-sized region without a deliberate selection.
            self.skipped += 1
        else:
            mask,w,h,_ = D._mask(self.docs,row.pages,self.level,D.EDGE)
            if 1 in mask:
                areas,total = D.outlines(mask,w,h)
                self.overflow += total-len(areas)
                for area in areas:
                    if any(r.same(row,area) for r in self.before):
                        self.duplicate += 1
                    elif len(self.before)+len(self.pending)>=MAX_ITEMS:
                        self.overflow += 1
                    else:
                        self.pending.append(Item(row,area))
        self.index += 1
        return self.index==self.total

    def explain(self):
        lines = [f"已检查 {self.total} 组页面。"]
        if self.duplicate:
            lines.append(f"保留已有相同位置的 {self.duplicate} 条记录。")
        if self.skipped:
            lines.append(f"跳过 {self.skipped} 组缺页或比例不同的页面，请手动框选。")
        if self.overflow:
            lines.append(f"受每页最多 96 处、每单 100 条限制，另有 {self.overflow} 处未收录。")
        lines.append("自动标记可能合并、漏掉或误判改动。请逐条检查，尤其是较大区域。")
        return "".join(lines)

    def commit(self,book):
        if (self.cancelled or self.index!=self.total or self.before!=book.items or
                key(self.docs)!=book.identity or not self.pending):
            raise ValueError("请重新收集。")
        book._set(self.before+tuple(self.pending),len(self.before))
        self.cancel()
