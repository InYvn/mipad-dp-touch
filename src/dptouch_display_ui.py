"""Native controls shared by the display settings and their live display map."""
import AppKit as A
import objc

import dptouch_settings_art as art
from dptouch_previews import monitor_regions


class ScreenButton(A.NSButton):
    """A clickable screen with a focus ring, accessible name and resolved selection."""
    resolved = False
    name = ""
    index = 0

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    def drawRect_(self, rect):
        w, h = self.bounds().size
        chosen = self.resolved
        ink = art.rgb(0xED6B4C)
        radius = min(7, w/4, h/4)
        area = art.box(1, 1, w-2, h-2, radius)
        art.wallpaper(1, 1, w-2, h-2, radius)
        if not chosen:
            art.fill(art.rgb(0x252637, .48), 1, 1, w-2, h-2, radius)
        if self.isHighlighted():
            art.fill(art.rgb(0xFFFFFF, .16), 1, 1, w-2, h-2, radius)
        art.stroke(ink if chosen else art.rgb(0x11111A, .45), area, 2 if chosen else 1)
        if h > 35 and w > 36:
            art.dot(ink if chosen else art.rgb(0x282631,.68), 15, 15, 9)
            art.text(str(self.index), 6, 8, 18, 10, art.rgb(0xFFFFFF), True, True)
        if w > 86 and h > 62:
            art.fill(art.rgb(0x12101A, .65), 9, h-27, w-18, 20, 6)
            art.text(self.name, 12, h-24.5, w-24, 10.5, art.rgb(0xFFFFFF), True, True)
        if chosen and w > 50 and h > 45:
            art.pointer(w/2-4, h/2-12, .82)


class ScreenMap(A.NSView):
    """Coordinates follow the macOS display arrangement, including negative origins."""
    data = ((), None)
    signature = None

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        panel = art.box(0, 0, w, h, 12)
        art.gradient(panel, art.rgb(0x24232A if art.dark() else 0xF0EFF5),
                     art.rgb(0x292A33 if art.dark() else 0xF6F6FA), 45)
        for x in range(12, int(w)-6, 14):
            for y in range(10, int(h)-6, 14):
                art.dot(art.border(), x, y, .72)
        if not self.data[0]:
            art.text("未读取到在线显示器", 10, h/2-8, w-20, 12,
                     A.NSColor.secondaryLabelColor(), center=True)

    @objc.python_method
    def sync(self, owner, infos, resolved):
        self.data = (infos, resolved)
        signature = tuple((i['id'], i.get('name'), tuple(i.get('bounds', (0, 0, i.get('w', 1),
                                                                           i.get('h', 1))))) for i in infos)
        if self.signature != signature:
            self.signature = signature
            w, h = self.bounds().size
            buttons = []
            for idx, (display_id, frame) in enumerate(monitor_regions(infos, w, h)):
                button = ScreenButton.alloc().initWithFrame_(A.NSMakeRect(*frame))
                button.setTitle_("")
                button.setBordered_(False)
                button.setTag_(display_id)
                button.setTarget_(owner)
                button.setAction_("onMonitorTarget:")
                button.index = idx+1
                button.name = infos[idx].get("name") or "显示器 %s" % (idx+1)
                button.setAccessibilityLabel_("将笔映射到第 %s 块屏幕，%s" % (idx+1, button.name))
                button.setToolTip_("选择%s作为笔的光标基准屏" % button.name)
                buttons.append(button)
            self.setSubviews_(buttons)
            self.setNeedsDisplay_(True)
        for button in self.subviews():
            selected = button.tag() == resolved
            if button.resolved != selected:
                button.resolved = selected
                button.setAccessibilitySelected_(selected)
                button.setNeedsDisplay_(True)


def build_screen(owner, v, x, w, y):
    from dptouch_window import _button, _label, _Switch, _MenuChoiceButton, _hline_view
    c = owner.c
    r = owner._r

    def label(key, title, rect, **style):
        f = _label(title, rect, **style)
        if key:
            c[key] = f
        v.addSubview_(f)
        return f

    owner._card(v, y, 91, x=x, w=w)
    art.tile(v, r(x+18, y+23, 44, 44), "display", "display", 25)
    label("disp_dev", "平板显示", r(x+78, y+10, w-342, 17), size=11.5, dim=True)
    label("disp_summary", "正在扫描…", r(x+78, y+29, w-342, 24), size=17, bold=True)
    hint = label("disp_hint", "", r(x+78, y+57, w-342, 18), size=11.5, dim=True)
    hint.cell().setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    c["mode_change"] = _button("更改分辨率…", r(x+w-133, y+12, 115, 31), owner, "onModePanel:")
    v.addSubview_(c["mode_change"])
    c["scale_compare"] = _button("档位对照…", r(x+w-248, y+12, 106, 31), owner, "onCompareModes:")
    c["scale_compare"].setToolTip_("对照字号、表格与点按目标的大小。未接平板时可使用示例。")
    v.addSubview_(c["scale_compare"])
    c["picture_check"] = _button("画面检查…", r(x+w-248, y+48, 106, 31),
                                  owner.app, "actPictureCheck:")
    c["picture_check"].setToolTip_("在 Mac 上预览五张检查图，或在平板上查看并对照两次观察。")
    v.addSubview_(c["picture_check"])
    c["display_placement"] = _button("平板摆放…", r(x+w-133, y+48, 115, 31),
                                     owner.app, "actDisplayPlacement:")
    c["display_placement"].setToolTip_("调整平板与另一屏的相对位置，任一屏可作主屏，扩展桌面下可试用 15 秒")
    v.addSubview_(c["display_placement"])
    owner._build_mode_panel()
    y += 105

    owner._card(v, y, 192, x=x, w=w)
    label(None, "笔的光标基准屏", r(x+19, y+18, 290, 20), size=14, bold=True)
    label("target_result", "", r(x+19, y+47, 310, 21), size=13.5, bold=True, color=art.tint("display"))
    note = label("target_note", "", r(x+19, y+73, 319, 19), size=11.5, dim=True)
    note.cell().setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    c["target_auto"] = _button("自动", r(x+19, y+104, 63, 29), owner, "onTargetAuto:")
    v.addSubview_(c["target_auto"])
    menu = _MenuChoiceButton.alloc().initWithFrame_(r(x+90, y+104, 222, 29))
    menu.setBordered_(False)
    menu.addItemsWithTitles_([t for _, t in owner.app.target_choices()])
    menu.setTarget_(owner)
    menu.setAction_("onTarget:")
    menu.setAccessibilityLabel_("笔的光标基准屏")
    menu.setToolTip_("仅改变桥接输入的落点，系统原生触控由 macOS 处理。")
    c["target"] = menu
    v.addSubview_(menu)
    label(None, "也可以点选右侧屏幕。橙框表示当前目标。",
          r(x+19, y+151, 313, 18), size=11.5, dim=True)
    c["monitor_preview"] = ScreenMap.alloc().initWithFrame_(r(x+341, y+14, w-355, 164))
    v.addSubview_(c["monitor_preview"])
    y += 206

    owner._card(v, y, 124, x=x, w=w)
    art.tile(v, r(x+18, y+13, 32, 32), "scope", "gestures", 19)
    label(None, "自动修正设备位置", r(x+62, y+10, w-160, 19), size=13.5, bold=True)
    label(None, "仅对已验证的设备应用，减少触控位置偏移。", r(x+62, y+31, w-160, 18),
          size=11.5, dim=True)
    corr = _Switch.alloc().initWithFrame_(r(x+w-54, y+18, 36, 22))
    corr.setTarget_(owner)
    corr.setAction_("onCorr:")
    corr.setAccessibilityLabel_("自动修正设备位置")
    c["edid_correct"] = corr
    v.addSubview_(corr)
    v.addSubview_(_hline_view(r(x+19, y+59, w-38, 1)))
    label("edid_status", "", r(x+19, y+70, w-38, 19), size=12, bold=True)
    label("edid_status2", "", r(x+19, y+92, w-38, 19), size=11.5, dim=True)
    return y+124
