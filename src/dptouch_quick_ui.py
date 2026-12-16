"""Integrated device workbench, scoped search and explicit launches."""
from types import SimpleNamespace

import AppKit as A
import objc

import dptouch_extensions as EXT
import dptouch_navigation as NAV
import dptouch_plugin as PLUG
import dptouch_quick as Q
from dptouch_quick_art import (MDPQuickIllustration,R,box,color,symbol,text)


def pins(app):
    return Q.clean(app.cfg.get("dp_quick"))


def state(owner):
    app = owner.app
    st = getattr(owner,"_last_st",None) or {}
    screen = getattr(app,"_quick_screen","unknown")
    active = getattr(app,"_digitizer_ui",None)
    pad = bool(active and (getattr(active,"routing",False) or getattr(active,"picker",None)
                           or getattr(active,"windows",None)))
    running = bool(app.enabled and st.get("running") and st.get("rc")==0)
    return Q.State(screen,running,app.cfg.get("pro_pen") is True,bool(st.get("ax")),
                   pad,bool(running and st.get("pen_interfaces")== (1,1) and st.get("pro_pen_ready")),
                   bool(getattr(app,"_plug_busy",False)))


def operation(owner,key):
    app = owner.app
    source = ""
    paired = False
    if key in Q.PLUGINS:
        active = getattr(app,"_plug_ctls",{}).get(key)
        if active and getattr(active,"is_visible",False):
            source = "visible"
        else:
            record = PLUG.installed(key)
            if record:
                source = "ready" if EXT.matches(PLUG.preview(key),record) else "other"
            else:
                paired = bool(EXT.companion_dir(app))
    elif key=="test" and getattr(getattr(app,"_input_check_ui",None),"area",None):
        return Q.Action("","检查中","请先结束平板上正在进行的检查。",False)
    elif key=="pressure" and getattr(getattr(app,"_pressure_ui",None),"lesson",None):
        return Q.Action("","使用中","请先结束当前试写。",False)
    return Q.resolve(key,state(owner),plugin=source,paired=paired)


class MDPQuickSelection(NAV.MDPSelection):
    def drawRect_(self, dirty):
        w, h = self.bounds().size
        if self.tint_key in Q.GROUPS:
            box(R(0, 1, w, h-2), 11, color(Q.GROUPS[self.tint_key].color, .15))


class MDPQuickButton(A.NSButton):
    hover = False
    data = None

    def acceptsFirstMouse_(self,event):
        return True

    def updateTrackingAreas(self):
        for area in self.trackingAreas() or ():
            if area.owner()==self:
                self.removeTrackingArea_(area)
        flags = A.NSTrackingMouseEnteredAndExited|A.NSTrackingActiveInKeyWindow|A.NSTrackingInVisibleRect
        self.addTrackingArea_(A.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            A.NSZeroRect,flags,self,None))
        objc.super(MDPQuickButton,self).updateTrackingAreas()

    def mouseEntered_(self,event):
        self.hover = True
        self.setNeedsDisplay_(True)

    def mouseExited_(self,event):
        self.hover = False
        self.setNeedsDisplay_(True)

    @objc.python_method
    def present(self,kind,key,caption,*,selected=False,tip="",op=None,badge=""):
        values = (kind,key,caption,selected,tip,op,badge)
        if values==self.data:
            return
        self.data = values
        self.setIdentifier_(kind+"."+key)
        self.setEnabled_(bool(not op or op.enabled))
        self.setAccessibilityLabel_(caption)
        self.setToolTip_(tip or caption)
        self.setAccessibilityHelp_(tip)
        self.setAccessibilityValue_("已选中" if selected else "")
        self.setNeedsDisplay_(True)

    def drawRect_(self,dirty):
        if not self.data:
            return
        kind,key,caption,on,_,op,badge = self.data
        w,h = self.bounds().size
        label,dim = A.NSColor.labelColor(),A.NSColor.secondaryLabelColor()
        ink = label if self.isEnabled() else A.NSColor.disabledControlTextColor()
        fade = .10 if self.isHighlighted() else .06 if self.hover and self.isEnabled() else 0.
        if kind=="group":
            group = Q.GROUPS[key]
            if fade:
                box(R(0,1,w,h-2),11,color(group.color,fade/.85) if on else label.colorWithAlphaComponent_(fade))
            symbol(group.symbol,R(11,0,24,h),16,label if on else dim)
            text(group.name,R(45,0,w-50,h),13.5,bold=on)
            if badge:
                text(badge,R(w-39,0,23,h),12,fg=dim,align="right")
        elif kind=="tool":
            spec = Q.TOOLS[key]
            tint = Q.GROUPS[Q.group_for(key)].color
            if fade:
                box(R(1,1,w-2,h-2),11,label.colorWithAlphaComponent_(fade))
            box(R(13,(h-38)/2,38,38),11,color(tint))
            symbol(spec.symbol,R(14,(h-38)/2,36,38),19,color(0xFFFFFF))
            text(spec.title,R(64,7,w-206,22),14.5,bold=True)
            text(spec.description,R(64,29,w-206,21),12.5)
            text(op.hint,R(64,50,w-206,20),11.8,fg=dim)
            primary = op.verb in ("open","panel") and op.enabled
            rect = R(w-126,(h-32)/2,116,32)
            box(rect,9,color(tint,.97) if primary else label.colorWithAlphaComponent_(.075))
            text(op.caption,rect,12.5,bold=primary,fg=color(0xFFFFFF) if primary else ink,align="center")
        elif kind=="pin":
            if fade:
                box(R(1,1,w-2,h-2),9,label.colorWithAlphaComponent_(fade))
            symbol("pin.fill" if on else "pin",self.bounds(),15,A.NSColor.controlAccentColor() if on else dim)
        elif kind=="shortcut":
            tint = Q.GROUPS[Q.group_for(key)].color
            box(R(0,1,w,h-2),9,color(tint,.10+fade))
            text(caption,R(3,0,w-6,h),12.5,fg=label,bold=True,align="center")


def button(owner,v,slot,x,y,w,h,action):
    b = MDPQuickButton.alloc().initWithFrame_(owner._r(x,y,w,h))
    b.setTitle_("")
    b.setBordered_(False)
    b.setTarget_(owner)
    b.setAction_(action)
    v.addSubview_(b)
    owner.c[slot] = b
    return b


def launcher(owner,v,x,w,y):
    import dptouch_window as W
    saved = pins(owner.app)
    start = x+w-224
    for i,key in enumerate(saved):
        b = button(owner,v,"wb_shortcut%d"%i,start-108*(len(saved)-i),y+3,101,32,"onQuickOpen:")
        b.present("shortcut",key,Q.TOOLS[key].title,tip=Q.TOOLS[key].description)
    b = W._button("快速开始",owner._r(start,y+4,108,30),owner,"onQuickBegin:",primary=True)
    b.setToolTip_("按用途查找操作，固定到工作台和菜单栏")
    v.addSubview_(b)
    owner.c["wb_quick"] = b


def build(owner,v,x,w,y):
    import dptouch_window as W
    c = owner.c
    def add(key,view):
        c[key] = view
        v.addSubview_(view)
        return view
    add("quick_back",W._button("‹  设备工作台",owner._r(x,y+3,128,31),owner,"onQuickBack:"))
    add("quick_title",W._label("快速开始",owner._r(x+146,y,258,37),size=24,bold=True))
    search = add("quick_search",A.NSSearchField.alloc().initWithFrame_(owner._r(x+w-268,y+2,268,32)))
    search.setSendsSearchStringImmediately_(True)
    search.setMaximumRecents_(0)
    search.setRecentsAutosaveName_(None)
    search.setPlaceholderString_("搜索功能，如黑边、捏合、F6")
    search.setAccessibilityLabel_("搜索全部 DP-in 操作")
    search.setTarget_(owner)
    search.setAction_("onQuickSearch:")
    search.setStringValue_(getattr(owner,"_quick_text",""))
    edge = 202
    for i,name in enumerate(Q.GROUPS):
        b = button(owner,v,"quick_"+name,x,y+60+52*i+(15 if name=="saved" else 0),
                   edge-22,45,"onQuickGroup:")
        b.present("group",name,Q.GROUPS[name].name)
    first = c["quick_"+Q.FIRST]
    c["quick_selection"] = NAV.marker(v, first, first, "side", MDPQuickSelection)
    y1 = y+365
    v.addSubview_(W._hline_view(owner._r(x+8,y1,edge-39,1)))
    for i,line in enumerate(("点操作旁的图钉，可固定到","工作台和菜单栏，最多三个。")):
        add("quick_tip%d"%i,W._label(line,owner._r(x+9,y+449+i*20,edge-18,19),size=11.7,dim=True))
    left,width = x+edge,w-edge
    hero = add("quick_art",MDPQuickIllustration.alloc().initWithFrame_(owner._r(left,y+56,width,169)))
    hero.setAccessibilityElement_(True)
    hero.setAccessibilityRole_(A.NSAccessibilityImageRole)
    owner._card(v,y+240,257,x=left,w=width)
    for i in range(3):
        top = y+244+i*83
        button(owner,v,f"quick_open{i}",left+4,top,width-60,81,"onQuickOpen:")
        button(owner,v,f"quick_pin{i}",left+width-52,top+20,40,40,"onQuickPin:")
        if i!=2:
            add("quick_line%d"%i,W._hline_view(owner._r(left+66,top+81,width-85,1)))
    add("quick_empty",W._label("",owner._r(left+30,y+334,width-60,38),size=15,bold=True))
    c["quick_empty"].setAlignment_(A.NSTextAlignmentCenter)
    add("quick_footer",W._label("",owner._r(left+3,y+513,width-203,21),size=12,dim=True))
    for i,(key,title) in enumerate((("earlier","上一组"),("later","下一组"))):
        add("quick_"+key,W._button(title,owner._r(x+w-183+i*94,y+508,88,30),owner,"onQuickPage:"))
    refresh(owner)
    return y+550


def refresh(owner):
    c = owner.c
    if "quick_art" not in c:
        return
    nav = getattr(owner,"_quick_section",Q.FIRST)
    if nav not in Q.GROUPS:
        nav = Q.FIRST
    saved = pins(owner.app)
    query = Q.normalize(c["quick_search"].stringValue())
    keys,page,pages,total = Q.rows(nav,saved,query,getattr(owner,"_quick_page",0))
    owner._quick_page = page
    mark = c["quick_selection"]
    mark.setHidden_(bool(query))
    if mark.tint_key != nav:
        mark.tint_key = nav
        mark.setFrame_(c["quick_"+nav].frame())
        mark.setNeedsDisplay_(True)
    for name,group in Q.GROUPS.items():
        c["quick_"+name].present("group",name,group.name,selected=name==nav and not query,
                                 badge=str(len(saved)) if name=="saved" else "")
    group_id = Q.group_for(keys[0]) if query and keys else nav
    g = Q.GROUPS[group_id]
    status = state(owner)
    screen = {"extended":"已识别平板扩展屏","mirror":"正在镜像","main":"平板为主屏",
              "display":"已识别平板屏","many":"匹配到多块屏","unverified":"平板屏待核实"}.get(
                  status.screen,"等待识别平板屏幕")
    bridge = "输入服务已运行" if status.running else "输入服务未运行"
    title,body = g.headline,(g.line1,g.line2)
    if query:
        title = f"找到 {total} 个操作" if total else "没有找到对应操作"
        body = ("可直接打开，或点图钉留在工作台。","点左边的分类可清除搜索。") if total else (
            "试试按需求搜索，如落点、排查、声音，","或点左边的分类浏览。")
    c["quick_art"].update(group_id,title,body,screen+"   ·   "+bridge,bool(query))
    for i in range(3):
        b,p = c[f"quick_open{i}"],c[f"quick_pin{i}"]
        hidden = i>=len(keys)
        b.setHidden_(hidden)
        p.setHidden_(hidden)
        if i<2:
            c["quick_line%d"%i].setHidden_(i+1>=len(keys))
        if hidden:
            continue
        key = keys[i]
        tool = Q.TOOLS[key]
        op = operation(owner,key)
        b.present("tool",key,tool.title+"，"+op.caption,tip=tool.description+op.hint,op=op)
        label = ("取消固定" if key in saved else "固定")+tool.title
        p.present("pin",key,label,selected=key in saved)
    c["quick_empty"].setHidden_(bool(keys))
    if not keys:
        c["quick_empty"].setStringValue_("换一个关键词试试" if query else "还没有固定操作，点右侧图钉即可添加")
    for k,can in (("earlier",page>0),("later",page+1<pages)):
        c["quick_"+k].setHidden_(pages==1)
        c["quick_"+k].setEnabled_(can)
    note = (f"第 {page+1} / {pages} 组" if pages>1 else
            "当前示意图仅供参考。点击操作后再按提示设置。")
    c["quick_footer"].setStringValue_(note)


def begin(owner,group=None):
    if getattr(owner,"_onboarding",None) is not None:
        return
    owner.page = "overview"
    owner._quick_active = True
    if group in Q.GROUPS:
        owner._quick_section = group
    owner._quick_text = ""
    owner._quick_page = 0
    owner._relayout(animate=True)


def back(owner):
    owner._quick_active = False
    owner._quick_text = ""
    owner._relayout(animate=True)


def search(owner,sender):
    if sender!=owner.c.get("quick_search"):
        return
    for view in (owner.c["quick_selection"], owner.c["quick_art"], *_rows(owner)):
        NAV.stop(view)
    owner._quick_text = str(sender.stringValue())[:80]
    owner._quick_page = 0
    refresh(owner)


def _valid(owner,sender):
    return (sender is not None and any(b is sender for b in owner.c.values())
            and not sender.isHidden() and sender.isEnabled()
            and getattr(sender,"data",None))


def group(owner,sender):
    if not _valid(owner,sender) or not owner.c.get("quick_search"):
        return
    kind,name = sender.data[:2]
    if kind!="group" or name not in Q.GROUPS:
        return
    previous = getattr(owner, "_quick_section", Q.FIRST)
    field = owner.c["quick_search"]
    if previous == name and not field.stringValue() and not getattr(owner, "_quick_page", 0):
        return
    mark = owner.c["quick_selection"]
    origin = None if mark.isHidden() else NAV.current(mark)
    owner._quick_section = name
    field.setStringValue_("")
    search(owner,field)
    if NAV.enabled(mark):
        NAV.travel(mark, origin)
    keys = list(Q.GROUPS)
    dy = -8 if previous not in keys or keys.index(name) >= keys.index(previous) else 8
    NAV.dissolve(owner.c["quick_art"])
    NAV.settle([owner.c["quick_art"], *_rows(owner)], dy=dy)


def _rows(owner):
    return [owner.c[f"quick_{kind}{i}"] for i in range(3) for kind in ("open", "pin")] + [
        owner.c["quick_empty"]]


def turn(owner,sender):
    if sender in (owner.c.get("quick_earlier"),owner.c.get("quick_later")) and _valid_page(sender):
        direction = 1 if sender==owner.c["quick_later"] else -1
        owner._quick_page += direction
        refresh(owner)
        NAV.settle(_rows(owner), dx=12*direction, dy=0)


def _valid_page(sender):
    return sender is not None and sender.isEnabled() and not sender.isHidden()


def pin(owner,sender):
    if not _valid(owner,sender) or sender.data[0]!="pin":
        return
    try:
        choices = Q.pinned(pins(owner.app),sender.data[1])
    except ValueError as e:
        owner.toast(str(e))
        return
    if not owner.app.remember_quick(choices):
        owner.toast("未能保存常用操作。")
    refresh(owner)


def activate(owner,sender):
    if _valid(owner,sender):
        kind,key,_,_,_,op,_ = sender.data
        if kind=="tool":
            launch(owner,key,expected=op)
        elif kind=="shortcut" and key in pins(owner.app):
            launch(owner,key)


def launch(owner,key,*,expected=None,menu=False):
    app = owner.app
    if key not in Q.TOOLS or getattr(app,"_quitting",False):
        return
    if getattr(owner,"_onboarding",None) is not None:
        owner.show()
        return
    op = operation(owner,key)
    if expected is not None and op!=expected:
        refresh(owner)
        owner.toast("状态有变化，请核对后再点一次。")
        return
    if not op.enabled or (expected is None and op.verb in ("install","extensions")):
        begin(owner,Q.group_for(key))
        if menu:
            owner.show()
        return
    if op.verb in ("settings","extensions"):
        spec = Q.TOOLS[key]
        if spec.section is not None and not getattr(getattr(app,"mirror_preview",None),"busy",False):
            previous = getattr(owner, "_display_section", 0)
            owner._display_section = spec.section
            if owner.page==spec.page:
                import dptouch_panel_settings
                NAV.section(owner.c.get("display_area"), previous, spec.section)
                dptouch_panel_settings.select_section(owner,spec.section)
        owner.onNav_(SimpleNamespace(key="plugins" if op.verb=="extensions" else spec.page))
        if menu:
            owner.show()
        return
    owner._focus_left = 0
    if op.verb=="install":
        app.actPluginInstall_(key)
    elif op.verb=="open":
        app.actPluginToggle_(key)
    elif op.verb=="panel":
        if key=="link":
            app.actConnectionCheck_(None)
        elif key=="test":
            app.actInputCheck_(None)
        elif key=="picture":
            app.actPictureCheck_(None)
        elif key=="desk":
            app.actDisplayPlacement_(None)
        elif key=="pressure":
            app.actPressureGuide_(None)
        elif key=="pad":
            app.actDigitizer_(None)
    refresh(owner)


def add_menu(app,menu):
    parent = app._sub(menu,"快速开始")
    group = parent.submenu()
    app._mk(group,"按用途查找…","actQuickStart:")
    app.mi_quick_line = A.NSMenuItem.separatorItem()
    group.addItem_(app.mi_quick_line)
    app.mi_quick = [app._mk(group,"常用操作","actQuickPin:",tag=i) for i in range(Q.MAX_PINS)]
    app._quick_last_menu = None
    sync_menu(app)


def sync_menu(app):
    controls = getattr(app,"mi_quick",())
    if not controls or getattr(app,"_menu_open",False):
        return
    values = pins(app)
    if getattr(app,"_quick_last_menu",None)==values:
        return
    app.mi_quick_line.setHidden_(not values)
    for i,item in enumerate(controls):
        key = values[i] if i<len(values) else None
        item.setHidden_(key is None)
        item.setRepresentedObject_(key)
        if key:
            item.setTitle_(Q.TOOLS[key].title+"…")
    app._quick_last_menu = values


def menu_pin(app,item):
    if item not in getattr(app,"mi_quick",()) or item.isHidden():
        return
    i = int(item.tag())
    keys = pins(app)
    if 0<=i<len(keys) and keys[i]==item.representedObject() and app.mi_quick[i]==item:
        launch(app.win,keys[i],menu=True)
