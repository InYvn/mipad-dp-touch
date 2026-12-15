"""Exercise function-row actions without changing the host or posting events."""
import ctypes as C
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import dptouch_function_keys as keys

MAC = dict(id=1, builtin=True)
TABLET = dict(id=2, builtin=False, vendor=25001, model=4)


class Brightness(unittest.TestCase):
    def setUp(self):
        self.actions = keys.FunctionKeys(Mock())
        self.screen = Mock()
        self.screen.deviceDescription.return_value = {"NSScreenNumber": 2}
        self.panel = Mock()
        self.panel.screen.return_value = self.screen
        self.panel.frame.return_value = self.screen.frame()
        self.infos = [MAC, TABLET]
        self.appkit = Mock()
        self.appkit.NSStatusWindowLevel = 25
        self.appkit.NSScreen.screens.return_value = [self.screen]
        self.quartz = Mock()
        self.quartz.CGDisplayIsInMirrorSet.return_value = False
        self.quartz.CGDisplayIsAsleep.return_value = False
        for stub in (patch.object(keys, "A", self.appkit), patch.object(keys, "Q", self.quartz),
                     patch.object(keys.displays, "displays", return_value=self.infos),
                     patch.object(keys, "_panel", return_value=self.panel)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_builtin_priority_and_restoration(self):
        with patch.object(keys, "_native_step", side_effect=[50, None, 45]) as adjust:
            self.assertIn('Mac 亮度 50%', self.actions._brightness(-1))
            self.panel.orderFrontRegardless.assert_not_called()
            self.assertIn('画面 95%', self.actions._brightness(-1))
            self.panel.orderFrontRegardless.assert_called_once()
            self.assertIn('Mac 亮度 45%', self.actions._brightness(1))
            self.assertEqual(adjust.call_args_list, [call(1, -1), call(1, -1), call(1, 1)])
            self.panel.orderOut_.assert_called_once_with(None)
            self.assertEqual(self.actions.level, 100)

    def test_native_device_bounds_and_errors(self):
        lib = Mock()
        def read(did, level):
            C.cast(level, C.POINTER(C.c_float))[0] = self.current
            return 0
        lib.DisplayServicesGetBrightness.side_effect = read
        write = lib.DisplayServicesSetBrightness
        write.return_value = 0
        with patch.object(C, 'CDLL', return_value=lib):
            self.current = 0.5
            self.assertEqual(keys._native_step(1, -1), 44)
            write.assert_called_once_with(1, 0.4375)
            self.current = 1
            self.assertEqual(keys._native_step(1, 1), 100)
            self.current = float('nan')
            self.assertIsNone(keys._native_step(1, -1))
            self.current = 0.5
            self.quartz.CGDisplayIsAsleep.return_value = True
            self.assertIsNone(keys._native_step(1, 1))
            self.assertEqual(write.call_count, 1)
            self.quartz.CGDisplayIsAsleep.return_value = False
            write.return_value = 1000
            self.assertIsNone(keys._native_step(1, 1))

    def test_only_a_unique_verified_non_mirrored_tablet(self):
        for infos in ([], [MAC], [dict(id=3, builtin=False, name="MI DISPLAY")],
                      [TABLET, dict(TABLET, id=4)], [dict(TABLET, id=4)]):
            self.assertIsNone(keys._tablet_screen(infos))
        self.quartz.CGDisplayIsInMirrorSet.return_value = True
        self.assertIsNone(keys._tablet_screen([TABLET]))

    def test_software_brightness_bounds_and_teardown(self):
        self.infos[:] = [TABLET]
        for _ in range(21):
            self.actions._brightness(-1)
        self.assertEqual(self.actions.level, 25)
        self.panel.setAlphaValue_.assert_called_with(0.75)
        self.actions.sync(True)
        self.panel.orderOut_.assert_not_called()
        for _ in range(21):
            self.actions._brightness(1)
        self.assertEqual(self.actions.level, 100)
        self.assertIsNone(self.actions.shade)
        self.actions._brightness(-1)
        self.actions.sync(False)
        self.assertIsNone(self.actions.shade)
        self.actions._brightness(-1)
        self.infos.clear()
        self.actions.sync(True)
        self.assertIsNone(self.actions.shade)
        self.assertEqual(self.panel.orderOut_.call_count, 3)

    def test_manual_shade_independent_of_keyboard_and_builtin_keys(self):
        keys_ui = self.actions
        self.assertEqual(keys_ui.panel_display_id(), 2)
        with patch.object(keys, "_native_step", return_value=42) as step:
            self.assertTrue(keys_ui.set_panel_level(41, 2))
            step.assert_not_called()
            self.assertAlmostEqual(self.panel.setAlphaValue_.call_args.args[0], 0.59)
            self.assertEqual(keys_ui._brightness(1), "Mac 亮度 42%")
            step.assert_called_once_with(1, 1)
            self.assertEqual(keys_ui.level, 41)
            keys_ui.sync(False, panel_enabled=True)
            self.panel.orderOut_.assert_not_called()
            keys_ui.sync(False)
            self.assertEqual(keys_ui.level, 100)
            self.assertFalse(keys_ui.manual_shade)
        self.assertTrue(keys_ui.set_panel_level(25, 2))
        self.infos.clear()
        self.assertTrue(keys_ui.set_panel_level(100, None))
        self.assertIsNone(keys_ui.shade)

    def test_manual_shade_rechecks_target_and_bounds(self):
        for value in (-1, 24, 101, 88.5, '40', None):
            self.assertFalse(self.actions.set_panel_level(value, 2))
        self.assertFalse(self.actions.set_panel_level(40, 4))
        self.assertFalse(self.actions.set_panel_level(40, None))
        self.panel.orderFrontRegardless.assert_not_called()
        self.assertTrue(self.actions.set_panel_level(32, 2))
        self.quartz.CGDisplayIsInMirrorSet.return_value = True
        self.assertIsNone(self.actions.panel_display_id())
        self.assertFalse(self.actions.set_panel_level(50, 2))
        self.assertEqual(self.actions.level, 100)
        self.quartz.CGDisplayIsInMirrorSet.return_value = False
        self.quartz.CGDisplayIsAsleep.return_value = True
        self.assertIsNone(self.actions.panel_display_id())
        self.assertFalse(self.actions.set_panel_level(50, 2))
        self.panel.orderFrontRegardless.assert_called_once()


class Actions(unittest.TestCase):
    def test_coreaudio_default_input_mute_only(self):
        lib = Mock()
        current = {1: 7, 7: 0}
        def read(dev, address, _, __, size, ptr):
            expected = (b'dIn ', b'glob') if dev == 1 else (b'mute', b'inpt')
            self.assertEqual(list(address), list(keys._audio_address(*expected)))
            C.cast(ptr, C.POINTER(C.c_uint32))[0] = current[dev]
            return 0
        def writable(dev, address, ptr):
            C.cast(ptr, C.POINTER(C.c_uint8))[0] = int(self.writable)
            return 0
        def write(dev, address, _, __, size, ptr):
            self.assertEqual(dev, 7)
            self.assertEqual(list(address), list(keys._audio_address(b'mute', b'inpt')))
            current[dev] = C.cast(ptr, C.POINTER(C.c_uint32))[0]
            return 0
        lib.AudioObjectGetPropertyData.side_effect = read
        lib.AudioObjectIsPropertySettable.side_effect = writable
        lib.AudioObjectSetPropertyData.side_effect = write
        with patch.object(C, 'CDLL', return_value=lib):
            self.writable = False
            self.assertIn("不支持", keys._toggle_mic())
            lib.AudioObjectSetPropertyData.assert_not_called()
            self.writable = True
            self.assertIn("已静音", keys._toggle_mic())
            self.assertEqual(current[7], 1)
            self.assertIn("已取消静音", keys._toggle_mic())
            self.assertEqual(current[7], 0)

    def test_dispatch_and_locked_session(self):
        actions = keys.FunctionKeys(Mock())
        actions._feedback = Mock()
        actions._brightness = Mock(return_value="brightness")
        with patch.object(keys, "A") as appkit, patch.object(keys, "_toggle_mic") as mic, \
                patch.object(actions.focus, "start") as focus, \
                patch.object(keys.lock, "screen_locked", return_value=True) as locked:
            launch = appkit.NSWorkspace.sharedWorkspace().openURL_
            for number in range(1, 7):
                actions.perform(number)
            launch.assert_not_called()
            focus.assert_not_called()
            mic.assert_not_called()
            actions._brightness.assert_not_called()
            locked.return_value = False
            for number in range(1, 13):
                actions.perform(number)
            self.assertEqual(actions._brightness.call_args_list, [call(-1), call(1)])
            mic.assert_called_once_with()
            focus.assert_called_once_with()
            self.assertEqual([c.args[0].lastPathComponent() for c in launch.call_args_list],
                             ["Screenshot.app", "Siri.app"])
            actions.log.assert_not_called()


if __name__ == "__main__":
    unittest.main()
