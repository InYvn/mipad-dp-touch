"""Local, order-preserving visual page alignment. No PDF text extraction.

Render one small opaque thumbnail per step. A packed representation lets us
compare two papers by counting overlapping ink levels across their channels.
Use a global alignment so a single insertion cannot shift every later page.
"""
from dataclasses import dataclass
import math

import Quartz as Q

from . import compare as D


EDGE = 64
DEPTH = bytes(sum(1<<i for i,t in enumerate((250,238,216,182,142,100,62,25)) if v<t)
              for v in range(256))
GAP = 280
CAUTION = 745
NEAR = 45
MAX_HISTORY = 48
MATCH,UNSURE,ONLY_A,ONLY_B,MANUAL = range(5)
LABELS = ("对应","待核对","仅 A","仅 B","已指定")


@dataclass(frozen=True)
class Print:
    ink: int
    aspect: float
    size: int
    blank: bool


def fingerprint(doc,index):
    w,h = doc.sizes[index]
    space = Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB)
    data = bytearray(EDGE*EDGE*4)
    context = Q.CGBitmapContextCreate(data,EDGE,EDGE,8,EDGE*4,space,D.FORMAT)
    if not context:
        raise ValueError("无法准备缩略图。")
    Q.CGContextSetRGBFillColor(context,1.,1.,1.,1.)
    Q.CGContextFillRect(context,((0,0),(EDGE,EDGE)))
    Q.CGContextSetInterpolationQuality(context,Q.kCGInterpolationHigh)
    doc.draw(context,index,(0.,0.,EDGE,EDGE))
    Q.CGContextFlush(context)
    # White paper, matte edges and opaque alpha all map to zero.
    bits = int.from_bytes(data.translate(DEPTH),"little")
    count = bits.bit_count()
    return Print(bits,w/h,count,count<42 or len(set(zip(data[::4],data[1::4],data[2::4])))==1)


def _common(prints):
    if len(prints)<2:
        return 0
    # Exclude repeated headers, paper tint, or rules at exactly the same
    # locations. A document consisting of repeats needs its whole signature.
    overlap = prints[0].ink
    same = True
    for page in prints[1:]:
        overlap &= page.ink
        if not overlap:
            return 0
        same &= page.ink==prints[0].ink
    return 0 if same else overlap


def prepare(prints,common):
    return tuple((item,item.ink & ~common,(item.ink & ~common).bit_count()) for item in prints)


def similarity(left,right):
    a,x,wx = left
    b,y,wy = right
    aspect = min(a.aspect,b.aspect)/max(a.aspect,b.aspect)
    if aspect<.55:
        return 0
    penalty = min(1.,aspect+.012)**2
    if a.ink==b.ink:
        return round(1000*penalty)
    if a.blank!=b.blank:
        return 0
    overlap = 2*(x&y).bit_count()
    local = overlap/max(1,wx+wy)
    # The same common bits were removed on both sides.
    total = (overlap+a.size-wx+b.size-wy)/max(1,a.size+b.size)
    return round(1000*penalty*(.82*local+.18*total))


def align(scores):
    """Needleman-Wunsch with a linear gap and deterministic tie breaking.

    At most 300 x 300. Keep one cost row and a byte per traceback decision.
    A weak candidate loses to two unmatched pages. Repeated close alternatives
    are deliberately surfaced for review even if the best path is unique.
    """
    n,m = len(scores),len(scores[0])
    directions = [bytearray(m+1) for _ in range(n+1)]
    previous = [j*GAP for j in range(m+1)]
    for i,row in enumerate(scores,1):
        current = [i*GAP]
        paths = directions[i]
        for j,score in enumerate(row,1):
            match = previous[j-1]+1000-score
            left = current[-1]+GAP
            up = previous[j]+GAP
            if match<=min(left,up):
                current.append(match)
            elif up<left:
                current.append(up)
                paths[j] = 1
            else:
                current.append(left)
                paths[j] = 2
        previous = current
    pairs = []
    i,j = n,m
    while i or j:
        if not j or (i and directions[i][j]==1):
            i -= 1
            pairs.append((i,None))
        elif not i or directions[i][j]==2:
            j -= 1
            pairs.append((None,j))
        else:
            i -= 1
            j -= 1
            pairs.append((i,j))
    return tuple(reversed(pairs))


def relink(rows,a,b):
    """Keep both orders. Only break the minimum interval crossed by a manual link."""
    if type(a)!=int or type(b)!=int or min(a,b)<0:
        raise ValueError("页码无效。")
    first = next((i for i,row in enumerate(rows) if row[0]==a),None)
    second = next((i for i,row in enumerate(rows) if row[1]==b),None)
    if first is None or second is None:
        raise ValueError("页码无效。")
    low,high = sorted((first,second))
    before,after = [],[]
    for x,y in rows[low:high+1]:
        if x is not None and x!=a:
            (before if x<a else after).append((x,None))
        if y is not None and y!=b:
            (before if y<b else after).append((None,y))
    return (*rows[:low],*before,(a,b),*after,*rows[high+1:]),low+len(before)


class Job:
    """Build proposals only. Cancellation or failure leaves the original session intact."""
    def __init__(self,session):
        self.docs,self.before = session.docs,session.order
        self.counts = self.before.counts
        if not all(self.docs) or any(type(n)!=int or not 1<=n<=300 for n in self.counts):
            raise ValueError("需要两份有效的文件。")
        self.samples = [[],[]]
        self.inputs = None
        self.scores = []
        self.rows = self.initial = ()
        self.manual = frozenset()
        self.flags = {}
        self.past,self.future = [],[]
        self.position = self.selected = 0
        self.total = sum(self.counts)+math.ceil(self.counts[0]/4)
        self.cancelled = False

    @property
    def ready(self):
        return bool(self.rows) and not self.cancelled

    def matches(self,session):
        return not self.cancelled and session and session.docs is self.docs and session.order==self.before

    def cancel(self):
        self.cancelled = True
        self.inputs = self.docs = self.before = None
        self.samples = []
        self.rows = self.initial = ()
        self.scores.clear()
        self.flags.clear()
        self.past.clear()
        self.future.clear()
        self.manual = frozenset()

    def step(self,session):
        if self.ready or not self.matches(session):
            raise ValueError("校对内容已变化。")
        if self.position<sum(self.counts):
            side = int(self.position>=self.counts[0])
            data = self.samples[side]
            data.append(fingerprint(self.docs[side],len(data)))
            self.position += 1
            return
        if not self.inputs:
            common = _common(self.samples[0])&_common(self.samples[1])
            self.inputs = tuple(prepare(s,common) for s in self.samples)
        a,b = self.inputs
        for page in a[len(self.scores):len(self.scores)+4]:
            self.scores.append(tuple(similarity(page,q) for q in b))
        self.position += 1
        if len(self.scores)==len(a):
            self.inputs = None
            self.initial = align(self.scores)
            self.rows = self.before.rows or self.initial
            self.selected = self.before.cursor if self.before.rows else next(
                (i for i,row in enumerate(self.rows) if self.status(row)!=MATCH),0)

    def status(self,row):
        i,j = row
        if i is None:
            return ONLY_B
        if j is None:
            return ONLY_A
        if row in self.manual:
            return MANUAL
        if row not in self.flags:
            self.flags[row] = self.evaluate(i,j)
        return self.flags[row]

    def evaluate(self,i,j):
        score = self.scores[i][j]
        if (score<CAUTION or self.samples[0][i].blank or self.samples[1][j].blank or
                any(s>=score-NEAR for k,s in enumerate(self.scores[i]) if k!=j) or
                any(r[j]>=score-NEAR for k,r in enumerate(self.scores) if k!=i)):
            return UNSURE
        return MATCH

    @property
    def summary(self):
        matched = sum(None not in r for r in self.rows)
        return matched,self.counts[0]-matched,self.counts[1]-matched,sum(
            self.status(r)==UNSURE for r in self.rows)

    def jump(self,gaps):
        wanted = (ONLY_A,ONLY_B) if gaps else (UNSURE,)
        for n in range(1,len(self.rows)+1):
            i = (self.selected+n)%len(self.rows)
            if self.status(self.rows[i]) in wanted:
                self.selected = i
                break

    def remember(self,rows,index,manual):
        if (self.rows,self.manual)!=(rows,manual):
            self.past.append((self.rows,self.selected,self.manual))
            del self.past[:-MAX_HISTORY]
            self.future.clear()
        self.rows,self.selected,self.manual = rows,index,manual

    def split(self):
        a,b = self.rows[self.selected]
        if a is None or b is None:
            return
        i = self.selected
        self.remember((*self.rows[:i],(a,None),(None,b),*self.rows[i+1:]),i,self.manual-{(a,b)})

    def pair(self,a,b):
        rows,index = relink(self.rows,a,b)
        self.remember(rows,index,(self.manual.intersection(rows))|{(a,b)})

    def undo(self,redo=False):
        past,future = (self.future,self.past) if redo else (self.past,self.future)
        if past:
            future.append((self.rows,self.selected,self.manual))
            self.rows,self.selected,self.manual = past.pop()

    def proposal(self):
        return self.before.mapped(self.rows,self.selected)
