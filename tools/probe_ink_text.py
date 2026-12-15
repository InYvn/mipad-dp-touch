#!/usr/bin/env python3
"""Local Vision probes made entirely of synthetic pen strokes. No external images."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import argparse
import random
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import dptouch_ink_text as Text

HELLO = (
 ((5,1),(5,24)),((5,12),(20,12)),((20,1),(20,24)),
 ((30,1),(30,24)),((30,1),(43,1)),((30,12),(41,12)),((30,24),(43,24)),
 ((50,1),(50,24),(63,24)),((70,1),(70,24),(83,24)),
 ((96,1),(92,2),(89,7),(89,19),(94,24),(102,24),(106,18),(106,7),(102,1),(96,1)))
DIGITS = (
 ((3,6),(10,1),(10,24)),
 ((19,6),(22,2),(26,1),(31,2),(33,5),(32,10),(19,24),(33,24)),
 ((40,4),(45,1),(50,1),(53,4),(52,8),(46,12),(51,12),(54,15),(54,20),(51,23),(46,24),(40,22)),
 ((74,24),(74,1),(60,17),(79,17)),
 ((100,1),(86,1),(86,12),(92,10),(97,12),(100,16),(99,21),(94,24),(89,24),(85,22)))
ZH = (
 ((2,7),(2,19)),((2,7),(22,7),(22,19)),((2,17),(22,17)),((12,1),(12,25)),
 ((28,2),(28,24)),((28,2),(48,2),(48,24)),((32,6),(44,6)),((38,6),(38,18)),
 ((33,12),(43,12)),((32,18),(44,18)),((41,14),(43,16)),((28,23),(48,23)))
XIAOMI = (
 ((13,1),(13,22),(11,24),(7,23)),((6,8),(4,13),(1,17)),((19,8),(22,12),(25,17)),
 ((31,3),(35,8)),((47,3),(43,8)),((28,11),(51,11)),((39,0),(39,25)),
 ((38,11),(35,16),(31,20),(27,22)),((40,11),(45,18),(51,22)))
SAMPLES = (("HELLO",HELLO,"en"),("12345",DIGITS,"en"),("中国",ZH,"zh"),("小米",XIAOMI,"zh"))


def marks(*rows):
    width = max(x for paths in rows for path in paths for x,_ in path)+8
    height = len(rows)*36+5
    strokes = tuple(SimpleNamespace(tool="pen",points=tuple(((x+3)/width,
                    1-(y+4+36*j)/height,.76) for x,y in path))
                    for j,paths in enumerate(rows) for path in paths)
    return strokes,(width,height)


def variations():
    rng = random.Random(1177)
    # Individually perturb each polyline, slant and character spacing. Not an
    # accuracy benchmark: the underlying hand-authored vector shapes are fixed.
    for noise in (.25,.6,1.):
        for thin in (False,True):
            scores = [0]*4
            for attempt in range(10):
                rows = []
                for wanted,paths,_ in SAMPLES:
                    slant = rng.uniform(-.14,.14)
                    scale = rng.uniform(.91,1.09)
                    def jitter():
                        return rng.uniform(-noise,noise)
                    rows.append(tuple(tuple((x*scale+(y-11)*slant+jitter(),y+jitter())
                                            for x,y in path) for path in paths))
                item = Text.prepare(*marks(*rows),thin=thin)
                work = Text.Worker(item.request,"zh")
                work.run()
                assert not work.error,work.error
                actual = work.result.text().replace(" ","").splitlines()
                for index,(word,_,_) in enumerate(SAMPLES):
                    scores[index] += int(word in actual)
            print("jitter",noise,"thin",thin,"out of 10",scores,flush=True)


def probe(exe,compare=False,matrix=False,perturb=False):
    correct = 0
    with patch.object(Text,"binary",return_value=exe):
        if perturb:
            return variations()
        if matrix:
            for em in (32,48,64,80,96,112,144,176):
                for thin in (True,False):
                    group = []
                    for rows in ((ZH,),(XIAOMI,),(ZH,XIAOMI,HELLO,DIGITS),(HELLO,DIGITS)):
                        sample = Text.prepare(*marks(*rows),thin=thin,em=em)
                        job = Text.Worker(sample.request,"en" if rows[0] is HELLO else "zh")
                        job.run()
                        assert not job.error,job.error
                        group.append(job.result.text().replace("\n","/"))
                    print(em,"fine" if thin else "bold",*map(repr,group),flush=True)
            return
        if compare:
            for rows in ((ZH,),(ZH,XIAOMI),(ZH,XIAOMI,HELLO,DIGITS),(HELLO,DIGITS)):
                for thin in (False,True):
                    item = Text.prepare(*marks(*rows),thin=thin)
                    work = Text.Worker(item.request,"en" if rows[0] is HELLO else "zh")
                    work.run()
                    if work.error:
                        raise AssertionError(work.error)
                    print("thin",thin,repr(work.result.text()),
                          [p.candidates for p in work.result.parts],item.width,item.height,flush=True)
            return
        for wanted,lines,key in SAMPLES:
            item = Text.prepare(*marks(lines))
            work = Text.Worker(item.request,key)
            work.run()
            if work.error:
                raise AssertionError(work.error)
            actual = work.result.text()
            print(wanted,"=>",actual,[p.candidates for p in work.result.parts],item.width,item.height,flush=True)
            correct += int(wanted==actual)
    assert correct>=2,correct


if __name__=="__main__":
    parse = argparse.ArgumentParser()
    parse.add_argument("--helper",type=Path,default=Text.binary())
    parse.add_argument("--compare",action="store_true")
    parse.add_argument("--matrix",action="store_true")
    parse.add_argument("--perturb",action="store_true")
    args = parse.parse_args()
    probe(args.helper.resolve(),args.compare,args.matrix,args.perturb)
