"""DP-in picture and bridge coordinates in the native Display settings page."""
import objc
import AppKit as A

import dptouch_mapping as M
from dptouch_preferences import _add, _fill, _line


class PanelPreview(A.NSView):
    """Render the oriented tablet, its physical top edge and the active image."""
    def drawRect_(self, dirty):
        from dptouch_window import brand_color
        panel = getattr(self, "panel", M.PanelMap())
        w, h = self.bounds().size
        portrait = panel.angle in (90, 270)
        pw, ph = (h * 2/3, h) if portrait else (h * 1.5, h)
        px = (w - pw) / 2
        _fill(A.NSColor.colorWithWhite_alpha_(.15, 1), px, 0, pw, ph, 7)
        left, top, width, height = panel.viewport
        iw, ih = (pw - 10) * width, (ph - 10) * height
        ix, iy = px + 5 + left * (pw - 10), 5 + top * (ph - 10)
        _fill(A.NSColor.colorWithWhite_alpha_(.97, 1), ix, iy, iw, ih, 3)
        _fill(brand_color(), ix + 3, iy + ih - 6, iw - 6, 3, 1)
        ink = A.NSColor.colorWithWhite_alpha_(.73, 1)
        for idx in range(3):
            ty = iy + ih * (.66 - .16 * idx)
            _line(ink, 1.5, (ix + iw * .11, ty), (ix + iw * (.65 if idx == 2 else .87), ty))
        # The camera marks the physical top edge even at 180°.
        cx, cy = {0: (w/2, ph-2.5), 90: (px+pw-2.5, ph/2),
                  180: (w/2, 2.5), 270: (px+2.5, ph/2)}[panel.angle]
        _fill(A.NSColor.whiteColor(), cx-1.4, cy-1.4, 2.8, 2.8, 1.4)


def build_mapping(owner, v, x, w, y):
    from dptouch_window import _TouchModeSegments, _label, _button

    def control(key, label, titles):
        def make(rect):
            seg = _TouchModeSegments.alloc().initWithFrame_(rect)
            seg.setSegmentCount_(len(titles))
            seg.setTrackingMode_(0)
            seg.setSegmentStyle_(5)
            for i, title in enumerate(titles):
                seg.setLabel_forSegment_(title, i)
                seg.setWidth_forSegment_(rect.size.width / len(titles), i)
            seg.setTarget_(owner)
            seg.setAction_("onPanelMap:")
            seg.setAccessibilityLabel_(label)
            owner.c[key] = seg
            return seg
        return make

    def preview(parent, top, inner_w):
        view = PanelPreview.alloc().initWithFrame_(owner._r(x+20, top+14, 148, 86))
        view.setAccessibilityElement_(True)
        view.setAccessibilityRole_("AXImage")
        _add(owner, parent, "panel_preview", view)
        _add(owner, parent, "panel_status", _label("", owner._r(x+190, top+13, w-210, 18),
                                                    size=13, bold=True))
        _add(owner, parent, "panel_detail", _label("", owner._r(x+190, top+36, w-210, 17),
                                                    size=11.5, dim=True))
        parent.addSubview_(_label("画面旋转和镜像由系统设置控制。", owner._r(x+190, top+72, w-384, 17),
                                  size=11.5, dim=True))
        _add(owner, parent, "panel_settings", _button("打开显示器设置…",
             owner._r(x+w-165, top+65, 145, 28), owner.app, "actOpenDisplaySettings:", small=True))

    end = owner._group(v, x, y, w, [
        dict(title="输入方向", desc="跟随系统旋转，或指定平板顺时针转过的角度", cw=320,
             control=control("panel_rotation", "输入方向", ("自动", "0°", "90°", "180°", "270°"))),
        dict(title="画面范围", desc="自动仅在镜像时按比例排除黑边", cw=320,
             control=control("panel_fit", "画面范围", ("自动", "铺满屏幕", "等比留边"))),
        dict(h=114, full=preview)
    ], title="方向与镜像", note="调整桥接笔、兼容触控和画布插件的落点。系统原生手指触控仍由 macOS 处理。")
    refresh_mapping(owner)
    return end + 10


def refresh_mapping(owner):
    cfg, c = owner.app.cfg, owner.c
    angle = M.rotation(cfg.get("panel_rotation"))
    fit = M.fit(cfg.get("panel_fit"))
    c['panel_rotation'].setSelectedSegment_(M.ROTATIONS.index(angle))
    c['panel_fit'].setSelectedSegment_(M.FITS.index(fit))
    target = getattr(getattr(owner.app, "engine", None), "target", {}) or {}
    if target.get('panel') and target.get('takeover') and target.get('rect'):
        panel = M.for_target(target, cfg)
        caption = ("镜像" if panel.mirrored else "平板屏幕") + " · %d°" % panel.angle
        caption += " · %d × %d" % tuple(target['rect'][2:])
    else:
        # This is deliberately an example, never evidence of a live device.
        example = dict(rect=(0, 0, 1920, 1080), panel=True, takeover=True, mirrored=True)
        panel = M.for_target(example, cfg)
        caption = "16∶9 镜像示例 · %d°" % panel.angle
    left, top, _, _ = panel.viewport
    if panel.bars:
        detail = ("左右" if left else "上下") + "各忽略 %.1f%% 黑边" % (100 * max(left, top))
    else:
        detail = "整块屏幕均可落笔"
    if not target.get('panel') or not target.get('takeover'):
        detail += " · 以已识别的平板为目标时生效"
    elif angle != "auto" and angle != M.system_angle(target.get("rotation")):
        detail += " · 输入方向已覆盖系统角度"
    c['panel_status'].setStringValue_(caption)
    c['panel_detail'].setStringValue_(detail)
    preview = c['panel_preview']
    preview.setAccessibilityLabel_(caption + "，" + detail)
    if getattr(preview, "panel", None) != panel:
        preview.panel = panel
        preview.setNeedsDisplay_(True)


def on_mapping(owner):
    i, j = (owner.c[k].selectedSegment() for k in ("panel_rotation", "panel_fit"))
    if not owner._syncing and 0 <= i < len(M.ROTATIONS) and 0 <= j < len(M.FITS):
        owner.app._apply(panel_rotation=M.ROTATIONS[i], panel_fit=M.FITS[j])
        refresh_mapping(owner)
