"""Page selection, sequencing and alternate-order copies. All fixtures local and synthetic."""
from pathlib import Path
import random
import tempfile
import unittest

from preview_test_support import plugin
from selftest_touchstage import fixture,raster


def setUpModule():
    global M,O,D
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    M = plugin("touchstage",temp.name)
    O,D = M.O,M.D


class Outline(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(O.parse("８，２ - ４、1　６",10),(7,1,2,3,0,5))
        self.assertEqual(O.parse("3—1 9 6~8",10),(2,1,0,8,5,6,7))
        for spec in (""," ",None,[],"3,3","0","1-3, 3-6","-3","2--4","1-0","3,","501",
                     "1,,2","\0","1.0","x","1 2 2","5 / 6", "  "*2000):
            with self.assertRaises(ValueError,msg=repr(spec)[:10]):
                O.parse(spec,500)
        for items in (True,(),"0",(-1,),(0,3),(1,1),(False,),(1.,),(0,1,2,3)):
            with self.assertRaises(ValueError):
                O.checked(items,3)

    def test_roundtrip(self):
        rng = random.Random(230)
        for _ in range(900):
            total = rng.randint(1,500)
            ids = tuple(rng.sample(range(total),rng.randint(1,total)))
            self.assertEqual(O.parse(O.describe(ids),total),ids)
        self.assertEqual(O.describe(tuple(range(499,-1,-1))),"500-1")

    def test_layout(self):
        for w in range(650,2240,31):
            for h in range(490,1940,59):
                frames = O.layout(w,h)
                self.assertTrue(6<=len(frames)<=12)
                for i,(x,y,a,b) in enumerate(frames):
                    self.assertGreaterEqual(a,180)
                    self.assertGreaterEqual(b,125)
                    self.assertTrue(x>=8 and y>=123 and x+a<=w and y+b<=h-61)
                    for u,v,c,d in frames[:i]:
                        self.assertFalse(x<u+c and u<x+a and y<v+d and v<y+b)

    def test_large(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"deck.pdf"
            path.write_bytes(fixture((0,90,180,270)*125))
            d = D.Deck(path)
            m = O.Browser(d,None)
            m.locate(499)
            self.assertEqual((len(m.visible),m.selected,m.page),(2,499,83))
            self.assertTrue(m.allowed)
            m.edit()
            m.set_text("500-1")
            self.assertEqual(len(m.draft),500)
            self.assertEqual(m.visible,tuple(range(499,493,-1)))
            m.locate(494)
            m.shift(1)
            self.assertEqual(m.page,1)
            self.assertIn(494,m.visible)
            m.undo()
            self.assertEqual(m.page,0)
            index = m.apply("run")
            self.assertTrue(d.goto(index))
            self.assertEqual(O.position(d),(0,500))
            for i in range(498,-1,-1):
                self.assertEqual(O.neighbor(d,1),i)
                self.assertTrue(d.goto(i))
                if i%35==0:
                    self.assertEqual(O.position(d)[0],499-i)
            self.assertIsNone(O.neighbor(d,1))

    def test_source_and_notes(self):
        deck = D.Deck()
        notes = M.Notes.Notes(deck)
        notes.boards[2].strokes = (object(),)
        deck.boards[0].strokes = (object(),)
        browser = O.Browser(deck,notes)
        self.assertEqual(browser.pages("marks"),(0,))
        self.assertEqual(browser.pages("private"),(2,))
        self.assertEqual(browser.pages("steps"),())
        self.assertFalse(O.Browser(D.Deck(),notes).pages("private"))
        browser.edit()
        browser.choose(2)
        browser.choose(0)
        self.assertEqual(browser.draft,(2,0))
        self.assertEqual(deck.order,())
        browser.back()
        self.assertFalse(browser.editing or browser.history or browser.draft)
        browser.edit()
        browser.set_text("3,1")
        notes.goto(browser.apply("run"))
        self.assertEqual((notes.index,deck.index),(2,2))
        self.assertEqual(O.neighbor(notes,1),0)
        self.assertFalse(notes.goto(1))
        self.assertFalse(deck.goto(1))
        notes.goto(0)
        self.assertEqual(O.neighbor(deck,-1),2)
        self.assertEqual(notes.index,0)
        self.assertIsNone(O.neighbor(notes,1))
        other = O.Browser(deck,notes)
        other.locate(1)
        self.assertFalse(other.allowed)
        with self.assertRaises(ValueError):
            other.apply("jump")
        self.assertEqual(other.apply("release"),0)
        self.assertFalse(deck.order)
        self.assertTrue(deck.goto(1))
        with self.assertRaises(ValueError):
            other.apply("jump")

    def test_whiteboard_layout_lock(self):
        book = M.N.Notebook()
        for _ in range(8):
            book.insert()
        atlas = O.Browser(book,None)
        atlas.edit()
        atlas.set_text("7,6,8")
        book.goto(atlas.apply("run"))
        before = book.sheets,book.boards[:],book.index,book.revision
        for op in (book.insert,book.remove,lambda:book.reorder(-1)):
            with self.assertRaises(ValueError):
                op()
        self.assertEqual(before,(book.sheets,book.boards,book.index,book.revision))
        O.Browser(book,None).apply("release")
        book.insert()
        self.assertEqual(len(book),10)

    def test_navigation_stress(self):
        d = M.N.Notebook()
        for _ in range(99):
            d.insert()
        test = O.Browser(d,None)
        test.edit()
        rng = random.Random(378)
        for _ in range(6000):
            choice = rng.randrange(9)
            if choice==0:
                test.show(rng.choice(tuple(O.FILTERS)))
            if choice==1:
                test.turn(rng.choice((-1,1)))
            if choice==2:
                test.locate(rng.randrange(100))
            if choice in (3,4) and test.visible:
                test.choose(rng.choice(test.visible))
            if choice==5:
                test.shift(rng.choice((-1,1)))
            if choice==6:
                test.undo()
            if choice==7:
                test.slots = rng.randint(6,12)
                test.align()
            if choice==8 and test.kind=="list":
                test.remove()
            self.assertTrue(0<=test.page<test.count)
            self.assertTrue(test.selected in test.visible or not test.visible and test.selected is None)
            self.assertEqual(len(test.draft),len(set(test.draft)))
            self.assertLessEqual(len(test.history),32)
            self.assertEqual(d.order,())
            self.assertEqual(d.index,99)


class Export(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source,self.target = self.root/"source.pdf",self.root/"copy.pdf"
        self.source.write_bytes(fixture())
        self.pdf = D.Deck(self.source)
        self.order = (3,0,2)

    def copy(self,deck):
        task = D.Export(deck,self.target,order=self.order)
        self.assertEqual(task.order,self.order)
        for i in range(3):
            self.assertEqual(task.step(),i==2)
        copy = D.Deck(self.target)
        self.assertEqual(copy.sizes,tuple(deck.sizes[i] for i in self.order))
        self.assertEqual(self.source.read_bytes(),fixture())
        return copy

    def test_geometry_and_pixels(self):
        d = self.pdf
        d.boards[1].strokes = (M.I.Stroke("pen",0,.002,((.1,.2,.7),(.7,.3,.6))),)
        output = self.copy(d)
        self.assertTrue(d.dirty)
        red = [(20,20),(20,220),(220,100),(100,20)]
        for n,i in enumerate(self.order):
            self.assertEqual(raster(output,n)(*red[i]),(255,0,0))
            x,y = red[i]
            w,h = map(int,d.sizes[i])
            level = [round(t/axis*M.Steps.SCALE) for t,axis in zip((x-18,y-18,x+18,y+18),(w,h,w,h))]
            d.steps.pages[i].edit((M.Steps.Cover(*level),))
        copy = self.copy(M.Worksheet(d))
        for n,i in enumerate(self.order):
            self.assertGreater(min(raster(copy,n)(*red[i])),246)

    def test_notes_are_explicit(self):
        notes = M.Notes.Notes(self.pdf)
        notes.boards[2].strokes = (M.I.Stroke("pen",2,.01,((.11,.12,.2),(.32,.8,.6))),)
        with self.assertRaises(ValueError):
            D.Export(notes,self.target,order=self.order)
        self.copy(M.Notes.Handout(notes))
        self.assertTrue(notes.dirty)

    def test_invalid_and_cancel(self):
        self.target.write_bytes(b"old")
        for order in ((0,0),(1,4),(),(True,0),(1.5,),(-1,)):
            with self.assertRaises(ValueError):
                D.Export(self.pdf,self.target,order=order)
        with self.assertRaises(ValueError):
            D.Export(self.pdf,self.source,order=self.order)
        job = D.Export(self.pdf,self.target,order=self.order)
        self.assertFalse(job.step())
        job.cancel()
        self.assertEqual(self.target.read_bytes(),b"old")
        self.assertEqual(len(list(self.root.iterdir())),2)


if __name__=="__main__":
    unittest.main()
