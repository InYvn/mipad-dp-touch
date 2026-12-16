#!/usr/bin/env python3
"""No real display writes. Test simulated CoreGraphics, a worker and the parent."""
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import dptouch_mirror as M

BASE = M.Pair(11, 22, False)
MIRRORED = BASE.opposite()


def quartz(pair=BASE):
    q = Mock(kCGNullDirectDisplay=0, kCGConfigureForAppOnly=0)
    q.CGGetOnlineDisplayList.return_value = (0, [22, 11], 2)
    q.CGDisplayIsAsleep.return_value = False
    q.CGDisplayIsMain.side_effect = lambda did: did == 11
    q.CGDisplayIsBuiltin.side_effect = lambda did: did == 11
    q.CGDisplayIsActive.side_effect = lambda did: did == 11 or not pair.mirrored
    q.CGDisplayVendorNumber.side_effect = lambda did: 25001 if did == 22 else 123
    q.CGDisplayModelNumber.return_value = 4
    q.CGDisplayIsInMirrorSet.return_value = pair.mirrored
    q.CGDisplayMirrorsDisplay.side_effect = lambda did: 11 if did == 22 and pair.mirrored else 0
    q.CGBeginDisplayConfiguration.return_value = (0, 'txn')
    q.CGConfigureDisplayMirrorOfDisplay.return_value = 0
    q.CGCompleteDisplayConfiguration.return_value = 0
    return q


class MirrorDevices(unittest.TestCase):
    def test_verified_secondary_may_be_an_inactive_hardware_mirror(self):
        for pair in (BASE, MIRRORED):
            with patch.object(M, 'Q', quartz(pair)) as q:
                self.assertEqual(M.current(), pair)
                q.CGBeginDisplayConfiguration.assert_not_called()

    def test_unknown_multiple_sleeping_or_inconsistent_displays_block(self):
        for field, value in [
            ('CGGetOnlineDisplayList', (1, [22, 11], 2)),
            ('CGGetOnlineDisplayList', (0, [22, 11, 33], 3)),
            ('CGGetOnlineDisplayList', (0, [22], 1)),
            ('CGGetOnlineDisplayList', (0, [22, 22], 2)),
            ('CGGetOnlineDisplayList', (0, [22, 11], 3)),
            ('CGDisplayModelNumber', 5), ('CGDisplayIsAsleep', True),
            ('CGDisplayIsMain', False), ('CGDisplayIsMain', True),
            ('CGDisplayIsBuiltin', True), ('CGDisplayIsActive', False),
            ('CGDisplayIsInMirrorSet', True), ('CGDisplayMirrorsDisplay', 999),
        ]:
            with self.subTest(field=field, value=value), patch.object(M, 'Q', quartz()) as q:
                getattr(q, field).side_effect = None
                getattr(q, field).return_value = value
                self.assertIsNone(M.current())
                self.assertFalse(M._configure(BASE))
                q.CGBeginDisplayConfiguration.assert_not_called()
        with patch.object(M, 'Q', quartz()) as q:
            q.CGDisplayIsBuiltin.return_value = False
            q.CGDisplayIsBuiltin.side_effect = None
            q.CGDisplayVendorNumber.side_effect = [25001, 25001]
            self.assertIsNone(M.current())

    def test_only_secondary_mirror_and_app_lifetime_are_requested(self):
        for pair in (BASE, MIRRORED):
            with patch.object(M, 'Q', quartz(pair)) as q:
                self.assertTrue(M._configure(pair))
                q.CGConfigureDisplayMirrorOfDisplay.assert_called_once_with(
                    'txn', 22, 0 if pair.mirrored else 11)
                q.CGCompleteDisplayConfiguration.assert_called_once_with('txn', 0)
                q.CGCancelDisplayConfiguration.assert_not_called()
                q.CGConfigureDisplayOrigin.assert_not_called()
                q.CGConfigureDisplayWithDisplayMode.assert_not_called()

    def test_rejected_or_stale_transaction_always_closed_once(self):
        with patch.object(M, 'Q', quartz()) as q:
            self.assertFalse(M._configure(MIRRORED))
            q.CGBeginDisplayConfiguration.assert_not_called()
            q.CGBeginDisplayConfiguration.return_value = (2, None)
            self.assertFalse(M._configure(BASE))
            q.CGCancelDisplayConfiguration.assert_not_called()
            q.CGBeginDisplayConfiguration.return_value = (0, 'txn')
            q.CGConfigureDisplayMirrorOfDisplay.return_value = 3
            self.assertFalse(M._configure(BASE))
            q.CGCancelDisplayConfiguration.assert_called_once_with('txn')
            q.CGCompleteDisplayConfiguration.assert_not_called()
        with patch.object(M, 'Q', quartz()) as q, patch.object(M, 'current', side_effect=[BASE, None]):
            self.assertFalse(M._configure(BASE))
            q.CGCancelDisplayConfiguration.assert_called_once_with('txn')
            q.CGCompleteDisplayConfiguration.assert_not_called()
        with patch.object(M, 'Q', quartz()) as q:
            q.CGCompleteDisplayConfiguration.return_value = 4
            self.assertFalse(M._configure(BASE))
            q.CGCancelDisplayConfiguration.assert_not_called()


class Worker(unittest.TestCase):
    def request(self, data, reply=b'K', actual=MIRRORED, success=True):
        parent, child = socket.socketpair()
        results = []
        def serve():
            with child:
                results.append(M._serve(child))
        with (parent, patch.object(M, '_configure', return_value=success) as switch,
              patch.object(M, 'current', return_value=actual),
              patch.object(M, 'PREVIEW_SECONDS', .12)):
            thread = threading.Thread(target=serve)
            parent.settimeout(1)
            parent.sendall(data)
            preview = data == M._REQUEST.pack(11, 22, 0) and success
            if not preview:
                # Supply EOF before the worker can reject the packet and
                # close its end, which races shutdown() on macOS.
                parent.shutdown(socket.SHUT_WR)
            thread.start()
            if preview:
                self.assertEqual(parent.recv(1), b'R')
                parent.sendall(b'V')
                if reply is not None:
                    if reply:
                        parent.sendall(reply)
                        if reply == b'K' and actual == MIRRORED:
                            self.assertEqual(parent.recv(1), b'K')
                    parent.close()
            thread.join(1)
            self.assertFalse(thread.is_alive())
            return results, switch.call_args_list

    def test_confirm_eof_and_preview_timeout(self):
        request = M._REQUEST.pack(11, 22, 0)
        self.assertEqual(self.request(request), ([0], [call(BASE)]))
        self.assertEqual(self.request(request, b''), ([0], [call(BASE)]))
        self.assertEqual(self.request(request, None), ([3], [call(BASE)]))
        self.assertEqual(self.request(request, actual=None), ([4], [call(BASE)]))
        self.assertEqual(self.request(request, success=False), ([2], [call(BASE)]))

    def test_malformed_or_truncated_request_never_calls_coregraphics(self):
        for data in (b'', b'hello', M._REQUEST.pack(11, 11, 0), M._REQUEST.pack(11, 22, 2)):
            self.assertEqual(self.request(data), ([1], []))

    def test_worker_uses_real_process_and_inherited_socket_with_simulated_backend(self):
        # Substitute a stand-in at the executable boundary before any child
        # starts. It has no live CoreGraphics bindings.
        real = subprocess.Popen
        children = []
        def launch(cmd, **kwargs):
            self.assertEqual(cmd[-2], M.WORKER_ARG)
            child = real([sys.executable, __file__, '--simulated', cmd[-1]], **kwargs)
            children.append(child)
            return child
        with patch.object(M.subprocess, 'Popen', side_effect=launch):
            process, channel = M._launch(BASE)
            try:
                channel.settimeout(4)
                self.assertEqual(channel.recv(1), b'R')
                channel.sendall(b'V')
                channel.sendall(b'K')
                self.assertEqual(channel.recv(1), b'K')
            finally:
                channel.close()  # parent death after confirmation
                self.assertEqual(process.wait(timeout=4), 0)
            self.assertEqual(children, [process])


class Controller(unittest.TestCase):
    def setUp(self):
        self.timer = 1.
        self.proc = Mock()
        self.proc.poll.return_value = None
        self.parent, self.child = socket.socketpair()
        self.parent.setblocking(False)
        self.child.settimeout(1)
        self.addCleanup(self.child.close)
        self.addCleanup(self.parent.close)
        self.session = M.Preview()
        self.topology = Mock(return_value=BASE)
        self.launch = Mock(return_value=(self.proc, self.parent))
        for p in (patch.object(M, 'current', self.topology),
                  patch.object(M, '_launch', self.launch),
                  patch.object(M.time, 'monotonic', side_effect=lambda: self.timer)):
            p.start()
            self.addCleanup(p.stop)

    def preview(self):
        self.session.start(BASE)
        self.assertTrue(self.session.busy)
        self.topology.return_value = MIRRORED
        self.session.tick()
        self.assertEqual(self.session.phase, 'starting')
        self.child.sendall(b'R')
        self.session.tick()
        self.assertEqual(self.child.recv(1), b'V')
        self.assertEqual(self.session.phase, 'preview')

    def test_no_implicit_or_stale_start(self):
        self.session.tick()
        self.session.start(None)
        self.session.start(MIRRORED)
        self.launch.assert_not_called()
        self.launch.side_effect = OSError()
        self.session.start(BASE)
        self.assertFalse(self.session.busy)

    def test_confirmation_and_stop_wait_for_os_readback(self):
        self.preview()
        self.session.start(MIRRORED)
        self.launch.assert_called_once_with(BASE)
        self.session.keep()
        self.assertEqual(self.child.recv(1), b'K')
        self.assertEqual(self.session.phase, 'confirming')
        self.child.sendall(b'K')
        self.session.tick()
        self.assertEqual(self.session.phase, 'kept')
        self.timer += 400
        self.session.tick()
        self.assertEqual(self.session.phase, 'kept')
        self.session.stop()
        self.assertEqual(self.child.recv(1), b'')
        self.proc.poll.return_value = 0
        self.session.tick()
        self.assertTrue(self.session.busy)
        self.topology.return_value = BASE
        self.session.tick()
        self.assertFalse(self.session.busy)
        self.assertEqual(self.session.message, '已恢复扩展')
        self.launch.assert_called_once()

    def test_missing_confirmation_expires(self):
        self.preview()
        self.timer += 15
        self.session.tick()
        self.assertEqual(self.session.phase, 'stopping')
        self.assertEqual(self.child.recv(1), b'')
        self.timer += 5
        self.proc.poll.return_value = 0
        self.session.tick()
        self.assertIn("未确认", self.session.message)
        self.assertFalse(self.session.busy)

    def test_disconnect_or_third_display_before_confirmation(self):
        self.preview()
        self.topology.return_value = None
        self.session.keep()
        self.assertEqual(self.session.phase, 'stopping')
        self.assertEqual(self.child.recv(1), b'')

    def test_no_effect_or_worker_failure(self):
        self.session.start(BASE)
        self.child.sendall(b'R')
        self.timer += 6
        self.session.tick()
        self.assertEqual(self.session.phase, 'stopping')
        self.assertEqual(self.child.recv(1), b'')
        self.timer += 5
        self.session.tick()
        self.proc.terminate.assert_called_once()
        self.proc.poll.return_value = 2
        self.session.tick()
        self.assertFalse(self.session.busy)
        self.assertIn("无法确认", self.session.message)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--simulated']:
        with patch.object(M, 'Q', quartz()), patch.object(M, 'current',
                side_effect=[BASE, BASE, MIRRORED, MIRRORED]):
            sys.exit(M.worker(sys.argv[2:]))
    unittest.main()
