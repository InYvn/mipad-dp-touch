#!/usr/bin/env python3
"""DDC query UI logic, synthetic helper only. Does not contact a display."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_brightness as BL

GOOD = dict(cmd='brightness', display=721, status='ok', value=67, maximum=100)


class Tests(unittest.TestCase):
    def setUp(self):
        helper = patch.object(BL, 'find_helper', return_value='/sim/vedid')
        process = patch.object(BL.subprocess, 'Popen')
        self.helper, self.launch = helper.start(), process.start()
        self.addCleanup(helper.stop)
        self.addCleanup(process.stop)
        self.child = Mock(stdout=io.BytesIO(json.dumps(GOOD).encode()))
        self.child.poll.return_value = None
        self.launch.return_value = self.child
        self.probe = BL.BrightnessProbe()
        self.addCleanup(self.probe.cancel)

    def test_explicit_single_probe(self):
        self.probe.tick(721)
        self.launch.assert_not_called()
        self.probe.start(721, 721)
        self.probe.start(721, 721)
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(self.launch.call_args.args[0], ['/sim/vedid', 'brightness', '--display', '721'])
        self.assertIn('正在读取', self.probe.message)
        self.child.poll.return_value = 0
        self.probe.tick(721)
        self.assertIn('67 / 100', self.probe.message)
        self.assertIsNone(self.probe.child)
        self.assertTrue(self.child.stdout.closed)
        self.probe.tick(None)
        self.assertFalse(self.probe.message)
        self.child.kill.assert_not_called()

    def test_unavailable_target(self):
        for expected, did in [(None, None), (0, 0), (721, 722), (-1, -1),
                              (2**32, 2**32), ('1', '1'), (True, True)]:
            self.probe.start(expected, did)
        self.launch.assert_not_called()

    def test_disconnect_during_probe(self):
        self.probe.start(721, 721)
        self.probe.tick(722)
        self.child.kill.assert_called_once()
        self.assertFalse(self.probe.message)
        self.assertIsNone(self.probe.target)

    def test_expired(self):
        self.probe.start(721, 721)
        with patch.object(BL.time, 'monotonic', return_value=self.probe.deadline):
            self.probe.tick(721)
        self.child.kill.assert_called_once()
        self.assertTrue(self.child.stdout.closed)
        self.assertIn('超时', self.probe.message)

    def test_unavailable_native_helper(self):
        self.helper.return_value = None
        self.probe.start(721, 721)
        self.launch.assert_not_called()
        self.assertIn('缺少', self.probe.message)
        self.helper.return_value = '/sim/vedid'
        self.launch.side_effect = OSError
        self.probe.start(721, 721)
        self.assertIn('无法启动', self.probe.message)

    def test_failed_helper(self):
        self.probe.start(721, 721)
        self.child.poll.return_value = 1
        self.probe.tick(721)
        self.assertEqual(BL._UNREADABLE, self.probe.message)

    def test_invalid_reply(self):
        for data in (b'', b'[]', b'\x80', b'{', b'null', b'721', b'NaN'):
            self.assertEqual(BL.describe(data, 721), BL._UNREADABLE)
        for k, v in [('display', 720), ('display', '721'), ('cmd', 'guard'), ('status', []),
                     ('maximum', 0), ('maximum', 65536), ('maximum', 66), ('maximum', '100'),
                     ('value', -1), ('value', True), ('value', 1.0), ('value', None)]:
            self.assertEqual(BL.describe(json.dumps(dict(GOOD, **{k: v})), 721), BL._UNREADABLE)

    def test_valid_limits(self):
        for v in (0, 65535):
            data = json.dumps(dict(GOOD, maximum=65535, value=v))
            self.assertIn('%d / 65535' % v, BL.describe(data, 721))

    def test_protocol_outcomes_are_distinct(self):
        for status, text in BL._STATUS.items():
            self.assertEqual(BL.describe(json.dumps(dict(GOOD, status=status)), 721), text)
        self.assertNotEqual(BL._STATUS['unsupported'], BL._STATUS['no_reply'])


if __name__ == '__main__':
    unittest.main()
