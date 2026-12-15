"""Portable .mdpink ink and .mdpboard pages. No screenshot, PDF body or path.

One UTF-8 JSON array per line. A tiny header binds a draft to the PDF bytes
or to an overlay's aspect ratio. Read incrementally, validate into new boards
and let the owner swap them only after the user accepts the replacement.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import stat
from . import _ink as I

EXT = "mdpink"
MAX_BYTES = 8 * 1024 * 1024
MAX_LINE = 190_000
MAX_PAGES = 500
MAX_POINTS = 240_000
MAX_STROKES = 10_000
SCALE = 1_000_000
VALID = {"pen","marker",*I.SHAPES}
HEADER = ("MipadDPTouch.ink",1)
INVALID = "笔迹文件不完整或不受支持，原有批注已保留。"


def overlay(size):
    return ("overlay",1,round(size[0]/size[1]*SCALE))


def document(data,count):
    return ("pdf",count,hashlib.sha256(data).hexdigest())


def _line(row):
    return (json.dumps(row,allow_nan=False,separators=(",",":"))+"\n").encode("ascii")


def encode(surface,boards):
    if len(boards) != surface[1]:
        raise ValueError(INVALID)
    out = bytearray(_line([*HEADER,*surface]))
    n,points = 0,0
    for index,board in enumerate(boards):
        for s in board.strokes:
            n += 1
            points += len(s.points)
            if n > MAX_STROKES or points > MAX_POINTS:
                raise ValueError("笔迹过多，请适当清理后再保存。")
            samples = [[round(x*SCALE),round(y*SCALE),round(p*SCALE)] for x,y,p in s.points]
            row = _line([index,s.tool,s.color,s.weight,samples])
            if len(row)>MAX_LINE:
                raise ValueError("有一笔过长，无法保存。")
            out.extend(row)
    if not n and surface[0]!="board":
        raise ValueError("请先写下需要保存的批注。")
    # A truncated file must not look like a valid shorter set of marks.
    out.extend(_line(["end",n,hashlib.sha256(out).hexdigest()]))
    if len(out)>MAX_BYTES:
        raise ValueError("笔迹文件过大，请分段保存。")
    return bytes(out)


def _array(raw):
    if not raw.endswith(b"\n") or len(raw)>MAX_LINE:
        raise ValueError(INVALID)
    try:
        row = json.loads(raw.decode("ascii"))
    except (UnicodeError,ValueError,RecursionError) as exc:
        raise ValueError(INVALID) from exc
    if type(row) is not list:
        raise ValueError(INVALID)
    return row


def _check(row,expected):
    if (len(row)!=5 or tuple(row[:2])!=HEADER or type(row[1]) is not int
            or type(row[3]) is not int or not 1<=row[3]<=MAX_PAGES):
        raise ValueError(INVALID)
    kind,count,identity = row[2:]
    if kind!=expected[0]:
        raise ValueError("文件类型不符，请在原工具中打开。")
    if kind=="pdf":
        if count!=expected[1] or identity!=expected[2]:
            raise ValueError("这份笔迹属于另一份 PDF，请先打开保存时使用的原稿。")
    elif kind=="board":
        if type(identity) is not str or (count,identity)!=expected[1:]:
            raise ValueError("白板纸张信息有误。")
    elif (kind!="overlay" or count!=1 or type(identity) is not int or
          abs(identity-expected[2]) > max(1,expected[2]//200)):
        raise ValueError("平板画面比例不同，请恢复保存时的方向和显示档位。")


def _decode(stream,surface):
    header = stream.readline(1024)
    _check(_array(header),surface)
    digest = hashlib.sha256(header)
    per_page = [[] for _ in range(surface[1])]
    counts = [0]*len(per_page)
    total = n = 0
    size = len(header)
    while True:
        raw = stream.readline(MAX_LINE+1)
        size += len(raw)
        if size>MAX_BYTES:
            raise ValueError(INVALID)
        row = _array(raw)
        if row and row[0]=="end":
            if ((not n and surface[0]!="board") or len(row)!=3 or type(row[1]) is not int or row[1]!=n
                    or row[2]!=digest.hexdigest() or stream.read(1)):
                raise ValueError(INVALID)
            break
        digest.update(raw)
        n += 1
        if len(row)!=5 or n>MAX_STROKES:
            raise ValueError(INVALID)
        index,tool,rgb,weight,samples = row
        if (type(index) is not int or not 0<=index<len(per_page)
                or type(tool) is not str or tool not in VALID
                or type(rgb) is not int or not 0<=rgb<=0xFFFFFF
                or type(weight) not in (int,float) or not 0<weight<=8 or not math.isfinite(weight)
                or type(samples) is not list or not 1<=len(samples)<=(2 if tool in I.SHAPES else 6000)):
            raise ValueError(INVALID)
        total += len(samples)
        counts[index] += len(samples)
        if (total>MAX_POINTS or counts[index]>I.POINT_LIMIT
                or len(per_page[index])>=I.STROKE_LIMIT):
            raise ValueError(INVALID)
        points = []
        for pt in samples:
            if (type(pt) is not list or len(pt)!=3
                    or any(type(v) is not int or not 0<=v<=SCALE for v in pt)):
                raise ValueError(INVALID)
            points.append((pt[0]/SCALE,pt[1]/SCALE,pt[2]/SCALE))
        per_page[index].append(I.Stroke(tool,rgb,weight,tuple(points)))
    boards = [I.Board() for _ in per_page]
    for board,marks in zip(boards,per_page):
        board.strokes = tuple(marks)
    return boards


def board_pages(stream,parse_paper):
    """Read paper types before allocating pages. Validate all ink and the digest."""
    row = _array(stream.readline(1024))
    if (len(row)!=5 or row[2]!="board" or type(row[3]) is not int
            or not 1<=row[3]<=MAX_PAGES or type(row[4]) is not str):
        raise ValueError("请选择可编辑的双屏白板文件。")
    paper = parse_paper(row[3],row[4])
    stream.seek(0)
    return paper,_decode(stream,tuple(row[2:]))


def load(path,surface):
    path = Path(path)
    if not path.is_file() or path.suffix.lower()!="."+EXT:
        raise ValueError("请选择本地 .mdpink 文件。")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=MAX_BYTES:
            raise ValueError("请选择小于 8 MB 的笔迹文件。")
        return _decode(stream,surface)
