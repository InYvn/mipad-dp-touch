"""DP-in picture cards. Only people judge the image. No screen readback."""
from dataclasses import dataclass, replace
from math import isfinite


LIMIT = 120
MOTION = 20
CARDS = (
    ("边界与比例", "边缘缺失或变形", "看四个角的编号和最外圈彩边。", "圆应当是正圆，内框应当四边等距。"),
    ("文字与细线", "字边模糊或条纹合并", "对照小字的边缘和横竖条纹。", "线宽按绘图像素标注，输出仍可能缩放。"),
    ("灰阶与渐变", "亮暗层次难分", "看最暗和最亮的几档能否分开。", "再看中央渐变是否有明显分带或偏色。"),
    ("纯色", "存在异色点或色块", "在 Mac 上逐个选色，留意整幅画面。", "纯色会铺满平板，不会自动切换。"),
    ("移动", "移动不均或有拖影", "开始后跟随两行圆点，观察边缘。", "节奏也受 Mac 绘制负荷影响，不能测帧率。"),
)
COLORS = (("黑",0),("灰",0x808080),("白",0xFFFFFF),
          ("红",0xFF0000),("绿",0x00FF00),("蓝",0x0000FF))
SOLID, MOVE = 3,4
OK, ISSUE = 1,2
LABELS = ("未记录","正常","有疑问")
EMPTY = (0,)*len(CARDS)


@dataclass(frozen=True)
class Target:
    primary: int
    main: tuple
    tablet: int
    frame: tuple
    rotation: int
    scale: float
    hz: float
    framebuffer: tuple

    def label(self):
        hz = f"{self.hz:g} Hz" if self.hz else "刷新率未知"
        return f"{self.frame[2]} × {self.frame[3]} 点  ·  {self.scale:g}×  ·  {hz}  ·  {self.rotation}°"


def _number(x):
    return type(x) in (float,int) and -100000 <= x <= 100000


def _rect(r):
    if (isinstance(r,(list,tuple)) and len(r)==4 and
            all(_number(v) and int(v)==v for v in r) and min(r[2:])>=1):
        return tuple(map(int,r))


def target(layout,scale,mode):
    """Only accept a verified, independent extension with room for Mac controls."""
    if not isinstance(layout,dict) or layout.get("mirrored") is not False or layout.get("pen_area"):
        return None
    p,t = layout.get("primary"),layout.get("tablet")
    if (type(p)!=int or type(t)!=int or min(p,t)<=0 or p==t or layout.get("drawing")!=t
            or not _number(scale) or scale not in (1,2,3,4) or not isinstance(mode,dict)):
        return None
    hz,turn = mode.get("hz"),layout.get("rotation")
    size = tuple(mode.get(k) for k in ("w","h","pw","ph"))
    if (not _number(hz) or not 0<=hz<=1000 or not _number(turn) or turn not in (0,90,180,270)
            or not all(_number(v) and int(v)==v and 1<=v<=32768 for v in size)):
        return None
    screens = layout.get("screens")
    if not isinstance(screens,(list,tuple)) or not all(isinstance(s,dict) for s in screens):
        return None
    a,b = [[s for s in screens if s.get("id")==did] for did in (p,t)]
    if len(a)!=1 or len(b)!=1 or b[0].get("builtin") is not False or b[0].get("rotation")!=turn:
        return None
    main,tablet = _rect(a[0].get("visible")),_rect(b[0].get("frame"))
    if (not main or not tablet or min(tablet[2:])<480 or max(tablet[2:])>16384
            or sorted(size[:2])!=sorted(tablet[2:])):
        return None
    if all(main[i]<tablet[i]+tablet[i+2] and tablet[i]<main[i]+main[i+2] for i in (0,1)):
        return None
    return Target(p,main,t,tablet,int(turn),float(scale),round(hz,1),tuple(map(int,size[2:])))


@dataclass(frozen=True)
class Result:
    source: Target
    marks: tuple = EMPTY

    def mark(self,card,value):
        if (type(card)!=int or not 0<=card<len(CARDS)
                or type(value)!=int or value not in range(len(LABELS))):
            raise ValueError("无效记录")
        return replace(self,marks=(*self.marks[:card],value,*self.marks[card+1:]))

    def count(self):
        return sum(bool(m) for m in self.marks)


class Session:
    """Keep A and B intact even across a disconnect. Never tag old marks with a new mode."""
    def __init__(self):
        self.a = self.b = None
        self.live = None
        self.ends = self.started = None

    def begin(self,source,now):
        if not isinstance(source,Target) or self.live or not isfinite(now):
            return False
        if self.b and self.b.source!=source:
            if self.b.count():
                return False
            self.b = None
        self.live = source
        self.b = self.b or Result(source)
        self.ends = now+LIMIT
        self.started = None
        return True

    def running(self,now):
        return self.live is not None and self.ends-LIMIT<=now<self.ends

    def stop(self):
        self.live = self.ends = self.started = None
        if self.b and not self.b.count():
            self.b = None

    def mark(self,card,value,now):
        if not self.running(now):
            return False
        self.b = self.b.mark(card,value)
        return True

    def save(self):
        if self.a or not self.b or not self.b.count():
            return False
        self.stop()
        self.a,self.b = self.b,None
        return True

    def clear(self):
        self.stop()
        if self.b:
            self.b = None
        else:
            self.a = None

    def elapsed(self,now):
        if self.started is not None and self.started<=now<self.started+MOTION:
            return now-self.started

    def report(self):
        rows = [(name,row) for name,row in (("A",self.a),("B" if self.a else "本次",self.b))
                if row and row.count()]
        if not rows:
            return ""
        lines = ["DP-in 画面检查 · 人工观察","刷新率为系统报告值，倍率为绘图倍率。"]
        for name,row in rows:
            w,h = row.source.framebuffer
            lines.append(f"{name}  {row.source.label()}  ·  帧缓冲 {w} × {h}")
        for index,(title,*_) in enumerate(CARDS):
            line = "   ".join(f"{name} {LABELS[row.marks[index]]}" for name,row in rows)
            lines.append(f"{title}    {line}")
        lines.append("仅供对照，不测量面板像素、色准或实际帧率。")
        return "\n".join(lines)


def travel(elapsed,speed,distance):
    """Bounce in logical points. Do not put the system-reported rate in the equation."""
    t = elapsed*speed % (2*distance)
    return min(t,2*distance-t)
