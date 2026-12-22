"""Select displays from metadata only. A choice is valid for one topology."""
from dataclasses import dataclass
from math import ceil, floor, isfinite


class Unavailable(ValueError):
    pass


@dataclass(frozen=True)
class Screen:
    id: int
    name: str
    frame: tuple
    visible: tuple
    bounds: tuple
    builtin: bool
    vendor: int
    model: int
    rotation: float
    scale: float

    @property
    def tablet(self):
        return not self.builtin and (self.vendor, self.model) == (25001, 4)

    def title(self, primary):
        x, y, w, h = map(int, self.frame)
        kind = '  ·  主屏' if primary == self.id else ''
        return f'{self.name}   {w} × {h}{kind}   ({x}, {y})'

    def layout(self, height):
        x, y, w, h = self.visible
        work = (ceil(x), ceil(height-y-h), floor(x+w)-ceil(x),
                floor(height-y)-ceil(height-y-h))
        if min(work[2:]) < 1:
            raise Unavailable('屏幕可用区域太小。')
        return dict(id=self.id, name=self.name, frame=self.frame,
                    visible=self.visible, rotation=self.rotation,
                    builtin=self.builtin, work=work)


def valid_rect(r):
    return (len(r) == 4 and all(isfinite(n) and abs(n) <= 100000 for n in r)
            and min(r[2:]) >= 1)


@dataclass(frozen=True)
class Desktop:
    primary: int
    screens: tuple

    def checked(self, online):
        bad = '屏幕布局尚未稳定，请稍后重试。'
        by_id = {s.id: s for s in self.screens}
        if (not self.screens or set(online) != by_id.keys() or
                len(online) != len(by_id) or len(by_id) != len(self.screens)
                or self.primary not in by_id or min(by_id) <= 0):
            raise Unavailable(bad)
        main = by_id[self.primary]
        if main.frame[:2] != (0, 0):
            raise Unavailable(bad)
        for i, screen in enumerate(self.screens):
            f, v, b = screen.frame, screen.visible, screen.bounds
            if (not all(valid_rect(r) for r in (f, v, b))
                    or screen.rotation not in (0, 90, 180, 270)
                    or not isfinite(screen.scale) or screen.scale <= 0
                    or not all(f[k] <= v[k] and v[k]+v[k+2] <= f[k]+f[k+2] for k in (0, 1))):
                raise Unavailable(bad)
            x, y, w, h = f
            if any(abs(a-c)>1 for a,c in zip((x, main.frame[3]-y-h, w, h), b)):
                raise Unavailable(bad)
            for other in self.screens[:i]:
                g = other.frame
                if all(max(f[k],g[k]) < min(f[k]+f[k+2],g[k]+g[k+2]) for k in (0, 1)):
                    raise Unavailable('屏幕区域重叠，请先检查系统的显示器排列。')
        return self

    def recommended(self):
        known = [s.id for s in self.screens if s.tablet]
        return known[0] if len(known) == 1 else None

    def choose(self, target):
        screen = next((s for s in self.screens if s.id == target), None)
        if not screen:
            raise Unavailable('尚未选择目标屏。')
        height = next(s.frame[3] for s in self.screens if s.id == self.primary)
        return dict(primary=self.primary, tablet=target, drawing=target,
                    selected=target, mirrored=False, rotation=screen.rotation,
                    screens=[s.layout(height) for s in self.screens])


def read():
    """Never enumerate windows, capture pixels or reconfigure the displays."""
    import AppKit as A
    import Quartz as Q

    def rect(r):
        return tuple(map(float, (*r.origin, *r.size)))

    err, ids, n = Q.CGGetOnlineDisplayList(32, None, None)
    if err or not n or n >= 32 or n != len(ids):
        raise Unavailable('未能确认已连接的屏幕。')
    if any(Q.CGDisplayIsInMirrorSet(i) or Q.CGDisplayMirrorsDisplay(i) for i in ids):
        raise Unavailable('镜像显示会同时暴露两屏内容。请切换到扩展显示，再重新选屏。')
    if any(Q.CGDisplayIsAsleep(i) or not Q.CGDisplayIsActive(i) for i in ids):
        raise Unavailable('请先唤醒所有显示器。')
    screens = []
    for ns in A.NSScreen.screens():
        i = int(ns.deviceDescription()['NSScreenNumber'])
        clean = ' '.join(str(ns.localizedName() or '显示器').split())[:48]
        screens.append(Screen(i, clean, rect(ns.frame()), rect(ns.visibleFrame()),
                              rect(Q.CGDisplayBounds(i)), bool(Q.CGDisplayIsBuiltin(i)),
                              int(Q.CGDisplayVendorNumber(i)), int(Q.CGDisplayModelNumber(i)),
                              float(Q.CGDisplayRotation(i)), float(ns.backingScaleFactor())))
    return Desktop(int(Q.CGMainDisplayID()), tuple(sorted(screens, key=lambda s:s.id))).checked(ids)


class Binding:
    """Never rebind by index/name after unplug, sleep or changed coordinates."""
    def __init__(self, reader=read):
        self.read = reader
        self.clear()

    def clear(self):
        self.target = self.desktop = None

    def select(self, desktop, target):
        self.clear()
        desktop.choose(target)
        if self.read() != desktop:
            raise Unavailable('选择时屏幕发生了变化，请重新选择。')
        self.desktop, self.target = desktop, target

    def layout(self):
        if self.desktop is None:
            return None
        try:
            if self.read() == self.desktop:
                return self.desktop.choose(self.target)
        except Exception:
            pass
        self.clear()
        return None
