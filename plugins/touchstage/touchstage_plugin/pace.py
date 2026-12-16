"""Aggregate audience exposure by public page. No content, paths or event log."""
from dataclasses import dataclass
import math

BLACK = ("暂黑",0)
LIMIT = 180


def scene(controller):
    if controller.live and controller.blank:
        return BLACK,False
    page = controller.output()
    return ("白板" if page.whiteboard else "PDF",page.index+1),controller.held is not None


def label(key):
    kind,index = key
    return f"{kind}   {index}" if index else kind


def duration(seconds):
    minutes,sec = divmod(int(max(0,seconds)),60)
    hours,minutes = divmod(minutes,60)
    return (f"{hours}:" if hours else "")+f"{minutes:02d}:{sec:02d}"


def difference(value):
    if abs(value)<.5:
        return "相近"
    return ("多 " if value>0 else "少 ")+duration(round(abs(value)))


@dataclass(frozen=True)
class Use:
    seconds: float = 0.
    visits: int = 0
    held: float = 0.


@dataclass(frozen=True)
class Line:
    key: tuple
    current: Use
    previous: Use


class Session:
    def __init__(self):
        self.current,self.previous = {},{}
        self.scene,self.last = None,None
        self.cursor = 0.
        self.minutes = 0

    def adjust(self,delta):
        self.minutes = min(LIMIT,max(0,self.minutes+delta))

    def sync(self,elapsed,scene):
        """Debit the page previously on screen up to the next transition.

        Elapsed comes from the presenter's monotonic stopwatch, including
        pauses. A zero-duration page, e.g. while browsing paused, is ignored.
        """
        if not math.isfinite(elapsed) or elapsed<0:
            return
        if elapsed<self.cursor:
            self.next_round()
        delta = elapsed-self.cursor
        if delta>0:
            key,frozen = self.scene or scene
            use = self.current.get(key,Use())
            self.current[key] = Use(use.seconds+delta,use.visits+int(key!=self.last),
                                    use.held+(delta if frozen and key!=BLACK else 0.))
            self.last = key
        self.cursor,self.scene = elapsed,scene

    def next_round(self):
        if self.current:
            self.previous,self.current = self.current,{}
        self.cursor = 0.
        self.last = None

    def rows(self,longest=False):
        keys = tuple(dict.fromkeys((*self.current,*self.previous)))
        rows = [Line(k,self.current.get(k),self.previous.get(k)) for k in keys]
        if longest:
            rows.sort(key=lambda r:-r.current.seconds if r.current else 0)
        return rows

    def total(self,old=False):
        return math.fsum(row.seconds for row in (self.previous if old else self.current).values())

    def display(self,elapsed):
        if not self.minutes:
            return duration(elapsed),None
        budget = self.minutes*60
        left = budget-elapsed
        if left<0:
            return "超时 "+duration(-left),"late"
        return "余 "+duration(math.ceil(left)),"soon" if left<=max(30,budget*.1) else None

    def report(self):
        if not self.current and not self.previous:
            raise ValueError("请先完成一次计时。")
        # Text labels are fixed. Emit non-negative values and blank cells
        # for unvisited pages. Frozen seconds are a subset, never added twice.
        lines = ["内容\t公开页码\t本轮秒数\t出现次数\t其中定格秒数\t上轮秒数\t上轮次数\t上轮定格秒数"]
        def cells(use):
            return ("","","") if not use else (f"{use.seconds:.2f}",str(use.visits),f"{use.held:.2f}")
        for row in self.rows():
            kind,index = row.key
            lines.append("\t".join((kind,str(index) if index else "",*cells(row.current),*cells(row.previous))))
        now = f"{self.total():.2f}" if self.current else ""
        prior = f"{self.total(True):.2f}" if self.previous else ""
        lines.append(f"合计\t\t{now}\t\t\t{prior}\t\t")
        if self.minutes:
            lines.append(f"当前目标\t\t{self.minutes*60}")
        lines.append("暂黑计入总用时。定格已计入对应页面。白板按当时页码统计。")
        return "\n".join(lines)
