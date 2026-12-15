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

    def test_only_a_current_menu_item_can_request_a_fresh_row(self):
        sender = Mock()
        sender.tag.return_value = 0
        a = Mock(_disp_tgt=dict(self.tablet,serial=99),_disp_opts=[mode(120),mode()],
                 mi_disp=[sender,Mock()],mirror_preview=app.MIRROR.Preview())
        def choose(item=sender):
            app.DPApp.actDisplayScale_.callable(a,item)
        a.mi_disp[1].tag.return_value = 0
        choose(a.mi_disp[1])
        a._sync_display.assert_not_called()
        a._sync_display.side_effect = lambda **k:a._disp_opts.reverse()
        choose()
        a._sync_display.side_effect = lambda **k:a._disp_tgt.update(serial=100)
        choose()
        a.apply_display_index.assert_not_called()
        self.assertEqual(a._warn.call_count,2)
        a._sync_display.side_effect = None
        choose()
        a.apply_display_index.assert_called_once_with(0)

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
            with patch.object(DP, "displays", return_value=[self.tablet]), \
                    patch.object(DP.Quartz, "CGDisplayCopyDisplayMode", return_value="original"), \
                    patch.object(DP, "current", side_effect=[prev, wrong, wrong, prev if restored else wrong]), \
                    patch.object(DP, "switch", side_effect=[0, 0 if restored else 1]) as switch:
                result = DP.apply(7, "desired", 1704, 1136, 120, hidpi=True, wait=0, tries=1)
                self.assertFalse(result["ok"])
                self.assertEqual("未能确认" in result["msg"], not restored)
                switch.assert_called_with(7, "original")

    def test_unplug_mirroring_or_recycled_id_during_readback_prevents_retries(self):
        panel = dict(self.tablet, serial=1403, vendor=25001, model=4, rotation=0)
        for replacement in ([], [dict(panel, mirrored=True)], [dict(panel, rotation=90)],
                            [dict(panel, serial=1602)], [panel, dict(panel, id=12)]):
            with self.subTest(replacement=replacement):
                infos = [panel]
                def change(did, ref):
                    infos[:] = replacement
                    return 0
                with patch.object(DP, 'displays', return_value=infos), \
                        patch.object(DP.Quartz, 'CGDisplayCopyDisplayMode', return_value='old'), \
                        patch.object(DP, 'current', return_value=mode()), \
                        patch.object(DP, 'switch', side_effect=change) as switch:
                    result = DP.apply(7, 'desired', 1704, 1136, 120, wait=0, tries=2)
                    self.assertFalse(result['ok'])
                    switch.assert_called_once_with(7, 'desired')

    def test_saved_item_does_not_target_replacement_or_missing_mode(self):
        tablet = dict(self.tablet, serial=77)
        with patch.object(DP, 'displays', return_value=[tablet]), \
                patch.object(DP.Quartz, 'CGDisplayCopyDisplayMode', return_value=None), \
                patch.object(DP, 'switch') as switch:
            for expected in (tablet, dict(tablet, serial=78)):
                result = DP.apply(7, 'desired', 1704, 1136, 120, expected=expected)
                self.assertFalse(result['ok'])
            switch.assert_not_called()

    def test_saved_mode_is_scoped_to_panel_and_orientation(self):
        panel = dict(self.tablet, vendor=25001, model=4, serial=845, rotation=90)
        old = dict(vendor=25001, model=4, w=1136, h=1704)
        saved = dict(old, rotation=90, panel_key=DP.panel_key(panel))
        self.assertTrue(DP.can_restore(old, panel))
        self.assertTrue(DP.can_restore(saved, dict(panel, id=82)))
        for change in (dict(serial=123), dict(serial=0), dict(rotation=270),
                       dict(builtin=True), dict(mirror_unknown=True), dict(mirrored=True)):
            self.assertFalse(DP.can_restore(saved, dict(panel, **change)))

    def test_unverified_preference_keeps_builtin_and_ambiguity_guards(self):
        likely = dict(self.tablet, match="likely")
        self.assertIsNone(DP.summary([likely])[0])
        self.assertEqual(DP.summary([likely], allow_unverified=True)[0], likely)
        for displays in ([dict(likely, builtin=True)], [likely, dict(likely, id=8)]):
            self.assertIsNone(DP.summary(displays, allow_unverified=True)[0])


if __name__ == "__main__":
    unittest.main()
