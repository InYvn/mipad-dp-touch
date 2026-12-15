"""A bounded DP-in connection timeline. No events, names or hardware IDs.

The device callback distinguishes pen registration from exclusive HID access.
A matched interface says nothing about a physical pen, a keypress, a working
cable, the version on the tablet, or whether an application receives input.
"""
from dataclasses import dataclass
import math
import re


LIMIT = 180
GAP = 2.5
TRACKS = ("平板屏幕", "手指接口", "笔接口", "输入服务")
# Machine keys never come from the device. Keep all human-facing strings here.
LABEL = {
    "unknown":"未读到", "absent":"未识别", "unverified":"待核实", "many":"多路匹配",
    "extended":"扩展", "main":"平板为主屏", "mirror":"镜像", "display":"已识别",
    "paused":"已暂停", "failed":"打开失败", "stopped":"未运行", "running":"运行中",
    "off":"未检测", "skip":"已排除", "native":"系统原生", "legacy":"兼容模拟",
    "finger":"已识别", "pen":"已识别", "professional":"专业笔",
}
PRESENT = frozenset(("extended","main","mirror","display","native","legacy","finger",
                     "professional","pen","running"))
OTHER = frozenset(("unknown","off","skip","paused","stopped"))
INTERFACES = ("absent","unverified","many","off","skip","unknown")
ALLOWED = (
    ("unknown","absent","unverified","many","extended","main","mirror","display"),
    INTERFACES+("native","legacy","finger"),
    INTERFACES+("professional","pen"),
    ("unknown","running","failed","stopped","paused"),
)


def stamp(elapsed):
    seconds = int(elapsed)
    return "%02d:%02d" % divmod(seconds,60)


def mood(kind):
    if kind in PRESENT:
        return "on"
    return "unknown" if kind in OTHER else "check"


def _number(value,maximum):
    if isinstance(value,(float,int)) and not isinstance(value,bool) and 0<value<=maximum:
        return value
    return 0


def screen_info(infos):
    if not infos:
        return "unknown",()
    matches = [row for row in infos if not row.get("builtin") and
               row.get("match") in ("known","likely")]
    if not matches:
        return "absent",()
    if len(matches)>1:
        return "many",()
    panel = matches[0]
    if panel["match"]!="known":
        return "unverified",()
    mode = ("display" if panel.get("mirror_unknown") else "mirror" if panel.get("mirrored")
            else "main" if panel.get("main") else "extended")
    size = panel.get("logical")
    if (not isinstance(size,(tuple,list)) or len(size)!=2 or
            not all(type(n) is int and 0<n<=65536 for n in size)):
        return mode,()
    rotation = panel.get("rotation")
    degrees = int(rotation) if rotation in (0,90,180,270) else -1
    return mode,(*size,round(_number(panel.get("hz"),1000)*10),degrees)


def _interface(st,service,enabled,key,present):
    if not enabled:
        return "skip"
    if service!="running":
        return "off"
    counts = st.get(key)
    if not (isinstance(counts,(tuple,list)) and len(counts)==2 and
            all(type(v) is int for v in counts) and 0<=counts[1]<=counts[0]):
        return "unknown"
    total,known = counts
    if not total:
        return "absent"
    if total>1:
        return "many"
    return present if known else "unverified"


@dataclass(frozen=True)
class Frame:
    states: tuple
    screen: tuple
    ax: bool
    check_keys: bool

    def __post_init__(self):
        if (len(self.states)!=4 or any(k not in allowed for k,allowed in zip(self.states,ALLOWED))
                or type(self.ax) is not bool or type(self.check_keys) is not bool):
            raise ValueError("invalid link state")
        if self.screen:
            if (len(self.screen)!=4 or any(type(n) is not int for n in self.screen) or
                    not 0<self.screen[0]<=65536 or not 0<self.screen[1]<=65536 or
                    not 0<=self.screen[2]<=10000 or self.screen[3] not in (-1,0,90,180,270)):
                raise ValueError("invalid display data")

    def resolution(self):
        if not self.screen:
            return ""
        w,h,rate,turn = self.screen
        value = "%d × %d 点" % (w,h)
        if rate:
            value += " · %g Hz" % (rate/10)
        if turn>=0:
            value += " · %d°" % turn
        return value

    def labels(self):
        display,touch,pen,bridge = (LABEL[k] for k in self.states)
        size = self.resolution()
        return (display+(" "+size if size else ""),touch,pen,bridge,
                "已授权" if self.ax else "未授权","可自检" if self.check_keys else "不可自检")

    def details(self):
        return (LABEL[self.states[0]],self.resolution() or "—",*self.labels()[1:])


def capture(infos,st,cfg,enabled,check_keys):
    """Discard all free text, identifiers, errors, raw inputs and event counts."""
    screen,shape = screen_info(infos)
    service = ("paused" if not enabled else "failed" if st.get("rc") not in (None,0)
               else "running" if st.get("running") else "stopped")
    source = cfg.get("input_mode")
    route = st.get("selected_mode")
    touch = _interface(st,service,source!="pen","finger_interfaces",
                       route if route in ("native","legacy") else "finger")
    pen = _interface(st,service,source!="touch","pen_interfaces",
                     "professional" if st.get("pro_pen_ready") and cfg.get("pro_pen") is True else "pen")
    return Frame((screen,touch,pen,service),shape,bool(st.get("ax")),
                 bool(check_keys and service=="running"))


def guidance(frame):
    """What is actually known at that sample, and a non-mutating next step."""
    screen,touch,pen,service = frame.states
    if service=="paused":
        return "输入桥接已暂停","屏幕仍可单独使用。需要检查手指或笔时，请先启用输入桥接。","general"
    if service in ("failed","stopped"):
        return "输入服务暂不可用","先检查输入监控权限和服务状态。此时无法判断手指和笔是否接入。","permissions"
    if screen=="unknown":
        return "暂时读不到显示器列表","切换分辨率、镜像或唤醒时可能短暂出现。请等下一次采样。","display"
    if screen in ("many","unverified"):
        return "无法唯一确认平板屏幕","核对显示器型号，并暂时只连接一块平板。这里不会自动选择目标。","display"
    if screen=="absent":
        if touch in PRESENT or pen in PRESENT:
            return "输入接口已出现，尚未识别平板屏幕","确认平板已进入 DP-in，并查看 Mac 的显示器列表。","display"
        return "等待平板接入","用支持视频和数据的 USB-C 线接入平板，进入 DP-in。画面和输入可能分批出现。","display"
    if "many" in (touch,pen) or "unverified" in (touch,pen):
        return "输入来源尚未确认","检查是否有多块平板或未验证的设备。不能据此判断接口属于哪块屏。","runtime"
    if touch=="absent" and pen=="absent":
        return "平板屏幕已识别，等待输入接口","确认线缆支持数据传输。若持续没有输入，请检查平板端接口和输入监控权限。","permissions"
    if not frame.ax:
        return "尚未获得辅助功能权限","App 转发的点击和笔操作需要授权。系统原生触控由 macOS 处理。","permissions"
    if touch=="absent":
        return "尚未识别手指接口","只用笔时可忽略。需要手指触控时，请核对平板端双接口是否已生效。","touch"
    if pen=="absent":
        return "尚未识别笔接口","只用手指时可忽略。需要笔时，请核对平板端输出和输入来源设置。","gestures"
    if "skip" in (touch,pen):
        return "输入来源已限定","当前设置排除了部分接口。未检查的接口不会计入断开次数。","runtime"
    if all(k in PRESENT for k in frame.states):
        if screen=="mirror":
            return "屏幕与两路输入均已识别","当前使用镜像。检查实际落点时还需留意画面黑边与映射范围。","display"
        if screen=="main":
            return "屏幕与两路输入均已识别","平板正在作为主屏使用。需要双屏插件时，请先确认主副屏顺序。","display"
        return "屏幕与两路输入均已识别","这只说明接口可见。实际落点、连续拖动、双指开合与压感可在「触控检查」中验证。","runtime"
    return "输入状态待核实","等待接口识别完成，再检查输入来源和系统权限。","runtime"


@dataclass(frozen=True)
class Point:
    t: float
    frame: Frame | None  # None is an explicit sampling gap


@dataclass(frozen=True)
class Comparison:
    left: Point
    right: Point
    lost: tuple
    gaps: int

    def rows(self):
        names = ("平板屏幕","显示档位",*TRACKS[1:],"辅助功能","图标键")
        return tuple(zip(names,self.left.frame.details(),self.right.frame.details()))

    def description(self):
        n = sum(a!=b for _,a,b in self.rows())
        title = f"两次读数有 {n} 项不同" if n else "两次读数相同"
        if any(self.lost):
            title += "，期间有接口或画面曾变为未识别"
        if self.gaps:
            title += f" · 期间有 {self.gaps} 段采样空档"
        return title

    def report(self):
        lines = ["DP-in 前后对照  %s → %s" % (stamp(self.left.t),stamp(self.right.t)),
                 self.description(),loss_line(self.lost)]
        for name,a,b in self.rows():
            lines.append(f"{name}  {a} → {b}" if a!=b else f"{name}  {a}（相同）")
        lines.append("仅比较 Mac 侧的两次读数。设备身份和键盘实物连接情况未核实。")
        return "\n".join(lines)


def loss_line(counts):
    return "从已识别变为未识别   屏幕 %d 次  ·  手指 %d 次  ·  笔 %d 次" % tuple(counts)


class Timeline:
    """One 3-minute, in-memory run sampled by the app's regular 1s tick."""

    def __init__(self,now,frame):
        if not isinstance(frame,Frame) or not math.isfinite(now):
            raise ValueError("invalid first sample")
        self.start = now
        self.points = [Point(0.,frame)]
        self.ended = False
        self.cursor = None

    @property
    def elapsed(self):
        return self.points[-1].t

    @property
    def index(self):
        return len(self.points)-1 if self.cursor is None else self.cursor

    @property
    def selected(self):
        return self.points[self.index]

    def observe(self,now,frame):
        t = now-self.start
        if self.ended or not math.isfinite(t) or t<self.elapsed+.5 or not isinstance(frame,Frame):
            return False
        self.ended = t>=LIMIT
        if t-self.elapsed>GAP:
            self.points.append(Point(min(LIMIT,self.elapsed+1),None))
        if t<=LIMIT:
            self.points.append(Point(t,frame))
        elif self.elapsed<LIMIT:
            # Never backdate a sample after the end, even if the timer was late.
            self.points.append(Point(float(LIMIT),self.points[-1].frame))
        return True

    def edges(self):
        return [i for i,p in enumerate(self.points) if i==0 or p.frame!=self.points[i-1].frame]

    def step(self,delta):
        candidates = self.edges()
        if delta<0:
            return next((i for i in reversed(candidates) if i<self.index),None)
        return next((i for i in candidates if i>self.index),None)

    def seek(self,t):
        self.cursor = next((i for i in range(len(self.points)-1,-1,-1)
                            if self.points[i].t<=t),0)

    def spans(self,track):
        """Coalesced intervals for one lane. The right endpoint is still current."""
        spans = []
        for point in self.points:
            code = point.frame.states[track] if point.frame else "gap"
            if not spans or spans[-1][2]!=code:
                spans.append([point.t,self.elapsed,code])
                if len(spans)>1:
                    spans[-2][1] = point.t
        return spans

    def interruptions(self,track):
        """Count observed present -> absent, excluding mode changes and gaps."""
        spans = self.spans(track)
        return [s[0] for i,s in enumerate(spans) if i and s[2]=="absent" and spans[i-1][2] in PRESENT]

    def comparison(self):
        # With no manual selection compare the start against the latest sample.
        first = self.index if self.cursor is not None else 0
        a,b = self.points[first],self.points[-1]
        if not a.frame or not b.frame or a.t>=b.t:
            return None
        lost = tuple(sum(t>a.t for t in self.interruptions(i)) for i in range(3))
        gaps = sum(not p.frame for p in self.points[first+1:])
        return Comparison(a,b,lost,gaps)

    def changed(self,i):
        now = self.points[i].frame
        if not now:
            return "暂停采样，期间状态未知"
        before = self.points[i-1].frame if i else None
        names = TRACKS+("辅助功能","图标键")
        old = before.labels() if before else ("",)*len(names)
        return "，".join("%s %s" % (name,b) for name,a,b in zip(names,old,now.labels()) if a!=b)

    def report(self,app_version="",system=""):
        def numeric(s):
            return s if type(s) is str and re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,3}",s) else "未知"

        lines = ["DP-in 接线回放 · App %s · macOS %s" % (numeric(app_version),numeric(system)),
                 "观察至 %s · 约每秒采样 · 时间相对本次开始" % stamp(self.elapsed),
                 "只说明 Mac 侧识别情况，图标键可自检不代表已连接键盘。",self.losses()]
        edges = self.edges()
        for j,i in enumerate(edges):
            if len(edges)>42 and 21<=j<len(edges)-21:
                if j==21:
                    lines.append("… 省略中间 %d 处变化 …" % (len(edges)-42))
                continue
            lines.append("%s  %s" % (stamp(self.points[i].t),self.changed(i)))
        if len(edges)>42 and self.points[-1].frame:
            lines.append("末次状态  "+"，".join(self.points[-1].frame.labels()))
        return "\n".join(lines)

    def losses(self):
        counts = [len(self.interruptions(i)) for i in range(3)]
        return loss_line(counts)
