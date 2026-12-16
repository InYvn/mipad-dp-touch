"""Combined mode and origin transaction tests, using only deterministic displays."""
from dataclasses import replace
import json
import unittest
from unittest.mock import Mock,call,patch

from selftest_resolution import M, T, D, PLAN, OPTIONS, mode, setup_quartz
from selftest_placement import START, RECT
import dptouch_desk as DESK
import dptouch_arrangement as ARR


STATE = T.State(11,22,b"f"*32,0,PLAN.current,START)
BOOK = DESK.Catalog.verified(START,PLAN,STATE)


class Geometry(unittest.TestCase):
    def test_both_portrait_conventions_and_twelve_sides(self):
        count = 0
        for rotation in DESK.ANGLES:
            for portrait in ((True,False) if rotation in (90,270) else (False,)):
                transpose = rotation in (90,270) and not portrait
                for w,h in ((1440,900),(1368,912),(2880,1800),(1921,1081),(1024,1366)):
                    for hz in (0,59.9,60,120):
                        def dims(x,y):
                            return (y,x) if portrait else (x,y)
                        now = D.Mode.read(mode(*dims(1704,1136)))
                        d = ARR.Layout(11,22,(w,h),dims(1704,1136)[::-1] if transpose
                                       else dims(1704,1136),(w,0),(0,rotation))
                        state = T.State(11,22,STATE.identity,rotation,now,d)
                        for tw,th in ((1368,912),(1536,1024),(1152,768)):
                            new = D.Mode.read(mode(*dims(tw,th),hz))
                            book = DESK.Catalog(d,now,(now,new),state)
                            for edge in ARR.SIDES:
                                for align in ARR.ALIGN:
                                    r = T.Change(state,new,edge,align)
                                    self.assertEqual(T.Change.decode(11,22,r.encode(),combined=True),r)
                                    result = r.opposite()
                                    self.assertEqual(result.mode,new)
                                    self.assertEqual(result.layout.edge,edge)
                                    self.assertEqual(result.layout.panel,
                                        (th,tw) if rotation in (90,270) else (tw,th))
                                    self.assertEqual(result.layout.main,d.main)
                                    fav = book.favorite(result.layout,new)
                                    self.assertEqual(book.recall(fav),result.layout)
                                    self.assertEqual(book.trial(result.layout,new).opposite(),result)
                                    count += 1
        self.assertEqual(count,4320)

    def test_same_placement_new_rate_and_invalid_requests(self):
        state = replace(STATE,layout=START.place("left",1))
        r = T.Change(state,PLAN.choices[1],"left",1)
        self.assertEqual(r.opposite().layout,r.before.layout)
        self.assertEqual(r.opposite().mode.hz,120)
        self.assertRaises(ValueError,T.Change,state,PLAN.choices[1])
        self.assertRaises(ValueError,T.Change,state,PLAN.choices[1],"top",True)
        self.assertRaises(ValueError,T.Change,replace(state,layout=None),PLAN.choices[1],"top",1)
        for d in (replace(START,rotations=(0,90)),replace(START,tablet=33),
                  START.place("top",0,panel=(1300,925))):
            self.assertRaises(ValueError,replace,state,layout=d)
        data = r.encode()
        for bad in (data[:-1],data+b"0",data[:T.DETAILS.size]+b"\x15"+data[T.DETAILS.size+1:]):
            self.assertRaises(ValueError,T.Change.decode,11,22,bad,combined=True)
        self.assertRaises(ValueError,T.Change.decode,11,22,data)
        self.assertNotEqual(r.name,T.Change(replace(state,layout=None),PLAN.choices[1]).name)
        self.assertRaises(ValueError,BOOK.trial,START.place("top",0),PLAN.choices[2])

    def test_validation_never_upgrades_a_demo_or_ambiguous_mode(self):
        demo = DESK.Catalog.sample(START)
        self.assertFalse(demo.state)
        d = demo.resize(START,demo.items[1])
        self.assertEqual(d.alignment,1)
        self.assertIsNone(demo.favorite(d,demo.items[1]))
        self.assertRaises(ValueError,demo.trial,d,demo.items[1])
        self.assertRaises(ValueError,BOOK.resize,START,D.Mode.read(mode(rate=99.9)))
        self.assertEqual(BOOK.items,PLAN.choices)
        self.assertEqual(BOOK.resize(START,PLAN.current),START)
        self.assertIsNone(BOOK.favorite(START,PLAN.current))
        self.assertIsNone(DESK.Catalog.verified(START,D.DEMO,STATE))
        self.assertIsNone(DESK.Catalog.verified(START,PLAN,replace(STATE,mode=PLAN.choices[1])))
        self.assertIsNone(DESK.Catalog.verified(START.place("top",1),PLAN,STATE))

    def test_saved_relative_scheme_uses_fresh_geometry_and_exact_mode(self):
        new = PLAN.choices[3]
        shown = BOOK.resize(START.place("left",2),new)
        fav = BOOK.favorite(shown,new)
        self.assertIn("左侧底部",fav.label)
        payload = DESK.update({},0,fav)
        self.assertEqual(payload,{"0":["left",2,1368,912,1200,False]})
        payload = DESK.update(payload,90,DESK.Favorite("right",1,PLAN.current))
        loaded = DESK.Favorite.read(json.loads(json.dumps(payload))["0"])
        self.assertEqual(loaded,fav)
        self.assertEqual(set(DESK.update(payload,0,None)),{"90"})
        changed = replace(START,main=(1870,1280))
        newbook = DESK.Catalog.verified(changed,PLAN,replace(STATE,layout=changed))
        self.assertEqual(newbook.recall(loaded).origin,(-1368,368))
        self.assertIsNone(replace(newbook,choices=(PLAN.choices[4],)).recall(loaded))
        self.assertIsNone(DESK.Catalog.sample(START).recall(loaded))
        for bad in (None,{},[],3,"left",["left",1],["right",False,1368,912,600],
                    ["left",2,1368,912,1200,1],["left",2,1368,912,1200,None],
                    ["top",2,1200,912,600.01],["left",2,10**2000,912,600],
                    ["right",3,1704,1136,600],["right",0,1704,1136,-1]):
            self.assertEqual(DESK.clean({"0":bad,"360":fav.record()}),{})
        self.assertRaises(ValueError,DESK.update,payload,True,fav)

    def test_main_survives_mode_edits_and_presets_keep_old_format_compatible(self):
        new = PLAN.choices[3]
        shown = BOOK.resize(START.place("top",2).with_main(True),new)
        self.assertTrue(shown.tablet_primary)
        request = BOOK.trial(shown,new)
        self.assertEqual(request.opposite().layout,shown)
        self.assertEqual(T.Change.decode(11,22,request.encode(),combined=True),request)
        self.assertRaises(ValueError,T.Change,replace(STATE,layout=None),new,switch_main=True)
        self.assertRaises(ValueError,T.Change,STATE,new,"top",None,True)
        favorite = BOOK.favorite(shown,new)
        data = favorite.record()
        self.assertIs(data[-1],True)
        self.assertEqual(BOOK.recall(DESK.Favorite.read(data)),shown)
        legacy = DESK.Favorite.read(data[:5])
        self.assertEqual(legacy.record(),data[:5])
        self.assertFalse(BOOK.recall(legacy).tablet_primary)
        self.assertTrue(replace(BOOK,layout=START.with_main(True)).recall(legacy).tablet_primary)


class Transaction(unittest.TestCase):
    def setUp(self):
        self.q = self.enterContext(patch.object(M,"Q",setup_quartz()))
        self.q.CGConfigureDisplayOrigin.return_value = 0
        self.layout = START
        self.main = mode(*START.main)
        self.tablet = mode()
        self.q.CGDisplayBounds.side_effect = lambda did: (RECT(0,0,*self.layout.main) if did==11
                                                        else RECT(*self.layout.origin,*self.layout.panel))
        self.enterContext(patch.object(T.DP,"current",
                                      side_effect=lambda did:self.main if did==11 else self.tablet))
        self.enterContext(patch.object(T.DP,"options",return_value=[dict(OPTIONS[2],ref="picked")]))
        self.enterContext(patch.object(M,"_launch",side_effect=AssertionError("no subprocess")))
        self.state = M.resolution(PLAN.device,combined=True)
        self.request = T.Change(self.state,PLAN.choices[2],"top",2)
        self.assertEqual(self.request.opposite().layout.origin,(-96,-1024))

    def tearDown(self):
        self.q.CGConfigureDisplayMirrorOfDisplay.assert_not_called()
        self.q.CGDisplaySetDisplayMode.assert_not_called()

    def test_main_tablet_mode_and_other_origin_are_pinned_in_one_trial(self):
        self.q.CGDisplayIsMain.side_effect = lambda did: did==22
        def bounds(did):
            x,y = self.layout.origin
            return RECT(0,0,*self.layout.panel) if did==22 else RECT(-x,-y,*self.layout.main)
        self.q.CGDisplayBounds.side_effect = bounds
        self.assertIsNone(M.resolution(PLAN.device))  # Only the combined path has geometry.
        self.assertFalse(M._configure(self.request))
        self.q.CGBeginDisplayConfiguration.assert_not_called()
        state = M.resolution(PLAN.device,combined=True)
        self.assertTrue(state.layout.tablet_primary)
        book = DESK.Catalog.verified(state.layout,PLAN,state)
        self.assertEqual(book.current,PLAN.current)
        request = T.Change(state,PLAN.choices[2],"top",2)
        self.assertEqual(request.opposite().layout.secondary_origin,(11,96,1024))
        def complete(*_):
            self.layout = request.opposite().layout
            self.tablet = OPTIONS[2]
            return 0
        self.q.CGCompleteDisplayConfiguration.side_effect = complete
        ch = Mock()
        packet = M._pack(request)
        ch.recv.side_effect = [packet[:9],packet[9:],b"V",b"K",b""]
        self.assertEqual(M._serve(ch),0)
        self.assertEqual(ch.sendall.call_args_list,[call(b"R"),call(b"K")])
        self.q.CGConfigureDisplayWithDisplayMode.assert_called_once_with("txn",22,"picked",None)
        self.q.CGConfigureDisplayOrigin.assert_called_once_with("txn",11,96,1024)
        self.q.CGCompleteDisplayConfiguration.assert_called_once_with("txn",0x5a)

    def test_worker_reads_both_legs_after_one_volatile_commit(self):
        def complete(*_):
            self.layout = self.request.opposite().layout
            self.tablet = OPTIONS[2]
            return 0
        self.q.CGCompleteDisplayConfiguration.side_effect = complete
        ch = Mock()
        packet = M._pack(self.request)
        self.assertEqual(packet,M._REQUEST.pack(11,22,T.COMBINED)+self.request.encode())
        ch.recv.side_effect = [packet[:9],packet[9:20],packet[20:],b"V",b"K",b""]
        self.assertEqual(M._serve(ch),0)
        self.assertEqual(ch.sendall.call_args_list,[call(b"R"),call(b"K")])
        seq = [c for c in self.q.mock_calls if c[0] in ("CGBeginDisplayConfiguration",
               "CGConfigureDisplayWithDisplayMode","CGConfigureDisplayOrigin",
               "CGCompleteDisplayConfiguration","CGCancelDisplayConfiguration")]
        self.assertEqual(seq,[call.CGBeginDisplayConfiguration(None),
                           call.CGConfigureDisplayWithDisplayMode("txn",22,"picked",None),
                           call.CGConfigureDisplayOrigin("txn",22,-96,-1024),
                           call.CGCompleteDisplayConfiguration("txn",0x5a)])

    def test_partial_change_never_acknowledged_even_if_rate_or_position_matches(self):
        for mode_changed in (True,False):
            self.tablet,self.layout = mode(),START
            def partial(*_):
                if mode_changed:
                    self.tablet = OPTIONS[2]
                    self.layout = self.request.opposite().layout.place("top",1)
                else:
                    self.layout = self.request.opposite().layout
                return 0
            self.q.CGCompleteDisplayConfiguration.side_effect = partial
            ch = Mock()
            packet = M._pack(self.request)
            ch.recv.side_effect = [packet[:9],packet[9:],b"V",b"K"]
            self.assertEqual(M._serve(ch),4)
            ch.sendall.assert_called_once_with(b"R")

    def test_error_on_either_leg_cancels_before_commit(self):
        self.q.CGConfigureDisplayWithDisplayMode.return_value = 4
        self.assertFalse(M._configure(self.request))
        self.q.CGConfigureDisplayOrigin.assert_not_called()
        self.q.CGConfigureDisplayWithDisplayMode.return_value = 0
        self.q.CGConfigureDisplayOrigin.return_value = 1
        self.assertFalse(M._configure(self.request))
        self.assertEqual(self.q.CGCancelDisplayConfiguration.call_count,2)
        self.q.CGCompleteDisplayConfiguration.assert_not_called()

    def test_unplug_layout_changes_or_rotation_mismatch_abort(self):
        self.layout = START.place("left",1)
        self.assertFalse(M._configure(self.request))
        self.layout = START
        self.q.CGDisplayIsAsleep.return_value = True
        self.assertFalse(M._configure(self.request))
        self.q.CGBeginDisplayConfiguration.assert_not_called()
        self.q.CGDisplayIsAsleep.return_value = False
        def moved(*_):
            self.layout = START.place("right",1)
            return 0
        self.q.CGConfigureDisplayOrigin.side_effect = moved
        self.assertFalse(M._configure(self.request))
        self.q.CGCancelDisplayConfiguration.assert_called_once_with("txn")
        self.q.CGCompleteDisplayConfiguration.assert_not_called()


if __name__=="__main__":
    unittest.main()
