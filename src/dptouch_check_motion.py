"""Two movement exercises, active only inside the voluntary tablet check.

The HID callback can see individual elements, not complete reports. Collapse
nearby axis updates but never coalesce a change of active slots. All analysis,
including projection to the visible window, takes place on the UI thread.
"""
from collections import deque
import math
from statistics import median


LINE, SPREAD = "line", "spread"
TASKS = (LINE,SPREAD)
QUEUE = 256
JOIN = .002


class Frames:
    """Small bounded handoff. Overflow invalidates a run instead of hiding a gap."""
    def __init__(self):
        self.frames = deque(maxlen=QUEUE)
        self.over = False
        self.origin = -math.inf
        self.ids = ()

    def add(self,contacts,now):
        ids = tuple(p[0] for p in contacts)
        if self.frames and self.ids==ids and 0<=now-self.origin<JOIN:
            self.frames[-1] = contacts
        else:
            self.over |= len(self.frames)==QUEUE
            self.frames.append(contacts)
            self.origin = now
            self.ids = ids

    def drain(self):
        batch = tuple(self.frames),self.over
        self.frames.clear()
        self.over = False
        return batch


class Trail:
    """Count ordered checkpoints. A lift is a fact, a hardware fault is not."""
    def __init__(self,goals,radius,jump):
        self.goals,self.radius,self.jump = goals,radius,jump
        self.points = deque(maxlen=1536)
        self.flags = deque(maxlen=48)
        self.active = None
        self.reached = self.sections = self.leaps = 0
        self.last = None

    @property
    def done(self):
        return self.reached==len(self.goals)

    def end(self):
        self.active = None

    def move(self,index,p):
        if self.done:
            return
        near = math.dist(self.goals[self.reached],p)<=self.radius
        if not self.reached and not near:
            return
        split = self.active!=index
        if split:
            self.sections += 1
            self.active = index
        elif math.dist(self.last,p)>self.jump:
            self.leaps += 1
            split = True
        if split and self.points:
            self.flags.append((self.last,p))
            self.points.append(None)
        # Keep the extents and direction changes, skip sub-point noise.
        if split or near or math.dist(self.points[-1],p)>.9:
            self.points.append(p)
        self.last = p
        self.reached += int(near)


class Line:
    """One serpentine route with independent digitizer and window evidence."""
    def __init__(self,size):
        w,h = self.size = size
        m = min(size)
        x,y = max(61.,w*.106),max(119.,h*.163)
        self.goals = ((x,y),(w-x,y),(w-x,h/2),(x,h/2),(x,h-y),(w-x,h-y))
        self.radius = min(44.,max(30.,m*.057))
        jump = min(156.,max(58.,m*.125))
        self.sensor = Trail(self.goals,self.radius,jump)
        self.window = Trail(self.goals,self.radius,jump)
        self.extra = self.outside = self.overflow = False
        self.drag = False

    def put(self,contacts):
        if self.sensor.done or self.overflow:
            return
        if contacts is None:
            self.outside = True
        if not contacts or len(contacts)!=1:
            self.sensor.end()
            if contacts and len(contacts)>1:
                self.extra = True
            return
        i,x,y = contacts[0]
        if not (0<=x<=self.size[0] and 61<=y<=self.size[1]-66):
            self.sensor.end()
            return
        self.sensor.move(i,(x,y))

    def mouse(self,kind,p):
        """Only the view's own mouse-down sequence counts as a window stroke."""
        if kind=="down":
            self.window.end()
            self.drag = True
        if not self.drag or kind not in ("down","drag","up"):
            return
        x,y = p
        if math.isfinite(x) and math.isfinite(y) and 0<=x<=self.size[0] and 61<=y<=self.size[1]-66:
            self.window.move(0,p)
        else:
            self.window.end()
        if kind=="up":
            self.drag = False
            self.window.end()

    @property
    def done(self):
        return self.sensor.done and self.window.done

    @property
    def detail(self):
        a,b = self.sensor,self.window
        return (f"接口 {a.reached}/6 · {a.sections} 段    "
                f"窗口 {b.reached}/6 · {b.sections} 段")

    def findings(self):
        a,b = self.sensor,self.window
        def row(title,tip,ok=False):
            return title,self.detail,tip,ok
        if self.overflow:
            return row("样本未收全","本次检查处理不及，请重来，慢速连线。")
        if self.extra:
            return row("出现额外触点","请用单指连线，让手掌离开屏幕再重试。")
        if self.outside:
            return row("触点超出画面","请核对黑边和画面范围，沿引导线重试。")
        if a.sections>1 or a.leaps:
            title = "接口轨迹分段" if a.sections>1 else "接口有大跨度"
            return row(title,f"大跨度 {a.leaps} 次。保持不抬手，慢划复查标记处。")
        if not a.done:
            return row("接口连线未完成","从 1 开始一笔划到 6，先核对九点落位。")
        if not b.reached:
            return row("只见接口连线","窗口未从 1 收到拖动，请核对手指模式和权限。")
        if b.sections>1 or b.leaps:
            return row("窗口拖动不连续",f"窗口大跨度 {b.leaps} 次。请慢划复查蓝线分段处。")
        if not b.done:
            return row("窗口连线未完成","接口已到终点，核对蓝线末端及系统手势。")
        return row("两条轨迹均已连通","接口与窗口均从 1 连到 6，未观察到分段。",True)


class Spread:
    """One complete out-and-back with the same pair of slots, in logical points.

    An enlarged example reacts only to contact spacing. It does not consume
    gestures, query a global input stream, or imply the OS zoomed a window.
    """
    OPEN,CLOSE = 1.55,1.20

    def __init__(self,size):
        w,h = size
        self.span = min(w*.28,h*.32,205.)
        self.center = w*.5,h*.5
        self.phase = 0
        self.ids = ()
        self.samples = deque(maxlen=3)
        self.base = self.peak = self.ratio = self.best = 0.
        self.extra = self.overflow = self.outside = False
        self.breaks = 0

    @property
    def done(self):
        return self.phase==3

    def _reset(self):
        self.breaks += int(bool(self.phase))
        self.ids = ()
        self.phase = 0
        self.samples.clear()
        self.peak = self.base = self.ratio = 0.

    def put(self,contacts):
        if self.done or self.overflow:
            return
        if contacts is None:
            self.outside = True
        if not contacts or len(contacts)!=2:
            if contacts and len(contacts)>2:
                self.extra = True
            self._reset()
            return
        a,b = sorted(contacts)
        ids = a[0],b[0]
        if ids!=self.ids:
            self._reset()
            self.ids = ids
        w,h = (v*2 for v in self.center)
        if (ids[0]==ids[1] or not all(0<=x<=w and 61<=y<=h-66 for _,x,y in contacts)):
            self._reset()
            return
        distance = math.dist(a[1:],b[1:])
        if distance<self.span*.24:
            self._reset()
            return
        if not self.base:
            # Avoid assuming stationary fingers generate recurring reports.
            if not self.span*.64<=distance<=self.span*1.36:
                return
            self.phase = 1
            self.base = distance
            self.samples.extend([distance]*2)
        self.samples.append(distance)
        self.ratio = median(self.samples)/self.base
        self.peak = max(self.peak,self.ratio)
        self.best = max(self.best,self.peak)
        if self.phase==1 and self.ratio>=self.OPEN:
            self.phase = 2
        elif self.phase==2 and self.ratio<=self.CLOSE:
            self.phase = 3

    @property
    def detail(self):
        peak = self.peak if self.done else self.best
        text = f"最宽 {peak:.2f} 倍" if peak else "等待两指落位"
        return f"{text}    ·    未完成 {self.breaks} 次"

    def findings(self):
        def row(title,tip,ok=False):
            return title,self.detail,tip,ok
        if self.overflow:
            return row("样本未收全","本次检查处理不及，请重来，慢速开合。")
        if self.done:
            return row("同一对触点完成开合","只验证平板屏幕的触点距离，缩放取决于系统与应用。",True)
        if self.extra:
            return row("出现额外触点","请只用两根手指，手掌离开屏幕。")
        if self.outside:
            return row("触点超出画面","请核对画面范围，保持两指都在检查区内。")
        if self.breaks:
            return row("开合途中失去双指","双指可能抬起或换位，请保持两指接触再慢试一次。")
        if self.phase==2:
            return row("分开后未收拢","两指不离屏，收回到初始距离附近。")
        return row("等待两指分开","同时按住两个内圈，再慢慢向外分开。")
