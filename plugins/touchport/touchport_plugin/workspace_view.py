"""The third TouchPort tab, drawn from the same preview used at Apply time."""
import AppKit as A
import dptouch_sdk as SDK

from . import _chrome as C
from . import layout as L
from . import workspace as S
from . import designer as D
from . import window as W
from .library import Library


HEIGHT = 556
COLORS = (0x2867DA,0x00816C,0x8654C4,0xBE5A20)
MODES = {"fit":"铺满","left":"左半屏","right":"右半屏","top":"上半屏","bottom":"下半屏"}


def draw_row(button):
    w,h = button.bounds().size
    index = int(str(button.identifier())[-1])
    dim = A.NSColor.secondaryLabelColor()
    fill = C.rgb(COLORS[index])
    C.box(C.R(1,1,w-2,h-2),9,C.rgb(0x898F98,.17 if button.isHighlighted() else .085))
    C.box(C.R(9,7,22,22),6,fill)
    C.text(str(index+1),C.R(9,7,22,22),12,color=C.rgb(0xFFFFFF),bold=True,align="center")
    C.text(button.app_name,C.R(42,0,w-187,h),12.5,bold=True)
    C.text(button.summary,C.R(w-150,0,117,h),11.5,color=dim,align="right")
    if button.isEnabled():
        C.symbol("chevron.down",C.R(w-27,0,20,h),10,dim)


def diagram(x,side,area,preview):
    """Scaled safe areas, always labeled by role, AX origin in the top left."""
    left,top,w,h = area
    scale = min(173/w,94/h)
    width,height = round(w*scale),round(h*scale)
    px,py = x+round((196-width)/2),347+round((96-height)/2)
    rows = []
    for idx,(role,(a,b,c,d)) in enumerate(preview):
        if role!=side:
            continue
        tx,ty = px+(a-left)*scale+2,py+height-(b-top+d)*scale+2
        tw,th = max(c*scale-4,2),max(d*scale-4,2)
        rows.append((idx,C.R(tx,ty,tw,th)))
    return (px,py,width,height),rows


def _miniature(x,name,side,area,preview):
    (px,py,width,height),rows = diagram(x,side,area,preview)
    dim = A.NSColor.secondaryLabelColor()
    C.box(C.R(px,py,width,height),5,C.rgb(0x8892AB,.10),C.rgb(0x8991A5,.35))
    w,h = area[2:]
    label = f"{name}  ·  {w} × {h}"
    C.text(label,C.R(x,316,196,28),11.5,mono=True,color=dim,align="center")
    if not rows:
        C.symbol("display" if side=="mac" else "ipad.landscape",C.R(px,py,width,height),20,dim)
        return
    for idx,rect in rows:
        tw,th = rect.size
        color = C.rgb(COLORS[idx])
        C.box(rect,min(4,tw/2,th/2),color.colorWithAlphaComponent_(.86),color)
        if min(tw,th)>13:
            C.text(str(idx+1),rect,12,color=C.rgb(0xFFFFFF),align="center",bold=True)


def _prompt(existing):
    panel = A.NSAlert.alloc().init()
    panel.setMessageText_("保存双屏工作区")
    panel.setInformativeText_("在本机保存应用和窗口位置。请填写 1–24 字的名称。")
    field = A.NSTextField.alloc().initWithFrame_(C.R(0,0,280,26))
    field.setStringValue_(existing or "")
    field.setPlaceholderString_("例如「资料与笔记」")
    field.setAccessibilityLabel_("工作区名称")
    panel.setAccessoryView_(field)
    panel.addButtonWithTitle_("保存")
    panel.addButtonWithTitle_("取消")
    panel.window().setInitialFirstResponder_(field)
    return str(field.stringValue()).strip() if panel.runModal()==1000 else None


class Desk:
    def __init__(self):
        self.book = None
        self.keys = set()
        self.choice = None
        self.options = ()
        self.portrait = False
        self.sample = None
        self.reset()

    def reset(self,name=None):
        self.name = name
        self.plan = self.book.plans[name] if name else S.Plan()
        self.preview = ()
        self.gather = False
        self.drag = self.hover = None

    @property
    def dirty(self):
        return self.plan != (self.book.plans[self.name] if self.name else S.Plan())

    def open(self):
        self.gather = False
        if self.book is None:
            try:
                self.book = Library(SDK.data_dir("touchport"))
            except OSError as e:
                raise L.Refused("本地工作区目录不可用。") from e
            if self.book.plans:
                self.reset(next(iter(self.book.plans)))

    def build(self,add,controls):
        before = set(controls)
        add("plans","新工作区",(17,461,182,38),"picker")
        add("new","新建",(204,461,57,38))
        add("design","分屏设计…",(266,461,102,38))
        controls["design"].setToolTip_("自由拖动分区、调整分隔线。未接平板也可编辑。")
        add("more","管理工作区",(373,461,40,38))
        controls["more"].symbol = "ellipsis"
        for i in range(S.LIMIT):
            y = 273-i*42
            add(f"entry{i}","调整窗口",(17,y,354,36),"member")
            add(f"remove{i}","移出工作区",(375,y,38,36),"ghost")
            controls[f"remove{i}"].symbol = "minus.circle"
        add("add","+  添加应用",(17,99,126,36))
        add("tile","自动平铺",(150,99,126,36))
        add("gather","收回预览",(283,99,130,36))
        add("save","保存布局…",(104,11,108,36))
        add("apply","应用布局",(219,11,194,36),"primary")
        controls["add"].setToolTip_("选择已运行的应用，记录当前普通窗口的位置")
        controls["tile"].setToolTip_("每屏单独平铺。横屏优先左右，竖屏优先上下")
        self.keys = set(controls)-before

    def refresh(self,layout,controls,busy):
        self.drag = self.hover = None
        self.preview,self.areas = (),{}
        self.sample = None
        count = len(self.plan.members)
        ready = False
        try:
            self.areas = S.screens(layout)
            ready = True
            self.other = "Mac" if L.mac(layout)["builtin"] else "另一屏"
            self.preview = self.plan.project(layout,gather=self.gather)
            info = ("确认后只收回所选窗口，保存的双屏位置不变。" if self.gather else
                    "拖动编号换屏，点应用行调整位置。" if count else
                    "可记住 4 个不同应用的窗口，每个应用选一个。")
            if S.overlap(self.preview):
                info = "有窗口重叠，可用「自动平铺」分开。"
        except L.Refused as e:
            info = str(e)
            if not ready and count:
                sample = D.Studio(self.plan,None,self.portrait)
                if not sample.warning:
                    self.sample = sample
        writable = not busy and not self.gather
        name = (self.name or "新工作区") + ("  ·  未保存" if self.dirty else "")
        C.state(controls["plans"],caption=name,enabled=bool(writable and self.book and self.book.plans))
        controls["plans"].setToolTip_("选择已保存的工作区" if not self.name else self.name)
        C.state(controls["new"],enabled=bool(writable and (self.name or count)))
        C.state(controls["design"],enabled=writable)
        C.state(controls["more"],enabled=bool(writable and self.name))
        for i in range(S.LIMIT):
            row,remove = controls[f"entry{i}"],controls[f"remove{i}"]
            row.setHidden_(i>=count)
            remove.setHidden_(i>=count or self.gather)
            if i>=count:
                continue
            m = self.plan.members[i]
            role = "mac" if self.gather else m.side
            side = self.other if role=="mac" and ready else "另一屏" if role=="mac" else "平板"
            mode = "平铺" if self.plan.tiled or self.gather else MODES.get(m.box,"记录位置")
            row.app_name,row.summary = m.name,side+"  ·  "+mode
            row.setFrame_(C.R(17,273-i*42,396 if self.gather else 354,36))
            C.state(row,caption=f"{i+1}　{m.name}，{side}，{mode}",enabled=writable and ready)
            row.setNeedsDisplay_(True)
            row.setToolTip_(f"{m.name}  ·  {m.bundle}")
            C.state(remove,caption="移出"+m.name,enabled=writable)
            remove.setToolTip_("从工作区移出"+m.name)
        C.state(controls["add"],enabled=writable and ready and count<S.LIMIT)
        C.state(controls["tile"],active=self.plan.tiled or self.gather,
                enabled=bool(writable and count and ready))
        C.state(controls["gather"],active=self.gather,caption="返回双屏" if self.gather else "收回预览",
                enabled=not busy and bool(self.gather or ready and any(
                    m.side=="tablet" for m in self.plan.members)))
        controls["gather"].setToolTip_("返回双屏布局" if self.gather else "先预览把所选窗口排回另一屏的效果")
        C.state(controls["save"],enabled=bool(writable and self.book and count and self.dirty))
        C.state(controls["apply"],enabled=bool(not busy and self.preview),
                caption="收回到"+self.other if self.gather and ready else "应用布局")
        if self.book is None:
            info = "本地工作区不可用，本次调整不能保存。"
        return info

    def draw(self):
        dim = A.NSColor.secondaryLabelColor()
        C.box(C.R(18,318,394,134),12,C.rgb(0x8491A8,.072))
        if self.areas:
            _miniature(18,self.other,"mac",self.areas["mac"],self.preview)
            _miniature(216,"平板","tablet",self.areas["tablet"],self.preview)
            if self.hover and self.drag is not None:
                x = 18 if self.hover=="mac" else 216
                color = C.rgb(COLORS[self.drag])
                C.box(C.R(x+2,320,190,130),10,color.colorWithAlphaComponent_(.13),color)
                C.box(C.R(x+39,370,116,28),8,color)
                C.text(f"松开放置 {self.drag+1} 号",C.R(x+39,370,116,28),12,bold=True,
                       color=C.rgb(0xFFFFFF),align="center")
        elif self.sample:
            # Example rectangles stay out of the Apply / Gather path.
            preview = tuple((t.side,t.rect) for t in self.sample.tiles)
            _miniature(18,"示例 Mac","mac",self.sample.areas["mac"],preview)
            _miniature(216,"示例平板","tablet",self.sample.areas["tablet"],preview)
        else:
            C.text("未连接时可先点「分屏设计…」",C.R(20,325,390,112),13,color=dim,align="center")
        if not self.plan.members:
            C.symbol("rectangle.stack.badge.plus",C.R(180,235,70,43),27,dim)
            C.text("记录常用的双屏布局",C.R(19,204,392,26),14,bold=True,align="center")
            C.text("先摆好窗口，再点「添加应用」逐个记录。",C.R(19,171,392,26),
                   12,color=dim,align="center")
        C.box(C.R(18,89,394,1),0,C.rgb(0x898F98,.21))

    def pointer(self,phase,point):
        """Drag across the miniature screens to change the draft only."""
        if phase=="down":
            self.drag = self.hover = None
            if self.gather or not self.preview:
                return False
            for x,side in ((18,"mac"),(216,"tablet")):
                _,rows = diagram(x,side,self.areas[side],self.preview)
                for index,frame in reversed(rows):
                    if A.NSPointInRect(point,frame):
                        self.drag = index
                        return False
        if self.drag is None:
            return False
        index = self.drag
        member = self.plan.members[index]
        target = "tablet" if member.side=="mac" else "mac"
        x = 18 if target=="mac" else 216
        self.hover = target if A.NSPointInRect(point,C.R(x,318,196,134)) else None
        if phase=="up":
            apply = self.hover is not None
            self.drag = self.hover = None
            if apply:
                self.plan = self.plan.edit(index,member.placed(target,member.box))
                return True
        return False

    def menu(self,owner,sender,items):
        """Dispatch only after the menu closes and the snapshot is rechecked."""
        menu = A.NSMenu.alloc().initWithTitle_("双屏工作区")
        menu.setAutoenablesItems_(False)
        self.choice = None
        for i,item in enumerate(items):
            if item is None:
                menu.addItem_(A.NSMenuItem.separatorItem())
                continue
            label,value = item
            mi = menu.addItemWithTitle_action_keyEquivalent_(label,"chooseWorkspace:","")
            mi.setTag_(i)
            mi.setTarget_(owner)
            mi.setEnabled_(value is not None)
        menu.popUpMenuPositioningItem_atLocation_inView_(None,C.P(0,0),sender)
        choice,self.choice = self.choice,None
        if choice is not None and 0<=choice<len(items) and items[choice]:
            return items[choice][1]
        return None

    def can_leave(self):
        return not self.dirty or C.alert("放弃未保存的布局？","已移动的窗口会保留现有位置。",
                                         ("取消","放弃更改"))==1

    def save(self,*,copy=False):
        current = self.name if not copy else None
        name = _prompt(current)
        if name is None:
            return ""
        self.book.save(name,self.plan,replacing=current)
        self.reset(name)
        return "已在本机保存「"+name+"」。"

    def manage(self,owner,sender):
        picked = self.menu(owner,sender,[("另存为新工作区…","copy"),("重命名并保存…","rename"),
                                       None,("移除这个工作区…","delete")])
        if picked in ("copy","rename"):
            return self.save(copy=picked=="copy")
        if picked=="delete" and C.alert("移除「"+self.name+"」？",
                "从本机移除布局和未保存的调整。已摆好的窗口保持原位。",
                ("取消","移除"))==1:
            self.book.delete(self.name)
            self.reset(next(iter(self.book.plans),None))
            return "已移除工作区。"
        return ""

    def add(self,owner,sender,layout):
        apps = W.choices()
        selected = {m.bundle for m in self.plan.members}
        offered = [(a.name,(a,) if a.bundle and a.bundle not in selected else None) for a in apps]
        carry = tuple(a for a in self.options if a in apps and a.bundle and a.bundle not in selected)
        if carry and len(carry)+len(selected)<=S.LIMIT:
            offered = [("记录已选应用  ·  "+"、".join(a.name for a in carry),carry),None,*offered]
        if not any(row and row[1] for row in offered):
            raise L.Refused("请先打开另一个应用的普通窗口。")
        choice = self.menu(owner,sender,offered)
        if choice is None:
            return
        self.check(owner,layout)
        plan = self.plan
        for app in choice:
            S.resolve(app.bundle,app.name,apps)
            plan = plan.add(S.capture(app,layout))
        self.plan = plan

    @staticmethod
    def check(owner,layout):
        if owner.snapshot!=layout or SDK.dp_layout()!=layout:
            raise L.Refused("屏幕布局刚刚变化，请重新选择。")

    def adjust(self,owner,sender,index,layout):
        m = self.plan.members[index]
        side = "mac" if m.side=="tablet" else "tablet"
        target = self.other if side=="mac" else "平板"
        items = [("改放到"+target,"side"),("重新记录窗口位置","capture")]
        if not self.plan.tiled:
            items += [None,*[(title,k) for k,title in MODES.items()]]
        option = self.menu(owner,sender,items)
        if option is None:
            return
        self.check(owner,layout)
        if option=="side":
            self.plan = self.plan.edit(index,m.placed(side,m.box))
        elif option=="capture":
            app = S.resolve(m.bundle,m.name,W.choices())
            self.plan = self.plan.edit(index,S.capture(app,layout)).tile(False)
        else:
            self.plan = self.plan.edit(index,m.placed(m.side,option))

    def action(self,owner,key,sender,layout):
        if key=="apply":
            owner.task = self.plan.begin(layout,self.preview,gather=self.gather)
        elif key=="gather":
            self.gather = not self.gather
        elif self.gather:
            return ""
        elif key=="tile":
            self.plan = self.plan.tile(not self.plan.tiled)
        elif key=="add":
            self.add(owner,sender,layout)
        elif key.startswith("entry"):
            self.adjust(owner,sender,int(key[-1]),layout)
        elif key.startswith("remove"):
            self.plan = self.plan.edit(int(key[-1]),None)
        elif key=="new" and self.can_leave():
            self.reset()
        elif key=="plans":
            name = self.menu(owner,sender,[(n,n) for n in self.book.plans])
            if name and self.can_leave():
                self.reset(name)
        elif key=="save":
            return self.save()
        elif key=="more":
            return self.manage(owner,sender)
        return ""
