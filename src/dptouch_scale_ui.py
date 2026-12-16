"""An interactive size proof drawn locally. The only output is a pending table row."""
import AppKit as A
import objc

import dptouch_scale_compare as D
import dptouch_same_size_ui as Match
import dptouch_settings_art as Art
from dptouch_surface_ui import R,action,_text as text,_box as box,_color as color


W,H = 760,566
PAPER = 0xFFFCF5
INK = 0x183249
BLUE = 0x236FD6
TAP_BAR = 24
SCENES = ("阅读","表格","点按")
STORY = ("清晨沿着木栈道往东走，白色的灯塔刚好露出山脊。退潮在岩石上留下浅浅的水洼，"
         "几只海鸥正低头找吃的。绕过小港口，能看到远处逐渐靠岸的渡船。"
         "码头旁边新开了一家小书店，窗边摆着一排画册，门口还停着两辆蓝色的自行车。")
STOPS = ("白沙湾","小渔港","码头","旧灯塔","博物馆","观景台","木栈道","南岬","鸟岛","小书店")


def reading(width):
    pad = 14
    body = width-2*pad
    box(R(0,-7,width,7),0,color(0x2F9183))
    text("岛屿手记  /  03",R(pad,-35,body,20),11,bold=True,fg=color(0x157469))
    text("晴屿的早晨",R(pad,-70,body,34),23,bold=True,fg=color(INK))
    count = max(1,int(body/15))
    for i,start in enumerate(range(0,len(STORY),count)):
        text(STORY[start:start+count],R(pad,-102-i*24,body,22),15,fg=color(INK))


def sheet(width,height):
    headers = ("途经站","出发","到达","距离","停留","路线","慢行","步数","路面","步道","区域","方向","编号")
    rows,cols = D.table_size(width,height)
    span = D.COLUMNS[:cols]
    for i in range(rows+1):
        y = -D.ROW*(i+1)
        box(R(0,y,sum(span),D.ROW),0,color(0x225E6B if not i else (0xEDF5F4 if i%2 else 0xFFFFFF)))
        if i:
            start = 438 + i*28
            hhmm = lambda m: "%02d:%02d" % divmod(m,60)
            row = (STOPS[(i-1)%len(STOPS)],hhmm(start),hhmm(start+17),f"{i*.75:.1f} km",
                   f"{i*3} 分","海岸线",f"{i+10} 分",str(i*916),"平路","木栈道","东岸","向北",f"A{i:02}")
        else:
            row = headers
        x = 0
        for title,length in zip(row,span):
            text(title,R(x+10,y+2,length-11,28),13,bold=not i,fg=color(INK if i else 0xFFFFFF))
            x += length
            box(R(x-1,y,1,D.ROW),0,color(0xAAC4C8,.38))


class MDPScalePaper(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    @objc.python_method
    def trial(self):
        c = self.controller
        w,h = self.bounds().size
        return c.trials[self.side],(w,h-TAP_BAR),c.scales()[self.side]

    def mouseDown_(self,event):
        if self.controller.scene==2:
            trial,size,factor = self.trial()
            x,y = self.convertPoint_fromView_(event.locationInWindow(),None)
            if y>=TAP_BAR:
                trial.tap(size,factor,(x,y-TAP_BAR))
                self.setNeedsDisplay_(True)
                self.controller.sync_trials()

    @objc.python_method
    def draw_trial(self):
        trial,(w,h),scale = self.trial()
        box(self.bounds(),0,color(0xF3F7FC))
        for i in range(9):
            x,y = (i%3+.5)*w/3,TAP_BAR+(i//3+.5)*h/3
            Art.dot(color(0xAABBCE),x,y,2)
        if trial.done:
            box(R(12,TAP_BAR+h/2-17,w-24,34),9,color(0xE0F4EB))
            text("完成 6 次点按",R(12,TAP_BAR+h/2-17,w-24,34),14,bold=True,
                 fg=color(0x007D5A),align="center")
        else:
            x,y,r = trial.target((w,h),scale)
            Art.dot(color(BLUE),x,TAP_BAR+y,r)
        text(f"点中 {trial.hits}/6    ·    偏离 {trial.misses} 次",R(0,0,w,TAP_BAR),12,
             fg=color(INK),align="center")

    def drawRect_(self,dirty):
        c = self.controller
        if c.scene==2:
            self.draw_trial()
            return
        factor = c.scales()[self.side]
        w,h = self.bounds().size
        box(self.bounds(),0,color(PAPER if c.scene==0 else 0xFFFFFF))
        A.NSGraphicsContext.saveGraphicsState()
        try:
            A.NSRectClip(self.bounds())
            t = A.NSAffineTransform.transform()
            t.translateXBy_yBy_(0,h)
            t.scaleXBy_yBy_(factor,factor)
            t.concat()
            if c.scene==0:
                reading(w/factor)
            else:
                sheet(w/factor,h/factor)
        finally:
            A.NSGraphicsContext.restoreGraphicsState()

class MDPScaleRoot(A.NSView):
    def drawRect_(self,dirty):
        c = self.controller
        dim = A.NSColor.secondaryLabelColor()
        brand = A.NSColor.controlAccentColor()
        box(self.bounds(),0,A.NSColor.windowBackgroundColor())
        text("档位对照",R(22,508,150,40),23,bold=True)
        text(c.context(),R(22,478,716,25),12.5,fg=dim)
        for i,x in enumerate((20,390)):
            box(R(x,191,350,278),14,A.NSColor.controlBackgroundColor(),color(0x8193AD,.20))
            label = ("对照" if i else ("基准" if c.example else "当前"))
            text(label,R(x+14,426,63,36),13,bold=True,fg=brand if i else None)
        text(c.plan.current.label,R(85,426,260,36),14,bold=True,align="right")
        for index,(name,value) in enumerate(zip(("字和按钮","桌面面积","刷新率"),c.plan.metrics(c.selected))):
            x = (24,255,480)[index]
            text(name,R(x,145,75,35),12,fg=dim)
            text(value,R(x+64,145,178,35),13,bold=True)
        box(R(22,63,W-44,1),0,color(0x8193AD,.25))
        text(c.guidance(),R(22,69,W-44,25),12,fg=dim)
        text("这里只对照大小。回到列表后可试用或直接应用。",R(22,16,433,32),12,fg=dim)


def _screen_id(screen):
    return int(screen.deviceDescription()["NSScreenNumber"]) if screen else None


class MDPScaleComparison(A.NSObject):
    @objc.python_method
    def configure(self,owner):
        self.owner = owner
        self.guide = self.matched = None
        self.plan,self.selected = D.DEMO,D.DEMO.initial()
        self.scene = 0
        self.note = ""
        self.trials = (D.Trial(),D.Trial())
        mask = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
        self.win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            R(0,0,W,H),mask,A.NSBackingStoreBuffered,False)
        self.win.setReleasedWhenClosed_(False)
        self.win.setTitle_("分辨率与显示大小")
        self.win.setHidesOnDeactivate_(False)
        self.win.setTabbingMode_(A.NSWindowTabbingModeDisallowed)
        self.root = v = MDPScaleRoot.alloc().initWithFrame_(R(0,0,W,H))
        v.controller = self
        self.win.setContentView_(v)
        self.papers = []
        for i in (0,1):
            paper = MDPScalePaper.alloc().initWithFrame_(R(30+370*i,201,330,220))
            paper.controller,paper.side = self,i
            paper.setWantsLayer_(True)
            paper.layer().setCornerRadius_(7.)
            paper.layer().setMasksToBounds_(True)
            paper.setAccessibilityLabel_("对照档位示例" if i else "基准档位示例")
            self.papers.append(paper)
            v.addSubview_(paper)
        self.menu = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(R(467,429,261,29),False)
        self.menu.setTarget_(self)
        self.menu.setAction_("choose:")
        self.menu.setAccessibilityLabel_("选择用于对照的分辨率和刷新率")
        v.addSubview_(self.menu)
        self.buttons = {}
        for key,x,y,w in (("match",330,511,143),("s0",492,511,80),("s1",576,511,80),("s2",660,511,80),
                          ("larger",20,100,105),("smaller",131,100,105),("native",242,100,132),
                          ("reset",464,100,119),("move",590,100,150),
                          ("done",485,15,90),("apply",585,15,155)):
            self.buttons[key] = action(v,self,R(x,y,w,34),key,"perform:")
        self.buttons["done"].setKeyEquivalent_("\x1b")
        self.win.setDelegate_(self)
        self.prepare(None)
        return self

    @property
    def example(self):
        return not self.plan.device

    @objc.python_method
    def context(self):
        if self.note:
            return self.note
        if self.example:
            return "示例档位  ·  连接已识别的平板扩展屏后，可对照系统实际提供的档位。"
        label = "正在平板上对照" if self.on_tablet() else (
            "移到平板可估计实际大小" if self.buttons["move"].isEnabled() else "以当前档位为基准等比对照")
        return "系统提供 %d 个 HiDPI 档位  ·  %s" % (len(self.plan.choices),label)

    @objc.python_method
    def guidance(self):
        if self.scene==1:
            cells = [D.table_size(330/s,220/s) for s in self.scales()]
            return "同一块区域内完整显示的内容，左侧 %d 行 × %d 列，右侧 %d 行 × %d 列。行数不含表头。" % (
                *cells[0],*cells[1])
        if self.scales()[0]<1:
            return "两侧按同一比例缩小，保持相对大小。示意图无法反映实际清晰度或刷新流畅度。"
        if self.scene==2:
            return "每侧依次点中 6 个蓝点。只统计本轮点按，请在平板上用同一根手指试两侧。"
        if self.plan.current.area==self.selected.area:
            return "两档的界面大小相同。实际清晰度和刷新流畅度需要切档后判断。"
        return "用同一块区域估算显示大小。桌面面积按逻辑像素计算，清晰度和刷新流畅度以实际显示为准。"

    @objc.python_method
    def on_tablet(self):
        return bool(not self.example and _screen_id(self.win.screen())==self.plan.device[0])

    @objc.python_method
    def destination(self):
        if self.example:
            return None
        target = self.plan.device[0]
        current = _screen_id(self.win.screen())
        for screen in A.NSScreen.screens():
            if current==target:
                if tuple(screen.frame().origin)!=(0,0) or _screen_id(screen)==current:
                    continue
            elif _screen_id(screen)!=target:
                continue
            if all(d>=need for d,need in zip(screen.visibleFrame().size,self.win.frame().size)):
                return screen
        return None

    @objc.python_method
    def scales(self):
        return self.plan.scales(self.selected)

    @objc.python_method
    def sync_trials(self):
        enabled = any(t.hits or t.misses for t in self.trials)
        self.buttons["reset"].update_label("重新点按",enabled)

    @objc.python_method
    def prepare(self,plan,preferred=None,note=""):
        if self.guide:
            self.guide.leave()
        self.matched = None
        self.plan = plan or D.DEMO
        self.selected = self.plan.initial(preferred)
        self.menu.removeAllItems()
        self.menu.addItemsWithTitles_([m.label for m in self.plan.choices])
        self.note = note
        self.refresh(True)

    @objc.python_method
    def refresh(self,reset=False):
        if reset:
            self.trials = (D.Trial(),D.Trial())
        b,p,m = self.buttons,self.plan,self.selected
        b["match"].update_label("两屏等大…",True)
        b["match"].setToolTip_("用同一把直尺比对主屏和平板上的字与按钮，找到物理大小最接近的档位")
        for i,name in enumerate(SCENES):
            b["s"+str(i)].update_label(name,True,self.scene==i)
        b["larger"].update_label("字更大",p.step(m,True) is not None)
        b["smaller"].update_label("空间更多",p.step(m,False) is not None)
        native = p.native(m)
        b["native"].update_label("像素 1∶1",native is not None and native!=m,native==m)
        b["move"].update_label("移回主屏" if self.on_tablet() else "在平板上看",bool(self.destination()))
        b["reset"].setHidden_(self.scene!=2)
        self.sync_trials()
        b["done"].update_label("关闭",True)
        b["apply"].update_label("在列表中选中",not self.example and m!=p.current)
        self.menu.selectItemAtIndex_(p.choices.index(m))
        self.root.setNeedsDisplay_(True)
        for paper in self.papers:
            paper.setNeedsDisplay_(True)

    def windowDidChangeScreen_(self,notification):
        if self.win.isVisible():
            self.refresh(True)

    def windowWillClose_(self,notification):
        if self.guide:
            self.guide.leave()
        self.trials = (D.Trial(),D.Trial())

    def choose_(self,sender):
        if self.guide and self.guide.session:
            return
        i = self.menu.indexOfSelectedItem()
        if sender is self.menu and 0<=i<len(self.plan.choices):
            self.selected = self.plan.choices[i]
            self.matched = None
            self.note = ""
            self.refresh(True)

    @objc.python_method
    def check(self):
        app = self.owner.app
        app._sync_display(force=True)
        now = D.read(app)
        if self.example or not now or self.plan!=now:
            self.prepare(now,note="档位或连接已改变。请核对新列表。" if now else
                         "平板档位不可用，已切回示例。")
            return None
        if self.matched and Match.binding(self)!=self.matched:
            self.prepare(now,note="主屏或布局已变化，请重新对照两屏大小。")
            return None
        return now

    @objc.python_method
    def transfer(self):
        now = self.check()
        if not now:
            return
        index = D.selection(self.plan,now,self.selected)
        owner = self.owner
        if index is None or owner.page!="display" or "disp" not in owner.c:
            self.note = "请回到「显示器」重新选择档位。"
            self.refresh()
            return
        # The settings window uses the same freshly scanned array. Never
        # invoke the action that writes display configuration here.
        owner._sync_display()
        table = owner.c["disp"]
        opts = owner.app._disp_opts
        if (not table.isEnabled() or index>=len(opts) or D.Mode.read(opts[index])!=self.selected
                or D.read(owner.app)!=now or len(table.titles)!=len(now.choices)):
            self.prepare(None,note="档位已变化，请重新打开对照。")
            return
        table.selectItemAtIndex_(index)
        table.scrollRowToVisible_(index)
        self.win.orderOut_(None)
        Art.position_window(owner.mode_panel,owner.win)
        owner.mode_panel.makeKeyAndOrderFront_(None)
        owner.mode_panel.makeFirstResponder_(table)
        owner.onModeSelection_(table)

    def perform_(self,sender):
        if self.guide and self.guide.session:
            return
        key = str(sender.identifier())
        if sender is not self.buttons.get(key) or not sender.isEnabled() or sender.isHidden():
            return
        if key=="done":
            self.hide()
            return
        if key=="match":
            if self.guide is None:
                self.guide = Match.MDPMatchGuide.alloc().init().configure(self)
            self.guide.enter()
            return
        if key=="apply":
            if not self.example:
                self.transfer()
            return
        if key=="move":
            if self.example or not self.check():
                return
            screen = self.destination()
            if screen:
                v = screen.visibleFrame()
                w,h = self.win.frame().size
                self.win.setFrameOrigin_((round(A.NSMidX(v)-w/2),round(A.NSMidY(v)-h/2)))
            self.refresh(True)
            return
        next_mode = None
        if key in ("larger","smaller"):
            next_mode = self.plan.step(self.selected,key=="larger")
        elif key=="native":
            next_mode = self.plan.native(self.selected)
        elif key in ("s0","s1","s2"):
            self.scene = int(key[1])
        if next_mode:
            self.selected = next_mode
            self.matched = None
            self.note = ""
        self.refresh(True)

    @objc.python_method
    def show(self,preferred=None):
        self.owner.app._sync_display(force=True)
        self.prepare(D.read(self.owner.app),preferred)
        Art.position_window(self.win,self.owner.win)
        self.win.makeKeyAndOrderFront_(None)
        self.refresh()

    @objc.python_method
    def hide(self):
        if self.guide:
            self.guide.leave()
        self.matched = None
        self.win.orderOut_(None)
        self.trials = (D.Trial(),D.Trial())


def open_panel(owner,preferred=None):
    panel = getattr(owner,"_scale_comparison",None)
    if panel is None:
        owner._scale_comparison = panel = MDPScaleComparison.alloc().init().configure(owner)
    panel.show(D.Mode.read(preferred))


def check(owner):
    panel = getattr(owner,"_scale_comparison",None)
    if not panel or not panel.win.isVisible():
        return
    if owner.page!="display" or not owner.win.isVisible():
        panel.hide()
    elif not panel.example and D.read(owner.app)!=panel.plan:
        panel.prepare(None,note="连接或档位已变化。当前显示示例，重新打开可检查实际档位。")
    elif panel.guide and panel.guide.session:
        panel.guide.check()
    elif panel.matched and Match.binding(panel)!=panel.matched:
        panel.prepare(panel.plan,note="主屏或布局已变化，请重新对照两屏大小。")


def close(owner):
    panel = getattr(owner,"_scale_comparison",None)
    if panel:
        panel.hide()
