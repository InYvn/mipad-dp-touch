"""Relative tablet placement plus an exact HiDPI choice.

A favorite has no screen ID, hardware fingerprint, absolute origin or native
mode reference. Loading it only fills a preview. Every trial has a new baseline.
"""
from dataclasses import dataclass

import dptouch_arrangement as ARR
import dptouch_resolution as RES
import dptouch_scale_compare as D


ANGLES = 0,90,180,270


def position(edge,align):
    side = ARR.LABELS[ARR.SIDES.index(edge)]
    if align is None:
        return side+"自定"
    labels = ("顶部","居中","底部") if edge in ("left","right") else ("左端","居中","右端")
    return side+labels[align]


@dataclass(frozen=True)
class Favorite:
    edge: str
    align: int
    mode: D.Mode
    tablet_primary: bool | None = None  # pre-selector favorites keep the current main display

    def __post_init__(self):
        m = self.mode
        if (self.edge not in ARR.SIDES or type(self.align) is not int or self.align not in ARR.ALIGN
                or (self.tablet_primary is not None and type(self.tablet_primary) is not bool)
                or not isinstance(m,D.Mode) or D.Mode.read(vars(m))!=m or not m.hidpi):
            raise ValueError("常用组合无效。")

    @property
    def label(self):
        m = self.mode
        return f"{position(self.edge,self.align)} · {m.w}×{m.h} · {m.rate}"

    def record(self):
        fields = [self.edge,self.align,self.mode.w,self.mode.h,round(self.mode.hz*10)]
        if self.tablet_primary is not None:
            fields.append(self.tablet_primary)
        return fields

    @classmethod
    def read(cls,value):
        if not isinstance(value,list) or len(value) not in (5,6):
            return None
        edge,align,w,h,rate = value[:5]
        if len(value)==6 and type(value[5]) is not bool:
            return None
        if (type(edge) is not str or any(type(k) is not int for k in (w,h,rate)) or
                not 0<=rate<=10000 or min(w,h)<240 or max(w,h)>8192):
            return None
        try:
            return cls(edge,align,D.Mode(w,h,w*2,h*2,rate/10,True),*value[5:])
        except ValueError:
            return None


def clean(value):
    if not isinstance(value,dict):
        return {}
    return {str(a):f.record() for a in ANGLES if (f:=Favorite.read(value.get(str(a))))}


def update(value,angle,favorite):
    if type(angle) is not int or angle not in ANGLES:
        raise ValueError("屏幕方向已变化。")
    result = clean(value)
    if favorite is None:
        result.pop(str(angle),None)
    else:
        result[str(angle)] = favorite.record()
    return result


@dataclass(frozen=True)
class Catalog:
    layout: ARR.Layout
    current: D.Mode
    choices: tuple
    state: RES.State | None = None

    @classmethod
    def verified(cls,layout,plan,state):
        if (not layout or not plan or not plan.device or state is None or
                state.layout!=layout or state.tablet!=plan.device[0] or state.mode!=plan.current or
                state.rotation!=plan.device[-1] or state.panel!=plan.panel):
            return None
        return cls(layout,plan.current,plan.choices,state)

    @classmethod
    def sample(cls,layout):
        return cls(layout,D.DEMO.current,D.DEMO.choices)

    @property
    def items(self):
        return (self.current,)+tuple(m for m in self.choices if m!=self.current)

    @property
    def titles(self):
        prefix = "保持当前" if self.state else "示例"
        return [f"{prefix}  ·  "+self.current.label]+[m.label for m in self.items[1:]]

    def resize(self,proposal,mode):
        if mode not in self.items:
            raise ValueError("档位已变化，请重新选择。")
        align = proposal.alignment
        base = self.layout.with_main(proposal.tablet_primary)
        if mode==self.current and proposal.edge==self.layout.edge and align is None:
            return base
        panel = self.state.size_for(mode) if self.state else (mode.w,mode.h)
        return base.place(proposal.edge,1 if align is None else align,panel=panel)

    def favorite(self,proposal,mode):
        if (self.state and mode in self.choices and proposal.alignment is not None and
                self.resize(proposal,mode)==proposal):
            return Favorite(proposal.edge,proposal.alignment,mode,proposal.tablet_primary)

    def recall(self,favorite):
        if not self.state or not favorite or favorite.mode not in self.choices:
            return None
        base = self.layout if favorite.tablet_primary is None else self.layout.with_main(favorite.tablet_primary)
        return base.place(favorite.edge,favorite.align,panel=self.state.size_for(favorite.mode))

    def trial(self,proposal,mode):
        if not self.state or mode not in self.choices or mode==self.current:
            raise ValueError("请先选择平板提供的其他档位。")
        result = RES.Change(self.state,mode,proposal.edge,proposal.alignment,
                            proposal.tablet_primary!=self.layout.tablet_primary)
        if result.opposite().layout!=proposal:
            raise ValueError("档位与摆放预览不一致，请重新选择。")
        return result
