"""The drawing view: page rendering, ink capture, pan/zoom and touch routing."""

import math

import AppKit as A
import objc
import Quartz as Q

from .input import PointerArbiter
from .model import Sample, Stroke
from .render import draw_page

MIN_ZOOM, MAX_ZOOM = .2, 8.0
MIN_STEP = .6          # points between recorded samples
TABLET = 2             # NSTabletPointEventSubtype
ERASER_GROW = 1.0      # extra eraser radius (pt) for finger accuracy


class TCView(A.NSView):
    """A flipped page view. All state lives here or in the Library."""

    def initWithFrame_library_changed_(self, frame, library, changed):
        self = objc.super(TCView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.lib = library
        self.changed = changed
        self.mode = 'pen'
        self.tool, self.color, self.width = 'fountain', '#111111', 2.4
        self.arbiter = PointerArbiter()
        self._cache = {}
        self._sample = []
        self._preview = None
        self._erase_before = None
        self._space = False
        self._pan = None
        self._pinch = None
        self._tracked = {}
        self._erase_at = None
        self._touch_armed = False
        self._touch_started = False
        self._saw_tablet = False
        self._tablet_device = 0
        return self

    # ------------------------------------------------------------ 状态
    @objc.python_method
    def set_library(self, library):
        self.reset_input()
        self.lib = library
        self._cache.clear()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def set_mode(self, mode):
        if mode not in ('pen', 'finger', 'mouse'):
            raise ValueError(mode)
        if mode != self.mode:
            self.reset_input()
            self.mode = mode

    @objc.python_method
    def set_brush(self, tool, color, width):
        self.tool, self.color, self.width = tool, color, float(width)

    @objc.python_method
    def refresh_page(self):
        self._cache.clear()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def reset_input(self):
        """Drop any in-flight stroke or pan; never leave the pen pressed."""
        self._sample = []
        self._preview = None
        self._erase_before = None
        self._pan = None
        self._pinch = None
        self._tracked = {}
        self._erase_at = None
        self._touch_armed = False
        self._touch_started = False
        self.arbiter.reset()

    @objc.python_method
    def has_tablet(self):
        return self._saw_tablet

    # ------------------------------------------------------------ 几何
    @objc.python_method
    def page_size(self):
        from .model import SIZES
        return SIZES[self.lib.page.size]

    @objc.python_method
    def _page_point(self, view_point):
        zoom, px, py = self.lib.view
        return ((view_point[0] - px) / zoom, (view_point[1] - py) / zoom)

    @objc.python_method
    def _view_point(self, page_point):
        zoom, px, py = self.lib.view
        return (page_point[0] * zoom + px, page_point[1] * zoom + py)

    @objc.python_method
    def fit_page(self):
        bounds = self.bounds()
        width, height = self.page_size()
        if not bounds.size.width or not bounds.size.height:
            return
        zoom = min((bounds.size.width - 48) / width, (bounds.size.height - 48) / height)
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        pan_x = (bounds.size.width - width * zoom) / 2
        pan_y = (bounds.size.height - height * zoom) / 2
        if self.lib.set_view(zoom, pan_x, pan_y):
            self.setNeedsDisplay_(True)

    @objc.python_method
    def zoom_by(self, factor, anchor=None):
        zoom, px, py = self.lib.view
        new = max(MIN_ZOOM, min(MAX_ZOOM, zoom * factor))
        if new == zoom:
            return
        if anchor is None:
            bounds = self.bounds()
            anchor = (bounds.size.width / 2, bounds.size.height / 2)
        page = ((anchor[0] - px) / zoom, (anchor[1] - py) / zoom)
        self.lib.set_view(new, anchor[0] - page[0] * new, anchor[1] - page[1] * new)
        self.setNeedsDisplay_(True)

    def isFlipped(self):
        return True

    def acceptsFirstResponder(self):
        return True

    # ------------------------------------------------------------ 绘制
    def drawRect_(self, dirty):
        page = self.lib.page
        zoom, px, py = self.lib.view
        context = A.NSGraphicsContext.currentContext().CGContext()
        # The canvas sits on the window background; the paper is drawn opaque.
        A.NSColor.windowBackgroundColor().set()
        A.NSBezierPath.fillRect_(self.bounds())
        A.NSGraphicsContext.saveGraphicsState()
        try:
            Q.CGContextTranslateCTM(context, px, py)
            Q.CGContextScaleCTM(context, zoom, zoom)
            draw_page(context, page, include_paper=True,
                      preview=self._preview, cache=self._cache)
        finally:
            A.NSGraphicsContext.restoreGraphicsState()

    # ------------------------------------------------------------ 笔/鼠标
    @objc.python_method
    def _is_tablet(self, event):
        try:
            return event.subtype() == TABLET and bool(event.deviceID())
        except Exception:
            return False

    @objc.python_method
    def _sample_at(self, event, local):
        page = self._page_point((local.x, local.y))
        stylus = self._is_tablet(event)
        if stylus:
            self._saw_tablet = True
            self._tablet_device = int(event.deviceID())
            pressure = float(event.pressure())
            tilt = event.tilt()
            if hasattr(tilt, 'x'):
                tx, ty = float(tilt.x), float(tilt.y)
            else:
                tx, ty = float(tilt[0]), float(tilt[1])
        else:
            pressure, tx, ty = 1.0, 0.0, 0.0
        width, height = self.page_size()
        return Sample(max(0.0, min(width, page[0])), max(0.0, min(height, page[1])),
                      max(0.0, min(1.0, pressure)), tx, ty)

    def mouseDown_(self, event):
        self.window().makeFirstResponder_(self)
        local = self.convertPoint_fromView_(event.locationInWindow(), None)
        source = 'stylus' if self._is_tablet(event) else 'mouse'
        if self._space:
            self._pan = (local.x, local.y, self.lib.view[1], self.lib.view[2])
            return
        if not self.arbiter.can_start_ink(self.mode, source):
            return
        if self.tool == 'eraser':
            self._erase_at = None
            self._erase_before = self.lib.begin_erase()
            self._erase(local)
            return
        self._sample = [self._sample_at(event, local)]
        self._preview = self._stroke(self._sample)
        self.setNeedsDisplay_(True)

    def mouseDragged_(self, event):
        local = self.convertPoint_fromView_(event.locationInWindow(), None)
        if self._pan is not None:
            x0, y0, px, py = self._pan
            self.lib.set_view(self.lib.view[0], px + local.x - x0, py + local.y - y0)
            self.setNeedsDisplay_(True)
            return
        if self._erase_before is not None:
            self._erase(local)
            return
        if not self._sample:
            return
        sample = self._sample_at(event, local)
        last = self._sample[-1]
        if math.hypot(sample.x - last.x, sample.y - last.y) < MIN_STEP and \
                abs(sample.pressure - last.pressure) < .02:
            return
        self._sample.append(sample)
        self._preview = self._stroke(self._sample)
        self.setNeedsDisplay_(True)

    def mouseUp_(self, event):
        local = self.convert_point(event)
        if self._pan is not None:
            self._pan = None
            return
        if self._erase_before is not None:
            self._erase(local)
            before, self._erase_before = self._erase_before, None
            self.lib.end_erase(before)
            self._changed()
            return
        if not self._sample:
            return
        sample = self._sample_at(event, local)
        if (sample.x, sample.y) != (self._sample[-1].x, self._sample[-1].y):
            self._sample.append(sample)
        stroke, self._sample, self._preview = self._stroke(self._sample), [], None
        self.lib.add_stroke(stroke)
        self._changed()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def convert_point(self, event):
        return self.convertPoint_fromView_(event.locationInWindow(), None)

    @objc.python_method
    def _stroke(self, samples):
        return Stroke(self.tool, self.color, self.width, list(samples))

    @objc.python_method
    def _erase(self, local):
        page = self._page_point((local.x, local.y))
        radius = self.width / 2 + ERASER_GROW
        path = [self._erase_at, page] if self._erase_at else [page]
        self._erase_at = page
        self.lib.erase_hits(path, radius, record=False)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _changed(self):
        if callable(self.changed):
            self.changed()

    # ------------------------------------------------------------ 导航
    def scrollWheel_(self, event):
        dx = event.scrollingDeltaX()
        dy = event.scrollingDeltaY()
        if not dx and not dy:
            return
        if event.modifierFlags() & A.NSEventModifierFlagCommand:
            local = self.convert_point(event)
            self.zoom_by(1 + (dy / 200.0), (local.x, local.y))
            return
        zoom, px, py = self.lib.view
        self.lib.set_view(zoom, px + dx, py + dy)
        self.setNeedsDisplay_(True)

    def magnifyWithEvent_(self, event):
        local = self.convert_point(event)
        self.zoom_by(1 + event.magnification(), (local.x, local.y))

    def keyDown_(self, event):
        key = event.charactersIgnoringModifiers() or ''
        if key == ' ':
            self._space = True
            A.NSCursor.openHandCursor().push()
            return
        if key == '\x1b':
            self.reset_input()
            self.setNeedsDisplay_(True)
            return
        objc.super(TCView, self).keyDown_(event)

    def keyUp_(self, event):
        if (event.charactersIgnoringModifiers() or '') == ' ':
            self._space = False
            A.NSCursor.pop()
            return
        objc.super(TCView, self).keyUp_(event)

    # ------------------------------------------------------------ 手指触点
    @objc.python_method
    def _contact_point(self, nx, ny):
        window = self.window()
        screen = (window.screen() if window is not None else None) or A.NSScreen.mainScreen()
        frame = screen.frame()
        # Normalized touch space starts at the display's top-left corner.
        point = A.NSPoint(frame.origin.x + nx * frame.size.width,
                          frame.origin.y + (1.0 - ny) * frame.size.height)
        in_window = window.convertPointFromScreen_(point) if window is not None else point
        return self.convertPoint_fromView_(in_window, None)

    @objc.python_method
    def receive_touch(self, frame):
        """Apply a host contact snapshot (normalized display coordinates)."""
        if frame.get('cancelled'):
            self._cancel_touch()
            return
        contacts = []
        for cid, nx, ny in frame.get('contacts', ()):
            local = self._contact_point(nx, ny)
            contacts.append((cid, local.x, local.y))
        if not contacts:
            self._touch_armed, self._touch_started = True, False
        elif not self._touch_armed:
            # A gesture that began outside the canvas must not draw here.
            if self._touch_started:
                self._cancel_touch()
            return
        elif not self._touch_started:
            bounds = self.bounds()
            if not all(0 <= x <= bounds.size.width and 0 <= y <= bounds.size.height
                       for _, x, y in contacts):
                self._touch_armed = False
                return
            self._touch_started = True
        points = contacts
        actions = self.arbiter.touch(points, self.mode)
        for action in actions:
            if action[0] == 'cancel':
                self._sample, self._preview = [], None
                self.setNeedsDisplay_(True)
            elif action[0] == 'end':
                self._commit_finger()
            elif action[0] == 'ink':
                self._finger_point(action[1])
        if len(points) >= 2:
            self._navigate(points)
        else:
            self._pinch = None

    @objc.python_method
    def _cancel_touch(self):
        self._sample, self._preview = [], None
        self._tracked = {}
        self._pinch = None
        self._touch_armed = self._touch_started = False
        self.arbiter.reset()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _finger_point(self, point):
        page = self._page_point((point[0], point[1]))
        width, height = self.page_size()
        sample = Sample(max(0.0, min(width, page[0])), max(0.0, min(height, page[1])), 1.0, 0.0, 0.0)
        if not self._sample:
            self._sample = [sample]
        else:
            last = self._sample[-1]
            if math.hypot(sample.x - last.x, sample.y - last.y) >= MIN_STEP:
                self._sample.append(sample)
        self._preview = self._stroke(self._sample)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _commit_finger(self):
        if not self._sample:
            return
        stroke, self._sample, self._preview = self._stroke(self._sample), [], None
        self.lib.add_stroke(stroke)
        self._changed()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _navigate(self, points):
        (_, x0, y0), (_, x1, y1) = points[0], points[1]
        centre = ((x0 + x1) / 2, (y0 + y1) / 2)
        distance = max(1.0, math.hypot(x1 - x0, y1 - y0))
        if self._pinch is None:
            zoom, px, py = self.lib.view
            anchor = ((centre[0] - px) / zoom, (centre[1] - py) / zoom)
            self._pinch = (distance, zoom, anchor, centre)
            return
        start_distance, start_zoom, anchor, _ = self._pinch
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, start_zoom * distance / start_distance))
        self.lib.set_view(zoom, centre[0] - anchor[0] * zoom, centre[1] - anchor[1] * zoom)
        self.setNeedsDisplay_(True)
