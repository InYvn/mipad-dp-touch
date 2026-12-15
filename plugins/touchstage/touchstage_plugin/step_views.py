"""Presenter editing controls and the opaque audience-side step covers."""
import AppKit as A
import Quartz as Q

from . import _chrome as C


ACTIONS = {
    "steps":("分步讲解","plain"),
    "stepPrev":("上一步","plain"),"stepNext":("揭下一步","primary"),
    "stepReset":("重盖","plain"),"stepEarlier":("前移","plain"),"stepLater":("后移","plain"),
    "stepDelete":("移除","plain"),"stepUndo":("撤回","plain"),"stepClear":("清本页","plain"),
    "stepFile":("讲解文件 ▾","plain")
}
ROW = (("stepPrev",62),("stepNext",82),("stepReset",48),("stepEarlier",46),
       ("stepLater",46),("stepDelete",46),("stepUndo",46),("stepClear",58),("stepFile",78))
TIPS = dict(steps="按顺序拖框盖住答案，小图预览观众画面。单击这里切换批注与讲解",
            stepPrev="重新盖住刚揭开的框",stepNext="揭开下一个框",stepReset="重新盖住本页所有框",
            stepEarlier="把选中框的讲解顺序提前一步",stepLater="把选中框的讲解顺序延后一步",
            stepDelete="移除选中的框",stepUndo="撤回本页上次编辑",stepClear="移除本页全部讲解框，可撤回",
            stepFile="保存或打开讲解步骤，白板会连同步骤一起保存")


def row(shelf,live):
    x,y,w,h = shelf
    items = ROW[:3] if live else ROW
    gap = 6 if w>650 else 4
    scale = min(1.6 if live else 1.22,(w-16-gap*(len(items)-1))/sum(v for _,v in items))
    widths = [(k,int(v*scale)) for k,v in items]
    left = x+int(w-sum(v for _,v in widths)-gap*(len(items)-1))//2
    result = {}
    for key,width in widths:
        result[key] = left,y+7,width,37
        left += width+gap
    return result


def sync(ctl,ready):
    editor,b = ctl.cues,ctl.controls
    for key in ACTIONS:
        b[key].setHidden_(key not in ctl.geometry["controls"])
    page = ctl.public_page().steps.pages[ctl.deck.index]
    if editor.page is not page:
        editor.bind(page)
    total,i = len(page.boxes),editor.selected
    label = ("返回批注" if editor.active else
             f"分步 {page.shown}/{total}" if total else "分步讲解")
    C.state(b["steps"],enabled=ready,active=editor.active,caption=label)
    if not editor.active:
        return
    for button in ctl.bar.buttons.values():
        button.setHidden_(True)
    selected = i is not None and 0<=i<total
    editable = ready and not ctl.live
    C.state(b["stepNext"],enabled=ready and page.shown<total,
            caption=f"揭开第 {page.shown+1} 步" if page.shown<total else "已讲完" if total else "揭下一步")
    for key,ok in (("stepPrev",page.shown>0),("stepReset",page.shown>0),
                   ("stepEarlier",editable and selected and i>0),
                   ("stepLater",editable and selected and i<total-1),
                   ("stepDelete",editable and selected),("stepUndo",editable and bool(page.history)),
                   ("stepClear",editable and total>0)):
        C.state(b[key],enabled=bool(ready and ok))
    C.state(b["stepFile"],enabled=bool(editable and ctl.deck.exportable),
            caption="存白板…" if ctl.deck.whiteboard else "讲解文件 ▾")
    b["stepFile"].setToolTip_("步骤随可编辑白板一起保存" if ctl.deck.whiteboard else
                             TIPS["stepFile"] if ctl.deck.exportable else "这份 PDF 仅支持预演和放映")


def instruction(ctl,rect):
    editor = ctl.cues
    page = editor.page
    if not page:
        return
    done,total = page.shown,len(page.boxes)
    if ctl.live:
        text = "← → 分步讲解，按翻页键换页。点「返回批注」可继续书写。" if total else "本页没有讲解框，请翻页或返回批注。"
        if ctl.blank or ctl.held:
            text = "观众画面没有变化。恢复同步时才显示当前进度。"
    elif editor.message:
        text = editor.message
    elif editor.selected is not None:
        text = f"选中第 {editor.selected+1} 步  ·  拖动移位，拖角缩放。编辑后本页重新遮盖。"
    else:
        text = "按讲解顺序拖框，选中后可移动、缩放和排序。小图预演观众画面。"
    x,y,w,h = rect
    C.text(f"{done} / {total} 步",C.R(x+12,y+45,83,25),12,bold=True,align="center")
    C.text(text,C.R(x+100,y+45,w-116,25),12,color=A.NSColor.secondaryLabelColor(),align="center")


def _number(x,y,side,number,color):
    if side<10:
        return
    rect = C.R(x-side/2,y-side/2,side,side)
    C.box(rect,side/2,color)
    C.text(str(number),rect,max(8,side*.53),color=C.rgb(0xFFFFFF),bold=True,align="center")


def pending(deck,index):
    if hasattr(deck,"pending"):
        return deck.pending
    if not deck.personal:
        return deck.steps.pages[index].pending
    return ()


def clip_uncovered(ctx,paper,hidden):
    """Exclude covered content from this draw before filling the covers."""
    Q.CGContextBeginPath(ctx)
    Q.CGContextAddRect(ctx,Q.CGRectMake(*paper))
    for _,box in hidden:
        Q.CGContextAddRect(ctx,Q.CGRectMake(*box.rect(paper)))
    Q.CGContextEOClip(ctx)


def opaque(ctx,paper,hidden):
    if not hidden:
        return
    Q.CGContextSaveGState(ctx)
    try:
        Q.CGContextClipToRect(ctx,Q.CGRectMake(*paper))
        # Straight, square corners with a small bleed cover antialiased edges
        # on both Retina and standard displays. Badges never expose the PDF.
        for n,box in hidden:
            x,y,w,h = box.rect(paper)
            Q.CGContextSetRGBFillColor(ctx,.15,.165,.265,1.)
            Q.CGContextFillRect(ctx,Q.CGRectMake(x-.65,y-.65,w+1.3,h+1.3))
            Q.CGContextSetRGBStrokeColor(ctx,.47,.48,.76,1.)
            Q.CGContextSetLineWidth(ctx,1.2)
            Q.CGContextStrokeRect(ctx,Q.CGRectMake(x,y,w,h))
            _number(x+w*.5,y+h*.5,min(30,w*.73,h*.73),n,C.rgb(0x6553CE))
    finally:
        Q.CGContextRestoreGState(ctx)


def presenter(ctx,paper,page,editor,live):
    editing = editor.active and not live
    Q.CGContextSaveGState(ctx)
    try:
        Q.CGContextClipToRect(ctx,Q.CGRectMake(*paper))
        for i,box in enumerate(page.boxes):
            shown = i<page.shown
            if shown and not editing:
                continue
            selected = editing and i==editor.selected
            if selected and editor.preview:
                continue
            color = (0x147C69 if shown else 0x6250D1)
            _outline(box.rect(paper),i+1,color,selected,shown,paper)
        if editing and editor.preview:
            index = editor.selected
            other = (box for i,box in enumerate(page.boxes) if i!=index)
            conflict = any(editor.preview.overlaps(b) for b in other)
            color = 0xCD4126 if conflict else 0x6250D1
            _outline(editor.preview.rect(paper),(index if index is not None else len(page.boxes))+1,
                     color,True,False,paper)
    finally:
        Q.CGContextRestoreGState(ctx)


def _outline(rect,n,color,selected,shown,paper):
    x,y,w,h = rect
    C.box(C.R(x,y,w,h),0,C.rgb(color,.045 if shown else .16),C.rgb(color,.82))
    side = min(21,max(13,w*.55),paper[2]*.06,paper[3]*.09)
    # Keep a small label outside the answer whenever there is room.
    u,v = x+min(w/2,side*.65),y+h+side*.48
    if v+side/2>paper[1]+paper[3]:
        v = y-side*.48 if y-paper[1]>side else y+h-side*.55
    u = min(paper[0]+paper[2]-side/2,max(paper[0]+side/2,u))
    _number(u,v,side,n,C.rgb(color))
    if selected:
        for u in (x,x+w):
            for v in (y,y+h):
                C.box(C.R(u-4,v-4,8,8),3,C.rgb(0xFFFFFF),C.rgb(color))
