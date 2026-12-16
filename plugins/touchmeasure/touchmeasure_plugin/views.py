"""Tablet overlay and Mac instrument panel. The shared plan has logical coordinates."""
import AppKit as A
import objc

from . import _chrome as C
from . import geometry as G
from . import session as S
from . import paint as P

SIZE = (844,540)
SHEET = (18,161,520,310)
TINT = 0x087763
NAMES = {**G.KINDS,"edit":"编辑","snap":"吸附","step":"退点","finish":"完成",
         "undo":"撤回","redo":"重做","delete":"删除","clear":"清空",
         "left":"←","right":"→","up":"↑","down":"↓",
         "start":"平板测量","stop":"结束","switch":"看记录","dock":"上移",
         "prev":"上页","next":"下页","copy":"复制记录","base":"设为基准",
         "tilted":"斜拍练习","front":"正视图","pdf":"测量单 PDF…"}
HELP = {
    "left":"所选测点左移 1 pt","right":"所选测点右移 1 pt",
    "up":"所选测点上移 1 pt","down":"所选测点下移 1 pt",
    "snap":"吸附到已有端点及近似水平、竖直的方向",
    "base":"选择已知长度线段，或用面积工具依次标出已知矩形的四角。",
    "tilted":"切换斜拍垫板和庭院两份独立练习",
    "front":"只在 Mac 显示还原比例后的测点，平板仍按原画面测量",
    "edit":"点端点或边线选中，拖动端点调整，拖边线整体移动",
    "copy":"复制表格到本机，包含测量值、折线与面积各边的分段和分类合计",
    "pdf":"导出全部测点、计算结果及分段的 PDF。平板测量时请先点结束。",
    "step":"移除尚未完成的最后一个点",
    "finish":"完成折线或闭合面积",
    "clear":"清空本页测点、定标与结果，可撤回",
    "dock":"把工具栏移到平板另一侧",
    "stop":"收回平板工具，保留这一轮的记录",
    "switch":"切换庭院练习和最后一轮平板记录",
    "start":"只在确认的扩展副屏上开始，结束后在 Mac 上保留本轮结果",
}
TOOLS = ("line","path","angle","area","edit","snap")
EDIT = ("step","finish","undo","redo","delete")


class MDPMeasureButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        C.draw_button(self)


class MDPMeasureSheet(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        P.draw(self,self.owner)

    @objc.python_method
    def send(self,phase,event):
        if self.owner:
            p = tuple(self.convertPoint_fromView_(event.locationInWindow(),None))
            self.owner.pointer(self,phase,p)

    def mouseDown_(self,event):
        self.send("begin",event)

    def mouseDragged_(self,event):
        self.send("move",event)

    def mouseUp_(self,event):
        self.send("end",event)


class MDPMeasurePanel(A.NSView):
    def drawRect_(self,dirty):
        ctl = self.owner
        if not ctl:
            return
        s = ctl.session
        plan = s.plan
        title = ("斜拍练习" if ctl.is_tilted else "庭院练习" if ctl.example else
                 "平板测量中" if ctl.live else "上次平板记录")
        sub = A.NSColor.secondaryLabelColor()
        shade = C.rgb(0x8EA4AE,.115)
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        C.text("双屏量尺",C.R(20,492,110,32),20,bold=True)
        C.text(title,C.R(122,494,128,28),13,bold=True,color=C.rgb(0x54D7BC if C.dark() else TINT))
        info = ("正视图只读" if ctl.front else "只同步测点" if ctl.live else "60 × 40 cm 垫板" if ctl.is_tilted
                else "参照线长 6 m" if ctl.example else "仅本次保留")
        C.text(info,C.R(227,494,121,28),12,color=sub)
        C.box(A.NSInsetRect(C.R(*SHEET),-1,-1),2,shade,C.rgb(0x8294A3,.4))
        C.box(C.R(554,16,272,456),14,shade)
        chosen = plan.chosen
        label = ("正在调整" if s.target else "描点中") if s.pending or s.proposed else (
                 f"#{chosen.no}  ·  "+G.KINDS[chosen.kind] if chosen else "当前测量")
        C.text(label,C.R(570,436,120,26),13,bold=True)
        value,extra = s.readout()
        C.text(value,C.R(570,398,238,40),24 if len(value)<=15 else 18,bold=True,mono=True)
        C.text(extra or ("基准锁定" if plan.locked(plan.selected) else "当前单位  ·  "+
                           (plan.scale.unit if plan.scale else "逻辑点")),
               C.R(571,374,238,23),12,color=sub)
        C.text(f"共 {len(plan.items)} 项",C.R(571,337,105,33),12,color=sub)
        if not plan.items:
            C.text("完成后在此选取记录",C.R(570,235,238,32),13,color=sub,align="center")
        C.box(C.R(570,188,238,1),0,C.rgb(0x818B98,.22))
        label = ("四角  ·  "+plan.plane.label() if plan.plane else
                 f"基准  #{plan.scale.no}  ·  {plan.scale.length:.12g} {plan.scale.unit}" if plan.scale else
                 "用已知矩形校正斜拍画面" if ctl.quad else "选线段或四边形定标")
        C.text(label,C.R(570,157,240,25),13,bold=True)
        C.text("仅估算框内同平面的尺寸。" if plan.plane else "缩放或移动底图后需重新测量。",
               C.R(570,83,242,27),12,color=sub)
        explanation = ("点选记录查看位置。新一轮测量将替换上次结果。" if ctl.read_only else
                       "在平板上继续测量。Mac 正视图只显示校正后的测点。" if ctl.front and ctl.live else
                       "正视图可查看结果。点「原测点」返回练习。" if ctl.front else s.hint)
        C.text(ctl.message or explanation,C.R(20,29,516,26),13,
               color=A.NSColor.systemOrangeColor() if ctl.warning or s.notice else A.NSColor.labelColor())
        C.text("用面积工具沿已知矩形依次点四角，或测一条已知长度的线段。" if not plan.scale else
               "四角定标只适用于静止平面。透视和点位误差会影响结果。" if plan.plane else
               "按基准线同比换算，适用于同一比例的平面图。实际尺寸请另行核实。",
               C.R(20,9,516,21),12,color=sub)


class MDPMeasureStrip(A.NSView):
    def mouseDown_(self,event):
        pass  # Empty toolbar space must never place a measurement.

    def drawRect_(self,dirty):
        c = self.owner
        if not c:
            return
        w,h = self.bounds().size
        C.box(A.NSInsetRect(self.bounds(),1,1),14,A.NSColor.windowBackgroundColor(),
              C.rgb(0x79889A,.3))
        s = c.session
        if c.setup_open:
            C.text("正在定标   ·   请在 Mac 确认 1 → 2 和 2 → 3 的长度",C.R(14,h-32,w-28,28),
                   13,bold=True,align="center")
            return
        value,extra = s.readout()
        detail = value+("  ·  "+extra if extra and w>560 else "")
        C.text(detail,C.R(15,h-32,w*.36,28),14,bold=True,mono=True)
        C.text(s.hint,C.R(w*.38,h-32,w*.62-14,28),12,align="right",
               color=A.NSColor.systemOrangeColor() if s.notice else A.NSColor.secondaryLabelColor())


def create_button(ctl,parent,key,rect):
    return C.button(MDPMeasureButton,parent,ctl,rect,key,NAMES.get(key,"测量记录"),
                    tip=HELP.get(key),style="primary" if key in ("start","stop","copy") else "plain",
                    accent=TINT)


def sheet(ctl,rect,overlay):
    view = MDPMeasureSheet.alloc().initWithFrame_(C.R(*rect))
    view.owner = ctl
    view.overlay = overlay
    return view


def controls(ctl):
    w,h = SIZE
    flags = A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable
    win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        C.R(0,0,w,h),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_("双屏量尺  ·  TouchMeasure")
    win.setReleasedWhenClosed_(False)
    win.setTabbingMode_(A.NSWindowTabbingModeDisallowed)
    win.setCollectionBehavior_(A.NSWindowCollectionBehaviorFullScreenNone)
    win.setDelegate_(ctl)
    panel = MDPMeasurePanel.alloc().initWithFrame_(C.R(0,0,w,h))
    panel.owner = ctl
    win.setContentView_(panel)
    canvas = sheet(ctl,SHEET,False)
    panel.addSubview_(canvas)
    b = {}
    def add(key,*area):
        b[key] = create_button(ctl,panel,key,area)
    add("switch",570,489,110,36)
    add("start",684,489,142,36)
    add("tilted",350,489,100,36)
    add("front",455,489,104,36)
    for row,keys in enumerate((TOOLS,(*EDIT,"clear"))):
        for i,key in enumerate(keys):
            add(key,17+i*87.3,110-row*44,84,38)
    for key in S.NUDGE:
        add(key,17,66,56,38)
    add("prev",683,337,60,32)
    add("next",748,337,60,32)
    for i in range(S.COLS):
        add(str(i),569,300-i*35,241,32)
    add("base",718,114,93,36)
    add("copy",569,33,103,40)
    add("pdf",677,33,133,40)
    ctl.value = A.NSTextField.alloc().initWithFrame_(C.R(570,118,82,28))
    ctl.value.setPlaceholderString_("长度")
    ctl.value.setFont_(A.NSFont.systemFontOfSize_(14))
    ctl.value.setAccessibilityLabel_("线段的已知长度")
    ctl.value.setStringValue_("6")
    ctl.unit = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(C.R(655,115,62,32),False)
    ctl.unit.setAccessibilityLabel_("定标单位")
    ctl.unit.addItemsWithTitles_(list(G.UNITS))
    ctl.unit.selectItemAtIndex_(2)
    panel.addSubview_(ctl.value)
    panel.addSubview_(ctl.unit)
    return win,panel,canvas,b


def overlay(ctl):
    flags = A.NSWindowStyleMaskBorderless | A.NSWindowStyleMaskNonactivatingPanel
    win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        C.R(0,0,960,600),flags,A.NSBackingStoreBuffered,False)
    win.setTitle_("平板测量图层")
    win.setOpaque_(False)
    win.setBackgroundColor_(A.NSColor.clearColor())
    win.setReleasedWhenClosed_(False)
    win.setHasShadow_(False)
    win.setHidesOnDeactivate_(False)
    win.setLevel_(A.NSFloatingWindowLevel+2)
    win.setCollectionBehavior_(A.NSWindowCollectionBehaviorMoveToActiveSpace |
                               A.NSWindowCollectionBehaviorFullScreenAuxiliary)
    win.setIgnoresMouseEvents_(True)
    layer = sheet(ctl,(0,0,960,600),True)
    win.setContentView_(layer)
    strip = MDPMeasureStrip.alloc().initWithFrame_(C.R(0,0,688,124))
    strip.owner = ctl
    layer.addSubview_(strip)
    controls = {key:create_button(ctl,strip,key,(0,0,56,38)) for key in (*TOOLS,*EDIT,*S.NUDGE,"dock","stop")}
    return win,layer,strip,controls


def edit_row(buttons,tablet,width,edit):
    keys = (*S.NUDGE,*EDIT[2:]) if edit else EDIT
    for key in (*EDIT,*S.NUDGE):
        buttons[key].setHidden_(key not in keys)
    full = (*keys,"stop" if tablet else "clear")
    cell = ((width-18) if tablet else 524)/len(full)
    for i,key in enumerate(full):
        buttons[key].setFrame_(C.R((10 if tablet else 17)+i*cell,9 if tablet else 66,cell-3.3,38))


def place(ctl):
    w,h = ctl.layer.bounds().size
    width = min(688.,w-16.)
    ctl.strip.setFrame_(C.R(round((w-width)/2),h-136 if ctl.top else 12,width,124))
    cell = (width-18)/(len(TOOLS)+1)
    for i,key in enumerate((*TOOLS,"dock")):
        ctl.pad_buttons[key].setFrame_(C.R(10+i*cell,50,cell-3,38))
    edit_row(ctl.pad_buttons,True,width,ctl.session.kind=="edit")
    ctl.strip.setNeedsDisplay_(True)
