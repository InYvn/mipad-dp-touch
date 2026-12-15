#!/usr/bin/env python3
"""Session interaction tests with no real services, writes, event delivery or UI."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch as APP


class PanelSession:
    _tick_position = APP.DPApp._tick_position
    _end_panel_session = APP.DPApp._end_panel_session
    _tick_panel_audio = APP.DPApp._tick_panel_audio

    def __init__(self):
        self.enabled = True
        self._quitting = False
        self.cfg = dict(edid_correct=True, dp_audio_follow=True)
        self._pen_guide_window = None
        self.icon_check = APP.IconCheck()
        self.edid, self.function_keys, self.dp_audio = Mock(), Mock(), Mock()
        self.brightness_probe = Mock(child=None)
        self.native_touch_active = Mock(return_value=True)
        self.mirror_preview = APP.MIRROR.Preview()


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = PanelSession()
        self.preview = self.session.mirror_preview
        self.preview.phase = 'kept'
        self.preview.proc = self.child = Mock()
        self.preview.before = self.pair = APP.MIRROR.Pair(22, 45, False)
        self.preview.channel = self.pipe = Mock()
        self.child.poll.return_value = None

    def test_queued_action_cannot_cross_check_or_reconnect(self):
        app = self.session
        app.engine = Mock(started_at=100)
        app._keyboard_connected = Mock(return_value=True)
        pending = []
        with patch("Foundation.NSOperationQueue") as queues:
            queues.mainQueue.return_value.addOperationWithBlock_.side_effect = pending.append
            APP.DPApp._queue_function_key(app, 6)
            app.icon_check.start()
            APP.DPApp._queue_function_key(app, 3)
            pending.pop()()
            app.icon_check.stop()
            pending.pop()()
            APP.DPApp._queue_function_key(app, 6)
            app.engine.started_at = 200
            pending.pop()()
            app.function_keys.perform.assert_not_called()
            APP.DPApp._queue_function_key(app, 2)
            pending.pop()()
            app.function_keys.perform.assert_called_once_with(2)

    def test_active_or_stopping_layout_defers_position_until_readback(self):
        app = self.session
        app._tick_position()
        app.edid.set_desired.assert_called_once_with(True, True, True)
        app.edid.tick.assert_not_called()
        app.enabled = False
        app.icon_check.start()
        app._end_panel_session()
        self.assertEqual(app.icon_check.snapshot(), (None, 0, False))
        self.pipe.close.assert_called_once()
        self.child.wait.assert_not_called()
        app.brightness_probe.cancel.assert_called_once()
        app.function_keys.sync.assert_called_once_with(False)
        app.dp_audio.stop.assert_called_once()
        app._tick_position()
        app.edid.set_desired.assert_called_with(False, True, True)
        app.edid.tick.assert_not_called()
        self.child.poll.return_value = 0
        with patch.object(APP.MIRROR, 'current', return_value=self.pair):
            self.preview.tick()
        app._tick_position()
        app.edid.tick.assert_called_once()
        self.assertFalse(self.preview.busy)

    def test_read_only_ddc_and_position_never_overlap(self):
        app = self.session
        app.mirror_preview = APP.MIRROR.Preview()
        app.brightness_probe.child = Mock()
        app._tick_position()
        app.edid.tick.assert_not_called()
        app.brightness_probe.child = None
        app._tick_position()
        app.edid.tick.assert_called_once()

    def test_exit_releases_other_features_even_if_ui_failed(self):
        app = self.session
        app.function_keys.sync.side_effect = ValueError("window disappeared")
        app._pen_guide_window = Mock()
        self.child.wait.side_effect = subprocess.TimeoutExpired("preview", 1.)
        with patch.object(APP, "log") as log:
            app._end_panel_session(exiting=True)
        self.child.wait.assert_called_once_with(timeout=1.)
        self.pipe.close.assert_called_once()
        self.assertIsNone(app._pen_guide_window)
        app.dp_audio.stop.assert_called_once()
        log.assert_called_once()

    def test_screen_change_discards_guide_dimming_old_readings_and_mode_cache(self):
        app = self.session
        app._pen_guide_window = Mock()
        app._tgt_tick = app._disp_tick = 5
        APP.DPApp.applicationDidChangeScreenParameters_.callable(app, None)
        app.function_keys.sync.assert_called_once_with(False)
        app.brightness_probe.cancel.assert_called_once()
        self.assertIsNone(app._pen_guide_window)
        self.assertEqual((app._tgt_tick, app._disp_tick), (0, 0))
        # A resolution change alone does not end a connection.
        self.pipe.close.assert_not_called()
        app.dp_audio.stop.assert_not_called()

    def test_audio_reuses_input_enumeration_including_passive_mirror(self):
        app = self.session
        tablet = dict(vendor=25001, model=4, builtin=False, passive=True)
        with patch.object(APP.DP, "input_displays", side_effect=AssertionError):
            app._tick_panel_audio([tablet])
            app.dp_audio.observe_display.assert_called_once_with(True, True, 'auto')
            for topology in ([], [tablet, tablet], [dict(tablet, builtin=True)]):
                app._tick_panel_audio(topology)
                app.dp_audio.observe_display.assert_called_with(True, False, 'auto')
            app._quitting = True
            app._tick_panel_audio([tablet])
            app.dp_audio.observe_display.assert_called_with(False, False, 'auto')


if __name__ == "__main__":
    unittest.main()
