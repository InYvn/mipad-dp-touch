"""Named two-screen layouts. Preview and execution use the very same rectangles.

Keep only application identifiers, display labels, target roles and relative
edges. A process or AX object is bound afresh for each explicit Apply.
"""
from dataclasses import dataclass, replace
import re

from . import layout as L
from . import window as W


LIMIT = 4
SIDES = ("mac", "tablet")
MODES = L.MODES[1:]
UNIT = 1000000


def valid_name(name, limit=64):
    return (isinstance(name,str) and 0 < len(name) <= limit and name == name.strip()
            and name.isprintable())


def screens(layout):
    L.panel(layout)
    if len(layout["screens"]) != 2:
        raise L.Refused("工作区需要平板和另一块独立屏幕。")
    # Also rejects ambiguous, overlapping or unusably small work areas.
    area, tablet = L.pair_placement(layout,"mac","screens")
    return {"mac":area,"tablet":tablet}


def normalize(frame,work):
    """Quantize edges together to avoid gaps along a shared boundary."""
    x,y,w,h = L.geometry(frame)
    u,v,a,b = L.geometry(work)
    if x<u-1 or y<v-1 or x+w>u+a+1 or y+h>v+b+1:
        return None
    return tuple(min(UNIT,max(0,round(n*UNIT))) for n in
                 ((x-u)/a,(y-v)/b,(x+w-u)/a,(y+h-v)/b))


def _valid_box(box):
    return (isinstance(box,tuple) and len(box) == 4 and all(type(x) is int for x in box)
            and 0<=box[0]<box[2]<=UNIT and 0<=box[1]<box[3]<=UNIT)


def _rectangle(work,box):
    if box in MODES:
        return L.placement(work,work,box)
    x,y,w,h = work
    a,b,c,d = (round(value*extent/UNIT) for value,extent in zip(box,(w,h,w,h)))
    if c-a < 280 or d-b < 180:
        raise L.Refused("目标区域太小，试试「自动平铺」。")
    return x+a,y+b,c-a,d-b


def tiles(work,count):
    """1–4 windows, growing down a portrait screen or across a landscape."""
    if count==0:
        return ()
    if count==1:
        return (work,)
    vertical = work[3]>work[2]
    a,b = L.split(work,vertical=vertical)
    if count==2:
        return a,b
    tail = L.split(b,vertical=not vertical)
    if count==3:
        return (a,*tail)
    if count==4:
        return (*L.split(a,vertical=not vertical),*tail)
    raise L.Refused("最多可选 4 个不同的应用。")


def overlap(preview):
    for i,(side,a) in enumerate(preview):
        for other,b in preview[:i]:
            if side==other and all(a[j]<b[j]+b[j+2] and b[j]<a[j]+a[j+2] for j in (0,1)):
                return True
    return False


@dataclass(frozen=True)
class Member:
    bundle: str
    name: str
    side: str
    box: object

    def __post_init__(self):
        if (not isinstance(self.bundle,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,255}",self.bundle)
                or not valid_name(self.name)):
            raise L.Refused("无法确认应用身份，请选择其他应用。")
        if self.side not in SIDES or not (self.box in MODES or _valid_box(self.box)):
            raise L.Refused("工作区中的窗口位置无效。")

    def placed(self,side,mode):
        return replace(self,side=side,box=mode)


def capture(app,layout):
    """Only read the selected app's focused (or main) standard window."""
    areas = screens(layout)
    window = W.Window(app)
    frame = L.measured(window,layout)
    window.check(False)
    for side,work in areas.items():
        box = normalize(frame,work)
        if box is not None:
            return Member(app.bundle,app.name,side,box)
    raise L.Refused("请把窗口完整放到某一屏的可用区，再记录。")


def resolve(bundle, name, apps):
    found = [a for a in apps if a.bundle == bundle]
    if len(found) != 1:
        if found:
            raise L.Refused(f"「{name}」运行了多个实例，请只保留一个。")
        raise L.Refused(f"请先打开「{name}」的普通窗口。")
    return found[0]


@dataclass(frozen=True)
class Plan:
    members: tuple = ()
    tiled: bool = False

    def __post_init__(self):
        if (not isinstance(self.members,tuple) or len(self.members)>LIMIT
                or not all(isinstance(m,Member) for m in self.members)
                or type(self.tiled) is not bool):
            raise L.Refused("工作区最多支持 4 个应用。")
        if len({m.bundle for m in self.members}) != len(self.members):
            raise L.Refused("同一应用只能加入一次。")

    def add(self,member):
        return replace(self,members=self.members+(member,))

    def edit(self,index,member):
        items = list(self.members)
        if member is None:
            del items[index]
        else:
            items[index] = member
        return replace(self,members=tuple(items)) if items else Plan()

    def tile(self,on):
        return replace(self,tiled=on)

    def project(self,layout,*,gather=False):
        areas = screens(layout)
        sides = ["mac" if gather else m.side for m in self.members]
        if gather or self.tiled:
            groups = {s: iter(tiles(areas[s],sides.count(s))) for s in SIDES}
            return tuple((s,next(groups[s])) for s in sides)
        return tuple((m.side,_rectangle(areas[m.side],m.box)) for m in self.members)

    def begin(self,layout,preview,*,gather=False):
        wanted = self.project(layout,gather=gather)
        if not wanted or preview != wanted:
            raise L.Refused("布局预览已改变，请重新核对。")
        # Resolve *all* bundle IDs before touching Accessibility. Never launch
        # a missing app, choose between instances or inspect a document title.
        apps = W.choices()
        selected = [resolve(m.bundle,m.name,apps) for m in self.members]
        entries = []
        for app,(_,frame) in zip(selected,wanted):
            try:
                entries.append((W.Window(app),frame))
            except L.Refused as e:
                raise L.Refused(f"「{app.name}」{e}") from e
        return L.Group.arrange(entries,layout,"工作区收回" if gather else "双屏工作区")
