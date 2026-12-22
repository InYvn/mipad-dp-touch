"""Consume only scroll/magnify events delivered to the presenter's own page."""
from math import hypot


class Navigation:
    def __init__(self):
        self.enabled = False
        self.reset()

    def reset(self):
        self.kind = None
        self.dx = self.dy = self.zoom = 0.
        self.preview = self.command = None

    def request(self, action):
        if action == 'poll':
            if not self.enabled:
                return dict(ok=False, reason="已停止双指控页。")
            if self.command:
                reply = self.command
                self.reset()
                return reply
            return dict(ok=True, preview=self.preview)
        if action in ('check','start','stop','cancel'):
            if action != 'check':
                if action != 'cancel':
                    self.enabled = action == 'start'
                self.reset()
            return dict(ok=True)
        return dict(ok=False, reason="不支持此操作。")

    def update(self, kind, phase, point, delta, zoomed):
        if not self.enabled or phase == 'cancel':
            self.reset()
            return
        if phase == 'begin':
            self.reset()
            self.kind, self.origin = kind, tuple(point)
        if self.kind != kind or self.command is not None:
            return
        if kind == 'pinch':
            self.zoom += delta[0]
            self.preview = ('in' if self.zoom >= .12 else
                            'out' if self.zoom <= -.12 and zoomed else None)
        else:
            self.dx += delta[0]
            self.dy += delta[1]
            if zoomed:
                self.preview = 'pan' if hypot(self.dx, self.dy) >= 8 else None
            elif abs(self.dx) >= max(52, abs(self.dy)*1.6):
                self.preview = 'next' if self.dx < 0 else 'prev'
            else:
                self.preview = None
        if phase == 'end':
            if not self.preview:
                self.reset()
                return
            x, y = self.origin
            target = (x+self.dx, y+self.dy) if self.preview == 'pan' else (x,y)
            self.command = dict(ok=True, command=self.preview, origin=(x,y), target=target)

    def event(self, view, event, kind):
        import AppKit as A
        ctl = view.owner
        if (not self.enabled or not ctl or ctl.stage is not view
                or event.window() != ctl.win or not ctl.win.isKeyWindow()
                or ctl.modal or ctl.job or ctl.cues.active or ctl.hands.guide):
            self.reset()
            return
        phase = event.phase()
        if not phase:
            return
        if phase & A.NSEventPhaseCancelled:
            self.reset()
            return
        if kind == 'scroll':
            if event.momentumPhase() or not event.hasPreciseScrollingDeltas():
                return
            sign = 1 if event.isDirectionInvertedFromDevice() else -1
            delta = (sign*event.scrollingDeltaX(), -sign*event.scrollingDeltaY())
        else:
            delta = (event.magnification(), 0)
        point = view.convertPoint_fromView_(event.locationInWindow(), None)
        step = ('begin' if phase & A.NSEventPhaseBegan else
                'end' if phase & A.NSEventPhaseEnded else 'change')
        self.update(kind, step, point, delta, ctl.focus.active)
