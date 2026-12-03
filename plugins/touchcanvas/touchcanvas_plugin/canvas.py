"""The drawing view: page rendering, ink capture, pan/zoom and touch routing."""

import math
import time

import AppKit as A
import objc
import Quartz as Q

from .input import PointerArbiter
from .model import Sample, Stroke, estimate_step, smooth_samples
from .render import draw_page
from .design import WIDE_BREAK, color

MIN_ZOOM, MAX_ZOOM = .2, 8.0
MIN_STEP = .6          # points between recorded samples
TABLET = 1             # NSTabletPointEventSubtype (proximity is 2)
ERASER_GROW = 1.0      # extra eraser radius (pt) for finger accuracy
LIVE_ALPHA = .35        # one-pole preview filter, per touch sample


def _subtract_rect(area, obstacle):
    cut = A.NSIntersectionRect(area, obstacle)
    if A.NSIsEmptyRect(cut):
        return (area,)
    x, y, right, bottom = A.NSMinX(area), A.NSMinY(area), A.NSMaxX(area), A.NSMaxY(area)
    l, t, r, b = A.NSMinX(cut), A.NSMinY(cut), A.NSMaxX(cut), A.NSMaxY(cut)
    pieces = ((x, y, l-x, bottom-y), (r, y, right-r, bottom-y),
              (l, y, r-l, t-y), (l, b, r-l, bottom-b))
    return tuple(A.NSMakeRect(*piece) for piece in pieces if piece[2] > 0 and piece[3] > 0)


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
        self.opacity = 1.0
        self.accepts_contact = lambda x, y: True
        self.cursor_obstacles = tuple
        self._cursor_cache = None
        self.arbiter = PointerArbiter()
        self._cache = {}
        self._sample = []
        self._live = []
        self._preview = None
        self._erase_before = None
        self._space = False
        self._pan = None
        self._pinch = None
        self._tracked = {}
        self._erase_at = None
        self._touch_blocked = False
        self._touch_started = False
        self._last_contact = 0.0
        self._pan_touch = None
        self._saw_tablet = False
        self._tablet_device = 0
        self._log = lambda _message: None
        return self

    # ------------------------------------------------------------ 状态
    @objc.python_method
    def set_logger(self, log):
        self._log = log or (lambda _message: None)

    @objc.python_method
    def set_library(self, library):
        self.reset_input()
        self.lib = library
        self.refresh_page()

    @objc.python_method
    def set_finger_ink(self, enabled):
        self.arbiter.finger_ink = bool(enabled)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def set_mode(self, mode):
        if mode not in ('pen', 'finger', 'mouse'):
            raise ValueError(mode)
        if mode != self.mode:
            self.reset_input()
            self.mode = mode
            self.invalidate_pen_cursor()

    @objc.python_method
    def set_brush(self, tool, color, width, opacity=None):
        resize_cursor = (tool, float(width)) != (self.tool, self.width)
        self.tool, self.color, self.width = tool, color, float(width)
        if opacity is not None:
            self.opacity = float(opacity)
        if resize_cursor:
            self.invalidate_pen_cursor()

    @objc.python_method
    def refresh_page(self):
        self._cache.clear()
        self.invalidate_pen_cursor()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def reset_input(self):
        """Drop any in-flight stroke or pan; never leave the pen pressed."""
        self._sample = []
        self._live = []
        self._preview = None
        self._erase_before = None
        self._pan = None
        self._pinch = None
        self._tracked = {}
        self._erase_at = None
        self._touch_blocked = False
        self._touch_started = False
        self.arbiter.reset()
        if self._space:
            self._space = False
            self.invalidate_pen_cursor()

    @objc.python_method
    def has_tablet(self):
        return self._saw_tablet

    # ------------------------------------------------------------ 几何
    @objc.python_method
    def page_size(self):
        return self.lib.page.dimensions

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
        # Keep clear of the floating chrome: caption above, brush bar below.
        margin_x, margin_top, margin_bottom = self.page_margins()
        if self.lib.page.size == 'free':
            self._set_view(1, margin_x, margin_top)
            return
        zoom = min((bounds.size.width - 2 * margin_x) / width,
                   (bounds.size.height - margin_top - margin_bottom) / height)
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        pan_x = (bounds.size.width - width * zoom) / 2
        # This view is flipped: pan_y counts down from the top edge, so it
        # starts at the caption margin rather than at the bottom one.
        pan_y = margin_top + (bounds.size.height - margin_top - margin_bottom
                              - height * zoom) / 2
        self._set_view(zoom, pan_x, pan_y)

    @objc.python_method
    def _set_view(self, zoom, x, y):
        if self.lib.set_view(zoom, x, y):
            self.invalidate_pen_cursor()
            self.setNeedsDisplay_(True)

    @objc.python_method
    def page_margins(self, free=None):
        compact = self.bounds().size.width < WIDE_BREAK
        if free is None:
            free = self.lib.page.size == 'free'
        return (16, 66, 134 if compact else 92) if free else (
            32, 72, 138 if compact else 102)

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
        self._set_view(new, anchor[0] - page[0] * new, anchor[1] - page[1] * new)

    def isFlipped(self):
        return True

    def acceptsFirstResponder(self):
        return True

    @objc.python_method
    def invalidate_pen_cursor(self):
        win = self.window()
        if win is not None:
            win.invalidateCursorRectsForView_(self)

    @objc.python_method
    def pen_cursor(self):
        if self.mode != 'pen' or self._space:
            return None
        width = self.width + (2 * ERASER_GROW if self.tool == 'eraser' else 0)
        # Keep a fine nib visible and prevent extreme zoom from making a huge OS cursor.
        diameter = max(6, min(96, round(width * self.lib.view[0])))
        if self._cursor_cache is None or self._cursor_cache[0] != diameter:
            size = diameter + 4
            def render(_rect):
                ring = A.NSBezierPath.bezierPathWithOvalInRect_(A.NSMakeRect(2, 2, diameter, diameter))
                A.NSColor.whiteColor().setStroke()
                ring.setLineWidth_(2.6)
                ring.stroke()
                A.NSColor.blackColor().setStroke()
                ring.setLineWidth_(1.05)
                ring.stroke()
                return True
            image = A.NSImage.imageWithSize_flipped_drawingHandler_((size, size), False, render)
            cursor = A.NSCursor.alloc().initWithImage_hotSpot_(image, (size/2, size/2))
            self._cursor_cache = diameter, cursor
        return self._cursor_cache[1]

    @objc.python_method
    def pen_cursor_regions(self):
        zoom, x, y = self.lib.view
        width, height = self.page_size()
        area = A.NSIntersectionRect(self.visibleRect(), A.NSMakeRect(x, y, width*zoom, height*zoom))
        regions = () if A.NSIsEmptyRect(area) else (area,)
        for obstacle in self.cursor_obstacles():
            regions = tuple(piece for region in regions for piece in _subtract_rect(region, obstacle))
        return regions

    def resetCursorRects(self):
        objc.super(TCView, self).resetCursorRects()
        cursor = A.NSCursor.openHandCursor() if self._space else self.pen_cursor()
        if cursor is not None:
            for rect in self.pen_cursor_regions():
                self.addCursorRect_cursor_(rect, cursor)

    def resignFirstResponder(self):
        if self._space:
            self._space = False
            self.invalidate_pen_cursor()
        return objc.super(TCView, self).resignFirstResponder()

    # ------------------------------------------------------------ 绘制
    def drawRect_(self, dirty):
        page = self.lib.page
        zoom, px, py = self.lib.view
        context = A.NSGraphicsContext.currentContext().CGContext()
        # The canvas sits on the window background; the paper is drawn opaque.
        color(self, 'desk').set()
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
        if (self.mode == 'finger' and source == 'mouse'
                and time.monotonic() - self._last_contact > 1.5):
            # No tablet contacts (no module, or a trackpad): a plain drag is
            # still a deliberate finger/mouse stroke, so keep the canvas usable.
            source = 'finger'
        try:
            self._log('画布按下: 模式=%s 来源=%s subtype=%s device=%s 压力=%.2f 层=%.0f,%.0f'
                      % (self.mode, source, event.subtype(), event.deviceID(),
                         event.pressure(), local.x, local.y))
        except Exception:
            pass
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
        self._live = list(self._sample)
        self._preview = self._stroke(self._sample)
        self.setNeedsDisplay_(True)

    def mouseDragged_(self, event):
        local = self.convertPoint_fromView_(event.locationInWindow(), None)
        if self._pan is not None:
            x0, y0, px, py = self._pan
            self._set_view(self.lib.view[0], px + local.x - x0, py + local.y - y0)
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
    def _stroke(self, samples, smooth=False):
        return Stroke(self.tool, self.color, self.width, list(samples), bool(smooth), self.opacity)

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
        self._set_view(zoom, px + dx, py + dy)

    def magnifyWithEvent_(self, event):
        local = self.convert_point(event)
        self.zoom_by(1 + event.magnification(), (local.x, local.y))

    def keyDown_(self, event):
        key = event.charactersIgnoringModifiers() or ''
        if key == ' ':
            if not self._space:
                self._space = True
                self.invalidate_pen_cursor()
            return
        if key == '\x1b':
            self.reset_input()
            self.setNeedsDisplay_(True)
            return
        objc.super(TCView, self).keyDown_(event)

    def keyUp_(self, event):
        if (event.charactersIgnoringModifiers() or '') == ' ':
            self._space = False
            self.invalidate_pen_cursor()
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
        if contacts:
            self._last_contact = time.monotonic()
            if not self._touch_started:
                bounds = self.bounds()
                inside = all(0 <= x <= bounds.size.width and 0 <= y <= bounds.size.height
                             and self.accepts_contact(x, y) for _, x, y in contacts)
                if not inside:
                    # A gesture that began outside must not start drawing when
                    # it wanders in; wait for a neutral frame before the next.
                    self._touch_blocked = True
                    self._log('触点在画布外, 忽略: %.0f,%.0f (画布 %.0fx%.0f)'
                              % (contacts[0][1], contacts[0][2],
                                 bounds.size.width, bounds.size.height))
                    return
                if self._touch_blocked:
                    return
                self._touch_started = True
                self._log('触点: %d 个, 首个 %.0f,%.0f (归一 %.4f,%.4f)'
                          % (len(contacts), contacts[0][1], contacts[0][2],
                             frame['contacts'][0][1], frame['contacts'][0][2]))
        else:
            self._touch_started = False
            self._touch_blocked = False
            self._pan_touch = None
        points = contacts
        actions = self.arbiter.touch(points, self.mode)
        for action in actions:
            if action[0] == 'cancel':
                self._sample, self._live, self._preview = [], [], None
                self.setNeedsDisplay_(True)
            elif action[0] == 'end':
                self._commit_finger()
            elif action[0] == 'ink':
                self._finger_point(action[1])
            elif action[0] == 'pan':
                point = action[1]
                if self._pan_touch is not None:
                    dx = point[0] - self._pan_touch[0]
                    dy = point[1] - self._pan_touch[1]
                    zoom, px, py = self.lib.view
                    self._set_view(zoom, px + dx, py + dy)
                self._pan_touch = point
        if len(points) >= 2:
            self._navigate(points)
        else:
            self._pinch = None

    @objc.python_method
    def _cancel_touch(self):
        self._sample, self._live, self._preview = [], [], None
        self._tracked = {}
        self._pinch = None
        self._touch_blocked = self._touch_started = False
        self.arbiter.reset()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _finger_point(self, point):
        page = self._page_point((point[0], point[1]))
        width, height = self.page_size()
        sample = Sample(max(0.0, min(width, page[0])), max(0.0, min(height, page[1])), 1.0, 0.0, 0.0)
        if not self._sample:
            self._sample = [sample]
            self._live = [sample]
        else:
            last = self._sample[-1]
            if math.hypot(sample.x - last.x, sample.y - last.y) >= MIN_STEP:
                self._sample.append(sample)
                previous = self._live[-1]
                # A causal one-pole filter keeps the live line smooth without
                # the cost (or the lag) of blurring the whole stroke each frame.
                self._live.append(Sample(previous.x + LIVE_ALPHA * (sample.x - previous.x),
                                         previous.y + LIVE_ALPHA * (sample.y - previous.y),
                                         sample.pressure, sample.tx, sample.ty))
        self._preview = self._stroke(self._live, smooth=True)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _commit_finger(self):
        if not self._sample:
            return
        # Finger ink is quantized by the panel; blur hard enough to erase the
        # staircase, which is fine because a fingertip has no pressure detail.
        step = estimate_step(self._sample)
        sigma = max(6.0, min(26.0, 2.4 * step))
        smoothed = smooth_samples(self._sample, sigma=sigma)
        self._log('手指笔画: %d -> %d 点' % (len(self._sample), len(smoothed)))
        stroke, self._sample, self._live, self._preview = self._stroke(smoothed, smooth=True), [], [], None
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
        self._set_view(zoom, centre[0] - anchor[0] * zoom, centre[1] - anchor[1] * zoom)
