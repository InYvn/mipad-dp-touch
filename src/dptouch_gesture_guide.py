"""A local trackpad guide. It draws the motion and never injects input events."""
from math import cos, pi, sin, hypot
from time import monotonic

import AppKit as A
import objc

import dptouch_motion as motion
import dptouch_settings_art as art


# Title, result, explanation, fingertip count, movement on the illustrated pad.
GESTURES = (
    ("双指滚动", "滚动页面", "两指一起向上或向下滑动。", 2, "scroll"),
    ("双指轻点", "辅助点按", "两指同时轻点，打开右键菜单。", 2, "tap"),
    ("双指左右滑", "上一页或下一页", "在支持的应用中前进或后退。", 2, "horizontal"),
    ("双指捏合", "缩放内容", "两指合拢缩小，向外分开放大。", 2, "pinch"),
    ("三指上滑", "调度中心", "向上滑动，查看所有打开的窗口。", 3, "up"),
    ("三指下滑", "App Exposé", "向下滑动，查看当前应用的窗口。", 3, "down"),
    ("三指左右滑", "切换桌面", "需要至少两个桌面或全屏应用。", 3, "horizontal"),
    ("三指轻点", "查询与数据检测器", "三指同时轻点文字或其他可查询的内容。", 3, "tap"),
    ("三指长按后拖动", "拖移窗口或对象", "按住约半秒，再一起移动三根手指。", 3, "drag"),
    ("右边缘双指左滑", "通知中心", "从右边缘滑入，需保持 Mipad DP Touch 运行。", 2, "edge"),
)


def _arrow(x, y, dx, dy, ink):
    length = hypot(dx, dy)
    ux, uy = dx/length, dy/length
    ex, ey = x+dx, y+dy
    art.line(ink, 2.3, (x, y), (ex, ey))
    art.line(ink, 2.3, (ex-ux*5-uy*4, ey-uy*5+ux*4), (ex, ey),
             (ex-ux*5+uy*4, ey-uy*5-ux*4))


def _keyboard(w, h):
    # Crop a row of dark keys above the touch surface for orientation.
    inset = 19
    sheet = art.box(inset, 13, w-2*inset, h-29, 13)
    art.shadow(sheet, 9, .30)
    art.gradient(sheet, art.rgb(0x555662), art.rgb(0x343540), 67)
    art.stroke(art.rgb(0xFFFFFF, .22), sheet, .8)
    keywidth = (w-2*inset-56)/7
    x = inset+13
    for i, units in enumerate((1, 1, 3, 1, 1)):
        width = keywidth*units + (units-1)*5
        art.fill(art.rgb(0x191922), x, 21, width, 25, 5.5)
        art.gradient(art.box(x+1, 21.5, width-2, 21, 4.7),
                     art.rgb(0x40404B), art.rgb(0x2E2D38))
        art.stroke(art.rgb(0xD4D4E1, .18), art.box(x+1, 21.5, width-2, 21, 4.7), .6)
        if i == 2:
            art.fill(art.rgb(0xFFFFFF, .28), x+width*.33, 37, width*.34, 1, .5)
        x += width + 5
    pad = art.box(w/2-109, 57, 218, h-84, 9)
    art.gradient(pad, art.rgb(0x32333E), art.rgb(0x44454F))
    art.stroke(art.rgb(0x191921), pad, 1.25)
    art.line(art.rgb(0xFFFFFF, .17), 1, (w/2-102, h-25.8), (w/2+102, h-25.8))


def _fingers(count, movement, progress, cx, cy):
    # A resting frame retains arrows and fingertip count, including Reduce Motion.
    t = 0 if progress is None else .5-.5*cos(pi*progress)
    ink = art.rgb(0xFFFFFF, .94)
    glow = art.rgb(0x94C9FF)
    dx = dy = 0
    start = (cx, cy)
    gap = 27
    if movement in ("scroll", "up", "down"):
        dy = 41 if movement == "down" else -41
        start = cx, cy-dy/2
        _arrow(cx+gap*(count-1)/2+29, cy-dy/3, 0, dy*.75, ink)
    elif movement == "horizontal":
        dx = 82
        start = cx-dx/2, cy
        _arrow(cx-19, cy-31, 38, 0, ink)
    elif movement == "drag":
        dx, dy = 64, -25
        start = cx-34, cy+13
        _arrow(cx-18, cy-17, 35, -14, ink)
        t = 0 if progress is None else .5-.5*cos(pi*max(0, (progress-.38)/.62))
    elif movement == "edge":
        dx = -84
        start = cx+84, cy
        _arrow(cx+24, cy, -35, 0, ink)
    elif movement == "pinch":
        gap = 98-69*t
        _arrow(cx-28, cy, 20, 0, ink)
        _arrow(cx+28, cy, -20, 0, ink)
    for i in range(count):
        x = start[0]+(i-(count-1)/2)*gap+dx*t
        y = start[1]+dy*t + (-5 if count == 3 and i == 1 else 0)
        if movement == "tap":
            pulse = .55 if progress is None else abs(sin(progress*2*pi))
            art.stroke(art.wash(glow, .63), art.box(x-12-pulse, y-12-pulse, 24+pulse*2,
                                                    24+pulse*2, 13), 1.25)
        if movement == "drag" and t == 0:
            art.stroke(art.wash(glow, .8), art.box(x-12, y-12, 24, 24, 12), 1)
        art.dot(art.wash(glow, .22), x, y, 11.6)
        art.dot(glow, x, y, 8.2)
        art.dot(ink, x, y, 5.7)


class TrackpadDemo(A.NSButton):
    """Play one gesture on request. No idle polling, global monitor or key capture."""
    index = 0
    timer = None
    progress = None

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    @objc.python_method
    def stop(self):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self.progress = None
        self.setNeedsDisplay_(True)

    def viewWillMoveToWindow_(self, window):
        if window is None:
            self.stop()
        objc.super(TrackpadDemo, self).viewWillMoveToWindow_(window)

    @objc.python_method
    def select_gesture(self, index, play=True):
        from dptouch_window import reduce_motion
        self.stop()
        self.index = index
        title, result, details, _, _ = GESTURES[index]
        self.setAccessibilityLabel_("演示%s，%s" % (title, result))
        self.setAccessibilityHelp_(details)
        self.setToolTip_(details)
        if play and not reduce_motion() and self.window() and self.window().isVisible():
            self.started = monotonic()
            self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1/30, self, "advanceGesture:", None, True)

    def advanceGesture_(self, timer):
        if not self.window() or not self.window().isVisible():
            self.stop()
            return
        t = (monotonic()-self.started)/1.35
        if t >= 1:
            self.stop()
            return
        self.progress = min(t*1.18, 1.0)
        self.setNeedsDisplay_(True)

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        _, _, _, count, movement = GESTURES[self.index]
        well = art.box(0, 0, w, h, 13)
        if art.dark():
            art.gradient(well, art.rgb(0x20222F), art.rgb(0x2F394E), 8)
        else:
            art.gradient(well, art.rgb(0xEEF1F7), art.rgb(0xDFE7FA), 17)
        _keyboard(w, h)
        _fingers(count, movement, self.progress, w/2, h/2+15)


class GestureRow(A.NSButton):
    """A two-column, keyboard-selectable list with explicit selection marks."""
    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        title, result = GESTURES[self.tag()][:2]
        selected = bool(self.state())
        ink = art.tint("keyboard")
        if selected or self.isHighlighted():
            art.fill(art.wash(ink, .16 if art.dark() else .11), 0, 0, w, h, 8)
        art.text(title, 10, 5, 112, 12.5, ink if selected else None, selected)
        art.text(result, 125, 6, w-146, 11.5, ink if selected else A.NSColor.secondaryLabelColor())
        if selected:
            art.line(ink, 1.5, (w-15, h/2-3), (w-12, h/2), (w-15, h/2+3))


def build(owner, parent, x, w, y):
    from dptouch_window import _label, _button, _line_view
    c = owner.c
    owner._card(parent, y, 326, x=x, w=w)
    for i, (title, result, details, _, _) in enumerate(GESTURES):
        top = y+11+i*30+(3 if i >= 4 else 0)+(3 if i >= 9 else 0)
        button = GestureRow.alloc().initWithFrame_(owner._r(x+12, top, 294, 28))
        button.setTitle_("")
        button.setButtonType_(A.NSButtonTypeRadio)
        button.setBordered_(False)
        button.setTag_(i)
        button.setTarget_(owner)
        button.setAction_("onShowGesture:")
        button.setAccessibilityLabel_(title+"，"+result)
        button.setAccessibilityHelp_(details)
        button.setToolTip_(details)
        c["guide_row_"+str(i)] = button
        parent.addSubview_(button)
    parent.addSubview_(_line_view(owner._r(x+317, y+16, 1, 294)))
    left, width = x+333, w-349
    demo = TrackpadDemo.alloc().initWithFrame_(owner._r(left, y+16, width, 203))
    demo.setTarget_(owner)
    demo.setAction_("onReplayGesture:")
    demo.setTitle_("")
    demo.setBordered_(False)
    c["guide_pad"] = demo
    parent.addSubview_(demo)
    c["guide_title"] = _label("", owner._r(left+4, y+238, width-107, 23), size=16, bold=True)
    c["guide_detail"] = _label("", owner._r(left+4, y+272, width-6, 32), size=12, dim=True)
    c["guide_replay"] = _button("重新演示", owner._r(left+width-88, y+234, 86, 29),
                                owner, "onReplayGesture:")
    for key in ("guide_title", "guide_detail", "guide_replay"):
        parent.addSubview_(c[key])
    select(owner, getattr(owner, "_guide_index", 0), play=False)
    return y+326


def select(owner, index, play=True):
    from dptouch_window import reduce_motion
    if not 0 <= index < len(GESTURES) or "guide_pad" not in owner.c:
        return
    owner._guide_index = index
    for i in range(len(GESTURES)):
        row = owner.c["guide_row_"+str(i)]
        row.setState_(int(i == index))
        row.setNeedsDisplay_(True)
    owner.c["guide_title"].setStringValue_(GESTURES[index][1])
    owner.c["guide_detail"].setStringValue_(GESTURES[index][2])
    owner.c["guide_replay"].setHidden_(reduce_motion())
    owner.c["guide_pad"].select_gesture(index, play)


class MDPKeyboardScroll(A.NSScrollView):
    """Keep the scroller, clip bounds and hit testing together during a jump."""
    _jump = None

    @objc.python_method
    def _move(self, point, animated):
        clip = self.contentView()
        if not animated and self._jump is None:
            clip.scrollToPoint_(point)
            self.reflectScrolledClipView_(clip)
            return
        token = self._jump = object() if animated else None

        def update(ctx):
            ctx.setDuration_(motion.DUR["page"] if animated else 0.)
            clip.animator().setBoundsOrigin_(point)

        def done():
            if self._jump is token:
                self._jump = None

        A.NSAnimationContext.runAnimationGroup_completionHandler_(update, done)

    @objc.python_method
    def reveal_keys(self, animated):
        if not animated or self._jump is None:
            self._move((0, 0), animated)

    @objc.python_method
    def finish_jump(self):
        if self._jump is not None:
            self.reveal_keys(animated=False)

    def interruptJump_(self, notification):
        if self._jump is not None:
            self._move(self.contentView().bounds().origin, False)

    def scrollWheel_(self, event):
        self.interruptJump_(None)
        objc.super(MDPKeyboardScroll, self).scrollWheel_(event)

    def viewWillMoveToWindow_(self, window):
        center = A.NSNotificationCenter.defaultCenter()
        name = A.NSScrollViewWillStartLiveScrollNotification
        center.removeObserver_name_object_(self, name, self)
        if window is not None:
            center.addObserver_selector_name_object_(self, "interruptJump:", name, self)
        else:
            self.interruptJump_(None)
        objc.super(MDPKeyboardScroll, self).viewWillMoveToWindow_(window)


class FunctionKeys(A.NSView):
    """A read-only mirror of the app's existing F1–F6 test."""
    state = (False, 0)
    labels = ("亮度−", "亮度+", "麦克风", "截屏", "Siri", "勿扰",
              "上一首", "播放", "下一首", "静音", "音量−", "音量+")

    def isFlipped(self):
        return True

    @objc.python_method
    def update(self, active, mask):
        new = (bool(active), mask if active else 0)
        if self.state != new:
            self.state = new
            self.setNeedsDisplay_(True)

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        art.gradient(art.box(0, 0, w, h, 13), art.rgb(0x565660), art.rgb(0x33343B), 75)
        active, mask = self.state
        width = (w-2*10-11*5)/12
        for idx, label in enumerate(self.labels):
            on = bool(active and idx < 6 and mask & (1 << idx))
            x = 10+idx*(width+5)
            art.fill(art.rgb(0x101015), x, 9, width, h-18, 6)
            art.gradient(art.box(x+.6, 10, width-1.2, h-21, 5),
                         art.rgb(0x278564 if on else 0x3B3B44), art.rgb(0x196148 if on else 0x26252D))
            art.stroke(art.rgb(0xB7FFD6 if on else 0xFFFFFF, .92 if on else .18),
                       art.box(x+1, 10.5, width-2, h-22, 5), .8)
            art.text("F%d%s" % (idx+1, " ✓" if on else ""), x, 15, width, 10,
                     art.rgb(0xBDFFE5 if on else 0xC2C3CD), bold=on, center=True)
            art.text(label, x, 32, width, 11.5, art.rgb(0xFFFFFF), center=True)
