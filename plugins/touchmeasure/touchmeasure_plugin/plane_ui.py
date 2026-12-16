"""Modeless read-back of both side lengths and the resulting point geometry."""
import AppKit as A

from . import _chrome as C
from . import geometry as G
from . import paint as P
from .session import QUAD


R,box,text,rgb = C.R,C.box,C.text,C.rgb
TINT = 0x087763


class MDPMeasurePlaneView(A.NSView):
    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        c = self.owner
        if not c or not c.setup_open:
            return
        dim = A.NSColor.secondaryLabelColor()
        ink = rgb(0x74DCC1 if C.dark() else TINT)
        plan = c.session.plan
        text("四角定标",R(20,486,130,40),21,bold=True)
        text(f"第 {plan.selected} 项   ·   核对四角顺序，填入同一矩形两条相邻边的长度。",
             R(149,488,660,36),13,color=dim)
        text("原始测点",R(22,449,160,28),14,bold=True)
        text("正视图预览",R(434,449,160,28),14,bold=True)
        if c.proposal:
            text(c.proposal.label(),R(582,449,237,28),13,bold=True,align="right",color=ink)
        for i in range(2):
            P.projection(c.session,(20+410*i,199,394,244),c.proposal,bool(i))
        text("第一条边    1 → 2",R(21,140,125,34),13,bold=True)
        text("第二条边    2 → 3",R(297,140,125,34),13,bold=True)
        text("单位",R(568,140,48,34),13,bold=True)
        text("正视图的 1 在左上角，2 在右上角。采用后锁定基准，所有记录换算为同一平面内的估计值。",
             R(22,100,802,28),13,color=dim)
        text(c.problem or ("斜拍练习的垫板为 60 × 40 cm。请先对照左图，再采用定标。" if c.is_tilted else
             "仅适合平面矩形。镜头畸变、纸面弯曲或高度差都会影响结果。"),
             R(22,65,800,28),13,color=A.NSColor.systemOrangeColor() if c.problem else ink,bold=True)
        text("取消可回到原测点。不会读取底图或修改原件。",R(22,16,388,32),12,color=dim)


def create(c,button):
    view = MDPMeasurePlaneView.alloc().initWithFrame_(R(0,0,844,540))
    view.owner = c
    inputs = []
    for label,x in (("1 到 2 的实际长度",148),("2 到 3 的实际长度",424)):
        field = A.NSTextField.alloc().initWithFrame_(R(x,141,120,31))
        field.setFont_(A.NSFont.systemFontOfSize_(15))
        field.setUsesSingleLineMode_(True)
        field.setAccessibilityLabel_(label)
        field.setPlaceholderString_("已知长度")
        field.setDelegate_(c)
        view.addSubview_(field)
        inputs.append(field)
    unit = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(R(610,140,100,34),False)
    unit.setAccessibilityLabel_("两条边共用单位")
    unit.addItemsWithTitles_(list(G.UNITS))
    unit.setTarget_(c)
    unit.setAction_("planeUnit:")
    view.addSubview_(unit)
    buttons = {}
    for key,title,x,w in (("stop","结束平板测量",440,135),("cancel","取消",590,90),("apply","采用定标",690,134)):
        buttons[key] = C.button(button,view,c,(x,12,w,39),key,title,action="planeAction:",
                                style="primary" if key=="apply" else "plain",accent=TINT)
    return view,tuple(inputs),unit,buttons


def update(c):
    if not c.setup_open:
        return
    a,b = [str(field.stringValue()).strip() for field in c.lengths]
    c.proposal,c.problem = None,""
    if a and b:
        try:
            c.proposal = c.session.plan.propose(a,b,str(c.plane_unit.titleOfSelectedItem()))
        except ValueError as e:
            c.problem = str(e)
    C.state(c.plane_buttons["apply"],enabled=bool(c.proposal))
    c.plane_buttons["stop"].setHidden_(not bool(c.live))
    c.setup.setNeedsDisplay_(True)


def enter(c):
    plan = c.session.plan
    if (c.setup_open or c.read_only or plan.scale or c.session.pending or not plan.chosen
            or plan.chosen.kind!="area" or len(plan.chosen.points)!=4):
        return
    demo = c.is_tilted and plan.chosen.points==QUAD
    c.setup_open = True
    c.plane_start = c.session,plan.items,plan.selected,c.live
    for field,value in zip(c.lengths,("60","40") if demo else ("","")):
        field.setStringValue_(value)
    c.plane_unit.selectItemAtIndex_(1 if demo else c.unit.indexOfSelectedItem())
    c.win.setContentView_(c.setup)
    c.win.makeFirstResponder_(c.lengths[0])
    update(c)
    c.refresh()


def leave(c,apply=False):
    if not c.setup_open:
        return
    expected = c.proposal
    c.win.makeFirstResponder_(None)
    if apply:
        update(c)
        plan = c.session.plan
        changed = c.plane_start!=(c.session,plan.items,plan.selected,c.live)
        if changed or not expected or expected!=c.proposal:
            c.problem = "测点或边长已变，请重新核对。"
            if changed:
                C.state(c.plane_buttons["apply"],enabled=False)
            c.setup.setNeedsDisplay_(True)
            return
        plan.apply_plane(c.proposal)
        c.note("已按四角定标。右上方可切换正视图。")
    c.setup_open = False
    c.plane_start = c.proposal = None
    c.problem = ""
    for field in c.lengths:
        field.setStringValue_("")
    c.win.setContentView_(c.view)
    c.refresh()
