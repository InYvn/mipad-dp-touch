"""Canvas input tests: pen/mouse/finger routing, no double ink, pan/zoom."""

import sys
import tempfile
import unittest
from pathlib import Path

if sys.platform != 'darwin':
    raise unittest.SkipTest('TouchCanvas requires AppKit')

import AppKit as A

from touchcanvas_plugin.canvas import TCView
from touchcanvas_plugin.model import Library


class Event:
    """The subset of NSEvent the view reads."""

    def __init__(self, x, y, subtype=0, pressure=1.0, tilt=(0.0, 0.0), device=0):
        self._point = A.NSPoint(x, y)
        self._subtype = subtype
        self._pressure = pressure
        self._tilt = tilt
        self._device = device

    def locationInWindow(self):
        return self._point

    def subtype(self):
        return self._subtype

    def deviceID(self):
        return self._device

    def pressure(self):
        return self._pressure

    def tilt(self):
        return self._tilt


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.lib = Library(Path(self.temp.name))
        self.lib.set_size('letter')
        self.lib.set_view(1.0, 0.0, 0.0)
        self.win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            A.NSMakeRect(0, 0, 400, 500), A.NSWindowStyleMaskBorderless,
            A.NSBackingStoreBuffered, False)
        self.changes = []
        self.view = TCView.alloc().initWithFrame_library_changed_(
            A.NSMakeRect(0, 0, 400, 500), self.lib, lambda: self.changes.append(1))
        self.win.setContentView_(self.view)

    def drag(self, points, **kwargs):
        self.view.mouseDown_(Event(*points[0], **kwargs))
        for point in points[1:]:
            self.view.mouseDragged_(Event(*point, **kwargs))
        self.view.mouseUp_(Event(*points[-1], **kwargs))

    def test_pen_mode_inks_only_with_the_stylus(self):
        self.view.set_mode('pen')
        self.view.set_brush('fountain', '#111111', 3)
        self.drag([(60, 60), (160, 60)], subtype=1, pressure=.4, device=0x4D50)
        self.assertEqual(len(self.lib.page.strokes), 1)
        self.assertEqual(self.lib.page.strokes[0].points[0].pressure, .4)
        self.assertTrue(self.view.has_tablet())
        self.drag([(60, 80), (160, 80)])
        self.assertEqual(len(self.lib.page.strokes), 1)     # mouse ignored in pen mode

    def test_brush_cursor_tracks_width_and_zoom_only_in_pen_mode(self):
        self.view.set_brush('fountain', '#111111', 16)
        small = self.view.pen_cursor()
        self.view.zoom_by(2, (0, 0))
        large = self.view.pen_cursor()
        self.assertGreater(large.image().size().width, small.image().size().width)
        self.assertEqual(large.hotSpot().x, large.image().size().width / 2)
        self.view.set_mode('mouse')
        self.assertIsNone(self.view.pen_cursor())

    def test_cursor_regions_stay_on_paper_and_out_of_chrome(self):
        self.lib.set_view(1, 10, 20)
        self.view.cursor_obstacles = lambda: (A.NSMakeRect(80, 50, 80, 50),)
        regions = self.view.pen_cursor_regions()
        self.assertTrue(any(A.NSPointInRect((25, 40), r) for r in regions))
        self.assertFalse(any(A.NSPointInRect((5, 40), r) for r in regions))
        self.assertFalse(any(A.NSPointInRect((90, 60), r) for r in regions))

    def test_tablet_proximity_subtype_is_not_a_pen_point(self):
        # NSTabletPointEventSubtype is 1; 2 is proximity and never draws.
        self.view.set_mode('pen')
        self.drag([(50, 50), (90, 50)], subtype=2, pressure=.5, device=0x4D50)
        self.assertEqual(self.lib.page.strokes, [])
        self.assertFalse(self.view.has_tablet())

    def test_mouse_mode_inks_with_a_plain_drag(self):
        self.view.set_mode('mouse')
        self.view.set_brush('ballpoint', '#1F6FEB', 2)
        self.drag([(40, 40), (120, 90)])
        self.assertEqual(len(self.lib.page.strokes), 1)
        self.assertEqual(self.lib.page.strokes[0].tool, 'ballpoint')
        self.assertTrue(self.changes)

    def test_a_single_tap_leaves_a_visible_dot(self):
        self.view.set_mode('mouse')
        self.view.mouseDown_(Event(90, 90))
        self.view.mouseUp_(Event(90, 90))
        self.assertEqual(len(self.lib.page.strokes), 1)
        self.assertEqual(len(self.lib.page.strokes[0].points), 1)

    def test_finger_mode_inks_from_touch_and_two_fingers_zoom(self):
        self.view.set_mode('finger')
        self.view.set_finger_ink(True)
        self.view.set_brush('fountain', '#111111', 3)
        self.view.arbiter.reset()
        # Contacts are mapped 1:1 here so the test is about policy, not screens.
        self.view._contact_point = lambda nx, ny: A.NSPoint(nx, ny)
        self.view.receive_touch({'contacts': (), 'cancelled': False})       # arm
        self.view.receive_touch({'contacts': [(1, 50, 50)], 'cancelled': False})
        self.view.receive_touch({'contacts': [(1, 120, 60)], 'cancelled': False})
        self.assertEqual(len(self.lib.page.strokes), 0)                     # still drawing
        self.view.receive_touch({'contacts': (), 'cancelled': False})       # lift
        self.assertEqual(len(self.lib.page.strokes), 1)

        zoom = self.lib.view[0]
        self.view.receive_touch({'contacts': [(2, 100, 100), (3, 200, 100)],
                                 'cancelled': False})
        self.view.receive_touch({'contacts': [(2, 50, 100), (3, 250, 100)],
                                 'cancelled': False})
        self.assertGreater(self.lib.view[0], zoom)

    def test_first_contact_frame_inside_can_start_a_stroke(self):
        # The bridge may deliver the first frame already pressed: it must ink
        # without waiting for a neutral frame.
        self.view.set_mode('finger')
        self.view.set_finger_ink(True)
        self.view._contact_point = lambda nx, ny: A.NSPoint(nx, ny)
        self.view.receive_touch({'contacts': [(1, 60, 90)], 'cancelled': False})
        self.view.receive_touch({'contacts': [(1, 90, 90)], 'cancelled': False})
        self.view.receive_touch({'contacts': (), 'cancelled': False})
        self.assertEqual(len(self.lib.page.strokes), 1)

    def test_live_finger_preview_is_filtered_and_smooth(self):
        self.view.set_mode('finger')
        self.view.set_finger_ink(True)
        self.view._contact_point = lambda nx, ny: A.NSPoint(nx, ny)
        for i in range(30):
            self.view.receive_touch({'contacts': [(1, 40 + i * 6, 60 + 8 * (i // 3))],
                                     'cancelled': False})
        preview = self.view._preview
        self.assertTrue(preview.smooth)
        # A raw staircase only moves in whole grid steps; the live filter does not.
        self.assertTrue(any(abs(p.y - round(p.y / 8.0) * 8.0) > 0.5 for p in preview.points))

    def test_finger_gesture_starting_outside_never_draws(self):
        self.view.set_mode('finger')
        self.view.set_finger_ink(True)
        self.view._contact_point = lambda nx, ny: A.NSPoint(nx, ny)
        self.view.receive_touch({'contacts': (), 'cancelled': False})
        self.view.receive_touch({'contacts': [(1, -40, 20)], 'cancelled': False})
        self.view.receive_touch({'contacts': [(1, 60, 60)], 'cancelled': False})
        self.assertEqual(len(self.lib.page.strokes), 0)

    def test_cancelled_touch_drops_the_open_stroke(self):
        self.view.set_mode('finger')
        self.view._contact_point = lambda nx, ny: A.NSPoint(nx, ny)
        self.view.receive_touch({'contacts': (), 'cancelled': False})
        self.view.receive_touch({'contacts': [(1, 50, 50)], 'cancelled': False})
        self.view.receive_touch({'contacts': (), 'cancelled': True})
        self.assertEqual(len(self.lib.page.strokes), 0)

    def test_eraser_removes_a_whole_stroke_as_one_undo(self):
        self.view.set_mode('mouse')
        self.view.set_brush('fountain', '#111111', 3)
        self.drag([(50, 300), (300, 300)])
        self.view.set_brush('eraser', '#111111', 12)
        self.drag([(100, 300), (200, 300)])
        self.assertEqual(len(self.lib.page.strokes), 0)
        self.assertTrue(self.lib.can_undo)
        self.lib.undo()
        self.assertEqual(len(self.lib.page.strokes), 1)

    def test_escape_and_mode_change_never_leave_a_pressed_pen(self):
        self.view.set_mode('mouse')
        self.view.mouseDown_(Event(60, 60))
        self.assertTrue(self.view._sample)
        self.view.set_mode('pen')
        self.assertFalse(self.view._sample)
        self.assertEqual(len(self.lib.page.strokes), 0)

    def test_space_drag_pans_without_inking(self):
        self.view.set_mode('mouse')
        self.view._space = True
        before = self.lib.view
        self.drag([(100, 100), (140, 130)])
        self.assertEqual(len(self.lib.page.strokes), 0)
        self.assertNotEqual(self.lib.view[1:], before[1:])


if __name__ == '__main__':
    unittest.main()
