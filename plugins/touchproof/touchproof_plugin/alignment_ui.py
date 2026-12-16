"""A reversible, solo-only spread editor. Neither output window sees a draft."""
import time

import AppKit as A
import objc

from . import _chrome as C
from . import alignment as M
from . import choose
from . import pair as P

R,text,rgb,box = C.R,C.text,C.rgb,C.box
PURPLE = 0x7445A2
GRAY = 0x8993A5
LEFT = 232
MAX_ROWS = 14
TONE = (0x08785D,0xA56006,0xB4482D,0x375EA4,PURPLE)
DARK = (0x69DCB4,0xF2CA71,0xFFA083,0x99C4FF,0xD2A6FF)


def tint(status):
    return rgb((DARK if C.dark() else TONE)[status])


def _number(i):
    return str(i+1) if i is not None else "—"


class MDPProofSpread(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        if not getattr(self,"info",None):
            return
        pair,status,selected = self.info
        w,h = self.bounds().size
        toned = tint(status)
        if self.isHighlighted() or selected:
            box(R(1,1,w-2,h-2),7,rgb(PURPLE,.28 if C.dark() else .12),
                tint(M.MANUAL) if selected else None)
        elif status in (M.ONLY_A,M.ONLY_B,M.UNSURE):
            box(R(1,1,w-2,h-2),7,toned.colorWithAlphaComponent_(.075))
        for i,n in enumerate(pair):
            text(_number(n),R(4+i*60,0,52,h),13,align="center",mono=True,bold=selected)
        text(M.LABELS[status],R(w-80,0,74,h),12.5,bold=True,color=toned,align="center")


def slots(w,h):
    yield "undo",w-149,h-49,62,"撤销","撤回一次配页编辑"
    yield "redo",w-82,h-49,64,"重做","恢复已撤销的编辑"
    yield "prev",16,60,54,"上组","上一组"
    yield "next",75,60,54,"下组","下一组"
    yield "gap",135,60,92,"找增删","跳到下一组只在一版出现的页面"
    yield "unsure",241,60,112,"找待核对","跳到下一组相似或空白的页面"
    yield "link",360,60,99,"指定配页…","输入两个页码来指定对应关系"
    yield "split",466,60,67,"拆开","把选中的一组拆成仅 A 和仅 B"
    yield "reset",w-149,60,132,"用自动建议","丢弃手动调整并重新预览自动建议，可以撤销"
    yield "cancel",w-225,12,84,"取消","取消预览，保留当前配对"
    yield "apply",w-135,12,118,"采用配页","采用上方配对并转到当前组，不修改文件"


def install(view,controller,cls):
    for key,x,y,w,title,tip in slots(*view.bounds().size):
        tag = "m_"+key
        button = C.button(cls,view,controller,(x,y,w,34),tag,title,tip=tip,accent=PURPLE,
                          style="primary" if key=="apply" else "plain")
        button.setHidden_(True)
        view.controls[tag] = button
    for i in range(MAX_ROWS):
        tag = f"m_row{i}"
        b = C.button(MDPProofSpread,view,controller,(16,104,210,34),tag,"查看配页")
        b.info = None
        b.setHidden_(True)
        view.controls[tag] = b


def clear(view):
    for k,b in view.controls.items():
        if k.startswith("m_"):
            b.setHidden_(True)
            if k.startswith("m_row") and getattr(b,"info",None):
                b.info = None
                b.setToolTip_(None)
                b.setAccessibilityLabel_("查看配页")


def capacity(height):
    return min(MAX_ROWS,max(1,int((height-201)//34)))


def navigate(c,step):
    job = c.alignment
    if not job or not job.ready or c.choosing:
        return
    pos = P.clamp(job.selected+step,0,len(job.rows)-1)
    if pos!=job.selected:
        job.selected = pos
        c.note = ""
        c.refresh()


def update(view,controller):
    job = controller.alignment
    w,h = view.bounds().size
    for key,b in view.controls.items():
        if not key.startswith("m_") or key.startswith("m_row"):
            b.setHidden_(True)
    if job.ready:
        complete,missingA,missingB,unsure = job.summary
        allowed = dict(prev=job.selected>0,next=job.selected+1<len(job.rows),gap=missingA+missingB,
                       unsure=unsure,split=None not in job.rows[job.selected],undo=job.past,redo=job.future,
                       reset=job.manual or job.rows!=job.initial,apply=complete)
        count = capacity(h)
        base = min(max(0,job.selected-count//2),max(0,len(job.rows)-count))
        for i,row in enumerate(job.rows[base:base+count]):
            b = view.controls[f"m_row{i}"]
            b.position = base+i
            state = job.status(row)
            b.info = row,state,base+i==job.selected
            desc = f"第 {base+i+1} 组，A {_number(row[0])}，B {_number(row[1])}，{M.LABELS[state]}"
            b.setToolTip_(desc)
            b.setAccessibilityLabel_(desc)
            b.setAccessibilityValue_("已选中" if base+i==job.selected else "")
            b.setFrame_(R(16,h-126-i*34,210,34))
            b.setHidden_(False)
            b.setNeedsDisplay_(True)
    else:
        allowed = {}
    for key,x,y,width,_,_ in slots(w,h):
        b = view.controls["m_"+key]
        b.setHidden_(not job.ready and key!="cancel")
        b.setFrame_(R(x,y,width,34))
        C.state(b,enabled=not b.isHidden() and bool(allowed.get(key,True)))
    view.setNeedsDisplay_(True)


def _paper(ctx,job,side,index,area):
    x,y,w,h = area
    doc = job.docs[side]
    accent = tint(M.ONLY_B if side else M.ONLY_A)
    text("B" if side else "A",R(x+2,y+h+4,22,26),14,bold=True,color=accent)
    text(doc.title,R(x+24,y+h+4,w-94,26),12.5,bold=True)
    text(_number(index)+" / "+str(job.counts[side]),R(x+w-72,y+h+4,72,26),
         12,bold=True,color=accent,align="right",mono=True)
    box(R(*area),10,rgb(GRAY,.09))
    if index is None:
        text("没有对应页",R(x,y+h/2-18,w,36),14,bold=True,color=A.NSColor.secondaryLabelColor(),
             align="center")
    else:
        frame = P.fit(doc.sizes[index],(x+10,y+10,w-20,h-20))
        box(R(frame[0]-1,frame[1]-1,frame[2]+2,frame[3]+2),1,rgb(GRAY,.4))
        doc.draw(ctx,index,frame)


def draw(view,controller):
    w,h = view.bounds().size
    job = controller.alignment
    dim = A.NSColor.secondaryLabelColor()
    text("内容配页",R(19,h-51,132,39),21,bold=True)
    if not job.ready:
        caption = "正在逐页生成小图" if job.position<sum(job.counts) else "正在比较两个版本"
        text(caption,R(0,h/2+20,w,40),19,bold=True,align="center")
        box(R(w/2-164,h/2-5,328,7),3.5,rgb(GRAY,.25))
        if job.position:
            box(R(w/2-164,h/2-5,328*job.position/job.total,7),3.5,tint(M.MANUAL))
        text(f"{job.position/job.total:.0%}   ·   仅在本机处理，取消后保留当前配对。",
             R(0,h/2-56,w,38),13,color=dim,align="center")
        return
    paired,a,b,unsure = job.summary
    summary = f"{paired} 组对应    ·    仅 A {a} 页    ·    仅 B {b} 页    ·    {unsure} 组待核对"
    text(summary,R(146,h-51,w-306,39),13,bold=True,mono=True)
    box(R(13,103,216,h-164),10,rgb(GRAY,.08))
    for label,x,width in (("原稿 A",20,52),("改稿 B",80,52),("建议",146,74)):
        text(label,R(x,h-91,width,28),12,color=dim,bold=True,align="center")
    page = job.rows[job.selected]
    status = job.status(page)
    x = LEFT+10
    unit = (w-x-30)/2
    ctx = A.NSGraphicsContext.currentContext().CGContext()
    for i,p in enumerate(page):
        _paper(ctx,job,i,p,(x+i*(unit+12),143,unit,h-234))
    caption = ("画面相近，请再核对细节。","页面相似、内容少或改动较大，请手动确认。",
               "仅原稿有这一页，可能已删除或移动。","仅改稿有这一页，可能是新增或移动。",
               "已手动配对。采用前可以撤销。")[status]
    text(f"{job.selected+1} / {len(job.rows)}    ·    "+caption,R(x,105,w-x-17,31),
         12.5,bold=True,mono=True,color=tint(status),align="center")
    message = ("只调整本次对照顺序。翻页、差异筛选和批量收集会一起更新。" if paired else
               "尚未配成一组，请用「指定配页」关联两页后再采用。")
    text(controller.note or message,R(18,10,w-252,37),12.5,color=dim)


def begin(c):
    if c.live or c.reviewing or c.timer or c.review_job or c.alignment or not all(c.session.docs):
        return
    c.alignment = M.Job(c.session)
    c.view.scrollBalance = 0.
    c.align_timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
        .018,c,"alignFrame:",None,True)
    A.NSRunLoop.mainRunLoop().addTimer_forMode_(c.align_timer,A.NSRunLoopCommonModes)


def cancel(c):
    if c.align_timer:
        c.align_timer.invalidate()
        c.align_timer = None
    if c.alignment:
        c.alignment.cancel()
        c.alignment = None
    if c.view:
        clear(c.view)


def progress(c,timer):
    if not timer or timer is not c.align_timer or not c.alignment:
        return
    job = c.alignment
    stop = time.monotonic()+.009
    try:
        for _ in range(5):
            with objc.autorelease_pool():
                job.step(c.session)
            if job.ready or time.monotonic()>=stop:
                break
        if job.ready:
            timer.invalidate()
            c.align_timer = None
            c.refresh()
        else:
            c.view.setNeedsDisplay_(True)
    except Exception:
        cancel(c)
        c.note = "无法生成配页建议，原配对仍保留。"
        c.refresh()


def action(c,key,sender):
    job = c.alignment
    if not job or not job.matches(c.session):
        cancel(c)
        return
    if key=="cancel":
        cancel(c)
        return
    if not job.ready:
        return
    if key=="apply":
        order = job.proposal()
        cancel(c)
        c.discard_filter()
        c.change_pages(order)
    elif key=="link":
        c.choosing = True
        try:
            # The working copy can temporarily consist of just unpaired pages.
            a,b = job.rows[job.selected]
            def nearest(side,value):
                if value is not None:
                    return value
                return next((row[side] for row in job.rows[job.selected+1:] if row[side] is not None),
                            job.counts[side]-1)
            order = job.before.paired(nearest(0,a),nearest(1,b))
            anchor = choose.pages(order,editing=True)
            if anchor and c.alignment is job and job.matches(c.session):
                job.pair(*anchor.pages)
        finally:
            c.choosing = False
    elif key.startswith("row"):
        if 0<=sender.position<len(job.rows):
            job.selected = sender.position
    elif key in ("prev","next"):
        job.selected = P.clamp(job.selected+(1 if key=="next" else -1),0,len(job.rows)-1)
    elif key in ("gap","unsure"):
        job.jump(key=="gap")
    elif key=="split":
        job.split()
    elif key=="reset":
        job.remember(job.initial,0,frozenset())
    elif key in ("undo","redo"):
        job.undo(key=="redo")
