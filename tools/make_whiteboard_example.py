#!/usr/bin/env python3
"""Build an original three-page editable geometry lesson with real pen strokes.

Run after package_dp_plugins.py --refresh. The demo contains no embedded
background images or glyph assets. Each numeral and shape can be erased.
"""
import argparse
from pathlib import Path
import tempfile

from preview_test_support import ROOT, plugin


OUT = ROOT/"assets/plugin-previews/勾股练习.mdpboard"
BLUE,JADE,CORAL,GOLD = 0x255FE4,0x008B72,0xD94B37,0xFFCC32
INK,CHALK,MINT,SKY = 0x1D3046,0xF7F4E8,0x72DFC1,0x73BCFF

# Each stroke has a rounded cap. Spaces and superscripts preserve the loose
# rhythm of the hand-drawn digits at the notebook's native 1280 × 720 size.
GLYPHS = {
    "1":[[(1,2),(3.2,0),(3,10)],[(1,10),(5,10)]],
    "2":[[(0,2),(.7,.7),(2.2,0),(4.3,.2),(5.7,1.5),(5.6,3.4),(4.7,5),
          (.1,9.7),(5.9,9.6)]],
    "3":[[(0,.5),(5.4,0),(2.2,4.3),(4,4.2),(5.7,5.2),(6,7.2),
          (5.1,9),(3.6,9.9),(1.2,9.8),(-.1,8.8)]],
    "4":[[(4.6,0),(0,6.8),(6.6,6.6)],[(4.7,1.2),(4.6,10)]],
    "5":[[(5.9,.1),(.8,.3),(.4,4.6),(2.4,4),(4.4,4.3),(5.8,5.7),
          (5.8,7.6),(4.8,9.2),(2.8,10),(.9,9.7),(0,8.7)]],
    "6":[[(5,.1),(3,.9),(1.4,2.7),(.3,5.3),(0,7.1),(.8,9),(2.6,10),(4.4,9.6),
          (5.9,8),(5.6,5.9),(4.5,4.7),(2.5,4.4),(.7,5.6),(.1,6.7)]],
    "7":[[(.1,.5),(6,0),(3,5.1),(1.2,10)],[(1.4,4.5),(5.3,4.2)]],
    "9":[[(5.6,4.2),(4.3,5.3),(2.5,5.8),(.9,5.3),(0,3.4),(.5,1.6),(2,.4),
          (3.8,.1),(5.5,1.3),(5.9,3.8),(5.4,6.3),(4,8.4),(1.7,10)]],
    "c":[[(5.7,4.1),(4.4,3.1),(2.7,3.3),(1,4.8),(.2,7.2),(.8,9.1),
          (2.6,9.9),(4.1,9.7),(5.9,8.4)]],
    "=":[[(0,4.5),(6.3,4.3)],[(0,7.3),(6.3,7.2)]],
    "+":[[(0,5.6),(6,5.5)],[(3.1,2.6),(3,8.7)]],
    "-":[[(0,5.6),(6,5.5)]],
    "×":[[(.2,2.7),(5.8,8.7)],[(6,2.6),(0,8.8)]],
    "?":[[(0,2),(.7,.6),(2.2,.1),(4.3,.2),(5.7,1.5),(5.6,3.4),(3.1,5.9),
          (3,6.9)],[(3,9.6),(3,9.7)]],
}


def lesson(mod):
    book = mod.N.Notebook()
    def stroke(points,color,width=6,tool="pen"):
        samples = tuple((x/1280,1-y/720,.6) for x,y in points)
        assert all(0<=x<=1 and 0<=y<=1 for x,y,_ in samples)
        book.board.strokes += (mod.I.Stroke(tool,color,width/720,samples),)

    def label(x,y,text,color,height=58):
        for char in text:
            size = height*(.55 if char=="²" else 1)
            if char!=" ":
                for line in GLYPHS["2" if char=="²" else char]:
                    stroke([(x+size*a/10,y+size*b/10-(height*.15 if char=="²" else 0))
                            for a,b in line],color,max(size*.093,3))
            x += size*(.45 if char==" " else .94)

    def triangle(left,right,top,bottom,base,rise):
        stroke([(left,bottom),(right,bottom)],BLUE,8)
        stroke([(right,bottom),(right,top)],JADE,8)
        stroke([(left,bottom),(right,top)],CORAL,8)
        stroke([(right-38,bottom),(right-38,bottom-38),(right,bottom-38)],INK,4)
        label((left+right)/2-20*len(base),bottom+30,base,BLUE,52)
        label(right+23,(top+bottom)/2-27,rise,JADE,52)
        label((left+right)/2-62,(top+bottom)/2-95,"c",CORAL,60)

    triangle(120,600,160,520,"4","3")
    label(738,133,"c² = 3² + 4²",INK,52)
    label(838,260,"= 9 + 16",INK,52)
    label(838,365,"= 25",INK,52)
    stroke([(732,556),(1025,544)],GOLD,66,"marker")
    label(758,497,"c = 5",CORAL,71)

    book.insert()
    book.style(paper="b")
    stroke([(130,115),(620,605)],CHALK,6,"box")
    stroke([(340,115),(620,325),(410,605),(130,395),(340,115)],MINT,8)
    for x,y,n,col in ((214,48,"3",SKY),(460,48,"4",GOLD),(47,460,"3",SKY),(47,215,"4",GOLD)):
        label(x,y,n,col,43)
    for x,y,dx,dy in ((130,115,1,1),(620,115,-1,1),(620,605,-1,-1),(130,605,1,-1)):
        stroke([(x+dx*24,y),(x+dx*24,y+dy*24),(x,y+dy*24)],CHALK,3.4)
    label(326,301,"c²",MINT,86)
    label(751,158,"7² - 4 × 6",CHALK,55)
    label(751,285,"= 25",CHALK,55)
    label(749,440,"c = 5",MINT,72)
    stroke([(740,546),(1080,536)],GOLD,6)

    book.insert()
    book.style(paper="d")
    triangle(120,600,260,460,"12","5")
    label(786,120,"c = ?",INK,69)
    stroke([(768,214),(1086,207)],GOLD,6)
    book.goto(0)
    return book


def main():
    argv = argparse.ArgumentParser()
    argv.add_argument("--pdf",type=Path,help="Also export to a new, disposable PDF for visual checking")
    argv.add_argument("--check",action="store_true")
    args = argv.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        mod = plugin("touchstage",tmp)
        book = lesson(mod)
        if args.check:
            if mod.T.Draft.encode(book.surface,book.boards)!=OUT.read_bytes():
                raise ValueError("Regenerate the editable notebook")
        else:
            book.save(OUT)
        saved = mod.N.Notebook.load(OUT)
        if args.pdf:
            if args.pdf.exists():
                raise FileExistsError(args.pdf)
            job = mod.D.Export(saved,args.pdf)
            while not job.step():
                pass
        print(len(saved),"pages,",[len(b.strokes) for b in saved.boards],"strokes,",OUT.stat().st_size,"bytes")


if __name__=="__main__":
    main()
