"""On-canvas review marks and the single editable comment field.

In dual mode no comment field is created on the original document display.
"""
import AppKit as A
import Quartz as Q

from . import _chrome as C
from . import art
from . import review as Rv
from . import pair as P


R,rgb,box,text = C.R,C.rgb,C.box,C.text
PLUM = 0x743E9F


def _button_rows(role,w,h):
    y = h-49
    yield "rback",15,y,81,"返回对照","回到滑动、并排和差异对照，保留本次校对单"
    yield "rprev",101,y,62,"上一条","回到前一条记录所在的位置"
    yield "rnext",168,y,62,"下一条","跳到下一条记录所在的位置"
    yield "rtodo",235,y,84,"下一待办","跳过已核对的记录"
    if role==art.SOLO:
        yield "rcollect",217,43,76,"收集…","将当前页或全稿中的差异批量记为待确认"
        yield "rload",w-372,y,72,"载入…","打开这两份稿件的校对草稿"
        yield "rsave",w-295,y,72,"保存…","保存可编辑草稿，包含意见和位置，不嵌入原稿"
        yield "rpdf",w-218,y,92,"导出 PDF…","导出所有记录，包含两版局部画面和意见"
        yield "rstart",w-121,y,104,"双屏校对…","平板显示改稿和标记，另一屏显示原稿"
    else:
        yield "rend",w-121,y,104,"结束双屏","回到单屏，可保存草稿或导出 PDF"
    if role!=art.PRIMARY:
        for i,caption in enumerate(Rv.STATUS):
            yield "rstatus"+str(i),15+i*67,43,63,caption,"把所选条目标为"+caption
        yield "rdelete",w-80,43,63,"删除","删除当前一条，可以撤销"
    yield "rspot",15,5,84,"框选","拖动新建校对条目，轻点已有框选中"
    yield "rundo",104,5,48,"撤销","撤销最近一次校对单改动"
    yield "rredo",157,5,48,"重做","重做刚撤销的改动"
    yield "rpageup",w-275,5,53,"上页","回到上一组页面"
    yield "rpagedown",w-217,5,53,"下页","前往下一组页面"
    yield "rminus",w-157,5,36,"−","缩小"
    yield "rhome",w-116,5,60,"整页","回到整页和框选工具"
    yield "rplus",w-51,5,36,"＋","以当前框为中心放大"


def install(view,owner,cls):
    for key,x,y,width,caption,desc in _button_rows(view.role,*view.bounds().size):
        b = C.button(cls,view,owner,(x,y,width,34),key,caption,tip=desc,accent=PLUM,
                     style="primary" if key in ("rstart","rend") else "plain")
        b.setHidden_(True)
        view.controls[key] = b
    view.comment = None
    if view.role!=art.PRIMARY:
        field = A.NSTextField.alloc().initWithFrame_(R(222,45,300,29))
        field.setAccessibilityLabel_("校对意见，单行，最多 96 字")
        field.setPlaceholderString_("拖出框后输入校对意见，最多 96 字")
        field.setFont_(A.NSFont.systemFontOfSize_(13.5))
        field.setUsesSingleLineMode_(True)
        field.setBezeled_(True)
        field.setBezelStyle_(A.NSTextFieldRoundedBezel)
        field.cell().setScrollable_(True)
        field.setDelegate_(owner)
        field.setHidden_(True)
        view.addSubview_(field)
        view.comment = field


def clear(view):
    for key,button in view.controls.items():
        if key.startswith("r"):
            button.setHidden_(True)
    if view.comment is not None:
        if view.comment.currentEditor():
            view.comment.abortEditing()
        view.comment.setStringValue_("")
        view.comment.setToolTip_(None)
        view.comment.setHidden_(True)
        view.comment.setEnabled_(False)


def update(view,c):
    state = c.review
    s,book = c.session,state.book
    job = c.review_job
    collecting = isinstance(job,Rv.Batch)
    cancel_key = "rcollect" if collecting else "rpdf"
    selected = book.current
    role = view.role
    w,h = view.bounds().size
    for key,button in view.controls.items():
        if not key.startswith("r"):
            button.setHidden_(True)
    allowed = {
        "rstart":bool(c.targets and s.order.complete),"rprev":bool(book.items),"rnext":bool(book.items),
        "rtodo":bool(book.remaining),"rdelete":selected is not None,
        "rsave":bool(book.items),"rpdf":bool(book.items),"rundo":bool(book.past),"rredo":bool(book.future),
        "rcollect":len(book.items)<Rv.MAX_ITEMS,
        "rpageup":c.nearby(-1)!=s.order,"rpagedown":c.nearby(1)!=s.order,
        "rplus":s.camera.zoom<P.LEVELS[-1],"rminus":s.camera.zoom>1.,
    }
    for key,x,y,width,caption,_ in _button_rows(role,w,h):
        b = view.controls[key]
        b.setFrame_(R(round(x),round(y),width,34))
        b.setHidden_(False)
        active = False
        if key=="rstart":
            b.setToolTip_(c.start_tip())
        elif key=="rspot":
            caption = "记下此处" if state.candidate else "平移中" if state.pan else "框选中"
            tip = ("将选中的差异记入校对单" if state.candidate else
                   "点此切换回框选" if state.pan else "点此切换到平移，放大后拖动画面")
            b.setToolTip_(tip)
            active = True
        elif key.startswith("rstatus"):
            num = int(key[-1])
            b.accent = Rv.COLORS[num]
            active = bool(selected and selected.status==num)
            allowed[key] = bool(selected)
        elif key=="rhome":
            caption = f"{s.camera.zoom:.0%}" if s.camera.zoom>1. else "整页"
        elif job and key==cancel_key:
            caption = "取消收集" if collecting else "取消导出"
        C.state(b,caption=caption,active=active,
                enabled=bool(allowed.get(key,True) and (not job or key==cancel_key)))
    if view.comment is not None:
        field = view.comment
        start = 299 if role==art.SOLO else 220
        field.setFrame_(R(start,46,w-start-86,28))
        field.setHidden_(False)
        field.setEnabled_(bool(selected and not job))
        if not field.currentEditor():
            field.setStringValue_(selected.note if selected else "")
            field.setToolTip_(selected.note if selected and selected.note else None)
            field.setPlaceholderString_("校对意见，单行最多 96 字" if selected else "拖动画框，或轻点已有标记")
    view.setNeedsDisplay_(True)


def _outline(rect,code,on):
    x,y,w,h = rect
    pad = 2 if on else 1
    path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        R(x-pad,y-pad,w+2*pad,h+2*pad),3,3)
    for hue,weight in ((0xFFFFFF,5 if on else 3.5),(code,2.9 if on else 1.5)):
        path.setLineWidth_(weight)
        rgb(hue,.96).setStroke()
        path.stroke()


def _intersects(a,b):
    x,y,w,h = a
    u,v,p,q = b
    return x+w+2>u and y+h+2>v and x<u+p+2 and y<v+q+2


def label_position(viewport,rect,regions,used):
    """Prefer a free margin above a mark. Never cover a higher-priority number."""
    x,y,w,h = rect
    vx,vy,vw,vh = viewport
    bw,bh = min(32,vw),min(19,vh)
    fallback = None
    for left,bottom in ((x-2,y+h+4),(x-2,y-bh-4),(x-bw-4,y+h-bh),
                        (x+w+4,y+h-bh),(x+w-bw,y+h+4),(x+w-bw,y-bh-4),
                        (x-bw-4,y),(x+w+4,y)):
        badge = P.clamp(left,vx,vx+vw-bw),P.clamp(bottom,vy,vy+vh-bh),bw,bh
        if any(_intersects(badge,b) for b in used):
            continue
        fallback = fallback or badge
        if not any(_intersects(badge,r) for r in regions):
            return badge
    return fallback


def _marks(marks,vp):
    regions = [r for r,_,_,_ in marks if _intersects(vp,r)]
    used = []
    for rect,num,code,on in marks:
        if _intersects(vp,rect):
            _outline(rect,code,on)
    for rect,num,code,on in reversed(marks):
        if not num or not _intersects(vp,rect):
            continue
        loc = label_position(vp,rect,regions,used)
        if not loc:
            continue
        used.append(loc)
        label = R(*loc)
        box(label,5,rgb(code,1. if on else .92))
        text(num,label,11,bold=True,color=rgb(0xFFFFFF),align="center")


def draw(view,c):
    s,state = c.session,c.review
    book = state.book
    w,h = view.bounds().size
    dim = A.NSColor.secondaryLabelColor()
    ctx = A.NSGraphicsContext.currentContext().CGContext()
    items = sorted(enumerate(book.items),key=lambda entry:entry[0]==book.index)
    for side,_,vp in art.panels(s,view.role,(w,h)):
        if s.order.pages[side] is None:
            continue
        frame = s.camera.frame(vp)
        Q.CGContextSaveGState(ctx)
        try:
            Q.CGContextClipToRect(ctx,Q.CGRectMake(*vp))
            marks = [(P.subrect(frame,r.area),f"{i+1:02d}",Rv.COLORS[r.status],i==book.index)
                     for i,r in items if r.order.pages==s.order.pages]
            if state.rubber:
                marks.append((P.subrect(frame,state.rubber),"",PLUM,True))
            elif state.candidate:
                marks.append((P.subrect(frame,state.candidate),"＋",0x1B68CB,True))
            _marks(marks,vp)
        finally:
            Q.CGContextRestoreGState(ctx)

    if view.role!=art.SOLO:
        prefix = "A  原稿" if view.role==art.PRIMARY else "B  改稿"
        text(prefix+"    "+s.order.page_label(view.role),R(324,h-48,w-452,32),13,
             color=dim,bold=True,align="center")
    if view.role==art.PRIMARY:
        what = "双屏校对"
        if book.current:
            what = f"第 {book.index+1} 条    ·    "+Rv.STATUS[book.current.status]
        text(what+"    ·    在平板编辑意见，结束双屏后保存",
             R(13,43,w-26,31),13.5,bold=True,align="center")
    center = R(208,5,w-486,34)
    status = (f"{book.index+1}/{len(book.items)}" if book.current else f"{len(book.items)} 条")
    detail = f"{status}  ·  待办 {book.remaining}"
    if book.dirty:
        detail += "  ·  未存"
    if state.candidate:
        detail = "点「记下此处」或另画框"
    elif not book.items:
        detail = "在页面上拖出校对框"
    if c.note:
        detail = c.note
    if c.review_job:
        label = "收集中" if isinstance(c.review_job,Rv.Batch) else "导出中"
        detail = f"{label}   {c.review_job.index} / {c.review_job.total}"
    text(detail,center,12,align="center",bold=bool(c.note))
