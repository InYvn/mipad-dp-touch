#!/usr/bin/env python3
"""Original editable companion to the coastal PDF, drawn entirely as ink."""
from pathlib import Path
import argparse
import math
import tempfile

from preview_test_support import ROOT,plugin
from make_whiteboard_example import BLUE,JADE,CORAL,GOLD,INK,GLYPHS


OUT = ROOT/"assets/plugin-previews/沿海笔记.mdpnotes"


def lesson(mod,source):
    doc = mod.Notes.Notes(source)
    w,h = doc.sizes[0]
    assert len(doc)==3 and (w,h)==(1024,768)
    def line(points,color=INK,width=6,tool="pen"):
        samples = tuple((x/w,1-y/h,.65) for x,y in points)
        assert all(0<x<1 and 0<y<1 for x,y,_ in samples)
        doc.board.strokes += (mod.I.Stroke(tool,color,width/h,samples),)

    def digit(n,x,y,s,color):
        for stroke in GLYPHS[str(n)]:
            line([(x+a*s/10,y+b*s/10) for a,b in stroke],color,s*.093)

    def boat(x,y,scale):
        def part(points,color=INK):
            line([(x+a*scale,y+b*scale) for a,b in points],color,max(4,scale*6))
        part([(10,156),(216,150),(185,186),(46,191),(10,156)])
        part([(122,147),(116,-8)])
        part([(106,16),(20,137),(108,133),(106,16)],JADE)
        part([(130,33),(197,129),(135,131),(130,33)],CORAL)
        part([(116,-9),(95,-11),(70,2),(114,8)],CORAL)
        part([(34,165),(50,179),(143,173)],BLUE)

    def waves(x,y,width,n=6):
        for i in range(n):
            dx = i*width/n
            line([(x+dx+a*width/n/12,y+math.sin(a/12*math.tau)*8) for a in range(12)],JADE,5)

    def arrow(a,b):
        line((a,b),CORAL,7,"arrow")

    # Handwritten 帆船 × 2 and two independently erasable sketches.
    line([(138,167),(423,166)],GOLD,20,"marker")
    for points in ([(146,156),(146,104),(194,100),(195,150),(188,147)],
                   [(170,77),(169,190)],[(201,184),(219,161),(223,114),(222,86),
                    (258,84),(260,157),(264,175),(279,180),(286,162)],[(233,121),(246,137)],
                   [(319,101),(332,81)],[(319,99),(318,154),(302,187)],
                   [(318,103),(354,99),(353,181),(343,177)],[(330,116),(340,126)],
                   [(303,141),(364,137)],[(330,151),(338,164)],
                   [(363,128),(377,112),(381,86)],[(388,89),(400,87),(406,114),(420,124)],
                   [(370,181),(370,143),(411,141),(408,179),(370,181)]):
        line(points)
    digit("×",464,75,104,CORAL)
    digit(2,591,81,102,BLUE)
    line([(544,49),(701,220)],BLUE,4.5,"ellipse")
    boat(150,327,1.15)
    boat(614,396,.82)
    arrow((483,309),(393,370))
    arrow((540,333),(617,410))
    waves(112,598,800)
    waves(198,643,488,4)

    # Route diagram, marking a stop on the second page.
    doc.goto(1)
    for i,(x,y) in enumerate(((207,314),(504,395),(810,262)),1):
        line([(x-63,y-63),(x+63,y+63)],BLUE,6,"ellipse")
        digit(i,x-21,y-33,64,BLUE)
    arrow((281,339),(419,381))
    arrow((575,369),(728,291))
    line([(710,167),(915,355)],CORAL,7,"ellipse")
    line([(748,149),(777,121),(792,140),(805,94)],CORAL,6)
    waves(126,542,781)
    waves(350,598,412,4)

    # Two postcard choices. The check mark is a separate, movable stroke.
    doc.goto(2)
    for x in (121,565):
        line([(x,142),(x+363,492)],INK,5,"box")
    boat(204,226,.92)
    waves(153,435,315,4)
    line([(686,438),(705,277),(786,277),(809,438),(686,438)],INK,7)
    for y in (305,316,367,378):
        line([(704-(y-300)*.08,y),(784+(y-300)*.12,y-4)],CORAL,9)
    line([(691,274),(691,237),(798,237),(798,274),(691,274)],INK)
    line([(682,235),(744,185),(809,235),(682,235)],CORAL)
    line([(148,545),(211,608),(405,545)],0xD5D9E1,7)
    line([(639,581),(715,631),(863,523)],JADE,15)
    doc.goto(0)
    return doc


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    p.add_argument("--pdf",type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as root:
        mod = plugin("touchstage",root)
        pdf = mod.D.Deck()
        doc = lesson(mod,pdf)
        if args.check:
            if mod.T.Draft.encode(doc.surface,doc.boards)!=OUT.read_bytes():
                raise ValueError("The note sample and practice PDF must match")
        else:
            doc.save(OUT)
        saved = mod.Notes.Notes.load(pdf,OUT)
        if args.pdf:
            if args.pdf.exists():
                raise FileExistsError(args.pdf)
            job = mod.D.Export(mod.Notes.Handout(saved),args.pdf)
            while not job.step():
                pass
        print(len(saved),"pages,",[len(b.strokes) for b in saved.boards],"strokes,",OUT.stat().st_size,"bytes")


if __name__=="__main__":
    main()
