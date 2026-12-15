"""Simulate Control Center transitions without opening it or toggling any mode."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_focus as focus


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.center = {"AXWindows": []}
        self.menu = dict(AXRole="AXMenuBarItem", AXIdentifier="com.apple.menuextra.controlcenter")
        self.agent = dict(AXExtrasMenuBar=dict(children=[self.menu]))
        self.tile = dict(AXRole="AXCheckBox", AXIdentifier="controlcenter-focus-modes-compact-2", AXValue=0)
        self.dnd = dict(AXRole="AXCheckBox", AXDescription="勿扰模式", AXValue=0, AXEnabled=True)
        self.other = dict(AXRole="AXCheckBox", AXDescription="其他模式", AXValue=0)
        self.summary = [dict(children=[self.tile])]
        self.details = [dict(children=[dict(AXIdentifier="focus-modes-header"), self.dnd, self.other])]
        self.timer = Mock()
        self.feedback = Mock()
        self.connected = Mock(return_value=True)
        self.control = focus.FocusControl(Mock(), self.feedback, self.connected)
        self.now = 10.0
        self.actions = []
        self.response = True
        self.press = Mock(side_effect=self.perform)
        self.access = Mock(return_value=True)
        self.names = Mock(return_value=(0, ["AXPress", "custom_action"]))
        self.query_edge = focus._menu_items_at_edge
        self.edge = Mock(return_value=[])
        for stub in (
            patch.object(focus, "_menu_items_at_edge", self.edge),
            patch.object(focus, "_application", side_effect={focus._CENTER: self.center,
                                                            "com.apple.MenuBarAgent": self.agent}.get),
            patch.object(focus, "_attr", side_effect=lambda n, key: n.get(key)),
            patch.object(focus, "_children", side_effect=lambda n: n.get("children", [])),
            patch.object(focus.AX, "AXIsProcessTrusted", self.access),
            patch.object(focus.AX, "AXUIElementGetPid", side_effect=lambda n, _: (0, n.get("pid", 123))),
            patch.object(focus.AX, "AXUIElementCopyActionNames", self.names),
            patch.object(focus.AX, "AXUIElementCopyActionDescription", return_value=(0, "显示详细信息")),
            patch.object(focus.AX, "AXUIElementPerformAction", self.press),
            patch.object(focus, "NSTimer", Mock(scheduledTimerWithTimeInterval_repeats_block_=
                                                 Mock(return_value=self.timer))),
            patch.object(focus.lock, "screen_locked", return_value=False),
            patch.object(focus, "time", Mock(monotonic=lambda: self.now)),
        ):
            stub.start()
            self.addCleanup(stub.stop)

    def perform(self, item, action):
        if item is self.menu and action == "AXPress":
            self.actions.append("menu")
            self.center["AXWindows"] = [] if self.center["AXWindows"] else self.summary
        elif item is self.tile and action in ("custom_action", "AXShowDetails"):
            self.actions.append("expand")
            self.center["AXWindows"] = self.details
        elif item is self.dnd and action == "AXPress":
            self.actions.append("dnd")
            if self.response:
                self.dnd["AXValue"] ^= 1
            else:
                return -25204
        else:
            self.actions.append("unexpected")
        return 0

    def finish(self):
        for _ in range(40):
            if self.control.timer is None:
                break
            self.now += 0.1
            self.control._tick(self.timer)
        self.assertIsNone(self.control.timer)
        self.assertNotIn("unexpected", self.actions)

    def test_check_is_read_only_and_does_not_toggle_the_compact_tile(self):
        for value, status in ((0, "关闭"), (1, "开启")):
            self.dnd["AXValue"] = self.tile["AXValue"] = value
            self.actions.clear()
            self.control.start(check_only=True)
            self.finish()
            self.assertEqual(self.actions, ["menu", "expand", "menu"])
            self.feedback.assert_called_with("已找到勿扰开关，当前" + status)

    def test_menubaragent_window_and_foreign_application(self):
        self.agent.clear()
        foreign = dict(self.menu, pid=456)
        children = [foreign, dict(AXRole="AXApplication", children=[self.menu])]
        self.agent["AXWindows"] = [dict(children=children)]
        self.control.start(check_only=True)
        self.finish()
        self.press.assert_not_called()
        children.append(self.menu)
        self.control.start(check_only=True)
        self.finish()
        self.assertEqual(self.actions, ["menu", "expand", "menu"])

    def test_readable_but_not_pressable(self):
        self.center["AXWindows"] = self.details
        self.names.return_value = (0, ["AXShowDetails"])
        self.control.start()
        self.finish()
        self.press.assert_not_called()
        self.assertIn("不可用", self.feedback.call_args.args[0])

    def test_shared_control_center_button_in_menu_agent(self):
        self.center["pid"] = 456
        self.menu.update(AXRole="AXButton", pid=456)
        self.agent.clear()
        self.agent["AXFocusedWindow"] = dict(AXRole="AXWindow", children=[self.menu])
        self.control.start(check_only=True)
        self.finish()
        self.assertEqual(self.actions, ["menu", "expand", "menu"])

    def test_hidden_menu_checks_ownership_identifier_and_role(self):
        self.agent.clear()
        self.edge.return_value = [dict(self.menu, pid=456), dict(self.menu, AXRole="AXWindow"),
                                  dict(self.menu, AXIdentifier="com.apple.menuextra.sound")]
        self.control.start(check_only=True)
        self.finish()
        self.press.assert_not_called()
        self.edge.return_value.append(self.menu)
        self.control.start(check_only=True)
        self.finish()
        self.assertEqual(self.actions, ["menu", "expand", "menu"])

    def test_menu_hit_test_never_clicks_a_screen_position(self):
        self.agent.clear()
        self.edge.side_effect = self.query_edge
        clock = dict(self.menu, AXIdentifier="com.apple.menuextra.clock")
        bounds = focus.A.NSMakeRect(0, 0, 1440, 900)
        with patch.object(focus.AX, "AXUIElementCreateSystemWide", return_value="system"), \
                patch.object(focus.AX, "AXUIElementCopyElementAtPosition",
                             side_effect=[(-1, None), (0, clock), (0, self.menu)]) as hit, \
                patch.object(focus.Q, "CGDisplayBounds", return_value=bounds), \
                patch.object(focus.Q, "CGMainDisplayID", return_value=2), \
                patch.object(focus.Q, "CGEventPost") as post, \
                patch.object(focus.Q, "CGEventPostToPid") as post_to_pid:
            self.control.start(check_only=True)
            self.finish()
            self.assertEqual(hit.call_count, 3)
            self.assertEqual(self.actions, ["menu", "expand", "menu"])
            post.assert_not_called()
            post_to_pid.assert_not_called()

    def test_localized_details_action(self):
        name = "Name:显示详细信息\nTarget:default\nSelector:showDetails"
        self.names.return_value = (0, ["AXPress", name])
        with patch.object(focus.AX, "AXUIElementCopyActionDescription", return_value=(-1, None)):
            self.assertEqual(focus._details_action(self.tile), name)
            self.names.return_value = (0, ["AXPress", "Name:关闭详细信息"])
            self.assertIsNone(focus._details_action(self.tile))

    def test_switch_once_and_verify_both_directions(self):
        for enabled in (False, True):
            self.dnd["AXValue"] = int(enabled)
            self.tile["AXValue"] = int(enabled)
            self.actions.clear()
            self.control.start()
            self.control.start()
            self.finish()
            self.assertEqual(self.actions, ["menu", "expand", "dnd", "menu"])
            self.feedback.assert_called_with("勿扰模式已关闭" if enabled else "勿扰模式已开启")

    def test_existing_panel_stays_open(self):
        self.center["AXWindows"] = self.details
        self.dnd["AXDescription"] = "Do Not Disturb"
        self.control.start()
        self.finish()
        self.assertEqual(self.actions, ["dnd"])

    def test_no_retry_when_press_has_no_confirmed_result(self):
        self.response = False
        self.control.start()
        self.finish()
        self.assertEqual(self.actions, ["menu", "expand", "dnd", "menu"])
        self.assertIn("未确认", self.feedback.call_args.args[0])

    def test_ambiguous_dnd_and_active_summary_are_left_alone(self):
        self.details[0]["children"].append(self.dnd.copy())
        self.control.start()
        self.finish()
        self.details[0]["children"].pop()
        self.tile["AXValue"] = 1
        self.control.start()
        self.finish()
        self.assertIn("已保留", self.feedback.call_args.args[0])
        self.assertNotIn("dnd", self.actions)

    def test_lock_during_panel_transition_stops_action(self):
        self.control.start()
        self.control._tick(self.timer)
        self.assertEqual(self.actions, ["menu", "expand"])
        with patch.object(focus.lock, "screen_locked", return_value=True):
            self.finish()
        self.assertEqual(self.actions, ["menu", "expand"])

    def test_other_focus_and_unavailable_controls_are_untouched(self):
        for mutation in ({"AXValue": None}, {"AXEnabled": False}, {"AXDescription": "other"}):
            original = self.dnd.copy()
            self.dnd.update(mutation)
            self.control.start()
            self.finish()
            self.dnd.update(original)
        self.other["AXValue"] = 1
        self.control.start()
        self.finish()
        self.assertIn("已保留", self.feedback.call_args.args[0])
        self.assertNotIn("dnd", self.actions)

    def test_no_menu_no_details_or_no_trust(self):
        self.access.return_value = False
        self.control.start()
        self.press.assert_not_called()
        self.access.return_value = True
        self.menu["AXIdentifier"] = "com.apple.menuextra.clock"
        self.control.start()
        self.finish()
        self.press.assert_not_called()
        self.center["AXWindows"] = self.summary
        self.names.return_value = (0, ["AXPress"])
        self.control.start()
        self.finish()
        self.press.assert_not_called()

    def test_disconnect_and_late_timer_cannot_toggle(self):
        self.control.start()
        self.connected.return_value = False
        self.finish()
        self.control._tick(self.timer)
        self.assertNotIn("dnd", self.actions)


if __name__ == "__main__":
    unittest.main()
