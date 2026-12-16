#!/usr/bin/env python3
"""Rendered practice pages, stress, alignment invariants and old draft compatibility."""
from dataclasses import replace
import itertools
import math
from pathlib import Path
import random
import tempfile
import time
import unittest

import Quartz as Q
import objc

from preview_test_support import ROOT,plugin
from make_proof_pair import demo,EXPECTED


def setUpModule():
    global m,P,M
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    m = plugin("touchproof",tmp.name)
    M,P = m.Align.M,m.P


class Blocks:
    def __init__(self,keys,delta=0):
        self.keys = keys
        self.sizes = ((700,900),)*len(keys)
        self.delta = delta

    def draw(self,ctx,index,box):
        key = self.keys[index]
        if key is None:
            return
        generator = random.Random(537+key)
        Q.CGContextSetRGBFillColor(ctx,.23,.24,.33,1)
        Q.CGContextFillRect(ctx,((4,54),(56,6)))
        for y in (11,22,33,44):
            for _ in range(3):
                x = generator.randrange(3,47)
                c = generator.choice((.03,.48,.68))
                Q.CGContextSetRGBFillColor(ctx,c,.32,.53,1)
                Q.CGContextFillRect(ctx,((x+self.delta,y),(generator.randrange(4,15),6)))
        if self.delta and key%7==0:
            Q.CGContextFillRect(ctx,((4,3),(8,4)))


def scan(session):
    job = M.Job(session)
    while not job.ready:
        with objc.autorelease_pool():
            job.step(session)
    return job


def coverage(rows,counts):
    assert all(len(r)==2 and r!=(None,None) for r in rows)
    for side,count in enumerate(counts):
        assert tuple(i[side] for i in rows if i[side] is not None)==tuple(range(count))


class Alignment(unittest.TestCase):
    def test_real_pdf_sheet_filter_and_review(self):
        s = demo(m,ROOT/"assets/plugin-previews")
        job = scan(s)
        self.assertEqual(job.rows,EXPECTED)
        self.assertEqual(job.summary,(5,1,2,0))
        self.assertFalse(s.order.rows)
        self.assertTrue(job.matches(s))
        self.assertTrue(s.navigate(job.proposal()))
        self.assertFalse(job.matches(s))
        check = m.D.PageFilter(s)
        while not check.complete:
            check.step(s)
        self.assertEqual(check.hits,[0,1,2,3,5,6])
        self.assertEqual(check.missing,3)
        self.assertEqual(check.first().pages,(None,1))
        book = m.Rv.Book(m.Rv.key(s.docs))
        batch = m.Rv.Batch(s,book,True)
        for _ in range(batch.total):
            batch.step()
        self.assertEqual(batch.skipped,3)
        self.assertEqual({row.order.pages for row in batch.pending},{(0,0),(1,2),(4,4)})
        self.assertFalse(book.items)
        batch.commit(book)
        for row in EXPECTED:
            book.insert(s.order.mapped(EXPECTED,EXPECTED.index(row)),(.03,.04,.4,.7))
        draft = book.snapshot()
        self.assertTrue(all(not row.order.rows for row in draft.items))
        self.assertEqual(draft,m.Rv.decode(draft.encode(),draft.identity))
        old = m.Rv.read(ROOT/"assets/plugin-previews/山间校对.mdpproof",m.Rv.key(m.S.practice_pair()))
        self.assertEqual(len(old.items),4)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"Review.pdf"
            export = m.report.Export(path,s.docs,draft)
            while not export.step():
                pass
            self.assertEqual(len(m.S.read(path).sizes),math.ceil(len(draft.items)/2))

    def test_unpaired_ends_and_middles_still_use_version_one(self):
        for n,t in itertools.product(range(1,10),repeat=2):
            order = P.Sequence((n,t))
            for a,b in itertools.product(range(n),range(t)):
                rows = (tuple((i,None) for i in range(a))+tuple((None,j) for j in range(b))+
                        ((a,b),)+tuple((i,None) for i in range(a+1,n))+
                        tuple((None,j) for j in range(b+1,t)))
                custom = order.mapped(rows)
                for i,row in enumerate(rows):
                    current = replace(custom,cursor=i)
                    self.assertEqual(current.pages,row)
                    item = m.Rv.Item(current,(0,0,1,1))
                    self.assertFalse(item.order.rows)
                    self.assertEqual(item.order.pages,row)
                    self.assertEqual(custom.locate(item.order),current)
                    self.assertEqual(current.advance(1).cursor,min(len(rows)-1,i+1))
                    self.assertFalse(current.reset().rows)
                self.assertEqual(custom.advance(-100).pages,rows[0])
                self.assertEqual(custom.advance(100).pages,rows[-1])

    def test_reject_unsafe_maps(self):
        order = P.Sequence((2,3))
        for rows in ((),(None,),((0,0),(1,1),(None,1)),((0,0),(1,1)),
                     ((0,0),(1,2),(None,1)),((0,0),(1,2),(None,None)),
                     ((0,0),(True,1),(None,2)),((0,None),(1,None),(None,0),(None,1),(None,2)),
                     ((0,0,1),(1,1),(None,2)),([0,0],(1,1),(None,2))):
            with self.assertRaises(ValueError):
                order.mapped(rows)
        for bad in (None,False,-1,9):
            with self.assertRaises(ValueError):
                M.relink(((0,0),(1,1)),bad,1)

    def test_repeats_blank_cancel_and_stale(self):
        both = Blocks([None,1,1,None,8])
        s = P.Session((both,both))
        job = scan(s)
        self.assertEqual(job.summary,(5,0,0,4))
        job.jump(False)
        self.assertEqual(job.selected,1)
        job.pair(1,1)
        self.assertEqual(job.status(job.rows[1]),M.MANUAL)
        job.split()
        self.assertEqual(job.summary,(4,1,1,3))
        job.undo()
        self.assertEqual(job.status(job.rows[1]),M.MANUAL)
        job.undo(True)
        self.assertEqual(job.summary,(4,1,1,3))
        job.cancel()
        self.assertFalse(job.ready)
        self.assertFalse(job.samples or job.scores or job.docs or job.manual)
        with self.assertRaises(ValueError):
            job.step(s)
        for n in (0,5,10,11):
            trial = M.Job(s)
            for _ in range(n):
                trial.step(s)
            trial.cancel()
            self.assertFalse(trial.samples or trial.inputs or trial.docs)
        trial = M.Job(s)
        s.navigate(s.order.advance(1))
        with self.assertRaises(ValueError):
            trial.step(s)

    def test_edited_layouts(self):
        s = P.Session((Blocks(range(15)),Blocks(range(19))))
        job = scan(s)
        rng = random.Random(14226)
        for _ in range(6500):
            action = rng.randrange(6)
            if action<3:
                a,b = rng.randrange(15),rng.randrange(19)
                job.pair(a,b)
                self.assertEqual(job.rows[job.selected],(a,b))
            elif action==3:
                job.split()
            else:
                job.undo(action==5)
            coverage(job.rows,job.counts)
            self.assertLessEqual(len(job.past)+len(job.future),M.MAX_HISTORY)
            if any(None not in row for row in job.rows):
                self.assertEqual(job.proposal().pages,job.rows[job.selected])
            else:
                with self.assertRaises(ValueError):
                    job.proposal()
        original = job.rows
        for a,b in itertools.product(range(15),range(19)):
            result,index = M.relink(original,a,b)
            coverage(result,job.counts)
            self.assertEqual(result[index],(a,b))

    def test_global_cost_against_exhaustive_search(self):
        rng = random.Random(352)
        for _ in range(100):
            n,t = rng.randrange(1,6),rng.randrange(1,6)
            scores = [[rng.randrange(1001) for _ in range(t)] for _ in range(n)]
            def exhaustive(i,j):
                if i==n or j==t:
                    return (n+t-i-j)*M.GAP
                return min(M.GAP+exhaustive(i+1,j),M.GAP+exhaustive(i,j+1),
                           1000-scores[i][j]+exhaustive(i+1,j+1))
            rows = M.align(scores)
            coverage(rows,(n,t))
            self.assertEqual(exhaustive(0,0),sum(M.GAP if None in row else
                             1000-scores[row[0]][row[1]] for row in rows))

    def test_three_hundred_pages(self):
        a = list(range(300))
        b = a.copy()
        for i in (279,107,93,3):
            b.pop(i)
        for i in (20,63,88,299):
            b.insert(i,i+410)
        s = P.Session((Blocks(a),Blocks(b,.28)))
        start = time.monotonic()
        job = scan(s)
        elapsed = time.monotonic()-start
        coverage(job.rows,(300,300))
        self.assertEqual(job.position,job.total)
        expected = {(k,b.index(k)) for k in a if k in b}
        actual = {r for r in job.rows if None not in r}
        print(f"300 × 300  {len(actual&expected)}/{len(expected)}  {elapsed:.2f}s  {job.summary}")
        self.assertEqual(actual,expected)
        self.assertEqual(job.summary[:3],(296,4,4))


if __name__=="__main__":
    unittest.main()
