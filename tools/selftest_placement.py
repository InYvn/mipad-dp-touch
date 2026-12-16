#!/usr/bin/env python3
"""Screen geometry, guarded origin transactions and child lifetime, all offline."""
from dataclasses import replace
from pathlib import Path
import random
import socket
import subprocess
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_arrangement as A
import dptouch_mirror as M
from selftest_mirror import BASE, quartz


RECT = M.Q.CGRectMake
START = A.Layout(11,22,(1440,900),(1704,1136),(-1704,-110),(0,0))
TRIAL = A.Change(START,"right",1)
END = TRIAL.opposite()


def backend(layout=START):
    q = quartz()
    q.kCGConfigurePermanently = 2
    def frame(did):
        if layout.tablet_primary:
            x,y = layout.origin
            return RECT(-x,-y,*layout.main) if did==11 else RECT(0,0,*layout.panel)
        return RECT(0,0,*layout.main) if did==11 else RECT(*layout.origin,*layout.panel)
    q.CGDisplayIsMain.side_effect = lambda did: did==(22 if layout.tablet_primary else 11)
    q.CGDisplayBounds.side_effect = frame
    q.CGDisplayRotation.side_effect = lambda did: layout.rotations[int(did==22)]
    q.CGConfigureDisplayOrigin.return_value = 0
    return q


def snapshot(layout):
    if not layout:
        return None
    w,h = layout.panel
    return M.RES.State(layout.primary,layout.tablet,b"x"*32,layout.rotations[1],
                       M.RES.Mode(w,h,2*w,2*h,120,True),layout)


class Geometry(unittest.TestCase):
    def test_main_only_switch_never_snaps_a_custom_offset(self):
        for old in (START,START.with_main(True)):
            change = A.Change(old,old.edge,None,True)
            self.assertEqual(change.opposite(),old.with_main(not old.tablet_primary))
            self.assertEqual(A.Change.decode(11,22,change.encode()),change)
            self.assertRaises(ValueError,A.Change,old,old.edge,None,False)
            self.assertRaises(ValueError,A.Change,old,"right",None,True)
            self.assertRaises(ValueError,A.Change,old,"right",0,1)
            for index in (-1,-2):
                bad = bytearray(change.encode())
                bad[index] = 3
                self.assertRaises(ValueError,A.Change.decode,11,22,bytes(bad))

    def test_drop_zones_use_fixed_appkit_edges_and_keep_invalid_drags_out(self):
        box = (30,50,400,200)
        for i,(u,v) in enumerate(((130,200),(230,150),(330,100))):
            for edge,pt in zip(A.SIDES,((50,v),(417,v),(u,235),(u,65))):
                self.assertEqual(START.snap(box,pt),START.place(edge,i))
        for invalid in ((230,150),(199,165),(440,150),(130,41),(170,251),(float("nan"),0)):
            self.assertIsNone(START.snap(box,invalid))
        self.assertIsNone(START.snap((30,50,0,200),(30,100)))
        self.assertIsNone(START.alignment)

    def test_12_positions_and_monitor_size_orders(self):
        rng = random.Random(24196)
        for _ in range(400):
            mw,mh,pw,ph = [rng.randint(550,6107) for _ in range(4)]
            d = A.Layout(11,22,(mw,mh),(pw,ph),(mw,0),(0,90))
            for edge in A.SIDES:
                for align in A.ALIGN:
                    goal = d.place(edge,align)
                    self.assertEqual(goal.edge,edge)
                    vertical = edge in ("left","right")
                    shared = min(mh,ph) if vertical else min(mw,pw)
                    self.assertEqual(goal.common,shared)
                    axis = int(vertical)
                    self.assertEqual(goal.origin[axis],(d.main[axis]-d.panel[axis])*align//2)
                    self.assertEqual(d.place(edge,goal.alignment),goal)
                    if goal!=d:
                        change = A.Change(d,edge,align)
                        self.assertEqual(A.Change.decode(11,22,change.encode()),change)
                    a,b = goal.diagram((13,23,410,177))
                    for x,y,w,h in a,b:
                        self.assertGreaterEqual(min(x-13,y-23),-1e-6)
                        self.assertLessEqual(max(x+w-423,y+h-200),1e-6)
                    self.assertAlmostEqual(a[2]/mw,b[3]/ph)
                    if edge=="top":
                        self.assertAlmostEqual(b[1],a[1]+a[3])
                    if edge=="bottom":
                        self.assertAlmostEqual(b[1]+b[3],a[1])
                    if edge=="left":
                        self.assertAlmostEqual(b[0]+b[2],a[0])
                    if edge=="right":
                        self.assertAlmostEqual(a[0]+a[2],b[0])

    def test_conflicting_identity_gap_overlap_corner_and_rotation(self):
        self.assertEqual(START.alignment,None)
        self.assertEqual(END.origin,(1440,-118))
        self.assertEqual(START.common,900)
        for fields in (dict(origin=(-1703,0)),dict(origin=(-1705,0)),dict(origin=(1440,900)),
                       dict(tablet=11),dict(primary=0),dict(panel=(0,444)),dict(main=(600.,900)),
                       dict(main=(50000,900)),dict(rotations=(90,45))):
            with self.assertRaises(ValueError):
                replace(START,**fields)
        for side,align in (("right",True),("front",1),("top",-1),("top",3)):
            with self.assertRaises(ValueError):
                START.place(side,align)
        with self.assertRaises(ValueError):
            A.Change(END,"right",1)


class HardwareGuards(unittest.TestCase):
    def test_switch_main_sets_both_origins_atomically_and_never_mirrors(self):
        for old in (START,START.with_main(True)):
            for side in A.SIDES:
                for align in A.ALIGN:
                    request = A.Change(old,side,align,True)
                    new = request.opposite()
                    self.assertEqual(new.origin,old.place(side,align).origin)
                    self.assertNotEqual(new.main_id,old.main_id)
                    with patch.object(M,"Q",backend(old)) as q:
                        self.assertTrue(M._configure(request))
                        self.assertEqual(q.CGConfigureDisplayOrigin.call_args_list,[
                            call('txn',new.main_id,0,0),call('txn',*new.secondary_origin)])
                        q.CGCompleteDisplayConfiguration.assert_called_once_with('txn',0)
                        q.CGConfigureDisplayMirrorOfDisplay.assert_not_called()
                        q.CGConfigureDisplayWithDisplayMode.assert_not_called()
                    with patch.object(M,"Q",backend(new)) as q, \
                            patch.object(M,"resolution",return_value=snapshot(new)):
                        self.assertTrue(M._save_placement(request,snapshot(new)))
                        q.CGCompleteDisplayConfiguration.assert_called_once_with('txn',2)
                        self.assertEqual(q.CGConfigureDisplayOrigin.call_args_list,[
                            call('txn',new.main_id,0,0),call('txn',*new.secondary_origin)])
        for errors in ([1],[0,1]):
            with patch.object(M,"Q",backend()) as q:
                q.CGConfigureDisplayOrigin.side_effect = errors
                self.assertFalse(M._configure(A.Change(START,"left",None,True)))
                q.CGCancelDisplayConfiguration.assert_called_once_with('txn')
                q.CGCompleteDisplayConfiguration.assert_not_called()

    def test_save_requires_both_displays_and_exact_identity_until_commit(self):
        target = snapshot(END)
        with patch.object(M,"Q",backend()) as q:
            self.assertFalse(M._save_placement(BASE,target))
            self.assertFalse(M._save_placement(TRIAL,snapshot(START)))
            q.CGBeginDisplayConfiguration.assert_not_called()
        for other in (None,replace(target,identity=b"y"*32),snapshot(END.with_main(True)),
                      replace(target,mode=replace(target.mode,hz=60)),snapshot(START)):
            with patch.object(M,"Q",backend()) as q,patch.object(M,"resolution",side_effect=[target,other]):
                self.assertFalse(M._save_placement(TRIAL,target))
                q.CGCancelDisplayConfiguration.assert_called_once_with('txn')
                q.CGCompleteDisplayConfiguration.assert_not_called()

    def test_tablet_main_keeps_zero_and_moves_companion_only(self):
        layout = A.Layout(11,22,(2560,1440),(1704,1136),(-1704,71),(0,0),True)
        self.assertRaises(ValueError,replace,layout,tablet_primary=1)
        for side in A.SIDES:
            for alignment in A.ALIGN:
                with patch.object(M,"Q",backend(layout)) as q:
                    self.assertIsNone(M.current())  # No change to mirror eligibility.
                    self.assertEqual(M.placement(),layout)
                    change = A.Change(layout,side,alignment)
                    self.assertEqual(A.Change.decode(11,22,change.encode()),change)
                    x,y = change.opposite().origin
                    self.assertTrue(M._configure(change))
                    q.CGConfigureDisplayOrigin.assert_called_once_with("txn",11,-x,-y)
                    q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",q.kCGConfigureForAppOnly)
                    q.CGConfigureDisplayWithDisplayMode.assert_not_called()
                    q.CGConfigureDisplayMirrorOfDisplay.assert_not_called()
                with patch.object(M,"Q",backend(change.opposite())):
                    self.assertEqual(M._read(change),change.opposite())

    def test_identical_relative_layout_after_primary_switch_is_stale(self):
        pad = replace(START,tablet_primary=True)
        with patch.object(M,"Q",backend(pad)) as q:
            self.assertFalse(M._configure(TRIAL))
            q.CGBeginDisplayConfiguration.assert_not_called()
            q.CGDisplayIsMain.side_effect = lambda did: True
            self.assertIsNone(M.placement())
            q.CGDisplayIsMain.side_effect = lambda did: did==22
            q.CGDisplayIsInMirrorSet.return_value = True
            self.assertIsNone(M.placement())
        with patch.object(M,"Q",backend(pad)) as q, patch.object(M,"placement",side_effect=[pad,START]):
            self.assertFalse(M._configure(A.Change(pad,"right",1)))
            q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
            q.CGCompleteDisplayConfiguration.assert_not_called()

    def test_placement_requires_exact_extended_pair(self):
        for layout in (START,END,replace(END,rotations=(270,90))):
            with patch.object(M,"Q",backend(layout)):
                self.assertEqual(M.placement(),layout)
        for name,value in (("CGDisplayRotation",45),("CGDisplayRotation",float("nan")),
                           ("CGDisplayIsInMirrorSet",True),("CGDisplayIsAsleep",True),
                           ("CGDisplayModelNumber",87),("CGDisplayIsMain",False),
                           ("CGDisplayBounds",RECT(1,0,500,800)),
                           ("CGGetOnlineDisplayList",(0,[11,22,33],3))):
            with patch.object(M,"Q",backend()) as q:
                getattr(q,name).side_effect = None
                getattr(q,name).return_value = value
                self.assertIsNone(M.placement())
                self.assertFalse(M._configure(TRIAL))
                q.CGBeginDisplayConfiguration.assert_not_called()
        with patch.object(M,"Q",backend()) as q,patch.object(M,"current",side_effect=[BASE,None]):
            self.assertIsNone(M.placement())

    def test_worker_may_only_set_verified_tablet_origin_for_own_lifetime(self):
        for edge in A.SIDES:
            for alignment in A.ALIGN:
                with patch.object(M,"Q",backend()) as q:
                    action = A.Change(START,edge,alignment)
                    self.assertTrue(M._configure(action))
                    q.CGConfigureDisplayOrigin.assert_called_once_with("txn",22,*action.opposite().origin)
                    q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",q.kCGConfigureForAppOnly)
                    q.CGCancelDisplayConfiguration.assert_not_called()
                    q.CGConfigureDisplayMirrorOfDisplay.assert_not_called()
                    q.CGConfigureDisplayWithDisplayMode.assert_not_called()

    def test_stale_geometry_before_and_during_transaction_cancels_without_retry(self):
        for live in (None,END,replace(START,rotations=(0,180)),replace(START,main=(1512,982))):
            with patch.object(M,"Q",backend()) as q,patch.object(M,"placement",return_value=live):
                self.assertFalse(M._configure(TRIAL))
                q.CGConfigureDisplayOrigin.assert_not_called()
                q.CGBeginDisplayConfiguration.assert_not_called()
            with patch.object(M,"Q",backend()) as q,patch.object(M,"placement",side_effect=[START,live]):
                self.assertFalse(M._configure(TRIAL))
                q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
                q.CGCompleteDisplayConfiguration.assert_not_called()
        with patch.object(M,"Q",backend()) as q:
            q.CGConfigureDisplayOrigin.return_value = 1
            self.assertFalse(M._configure(TRIAL))
            q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
            q.CGCompleteDisplayConfiguration.assert_not_called()


class Worker(unittest.TestCase):
    def test_no_save_on_unacknowledged_cancelled_late_or_stale_confirmations(self):
        for case in ("no-click","close","worker-exit","late","changed","unplug","expired"):
            with self.subTest(case=case):
                proc = Mock()
                proc.poll.return_value = None
                ch = Mock()
                ch.recv.side_effect = [b"R",b"K"]
                session = M.Preview()
                with patch.object(M,"placement",return_value=START) as live, \
                        patch.object(M,"Q",backend()) as q, \
                        patch.object(M,"resolution",return_value=snapshot(START)) as details, \
                        patch.object(M,"_launch",return_value=(proc,ch)):
                    session.start(TRIAL)
                    live.return_value = END
                    details.return_value = snapshot(END)
                    session.tick()
                    self.assertEqual(session.phase,"preview")
                    if case=="expired":
                        session.deadline = 0
                    if case!="no-click":
                        session.save()
                    if case=="close":
                        session.stop()
                    if case=="worker-exit":
                        proc.poll.return_value = 4
                    if case=="late":
                        session.deadline = 0
                    if case=="changed":
                        details.return_value = replace(snapshot(END),identity=b"z"*32)
                    if case=="unplug":
                        details.return_value = None
                    session.tick()
                    q.CGBeginDisplayConfiguration.assert_not_called()
                    self.assertFalse(session.committed)

    def test_malformed_or_truncated_messages_cannot_open_transaction(self):
        request = M._pack(TRIAL)
        extra = M._REQUEST.size
        malformed = [request[:i] for i in range(len(request))]
        for index,val in [(extra,4),(extra+1,3),(len(request)-1,45)]:
            bad = bytearray(request)
            bad[index] = val
            malformed.append(bad)
        with patch.object(M,"Q",backend()) as q:
            for raw in malformed:
                parent,child = socket.socketpair()
                with parent,child:
                    parent.sendall(raw)
                    parent.shutdown(socket.SHUT_WR)
                    self.assertEqual(M._serve(child),1)
            q.CGGetOnlineDisplayList.assert_not_called()
            q.CGBeginDisplayConfiguration.assert_not_called()

    def test_child_with_fake_graphics_handles_ack_expiry_and_eof(self):
        real = subprocess.Popen
        for mode,exitcode in (("timeout",3),("changed",4),("keep",0),("stop",0)):
            def simulated(cmd,**kwargs):
                # No production entry or live Core Graphics backend is launched.
                return real([sys.executable,__file__,"--fake",mode,cmd[-1]],**kwargs)
            with patch.object(M.subprocess,"Popen",side_effect=simulated):
                proc,stream = M._launch(TRIAL)
            with stream:
                stream.settimeout(4)
                self.assertEqual(stream.recv(1),b"R")
                stream.sendall(b"V")
                if mode in ("keep","changed"):
                    stream.sendall(b"K")
                if mode=="keep":
                    self.assertEqual(stream.recv(1),b"K")
                elif mode=="stop":
                    stream.sendall(b"X")
                if mode!="keep":
                    self.assertEqual(stream.recv(1),b"")
            self.assertEqual(proc.wait(timeout=5),exitcode)

    def test_only_explicit_system_save_then_check_after_child_exit(self):
        session = M.Preview()
        proc = Mock()
        proc.poll.return_value = None
        a,b = socket.socketpair()
        with a,b,patch.object(M,"placement",return_value=START) as read, \
                patch.object(M,"resolution",side_effect=lambda **_:snapshot(read.return_value)), \
                patch.object(M,"Q",backend()) as q, \
                patch.object(M,"_launch",return_value=(proc,a)) as launch, \
                patch.object(M.time,"monotonic",return_value=1.) as clock:
            a.setblocking(False)
            b.settimeout(1)
            session.start(TRIAL)
            session.start(BASE)
            launch.assert_called_once_with(TRIAL)
            b.sendall(b"R")
            session.tick()
            self.assertEqual(session.phase,"starting")
            read.return_value = END
            session.tick()
            self.assertEqual(session.phase,"preview")
            self.assertEqual(b.recv(1),b"V")
            session.keep()
            self.assertEqual(session.phase,"preview")
            session.save()
            session.save()
            q.CGBeginDisplayConfiguration.assert_not_called()
            self.assertEqual(b.recv(1),b"K")
            b.sendall(b"K")
            session.tick()
            self.assertEqual(session.phase,"stopping")
            q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",2)
            self.assertEqual(b.recv(1),b"")
            proc.poll.return_value = 0
            read.return_value = END.place("right",2)
            clock.return_value = 7.
            session.tick()
            self.assertFalse(session.busy)
            self.assertFalse(session.committed)
            self.assertIn("未确认",session.message)
            launch.assert_called_once_with(TRIAL)

    def test_system_snapping_to_different_origin_never_allows_keep(self):
        session = M.Preview()
        proc = Mock()
        proc.poll.return_value = None
        a,b = socket.socketpair()
        with a,b,patch.object(M,"placement",return_value=START) as read, \
                patch.object(M,"resolution",return_value=snapshot(START)), \
                patch.object(M,"_launch",return_value=(proc,a)):
            session.start(TRIAL)
            read.return_value = END.place("right",0)
            b.sendall(b"R")
            session.tick()
            self.assertEqual(session.phase,"stopping")
            session.save()
            self.assertEqual(b.recv(1),b"")


if __name__=="__main__":
    if sys.argv[1:2]==["--fake"]:
        mode = sys.argv[2]
        with patch.object(M,"Q",backend()),patch.object(M,"PREVIEW_SECONDS",.2), \
                patch.object(M,"placement",side_effect=[START,START,None if mode=="changed" else END]):
            sys.exit(M.worker(sys.argv[3:]))
    unittest.main()
