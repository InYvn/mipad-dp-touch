#!/usr/bin/env python3
"""Main settings, preference and automatic microphone boundaries. No hardware."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest
import tempfile
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_sound as S


class SoundTests(unittest.TestCase):
    def setUp(self):
        self.host = Mock()
        self.host.snapshot.return_value = dict(togetherMS=76, splitMS=76)
        self.s = S.Sound(print)
        self.s._test = False
        loader = patch.object(S, "_native", return_value=self.host)
        self.factory = loader.start()
        self.addCleanup(loader.stop)

    def test_default_idle_no_hardware(self):
        self.s.sync(True,False,False)
        self.s.sync(True,1,False)
        self.s.sync(False,True,False)
        self.factory.assert_not_called()

    def test_signed_millisecond_input(self):
        for text in ("abc", "1.2", "", "−", "201", "-201", "1e2", "+-2"):
            self.assertIsNone(S.parse_delay(text))
        for text, milliseconds in [("−200", -200), (" +76 ", 76), ("0", 0), ("200", 200)]:
            self.assertEqual(S.parse_delay(text), milliseconds)

    def test_auto_mode_persists_when_page_closed(self):
        self.s.sync(True,True,True)
        self.s.sync(True,True,False)
        self.factory.assert_called_once()
        self.host.configure_.assert_called_with(dict(visible=False,enabled=True,auto=True,tabletRight=False))
        self.s.command("mic",2)
        self.host.command_.assert_not_called()
        self.s.command("endMic")
        self.assertEqual(self.host.command_.call_args.args[0]["key"], "endMic")
        self.s.suspend(exiting=True)
        self.host.suspend_.assert_called_once_with(True)

    def test_layout_saved_only_after_confirmation(self):
        saved = Mock()
        s = S.Sound(print, tablet_right=True, on_side=saved)
        s._test = False
        s.sync(True, False, True)
        self.host.configure_.assert_called_with(dict(visible=True, enabled=True, auto=False, tabletRight=True))
        current = dict(tabletRight=False, sideVersion=0, togetherMS=76, splitMS=76)
        s.update(current)
        self.assertFalse(s.tablet_right)
        s.adjust(93)
        self.host.snapshot.return_value = dict(current, busy="side")
        s.command("side", value=1)
        self.host.command_.assert_called_once_with(dict(key="side", mode=0, level=-22, value=1))
        s.update(dict(current, message="denied"))
        saved.assert_not_called()
        confirmed = dict(current, tabletRight=True, sideVersion=1)
        for _ in range(3):
            s.update(confirmed)
        saved.assert_called_once_with(True)
        self.assertTrue(s.tablet_right)
        self.assertEqual(s.delay, 93)
        s.update(dict(current, sideVersion=2))
        self.assertEqual(saved.call_count, 2)
        saved.assert_called_with(False)
        self.host.command_.reset_mock()
        s.previous_tool = True
        s.command("side", value=1)
        self.host.command_.assert_not_called()

    def test_selftest_never_loads_device_even_with_persisted_yes(self):
        with patch.dict(os.environ, {"DPTOUCH_SELFTEST_WINDOW":"exit"}):
            sound = S.Sound(print)
            sound.sync(True,True,True,inspect=True)
            sound.command("mic",2)
            sound.command("measure")
        self.factory.assert_not_called()

    def test_retired_commands_never_reach_native_host(self):
        for automatic in (False, True):
            self.s.sync(True, automatic, True)
            for mode in (0, 1, 2):
                self.s.command("mic", mode)
            self.s.command("measure")
        self.host.command_.assert_not_called()

    def test_only_manual_offset_changes_can_be_applied(self):
        self.s.sync(True,False,True)
        self.assertEqual(self.s.delay,76)
        self.s.adjust(90)
        self.s.sync(True,False,True)
        self.s.update(dict(result=1,suggestion=-25,togetherMS=76,splitMS=76))
        self.assertEqual(self.s.delay,90)
        self.host.command_.assert_not_called()
        self.s.command("apply")
        self.host.command_.assert_called_once_with(dict(key="apply",mode=0,level=-22,value=90))

    def test_adjust_realtime_does_not_write_to_hardware(self):
        self.s.sync(True,False,True)
        self.s.adjust(-222)
        self.assertEqual(self.s.delay,-200)
        self.s.command("pulses")
        self.host.command_.assert_called_with(dict(key="pulses",mode=3,value=-200,level=-22))
        self.s.state["busy"]="pulses"
        self.s.adjust(222)
        self.host.command_.assert_called_with(dict(key="offset",mode=0,value=200,level=-22))
        self.assertIsNone(S.saved_value(dict(splitMS=76,togetherMS=0)))
        self.assertEqual(S.saved_value(dict(splitMS=0)),0)

    def test_serialization_requires_a_true_boolean(self):
        import dptouch as d
        with tempfile.TemporaryDirectory() as tmp, patch.object(d, "CFG_DIR", tmp), \
            patch.object(d, "CFG_PATH", str(Path(tmp) / "test.json")), patch.object(d,"_migrate_legacy_paths"):
            self.assertFalse(d.DEFAULTS["dp_mic_auto"])
            self.assertFalse(d.DEFAULTS["dp_tablet_right"])
            for val in (None,False,0,1,"true",[],True):
                Path(d.CFG_PATH).write_text(json.dumps(dict(dp_mic_auto=val, dp_tablet_right=val)))
                self.assertIs(d.load_cfg()["dp_mic_auto"], val is True)
                self.assertIs(d.load_cfg()["dp_tablet_right"], val is True)
            fake = SimpleNamespace(cfg={}, _sync_sound=Mock(),win=Mock())
            d.DPApp.set_auto_mic(fake, True)
            d.DPApp._save_stereo_side(fake, True)
            self.assertTrue(d.load_cfg()["dp_tablet_right"])
            d.DPApp._save_stereo_side(fake, False)
            self.assertFalse(d.load_cfg()["dp_tablet_right"])
            self.assertTrue(d.load_cfg()["dp_mic_auto"])
            with patch.object(d,"save_cfg",return_value=False):
                d.DPApp.set_auto_mic(fake, False)
                fake.win.toast.assert_called_once()
                self.assertFalse(fake.cfg["dp_mic_auto"])

if __name__ == "__main__":
    unittest.main()
