#!/usr/bin/env python3
"""Audio route tests. No CoreAudio device is opened or changed."""
import ctypes as C
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_audio as A


SPEAKER = A.Output(11, '1' * 64, 'Speakers', b'bltn')
MI = A.Output(12, '2' * 64, 'MI DISPLAY', b'dprt')
HEADSET = A.Output(13, '3' * 64, 'Headset', b'blue')
TV = A.Output(14, '4' * 64, 'Monitor', b'hdmi')


class FakeAudio:
    def __init__(self):
        self.live = SPEAKER.key
        self.available = (SPEAKER, MI, HEADSET)
        self.writes = []
        self.delayed = False
        self.fail = False

    def outputs(self):
        return self.available

    def current(self):
        return self.live

    def request(self, item, expected):
        self.writes.append((item.number, expected))
        if self.live != expected or self.fail:
            return False
        if not self.delayed:
            self.live = item.key
        return True


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.audio = FakeAudio()
        self.follow = A.AudioFollow(self.audio)

    def attach(self, count=3, preferred=A.AUTO):
        for _ in range(count):
            self.follow.tick(True, True, preferred)

    def test_default_off_and_no_display_do_not_read_or_write(self):
        with patch.object(A, 'CoreAudio') as factory:
            follow = A.AudioFollow()
            for args in ((False, False), (True, False), (False, True)):
                follow.tick(*args)
                follow.stop()
            factory.assert_not_called()

    def test_only_display_outputs_and_exact_identifiers(self):
        self.audio.available += (TV,)
        self.assertEqual(self.follow.inspect(), (MI, TV))
        self.assertEqual(A.choose((replace(MI, name=" mi   display "), TV), A.AUTO).key, MI.key)
        for item in (replace(MI, name='MI DISPLAY 2'), replace(MI, transport=b'usb '),
                     TV, replace(MI, name=''), HEADSET):
            self.assertIsNone(A.choose((item,), A.AUTO))
        self.assertIsNone(A.choose((MI, replace(TV, name=MI.name)), A.AUTO))
        self.assertIsNone(A.choose((MI, replace(TV, key=MI.key)), MI.key))
        self.assertIsNone(A.choose((SPEAKER, MI), SPEAKER.key))
        self.assertFalse(self.audio.writes)

    def test_offline_or_corrupt_binding_never_degrades_to_auto(self):
        for invalid in (None, True, '', 'not a uid', [], {}, 0, TV.key):
            with self.subTest(value=invalid):
                self.follow.stop()
                self.attach(5, invalid)
                self.assertFalse(self.audio.writes)

    def test_switch_once_after_confirmation_and_restore_once(self):
        self.attach(1)
        self.assertFalse(self.audio.writes)
        self.attach(1)
        self.assertEqual(self.follow.phase, 'pending')
        self.attach(12)
        self.assertEqual(self.follow.phase, 'owned')
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key)])
        self.follow.tick(True, False)
        self.follow.stop()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key), (11, MI.key)])
        self.assertEqual(self.audio.live, SPEAKER.key)
        self.attach()
        self.assertEqual(self.audio.live, MI.key)

    def test_wait_until_audio_exists_and_is_stable(self):
        self.audio.available = (SPEAKER,)
        self.attach(3)
        self.audio.available += (MI,)
        self.attach(1)
        self.audio.available = (SPEAKER,)
        self.attach(1)
        self.audio.available += (MI,)
        self.attach(1)
        self.assertFalse(self.audio.writes)
        self.attach()
        self.assertEqual(self.audio.live, MI.key)

    def test_manual_output_wins_during_delay_and_after_switch(self):
        for count in (1, 2, 3):
            audio = FakeAudio()
            follow = A.AudioFollow(audio)
            for _ in range(count):
                follow.tick(True, True)
            audio.live = HEADSET.key
            before = list(audio.writes)
            for _ in range(8):
                follow.tick(True, True)
            follow.tick(True, False)
            follow.stop()
            self.assertEqual(audio.live, HEADSET.key)
            self.assertEqual(audio.writes, before)

    def test_display_transition_cannot_override_manual_headphones(self):
        observe = self.follow.observe_display
        for _ in range(3):
            observe(True, True)
        self.audio.live = HEADSET.key
        for connected in (True, False, True, False, True, True, True):
            observe(True, connected)
        self.assertEqual(self.audio.live, HEADSET.key)
        self.assertEqual(len(self.audio.writes), 1)
        self.assertEqual(self.follow.phase, 'done')
        observe(True, False)
        observe(True, False)
        self.assertIsNone(self.follow.session)

    def test_one_missing_frame_neither_switches_nor_restores(self):
        observe = self.follow.observe_display
        for connected in (True, False, True):
            observe(True, connected)
        self.assertFalse(self.audio.writes)
        for connected in (True, True, False, True, False):
            observe(True, connected)
        self.assertEqual(len(self.audio.writes), 1)
        self.assertEqual(self.audio.live, MI.key)
        observe(True, False)
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_explicit_stop_skips_display_grace(self):
        self.attach()
        self.follow.observe_display(False, False)
        self.assertEqual(self.audio.live, SPEAKER.key)
        self.assertIsNone(self.follow.session)

    def test_an_already_selected_tablet_is_not_owned(self):
        self.audio.live = MI.key
        self.attach()
        self.follow.stop()
        self.assertEqual(self.audio.writes, [])

    def test_pending_and_deferred_readback(self):
        self.audio.delayed = True
        self.attach()
        self.assertEqual(self.follow.phase, 'pending')
        self.audio.live = MI.key
        self.attach(1)
        self.assertEqual(self.follow.phase, 'owned')
        self.audio.delayed = False
        self.follow.tick(False, True)
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_readback_timeout_or_refused_write_is_not_retried(self):
        for failure in ('fail', 'delayed'):
            with self.subTest(failure=failure):
                self.setUp()
                setattr(self.audio, failure, True)
                self.attach(12)
                self.assertEqual(self.follow.phase, 'done')
                self.follow.stop()
                self.assertEqual(len(self.audio.writes), 1)

    def test_restore_uses_persistent_uid_not_recycled_audio_id(self):
        self.attach()
        self.audio.available = (MI, replace(HEADSET, number=11), replace(SPEAKER, number=15))
        self.follow.stop()
        self.assertEqual(self.audio.writes[-1], (15, MI.key))

    def test_no_restore_if_origin_missing_or_os_has_already_rerouted(self):
        self.attach()
        self.audio.available = (MI, HEADSET)
        self.follow.stop()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key)])
        self.setUp()
        self.attach()
        self.audio.live = HEADSET.key
        self.follow.stop()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key)])

    def test_explicit_display_and_rebind(self):
        self.audio.available += (TV,)
        self.attach(preferred=TV.key)
        self.assertEqual(self.audio.live, TV.key)
        self.attach(preferred=MI.key)
        self.assertEqual(self.audio.writes, [(14, SPEAKER.key), (12, TV.key)])
        self.follow.stop()
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_rebinding_during_delayed_route_avoids_bouncing_to_speakers(self):
        self.audio.available += (TV,)
        self.audio.delayed = True
        self.attach(2, TV.key)
        self.attach(1, MI.key)
        self.assertEqual(self.audio.writes, [(14, SPEAKER.key)])
        self.audio.live = TV.key
        self.attach(3, MI.key)
        self.assertEqual(self.audio.writes, [(14, SPEAKER.key), (12, TV.key)])
        self.audio.live = MI.key
        self.attach(1, MI.key)
        self.audio.delayed = False
        self.follow.stop()
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_rebind_cancellation_keeps_manual_device_or_restores_original(self):
        for manual in (False, True):
            with self.subTest(manual=manual):
                self.setUp()
                self.audio.available += (TV,)
                self.attach(preferred=TV.key)
                self.attach(1, MI.key)
                if manual:
                    self.audio.live = HEADSET.key
                    self.attach(1, MI.key)
                self.follow.stop()
                self.assertEqual(self.audio.live, HEADSET.key if manual else SPEAKER.key)
                self.assertEqual(len(self.audio.writes), 1 if manual else 2)

    def test_wait_for_two_consecutive_readable_outputs(self):
        self.attach(1)
        self.audio.live = ''
        self.attach(1)
        self.audio.live = SPEAKER.key
        self.attach(1)
        self.assertFalse(self.audio.writes)
        self.attach(1)
        self.assertEqual(self.audio.live, MI.key)

    def test_same_destination_with_new_binding_never_rewrites_output(self):
        self.attach()
        self.attach(preferred=MI.key)
        self.attach()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key)])
        self.follow.stop()
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_manual_intervention_while_rebinding_pending_output(self):
        self.audio.available += (TV,)
        self.audio.delayed = True
        self.attach(2)
        self.audio.live = HEADSET.key
        self.attach(5, TV.key)
        self.follow.stop()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key)])
        self.assertEqual(self.audio.live, HEADSET.key)

    def test_failed_rebind_hands_back_older_owned_output(self):
        self.audio.available += (TV,)
        self.attach()
        self.audio.fail = True
        self.attach(3, TV.key)
        self.audio.fail = False
        self.follow.stop()
        self.assertEqual(self.audio.writes, [(12, SPEAKER.key), (14, MI.key), (11, MI.key)])
        self.assertEqual(self.audio.live, SPEAKER.key)

    def test_disappearing_audio_service_does_not_escape_tick(self):
        self.attach()
        with patch.object(self.audio, 'current', side_effect=OSError):
            self.attach()
            self.assertNotIn('已切换', self.follow.message)
        self.follow.stop()
        self.assertEqual(self.audio.live, SPEAKER.key)


class HalBoundary(unittest.TestCase):
    def setUp(self):
        self.hal = A.CoreAudio.__new__(A.CoreAudio)
        self.hal._scalar = Mock(return_value=1)
        self.hal._key = Mock(return_value=MI.key)
        self.hal.current = Mock(return_value=SPEAKER.key)
        self.hal._set = Mock(return_value=0)
        def writable(obj, addr, out):
            out._obj.value = 1
            return 0
        self.hal._writable = writable

    def test_only_default_playback_selector_written(self):
        self.assertTrue(self.hal.request(MI, SPEAKER.key))
        system, address, _, _, length, value = self.hal._set.call_args.args
        self.assertEqual(system, A.SYSTEM)
        self.assertEqual(list(address), list(A._address(b'dOut')))
        self.assertEqual(length, C.sizeof(C.c_uint32))
        self.assertEqual(value._obj.value, MI.number)

    def test_changed_route_dead_endpoint_and_recycled_device_abort(self):
        for prop, value in [('current', HEADSET.key), ('_scalar', 0), ('_key', TV.key), ('_writable', 1)]:
            with patch.object(self.hal, prop, return_value=value):
                self.assertFalse(self.hal.request(MI, SPEAKER.key))
        self.hal._set.assert_not_called()

    def test_cf_ownership_on_bad_string(self):
        self.hal._release = Mock()
        self.hal._string = Mock(return_value=False)
        self.assertEqual(self.hal._text(4, b'lnam'), '')
        self.hal._release.assert_called_once_with(1)

    def test_short_and_excessive_device_lists(self):
        for byte_count in (0, 3, 4100):
            def size(obj, addr, n, data, result):
                result._obj.value = byte_count
                return 0
            self.hal._size = size
            self.hal._get = Mock()
            self.assertFalse(self.hal.outputs())
            self.hal._get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
