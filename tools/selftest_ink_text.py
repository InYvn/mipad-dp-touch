"""Selection geometry, one-shot helper protocol and cancellation. No live recognition."""
import gc
import json
import math
from pathlib import Path
import random
import struct
import subprocess
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import MagicMock, patch

from probe_ink_text import marks, XIAOMI, ZH, HELLO, DIGITS, Text as T
import Quartz as Q


def packet(*lines,schema=1):
    return json.dumps({"schema":schema,"lines":lines}).encode()


def fragment(x,y,words,w=.16,h=.08):
    return {"box":[x,y,w,h],"choices":words}


def mark(*points,tool="pen"):
    return SimpleNamespace(tool=tool,points=tuple((x,y,math.nan) for x,y in points))


class Sample(unittest.TestCase):
    def test_upward_sheet_downward_buffer(self):
        sample = T.prepare((mark((.1,.9),(.9,.9),(.9,.1)),),(210,210))
        magic,w,h = struct.unpack(">4sHH",sample.request[:8])
        self.assertEqual((magic,w,h),(b"INK1",sample.width,sample.height))
        data = sample.request[8:]
        self.assertEqual(len(data),w*h)
        left_top = next(i for i,b in enumerate(data) if b<100)
        self.assertLess(left_top//w,h//2)
        self.assertLess(left_top%w,w//2)
        self.assertLess(min(data[w*(h//2):w*(h//2+1)]),25)
        self.assertEqual(min(data[w*(h//2):w*(h//2)+w//2]),255)
        gc.collect()
        for _ in range(50):
            bytearray(len(data))
        image = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(sample.picture))
        self.assertEqual(bytes(image),data)

    def test_only_pen(self):
        sample,size = marks(HELLO)
        skipped = (mark((0.,0.),(1.,1.),tool="marker"),SimpleNamespace(tool="box"),
                   SimpleNamespace(tool="laser"),SimpleNamespace(tool="ellipse"))
        out = T.prepare(skipped+sample,size)
        self.assertEqual(out.request,T.prepare(sample,size).request)
        self.assertEqual((out.skipped,out.strokes,out.thin),(4,len(HELLO),False))
        with self.assertRaises(ValueError):
            T.prepare(skipped,size)
        self.assertNotEqual(out.request,T.prepare(sample,size,thin=True).request)
        multi = T.prepare(*marks(ZH,XIAOMI,HELLO,DIGITS))
        self.assertTrue(multi.thin)

    def test_limits(self):
        good = mark((0.,0.),(.1,.9))
        for paths,size in [ ((),(1,1)),((good,),(1,0)),((good,),(math.inf,1)),
                ((good,)*1201,(1,1)),((mark((.1,math.nan)),),(5,5)),((good,mark((-.1,.1))), (2,2)),
                ((mark((.5,.7),(.5,.5)),),(600,400)),
                ((SimpleNamespace(tool="pen",points=good.points*30001),),(50,50)) ]:
            with self.assertRaises(ValueError):
                T.prepare(paths,size)
        rng = random.Random(7034)
        for _ in range(40):
            paths = (mark(*[(rng.random(),rng.random()) for _ in range(16)]),)
            sample = T.prepare(paths,(rng.randint(1,6000),rng.randint(1,6000)))
            self.assertLessEqual(sample.width*sample.height,4800000)
            self.assertLessEqual(max(sample.width,sample.height),3200)
            self.assertGreaterEqual(min(sample.width,sample.height),32)
            self.assertLess(min(sample.request[8:]),90)

    def test_long_selection(self):
        row = mark(*((i/59999,(math.sin(i/19)+1)/2) for i in range(60000)))
        sample = T.prepare((row,),(1950,1000))
        self.assertTrue(sample.picture)
        self.assertEqual(sample.strokes,1)


class Results(unittest.TestCase):
    def test_missing_strokes(self):
        sample = T.prepare(*marks(HELLO,DIGITS))
        first = T.Result(T.decode(packet(fragment(0,.5,["HELLO"],1,.5))))
        self.assertEqual(len(first.outside(sample)),len(DIGITS))
        both = T.Result(T.decode(packet(fragment(0,0,["both"],1,1))))
        self.assertFalse(both.outside(sample))

    def test_edit_order(self):
        a = fragment(.03,.719,["左","右","左"])
        b = fragment(.47,.733,["Hello   1","Hello 2"])
        c = fragment(.02,.51,["下一行\u202e 1","  "])
        out = T.Result(T.decode(packet(c,b,a)))
        self.assertEqual(out.text(),"左 Hello 1\n下一行 1")
        self.assertEqual(out.parts[0].candidates,("左","右"))
        out.select(0,1)
        out.select(1,1)
        out.select(2,1)
        out.select(-1,0)
        self.assertEqual(out.text(),"右 Hello 2\n下一行 1")
        self.assertEqual(T.Result(T.decode(packet())).text(),"")

    def test_bounded(self):
        line = fragment(.8,.8,["一"])
        for raw in [b"",None,b"null",b"\xff",b'{"schema":1}',packet(schema=True),
                packet({}),packet(line,schema=2),packet(*(line,)*161),
                packet(*(fragment(0,0,["a"*1024]),)*16),b"0"*196609,
                *(packet(fragment(x,y,values)) for x,y,values in (
                    (.99,.08,["ab"]),(-.1,.03,["a"]),(.08,math.nan,["a"]),(True,.03,["b"]),
                    (.3,0,[1]),(.2,.2,[]),(.2,.2,"a"),(.2,.2,["c"*1025]),(.2,.2,["a"]*4)))]:
            with self.assertRaises(ValueError):
                T.decode(raw)


class Worker(unittest.TestCase):
    def setUp(self):
        self.task = T.Worker(b"INK1private","zh")
        path = patch.object(T,"binary",return_value=Path(__file__).resolve())
        self.addCleanup(path.stop)
        path.start()

    def launch(self,proc):
        with patch.object(subprocess,"Popen",return_value=proc) as spawn:
            self.task.run()
            self.assertEqual(spawn.call_args.args[0],[str(Path(__file__).resolve()),"zh"])
            self.assertNotIn("private",str(spawn.call_args))
            self.assertTrue(self.task.done.is_set())
            self.assertIsNone(self.task._request)
            self.assertIsNone(self.task._proc)

    def test_success(self):
        proc = MagicMock(returncode=0)
        proc.communicate.return_value = packet(fragment(.1,.1,["OK"])),None
        self.launch(proc)
        proc.communicate.assert_called_once_with(b"INK1private",timeout=T.LIMIT)
        self.assertEqual(self.task.result.text(),"OK")
        self.task.cancel()
        self.assertIsNone(self.task.result)
        with self.assertRaises(ValueError):
            T.Worker(b"","fr")

    def test_timeout(self):
        proc = MagicMock()
        proc.communicate.side_effect = [subprocess.TimeoutExpired("a",1),(b"",None)]
        self.launch(proc)
        proc.kill.assert_called_once()
        self.assertIn("超时",self.task.error)

    def test_cancel(self):
        self.task.cancel()
        with patch.object(subprocess,"Popen") as spawn:
            self.task.run()
            spawn.assert_not_called()
        self.assertIsNone(self.task.result)
        task = T.Worker(b"test","en")
        running,stop = threading.Event(),threading.Event()
        def hold(*a,**kw):
            running.set()
            self.assertTrue(stop.wait(4))
            return packet(fragment(.1,.2,["late"])),None
        proc = MagicMock(returncode=0)
        proc.communicate.side_effect = hold
        proc.kill.side_effect = stop.set
        with patch.object(subprocess,"Popen",return_value=proc):
            task.start()
            self.assertTrue(running.wait(4))
            task.cancel()
            self.assertTrue(task.done.wait(4))
        proc.kill.assert_called_once()
        self.assertIsNone(task.result)

    def test_bad_output(self):
        proc = MagicMock(returncode=0)
        proc.communicate.return_value = b"private",None
        self.launch(proc)
        self.assertNotIn("private",self.task.error)
        self.assertTrue(self.task.error)


@unittest.skipUnless(T.binary().is_file(),"run bash tools/native/build-ink-text.sh for the helper checks")
class Protocol(unittest.TestCase):
    def test_malformed(self):
        exe = str(T.binary())
        self.assertEqual(subprocess.run([exe,"selftest"]).returncode,0)
        for head in (b"NOPE",b"INK1",b"INK1"+bytes(4),struct.pack(">4sHH",b"INK1",3200,3200),
                     struct.pack(">4sHH",b"INK1",40,40)+bytes(1601)):
            result = subprocess.run([exe,"zh"],input=head,capture_output=True,timeout=4)
            self.assertEqual((result.returncode,result.stdout,result.stderr),(2,b"",b""))
        for arg in (b"\xff","zh-Hans","--help",""):
            result = subprocess.run([exe,arg],input=b"",capture_output=True,timeout=4)
            self.assertEqual(result.returncode,2)


if __name__=="__main__":
    unittest.main()
