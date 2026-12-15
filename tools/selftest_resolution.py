"""All display APIs and process creation are fakes, including failure cases."""
from dataclasses import replace
import unittest
from unittest.mock import Mock,call,patch

from selftest_mirror import BASE, MIRRORED, M, quartz
from selftest_scale_compare import D, TARGET, mode, OPTIONS
import dptouch_resolution as T

PANEL = dict(TARGET,id=BASE.tablet)
PLAN = D.comparison(PANEL,mode(),OPTIONS)


def setup_quartz():
    q = quartz()
    q.CGDisplaySerialNumber.return_value = PANEL["serial"]
    q.CGDisplayRotation.return_value = 0.
    q.CGConfigureDisplayWithDisplayMode.return_value = 0
    q.kCGConfigureForAppOnly = 0x5a
    return q


class Trial(unittest.TestCase):
    def setUp(self):
        self.q = self.enterContext(patch.object(M,"Q",setup_quartz()))
        self.tablet = mode()
        self.main = mode(1440,900,60)
        self.enterContext(patch.object(T.DP,"current",
                                      side_effect=lambda did:self.main if did==11 else self.tablet))
        self.ref = object()
        self.options = self.enterContext(patch.object(T.DP,"options",return_value=[
            dict(m,ref=self.ref if i==2 else object()) for i,m in enumerate(OPTIONS)]))
        self.forbidden = [self.enterContext(patch.object(T.DP,f,side_effect=AssertionError(f)))
                          for f in ("switch","apply")]
        self.launch = self.enterContext(patch.object(M,"_launch",side_effect=AssertionError("process")))
        self.state = M.resolution(PLAN.device)
        self.request = T.Change(self.state,PLAN.choices[2])

    def tearDown(self):
        for forbidden in self.forbidden:
            forbidden.assert_not_called()
        self.q.CGConfigureDisplayOrigin.assert_not_called()
        self.q.CGConfigureDisplayMirrorOfDisplay.assert_not_called()
        self.q.CGDisplaySetDisplayMode.assert_not_called()

    def test_roundtrip_size_rotation_refresh_and_current_standard(self):
        for initial in (mode(),mode(3408,2272,60,scale=1)):
            self.tablet = initial
            for m in PLAN.choices[1:]:
                change = T.Change(M.resolution(),m)
                self.assertEqual(T.Change.decode(11,22,change.encode()),change)
                self.assertEqual(M._pack(change),M._REQUEST.pack(11,22,T.OPERATION)+change.encode())
                self.assertEqual(change.opposite().mode,m)
        self.tablet = mode(1136,1704)
        self.q.CGDisplayRotation.side_effect = lambda did:90. if did==22 else 0.
        state = M.resolution()
        self.assertEqual(state.panel,(2272,3408))
        self.assertEqual(T.Change(state,D.Mode.read(mode(912,1368))).before,state)
        self.assertRaises(ValueError,T.Change,state,PLAN.choices[2])

    def test_invalid_request_and_truncated_packets(self):
        for bad in (PLAN.current,None,D.Mode.read(mode(1536,1024,60,1)),
                    D.Mode.read(mode(1920,1080)),D.Mode.read(mode(240,160)),
                    replace(PLAN.current,hz=10.001),replace(PLAN.current,ph=3)):
            self.assertRaises(ValueError,T.Change,self.state,bad)
        p = self.request.encode()
        for bad in (p[:-1],p+b'0',p[:-1]+b'\x02',p[:32]+b'\x00\xff'+p[34:]):
            self.assertRaises(ValueError,T.Change.decode,11,22,bad)
        for a,b in ((0,22),(11,0),(22,22),(-9,22)):
            self.assertRaises(ValueError,T.Change.decode,a,b,p)
        ch = Mock()
        ch.recv.side_effect = [M._REQUEST.pack(11,22,T.OPERATION),p[:-3],b'']
        self.assertEqual(M._serve(ch),1)
        self.q.CGBeginDisplayConfiguration.assert_not_called()

    def test_only_known_secondary_with_exact_fresh_identity_and_modes(self):
        self.assertIsNone(T.snapshot(MIRRORED,self.q))
        self.assertIsNone(M.resolution(D.identity(dict(PANEL,serial=1))))
        self.assertIsNone(M.resolution(D.identity(dict(PANEL,rotation=90))))
        self.assertIsNone(M.resolution(D.identity(TARGET)))
        with patch.object(M,"current",side_effect=[BASE,None]):
            self.assertIsNone(M.resolution())
        for field,value in (("CGDisplaySerialNumber",79),("CGDisplayModelNumber",77),
                            ("CGDisplayIsAsleep",True),("CGDisplayRotation",90.),
                            ("CGDisplayRotation",23.),("CGDisplayRotation",float("nan")),
                            ("CGGetOnlineDisplayList",(0,[11,22,33],3))):
            with self.subTest(field=field),patch.object(self.q,field,return_value=value):
                self.assertFalse(M._configure(self.request))
        self.main["hz"] = 59.9
        self.assertFalse(M._configure(self.request))
        self.main["hz"] = 60
        self.tablet["hz"] = 59.9
        self.assertFalse(M._configure(self.request))
        self.q.CGBeginDisplayConfiguration.assert_not_called()

    def test_no_nearest_mode_fallback_or_ambiguous_reference(self):
        row = self.options.return_value[2]
        for candidates in ([],[dict(row,hz=59.9)],[row,row],[dict(row,hidpi=False)],
                           [dict(row,ref=None)],[mode(1536,1024)]):
            self.options.return_value = candidates
            self.assertFalse(M._configure(self.request))
        self.options.side_effect = RuntimeError
        self.assertFalse(M._configure(self.request))
        self.q.CGBeginDisplayConfiguration.assert_not_called()

    def test_only_secondary_mode_and_temporary_scope(self):
        self.assertTrue(M._configure(self.request))
        self.options.assert_called_once_with(22,panel=(3408,2272))
        self.q.CGConfigureDisplayWithDisplayMode.assert_called_once_with("txn",22,self.ref,None)
        self.q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",0x5a)
        self.q.CGCancelDisplayConfiguration.assert_not_called()

    def test_changed_between_enumeration_and_begin_or_commit(self):
        def hotplug(*args,**kwargs):
            self.q.CGDisplaySerialNumber.return_value += 1
            return self.options.return_value
        self.options.side_effect = hotplug
        self.assertFalse(M._configure(self.request))
        self.q.CGBeginDisplayConfiguration.assert_not_called()
        self.options.side_effect = None
        self.q.CGDisplaySerialNumber.return_value = PANEL["serial"]
        self.q.CGConfigureDisplayWithDisplayMode.side_effect = lambda *_:hotplug() and 0
        self.assertFalse(M._configure(self.request))
        self.q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
        self.q.CGCompleteDisplayConfiguration.assert_not_called()

    def test_failed_modeset_not_replayed(self):
        self.q.CGConfigureDisplayWithDisplayMode.return_value = 1
        self.assertFalse(M._configure(self.request))
        self.q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
        self.q.CGCompleteDisplayConfiguration.assert_not_called()
        self.q.CGConfigureDisplayWithDisplayMode.return_value = 0
        self.q.CGCompleteDisplayConfiguration.return_value = 2
        self.assertFalse(M._configure(self.request))
        self.q.CGCancelDisplayConfiguration.assert_called_once_with("txn")

    def test_worker_keep_eof_expiry_and_failed_readback(self):
        for reply,changed,rc in ((b"K",True,0),(b"K",False,4),(b"",True,0),(TimeoutError,True,3)):
            self.tablet = mode()
            def apply(*_):
                if changed:
                    self.tablet = OPTIONS[2]
                return 0
            self.q.CGCompleteDisplayConfiguration.side_effect = apply
            ch = Mock()
            ch.recv.side_effect = [M._REQUEST.pack(11,22,T.OPERATION),self.request.encode(),
                                   b"V",reply,b""]
            self.assertEqual(M._serve(ch),rc)
            self.assertIn(call(15),ch.settimeout.call_args_list)
            self.assertEqual(ch.sendall.call_args_list,[call(b"R")]+
                             ([call(b"K")] if reply==b"K" and changed else []))

    def test_parent_confirm_then_restore_only_by_worker_exit(self):
        for changed in (True,False):
            self.tablet = mode()
            proc,sock = Mock(),Mock()
            proc.poll.return_value = None
            sock.recv.side_effect = [b"R",b"K"]
            self.launch.side_effect = None
            self.launch.return_value = proc,sock
            session = M.Preview()
            session.start(self.request)
            self.tablet = OPTIONS[2]
            session.tick()
            self.assertEqual(session.phase,"preview")
            session.keep()
            session.tick()
            self.assertEqual(session.phase,"kept")
            self.assertEqual(sock.sendall.call_args_list,[call(b"V"),call(b"K")])
            session.stop()
            sock.close.assert_called_once()
            proc.poll.return_value = 0
            if not changed:
                self.tablet = mode()
            session.started -= 5
            session.tick()
            self.assertFalse(session.busy)
            self.assertIn("未确认原档位" if changed else "已恢复原档位",session.message)
        self.q.CGBeginDisplayConfiguration.assert_not_called()


if __name__=="__main__":
    unittest.main()
