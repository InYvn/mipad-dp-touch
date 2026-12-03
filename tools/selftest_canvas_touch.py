#!/usr/bin/env python3
"""Host contact mailbox and foreground-only gesture routing; no hardware writes."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from dptouch_canvas_touch import (ContactQueue, TouchRoute, apply_contact,
                                  decode_contacts, mailbox, snapshot)


def report(*coords, count=None):
    raw = bytearray(62)
    raw[0] = 1
    for slot, cid, x, y in coords:
        struct.pack_into('<BBHH', raw, 1 + slot * 6, 3, cid, x, y)
    raw[-1] = len(coords) if count is None else count
    return bytes(raw)


class ContactTests(unittest.TestCase):
    def test_element_updates_fill_slots_and_zero_is_not_a_move(self):
        slots = [{'down': False, 'x': None, 'y': None} for _ in range(3)]
        mapping = {11: (0, 'x'), 12: (0, 'y'), 13: (0, 'tip'), 21: (1, 'x')}
        self.assertTrue(apply_contact(slots, mapping, 11, .25))
        self.assertTrue(apply_contact(slots, mapping, 12, .75))
        self.assertFalse(apply_contact(slots, mapping, 11, 0.0))   # release artifact
        self.assertEqual(slots[0]['x'], .25)
        self.assertEqual(snapshot(slots), ())                      # still not down
        self.assertTrue(apply_contact(slots, mapping, 13, 1))
        self.assertEqual(snapshot(slots), ((0, .25, .75),))
        self.assertFalse(apply_contact(slots, mapping, 99, 1))
        self.assertFalse(apply_contact(slots, {21: (5, 'x')}, 21, 1))  # slot out of range

    def test_the_module_mailbox_is_shared(self):
        self.assertIs(mailbox(), mailbox())

    def test_survivor_in_nonzero_slot_and_no_id_prefix(self):
        for raw in (report((7, 88, 16384, 32767)), report((7, 88, 16384, 32767))[1:]):
            contacts = decode_contacts(1, raw)
            self.assertEqual(contacts[0][0], 88)
            self.assertAlmostEqual(contacts[0][1], 0.5, places=4)
            self.assertEqual(contacts[0][2], 1.0)
        self.assertEqual(decode_contacts(1, report()), ())

    def test_reject_corrupt_frames_and_duplicate_ids(self):
        self.assertIsNone(decode_contacts(3, report()))
        self.assertIsNone(decode_contacts(1, report()[:-2]))
        self.assertIsNone(decode_contacts(1, report((1, 3, 65535, 20))))
        self.assertIsNone(decode_contacts(1, report((1, 3, 20, 30), count=0)))
        self.assertIsNone(decode_contacts(1, report((1, 3, 20, 30), (2, 3, 25, 30))))

    def test_mailbox_has_single_owner_and_never_loses_edge_to_coalescing(self):
        q = ContactQueue(4)
        self.assertTrue(q.set_focus('canvas', True))
        self.assertFalse(q.set_focus('another', True))
        q.post(1, ((2, .2, .3),)); q.post(1, ()); q.post(1, ((2, .4, .5),))
        self.assertEqual([len(f['contacts']) for f in q.drain('canvas')], [1, 0, 1])
        self.assertEqual(q.drain('another'), ())
        self.assertFalse(q.set_focus('another', False))
        self.assertTrue(q.set_focus('canvas', False))
        q.post(1, ((3, .6, .7),)); self.assertEqual(q.drain('canvas'), ())

    def test_overflow_and_removal_are_cancellations(self):
        q = ContactQueue(2); q.set_focus('canvas', True)
        for _ in range(3): q.post(1, ((2, .2, .3),))
        self.assertTrue(q.drain('canvas')[0]['cancelled'])
        q.remove(1)
        self.assertTrue(q.drain('canvas')[0]['cancelled'])

    def test_route_requires_neutral_rearm_and_rejects_outside_starts(self):
        route = TouchRoute()
        conv = lambda x, y: (x * 100, y * 100)
        inside = lambda x, y: x < 80 and y < 80
        frame = lambda *pts: {'contacts': pts, 'cancelled': False}
        self.assertIsNone(route.deliver(frame((1, .1, .1)), conv, inside))
        route.deliver(frame(), conv, inside)
        self.assertIsNone(route.deliver(frame((1, .9, .1)), conv, inside))
        self.assertIsNone(route.deliver(frame((1, .1, .1)), conv, inside))
        route.deliver(frame(), conv, inside)
        self.assertEqual(route.deliver(frame((1, .1, .1)), conv, inside)['contacts'], [(1, 10, 10)])
        self.assertTrue(route.deliver({'contacts': (), 'cancelled': True}, conv, inside)['cancelled'])
        self.assertIsNone(route.deliver(frame((1, .1, .1)), conv, inside))


if __name__ == '__main__':
    unittest.main()
