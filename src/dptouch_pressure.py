"""Monotone pressure response and three explicit, window-local practice strokes.

A profile consists only of three per-mille values. This module never reads a
device, saves a path, or applies a setting. The default pen path bypasses it.
"""
from dataclasses import dataclass,field
import math
from statistics import median


TARGETS = (.20,.50,.80)
LEVELS = ("轻写","日常","稍重")
SAMPLES = 48
TIME_LIMIT = 180.
MIN_GAP = 60
EDGE = 40


def _valid(values):
    return (type(values) in (tuple,list) and len(values)==3 and all(type(x) is int for x in values)
            and values[0]>=EDGE and values[-1]<=1000-EDGE
            and min(b-a for a,b in zip(values,values[1:]))>=MIN_GAP)


@dataclass(frozen=True)
class Response:
    """Monotone piecewise cubic Hermite interpolation with a smooth tangent
    at each sample. Harmonic slopes never exceed twice either adjacent secant.
    """
    levels: tuple
    _pieces: tuple = field(init=False,repr=False,compare=False)

    def __post_init__(self):
        if not _valid(self.levels):
            raise ValueError("请用三档可以清楚区分的力度。")
        object.__setattr__(self,"levels",tuple(self.levels))
        x = (0.,*(v/1000 for v in self.levels),1.)
        y = (0.,*TARGETS,1.)
        spans = [b-a for a,b in zip(x,x[1:])]
        slopes = [(b-a)/w for a,b,w in zip(y,y[1:],spans)]
        joins = [2*a*b/(a+b) for a,b in zip(slopes,slopes[1:])]
        tangents = [slopes[0],*joins,slopes[-1]]
        pieces = []
        for i,w in enumerate(spans):
            a,b = tangents[i]*w,tangents[i+1]*w
            d = y[i+1]-y[i]
            pieces.append((x[i],x[i+1],y[i],a,3*d-2*a-b,a+b-2*d))
        object.__setattr__(self,"_pieces",tuple(pieces))

    @classmethod
    def read(cls,raw):
        return cls(tuple(raw)) if _valid(raw) else None

    def curve(self,p):
        if p<=0 or p>=1:
            return 0. if p<=0 else 1.
        for lo,hi,start,a,b,c in self._pieces:
            if p<=hi:
                t = (p-lo)/(hi-lo)
                return start+t*(a+t*(b+t*c))
        return 0.

    def input_at(self,y):
        # UI only. One monotonic segment and accuracy well above sensor resolution.
        if y<=0 or y>=1:
            return 0. if y<=0 else 1.
        for i,end in enumerate((*TARGETS,1.)):
            if y<=end:
                lo,hi = self._pieces[i][:2]
                for _ in range(28):
                    x = (lo+hi)/2
                    if self.curve(x)<y:
                        lo = x
                    else:
                        hi = x
                return (lo+hi)/2
        return 0.


def demo(levels):
    """A synthetic soft-to-firm-to-soft ramp, unrelated to any user's handwriting."""
    stops = (0.,*(v/1000 for v in levels),0.)
    count = 4*24
    return tuple((stops[i//24]+(stops[i//24+1]-stops[i//24])*(.5-.5*math.cos(math.pi*(i%24)/24)))
                 for i in range(count))+(0.,)


def pressure(value):
    return type(value) in (int,float) and 0<=value<=1


class StrokeBins:
    """Bounded pressure bins along a left-to-right line. No times or Y coordinates."""
    def __init__(self):
        self.bins = [None]*SAMPLES
        self.first = self.last = None

    def add(self,x,value):
        if not pressure(x) or not pressure(value) or not value:
            return
        i = min(SAMPLES-1,int(x*SAMPLES))
        if self.first is None:
            self.first = i
        self.last = i
        self.bins[i] = value

    def enough(self):
        return (self.first is not None and self.first<=8 and self.last>=SAMPLES-9 and
                all(sum(x is not None for x in self.bins[i:i+12])>=4 for i in (0,12,24,36)))

    def level(self):
        if not self.enough():
            raise ValueError("从左侧圆点开始，匀速划到右侧圆点后抬笔。")
        # Ignore initial contact, lift-off and momentary spikes.
        core = sorted(x for x in self.bins[7:-7] if x is not None)
        if core[len(core)*9//10]-core[len(core)//10]>.26:
            raise ValueError("这笔的力度起伏较大，请保持相近力度再划一次。")
        result = round(median(core)*1000)
        if result<EDGE:
            raise ValueError("这笔太轻，请保持笔尖接触，再划一次。")
        if result>1000-EDGE:
            raise ValueError("这笔接近满压，请放轻一点再试。")
        return result

    def preview(self):
        if not self.enough():
            raise ValueError("请从左向右划过试写区，可由轻到重再放轻。")
        result = list(self.bins)
        previous = None
        for i,amount in enumerate(self.bins):
            if amount is None:
                continue
            if previous is not None:
                for j in range(previous+1,i):
                    t = (j-previous)/(i-previous)
                    result[j] = self.bins[previous]*(1-t)+amount*t
            previous = i
        return tuple(x or 0. for x in result)


class Lesson:
    """Build a suggestion and replay a common pressure sequence in both curves."""
    def __init__(self,original,example=None):
        self.original = original
        self.stage = 0
        self.values = [None,None,None]
        self.stroke = self.response = self.example = None
        self.pattern = ()
        self.hint = ""
        if example is not None:
            self.example = self.response = Response(example)
            self.values = list(example)
            self.pattern = demo(example)
            self.stage = 3

    @property
    def reviewing(self):
        return self.stage==3

    def choose(self,index):
        if self.example or type(index) is not int or not 0<=index<3:
            return
        if index!=0 and self.values[index-1] is None:
            return
        self.stage,self.stroke,self.hint = index,None,""
        self.response,self.pattern = None,()

    def start(self,x,output):
        self.stroke = None
        self.hint = ""
        if self.example or not pressure(x) or x>.18 or not pressure(output):
            self.hint = "请从左侧圆点起笔。"
            return
        self.stroke = StrokeBins()
        self.feed(x,output)

    def feed(self,x,output):
        if self.stroke is not None and pressure(output):
            self.stroke.add(x,self.original.input_at(output))

    def finish(self):
        stroke,self.stroke = self.stroke,None
        if stroke is None:
            return
        try:
            if self.reviewing:
                self.pattern = stroke.preview()
                self.hint = "两条示意线使用刚才同一笔的力度。"
                return
            i = self.stage
            value = stroke.level()
            if i and value-self.values[i-1]<MIN_GAP:
                raise ValueError("两档力度太接近。可以重写上一档，保持自然用力。")
            if i<2 and self.values[i+1] is not None and self.values[i+1]-value<MIN_GAP:
                raise ValueError("与下一档太接近，请放轻一些，或重新开始。")
            self.values[i] = value
            if None in self.values:
                self.stage = self.values.index(None)
                return
            self.response = Response(tuple(self.values))
            self.pattern = demo(self.values)
            self.stage = 3
        except ValueError as e:
            self.hint = str(e)

    def discard(self):
        self.values = [None,None,None]
        self.stroke = self.response = self.example = None
        self.pattern = ()
        self.stage,self.hint = 0,""
