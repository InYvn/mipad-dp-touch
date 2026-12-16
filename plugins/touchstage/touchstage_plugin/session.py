"""Presentation policy. Refuse ambiguous outputs and overlapping desktops."""
import time


def pair(layout, reverse=False):
    if (not layout or layout.get("mirrored") is not False or
            layout.get("drawing") != layout.get("tablet") or len(layout["screens"]) != 2):
        return None
    a, b = layout["screens"]
    if b["id"] == layout["tablet"]:
        a, b = b, a
    if a["id"] != layout["tablet"] or a["id"] == b["id"] or a["builtin"]:
        return None
    if reverse:
        a,b = b,a
    if min(a["visible"][2:]) < 535 or a["visible"][2] < 670 or min(b["frame"][2:]) < 100:
        return None
    if all(max(a["frame"][i],b["frame"][i]) <
           min(a["frame"][i]+a["frame"][i+2],b["frame"][i]+b["frame"][i+2]) for i in (0,1)):
        return None
    return a, b


def directions(layout):
    """Only offer arrangements where the controls fit completely on one screen."""
    return [(reverse,route) for reverse in (False,True) if (route := pair(layout,reverse))]


def availability(layout):
    if not layout:
        return "单屏预演 · 连接平板并启用桥接后可放映"
    if layout.get("mirrored"):
        return "当前为镜像 · 请先切换到扩展桌面"
    if len(layout["screens"]) != 2:
        return "请只连接平板和一块独立观众屏"
    routes = directions(layout)
    if not routes:
        return "请检查平板可用空间和屏幕位置"
    if len(routes)==2:
        return "预演中 · 开始放映时可选择观众屏"
    return "预演中 · 可放映到 " + routes[0][1][1]["name"]


class Timer:
    def __init__(self, now=time.monotonic):
        self.now = now
        self.seconds = 0
        self.started = None

    @property
    def running(self):
        return self.started is not None

    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.started = self.now()

    def pause(self):
        if self.running:
            self.seconds += max(0, self.now()-self.started)
            self.started = None

    def reset(self):
        self.seconds = 0
        self.started = self.now() if self.running else None

    def elapsed(self):
        return self.seconds + (max(0, self.now()-self.started) if self.running else 0)

    def label(self):
        seconds = self.elapsed()
        minutes, seconds = divmod(int(seconds),60)
        hours, minutes = divmod(minutes,60)
        prefix = f"{hours}:" if hours else ""
        return prefix + f"{minutes:02d}:{seconds:02d}"
