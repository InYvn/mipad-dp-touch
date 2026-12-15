#!/usr/bin/env python3
"""Generate an editable review sheet and sample report using the original poster."""
import argparse
from pathlib import Path
import tempfile

from preview_test_support import plugin


def exercise(m):
    session = m.P.Session(m.S.practice_pair())
    book = m.Rv.Book(m.Rv.key(session.docs))
    rows = ((0,(401,683,270,128),0,"海报上的日期顺延了一天。请先和摊主确认，再更新报名页面。"),
            (0,(32,151,329,72),1,"入口地图仍然标着北侧草坪，请同步换成南侧草坪。"),
            (0,(413,458,225,176),2,"落日的颜色已和日期统一，保留改稿。"),
            (1,(32,340,420,102),2,"手缝书开场时间已改到下午一点半，给午间布展留出半小时。"))
    for page,(x,y,w,h),status,note in rows:
        book.insert(session.order.paired(page,page),(x/700,y/900,w/700,h/900))
        book.update(status=status,note=note)
    return session.docs,book


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=Path("build/proof-report"))
    folder = p.parse_args().out
    folder.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as root:
        m = plugin("touchproof",root)
        docs,book = exercise(m)
        draft,pdf = folder/"山间校对.mdpproof",folder/"山间校对.pdf"
        m.report.save_draft(draft,docs,book.snapshot())
        data = m.Rv.read(draft,book.identity)
        assert book.snapshot()==data
        job = m.report.Export(pdf,docs,data)
        while not job.step():
            pass
        print("PASS four paired review items /",job.total,"pages /",pdf.stat().st_size,"bytes")


if __name__=="__main__":
    main()
