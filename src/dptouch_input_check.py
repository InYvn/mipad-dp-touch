"""Explicit, foreground-only checks of the DP-in input path.

Geometry and scoring are deterministic. The interpreter keeps only the current
exercise in memory. It neither injects events nor reads a global event stream.
"""
from collections import deque
from dataclasses import dataclass
import math
from statistics import median

import dptouch_mapping as MAP
import dptouch_check_motion as M


GRID,PAIR,PEN = "grid","pair","pen"
LINE,SPREAD = M.TASKS
FINGERS = (GRID,LINE,PAIR,SPREAD)
NAMES = {GRID:"九点落位",LINE:"单指连线",PAIR:"双指同按",SPREAD:"双指开合",PEN:"专业笔压感"}
LIMIT = 120.
HOLD = .65


@dataclass(frozen=True)
class Screen:
    tablet: int
    frame: tuple
    visible: tuple
    rotation: int

    @property
    def size(self):
        return self.visible[2:]

    def local(self,p,delta=0):
        """Normalized full-screen input to top-left points in the visible window."""
        x,y = MAP.PanelMap(delta).point(*p) if delta else p
        u,v,w,h = self.frame
        a,b,_,d = self.visible
        return (u+x*w-a, b+d-(v+h)+y*h)

    @property
    def targets(self):
        w,h = self.size
        a,b = max(49,w*.072),max(117,h*.125)
        return ((w/2,h/2),(a,b),(w/2,b),(w-a,b),(w-a,h/2),
                (w-a,h-b),(w/2,h-b),(a,h-b),(a,h/2))


def screen(layout):
    if (not layout or layout.get("mirrored") is not False or layout.get("pen_area")
            or layout.get("tablet")!=layout.get("drawing")):
        return None
    try:
        item, = [s for s in layout["screens"] if s["id"]==layout["tablet"]]
        a,b = tuple(item["frame"]),tuple(item["visible"])
        if (item["builtin"] is not False or item["rotation"] not in (0,90,180,270)
                or type(item["id"]) is not int or item["id"]<=0
                or len(a)!=4 or len(b)!=4 or min(b[2:])<460
                or not all(type(x) in (int,float) and math.isfinite(x) for x in a+b)
                or any(a[i]>b[i] or a[i]+a[i+2]<b[i]+b[i+2] for i in (0,1))):
            return None
        return Screen(item["id"],a,b,int(item["rotation"]))
    except (TypeError,ValueError,KeyError):
        return None


@dataclass(frozen=True)
class Source:
    screen: Screen
    run: float
    mode: str
    mapping: MAP.PanelMap
    touch: int
    cookies: tuple
    pen: int
    reason: str = ""

    @property
    def slots(self):
        table = {}
        for _,(slot,kind) in self.cookies:
            table.setdefault(slot,set()).add(kind)
        return sum({"tip","x","y"}<=kinds for kinds in table.values())

    def blocker(self,task):
        if task==PEN:
            return "" if self.pen else "需启用专业笔模式，笔尖须指向平板。"
        if self.reason:
            return self.reason
        if not self.touch or not self.slots:
            return "未识别到可检查的平板手指接口。"
        if task in (PAIR,SPREAD) and self.slots<2:
            return "手指接口只提供了一组触点。"
        return ""


@dataclass(frozen=True)
class Snapshot:
    taps: tuple
    active: tuple
    together: float
    peak: int
    rejected: int
    frames: tuple = ()
    overflow: bool = False


class _Slot:
    """The two axes may arrive on either side of the tip bit."""
    def __init__(self):
        self.down = False
        self.x = self.y = None
        self.tx = self.ty = -math.inf
        self.first = None
        self.moved = False

    @property
    def point(self):
        if self.down and self.x is not None and self.y is not None:
            return self.x,self.y


class Observer:
    """Called under the engine lock, only for one already verified tablet.

    No access to the gesture processor's mutable contact slots. A complete
    tap is delivered on release, with firmware reset coordinates excluded.
    """
    def __init__(self,source,now,task=GRID):
        self.source = source
        self.motion = M.Frames() if task in M.TASKS else None
        self.paper = False
        self.expires = now+LIMIT
        self.cookies = dict(source.cookies)
        self.slots = {n:_Slot() for n,_ in self.cookies.values()}
        self.taps = deque(maxlen=16)
        self.peak = self.rejected = 0
        self.multi = False
        self.best = 0.
        self.since = None

    def _points(self):
        return tuple((n,*slot.point) for n,slot in self.slots.items() if slot.point)

    def _count(self,now):
        points = self._points()
        if self.motion is not None:
            self.motion.add(points,now)
        self.peak = max(self.peak,len(points))
        if len(points)>=2 and any(math.dist(points[0][1:],p[1:])>.025 for p in points[1:]):
            if self.since is None:
                self.since = now
        elif self.since is not None:
            self.best = max(self.best,now-self.since)
            self.since = None

    def feed(self,device,cookie,value,lo,hi,now):
        hit = self.cookies.get(cookie)
        if device!=self.source.touch or not hit or now>=self.expires:
            return
        index,kind = hit
        slot = self.slots[index]
        if kind in ("x","y"):
            # A zero or full-scale before tip-up is a reset, never a new hit.
            if not lo<value<hi:
                return
            setattr(slot,kind,(value-lo)/(hi-lo))
            setattr(slot,"t"+kind,now)
        elif kind=="tip" and value:
            if slot.down:
                return
            # A stale axis from an earlier hover is not evidence of a tap.
            if now-slot.tx>.12:
                slot.x = None
            if now-slot.ty>.12:
                slot.y = None
            self.multi |= any(s.down for s in self.slots.values())
            slot.down = True
        elif kind in ("tip","inr") and not value:
            if slot.down and not self.multi:
                if slot.point and not slot.moved:
                    self.taps.append(slot.point)
                else:
                    self.rejected += 1
            self.slots[index] = _Slot()
            if not any(s.down for s in self.slots.values()):
                self.multi = False
            self._count(now)
            return
        else:
            return
        if slot.point:
            if not slot.first:
                slot.first = slot.point
            elif math.dist(slot.first,slot.point)>.065:
                slot.moved = True
        self._count(now)

    def drain(self,now):
        span = max(self.best,now-self.since) if self.since is not None else self.best
        frames = self.motion.drain() if self.motion is not None else ((),False)
        snapshot = Snapshot(tuple(self.taps),self._points(),span,self.peak,self.rejected,*frames)
        self.taps.clear()
        return snapshot


@dataclass(frozen=True)
class Result:
    title: str
    detail: str
    advice: str
    complete: bool = False


class Exercise:
    """An observation summary, never a pass/fail claim about macOS recognition."""
    def __init__(self,source,task):
        self.source = source
        self.task = task
        model = {LINE:M.Line,SPREAD:M.Spread}.get(task)
        self.motion = model(source.screen.size) if model else None
        self.targets = source.screen.targets
        self.raw = []
        self.window_points = []
        self.contacts = ()
        self.clicks = self.rejected = self.peak = 0
        self.hold = 0.
        self.low,self.high = 1.,0.
        self.levels = set()
        self.trail = deque(maxlen=1000)
        self.samples = 0
        self.message = ""

    @property
    def complete(self):
        if self.motion:
            return self.motion.done and not self.motion.overflow
        if self.task==GRID:
            return len(self.raw)==len(self.targets)
        if self.task==PAIR:
            return self.hold>=HOLD
        return len(self.levels)==3

    def position(self,p):
        mapped = self.source.mapping.point(*p)
        return self.source.screen.local(mapped) if mapped is not None else None

    def observe(self,snap):
        if self.task==PEN:
            return
        self.contacts = tuple((i,*local) for i,x,y in snap.active
                              if (local:=self.position((x,y))) is not None)
        self.hold = max(self.hold,snap.together)
        self.peak = max(self.peak,snap.peak)
        if self.motion:
            self.motion.overflow |= snap.overflow
            for points in snap.frames:
                local = tuple((i,*p) for i,x,y in points
                              if (p:=self.position((x,y))) is not None)
                self.motion.put(local if len(points)==len(local) else None)
            return
        if self.task!=GRID:
            return
        if self.rejected!=snap.rejected:
            self.message = "请用一根手指轻点，抬起后再继续。"
        self.rejected = snap.rejected
        for p in snap.taps:
            if self.complete:
                break
            pos = self.position(p)
            if pos is None:
                self.message = "落点在画面范围外，请检查输入方向与画面范围。"
                continue
            self.message = ""
            self.raw.append(p)

    def pressure(self,p,value):
        if (self.task!=PEN or type(value) not in (int,float) or not 0<value<=1 or
                not all(type(v) in (int,float) and math.isfinite(v) for v in p)):
            return
        self.low,self.high = min(self.low,value),max(self.high,value)
        self.samples += 1
        self.levels.add(0 if value<.25 else 1 if value<.6 else 2)
        self.trail.append((*p,value))

    def click(self,p):
        """Separate window evidence. A mouse click can never supply a missing contact."""
        if self.task!=GRID or not all(0<=v<=n for v,n in zip(p,self.source.screen.size)):
            return
        self.clicks += 1
        if len(self.window_points)<len(self.targets):
            self.window_points.append(p)

    def errors(self,angle):
        mapping = MAP.PanelMap(angle,self.source.mapping.viewport)
        errors = []
        for p,goal in zip(self.raw,self.targets):
            point = mapping.point(*p)
            if point is None:
                return (math.inf,)*len(self.raw)
            errors.append(math.dist(goal,self.source.screen.local(point)))
        return tuple(errors)

    def result(self):
        if self.motion:
            return Result(*self.motion.findings())
        if self.task==PEN:
            if not self.samples:
                return Result("未收到压感","检查区内没有专业笔压力事件","请确认专业笔已接管，轻压笔尖后慢写。")
            n = len(self.levels)
            span = f"输出 {self.low:.0%}–{self.high:.0%}  ·  覆盖 {n}/3 档"
            return Result("已收到压感",span,
                          "可在「笔感与试写」微调轻重。" if self.complete else
                          "请从轻到重慢写，无需用力按压。",self.complete)
        if self.task==PAIR:
            return Result("已收到持续双指" if self.complete else "双指同按时间不足",
                          f"最多 {self.peak} 点  ·  持续 {self.hold:.2f} 秒",
                          "手势效果还与系统及应用有关。" if self.complete else
                          "分开两指轻按约一秒，再同时抬起。",self.complete)
        n = len(self.raw)
        count = f"接口落点 {n}/9  ·  窗口点击 {self.clicks} 次"
        if not self.complete:
            return Result("未完成九点",count,"请确认手指接口正常，并依次轻点九个靶心。")
        angle = self.source.mapping.angle
        errors = self.errors(angle)
        avg = median(errors)
        threshold = max(22,min(self.source.screen.size)*.034)
        if self.clicks==0:
            tip = ("请核对系统触控和应用响应。" if self.source.mode=="native" else
                   "请检查辅助功能权限与光标基准屏。")
            return Result("有报点，未见窗口点击",count,tip)
        if avg>threshold:
            alt = min((median(self.errors(a)),a) for a in (0,90,180,270))
            if alt[0]<min(avg*.25,threshold) and alt[1]!=angle:
                tip = ("请核对系统旋转和触控屏方向。" if self.source.mode=="native" else
                       f"请核对输入方向，{alt[1]}° 更接近这组落点。")
                return Result("检查方向",count,tip)
            return Result("落点偏离靶心",count,"请核对平板方向、缩放与画面范围，按顺序重试。")
        if self.clicks>9:
            return Result("窗口点击次数偏多",count,"请勿同时使用鼠标，重试时注意有无重复点击。")
        if len(self.window_points)<9:
            return Result("窗口点击次数偏少",count,"请检查触控模式和权限，再单指逐点轻点。")
        observed = [math.dist(target,p) for target,p in zip(self.targets,self.window_points)]
        window = median(observed)
        if window>threshold:
            return Result("窗口落点偏离靶心",count,f"接口较接近，窗口偏差中位数 {window:.1f} 点。")
        if max(*errors,*observed)>threshold*1.8:
            return Result("请再核对个别位置",count,"部分点偏远或窗口响应较少，建议再试一次。")
        return Result("已完成九点",count,f"偏差中位数  ·  接口 {avg:.1f} 点，窗口 {window:.1f} 点。",True)


def mode_name(source):
    return {"native":"系统原生","legacy":"兼容模拟","pen_only":"仅笔输入"}.get(source.mode,"等待输入")


def summary(source,results):
    """Allowlist aggregate fields. Never include an object repr or a raw sample."""
    if not source or not results:
        return ""
    w,h = source.screen.frame[2:]
    lines = ["Mipad DP Touch · 触控检查",
             f"{mode_name(source)}  ·  {int(w)} × {int(h)} 点  ·  系统方向 {source.screen.rotation}°"]
    for task,name in NAMES.items():
        row = results.get(task)
        if isinstance(row,Result):
            lines.extend(["",f"{name}  ·  {row.title}",row.detail,row.advice])
    lines.extend(["","接口数据来自平板屏幕，窗口点击与拖动可能包括鼠标或笔。压感是窗口收到的输出值。"])
    return "\n".join(lines)
