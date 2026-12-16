"""Professional pen controls and a bounded, window-local pressure pad."""
from collections import deque
import math

import AppKit as A
import dptouch_settings_art as art
import Quartz as Q
import objc

import dptouch_pro_pen as PP
import dptouch_pen_alignment as PA
import dptouch_digitizer_ui as DIGITIZER
import dptouch_pen_guide as GUIDE
from dptouch_preferences import _add, _fill, _line, _text


class PenTestPad(A.NSView):
    """Only handle AppKit events delivered to this view. Never save a stroke."""

    def acceptsFirstMouse_(self, event):
        return True

    def updateTrackingAreas(self):
        objc.super(PenTestPad, self).updateTrackingAreas()
        area = getattr(self, 'pad_tracking', None)
        if area is not None:
            self.removeTrackingArea_(area)
        flags = (A.NSTrackingMouseMoved | A.NSTrackingMouseEnteredAndExited |
                 A.NSTrackingActiveInKeyWindow | A.NSTrackingInVisibleRect)
        self.pad_tracking = A.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            self.bounds(), flags, self, None)
        self.addTrackingArea_(self.pad_tracking)

    @objc.python_method
    def configure(self, cfg):
        feel = PP.PenFeel.from_config(cfg)
        if getattr(self, 'feel', None) != feel:
            self.feel = feel
            self.mouse_filter = PP.StrokeFilter()
            self.mouse_filter.configure(cfg)
            self.clear_ink()

    @objc.python_method
    def clear_ink(self):
        self.ink = deque(maxlen=640)
        self.pressed = False
        self.clear_feedback()

    @objc.python_method
    def clear_feedback(self):
        self.previous = None
        self.mouse_filter.reset()
        self.caption = ''
        self.hover_tip = None
        self.chart.output = None
        self.chart.setNeedsDisplay_(True)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _write(self, event, *, tablet_point=False, hover=False):
        pt = self.convertPoint_fromView_(event.locationInWindow(), None)
        w, h = self.bounds().size
        x, y = pt.x, pt.y
        if not (5 <= x < w - 5 and 23 <= y < h - 5):
            self.clear_feedback()
            return
        tilt = None
        if tablet_point or event.subtype() == Q.kCGEventMouseSubtypeTabletPoint:
            # The pro-pen bridge has already applied its pressure and position
            # response. Never apply the curve a second time.
            pressure = max(0., min(1., float(event.pressure())))
            caption = "笔悬停" if hover else "笔压输出  %d%%" % round(100 * pressure)
            if event.deviceID() == PP.DEVICE_ID:
                value = event.tilt()
                tilt = (value.x, value.y)
                caption += "    倾斜  X %+.0f°  Y %+.0f°" % (value.x * PP.TILT_MAX, value.y * PP.TILT_MAX)
        else:
            # A mouse has no variable pressure. Simulate a left-to-right ramp
            # using the same filter as the verified 1704 x 1136 HiDPI preset.
            sx, sy = PP.XY_MAX / 1704, PP.XY_MAX / 1136
            raw = PP.Sample(True, True, round(x * sx), round(y * sy),
                            round(PP.PRESSURE_MAX * (x - 5) / (w - 10)), 0, 0)
            if hover:
                pressure = self.feel.curve(raw.pressure / PP.PRESSURE_MAX)
            else:
                sample = self.mouse_filter.apply(raw, event.timestamp())
                x, y = sample.x / sx, sample.y / sy
                pressure = sample.pressure / PP.PRESSURE_MAX
            caption = "模拟输入 %d%%    输出 %d%%" % (round(100*raw.pressure/PP.PRESSURE_MAX),
                                                     round(100*pressure))
        self.hover_tip = (x, y, pressure, tilt) if hover else None
        if not hover:
            self.ink.append((self.previous or (x, y), (x, y), pressure))
            self.previous = (x, y)
        self.chart.output = pressure
        self.chart.setNeedsDisplay_(True)
        self.caption = caption
        self.setNeedsDisplay_(True)

    def mouseMoved_(self, event):
        if not self.pressed:
            self._write(event, hover=True)

    def mouseExited_(self, event):
        self.clear_feedback()

    def tabletPoint_(self, event):
        # At a fixed position AppKit sends pressure/tilt changes without a
        # mouse drag. A hover is never allowed to start a stroke by itself.
        self._write(event, tablet_point=True, hover=not self.pressed)

    def mouseDown_(self, event):
        self.pressed = True
        self.previous = None
        self.mouse_filter.reset()
        self._write(event)

    def mouseDragged_(self, event):
        self._write(event)

    def mouseUp_(self, event):
        self.pressed = False
        self.previous = None
        self.mouse_filter.reset()

    def drawRect_(self, dirty):
        from dptouch_window import brand_color
        w, h = self.bounds().size
        ink = brand_color()
        paper = art.box(.5, .5, w-1, h-1, 11)
        art.gradient(paper, art.rgb(0x211F24 if art.dark() else 0xFAF5F0),
                     art.rgb(0x262327 if art.dark() else 0xFEFBF7), 15)
        art.stroke(art.border(), paper, .8)
        if getattr(self, "grid_size", None) != (w, h):
            self.grid_size = (w, h)
            self.grid = A.NSBezierPath.bezierPath()
            for x in range(14, int(w - 7), 18):
                for y in range(30, int(h - 7), 18):
                    self.grid.appendBezierPathWithOvalInRect_(A.NSMakeRect(x, y, 1.5, 1.5))
        art.wash(art.tint("gestures"), .23).setFill()
        self.grid.fill()
        if not self.ink:
            for i in range(80):
                def pos(j):
                    return (w * (.17 + .66 * j / 80),
                            h * .6 + 13 * math.sin(j * math.pi / 20))
                _line(ink, 1 + 8 * self.feel.curve(i / 80), pos(i), pos(i + 1))
        for start, end, pressure in self.ink:
            width = 1 + 8 * pressure
            if start == end:
                _fill(ink, end[0] - width / 2, end[1] - width / 2, width, width, width / 2)
            else:
                _line(ink, width, start, end)
        if self.hover_tip:
            x, y, p, tilt = self.hover_tip
            radius = 5 + 5*p
            ring = A.NSBezierPath.bezierPathWithOvalInRect_(
                A.NSMakeRect(x-radius, y-radius, 2*radius, 2*radius))
            A.NSColor.labelColor().setStroke()
            ring.setLineWidth_(1.25)
            ring.stroke()
            if tilt:
                _line(ink, 2, (x, y), (x+18*tilt[0], y-18*tilt[1]))
        _text(self.caption or "在这里试写，也可以用鼠标从左向右体验压感", A.NSMakeRect(0, 5, w, 16), 11)


class PenCurve(A.NSView):
    def drawRect_(self, dirty):
        from dptouch_window import brand_color
        w, h = self.bounds().size
        paper = art.box(.5, .5, w-1, h-1, 11)
        art.gradient(paper, art.rgb(0x211F24 if art.dark() else 0xFAF5F0),
                     art.rgb(0x262327 if art.dark() else 0xFEFBF7), 15)
        art.stroke(art.border(), paper, .8)
        left, bottom, dx, dy = 14, 27, w - 28, h - 40
        for i in range(5):
            x, y = left + dx * i / 4, bottom + dy * i / 4
            _line(A.NSColor.separatorColor(), .5, (x, bottom), (x, bottom + dy))
            _line(A.NSColor.separatorColor(), .5, (left, y), (left + dx, y))
        _line(A.NSColor.tertiaryLabelColor(), 1, (left, bottom), (left + dx, bottom + dy))
        curve = self.feel.curve
        _line(brand_color(), 2, *((left + dx * i / 60, bottom + dy * curve(i / 60))
                                  for i in range(61)))
        caption = "半压输出  %d%%" % round(curve(.5) * 100)
        if self.output is not None:
            x, y = left + dx*self.feel.input_at(self.output), bottom + dy*self.output
            _line(A.NSColor.secondaryLabelColor(), 1, (left, y), (x, y), (x, bottom))
            _fill(A.NSColor.textBackgroundColor(), x-5, y-5, 10, 10, 5)
            _fill(brand_color(), x-3.5, y-3.5, 7, 7, 3.5)
            caption = "当前输出  %d%%" % round(100*self.output)
        _text(caption, A.NSMakeRect(0, 5, w, 16), 11)


def build(owner, v, x, w, y):
    from dptouch_window import _button, _label, _ThresholdSlider
    c = owner.c
    y = owner._section_label(v, x, y, "笔感与试写")
    owner._card(v, y, 275, x=x, w=w)
    for index, (key, name, desc, low) in enumerate((
            ("pen_pressure", "压感曲线", "向左更易出墨，向右需要更大力度", -4),
            ("pen_steady", "稳笔", "减少慢写时的抖动，调高后笔迹会略微滞后", 0))):
        top = y + 10 + index * 50
        v.addSubview_(_label(name, owner._r(x + 18, top, 98, 18), bold=True))
        v.addSubview_(_label(desc, owner._r(x + 18, top + 19, 294, 16), size=11.5, dim=True))
        slider = _ThresholdSlider.alloc().initWithFrame_(owner._r(x + 321, top + 6, w - 425, 27))
        slider.setMinValue_(low)
        slider.setMaxValue_(4)
        slider.setNumberOfTickMarks_(5 - low)
        slider.setAllowsTickMarkValuesOnly_(True)
        slider.setContinuous_(False)
        slider.setAccessibilityLabel_(name)
        slider.setTarget_(owner)
        slider.setAction_("onPenFeel:")
        _add(owner, v, key, slider)
        _add(owner, v, key + "_value",
             _label("", owner._r(x + w - 101, top + 9, 82, 18), size=12, right=True))
    _add(owner, v, "pen_curve", PenCurve.alloc().initWithFrame_(owner._r(x + 18, y + 108, 134, 118)))
    _add(owner, v, "pen_pad", PenTestPad.alloc().initWithFrame_(owner._r(x + 162, y + 108, w - 180, 118)))
    c["pen_pad"].chart = c["pen_curve"]
    c["pen_pad"].setAccessibilityLabel_("试写区，内容不会保存")
    c["pen_curve"].setAccessibilityElement_(True)
    c["pen_curve"].setAccessibilityRole_("AXImage")
    v.addSubview_(_label("仅影响专业笔，试写内容不会保存。", owner._r(x + 18, y + 239, w - 329, 17),
                         size=11.5, dim=True))
    _add(owner, v, "pen_guide", _button("笔感向导…", owner._r(x + w - 304, y + 234, 100, 26),
                                       owner, "onPenGuide:", small=True))
    _add(owner, v, "pen_reset", _button("恢复笔感", owner._r(x + w - 198, y + 234, 90, 26),
                                       owner, "onPenReset:", small=True))
    _add(owner, v, "pen_clear", _button("清空试写", owner._r(x + w - 105, y + 234, 90, 26),
                                       owner, "onPenClear:", small=True))
    y += 289
    owner._card(v, y, 68, x=x, w=w)
    art.tile(v, owner._r(x+16, y+18, 32, 32), "scope", "gestures", 19)
    v.addSubview_(_label("笔尖对齐", owner._r(x+60, y+13, w-302, 19), bold=True))
    _add(owner, v, "pen_align_status", _label("", owner._r(x+60, y+36, w-300, 18), size=11.5, dim=True))
    _add(owner, v, "pen_align_reset", _button("重置此档位", owner._r(x+w-231, y+20, 101, 28),
                                             owner, "onPenAlignReset:", small=True))
    c["pen_align_reset"].setToolTip_("只清除当前方向和画面尺寸的笔尖对齐")
    _add(owner, v, "pen_align", _button("五点对齐…", owner._r(x+w-121, y+20, 105, 28),
                                       owner, "onPenAlign:", small=True))
    y += 82
    owner._card(v, y, 68, x=x, w=w)
    art.tile(v, owner._r(x+16, y+18, 32, 32), "rectangle.dashed", "gestures", 19)
    v.addSubview_(_label("数位板模式", owner._r(x+60, y+13, w-235, 19), bold=True))
    _add(owner, v, "digitizer_status", _label("", owner._r(x+60, y+36, w-230, 18), size=11.5, dim=True))
    _add(owner, v, "digitizer", _button("设置书写区…", owner._r(x+w-152, y+20, 136, 28),
                                        owner.app, "actDigitizer:", small=True))
    refresh(owner)
    return y + 86


def refresh_alignment(owner):
    c = owner.c
    expected = GUIDE.context(owner.app)
    owner._pen_align_expected = expected
    c["pen_align"].setEnabled_(expected is not None)
    c["pen_align_reset"].setEnabled_(bool(expected and expected[1] != PA.IDENTITY))
    if expected:
        screen, correction = expected[:2]
        caption = "%d° · %d × %d · " % (screen.angle, screen.width, screen.height)
        caption += "已对齐" if correction != PA.IDENTITY else "轻点五个靶心，修正笔尖偏移"
    else:
        caption = "专业笔就绪且平板独立全屏显示时可用"
    c["pen_align_status"].setStringValue_(caption)
    if "digitizer" in c:
        active = DIGITIZER.active(owner.app)
        c["digitizer"].setTitle_("结束数位板模式" if active else "设置书写区…")
        c["digitizer_status"].setStringValue_("专业笔正在另一屏书写，结束后恢复原落点" if active else
                                             "在平板上写，等比映射到另一屏或选定画布。仅本次有效。")
        if active:
            c["pen_align_status"].setStringValue_("请先结束数位板模式，再对齐笔尖")


def reset_alignment(owner):
    expected = GUIDE.context(owner.app)
    if expected and expected == owner._pen_align_expected:
        records = PA.store(owner.app.cfg.get("pen_alignment"), expected[0], None)
        owner.app._apply(pen_alignment=records)
    refresh_alignment(owner)


def refresh(owner):
    refresh_alignment(owner)
    c = owner.c
    feel = PP.PenFeel.from_config(owner.app.cfg)
    if getattr(c['pen_curve'], 'feel', None) == feel:
        return
    c['pen_curve'].feel = feel
    c['pen_curve'].setAccessibilityLabel_("压感曲线，半压输出 %d%%" % round(feel.curve(.5)*100))
    c['pen_curve'].setNeedsDisplay_(True)
    c['pen_pad'].configure(owner.app.cfg)
    c['pen_pressure'].setIntegerValue_(feel.pressure)
    c['pen_steady'].setIntegerValue_(feel.steady)
    label = "标准" if not feel.pressure else ("偏软" if feel.pressure < 0 else "偏硬") + " %d" % abs(feel.pressure)
    if feel.response:
        label = "个人" + (label if feel.pressure else "")
    c['pen_pressure_value'].setStringValue_(label)
    c['pen_steady_value'].setStringValue_(("关闭", "轻微", "适中", "较强", "强")[feel.steady])
    c['pen_reset'].setEnabled_(bool(feel.pressure or feel.steady or feel.response))
