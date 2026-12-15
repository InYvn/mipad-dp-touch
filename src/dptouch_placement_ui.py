"""A local, reversible arrangement panel for the DP-in secondary screen."""
import AppKit as A
import objc

import dptouch_arrangement as ARR
import dptouch_mirror as M


W,H = 484,470
R = A.NSMakeRect
P = A.NSMakePoint
DEMO = ARR.Layout(1,2,(1440,900),(1704,1136),(1440,-118),(0,0))
BUTTONS = ("left","right","top","bottom","align0","align1","align2","reset","apply")
DIAGRAM = (37,251,W-74,154)
DROP_ZONE = (20,238,W-40,181)


def _color(value,alpha=1.):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        ((value>>16)&255)/255,((value>>8)&255)/255,(value&255)/255,alpha)


def _box(rect,radius,fill,stroke=None):
    shape = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect,radius,radius)
    fill.setFill()
    shape.fill()
    if stroke:
        stroke.setStroke()
        shape.setLineWidth_(1.)
        shape.stroke()
    return shape


def _text(label,rect,size=13,*,fg=None,bold=False,align="left"):
    style = A.NSMutableParagraphStyle.alloc().init()
    style.setAlignment_({"left":A.NSTextAlignmentLeft,"right":A.NSTextAlignmentRight,
                         "center":A.NSTextAlignmentCenter}[align])
    style.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    attributes = {A.NSFontAttributeName:A.NSFont.systemFontOfSize_weight_(size,.43 if bold else .04),
                  A.NSForegroundColorAttributeName:fg or A.NSColor.labelColor(),
                  A.NSParagraphStyleAttributeName:style}
    line = A.NSAttributedString.alloc().initWithString_attributes_(label,attributes)
    height = min(rect.size.height,line.size().height+1)
    line.drawInRect_(R(rect.origin.x,round(A.NSMidY(rect)-height/2),rect.size.width,height))


def _display(box,size,label,tablet):
    x,y,w,h = box
    if min(w,h)<=9:
        _box(R(x,y,w,h),1,_color(0x3670DB if tablet else 0x6D7584))
        return
    x,y,w,h = x+3,y+3,w-6,h-6
    _box(R(x,y,w,h),min(h/3,w/3,10),_color(0x242934),_color(0x848FAB,.62))
    if min(w,h)<18:
        return
    frame = R(x+3,y+3,w-6,h-6)
    path = A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(frame,6,6)
    colors = (0x216C86,0x155749) if tablet else (0x5676B0,0x344771)
    gradient = A.NSGradient.alloc().initWithStartingColor_endingColor_(*map(_color,colors))
    gradient.drawInBezierPath_angle_(path,-45.)
    if not tablet and h>39:
        _box(R(x+5,y+h-10,w-10,6),2,_color(0xFFFFFF,.43))
    if w>56 and h>24:
        detailed = w>=108 and h>=57
        mid = y+h/2
        _text(label,R(x+4,mid-12+(8 if detailed else 0),w-8,24),13,
              fg=_color(0xFFFFFF),bold=True,align="center")
        if detailed:
            _text(f"{size[0]} × {size[1]}",R(x+2,mid-25,w-4,20),11.5,
                  fg=_color(0xFFFFFF,.82),align="center")


def _crossing(a,b,edge):
    """The green band describes only the length shared by the two displays."""
    x,y,w,h = a
    u,v,r,s = b
    if edge in ("left","right"):
        start,end = max(y,v),min(y+h,v+s)
        strip = R((x if edge=="left" else x+w)-2,start,4,end-start)
    else:
        start,end = max(x,u),min(x+w,u+r)
        strip = R(start,(y if edge=="bottom" else y+h)-2,end-start,4)
    _box(strip,2,_color(0x28BC84))
    center = A.NSMidX(strip),A.NSMidY(strip)
    _box(R(center[0]-12,center[1]-12,24,24),12,_color(0xFFFFFF),_color(0x148660,.28))
    symbol = {"left":"←","right":"→","top":"↑","bottom":"↓"}[edge]
    _text(symbol,R(center[0]-12,center[1]-12,24,24),16,fg=_color(0x087E5C),bold=True,align="center")


class MDPPlacementButton(A.NSButton):
    def acceptsFirstMouse_(self,event):
        return True

    def drawRect_(self,dirty):
        w,h = self.bounds().size
        primary = str(self.identifier())=="apply"
        enabled = self.isEnabled()
        active = enabled and (primary or self.chosen)
        if active:
            color = _color(0x2868D7 if not self.isHighlighted() else 0x164690)
            text = _color(0xFFFFFF)
        elif not enabled and self.chosen:
            color = _color(0x508AEC,.21)
            text = A.NSColor.secondaryLabelColor()
        else:
            color = _color(0x8992A4,.20 if self.isHighlighted() else .10)
            text = A.NSColor.labelColor() if enabled else A.NSColor.disabledControlTextColor()
        _box(R(1,1,w-2,h-2),9,color)
        _text(str(self.title()),R(3,0,w-6,h),12.5,bold=active,fg=text,align="center")


class MDPPlacementDiagram(A.NSView):
    def acceptsFirstMouse_(self,event):
        return True

    def resetCursorRects(self):
        layout = getattr(self,"target_layout",None)
        if layout and self.editable:
            self.addCursorRect_cursor_(R(*layout.diagram(DIAGRAM)[1]),A.NSCursor.openHandCursor())

    def mouseDown_(self,event):
        self.window().delegate().begin_drag(self.convertPoint_fromView_(event.locationInWindow(),None))

    def mouseDragged_(self,event):
        self.window().delegate().update_drag(self.convertPoint_fromView_(event.locationInWindow(),None))

    def mouseUp_(self,event):
        self.window().delegate().update_drag(self.convertPoint_fromView_(event.locationInWindow(),None),True)

    def drawRect_(self,dirty):
        A.NSColor.windowBackgroundColor().setFill()
        A.NSRectFill(self.bounds())
        target = getattr(self,"target_layout",None)
        if not target:
            return
        dim = A.NSColor.secondaryLabelColor()
        _text(self.heading,R(21,427,W-158,34),15,bold=True)
        _text(self.badge,R(W-136,427,115,34),12,fg=dim,align="right")
        _box(R(20,209,W-40,210),14,_color(0x8699B8,.09),_color(0x8699B8,.19))
        a,b = target.diagram(DIAGRAM)
        _display(a,target.main,"主屏",False)
        _display(b,target.panel,"小米平板",True)
        _crossing(a,b,target.edge)
        if self.dragging:
            label = "拖至四边可对齐，移到框外松手可取消"
        else:
            label = ("拖动平板调整位置  ·  " if self.editable else "")+f"绿线为跨屏区域，长 {target.common} 点"
        _text(label,R(26,213,W-52,31),11.5,fg=dim,align="center")
        _text("平板位置",R(22,159,83,36),13)
        _text("边缘对齐",R(22,113,83,36),13)
        _box(R(21,101,W-42,1),0,_color(0x8693A7,.21))
        _text(self.message,R(20,58,W-40,40),12,fg=dim,align="center")


def _blocker(app):
    if not app.enabled or app._quitting:
        return "桥接已暂停，当前仅供预览。"
    if getattr(app,"_pen_guide_window",None) is not None:
        return "请先完成笔尖对齐或黑边测量。"
    plugins = getattr(app,"_plug_ctls",{})
    stage = plugins.get("touchstage")
    port = plugins.get("touchport")
    if getattr(stage,"live",None):
        return "请先结束双屏放映，再调整平板位置。"
    if getattr(port,"task",None):
        return "请等窗口投送完成。"
    if (getattr(stage,"job",None) or getattr(stage,"modal",False) or
            getattr(plugins.get("touchink"),"exporting",False)):
        return "请等批注或讲稿完成读写后再试用。"
    return ""


class MDPPlacementPanel(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.current = self.proposal = None
        self.drag = None
        self.message = ""
        self.controlled = False
        style = A.NSWindowStyleMaskTitled|A.NSWindowStyleMaskClosable
        self.win = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            R(0,0,W,H),style,A.NSBackingStoreBuffered,False)
        self.win.setTitle_("平板摆放")
        self.win.setFloatingPanel_(True)
        self.win.setReleasedWhenClosed_(False)
        self.win.setHidesOnDeactivate_(False)
        self.win.setDelegate_(self)
        self.view = MDPPlacementDiagram.alloc().initWithFrame_(R(0,0,W,H))
        self.win.setContentView_(self.view)
        self.buttons = {}
        for i,key in enumerate(BUTTONS):
            if i<4:
                rect = R(106+i*91,159,86,36)
            elif i<7:
                rect = R(106+(i-4)*121,113,116,36)
            elif i==7:
                rect = R(21,15,154,38)
            else:
                rect = R(184,15,279,38)
            b = MDPPlacementButton.alloc().initWithFrame_(rect)
            b.setIdentifier_(key)
            b.setButtonType_(A.NSButtonTypeMomentaryChange)
            b.setBordered_(False)
            b.setTarget_(self)
            b.setAction_("choosePlacement:")
            b.chosen = False
            self.view.addSubview_(b)
            self.buttons[key] = b
        self.refresh()
        return self

    @objc.python_method
    def state(self,key,label,enabled,chosen=False):
        b = self.buttons[key]
        state = label,bool(enabled),chosen
        if getattr(b,"last_state",None)==state:
            return
        b.last_state = state
        if str(b.title())!=label:
            b.setTitle_(label)
            b.setAccessibilityLabel_(label)
        b.chosen = chosen
        b.setEnabled_(bool(enabled))
        b.setAccessibilityValue_("已选中" if chosen else "")
        b.setNeedsDisplay_(True)

    @objc.python_method
    def begin_drag(self,point):
        if self.app.mirror_preview.busy or not self.proposal:
            return
        if A.NSPointInRect(point,R(*self.proposal.diagram(DIAGRAM)[1])):
            self.drag = self.proposal,tuple(point)
            self.refresh(quick=True)

    @objc.python_method
    def update_drag(self,point,final=False):
        if self.drag is None:
            return
        before,(x,y) = self.drag
        if self.app.mirror_preview.busy:
            self.drag = None
            self.refresh()
            return
        self.proposal = before
        if max(abs(point[0]-x),abs(point[1]-y))>=4:
            self.proposal = before.snap(DROP_ZONE,point) or before
            self.message = ""
        if final:
            self.drag = None
        self.refresh(quick=not final)

    @objc.python_method
    def refresh(self,quick=False):
        session = self.app.mirror_preview
        own = isinstance(session.before,ARR.Change)
        phase = session.phase
        if own:
            self.drag = None
            self.controlled = True
            self.current = session.before.before
            self.proposal = session.before.opposite()
        else:
            live = self.current if quick else M.placement() if self.app.enabled and not session.busy else None
            if self.controlled or live!=self.current or self.proposal is None:
                self.drag = None
                self.current = live
                self.proposal = live or DEMO
                self.message = session.message if self.controlled else ""
                self.controlled = False
        d = self.proposal
        horizontal = d.edge in ("left","right")
        choices = ("顶部","居中","底部") if horizontal else ("左端","居中","右端")
        same = d==self.current
        editable = not session.busy
        for edge,label in zip(ARR.SIDES,ARR.LABELS):
            self.state(edge,label,editable,d.edge==edge)
        axis = int(horizontal)
        for i,label in enumerate(choices):
            self.state("align"+str(i),label,editable and d.main[axis]!=d.panel[axis],d.alignment==i)
        reason = _blocker(self.app)
        if own:
            heading = "平板位于主屏"+ARR.LABELS[ARR.SIDES.index(d.edge)]
            badge = {"starting":"正在试用","preview":"试用中","confirming":"正在确认",
                     "kept":"本次连接有效","stopping":"正在恢复"}[phase]
            tip = {"starting":"正在核对新位置，暂时不要更改系统显示设置。",
                   "preview":"请移动鼠标试试跨屏，倒计时结束将自动恢复。",
                   "confirming":"正在确认位置和两块屏幕的身份。",
                   "kept":"断开、暂停桥接或退出 App 后结束本次排列。",
                   "stopping":"正在核对系统是否已恢复原排列。"}[phase]
            self.state("reset","恢复原排列" if phase=="kept" else "结束试用",phase!="stopping")
            label = f"保留本次排列  ·  {session.seconds} 秒" if phase=="preview" else badge
            self.state("apply",label,phase=="preview" and session.seconds>0)
        else:
            heading = ("主屏与平板" if self.current else "双屏摆放示意")
            badge = ("当前排列" if same else "位置预览") if self.current else "仅供预览"
            if session.busy:
                tip = "请先结束镜像或扩展试用。"
            elif reason:
                tip = reason
            elif self.message:
                tip = self.message
            elif not self.current:
                tip = "需扩展桌面，仅连接主屏和一块已识别的小米副屏。"
            elif same:
                tip = "选择平板的实际位置，预览不会移动屏幕。"
            else:
                tip = "试用会移动副屏，窗口可能随之移动。15 秒内未确认会恢复。"
            self.state("reset","还原预览",editable and d!=(self.current or DEMO))
            self.state("apply","试用 15 秒",editable and self.current and not same and not reason and not self.drag)
        picture = (d,heading,badge,tip,editable,self.drag is not None)
        if getattr(self.view,"picture",None)==picture:
            return
        self.view.picture = picture
        self.view.target_layout = d
        self.view.editable,self.view.dragging = picture[-2:]
        self.win.invalidateCursorRectsForView_(self.view)
        self.view.heading,self.view.badge,self.view.message = heading,badge,tip
        self.view.setToolTip_(tip)
        self.view.setAccessibilityLabel_(heading+"，"+badge+"，"+tip)
        self.view.setNeedsDisplay_(True)

    def choosePlacement_(self,sender):
        if not sender.isEnabled() or self.drag:
            return
        key = str(sender.identifier())
        session = self.app.mirror_preview
        self.message = ""
        if session.busy:
            if isinstance(session.before,ARR.Change):
                if key=="reset":
                    session.stop()
                elif key=="apply" and session.phase=="preview":
                    session.keep()
        elif key=="apply":
            if self.current is None or self.current!=M.placement():
                self.refresh()
                self.message = "连接或排列刚刚变化，请重新确认。"
            elif not _blocker(self.app) and self.proposal!=self.current:
                mode = getattr(self.app.win,"mode_panel",None)
                if mode and mode.isVisible():
                    mode.orderOut_(None)
                self.app.brightness_probe.cancel()
                session.start(ARR.Change(self.current,self.proposal.edge,self.proposal.alignment))
                if session.busy:
                    self.app._disp_tick = 0
                else:
                    self.message = session.message
        elif key=="reset":
            self.proposal = self.current or DEMO
        elif key in ARR.SIDES:
            align = self.proposal.alignment
            self.proposal = self.proposal.place(key,align if align is not None else 1)
        elif key.startswith("align"):
            self.proposal = self.proposal.place(self.proposal.edge,int(key[-1]))
        self.refresh()

    def windowWillClose_(self,notification):
        self.drag = None
        session = self.app.mirror_preview
        if isinstance(session.before,ARR.Change) and session.phase!="kept":
            session.stop()

    @objc.python_method
    def show(self):
        if not self.win.isVisible():
            self.drag = None
            self.proposal = None
        self.refresh()
        self.win.center()
        for screen in A.NSScreen.screens():
            if self.current and int(screen.deviceDescription()["NSScreenNumber"])==self.current.primary:
                rect = screen.visibleFrame()
                bounds = self.win.frame()
                origin = P(round(A.NSMidX(rect)-bounds.size.width/2),
                           round(A.NSMidY(rect)-bounds.size.height/2))
                self.win.setFrameOrigin_(origin)
                break
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)


def open_panel(app):
    panel = getattr(app,"_placement_panel",None)
    if panel is None:
        app._placement_panel = panel = MDPPlacementPanel.alloc().init().configure(app)
    panel.show()


def tick(app):
    panel = getattr(app,"_placement_panel",None)
    if panel and panel.win.isVisible():
        panel.refresh()


def close(app):
    panel = getattr(app,"_placement_panel",None)
    if panel:
        panel.drag = None
        panel.win.orderOut_(None)
