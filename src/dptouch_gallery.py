"""Local extension browser. Rendering and search perform no installs or downloads."""
from base64 import b64decode
from functools import lru_cache

import AppKit as A

import dptouch_settings_art as art


@lru_cache(maxsize=14)
def _preview(pid):
    import plugin_icons
    raw = plugin_icons.LARGE.get(pid) or plugin_icons.ICONS.get(pid)
    if raw:
        return A.NSImage.alloc().initWithData_(b64decode(raw))
    return None


class PreviewButton(A.NSButton):
    """Use the full-size bundled screenshot for Retina and preserve its aspect."""
    def acceptsFirstMouse_(self, event):
        return True

    def isFlipped(self):
        return True

    def drawRect_(self, dirty):
        w, h = self.bounds().size
        shape = art.box(.5, .5, w-1, h-1, 11)
        art.wash(self.tint, .17 if art.dark() else .1).setFill()
        shape.fill()
        with art.saved():
            shape.addClip()
            size = self.picture.size()
            scale = min((w-8)/size.width, (h-8)/size.height)
            dw, dh = size.width*scale, size.height*scale
            art.picture(self.picture, (w-dw)/2, (h-dh)/2, dw, dh, .78 if self.isHighlighted() else 1)
        art.stroke(art.border(), shape, .8)
        art.dot(art.rgb(0x161420, .72), w-15, h-15, 9)
        ink = art.rgb(0xFFFFFF)
        art.line(ink, 1, (w-18, h-12), (w-12, h-18))
        art.line(ink, 1.2, (w-15, h-18), (w-12, h-18), (w-12, h-15))
        art.line(ink, 1.2, (w-18, h-15), (w-18, h-12), (w-15, h-12))


def _thumbnail(owner, v, x, top, meta):
    pid = meta["id"]
    picture = _preview(pid)
    if picture:
        b = PreviewButton.alloc().initWithFrame_(owner._r(x+15, top+14, 146, 96))
        b.picture = picture
        color, _ = owner._TILE_TINTS.get(pid, ((.45,.45,.51), None))
        b.tint = A.NSColor.colorWithSRGBRed_green_blue_alpha_(*color, 1.0)
        b.setTitle_("")
        b.setBordered_(False)
        b.setAccessibilityLabel_("预览"+meta["name"])
        b.setToolTip_("查看%s的界面预览" % meta["name"])
        b.setTarget_(owner)
        b.setAction_("onPluginPreview:")
        b.setRepresentedObject_(pid)
        owner.c["mk_%s_preview" % pid] = b
        v.addSubview_(b)
    else:
        tile = owner._plugin_tile(pid, meta, 64)
        if tile is not None:
            tile.setFrame_(owner._r(x+56, top+30, 64, 64))
            tile.setAccessibilityElement_(False)
            v.addSubview_(tile)


def _fit(owner, value, width, size, bold=False):
    if owner._text_width(value, size, bold) <= width-7:
        return value
    hi, lo = len(value), 0
    while lo < hi:
        mid = (hi+lo+1)//2
        if owner._text_width(value[:mid]+"…", size, bold) <= width-7:
            lo = mid
        else:
            hi = mid-1
    return value[:lo]+"…"


def _plugin(owner, v, x, y, w, meta, rec):
    from dptouch_window import _label
    import dptouch_plugin as PLUG
    pid = meta["id"]
    ctl = (getattr(owner.app, "_plug_ctls", {}) or {}).get(pid)
    shown = (owner.page == "plugin:"+pid if PLUG.page_meta(pid) else
             ctl is not None and bool(getattr(ctl, "is_visible", False)))
    owner._card(v, y, 151, x=x, w=w)
    _thumbnail(owner, v, x, y, meta)
    tx, width = x+177, w-193
    title = _fit(owner, meta["name"], width, 15, True)
    title_w = min(width, owner._text_width(title, 15, True)+8)
    name = _label(title, owner._r(tx, y+17, title_w, 22), size=15, bold=True)
    name.setToolTip_(meta["name"])
    v.addSubview_(name)
    brand = meta.get("brand") or ""
    if brand and width-title_w > 43:
        brand = _fit(owner, brand, width-title_w-4, 11.5)
        v.addSubview_(_label(brand, owner._r(tx+title_w+4, y+21, width-title_w-4, 17),
                             size=11.5, dim=True))
    description = meta.get("blurb") or ""
    # One accessible field preserves the sentence, punctuation and embedded
    # names. Let Core Text choose line breaks instead of slicing Chinese text.
    label = _label(description, owner._r(tx, y+44, width, 55), size=12, dim=True)
    label.setUsesSingleLineMode_(False)
    label.setLineBreakMode_(A.NSLineBreakByWordWrapping)
    label.setMaximumNumberOfLines_(3)
    label.setToolTip_(description)
    v.addSubview_(label)
    left = owner._extension_row_actions(v, x+15, w-30, y+72, pid, rec, shown, meta.get("source") == "local")
    status, tint = owner._plugin_status(meta, rec)
    limit = left-x-42
    detail = _label(_fit(owner, status, limit, 11.5), owner._r(x+16, y+115, limit, 19),
                    size=11.5, color=tint)
    detail.setToolTip_(meta.get("asset") or status)
    v.addSubview_(detail)
    for suffix in ("main", "upd", "del", "open"):
        action = owner.c.get("mk_%s_%s" % (pid, suffix))
        if action:
            action.setAccessibilityHelp_(meta["name"]+"，"+status)


def _empty(owner, v, x, w, y, query, installed):
    from dptouch_window import _label, _button
    title = "没有符合条件的扩展" if query else "还没有安装插件" if installed else "暂无可用扩展"
    note = ("试试其他名称，或清除搜索条件。" if query else
            "可以先在「全部」中预览插件，选择需要的工具。")
    owner._card(v, y, 213, x=x, w=w)
    art.tile(v, owner._r(x+w/2-22, y+22, 44, 44),
             "magnifyingglass" if query else "square.grid.2x2", "display", 23)
    for offset, value, size in ((80, title, 17), (110, note, 12.5)):
        label = _label(value, owner._r(x+20, y+offset, w-40, 24), size=size, bold=offset == 80, dim=offset != 80)
        label.setAlignment_(1)
        v.addSubview_(label)
    b = _button("清除搜索" if query else "浏览全部插件", owner._r(x+w/2-65, y+149, 130, 32),
                owner, "onClearExtensionSearch:" if query else "onExtensionFilter:", dark=True)
    b.setTag_(0)
    owner.c["mk_empty"] = b
    v.addSubview_(b)
    return y+228


def render(owner, v, x, w, y):
    import dptouch_plugin as PLUG
    active = getattr(owner, "_extension_filter", 0)
    query = getattr(owner, "_extension_query", "").strip().casefold()

    def matches(meta):
        haystack = " ".join(str(meta.get(key) or "") for key in
                            ("name", "brand", "id", "blurb", "tag", "asset")).casefold()
        return all(word in haystack for word in query.split())

    records = [(meta, PLUG.installed(meta["id"])) for meta in PLUG.registry()]
    installed = [pair for pair in records if pair[1] and matches(pair[0])] if active != 2 else []
    pending = [pair for pair in records if not pair[1] and matches(pair[0])] if active == 0 else []
    tools = [meta for meta in PLUG.tools() if matches(meta)] if active != 1 else []
    owner.c["extension_total"].setStringValue_(str(sum(bool(rec) for _, rec in records)))
    if not (installed or pending or tools):
        return _empty(owner, v, x, w, y+15, query, active == 1)

    for title, items in (("已安装", installed), ("可探索的插件", pending)):
        if not items:
            continue
        y = owner._extension_group(v, x, w, y, title, len(items))
        card_width = (w-14)/2
        for idx, (meta, rec) in enumerate(items):
            _plugin(owner, v, x+(idx%2)*(card_width+14), y+(idx//2)*164, card_width, meta, rec)
        y += ((len(items)+1)//2)*164+6
    if tools:
        y = owner._extension_group(v, x, w, y, "第三方工具", len(tools))
        for meta in tools:
            y = owner._market_tool(v, x, w, y, meta)
    return y+10
