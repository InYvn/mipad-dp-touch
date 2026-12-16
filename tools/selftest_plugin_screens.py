"""No live screens, focus changes, AX communication or window movement."""
import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_plugin_screens as S
import dptouch_sdk as SDK
import dptouch_pro_pen as PP
import dptouch_digitizer as D
import dptouch_arrangement as ARR
import Quartz as Q


MAC = dict(id=10, builtin=True, name="Mac", bounds=(0, 0, 1512, 982))
PAD = dict(id=20, builtin=False, vendor=25001, model=4, name="MI DISPLAY",
           bounds=(-1704, -154, 1704, 1136))
SCREENS = [dict(id=20, frame=(-1704, 0, 1704, 1136), visible=(-1704, 48, 1704, 1050)),
           dict(id=10, frame=(0, 0, 1512, 982), visible=(0, 70, 1512, 875))]


class ReadOnlyTests(unittest.TestCase):
    def test_bottom_left_to_upper_left_at_every_side(self):
        for x, y in ((-1704, 0), (1512, -84), (60, 982), (0, -1136)):
            screens = copy.deepcopy(SCREENS)
            screens[0].update(frame=(x, y, 1704, 1136), visible=(x+8, y+48, 1650, 1050))
            pad = dict(PAD, bounds=(x, 982-y-1136, 1704, 1136))
            result = S.resolve([MAC, pad], screens, 10)
            self.assertFalse(result["mirrored"])
            self.assertEqual(result["drawing"], 20)
            self.assertEqual(result["screens"][1]["work"], (x+8, 982-y-1098, 1650, 1050))
            self.assertEqual(result["screens"][0]["work"], (0, 37, 1512, 875))
        self.assertEqual(S.resolve([MAC, PAD], SCREENS, 10),
                         S.resolve([PAD, MAC], SCREENS[::-1], 10))

    def test_reject_changes_nonfinite_geometry_sleep_and_ambiguity(self):
        for other in (dict(PAD, vendor=1), dict(PAD, model=88), dict(PAD, id=10),
                      dict(PAD, sleeping=True), dict(PAD, builtin=True), dict(PAD, mirror_unknown=True),
                      dict(PAD, bounds=(0, 0, 1, 1)), dict(PAD, bounds=(0, 0, float("nan"), 0))):
            self.assertIsNone(S.resolve([MAC, other], SCREENS, 10))
        for frame in ((0, 0, 0, 1), None, (-1704, 0, 1e9, 1), (-1704, 0, 1704, 1200)):
            self.assertIsNone(S.resolve([MAC, PAD], [SCREENS[1], dict(SCREENS[0], visible=frame)], 10))
        self.assertIsNone(S.resolve([MAC, PAD, dict(PAD, id=21)], SCREENS, 10))
        self.assertIsNone(S.resolve([MAC, PAD], SCREENS, 20))
        self.assertIsNone(S.resolve([MAC, PAD], SCREENS[:-1], 10))

    def test_mirror_requires_single_primary_and_real_tablet(self):
        mac = dict(MAC, mirrored=True)
        pad = dict(PAD, mirrored=True, mirror_of=10, bounds=MAC["bounds"])
        layout = S.resolve([pad, mac], [SCREENS[1]], 10)
        self.assertEqual((layout["drawing"], layout["tablet"]), (10, 20))
        self.assertTrue(layout["mirrored"])
        self.assertIsNone(S.resolve([pad, MAC], [SCREENS[1]], 10))
        self.assertIsNone(S.resolve([dict(pad, mirror_of=0), mac], [SCREENS[1]], 10))
        self.assertIsNone(S.resolve([pad, mac], SCREENS, 10))

    def test_sdk_paused_or_in_transition(self):
        for state in (dict(enabled=False), dict(_quitting=True), dict(_pen_guide_window=object()),
                      dict(mirror_preview=SimpleNamespace(phase="preview"))):
            host = SimpleNamespace(**dict({"enabled": True}, **state))
            with patch("dptouch_plugin.host", return_value=host):
                self.assertIsNone(SDK.dp_layout())

    def test_pressure_from_local_event_only(self):
        event = Mock()
        event.subtype.return_value = 0
        self.assertIsNone(SDK.pen_pressure(event))
        event.deviceID.assert_not_called()
        event.subtype.return_value = Q.kCGEventMouseSubtypeTabletPoint
        event.deviceID.return_value = PP.DEVICE_ID+1
        self.assertIsNone(SDK.pen_pressure(event))
        event.pressure.assert_not_called()
        event.deviceID.return_value = PP.DEVICE_ID
        event.pressure.side_effect = [.77, float("nan"), -1, OSError()]
        self.assertEqual(SDK.pen_pressure(event), .77)
        for _ in range(3):
            self.assertIsNone(SDK.pen_pressure(event))
        event.type.return_value = Q.kCGEventTabletPointer
        event.subtype.side_effect = AssertionError("stationary tablet events do not require a mouse subtype")
        event.pressure.side_effect = [.41]
        self.assertAlmostEqual(SDK.pen_pressure(event),.41)

    def test_pen_geometry_bound_to_current_host_guide_only(self):
        layout = S.resolve([MAC,PAD],SCREENS,10)
        self.assertIs(S._pen_surface(layout,None,None),layout)
        pair = ARR.Layout(10,20,(1512,982),(1704,1136),(-1704,-154),(0,0))
        source = D.Binding(pair,90,103,97.,(),())
        plan = D.Plan(source,(334,50,1000,830),60)
        panel = SimpleNamespace(routing=True,plan=plan,session=1)
        engine = Mock()
        engine.active_digitizer.return_value = plan
        got = S._pen_surface(layout,panel,engine)
        self.assertEqual(got["pen_area"],dict(view=plan.guide,size=(1000,830),turn=270,
                                              crop=(0,0,1,1),session=1))
        engine.active_digitizer.return_value = panel.plan = plan.aim(4,(0,1))
        self.assertEqual(S._pen_surface(layout,panel,engine)["pen_area"],
                         dict(got["pen_area"],crop=(0.,.75,.25,.25)))
        engine.active_digitizer.return_value = panel.plan = plan
        self.assertNotIn("pen_area",layout)
        for missing in (None,dict(layout,tablet=30),dict(layout,mirrored=True),
                        dict(layout,screens=[SCREENS[1],SCREENS[0]],mirrored=True)):
            self.assertIsNone(S._pen_surface(missing,panel,engine))
        for change in (dict(frame=(0,0,1704,1136)),dict(rotation=90)):
            changed = copy.deepcopy(layout)
            changed["screens"][1].update(change)
            self.assertIsNone(S._pen_surface(changed,panel,engine))
        panel.picker = object()
        self.assertIsNone(S._pen_surface(layout,panel,engine))
        panel.picker = None
        engine.active_digitizer.return_value = D.Plan(source,plan.region,plan.percent)
        self.assertIsNone(S._pen_surface(layout,panel,engine))

    def test_tablet_primary_preserves_real_screen_roles_for_plugins(self):
        pad = dict(PAD,main=True,rotation=0,bounds=(0,0,1704,1136))
        monitor = dict(MAC,main=False,rotation=0,bounds=(1704,-20,1512,982))
        screens = [dict(id=20,frame=(0,0,1704,1136),visible=(0,50,1704,1020)),
                   dict(id=10,frame=(1704,174,1512,982),visible=(1704,174,1512,982))]
        layout = S.resolve([pad,monitor],screens,20)
        src = D.bind([pad,monitor],{},103,97.)
        plan = D.initial(src)
        panel = SimpleNamespace(routing=True,plan=plan,session=2)
        engine = Mock()
        engine.active_digitizer.return_value = plan
        got = S._pen_surface(layout,panel,engine)
        self.assertEqual(got["primary"],20)
        self.assertEqual(got["pen_area"]["size"],(1512,982))
        self.assertIsNone(S._pen_surface(dict(layout,primary=10),panel,engine))


if __name__ == "__main__":
    unittest.main()
