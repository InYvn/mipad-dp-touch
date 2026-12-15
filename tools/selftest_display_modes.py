"""Only mock displays and switches. Never ask the OS to configure a display."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch as app
import dptouch_display as DP


def mode(hz=60, hidpi=True):
    scale = 2 if hidpi else 1
    return dict(w=1704, h=1136, pw=1704*scale, ph=1136*scale,
                hz=hz, hidpi=hidpi, ref=(hz, hidpi))


class DisplayModes(unittest.TestCase):
    tablet = dict(id=7, match="known", name="MI DISPLAY", builtin=False)

    def test_list_and_restore_keep_distinct_refresh_rates(self):
        with patch.object(DP, "modes", return_value=[
                mode(), mode(120), mode(60, False), mode(59.9), mode(120)]):
            self.assertEqual([m["hz"] for m in DP.options(7)], [120, 60, 59.9])
            self.assertEqual(DP.find_mode(7, 1704, 1136, 59.9, True), mode(59.9))
            self.assertEqual(DP.find_mode(7, 1704, 1136, 60, False), mode(60, False))

    def test_noop_only_for_exact_mode(self):
        for current, expected in [(mode(), 1), (mode(120, False), 1), (mode(120), 0)]:
            a = Mock(_disp_tgt=self.tablet, _disp_opts=[mode(120)], cfg={"display_allow_unknown": False},
                     mirror_preview=app.MIRROR.Preview())
            with patch.object(DP, "current", return_value=current), patch.object(app, "log"), \
                    patch.object(DP, "apply", return_value={"ok": True, "msg": "", "prev": current}) as apply:
                self.assertTrue(app.DPApp.apply_display_index(a, 0))
                self.assertEqual(apply.call_count, expected)
                if expected:
                    self.assertTrue(apply.call_args.kwargs["hidpi"])

    def test_every_temporary_layout_phase_blocks_permanent_changes(self):
        preview = app.MIRROR.Preview()
        original = dict(self.tablet, vendor=25001, model=4)
        a = Mock(_disp_tgt=original, _disp_opts=[mode(120)], mirror_preview=preview,
                 cfg={"display_allow_unknown": False, "display_saved": dict(original, **mode())})
        with patch.object(DP, "current") as current, patch.object(DP, "apply") as apply, \
                patch.object(DP, "find_mode") as find:
            for phase in ('starting', 'preview', 'confirming', 'kept', 'stopping'):
                preview.phase = phase
                self.assertFalse(app.DPApp.apply_display_index(a, 0))
                app.DPApp.actDisplayRestore_.callable(a, None)  # exercise the selector with stand-ins
            current.assert_not_called()
            apply.assert_not_called()
            find.assert_not_called()

    def test_verify_scale_and_rollback(self):
        for restored in (True, False):
            prev, wrong = mode(), mode(120, False)
            with patch.object(DP, "by_id", return_value=self.tablet), \
                    patch.object(DP.Quartz, "CGDisplayCopyDisplayMode", return_value="original"), \
                    patch.object(DP, "current", side_effect=[prev, wrong, wrong, prev if restored else wrong]), \
                    patch.object(DP, "switch", side_effect=[0, 0 if restored else 1]) as switch:
                result = DP.apply(7, "desired", 1704, 1136, 120, hidpi=True, wait=0, tries=1)
                self.assertFalse(result["ok"])
                self.assertEqual("未能确认" in result["msg"], not restored)
                switch.assert_called_with(7, "original")

    def test_unverified_preference_keeps_builtin_and_ambiguity_guards(self):
        likely = dict(self.tablet, match="likely")
        self.assertIsNone(DP.summary([likely])[0])
        self.assertEqual(DP.summary([likely], allow_unverified=True)[0], likely)
        for displays in ([dict(likely, builtin=True)], [likely, dict(likely, id=8)]):
            self.assertIsNone(DP.summary(displays, allow_unverified=True)[0])


if __name__ == "__main__":
    unittest.main()
