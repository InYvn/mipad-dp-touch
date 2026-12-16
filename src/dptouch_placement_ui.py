"""Reversible relative positioning on an extended DP-in desktop."""
import AppKit as A
import objc

import dptouch_arrangement as ARR
import dptouch_desk as DESK
import dptouch_mirror as M
import dptouch_digitizer_ui as DIGITIZER
import dptouch_resolution_ui as MODE_TRIAL
import dptouch_scale_compare as D
import dptouch_scale_ui as SCALE
from dptouch_surface_ui import _color, _box, _text, action


W,H = 484,608
R = A.NSMakeRect
P = A.NSMakePoint
DEMO = ARR.Layout(1,2,(1440,900),(1704,1136),(1440,-118),(0,0))
BUTTONS = ("left","right","top","bottom","align0","align1","align2","reset","apply")
DIAGRAM = (37,297,W-74,154)
DROP_ZONE = (20,284,W-40,181)


def _companion_label(layout):
    if layout:
        screen = MODE_TRIAL._primary(layout.primary)
        name = screen.localizedName() if screen else None
        if isinstance(name,str) and name.strip():
            return name.strip()
    return "另一屏"


def _display(box,size,label,tablet,main):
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
    if main and h>39:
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
        _text(self.heading,R(21,564,W-158,34),15,bold=True)
        _text(self.badge,R(W-136,564,115,34),12,fg=dim,align="right")
        _text("平板档位",R(22,522,83,34),13)
        _box(R(20,255,W-40,210),14,_color(0x8699B8,.09),_color(0x8699B8,.19))
        a,b = target.diagram(DIAGRAM)
        _display(a,target.main,"另一屏" if target.tablet_primary else "主屏",False,not target.tablet_primary)
        _display(b,target.panel,"平板主屏" if target.tablet_primary else "小米平板",True,target.tablet_primary)
        _crossing(a,b,target.edge)
        if self.dragging:
            label = "拖至四边可对齐，移到框外松手可取消"
        else:
            label = ("拖动平板调整位置  ·  " if self.editable else "")+f"绿线为跨屏区域，长 {target.common} 点"
        _text(label,R(26,259,W-52,31),11.5,fg=dim,align="center")
        _text("主屏幕",R(22,205,83,36),13)
        _text("平板位置",R(22,159,83,36),13)
        _text("边缘对齐",R(22,113,83,36),13)
        _box(R(21,101,W-42,1),0,_color(0x8693A7,.21))
        _text(self.message,R(20,58,W-40,40),12,fg=dim,align="center")


def _blocker(app):
    if not app.enabled or app._quitting:
        return "桥接已暂停，当前仅供预览。"
    if getattr(app,"_pen_guide_window",None) is not None:
        return "请先完成笔尖对齐或黑边测量。"
    if DIGITIZER.active(app):
        return "请先结束数位板模式。"
    if getattr(getattr(app,"_input_check_ui",None),"area",None):
        return "请先结束触控检查。"
    if getattr(getattr(app,"_picture_ui",None),"area",None):
        return "请先结束画面检查。"
    plugins = getattr(app,"_plug_ctls",{})
    stage = plugins.get("touchstage")
    port = plugins.get("touchport")
    if getattr(stage,"live",None):
        return "请先结束双屏放映，再调整平板位置。"
    if getattr(plugins.get("touchproof"),"live",None):
        return "请先结束双屏对照，再调整平板位置。"
    if getattr(plugins.get("touchmeasure"),"live",None):
        return "请先结束平板测量，再调整平板位置。"
    if getattr(plugins.get("touchview"),"mode","sample")!="sample":
        return "请先结束单窗镜像，再调整平板位置。"
    if getattr(port,"task",None):
        return "请等窗口投送完成。"
    trace = plugins.get("touchtrace")
    if getattr(trace,"live",False) or getattr(trace,"choosing",False):
        return "请先收起透写底图，再调整平板位置。"
    if (getattr(stage,"job",None) or getattr(stage,"modal",False) or
            getattr(plugins.get("touchink"),"exporting",False)):
        return "请等批注或讲稿完成读写后再试用。"
    return ""


def _catalog(app,layout):
    if not layout:
        return DESK.Catalog.sample(DEMO)
    plan = D.read(app)
    if not plan:
        return None
    state = M.resolution(plan.device,combined=True)
    return DESK.Catalog.verified(layout,plan,state)


class MDPPlacementPanel(A.NSObject):
    @objc.python_method
    def configure(self,app):
        self.app = app
        self.current = self.proposal = None
        self.book = self.mode = None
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
        self.menu = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(R(105,523,358,30),False)
        self.menu.setTarget_(self)
        self.menu.setAction_("chooseMode:")
        self.menu.setAccessibilityLabel_("选择平板分辨率与刷新率，选择后仅预览")
        self.view.addSubview_(self.menu)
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
            self.buttons[key] = action(self.view,self,rect,key,"choosePlacement:")
        for i,key in enumerate(("tabletMain","otherMain")):
            self.buttons[key] = action(self.view,self,R(106+i*181,205,176,36),key,"choosePlacement:")
        for key,x,width in (("recall",21,265),("save",292,101),("forget",399,64)):
            self.buttons[key] = action(self.view,self,R(x,477,width,34),key,"choosePlacement:")
        self.refresh()
        return self

    @objc.python_method
    def state(self,key,label,enabled,chosen=False):
        self.buttons[key].update_label(label,enabled,chosen)

    @objc.python_method
    def favorite(self):
        if self.current:
            records = getattr(self.app,"cfg",{}).get("desk_favorites") or {}
            return DESK.Favorite.read(records.get(str(self.current.rotations[1])))

    @objc.python_method
    def sync_modes(self,editable):
        usable = bool(editable and not self.drag)
        book = self.book
        titles = book.titles if book else ["保持当前档位"]
        if titles!=getattr(self,"_titles",None):
            self.menu.removeAllItems()
            self.menu.addItemsWithTitles_(titles)
            self._titles = titles
        index = book.items.index(self.mode) if book else 0
        if self.menu.indexOfSelectedItem()!=index:
            self.menu.selectItemAtIndex_(index)
        self.menu.setEnabled_(usable and len(titles)>1)
        fav = self.favorite()
        match = book.favorite(self.proposal,self.mode) if book else None
        can_recall = fav and book and book.recall(fav)
        self.state("recall","载入 "+fav.label if fav else "本方向还没有常用组合",
                   usable and can_recall and fav!=match)
        self.state("save","替换常用" if fav else "记住组合",usable and match and match!=fav)
        self.state("forget","清除",usable and fav)
        role = ("保持当前主屏" if not fav or fav.tablet_primary is None else
                "平板作主屏" if fav.tablet_primary else "另一屏作主屏")
        self.buttons["recall"].setToolTip_(f"{role}。载入仅更新预览，仍需手动试用。" if can_recall else
            "当前没有完全匹配的分辨率或刷新率。" if fav else "可以按屏幕方向分别记住组合。")
        self.buttons["save"].setToolTip_("记住主屏、平板方向、位置、对齐和档位，接线时不会自动应用。"
            if match else "连接平板后请选择边缘对齐方式和系统可选的 HiDPI 档位。")
        self.buttons["forget"].setToolTip_("仅清除当前方向的常用组合。")

    @objc.python_method
    def fresh(self):
        if self.current is None or self.app.mirror_preview.busy:
            return False
        if self.book and self.book.state:
            self.app._sync_display(force=True)
        current = M.placement()
        if current==self.current and _catalog(self.app,current)==self.book:
            return True
        self.refresh()
        self.message = "连接、档位或排列刚刚变化，请重新确认。"
        return False

    @objc.python_method
    def ready_for_trial(self):
        if not self.fresh() or _blocker(self.app):
            return False
        if self.proposal.tablet_primary == self.current.tablet_primary:
            return True
        self.message = MODE_TRIAL.blocker(self.app)
        if self.message:
            return False
        # Both plain placement and a recalled mode combination change the
        # desktop as soon as the trial starts, before the later Save button.
        selection = self.current, self.proposal, self.book, self.mode
        target = "小米平板" if self.proposal.tablet_primary else _companion_label(self.current)
        effect = ("轻点平板将直接操作平板上的内容。" if self.proposal.tablet_primary else
                  "轻点平板将操作另一块屏幕上的内容。")
        answer = self.app._ask(f"仍要将「{target}」设为主屏吗？",
                               "使用 macOS 原生触控时，手指触控会切换到新主屏。"+effect,
                               ("取消", "仍要切换"))
        if answer != 1 or not self.win.isVisible():
            return False
        # AppKit's modal loop can outlive a connection or a display rescan.
        if selection != (self.current, self.proposal, self.book, self.mode) or not self.fresh():
            self.message = "连接、档位或排列刚刚变化，请重新确认。"
            return False
        self.message = _blocker(self.app) or MODE_TRIAL.blocker(self.app)
        return not self.message

    def chooseMode_(self,sender):
        if sender is not self.menu or not self.menu.isEnabled() or not self.book or self.drag:
            return
        index = self.menu.indexOfSelectedItem()
        if 0<=index<len(self.book.items) and (not self.current or self.fresh()):
            self.mode = self.book.items[index]
            self.proposal = self.book.resize(self.proposal,self.mode)
            self.message = ""
        self.refresh()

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
            catalog = self.book if quick else _catalog(self.app,live)
            if self.controlled or live!=self.current or catalog!=self.book or self.proposal is None:
                self.drag = None
                self.current = live
                self.book = catalog
                self.mode = catalog.current if catalog else None
                self.proposal = live or DEMO
                self.message = session.message if self.controlled else ""
                self.controlled = False
        d = self.proposal
        horizontal = d.edge in ("left","right")
        choices = ("顶部","居中","底部") if horizontal else ("左端","居中","右端")
        mode_change = self.book and self.mode!=self.book.current
        main_change = self.current and d.tablet_primary!=self.current.tablet_primary
        same = d==self.current and not mode_change
        editable = not session.busy
        if not quick:
            self.sync_modes(editable)
            other = _companion_label(self.current)
            self.state("tabletMain","小米平板",editable,d.tablet_primary)
            self.state("otherMain",other if len(other)<=16 else other[:15]+"…",editable,not d.tablet_primary)
            self.buttons["tabletMain"].setToolTip_("将小米平板设为主屏。单独切换主屏会保留相对位置。")
            self.buttons["otherMain"].setToolTip_(f"将{other}设为主屏。单独切换主屏会保留相对位置。")
        for edge,label in zip(ARR.SIDES,ARR.LABELS):
            self.state(edge,label,editable,d.edge==edge)
        axis = int(horizontal)
        for i,label in enumerate(choices):
            self.state("align"+str(i),label,editable and d.main[axis]!=d.panel[axis],d.alignment==i)
        reason = _blocker(self.app) or (MODE_TRIAL.blocker(self.app) if mode_change or main_change else "")
        if own:
            heading = "平板位于"+("另一屏" if d.tablet_primary else "主屏")+ARR.LABELS[ARR.SIDES.index(d.edge)]
            badge = {"starting":"正在试用","preview":"试用中","confirming":"正在确认",
                     "stopping":"核对保存" if session.committed else "正在恢复"}[phase]
            tip = {"starting":"正在核对新位置，暂时不要更改系统显示设置。",
                   "preview":"确认后将主屏和排列保存到系统。超时或关闭会恢复。",
                   "confirming":"正在核对两块屏幕并保存到系统。",
                   "stopping":"正在核对系统保存的排列。" if session.committed else "正在核对系统是否已恢复原排列。"}[phase]
            self.state("reset","立即恢复",phase in ("starting","preview"))
            label = f"保存到系统  ·  {session.seconds} 秒" if phase=="preview" else badge
            self.state("apply",label,phase=="preview" and session.seconds>0)
        else:
            heading = ("平板主屏与扩展屏" if d.tablet_primary else "主屏与平板") if self.current else "双屏摆放示意"
            badge = ("当前排列" if same else "组合预览" if mode_change else
                     "主屏预览" if main_change else "位置预览") if self.current else "仅供预览"
            if session.busy:
                tip = "请先结束其他临时显示模式。"
            elif reason:
                tip = reason
            elif self.message:
                tip = self.message
            elif not self.current:
                target = getattr(self.app,"_disp_tgt",None) or {}
                if not target:
                    tip = "未识别到平板。请用 DP-in 连接。示例档位不代表实际刷新率。"
                elif target.get("mirrored") or target.get("mirror_of"):
                    tip = "请先在系统设置中将镜像改为扩展桌面。示例档位仅供预览。"
                else:
                    tip = "请仅连接平板和另一屏，唤醒两屏并使用扩展桌面。示例档位仅供预览。"
            elif mode_change:
                tip = "档位、主屏和位置将一起试用。请在平板以外的屏幕确认保存。"
            elif main_change:
                tip = "原生手指触控会随主屏切换，菜单栏和窗口也可能移动。"
            elif d.tablet_primary:
                tip = ("白条标出当前主屏。可切换主屏或调整平板相对另一屏的位置。" if same else
                       "平板保持主屏，试用会移动另一屏。15 秒内未确认会恢复。")
            elif same:
                tip = "选择平板的实际位置，预览不会移动屏幕。"
            else:
                tip = "试用会移动副屏，窗口可能随之移动。15 秒内未确认会恢复。"
            self.state("reset","还原预览",editable and (d!=(self.current or DEMO) or mode_change))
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
        if self.buttons.get(key) is not sender:
            return
        session = self.app.mirror_preview
        self.message = ""
        if session.busy:
            if isinstance(session.before,ARR.Change):
                if key=="reset":
                    session.stop()
                elif (key=="apply" and session.phase=="preview" and self.controlled and
                      self.current==session.before.before and self.proposal==session.before.opposite()):
                    session.save()
        elif key=="apply":
            if self.ready_for_trial():
                if self.book and self.mode!=self.book.current:
                    try:
                        trial = self.book.trial(self.proposal,self.mode)
                        self.message = MODE_TRIAL.begin(self.app,trial)
                    except ValueError as e:
                        self.message = str(e)
                    if not self.message:
                        self.win.orderOut_(None)
                elif self.proposal!=self.current:
                    d = self.proposal
                    switch = d.tablet_primary!=self.current.tablet_primary
                    self.app.brightness_probe.cancel()
                    session.start(ARR.Change(self.current,d.edge,d.alignment,switch))
                    if session.busy:
                        self.app._disp_tick = 0
                    else:
                        self.message = session.message
                if session.busy:
                    SCALE.close(self.app.win)
                    mode = getattr(self.app.win,"mode_panel",None)
                    if mode and mode.isVisible():
                        mode.orderOut_(None)
        elif key in ("save","recall","forget"):
            if self.fresh():
                self.change_favorite(key)
        elif key=="reset":
            self.proposal = self.current or DEMO
            self.mode = self.book.current if self.book else None
        elif key in ("tabletMain","otherMain"):
            self.proposal = self.proposal.with_main(key=="tabletMain")
        elif key in ARR.SIDES:
            align = self.proposal.alignment
            self.proposal = self.proposal.place(key,align if align is not None else 1)
        elif key.startswith("align"):
            self.proposal = self.proposal.place(self.proposal.edge,int(key[-1]))
        self.refresh()

    @objc.python_method
    def change_favorite(self,key):
        if not self.current:
            return
        if key=="recall":
            fav = self.favorite()
            restored = self.book and self.book.recall(fav)
            if restored:
                self.mode,self.proposal = fav.mode,restored
                self.message = "已载入预览。请核对位置和档位，再点「试用 15 秒」。"
            return
        favorite = None
        if key=="save":
            favorite = self.book and self.book.favorite(self.proposal,self.mode)
            if not favorite:
                return
        if self.app.remember_desk(self.current.rotations[1],favorite):
            self.message = ("已记住当前方向的组合。下次接线后可手动载入。" if favorite
                            else "已清除当前方向的常用组合。")
        else:
            self.message = "保存失败，未改动原有组合。"

    def windowWillClose_(self,notification):
        self.drag = None
        session = self.app.mirror_preview
        if isinstance(session.before,ARR.Change):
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
    if MODE_TRIAL.owns(app.mirror_preview):
        MODE_TRIAL.reveal(app)
        return
    if not app.mirror_preview.busy:
        app._sync_display(force=True)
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
