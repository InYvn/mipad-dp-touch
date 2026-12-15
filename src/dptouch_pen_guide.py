"""A local, explicitly opened five-point professional pen alignment window."""
import time

import AppKit as A
import Quartz as Q
import objc

import dptouch_pen_alignment as PA
import dptouch_pro_pen as PP
import dptouch_mirror as MIRROR
import dptouch_viewport as VP
from dptouch_preferences import _fill, _line, _text


def context(app, *, mirror=False):
    if app.enabled and app.cfg.get('pro_pen') is True and not getattr(app, '_quitting', False):
        if mirror:
            if app.mirror_preview.phase not in ("idle", "kept"):
                return None
            ctx = app.engine.alignment_context(mirror=True)
            if ctx and isinstance(ctx[0], VP.Mirror) and MIRROR.current() == MIRROR.Pair(
                    ctx[0].display, ctx[0].tablet, True):
                return ctx
            return None
        return app.engine.alignment_context()
    return None


def active_screen(app, expected):
    # Recheck the explicit device, display, size, angle and current profile.
    if expected is None:
        return None
    surface = expected[0]
    mirror = isinstance(surface, VP.Mirror)
    if context(app, mirror=mirror) != expected:
        return None
    if not mirror and app.function_keys.panel_display_id() != surface.display:
        return None
    for screen in A.NSScreen.screens():
        if (screen.deviceDescription().get('NSScreenNumber') == surface.display
                and tuple(screen.frame().size) == (surface.width, surface.height)):
            return screen
    return None


def discard(app):
    panel = getattr(app, '_pen_guide_window', None)
    if panel is not None:
        app._pen_guide_window = None
        view = panel.contentView()
        view.guide.restart()
        view.app = None
        panel.setDelegate_(None)
        panel.orderOut_(None)
        panel.close()


def tick(app):
    panel = getattr(app, '_pen_guide_window', None)
    if panel is not None:
        view = panel.contentView()
        if not view.is_current():
            discard(app)


class PenGuideWindow(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self, sender):
        self.contentView().cancel_(sender)


class PenGuideView(A.NSView):
    @objc.python_method
    def configure(self, app, expected):
        from dptouch_window import _button
        self.app, self.expected = app, expected
        self.mirror = isinstance(expected[0], VP.Mirror)
        self.guide = (VP.Guide if self.mirror else PA.Guide)(*expected[:2])
        self.deadline = time.monotonic() + 120
        w, h = self.bounds().size
        self.cancel_button = _button("取消", A.NSMakeRect(w/2-161, 34, 94, 32), self, "cancel:")
        self.cancel_button.setKeyEquivalent_("\x1b")
        self.retry_button = _button("重试", A.NSMakeRect(w/2-57, 34, 94, 32), self, "retry:")
        self.apply_button = _button("应用到 %d°" % expected[0].angle,
                                    A.NSMakeRect(w/2+47, 34, 114, 32), self, "apply:", primary=True)
        for button in (self.cancel_button, self.retry_button, self.apply_button):
            self.addSubview_(button)
        self.refresh_guide()

    @objc.python_method
    def refresh_guide(self):
        self.retry_button.setEnabled_(bool(self.guide.samples or self.guide.message))
        self.apply_button.setHidden_(self.guide.result is None)
        self.apply_button.setEnabled_(self.guide.result is not None)
        w = self.bounds().size.width
        offset = -161 if self.guide.result is not None else -99
        self.cancel_button.setFrameOrigin_((w/2+offset, 34))
        self.retry_button.setFrameOrigin_((w/2+offset+104, 34))
        self.setNeedsDisplay_(True)

    def windowDidResignKey_(self, notification):
        if self.app is not None:
            discard(self.app)

    def windowWillClose_(self, notification):
        if self.app is not None:
            self.app._pen_guide_window = None
            self.guide.restart()
            self.app = None

    def cancel_(self, sender):
        if self.app is not None:
            discard(self.app)

    def retry_(self, sender):
        self.guide.restart()
        self.deadline = time.monotonic() + 120
        self.refresh_guide()

    def apply_(self, sender):
        app, result = self.app, self.guide.result
        if app is None or result is None:
            return
        if not self.is_current():
            discard(app)
            return
        if self.mirror:
            records = VP.store(app.cfg.get("mirror_viewports"), self.expected[0], result)
            discard(app)
            app._apply(mirror_viewports=records)
            return
        records = PA.store(app.cfg.get("pen_alignment"), self.expected[0], result)
        discard(app)
        app._apply(pen_alignment=records)

    @objc.python_method
    def is_current(self):
        if self.app is None or time.monotonic() >= self.deadline:
            return False
        screen = active_screen(self.app, self.expected)
        panel = self.window()
        return bool(screen and panel and panel.isKeyWindow() and panel.frame() == screen.frame()
                    and panel is getattr(self.app, '_pen_guide_window', None))

    def mouseDown_(self, event):
        if self.guide.target is None:
            return
        # Only local tablet-subtype mouse-downs emitted by our professional
        # pen. Never sample a mouse, finger, navigation tap or another tablet.
        if event.subtype() != Q.kCGEventMouseSubtypeTabletPoint or event.deviceID() != PP.DEVICE_ID:
            self.guide.message = "请用小米触控笔轻点靶心"
            self.refresh_guide()
            return
        if not self.is_current():
            self.cancel_(None)
            return
        data = event.CGEvent()
        if data is None:
            return
        x = Q.CGEventGetIntegerValueField(data, Q.kCGTabletEventPointX)
        y = Q.CGEventGetIntegerValueField(data, Q.kCGTabletEventPointY)
        self.guide.tap(x/PP.XY_MAX, y/PP.XY_MAX)
        self.refresh_guide()

    def drawRect_(self, dirty):
        from dptouch_window import brand_color
        w, h = self.bounds().size
        accent = brand_color()
        _fill(A.NSColor.windowBackgroundColor(), 0, 0, w, h)
        guide = self.guide
        heading = ("实测镜像黑边" if self.mirror else "笔尖对齐") + "  ·  %d°" % self.expected[0].angle
        _text(heading, A.NSMakeRect(0, h/2+82, w, 34), 25, bold=True)
        for idx in range(len(PA.ANCHORS)):
            dot = accent if idx < len(guide.samples) else A.NSColor.separatorColor()
            _fill(dot, w/2 - 40 + idx*17, h/2+66, 12, 5, 2.5)
        if guide.target is not None:
            x, y = guide.target
            x, y = x*(w-1)+.5, h-.5-y*(h-1)
            _fill(accent.colorWithAlphaComponent_(.12), x-26, y-26, 52, 52, 26)
            for dx, dy in ((1, 0), (0, 1)):
                _line(accent, 1.5, (x-dx*17, y-dy*17), (x+dx*17, y+dy*17))
            _fill(A.NSColor.labelColor(), x-2.5, y-2.5, 5, 5, 2.5)
            prompt = "第 %d / 5 点   请用笔轻点十字中心" % (len(guide.samples)+1)
        else:
            prompt = ("用于此方向和分辨率的镜像画面" if self.mirror else
                      "仅应用于当前方向和分辨率") if guide.result else "尚未更改设置"
        if guide.message:
            _text(guide.message, A.NSMakeRect(0, h/2-76, w, 24), 16, bold=True)
        _text(prompt, A.NSMakeRect(0, h/2-104, w, 24), 15)


def start(app, *, mirror=False):
    discard(app)
    expected = context(app, mirror=mirror)
    screen = active_screen(app, expected)
    if screen is None:
        return False
    frame = screen.frame()
    panel = PenGuideWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        frame, A.NSWindowStyleMaskBorderless, A.NSBackingStoreBuffered, False)
    panel.setReleasedWhenClosed_(False)
    panel.setHasShadow_(False)
    panel.setLevel_(A.NSFloatingWindowLevel)
    panel.setTitle_("实测镜像黑边" if mirror else "笔尖对齐")
    panel.setFrame_display_(frame, False)
    view = PenGuideView.alloc().initWithFrame_(A.NSMakeRect(0, 0, *frame.size))
    view.configure(app, expected)
    panel.setContentView_(view)
    panel.setDelegate_(view)
    app._pen_guide_window = panel
    panel.makeKeyAndOrderFront_(None)
    if not view.is_current():
        discard(app)
        return False
    return True
