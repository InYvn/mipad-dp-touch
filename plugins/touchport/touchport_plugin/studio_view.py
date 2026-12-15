"""Two scaled work areas, editable without moving any application windows."""
import math
import AppKit as A
import objc
import dptouch_sdk as SDK
from . import _chrome as C
from . import designer as D
from . import layout as L
from . import workspace as W
from . import workspace_view as WV
from . import window as Apps

ACCENT = 0x2867DA
ROLES = {"tablet":"平板","mac":"Mac"}
MINIMUM = (701,496)
PREFERRED = (990,645)


def size(win):
    screen = win.screen()
    if not screen:
        return PREFERRED
    w,h = screen.visibleFrame().size
    title = max(0,win.frame().size.height-win.contentView().bounds().size.height)
    return tuple(max(a,min(b,int(c))) for a,b,c in zip(MINIMUM,PREFERRED,(w-16,h-title-12)))


class Projection:
    def __init__(self,card,work):
        self.card = card
        x,y,w,h = card
        width,height = work[2:]
        self.factor = min((w-38)/width,(h-64)/height)
        a,b = width*self.factor,height*self.factor
        self.frame = x+(w-a)/2,y+15+(h-60-b)/2,a,b

    def point(self,coord):
        x,y,w,h = self.frame
        return (x+coord[0]*self.factor,y+h-coord[1]*self.factor)

    def rect(self,box):
        x,y,w,h = box
        left,bottom = self.point((x,y+h))
        return left,bottom,w*self.factor,h*self.factor

    def local(self,p):
        x,y,w,h = self.frame
        return (p[0]-x)/self.factor,(y+h-p[1])/self.factor


def inside(p,rect):
    x,y,w,h = rect
    return x<=p[0]<=x+w and y<=p[1]<=y+h


def division(model,areas):
    for item in D.dividers(model.tiles):
        x,y = areas[item.side].point(item.center)
        w,h = (14,32) if item.axis==0 else (32,14)
        yield item,(x-w/2,y-h/2,w,h)


def handle(rect):
    x,y,w,h = rect
    s = min(23,w*.53,h*.55)
    return x+w-s-1,y+1,s,s


def tile(rect,title,index,selected):
    x,y,w,h = rect
    tint = WV.COLORS[index]
    dark = C.dark()
    fg = C.rgb(0xFFFFFF) if selected else A.NSColor.labelColor()
    radius = max(1,min(9,w/4,h/4))
    border = C.rgb(tint,.95 if selected else .54)
    C.box(C.R(x+1.5,y+1.5,max(1,w-3),max(1,h-3)),radius,
          C.rgb(tint,.96 if selected else .27 if dark else .16),border)
    if min(w,h)>45 and w>=78:
        base = C.rgb(0xFFFFFF,.70) if selected else C.rgb(tint,.68)
        for i in range(3):
            C.box(C.R(x+11+8*i,y+h-15,4,4),2,base)
    if min(w,h)>49 and w>=90:
        C.text(title,C.R(x+9,y+4,w-18,h-8),14,bold=True,align="center",color=fg)
    elif min(w,h)>14:
        C.text(str(index+1),C.R(x,y,w,h),11,bold=True,align="center",color=fg)
    if selected:
        r = handle(rect)
        if min(r[2:])>=9:
            C.box(C.R(*r),min(7,r[2]/3),C.rgb(0xFFFFFF,.92))
            C.symbol("arrow.down.right",C.R(*r),11,C.rgb(tint))


class MDPWindowStudio(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    @objc.python_method
    def mouse(self,phase,event):
        if self.editor:
            point = self.convertPoint_fromView_(event.locationInWindow(),None)
            self.editor.pointer(phase,tuple(point))

    def mouseDown_(self,event):
        self.mouse("down",event)

    def mouseDragged_(self,event):
        self.mouse("move",event)

    def mouseUp_(self,event):
        self.mouse("up",event)

    def drawRect_(self,dirty):
        if self.editor:
            self.editor.draw()


class Editor:
    def __init__(self,owner,button,layout):
        self.ctl = owner
        self.model = D.Studio(owner.desk.plan,layout,owner.desk.portrait)
        self.tap = None
        self.message = self.model.warning
        self.stale = False
        self.pending = False
        self.original_size = tuple(owner.view.bounds().size)
        self.old_top = owner.win.frame()
        self.w,self.h = size(owner.win)
        self.view = MDPWindowStudio.alloc().initWithFrame_(C.R(0,0,self.w,self.h))
        self.view.editor = self
        self.controls = {}
        def add(key,title,x,y,w,style="plain"):
            b = C.button(button,self.view,owner,(x,y,w,37),key,title,action="design:",style=style,accent=ACCENT)
            self.controls[key] = b
            return b
        w,h = self.w,self.h
        add("rotate","平板转向",w-269,h-54,90)
        add("undo","撤回",w-171,h-54,71)
        add("redo","重做",w-94,h-54,71)
        row = (w-160)/4
        for i in range(W.LIMIT):
            add(f"slot{i}","分区 "+str(i+1),22+row*i,188,row-6).accent = WV.COLORS[i]
        add("insert","＋ 添加分区",w-133,188,111)
        add("assign","选择应用…",34,125,149)
        add("switch","换到平板",w-275,125,94)
        add("swap","对调",w-175,125,66)
        add("remove","移除",w-103,125,69)
        for i,(key,title) in enumerate((("fill","铺满"),("tile","平铺"),("lead","主次分屏"),
                                         ("columns","左右分栏"),("rows","上下分栏"))):
            slot = (w-176)/5
            add(key,title,140+i*slot,79,slot-5)
        add("cancel","取消",w-247,16,89)
        add("done","完成设计",w-150,16,128,"primary")
        self.refresh()

    def show(self):
        win = self.ctl.win
        win.setContentView_(self.view)
        win.setContentSize_((self.w,self.h))
        rect = win.frame()
        f = self.old_top
        frame = C.R(f.origin.x+(f.size.width-rect.size.width)/2,
                    A.NSMaxY(f)-rect.size.height,rect.size.width,rect.size.height)
        win.setFrame_display_(win.constrainFrameRect_toScreen_(frame,win.screen()),False)

    def detach(self):
        self.model.cancel()
        self.view.editor = None
        owner = self.ctl
        owner.editor = None
        owner.win.setContentView_(owner.view)
        owner.win.setContentSize_(self.original_size)
        frame = owner.win.constrainFrameRect_toScreen_(self.old_top,owner.win.screen())
        owner.win.setFrame_display_(frame,False)

    def update(self,layout):
        stale = self.model.layout!=layout
        if self.stale!=stale:
            self.model.cancel()
            self.stale = stale
            self.refresh()

    def refresh(self):
        ctl,m,b = self.ctl,self.model,self.controls
        width = (self.w-58)/2
        self.areas = {side:Projection((22+i*(width+14),238,width,self.h-307),m.areas[side])
                      for i,side in enumerate(W.SIDES)}
        for key,items in (("undo",m.old),("redo",m.future)):
            C.state(b[key],enabled=bool(items))
        b["rotate"].setHidden_(m.connected)
        C.state(b["rotate"],enabled=not m.connected)
        C.state(b["insert"],enabled=len(m.tiles)<W.LIMIT)
        for i in range(W.LIMIT):
            ctrl = b[f"slot{i}"]
            ctrl.setHidden_(i>=len(m.tiles))
            if i<len(m.tiles):
                t = m.tiles[i]
                name = t.app[1] if t.app else "待选应用"
                C.state(ctrl,active=i==m.selected,caption=f"{i+1}　{name}")
                ctrl.setToolTip_(f"选择第 {i+1} 个分区，{name}")
        C.state(b["assign"],enabled=bool(m.current),
                caption="更换应用…" if m.current and m.current.app else "选择应用…")
        C.state(b["switch"],enabled=bool(m.current),
                caption="换到平板" if m.current and m.current.side=="mac" else "换到 Mac")
        C.state(b["remove"],enabled=bool(m.current))
        C.state(b["swap"],enabled=bool(len(m.tiles)>1 and any(t.app for t in m.tiles)))
        for key in ("fill","tile","lead","columns","rows"):
            can = bool(m.current)
            if can and key!="fill":
                try:
                    D.distribute(m.tiles,m.areas,m.current.side,key)
                except L.Refused:
                    can = False
                if key!="tile" and sum(t.side==m.current.side for t in m.tiles)<2:
                    can = False
            C.state(b[key],enabled=can)
        C.state(b["done"],enabled=m.complete)
        b["done"].setToolTip_("带回工作区预览，不移动窗口" if m.complete else "请为每个分区选择应用")
        self.view.setNeedsDisplay_(True)

    def status(self):
        m = self.model
        if self.stale:
            return "连接状态已改变，请在工作区核对新预览。"
        if m.drag and m.drag[1]=="divider":
            line = m.drag[-1]
            a = line.axis
            rect = m.tiles[line.first[0]].rect
            pos = (rect[a]+rect[a+2]+m.tiles[line.second[0]].rect[a])/2
            ratio = round(100*pos/m.areas[line.side][a+2])
            return f"分隔线位置   {ratio}%  /  {100-ratio}%"
        if self.message:
            return self.message
        if W.overlap(tuple((t.side,t.rect) for t in m.tiles)):
            return "同屏分区有重叠，可点「平铺」分开。"
        if not m.tiles:
            return "添加一个分区，开始设计布局。"
        if not m.complete:
            return "选中分区后点「选择应用…」，或移除不用的分区。"
        return "完成后回到工作区，点「应用布局」才会移动窗口。"

    def draw(self):
        w,h = self.w,self.h
        m = self.model
        background = C.rgb(0x18191F if C.dark() else 0xF2F4F8)
        face = C.rgb(0x27292E if C.dark() else 0xFFFFFF)
        quiet = A.NSColor.secondaryLabelColor()
        C.box(self.view.bounds(),0,background)
        C.text("分屏设计",C.R(22,h-55,118,39),23,bold=True)
        status = "按原布局预览" if self.stale else "已连接" if m.connected else "示例尺寸"
        C.text(status+"   ·   "+(self.ctl.desk.name or "新工作区"),C.R(136,h-53,w-415,36),13,color=quiet)
        for side in W.SIDES:
            area = self.areas[side]
            x,y,a,b = area.card
            C.box(C.R(*area.card),15,face)
            icon = "display" if side=="mac" else "ipad" if m.areas[side][2]<m.areas[side][3] else "ipad.landscape"
            C.symbol(icon,C.R(x+14,y+b-40,23,31),16,quiet)
            role = "另一屏" if side=="mac" and m.connected and not L.mac(m.layout)["builtin"] else ROLES[side]
            C.text(role,C.R(x+45,y+b-40,90,31),14,bold=True)
            width,height = m.areas[side][2:]
            C.text(f"{width} × {height} pt",C.R(x+131,y+b-40,a-150,31),12,mono=True,align="right",color=quiet)
            C.box(C.R(*area.frame),7,C.rgb(0x8394AD,.14),C.rgb(0x8394AD,.4))
            if not any(t.side==side for t in m.tiles):
                C.text("拖到这一屏",C.R(*area.frame),13,color=quiet,align="center")
        for i in self.order():
            t = m.tiles[i]
            tile(self.areas[t.side].rect(t.rect),t.app[1] if t.app else f"分区 {i+1}",i,i==m.selected)
        for line,rect in division(m,self.areas):
            C.box(C.R(*rect),7,C.rgb(0x292D40),C.rgb(0xFFFFFF))
            x,y,a,b = rect
            C.box(C.R(x+a/2-(6 if line.axis else 1),y+b/2-(1 if line.axis else 6),
                      12 if line.axis else 2,2 if line.axis else 12),1,C.rgb(0xFFFFFF))
        C.box(C.R(22,68,w-44,105),13,face)
        if m.current:
            t = m.current
            x,y,a,b = t.rect
            title = f"{ROLES[t.side]}  ·  {a} × {b} pt"
            if w>816:
                title += f"   （{x}, {y}）"
            C.text(title,C.R(199,124,w-489,38),13,mono=True,bold=True)
        C.text("本屏布局",C.R(38,79,95,37),13,bold=True,color=quiet)
        C.text(self.status(),C.R(24,32,w-281,25),12.8,bold=True)
        C.text("拖色块换位置，右下角调大小。点黑条切换比例，拖动可微调。",
               C.R(24,10,w-281,24),11.8,color=quiet)

    def order(self):
        m = self.model
        return sorted(range(len(m.tiles)),key=lambda i:i==m.selected)

    def pointer(self,phase,point):
        m = self.model
        if self.pending or self.ctl.editor is not self:
            return
        if phase=="down":
            self.message = ""
            m.cancel()
            self.tap = None
            for line,rect in division(m,self.areas):
                x,y,w,h = rect
                if inside(point,(x-6,y-5,w+12,h+10)):
                    self.tap = point
                    m.selected = line.first[0]
                    m.begin("divider",self.areas[line.side].local(point),line)
                    break
            else:
                for i in reversed(self.order()):
                    item = m.tiles[i]
                    area = self.areas[item.side]
                    rect = area.rect(item.rect)
                    if inside(point,rect):
                        kind = "resize" if i==m.selected and inside(point,handle(rect)) else "move"
                        m.selected = i
                        m.begin(kind,area.local(point))
                        break
        elif m.drag:
            if self.tap and math.dist(point,self.tap)>4:
                self.tap = None
            for side,area in self.areas.items():
                if inside(point,area.frame):
                    m.place(side,area.local(point),slack=min(28.,5./area.factor))
                    break
            else:
                m.place(None,None)
            if phase=="up":
                if self.tap:
                    m.cycle()
                m.commit()
                self.tap = None
        self.refresh()

    def choose(self,sender):
        """Show only app names and identities. The user can bind regions offline."""
        m = self.model
        apps = Apps.choices()
        others = {t.app[0] for i,t in enumerate(m.tiles) if t.app and i!=m.selected}
        counts = {}
        for app in apps:
            counts[app.bundle] = counts.get(app.bundle,0)+1
        options = []
        for app in apps:
            reason = ("已选择" if app.bundle in others else "多个实例" if counts[app.bundle]>1 else
                      "缺少标识" if not app.bundle or not W.valid_name(app.name) else "")
            if not reason:
                try:
                    W.Member(app.bundle,app.name,"mac","fit")
                except L.Refused:
                    reason = "无法识别"
            options.append((app.name+"  ·  "+reason,None) if reason else (app.name,(app.bundle,app.name)))
        if not any(item for label,item in options):
            raise L.Refused("请先打开要放入分区的应用。")
        return self.ctl.desk.menu(self.ctl,sender,options)

    def action(self,sender):
        owner = self.ctl
        if self.pending or owner.editor is not self or sender.isHidden() or not sender.isEnabled():
            return
        key = str(sender.identifier())
        if self.controls.get(key)!=sender:
            return
        m = self.model
        m.cancel()
        self.message = ""
        self.pending = True
        try:
            if key=="done":
                self.finish(m.result())
            elif key=="cancel":
                if (not m.dirty or C.alert("放弃本次分屏设计？","返回之前的工作区预览，现有窗口不受影响。",
                                          ("继续设计","放弃"))==1):
                    self.finish(None)
            elif key in ("undo","redo"):
                m.history(key=="undo")
            elif key.startswith("slot"):
                idx = int(key[-1])
                if idx<len(m.tiles):
                    m.selected = idx
            elif key=="assign":
                choice = self.choose(sender)
                if choice and owner.editor is self:
                    m.edit("assign",choice)
            elif key=="swap":
                menu = [(f"{i+1}　"+(t.app[1] if t.app else "待选应用"),i)
                        for i,t in enumerate(m.tiles) if i!=m.selected]
                idx = owner.desk.menu(owner,sender,menu)
                if idx is not None and owner.editor is self:
                    m.edit("swap",idx)
            else:
                m.edit(key)
        except L.Refused as exc:
            self.message = str(exc)
        except Exception:
            self.message = "无法完成这次设计，请重新选择应用或分区。"
        finally:
            self.pending = False
            if owner.editor is self:
                self.refresh()

    def finish(self,plan):
        owner = self.ctl
        if owner.editor is not self:
            return
        layout = SDK.dp_layout()
        self.detach()
        if owner.snapshot!=layout:
            owner.history.clear()
        owner.message = ""
        if plan is not None:
            owner.desk.plan = plan
            if not self.model.connected:
                owner.desk.portrait = self.model.areas["tablet"][3]>self.model.areas["tablet"][2]
            owner.message = ("已带回工作区预览，可以保存或应用。" if self.model.connected and
                             self.model.layout==layout else "设计已保留。可先保存，接线后请核对新预览。")
        owner.refresh(layout,None)
