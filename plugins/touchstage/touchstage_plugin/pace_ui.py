"""Private, post-show page breakdown. Never part of the audience hierarchy."""
import AppKit as A
from . import _chrome as C
from . import pace as P
from . import outline as O
from .atlas import Atlas

PURPLE = 0x6351CA
LABELS = {"back":"回到讲稿","minus5":"−5","minus":"−1","plus":"+1","plus5":"+5",
          "off":"关闭目标","sort":"用时最长","prev":"上页","next":"下页",
          "new":"新一轮","copy":"复制明细","replay":"编排复讲"}
ADJUST = {"minus5":-5,"minus":-1,"plus":1,"plus5":5}


def publish(text,pasteboard=None):
    item = A.NSPasteboardItem.alloc().init()
    if not item.setString_forType_(text,A.NSPasteboardTypeString):
        raise ValueError("未能准备数据。")
    if pasteboard is None:
        pasteboard = A.NSPasteboard.generalPasteboard()
    pasteboard.prepareForNewContentsWithOptions_(A.NSPasteboardContentsCurrentHostOnly)
    if not pasteboard.writeObjects_([item]):
        raise ValueError("未能复制，请重试。")


def geometry(w,h):
    width = min(960,w-36)
    left = (w-width)//2
    right = left+width
    top = h-243
    count = max(1,min(16,int((top-103)//38)))
    frames = {"back":(right-108,h-56,108,36),"sort":(left,18,98,36),
              "prev":(left+106,18,62,36),"next":(left+239,18,62,36),
              "replay":(right-308,18,89,36),"new":(right-214,18,93,36),"copy":(right-112,18,112,36)}
    for i,key in enumerate(ADJUST):
        frames[key] = (right-342+i*57,h-108,53,34)
    frames["off"] = (right-108,h-108,108,34)
    return left,width,top,count,frames


class MDPStageTimeButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPStageTimeView(A.NSView):
    def isOpaque(self):
        return True

    def acceptsFirstResponder(self):
        return True

    def drawRect_(self,dirty):
        c = self.owner
        night = C.dark()
        C.rgb(0x1B1C23 if night else 0xF5F5FA).setFill()
        A.NSRectFill(self.bounds())
        if not c:
            return
        model = c.ctl.pace
        w,h = self.bounds().size
        left,width,top,count,frames = geometry(w,h)
        right = left+width
        quiet = A.NSColor.secondaryLabelColor()
        paper = C.rgb(0x2C2D37 if night else 0xFFFFFF)
        accent = C.rgb(0xB8ABFF if night else PURPLE)
        C.text("排练复盘",C.R(left+1,h-58,136,41),23,bold=True)
        C.text("计时已暂停" if model.current else "先定时长，再回讲稿开始计时",
               C.R(left+124,h-54,width-250,32),12,color=quiet)
        C.box(C.R(left,h-115,width,48),10,paper)
        C.text("目标时长",C.R(left+13,h-106,72,30),13,bold=True)
        C.text(f"{model.minutes} 分钟" if model.minutes else "未设置",
               C.R(left+98,h-108,137,34),16,bold=True,color=accent)
        now,old = model.total(),model.total(True)
        delta = model.minutes*60-now
        figures = [("本轮用时",P.duration(now),"含暂黑"),
                   ("上轮用时",P.duration(old) if old else "—",
                    "本轮"+P.difference(now-old) if now and old else "归零后保留一轮"),
                   ("超出目标" if delta<0 and model.minutes else "距离目标" if model.minutes else "暂黑用时",
                    P.duration(round(abs(delta))) if model.minutes else
                    P.duration(model.current.get(P.BLACK,P.Use()).seconds),
                    "只在控场屏提示" if model.minutes else "另列，不分配给页面")]
        span = (width-16)/3
        for i,(title,value,tip) in enumerate(figures):
            x = left+i*(span+8)
            C.box(C.R(x,h-201,span,76),10,paper)
            C.text(title,C.R(x+12,h-154,span-22,25),12,color=quiet)
            tone = A.NSColor.systemOrangeColor() if i==2 and model.minutes and delta<0 else accent
            C.text(value,C.R(x+12,h-194,span-18,38),21,bold=True,color=tone,mono=True)
            if width>=790:
                C.text(tip,C.R(x+100,h-189,span-112,27),11.5,color=quiet,align="right")
        columns = (left+14,left+width*.205,left+width*.365,left+width*.515,left+width*.681,left+width*.835)
        for name,x in zip(("页码 / 复讲","本轮","出现","其中定格","上轮","变化"),columns):
            C.text(name,C.R(x,top+3,91,28),12,bold=True,color=quiet)
        if not c.rows:
            y = (top+104)*.5
            C.text("还没有计时记录",C.R(left,y+1,width,30),17,bold=True,align="center")
            C.text("单屏可点「开始计时」。放映时自动计时，结束后回这里复盘。",
                   C.R(left,y-29,width,28),12,align="center",color=quiet)
        peak = max((r.current.seconds for r in c.rows if r.current),default=1.)
        for i,r in enumerate(c.rows[c.page*count:(c.page+1)*count]):
            y = top-(i+1)*c.height
            a,b = r.current,r.previous
            C.box(C.R(left,y+2,width,c.height-3),7,paper)
            if a:
                C.box(C.R(left+7,y+2,max(2,(width-14)*a.seconds/peak),3),1.5,C.rgb(PURPLE,.53))
            diff = P.difference(a.seconds-b.seconds) if a and b else ("新增" if a and old else
                   "未讲" if not a else "—")
            details = (P.label(r.key),P.duration(a.seconds) if a else "—",str(a.visits) if a else "—",
                       P.duration(a.held) if a and a.held else "—",P.duration(b.seconds) if b else "—",diff)
            for j,(value,x) in enumerate(zip(details,columns)):
                if not j and not c.buttons[f"pick{i}"].isHidden():
                    continue
                C.text(value,C.R(x,y+4,(columns[j+1] if j<5 else right)-x-3,c.height-7),
                       12.5 if len(value)<10 else 11,bold=j in (0,1),mono=True,
                       color=accent if j==1 and a else None)
        tip = ("按复讲顺序点选 PDF 页，再点「编排复讲」预览清单。定格已计入原页。"
               if not c.ctl.public_page().whiteboard else "白板按当时页码统计。复讲 PDF 时请先回到原稿。")
        C.text(c.message or tip,
               C.R(left+1,63,width-4,32),12,color=quiet)
        C.text(f"{c.page+1} / {c.pages}",C.R(left+168,18,71,36),12,bold=True,align="center",mono=True)


class Review:
    def __init__(self,ctl):
        self.ctl = ctl
        self.selected = []
        self.page,self.longest,self.message = 0,False,""
        self.view = v = MDPStageTimeView.alloc().initWithFrame_(ctl.view.bounds())
        v.owner = self
        self.buttons = {key:C.button(MDPStageTimeButton,v,ctl,(0,0,70,34),key,title,
                        style="primary" if key in ("copy","back") else "plain",
                        action="paceAction:",accent=PURPLE) for key,title in LABELS.items()}
        for i in range(16):
            key = f"pick{i}"
            self.buttons[key] = C.button(MDPStageTimeButton,v,ctl,(0,0,70,34),key,"复讲页",
                    action="paceAction:",accent=PURPLE)
        self.buttons["replay"].setToolTip_("按点选顺序预览清单。核对后才切换，计时仍暂停。")
        for key,n in ADJUST.items():
            b = self.buttons[key]
            title = ("增加" if n>0 else "减少")+str(abs(n))+" 分钟"
            b.setToolTip_(title)
            b.setAccessibilityLabel_(title)
        self.buttons["new"].setToolTip_("保留本轮作对照，替换上轮。回到讲稿后点开始计时。")
        self.buttons["copy"].setToolTip_("复制两轮的公开页码和用时。不含讲稿、文件名或个人笔记。")
        self.fit()
        ctl.view.addSubview_(v)
        ctl.win.makeFirstResponder_(v)

    def fit(self):
        self.view.setFrame_(self.ctl.view.bounds())
        *_,self.count,frames = geometry(*self.view.bounds().size)
        for key,rect in frames.items():
            self.buttons[key].setFrame_(C.R(*rect))
        self.refresh()

    def refresh(self):
        s,b = self.ctl.pace,self.buttons
        self.rows = s.rows(self.longest)
        self.pages = max(1,(len(self.rows)+self.count-1)//self.count)
        self.page = max(0,min(self.page,self.pages-1))
        left,width,top,*_ = geometry(*self.view.bounds().size)
        group = self.rows[self.page*self.count:(self.page+1)*self.count]
        self.height = min(52,int((top-103)/max(1,min(self.count,len(self.rows)))))
        doc = self.ctl.public_page()
        for i in range(16):
            button = b[f"pick{i}"]
            if i>=len(group) or group[i].key[0]!="PDF" or doc.whiteboard:
                button.setHidden_(True)
                continue
            page = group[i].key[1]-1
            button.setHidden_(False)
            button.setFrame_(C.R(left+7,top-(i+1)*self.height+6,min(width*.205-15,132),self.height-8))
            button.setTag_(page)
            chosen = page in self.selected
            title = f"{self.selected.index(page)+1}  ·  第 {page+1} 页" if chosen else f"＋ PDF {page+1}"
            C.state(button,caption=title,active=chosen,enabled=0<=page<len(doc))
            hint = ("取消复讲" if chosen else "添加复讲")+f"第 {page+1} 页"
            button.setAccessibilityLabel_(hint)
            button.setToolTip_(hint)
        C.state(b["replay"],enabled=bool(self.selected) and not doc.whiteboard,
                caption=f"编排 {len(self.selected)} 页" if self.selected else "编排复讲")
        for key,n in ADJUST.items():
            C.state(b[key],enabled=s.minutes<P.LIMIT if n>0 else s.minutes>0)
        C.state(b["off"],enabled=s.minutes>0)
        C.state(b["prev"],enabled=self.page>0)
        C.state(b["next"],enabled=self.page+1<self.pages)
        C.state(b["new"],enabled=bool(s.current))
        C.state(b["copy"],enabled=bool(self.rows))
        C.state(b["sort"],active=self.longest,enabled=len(self.rows)>1,
                caption="按出现顺序" if self.longest else "用时最长")
        self.view.setNeedsDisplay_(True)

    def turn(self,step):
        self.page += step
        self.refresh()

    def change(self,sender):
        key = str(sender.identifier())
        if (self.buttons.get(key) is not sender or not sender.isEnabled() or sender.isHidden()
                or not self.ctl):
            return
        ctl,s = self.ctl,self.ctl.pace
        self.message = ""
        if key=="back":
            self.close()
            return
        if key.startswith("pick"):
            page = int(sender.tag())
            if page in self.selected:
                self.selected.remove(page)
            else:
                self.selected.append(page)
            if self.selected:
                self.message = f"已选 {len(self.selected)} 页。编排会打开预览，确认前保持原页序。"
        elif key=="replay":
            if ctl.live or ctl.public_page().whiteboard:
                return
            try:
                order = O.checked(self.selected,len(ctl.public_page()))
                text = O.describe(order)
                if O.parse(text,len(ctl.public_page()))!=order:
                    raise ValueError
            except ValueError:
                self.message = "请核对复讲页码再试。"
            else:
                self.close()
                ctl.atlas = browser = Atlas(ctl)
                browser.model.edit()
                browser.model.set_text(text)
                browser.sequence.setStringValue_(text)
                browser.refresh()
                return
        elif key=="new":
            ctl.reset_time()
            self.selected.clear()
            self.message = "已归零。本轮移到上轮，回到讲稿后可重新计时。"
            self.page = 0
        elif key=="copy":
            try:
                publish(s.report())
                self.message = "已复制公开页码及用时，可粘贴到表格。"
            except Exception:
                self.message = "没有复制成功，请重试。"
        elif key=="sort":
            self.longest = not self.longest
            self.page = 0
        elif key in ("prev","next"):
            self.page += 1 if key=="next" else -1
        elif key=="off":
            s.minutes = 0
        elif key in ADJUST:
            s.adjust(ADJUST[key])
        self.refresh()

    def close(self):
        ctl = self.ctl
        if not ctl:
            return
        ctl.review = None
        ctl.win.makeFirstResponder_(None)
        self.view.removeFromSuperview()
        self.view.owner = self.ctl = None
        ctl.refresh()
