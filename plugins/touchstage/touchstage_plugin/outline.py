"""Presenter-only page browser and an explicit, non-destructive presentation order."""
import math
import re
import unicodedata

FILTERS = {"all":"全部","marks":"批注","private":"笔记","steps":"分步","list":"清单"}
MAX_INPUT = 3500
MAX_SLOTS = 12


def checked(order,count):
    if (not isinstance(order,(tuple,list)) or not 0<len(order)<=count
            or any(type(i) is not int or not 0<=i<count for i in order)
            or len(set(order))!=len(order)):
        raise ValueError("请指定有效且不重复的页码。")
    return tuple(order)


def parse(value,count):
    """Convert 1-based ascending/descending ranges. Reject duplicates and omissions."""
    if type(value) is not str or not 0<len(value)<=MAX_INPUT:
        raise ValueError("请按讲解顺序输入页码。")
    text = unicodedata.normalize("NFKC",value.strip()).replace("、",",")
    text = re.sub(r"\s*[-–—~]\s*","-",text)
    text = re.sub(r"\s*,\s*",",",text)
    values = []
    for token in re.split(r",|\s+",text):
        match = re.fullmatch(r"([0-9]{1,3})(?:-([0-9]{1,3}))?",token)
        if not match:
            raise ValueError("用逗号或空格分隔页码，连续页可写成 3-6。")
        a,b = (int(s or match[1]) for s in match.groups())
        if not (1<=a<=count and 1<=b<=count):
            raise ValueError(f"页码应在 1 到 {count} 之间。")
        step = 1 if b>=a else -1
        for n in range(a,b+step,step):
            if n-1 in values:
                raise ValueError(f"第 {n} 页重复，请只填写一次。")
            values.append(n-1)
    return checked(values,count)


def describe(items):
    pieces = []
    i = 0
    while i<len(items):
        start = items[i]
        j = i+1
        if j<len(items) and abs(items[j]-start)==1:
            step = items[j]-start
            while j<len(items) and items[j]==items[j-1]+step:
                j += 1
        if j-i>=3:
            pieces.append(f"{start+1}-{items[j-1]+1}")
            i = j
        else:
            pieces.append(str(start+1))
            i += 1
    return ", ".join(pieces)


def sequence(deck):
    if deck.personal:
        deck = deck.source
    return deck.order or range(len(deck))


def position(deck):
    ids = sequence(deck)
    return ids.index(deck.index),len(ids)


def neighbor(deck,direction):
    ids = sequence(deck)
    index = ids.index(deck.index)+direction
    return ids[index] if 0<=index<len(ids) else None


def layout(w,h):
    """At most twelve thumbnails, even when presenting on a wall-sized display."""
    cols = min(4,max(3,int((w-26)//219)))
    rows = min(4,max(2,int((h-197)//148)),MAX_SLOTS//cols)
    width,height = (w-30)/cols,(h-193)/rows
    frames = []
    for i in range(cols*rows):
        row,col = divmod(i,cols)
        frames.append((15+col*width,h-63-(row+1)*height,width-7,height-8))
    return tuple(frames)


class Browser:
    def __init__(self,source,notes):
        self.source = source
        self.total = len(source)
        self.current = source.index
        self.groups = {
            "all":tuple(range(self.total)),
            "marks":tuple(i for i,b in enumerate(source.boards) if b.strokes),
            "steps":tuple(i for i,page in enumerate(source.steps.pages) if page.boxes),
            "private":tuple(i for i,b in enumerate(notes.boards) if b.strokes)
                      if notes and notes.source is source else (),
        }
        self.original = tuple(source.order)
        self.draft = self.original
        self.history = []
        self.editing = False
        self.kind = "list" if self.original else "all"
        self.selected = self.current
        self.slots = 6
        self.page = 0
        self.align()

    def pages(self,kind):
        return self.draft if kind=="list" else self.groups[kind]

    @property
    def ids(self):
        return self.pages(self.kind)

    @property
    def visible(self):
        offset = self.page*self.slots
        return self.ids[offset:offset+self.slots]

    @property
    def count(self):
        return max(1,math.ceil(len(self.ids)/self.slots))

    @property
    def allowed(self):
        return (not self.editing and self.selected in self.visible
                and (not self.original or self.selected in self.original))

    def align(self,focus=None):
        rows = self.ids
        if focus in rows:
            self.selected = focus
        if self.selected in rows:
            self.page = rows.index(self.selected)//self.slots
        else:
            self.page = min(self.page,self.count-1)
            self.selected = self.visible[0] if self.visible else None

    def show(self,kind):
        if kind in FILTERS:
            self.kind = kind
            self.page = 0
            self.align()

    def turn(self,delta):
        new = max(0,min(self.count-1,self.page+delta))
        if new!=self.page:
            self.page = new
            self.selected = self.visible[0] if self.visible else None

    def locate(self,index):
        if type(index) is not int or not 0<=index<self.total:
            raise ValueError(f"页码应在 1 到 {self.total} 之间。")
        if index not in self.ids:
            self.kind = "all"
        self.align(index)

    def edit(self):
        self.editing = True
        self.show("list" if self.draft else "all")

    def back(self):
        self.editing = False
        self.draft = self.original
        self.history.clear()
        self.show("list" if self.original else "all")
        self.locate(self.current)

    def _replace(self,items):
        if not self.editing:
            return
        items = checked(items,self.total) if items else ()
        if items!=self.draft:
            self.history = self.history[-31:]+[self.draft]
            self.draft = items
        self.align()

    def undo(self):
        if self.history and self.editing:
            self.draft = self.history.pop()
            self.align()

    def set_text(self,text):
        if not self.editing:
            return
        items = parse(text,self.total)
        self._replace(items)
        self.show("list")
        self.locate(items[0])

    def choose(self,index):
        if index not in self.visible:
            return
        self.selected = index
        if self.editing and self.kind!="list":
            if index in self.draft:
                self.remove()
            else:
                self._replace(self.draft+(index,))

    def clear(self):
        self._replace(())

    def remove(self):
        self._replace(tuple(i for i in self.draft if i!=self.selected))

    def shift(self,delta):
        if self.kind!="list" or self.selected not in self.draft:
            return
        pos = self.draft.index(self.selected)
        dest = pos+delta
        if 0<=dest<len(self.draft):
            row = list(self.draft)
            row.insert(dest,row.pop(pos))
            self._replace(row)

    def apply(self,op):
        if self.source.index!=self.current or self.source.order!=self.original or len(self.source)!=self.total:
            raise ValueError("讲稿已经变化，请重新打开总览。")
        if op=="jump" and self.allowed:
            return self.selected
        if op=="release" and not self.editing:
            self.source.order = ()
            return self.current
        if op=="run" and self.editing:
            self.source.order = checked(self.draft,self.total)
            return self.source.order[0]
        raise ValueError("请先选好要讲解的页面。")
