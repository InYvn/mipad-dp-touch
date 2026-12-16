#!/usr/bin/env python3
"""Native navigation regression tests, run with .venv/bin/python on macOS.

Only our own transparent, non-interactive test window is ordered behind other
windows. Pause its Core Animation clock to check exact frames without sleeps.
"""
import time
import unittest
from unittest.mock import patch

from selftest_settings_studio import A, D, DP, W, Host
import Quartz as Q

import dptouch_navigation as motion


def animation(view, key="position.x"):
    return view.layer().animationForKey_("dpt.navigation." + key)


class NavigationMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        A.NSApplication.sharedApplication()
        A.NSApp.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)

    def setUp(self):
        self.app = Host()
        self.enterContext(patch.object(DP, "displays", lambda: self.app.screens))
        self.enterContext(patch.object(DP, "current", lambda did: self.app._disp_modes[1]))
        self.reduced = self.enterContext(patch.object(W, "reduce_motion", return_value=False))
        self.w = W.SettingsWindow.alloc().initWithApp_appName_version_(
            self.app, "Mipad DP Touch", D.APP_VERSION)
        self.app.win = self.w
        self.w._last_st = self.app.st
        win = self.w.win
        self.addCleanup(win.orderOut_, None)
        win.setAlphaValue_(0.)
        win.setIgnoresMouseEvents_(True)
        self.w._relayout(animate=False)
        win.orderBack_(None)
        win.displayIfNeeded()
        self.root = win.contentView()
        self.clock = self.root.superview().layer()
        self.advance(0)

    def tearDown(self):
        self.assertFalse(self.app.log_errors)

    def advance(self, elapsed):
        Q.CATransaction.flush()
        Q.CATransaction.begin()
        Q.CATransaction.setDisableActions_(True)
        now = self.clock.timeOffset() if self.clock.speed() == 0 else Q.CACurrentMediaTime()
        self.clock.setSpeed_(0)
        self.clock.setTimeOffset_(now + elapsed)
        Q.CATransaction.commit()
        Q.CATransaction.flush()

    def click(self, key):
        b = self.w.c[key]
        self.assertTrue(A.NSApp.sendAction_to_from_(b.action(), b.target(), b))
        self.w.win.displayIfNeeded()
        Q.CATransaction.flush()

    def check_selected(self, name, marker):
        button, highlight = self.w.c[name], self.w.c[marker]
        self.assertTrue(button.state())
        self.assertTrue(button.isAccessibilitySelected())
        self.assertFalse(highlight.isAccessibilityElement())
        self.assertEqual(highlight.frame(), button.frame())
        w, h = button.bounds().size
        point = button.convertPoint_toView_((w/2, h/2), self.root.superview())
        self.assertEqual(self.root.hitTest_(point), button)

    def test_rapid_reverse_starts_at_current_frame(self):
        w = self.w
        tab, bar = w.c["tab_selection"], w.c["toolbar_status"]
        start = tab.frame()
        self.click("tab_settings")
        self.check_selected("tab_settings", "tab_selection")
        self.assertTrue(animation(w._page_viewport).isAdditive())
        self.assertGreater(animation(w._page_viewport).fromValue(), 0)
        self.advance(.082)
        mid = motion.current(tab)
        self.assertLess(start.origin.x, mid.origin.x)
        self.assertLess(mid.origin.x, tab.frame().origin.x)
        self.assertGreater(mid.size.width, start.size.width)
        self.click("tab_device")
        self.assertIs(w.c["tab_selection"], tab)
        self.assertIs(w.c["toolbar_status"], bar)
        self.assertLess(animation(w._page_viewport).fromValue(), 0)
        resumed = motion.current(tab)
        self.assertAlmostEqual(resumed.origin.x, mid.origin.x, delta=.1)
        self.assertAlmostEqual(resumed.size.width, mid.size.width, delta=.1)
        previous = resumed.origin.x
        for _ in range(20):
            self.advance(1/60)
            x = motion.current(tab).origin.x
            self.assertLessEqual(x, previous+.01)
            self.assertGreaterEqual(x, start.origin.x-.01)
            previous = x
        self.assertEqual(motion.current(tab), start)
        self.check_selected("tab_device", "tab_selection")
        view = w._page_viewport.subviews()[0]
        self.click("tab_device")
        self.assertIs(w._page_viewport.subviews()[0], view)

    def test_sidebar_focus_and_keyboard_shortcuts(self):
        w = self.w
        w.c["tab_settings"].performClick_(None)
        sidebar = w.c["nav_general"]
        old = w.c["settings_scroll"]
        self.click("nav_appearance")
        self.assertIsNone(old.window())
        self.check_selected("nav_appearance", "side_selection")
        self.assertIs(sidebar, w.c["nav_general"])
        self.assertLess(animation(w.c["settings_scroll"], "position.y").fromValue(), 0)
        self.click("nav_runtime")
        self.assertLessEqual(abs(animation(w.c["side_selection"], "position.y").fromValue()), 24)
        self.click("nav_touch")
        self.assertGreater(animation(w.c["settings_scroll"], "position.y").fromValue(), 0)
        for key, code, page in (("2", 19, "plugins"), ("1", 18, "overview"), ("3", 20, "touch")):
            event = A.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                A.NSEventTypeKeyDown, (0, 0), A.NSEventModifierFlagCommand, time.monotonic(),
                w.win.windowNumber(), None, key, key, False, code)
            self.assertTrue(w.win.performKeyEquivalent_(event))
            self.assertEqual(w.page, page)
            self.check_selected("tab_"+W.top_destination(page), "tab_selection")
        self.assertIs(w.c["nav_general"], sidebar)
        self.check_selected("nav_touch", "side_selection")
        self.assertEqual(W.check_layout(self.root), [])

    def test_variable_width_filter_and_search(self):
        self.click("tab_extensions")
        c = self.w.c
        field, mark = c["extension_search"], c["filter_selection"]
        self.assertTrue(self.w.win.makeFirstResponder_(field))
        editor = self.w.win.firstResponder()
        width = mark.frame().size.width
        self.click("extension_filter_2")
        self.check_selected("extension_filter_2", "filter_selection")
        self.assertAlmostEqual(motion.current(mark).size.width, width, delta=.1)
        self.assertGreater(mark.frame().size.width, width)
        self.assertIsNotNone(animation(c["market_scroll"]))
        self.advance(.05)
        self.click("extension_filter_0")
        field.setStringValue_("Touch")
        self.click("extension_search")
        self.assertIs(self.w.win.firstResponder(), editor)
        self.assertEqual(self.w._extension_query, "Touch")
        self.assertIsNone(animation(c["market_scroll"]))
        self.advance(.4)
        self.assertEqual(motion.current(mark), c["extension_filter_0"].frame())

    def test_switch_and_gesture_react_immediately(self):
        self.click("tab_settings")
        self.click("nav_keyboard")
        c = self.w.c
        b = c["smooth"]
        b.performClick_(None)
        self.assertTrue(self.app.cfg["smooth_scroll"])
        self.assertTrue(b.state())
        self.advance(.055)
        thumb = b.thumb
        x = motion.current(thumb).origin.x
        self.assertTrue(0 < x < thumb.frame().origin.x)
        b.performClick_(None)
        self.assertFalse(self.app.cfg["smooth_scroll"])
        self.assertEqual(thumb.frame().origin.x, 0)
        self.assertAlmostEqual(animation(thumb).fromValue(), x, delta=.1)
        self.click("guide_row_1")
        self.assertIsNotNone(animation(c["guide_title"], "position.y"))
        self.click("nav_general")
        self.assertIsNone(c["guide_pad"].timer)

    def test_reduce_motion_during_navigation_and_hidden_window(self):
        w = self.w
        self.click("tab_extensions")
        deck, mark = w._page_viewport.superview(), w.c["tab_selection"]
        self.assertIsNotNone(animation(mark))
        self.assertIsNotNone(deck.layer().animationForKey_("transition"))
        foreign = Q.CATransition.animation()
        self.root.layer().addAnimation_forKey_(foreign, "transition")
        self.reduced.return_value = True
        A.NSWorkspace.sharedWorkspace().notificationCenter().postNotificationName_object_(
            A.NSWorkspaceAccessibilityDisplayOptionsDidChangeNotification, None)
        self.assertIsNone(animation(mark))
        self.assertIsNone(deck.layer().animationForKey_("transition"))
        self.assertIsNotNone(self.root.layer().animationForKey_("transition"))
        self.click("extension_filter_1")
        self.assertIsNone(animation(w.c["filter_selection"]))
        self.click("tab_settings")
        self.click("nav_keyboard")
        self.click("guide_row_2")
        self.assertIsNone(w.c["guide_pad"].timer)
        self.assertIsNone(animation(w.c["settings_scroll"], "position.y"))
        w.c["smooth"].performClick_(None)
        self.assertIsNone(animation(w.c["smooth"].thumb))
        self.assertIsNone(animation(mark))
        self.check_selected("nav_keyboard", "side_selection")
        self.reduced.return_value = False
        self.click("tab_device")
        self.assertIsNotNone(animation(mark))
        w.win.close()
        self.assertIsNone(animation(mark))
        self.click("tab_settings")
        self.assertIsNone(animation(w._page_viewport))
        self.assertIsNone(animation(mark))

    def test_function_key_jump_yields_to_manual_scroll(self):
        self.click("tab_settings")
        self.click("nav_keyboard")
        scroll = self.w.c["settings_scroll"]
        clip = scroll.contentView()
        start = clip.bounds().origin.y
        self.assertGreater(start, 0)
        self.w.onShowFunctionKeys_(None)
        self.assertIsNotNone(scroll._jump)
        A.NSNotificationCenter.defaultCenter().postNotificationName_object_(
            A.NSScrollViewWillStartLiveScrollNotification, scroll)
        self.assertIsNone(scroll._jump)
        self.assertAlmostEqual(clip.bounds().origin.y, start, delta=1.)
        self.reduced.return_value = True
        self.w.onShowFunctionKeys_(None)
        self.assertIsNone(scroll._jump)
        self.assertEqual(clip.bounds().origin.y, 0)

    def test_quick_start_and_display_panels(self):
        w = self.w
        self.click("wb_quick")
        self.assertGreater(animation(w._page_viewport).fromValue(), 0)
        self.assertIsNone(animation(w.c["tab_selection"]))
        self.click("quick_draw")
        art = w.c["quick_art"]
        self.assertLess(animation(art, "position.y").fromValue(), 0)
        mark = w.c["quick_selection"]
        self.assertEqual(mark.frame(), w.c["quick_draw"].frame())
        self.assertIsNotNone(animation(mark, "position.y"))
        self.advance(.042)
        interrupted = motion.current(mark)
        self.click("quick_draw")
        self.assertEqual(motion.current(mark), interrupted)
        self.click("quick_desk")
        self.assertGreater(animation(art, "position.y").fromValue(), 0)
        search = w.c["quick_search"]
        search.setStringValue_("手写")
        self.click("quick_search")
        self.assertTrue(mark.isHidden())
        self.assertIsNone(animation(art, "position.y"))
        self.click("quick_back")
        self.assertLess(animation(w._page_viewport).fromValue(), 0)
        self.click("tab_settings")
        self.click("nav_display")
        for index in (2, 0):
            w.c["display_sections"].setSelectedSegment_(index)
            self.click("display_sections")
            self.assertEqual(w._display_section, index)
            self.assertEqual(animation(w.c["display_area"]).fromValue() > 0, index == 2)
            self.assertFalse(w.c["display_section_%d" % index].isHidden())


if __name__ == "__main__":
    unittest.main(verbosity=2)
