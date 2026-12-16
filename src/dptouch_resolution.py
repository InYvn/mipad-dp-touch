"""Short-lived tablet HiDPI requests for the layout worker.

No CoreGraphics reference crosses a process boundary. The worker must resolve
a fresh, supported mode after verifying both displays and the original mode.
Changing a main tablet requires a verified arrangement for both screens.
"""
from dataclasses import dataclass, replace
import hashlib
import math
import struct

import dptouch_display as DP
import dptouch_arrangement as ARR
from dptouch_scale_compare import Mode


OPERATION = 0x53
COMBINED = 0x54
DETAILS = struct.Struct("!32sH5HB5HB")


def _fields(m):
    return m.w,m.h,m.pw,m.ph,round(m.hz*10),int(m.hidpi)


def _mode(fields):
    w,h,pw,ph,rate,high = fields
    if high not in (0,1):
        raise ValueError("无效的缩放类型")
    return Mode(w,h,pw,ph,rate/10,bool(high))


def _valid(m):
    return isinstance(m,Mode) and Mode.read(vars(m))==m


@dataclass(frozen=True)
class State:
    primary: int
    tablet: int
    identity: bytes
    rotation: int
    mode: Mode
    layout: ARR.Layout | None = None

    def __post_init__(self):
        if (self.primary==self.tablet or not all(type(d) is int and 0<d<=0xffffffff
                                               for d in (self.primary,self.tablet)) or
                type(self.identity) is not bytes or len(self.identity)!=32 or
                type(self.rotation) is not int or self.rotation not in (0,90,180,270) or
                not _valid(self.mode)):
            raise ValueError("无法核对屏幕与当前档位。")
        d = self.layout
        if d is not None and (not isinstance(d,ARR.Layout) or d.primary!=self.primary or
                              d.tablet!=self.tablet or d.rotations[1]!=self.rotation or
                              d.panel!=self.size_for(self.mode)):
            raise ValueError("档位、旋转方向和屏幕排列不匹配。")

    def size_for(self,mode):
        """Some rotated displays report unrotated mode dimensions in Quartz."""
        if (self.layout and self.rotation in (90,270) and
                self.layout.panel==(self.mode.h,self.mode.w)):
            return mode.h,mode.w
        return mode.w,mode.h

    @property
    def panel(self):
        if self.rotation in (90,270) and self.mode.pw < self.mode.ph:
            return DP.PANEL_NATIVE[::-1]
        return DP.PANEL_NATIVE

    @property
    def name(self):
        return ("%d×%d 档位" % (self.mode.w,self.mode.h)) + (
            "及"+self.layout.name if self.layout else "")


@dataclass(frozen=True)
class Change:
    before: State
    selected: Mode
    edge: str | None = None
    align: int | None = None
    switch_main: bool = False

    def __post_init__(self):
        m = self.selected
        if (not isinstance(self.before,State) or not _valid(m) or m==self.before.mode or
                not m.hidpi or
                abs(m.w/m.h-self.before.panel[0]/self.before.panel[1])>DP.ASPECT_TOL):
            raise ValueError("请选择与面板比例一致的其他 HiDPI 档位。")
        if self.before.layout:
            self.opposite()  # Validate the proposed edge, alignment and resulting geometry.
        elif self.edge is not None or self.align is not None or self.switch_main is not False:
            raise ValueError("未核对原排列，无法同时调整位置。")

    @property
    def name(self):
        return "原档位和排列" if self.before.layout else "原档位"

    def opposite(self):
        layout = self.before.layout
        if layout:
            layout = layout.proposed(self.edge,self.align,self.switch_main,
                                     panel=self.before.size_for(self.selected))
        return replace(self.before,mode=self.selected,layout=layout)

    def encode(self):
        data = DETAILS.pack(self.before.identity,self.before.rotation,
                            *_fields(self.before.mode),*_fields(self.selected))
        if self.before.layout:
            data += ARR.encode(self.before.layout,self.edge,self.align,self.switch_main)
        return data

    @classmethod
    def decode(cls,primary,tablet,data,*,combined=False):
        layout = edge = align = None
        switch = False
        if combined:
            layout,edge,align,switch = ARR.decode(primary,tablet,data[DETAILS.size:])
            data = data[:DETAILS.size]
        if len(data)!=DETAILS.size:
            raise ValueError("无法识别档位请求。")
        identity,angle,*fields = DETAILS.unpack(data)
        return cls(State(primary,tablet,identity,angle,_mode(fields[:6]),layout),
                   _mode(fields[6:]),edge,align,switch)


def snapshot(pair,q,device=None,layout=None):
    """The caller already verified the entire online pair. Recheck the tablet
    and include both serials as a transient digest, never in logs or preferences.
    """
    if (not pair or pair.mirrored or
            pair.tablet_primary != (layout.tablet_primary if layout else False)):
        return None
    try:
        facts = []
        for did in (pair.primary,pair.tablet):
            vendor,model = int(q.CGDisplayVendorNumber(did)),int(q.CGDisplayModelNumber(did))
            builtin = bool(q.CGDisplayIsBuiltin(did))
            serial = int(q.CGDisplaySerialNumber(did))
            rotation = q.CGDisplayRotation(did)
            if not math.isfinite(rotation) or rotation!=int(rotation):
                return None
            angle = int(rotation)%360
            if angle not in (0,90,180,270):
                return None
            if layout and layout.rotations[int(did==pair.tablet)]!=angle:
                return None
            facts.extend((did,vendor,model,builtin,serial,angle))
        if builtin or DP.match_kind(dict(vendor=vendor,model=model))!="known":
            return None
        if device is not None:
            key = DP.panel_key(dict(vendor=vendor,model=model,serial=serial))
            if device!=(pair.tablet,vendor,model,key,angle):
                return None
        primary = Mode.read(DP.current(pair.primary))
        tablet = Mode.read(DP.current(pair.tablet))
        if not primary or not tablet:
            return None
        facts.extend(_fields(primary))
        token = hashlib.sha256(struct.pack("!"+"I"*len(facts),*facts)).digest()
        return State(pair.primary,pair.tablet,token,angle,tablet,layout)
    except Exception:
        return None


def resolve(change):
    """System-provided modes only. No fallback by resolution or approximate rate."""
    try:
        candidates = DP.options(change.before.tablet,panel=change.before.panel)
        refs = [m["ref"] for m in candidates if Mode.read(m)==change.selected]
        return refs[0] if len(refs)==1 else None
    except Exception:
        return None
