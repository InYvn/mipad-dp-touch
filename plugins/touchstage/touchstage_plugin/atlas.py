"""Presenter-only light table. No thumbnail ever enters the audience hierarchy."""
import AppKit as A
import Quartz as Q
import objc
import dptouch_sdk as SDK

from . import _chrome as C
from . import _paint as Paint
from . import document as D
from . import outline as O


ACCENT = 0x6654CF
LABELS = {**O.FILTERS,"back":"关闭","prev":"上一组","next":"下一组","here":"当前页",
          "locate":"定位","edit":"编排清单","run":"按清单讲","jump":"转到此页",
          "release":"退出清单","read":"读入页码","remove":"移出","left":"前移",
          "right":"后移","clear":"清空","undo":"撤回","cancel":"取消编排"}


def thumbnail(deck,index,*,detail=False):
    """A small, independent raster of public paper & ink. Never a copy of either screen."""
    w,h = deck.sizes[index]
    k = min(1220/w,860/h) if detail else min(440/w,304/h)
    iw,ih = max(1,round(w*k)),max(1,round(h*k))
    ctx = Q.CGBitmapContextCreate(None,iw,ih,8,iw*4,
                Q.CGColorSpaceCreateWithName(Q.kCGColorSpaceSRGB),Q.kCGImageAlphaNoneSkipLast)
    if not ctx:
        return None
    area = (0.,0.,float(iw),float(ih))
    deck.paper(ctx,index,area)
    Paint.Renderer().draw(ctx,deck.boards[index],area,live=False)
    return Q.CGBitmapContextCreateImage(ctx)


class MDPTouchStageAtlasButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPTouchStageAtlasTile(A.NSButton):
    def isFlipped(self):
        # The page bitmap and title strip use the same upward coordinates as the
        # presenter, unlike NSButton's default downward drawing context.
        return False

    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        browser = getattr(self,"browser",None)
        if not browser or self.isHidden():
            return
        m,n = browser.model,self.tag()
        w,h = self.bounds().size
        chosen = n==m.selected
        current = n==m.current
        rank = m.draft.index(n)+1 if n in m.draft else None
        edge = C.rgb(ACCENT,.9) if chosen else C.rgb(0x73809B,.21)
        card = C.rgb(0x272933 if C.dark() else 0xFFFFFF)
        C.box(C.R(2,2,w-4,h-4),11,card,edge)
        if chosen:
            C.box(C.R(3,3,w-6,h-6),10,C.rgb(ACCENT,.08),edge)
        C.box(C.R(10,33,w-20,h-43),7,C.rgb(0x161B27))
        if self.picture is not None:
            area = D.fit(m.source.sizes[n],(13,36,w-26,h-49))
            ctx = A.NSGraphicsContext.currentContext().CGContext()
            Q.CGContextDrawImage(ctx,Q.CGRectMake(*area),self.picture)
        else:
            C.text("稍后重试" if self.failed else "…",C.R(12,34,w-24,h-46),13,
                   color=C.rgb(0xFFFFFF,.7),align="center")
        if rank:
            C.box(C.R(15,h-40,50,24),7,C.rgb(ACCENT),C.rgb(0xFFFFFF,.8))
            C.text(f"#{rank}",C.R(16,h-40,48,24),12,color=C.rgb(0xFFFFFF),mono=True,bold=True,align="center")
        elif m.editing and m.kind!="list":
            C.box(C.R(15,h-40,24,24),7,C.rgb(0x151627,.80),C.rgb(0xFFFFFF,.75))
            C.text("+",C.R(15,h-40,24,24),17,color=C.rgb(0xFFFFFF),align="center")
        if current:
            C.box(C.R(w-62,h-40,47,24),7,C.rgb(0x0A7464))
            C.text("当前",C.R(w-62,h-40,47,24),12,color=C.rgb(0xFFFFFF),bold=True,align="center")
        C.text(f"第 {n+1} 页",C.R(13,6,74,24),12.5,bold=chosen)
        C.text(self.flags,C.R(80,6,w-93,24),11,color=A.NSColor.secondaryLabelColor(),align="right")


class MDPTouchStageAtlasView(A.NSView):
    def isOpaque(self):
        return True

    def drawRect_(self,dirty):
        browser = self.browser
        if not browser:
            return
        m = browser.model
        w,h = self.bounds().size
        dim = A.NSColor.secondaryLabelColor()
        C.rgb(0x191A20 if C.dark() else 0xF1F2F7).setFill()
        A.NSRectFill(self.bounds())
        C.text("编排清单" if m.editing else "白板总览" if m.source.whiteboard else "讲稿总览",
               C.R(18,h-54,106,42),18,bold=True)
        C.text(f"{m.page+1} / {m.count}",C.R(89,87,80,33),12,mono=True,bold=True,align="center")
        if not m.visible:
            msg = ("先点「全部」，按顺序选择讲解页面。" if m.kind=="list" and m.editing else
                   "还没有清单，点「编排清单」挑选页面。" if m.kind=="list" else "没有匹配的页面。")
            C.text(msg,C.R(20,142,w-40,h-224),15,color=dim,align="center")
        if browser.detail and m.selected is not None:
            x,y,dw,dh = browser.detail
            n = m.selected
            C.box(C.R(x,y,dw,dh),12,C.rgb(0x171925))
            image = browser.cache.get(n)
            if image:
                frame = D.fit(m.source.sizes[n],(x+12,y+43,dw-24,dh-55))
                Q.CGContextDrawImage(A.NSGraphicsContext.currentContext().CGContext(),
                                     Q.CGRectMake(*frame),image)
            C.text(f"第 {n+1} 页  ·  讲者预览",C.R(x+16,y+6,dw-130,30),13,bold=True,color=C.rgb(0xFFFFFF))
            extra = ("当前页" if n==m.current else "尚未换页")
            C.text(extra,C.R(x+dw-109,y+6,92,30),12,color=C.rgb(0xCAD0DF),align="right")
        if browser.problem:
            C.text(browser.problem,C.R(18,8,w-(307 if m.editing else 363),36),
                   12.5,color=A.NSColor.systemOrangeColor())
        elif m.editing:
            label = f"{len(m.draft)} 页   ·   "
            label += "在清单内选页后前移或后移。" if m.kind=="list" else "点缩略图加入，再点移出。"
            C.text(label,C.R(18,8,w-307,36),12,color=dim)
        else:
            current = f"当前第 {m.current+1} 页"
            if m.original:
                current += f"   ·   清单 {m.original.index(m.current)+1} / {len(m.original)}"
            C.text(current,C.R(18,8,w-363,36),12,color=dim)
        if not m.editing or m.kind!="list":
            C.text("本轮使用" if m.editing else "共 "+str(len(m.ids))+" 页",
                   C.R(247,87,max(0,w-536),33),12,color=dim)
        if not m.editing:
            tip = ("此页不在当前清单。退出清单后可以转到此页。" if m.selected is not None and not m.allowed else
                   "仅控场屏浏览完整内容。定格或暂黑时，转页后仍保持原观众画面。" if browser.ctl.live else
                   "浏览不换页。清单仅本次使用，启用后翻页和 PDF 导出均按清单顺序。")
            C.text(tip,C.R(18,48,w-36,35),12.5,color=dim)


class Atlas:
    def __init__(self,ctl):
        self.ctl = ctl
        self.model = O.Browser(ctl.public_page(),ctl.notes)
        self.timer = None
        self.stopped = False
        self.problem = ""
        self.view = v = MDPTouchStageAtlasView.alloc().initWithFrame_(ctl.view.bounds())
        v.browser = self
        self.buttons = {}
        for key,title in LABELS.items():
            self.buttons[key] = C.button(MDPTouchStageAtlasButton,v,ctl,(0,0,85,35),key,title,
                    action="atlasAction:",style="primary" if key in ("jump","run") else "plain",accent=ACCENT)
        self.buttons["list"].setToolTip_("只看清单中的页面，并按讲解顺序排列")
        self.buttons["release"].setToolTip_("恢复原稿顺序，仍停留在当前页")
        self.buttons["edit"].setToolTip_("选页并编排顺序。本次运行有效，PDF 副本也会按清单导出。")
        self.buttons["run"].setToolTip_("从第一项开始。已在放映时也会换页，定格或暂黑保持不变。")
        self.buttons["read"].setToolTip_("用输入的页码和范围替换当前编排，可撤回")
        self.cards = []
        for i in range(O.MAX_SLOTS):
            b = C.button(MDPTouchStageAtlasTile,v,ctl,(0,0,100,100),f"tile{i}","页面",action="atlasAction:")
            b.browser,b.picture,b.failed,b.flags = self,None,False,""
            self.cards.append(b)
        self.number,self.sequence = (A.NSTextField.alloc().initWithFrame_(C.R(0,0,100,30))
                                     for _ in range(2))
        for field,prompt,tip in ((self.number,"页码","按页码定位"),(self.sequence,"例如 3, 1-2","按顺序输入页码或范围")):
            field.setPlaceholderString_(prompt)
            field.setAccessibilityLabel_(tip)
            field.setToolTip_(tip)
            field.setFont_(A.NSFont.systemFontOfSize_(14))
            field.setTarget_(ctl)
            field.setAction_("atlasAction:")
            field.cell().setSendsActionOnEndEditing_(False)
            v.addSubview_(field)
        self.key = None
        self.cache = {}
        self.pending = []
        self.fit()
        ctl.view.addSubview_(v)
        ctl.win.makeFirstResponder_(v)

    def fit(self):
        if self.stopped:
            return
        self.view.setFrame_(self.ctl.view.bounds())
        w,h = self.view.bounds().size
        self.frames = O.layout(w,h)
        self.model.slots = len(self.frames)
        self.model.align()
        self.refresh()

    def refresh(self):
        m,b = self.model,self.buttons
        w,h = self.view.bounds().size
        frames = {}
        self.detail = None
        cards = self.frames
        if 1<=len(m.ids)<=3 and w>=716 and h>=515:
            height = h-199
            edge = w-min(290,round(w*.276))
            self.detail = 17,134,edge-28,height
            size = (height+6)/len(m.ids)
            cards = tuple((edge,134+(len(m.ids)-1-i)*size,w-edge-14,size-5)
                          for i in range(len(m.ids)))
        tab = min(122.,(w-218)/5)
        for i,name in enumerate(O.FILTERS):
            frames[name] = 118+i*tab,h-52,tab-4,36
            label = O.FILTERS[name]+" "+str(len(m.pages(name)))
            C.state(b[name],active=m.kind==name,caption=label,enabled=bool(m.pages(name)) or name=="list")
        frames.update(back=(w-90,h-52,72,36),prev=(16,87,73,33),next=(169,87,73,33))
        C.state(b["prev"],enabled=m.page>0)
        C.state(b["next"],enabled=m.page+1<m.count)
        self.number.setHidden_(m.editing)
        self.sequence.setHidden_(not m.editing)
        if m.editing:
            frames.update(undo=(w-157,87,67,33),clear=(w-85,87,67,33),
                          read=(w-124,48,106,32),cancel=(w-276,8,107,36),run=(w-164,8,146,36))
            self.sequence.setFrame_(C.R(18,49,w-150,30))
            C.state(b["clear"],enabled=bool(m.draft))
            C.state(b["undo"],enabled=bool(m.history))
            C.state(b["run"],enabled=bool(m.draft),
                    caption=f"从第 {m.draft[0]+1} 页开始" if m.draft else "按清单讲")
            if m.kind=="list":
                for i,key in enumerate(("left","right","remove")):
                    frames[key] = w-349+i*64,87,61,33
                pos = m.draft.index(m.selected) if m.selected in m.draft else -1
                C.state(b["left"],enabled=pos>0)
                C.state(b["right"],enabled=0<=pos<len(m.draft)-1)
                C.state(b["remove"],enabled=pos>=0)
        else:
            frames.update(here=(w-275,87,82,33),locate=(w-91,87,73,33),
                          edit=(w-236,8,103,36),jump=(w-128,8,110,36))
            self.number.setFrame_(C.R(w-186,88,89,30))
            if m.original:
                frames["release"] = w-345,8,104,36
            C.state(b["jump"],enabled=m.allowed,
                    caption="转到此页" if m.selected is None else f"转到第 {m.selected+1} 页")
        for key,btn in b.items():
            btn.setHidden_(key not in frames)
            if key in frames:
                btn.setFrame_(C.R(*frames[key]))
        for i,tile in enumerate(self.cards):
            tile.setHidden_(i>=len(m.visible))
            if tile.isHidden():
                tile.picture = None
                continue
            n = m.visible[i]
            tile.setFrame_(C.R(*cards[i]))
            tile.setTag_(n)
            flags = []
            if n in m.groups["marks"]:
                flags.append("批注")
            if n in m.groups["private"]:
                flags.append("笔记")
            if n in m.groups["steps"]:
                flags.append(f"{len(m.source.steps.pages[n].boxes)}步")
            tile.flags = "  ".join(flags)
            hint = f"第 {n+1} 页 "+tile.flags
            if n in m.draft:
                hint += f"，清单第 {m.draft.index(n)+1} 项"
            tile.setToolTip_(hint)
            tile.setAccessibilityLabel_(hint)
            tile.setAccessibilityValue_("已选中" if n==m.selected else "")
        self.schedule()
        self.view.setNeedsDisplay_(True)

    def schedule(self):
        visible = self.model.visible
        key = visible,bool(self.detail)
        if self.key!=key:
            self.cancel_timer()
            self.cache = ({n:self.cache[n] for n in visible if n in self.cache}
                          if self.key and self.key[1]==key[1] else {})
            self.key = key
            self.pending = [n for n in visible if n not in self.cache]
            if self.model.selected in self.pending:
                self.pending.remove(self.model.selected)
                self.pending.insert(0,self.model.selected)
            if self.pending:
                self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    .015,self.ctl,"atlasTick:",None,True)
                if not self.timer:
                    self.pending = []
        for tile in self.cards:
            if not tile.isHidden():
                tile.picture = self.cache.get(tile.tag())
                tile.failed = tile.picture is None and tile.tag() not in self.pending
                tile.setNeedsDisplay_(True)

    def cancel_timer(self):
        if self.timer:
            self.timer.invalidate()
            self.timer = None

    def tick(self,timer):
        if self.stopped or not self.timer or self.timer!=timer or not self.pending:
            return
        index = self.pending.pop(0)
        try:
            self.cache[index] = thumbnail(self.model.source,index,detail=bool(self.detail))
        except Exception:
            self.cache[index] = None
        if not self.pending:
            self.cancel_timer()
        self.schedule()

    def close(self):
        if self.stopped:
            return
        self.stopped = True
        self.cancel_timer()
        self.ctl.atlas = None
        self.ctl.win.makeFirstResponder_(None)
        self.view.removeFromSuperview()
        self.view.browser = None
        for tile in self.cards:
            tile.picture = tile.browser = None
        self.cache.clear()
        self.pending.clear()
        self.ctl = self.model = None

    def change(self,sender):
        if self.stopped or sender.isHidden() or not sender.isEnabled():
            return
        ctl,m = self.ctl,self.model
        if ctl.live and (ctl.live!=SDK.dp_layout() or not ctl.located()):
            ctl.hide()
            return
        field = sender in (self.number,self.sequence)
        if not field and sender not in self.buttons.values() and sender not in self.cards:
            return
        key = ("locate" if sender==self.number else "read") if field else str(sender.identifier())
        self.problem = ""
        old = m.draft
        try:
            if key=="back":
                self.close()
                return
            if key=="edit":
                m.edit()
            elif key=="cancel":
                m.back()
            elif key in ("jump","release","run"):
                if key=="run" and str(self.sequence.stringValue()).strip()!=O.describe(m.draft):
                    raise ValueError("页码有变动。请先点「读入页码」，核对清单。")
                target = m.apply(key)
                # Move the cursor before AppKit detaches the overlay. Drawing a
                # frame with an old cursor outside a new order is not valid.
                ctl.deck.goto(target)
                ctl.stop_draw()
                ctl.note = ""
                self.close()
                ctl.refresh()
                return
            elif key=="here":
                m.locate(m.current)
            elif key=="locate":
                indexes = O.parse(str(self.number.stringValue()),m.total)
                if len(indexes)!=1:
                    raise ValueError("请先输入一个页码。")
                m.locate(indexes[0])
            elif key=="read":
                m.set_text(str(self.sequence.stringValue()))
            elif key.startswith("tile"):
                m.choose(sender.tag())
            elif key in ("prev","next"):
                m.turn(1 if key=="next" else -1)
            elif key in O.FILTERS:
                m.show(key)
            elif key=="undo":
                m.undo()
            elif key=="clear":
                m.clear()
            elif key=="remove":
                m.remove()
            elif key in ("left","right"):
                m.shift(1 if key=="right" else -1)
            if m.draft!=old or key in ("edit","read","cancel"):
                self.sequence.setStringValue_(O.describe(m.draft))
        except ValueError as e:
            self.problem = str(e)
        self.refresh()
