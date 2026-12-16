"""Synchronized media viewport, comparison hints and gesture hit regions."""
import AppKit as A
import Quartz as Q

from . import pair as P
from ._chrome import R,rgb,box,text


A_INK,B_INK,MARK = 0x08796F,0x86419F,0xD92361
COLORS = (A_INK,B_INK)
SLOT = ("A","B")
SOLO,PRIMARY,TABLET = -1,0,1
BAR = 93


def fill(rect,tone):
    tone.setFill()
    A.NSRectFill(R(*rect))


def line(p,q,tone,width=1.):
    path = A.NSBezierPath.bezierPath()
    path.moveToPoint_(p)
    path.lineToPoint_(q)
    path.setLineWidth_(width)
    tone.setStroke()
    path.stroke()


def badge(i,x,y):
    box(R(x,y,26,22),6,rgb(COLORS[i]))
    text(SLOT[i],R(x,y,26,22),13,bold=True,color=rgb(0xFFFFFF),align="center")


def title(session,i,frame):
    x,y,w,h = frame
    doc = session.docs[i]
    badge(i,x,y+(h-22)/2)
    label = doc.title if doc else ("请选择原稿","请选择改稿")[i]
    text(label,R(x+35,y,w-130,h),13,bold=True)
    text(session.order.page_label(i),R(x+w-95,y,95,h),12,bold=True,mono=True,
         color=A.NSColor.secondaryLabelColor(),align="right")


def panels(session,role,dimensions):
    w,h = dimensions
    metrics = (17,BAR+11,w-34,h-BAR-74)
    if role==SOLO:
        x,y,u,v = metrics
        metrics = x,y,u,v-30
    ratio = session.size[0]/session.size[1]
    if role==SOLO and session.mode!=P.WIPE:
        return tuple((i,p,P.fit(session.size,p)) for i,p in enumerate(P.panes(metrics,ratio)))
    return ((role if role!=SOLO else TABLET,metrics,P.fit(session.size,metrics)),)


def locate(session,role,dimensions,p):
    for side,_,vp in panels(session,role,dimensions):
        if session.order.pages[side] is not None and P.contains(vp,p):
            u,v = P.local(vp,p)
            split = session.mode==P.WIPE and side==TABLET and abs(u-session.line)*vp[2]<26
            return vp,(u,v),split
    return None


def _draw_document(ctx,session,i,frame):
    doc = session.docs[i]
    doc.draw(ctx,session.order.pages[i],frame)


def _difference(ctx,session,frame,on_b):
    found = session.found
    if not found or not found.total:
        return
    if on_b and session.selected is None:
        Q.CGContextSaveGState(ctx)
        Q.CGContextSetAlpha(ctx,.26)
        Q.CGContextSetInterpolationQuality(ctx,Q.kCGInterpolationNone)
        Q.CGContextDrawImage(ctx,Q.CGRectMake(*frame),found.overlay)
        Q.CGContextRestoreGState(ctx)
    # A remains unobscured on its own screen. Only show the selected region there.
    for i,region in enumerate(found.regions):
        chosen = i==session.selected
        if not on_b and not chosen:
            continue
        x,y,w,h = P.subrect(frame,region)
        path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            R(x-2,y-2,w+4,h+4),min(7,w/5),min(7,h/5))
        path.setLineWidth_(4.8 if chosen else 3.2)
        rgb(0xFFFFFF,.84).setStroke()
        path.stroke()
        path.setLineWidth_(3. if chosen else 1.55)
        rgb(0x9E1357 if chosen else MARK,.95).setStroke()
        path.stroke()
        if chosen:
            box(R(x-3,y+h+4,29,19),5,rgb(0x9E1357))
            text(str(i+1),R(x-3,y+h+4,29,19),12,color=rgb(0xFFFFFF),bold=True,align="center")


def _wipe(ctx,session,viewport,frame):
    x,y,w,h = viewport
    split = session.line*w
    for i,(u,width) in enumerate(((x,split),(x+split,w-split))):
        if width<.01:
            continue
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextClipToRect(ctx,((u,y),(width,h)))
            _draw_document(ctx,session,i,frame)
        finally:
            Q.CGContextRestoreGState(ctx)
    mid,cy = x+split,y+h/2
    for width,tone in ((5,rgb(0x1A162C,.36)),(2.2,rgb(0xFFFFFF))):
        line((mid,y),(mid,y+h),tone,width)
    box(R(mid-19,cy-15,38,30),13,rgb(0x282339,.94),rgb(0xFFFFFF,.96))
    for sign in (-1,1):
        for z in (-1,1):
            line((mid+sign*12,cy),(mid+sign*7,cy+z*5),rgb(0xFFFFFF),2.)
    for side,available in ((0,split),(1,w-split)):
        if available>50 and h>65:
            badge(side,x+(w-36 if side else 10),y+h-33)


def _marker(session,frame):
    if not session.marker:
        return
    x,y = P.screen(frame,session.marker)
    for width,tone in ((4,rgb(0xFFFFFF)),(1.8,rgb(0x2F509F))):
        p = A.NSBezierPath.bezierPathWithOvalInRect_(R(x-12,y-12,24,24))
        p.setLineWidth_(width)
        tone.setStroke()
        p.stroke()
        for k in (-1.,1.):
            line((x+k*8,y),(x+k*22,y),tone,width)
            line((x,y+k*8),(x,y+k*22),tone,width)


def _page(ctx,session,side,area,vp):
    x,y,w,h = vp
    box(R(*area),10,rgb(0x71869C,.07),rgb(0x71869C,.14))
    if session.order.pages[side] is None:
        left,bottom,width,height = area
        reason = ("这一页没有对应页面" if session.docs[side] else
                  "点「打开原稿 A」" if not side else "点「打开改稿 B」")
        text(reason,R(left,bottom+height/2-17,width,34),15,bold=True,
             color=A.NSColor.secondaryLabelColor(),align="center")
        return
    frame = session.camera.frame(vp)
    fill((x-1,y-1,w+2,h+2),rgb(0x314058,.19))
    Q.CGContextSaveGState(ctx)
    try:
        Q.CGContextClipToRect(ctx,Q.CGRectMake(*vp))
        if session.mode==P.WIPE and side==TABLET:
            _wipe(ctx,session,vp,frame)
        else:
            _draw_document(ctx,session,side,frame)
            if session.mode==P.DIFF:
                _difference(ctx,session,frame,side==TABLET)
        _marker(session,frame)
    finally:
        Q.CGContextRestoreGState(ctx)


def draw(session,role,dimensions,*,review=False):
    w,h = dimensions
    if role==SOLO:
        width = (w-56)/2
        for side in (0,1):
            title(session,side,(17+(width+22)*side,h-91,width,32))
    elif not review:
        title(session,role,(17,h-48,w-372,33))
    ctx = A.NSGraphicsContext.currentContext().CGContext()
    for side,area,vp in panels(session,role,dimensions):
        _page(ctx,session,side,area,vp)
