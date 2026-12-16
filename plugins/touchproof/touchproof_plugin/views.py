"""Local-only controls and two reserved, initially blank output surfaces."""
import AppKit as A
import objc

from . import _chrome as C
from . import art
from . import pair as P
from . import compare as D
from . import review_views as RV
from . import alignment_ui as AV


R,rgb,box,text = C.R,C.rgb,C.box,C.text
SOLO,PRIMARY,TABLET = art.SOLO,art.PRIMARY,art.TABLET
W,H = 960,688
MIN = 706,450
PURPLE = 0x7540A6
TITLE = "双屏校对  ·  TouchProof"


class MDPProofButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPProofWindow(A.NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self,sender):
        if self.delegate():
            self.delegate().escape()

    def keyDown_(self,event):
        c = self.delegate()
        code = event.keyCode()
        if code==53:
            self.cancelOperation_(None)
        elif (c and c.alignment and c.alignment.ready and not c.choosing and
              code in (115,116,119,121,123,124,125,126) and
              not event.modifierFlags() & (A.NSEventModifierFlagCommand|A.NSEventModifierFlagControl)):
            n = AV.capacity(self.contentView().bounds().size.height)
            size = len(c.alignment.rows)
            AV.navigate(c,{115:-size,116:-n,119:size,121:n,123:-1,124:1,125:1,126:-1}[code])
        else:
            objc.super(MDPProofWindow,self).keyDown_(event)


def tip(controller,role):
    s = controller.session
    if controller.note:
        return controller.note
    ix = controller.index
    if ix and not ix.complete:
        return f"正在比较第 {ix.position-ix.lo+1} / {ix.total} 组页面，取消会保留当前页。"
    if not all(s.docs):
        return "请选择两份本地 PDF 或图片。只在本机读取，原稿保持不变。"
    if role==SOLO and not controller.targets and not ix and s.mode==P.PAIR and s.order.complete:
        return controller.start_tip()
    if not s.order.complete:
        if s.order.rows:
            return "这一页只在一版出现，翻页会沿用内容配页。"
        return "此处只有一份文件有内容。用「配页」重新指定对应页，或翻到两版都有的页面。"
    if ix:
        caption = f"已筛出 {len(ix.hits)} / {ix.total} 页"
        if ix.missing:
            caption += f"，其中 {ix.missing} 页只在一版中出现"
        if s.mismatch:
            return caption+"   ·   页面比例不同，B 已等比居中。"
        if s.mode==P.DIFF and s.found:
            return caption+"   ·   "+s.found.label(s.selected)
        if s.mode==P.WIPE:
            return caption+"   ·   滑动分界线，左 A 右 B。"
        return caption+"   ·   用上页、下页依次查看。"
    if s.mode==P.DIFF:
        count = s.found.label(s.selected) if s.found else "等待比较"
        if s.mismatch:
            return count+"   ·   页面比例不同，B 已等比居中。请复核边缘差异。"
        if s.selected is not None:
            return count+"   ·   已保留框内原色。点倍率回到全页，或继续查看下一处。"
        if role==PRIMARY:
            return count+"   ·   本屏保留原稿，平板标出改动。选择一处可同步定位。"
        return count+"   ·   只比较当前页画面，可能漏掉细节。点「"+D.LEVELS[s.sensitivity][0]+"」切换灵敏度。"
    if s.mismatch:
        return "页面比例不同，B 已等比居中，边缘可能产生额外差异。"
    if s.mode==P.WIPE:
        return (("在平板" if role==PRIMARY else "")+
                "拖动分界线，左边是 A，右边是 B。双击放大，拖动页面平移。")
    return "轻点同步标记位置，双击放大，拖动平移。点倍率复位。"


class MDPProofCanvas(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    @objc.python_method
    def pointer(self,phase,event):
        if self.owner:
            point = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
            self.owner.pointer(self,phase,point,int(event.clickCount()) if phase=="down" else 1)

    def mouseDown_(self,event):
        self.pointer("down",event)

    def mouseDragged_(self,event):
        self.pointer("drag",event)

    def mouseUp_(self,event):
        self.pointer("up",event)

    def magnifyWithEvent_(self,event):
        if self.owner:
            point = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
            self.owner.magnify(self,point,float(event.magnification()))

    def scrollWheel_(self,event):
        c = self.owner
        if (c and c.alignment and c.alignment.ready and not c.choosing and c.presenting(self)):
            delta = float(event.scrollingDeltaY())
            if event.hasPreciseScrollingDeltas():
                if self.scrollBalance*delta<0:
                    self.scrollBalance = 0.
                self.scrollBalance += delta
                steps = int(self.scrollBalance/34)
                self.scrollBalance -= steps*34
                AV.navigate(c,-steps)
            elif delta:
                AV.navigate(c,-1 if delta>0 else 1)
        else:
            objc.super(MDPProofCanvas,self).scrollWheel_(event)

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        c = getattr(self,"owner",None)
        if not c or not c.presenting(self):
            return
        w,h = self.bounds().size
        dim = A.NSColor.secondaryLabelColor()
        box(R(0,art.BAR,w,h-art.BAR-61),0,rgb(0x8FA3BD,.08))
        try:
            if c.alignment:
                AV.draw(self,c)
                return
            if A.NSMaxY(dirty)>40:
                art.draw(c.session,self.role,(w,h),review=c.reviewing)
            if c.reviewing:
                RV.draw(self,c)
                return
            s = c.session
            if s.mode!=P.DIFF:
                shift = s.order.shift
                label = (f"配页   B {shift:+d}" if shift else "同页对照")
                if s.order.rows:
                    label = f"内容配页    {s.order.cursor+1} / {len(s.order.rows)}"
                elif not s.order.complete:
                    label = "等待配页"
                text(label,R(250,43,w-410,35),13,color=dim,bold=True,align="center")
            warning = s.mismatch or bool(c.note)
            tint = rgb(0xFBD293 if C.dark() else 0x92470B) if warning else dim
            left = 13 if self.controls["filter"].isHidden() else 132
            if self.role==SOLO and not self.controls["match"].isHidden():
                left = 239
            right = 15 if self.controls["book"].isHidden() else 142
            text(tip(c,self.role),R(left,7,w-right-left,27),12.5,color=tint,bold=warning,align="center")
        except Exception:
            A.NSColor.windowBackgroundColor().setFill()
            A.NSRectFill(R(0,art.BAR,w,h-art.BAR-61))
            text("此页无法显示，请换页或重新选择。",R(0,h/2-18,w,36),16,bold=True,align="center")


def controls(role,w,h):
    """Return button descriptions, ordered for access from left to right."""
    y = h-49
    if role==SOLO:
        yield "open0",17,y,103,"打开原稿 A","打开本地 PDF、PNG 或 JPEG 作为 A"
        yield "open1",125,y,103,"打开改稿 B","打开本地 PDF、PNG 或 JPEG 作为 B"
        yield "practice",234,y,60,"练习稿","清空当前配对，载入三页练习稿"
        yield "clear",299,y,54,"清空","关闭两份文件并清除本次配对"
    for i,(key,label,description) in enumerate((
            (P.PAIR,"并排" if role==SOLO else "分屏","A 和 B 各占一个区域"),
            (P.WIPE,"滑动","拖动分界线对照两版"),
            (P.DIFF,"差异","在 B 上标记当前页的视觉差异"))):
        yield key,w-325+i*65,y,61,label,description
    if role==SOLO:
        yield "start",w-121,y,104,"双屏对照…","平板显示改稿，另一屏显示原稿"
    else:
        yield "end",w-121,y,104,"结束双屏","结束双屏并返回单屏校对"
    yield "prev",17,43,52,"上页","两版同时翻到上一页"
    yield "next",74,43,52,"下页","两版同时翻到下一页"
    yield "align",134,43,55,"配页…","选择要配对的两个页码"
    yield "same",194,43,52,"同号","恢复两份文件的相同页码对照"
    mid = (w-126-246-192)/2+246
    yield "sense",mid,43,72,"常规","依次切换常规、明显、细微三个差异阈值"
    yield "before",mid+77,43,58,"上一处","定位上一处差异"
    yield "after",mid+140,43,58,"下一处","定位下一处差异"
    yield "minus",w-158,43,35,"−","同步缩小"
    yield "home",w-119,43,63,"100%","恢复全页，清除定位标记"
    yield "plus",w-52,43,35,"＋","同步放大"
    yield "filter",17,5,106,"只看变化页","逐页比较本次配对，两边缺页及比例不同的页面也会保留"
    if role==SOLO:
        yield "match",128,5,100,"内容配页…","根据各页画面建议对应关系，先预览增删页和不确定项"
    yield "book",w-135,5,118,"校对单…","框出问题、填写意见、保存草稿或导出两版局部对照"


def progress(view,c):
    ix = c.index
    b = view.controls["filter"]
    C.state(b,active=True,caption=f"取消  {(ix.position-ix.lo)/ix.total:.0%}")
    view.setNeedsDisplayInRect_(R(0,0,view.bounds().size.width,40))


def make(controller,role=SOLO):
    solo = role==SOLO
    flags = (A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable|A.NSWindowStyleMaskResizable
             if solo else A.NSWindowStyleMaskBorderless)
    win = MDPProofWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        R(0,0,W,H),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_(TITLE)
    win.setReleasedWhenClosed_(False)
    win.setHidesOnDeactivate_(False)
    win.setRestorable_(False)
    if solo:
        win.setContentMinSize_(MIN)
    else:
        win.setLevel_(A.NSFloatingWindowLevel)
        win.setFloatingPanel_(True)
        win.setHasShadow_(False)
        win.setMovable_(False)
        win.setAlphaValue_(0.)
        win.setCollectionBehavior_(A.NSWindowCollectionBehaviorIgnoresCycle)
    view = MDPProofCanvas.alloc().initWithFrame_(R(0,0,W,H))
    view.owner,view.role = controller,role
    view.setAccessibilityLabel_(TITLE if solo else ("原稿屏" if role==PRIMARY else "平板校对"))
    win.setContentView_(view)
    view.controls = {}
    for key,x,y,width,caption,desc in controls(role,W,H):
        b = C.button(MDPProofButton,view,controller,(x,y,width,36),key,caption,
                     tip=desc,accent=PURPLE,style="primary" if key in ("start","end") else "plain")
        view.controls[key] = b
    RV.install(view,controller,MDPProofButton)
    if solo:
        AV.install(view,controller,MDPProofButton)
    win.setDelegate_(controller)
    return win,view


def update(view,c):
    if c.alignment and view.role==SOLO:
        RV.clear(view)
        AV.update(view,c)
        return
    AV.clear(view)
    if c.reviewing:
        RV.update(view,c)
        return
    RV.clear(view)
    role = view.role
    s = c.session
    o = s.order
    matching = all(s.docs)
    can_visit = s.mode==P.DIFF and bool(s.found and s.found.regions)
    allowed = {"start":matching and bool(c.targets) and (o.complete or bool(o.rows)),
               "prev":c.nearby(-1)!=o,"next":c.nearby(1)!=o,"same":bool(o.shift or o.rows),
               "align":matching and max(o.counts)>1,"clear":any(s.docs),
               P.WIPE:o.complete,P.DIFF:o.complete,"before":can_visit,"after":can_visit,
               "home":s.camera.zoom>1 or s.marker or s.selected is not None,
               "minus":s.camera.zoom>1,"plus":s.camera.zoom<P.LEVELS[-1] and any(s.docs)}
    w,h = view.bounds().size
    for key,x,y,width,caption,_ in controls(role,w,h):
        b = view.controls[key]
        invisible = ((key in ("sense","before","after") and s.mode!=P.DIFF)
                     or (key=="book" and not matching)
                     or (key in ("filter","match") and (not matching or max(o.counts)<=1)))
        b.setHidden_(invisible)
        b.setFrame_(R(round(x),round(y),width,36))
        if key=="home":
            caption = f"{s.camera.zoom:.0%}"
        if key=="book":
            if c.review and c.review.book.items:
                book = c.review.book
                caption = ("校对单 · %d" % len(book.items))+(" *" if book.dirty else "")
            elif c.pending:
                caption = "校对单 · 暂存"
        if key=="sense":
            caption = D.LEVELS[s.sensitivity][0]
        if key=="filter" and c.index:
            caption = "显示全部" if c.index.complete else "取消  0%"
        if c.timer and key not in ("end","filter"):
            allowed[key] = False
        active = key==s.mode or (key=="filter" and c.index is not None) or (key=="match" and bool(o.rows))
        C.state(b,active=active,enabled=bool(allowed.get(key,True) and not invisible),caption=caption)
        if key=="home":
            b.setAccessibilityLabel_(caption+"，恢复全页并清除标记")
        if key=="start":
            b.setToolTip_(c.start_tip())
    if c.timer:
        progress(view,c)
    view.setNeedsDisplay_(True)
