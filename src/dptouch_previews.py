"""Small source-owned AppKit diagrams. Read-only: never resolve or apply settings."""
import objc
import dptouch_settings_art as art
from AppKit import (NSView, NSBezierPath, NSColor, NSFont, NSAttributedString,
                    NSFontAttributeName, NSForegroundColorAttributeName, NSMakeRect,
                    NSImage, NSImageSymbolConfiguration)


def monitor_regions(infos, w, h):
    """Shared drawing and native button geometry in AppKit coordinates."""
    if not infos:
        return []
    bounds = [i.get('bounds', (0, 0, i.get('w', 1), i.get('h', 1))) for i in infos]
    minx = min(b[0] for b in bounds); miny = min(b[1] for b in bounds)
    maxx = max(b[0]+b[2] for b in bounds); maxy = max(b[1]+b[3] for b in bounds)
    extent_w, extent_h = max(1, maxx-minx), max(1, maxy-miny)
    scale = min((w-18)/extent_w, (h-20)/extent_h)
    ox, oy = (w-extent_w*scale)/2, (h-extent_h*scale)/2
    return [(info['id'], (ox+3+(b[0]-minx)*scale, oy+3+(maxy-b[1]-b[3])*scale,
                         max(3,b[2]*scale-6), max(3,b[3]*scale-6)))
            for info,b in zip(infos,bounds)]


class SettingPreview(NSView):
    """A bounded, accessible semantic diagram, not a second interactive control."""
    @objc.python_method
    def update(self, kind, data, description):
        if (getattr(self, "kind", None) == kind and self.data == data
                and self.description == description):
            return
        self.kind, self.data, self.description = kind, data, description
        self.setAccessibilityElement_(True)
        self.setAccessibilityRole_("AXImage")
        self.setAccessibilityLabel_(description)
        self.setToolTip_(description)
        self.setNeedsDisplay_(True)

    @objc.python_method
    def text(self, text, x, y, size=10):
        NSAttributedString.alloc().initWithString_attributes_(str(text), {
            NSFontAttributeName: NSFont.systemFontOfSize_(size),
            NSForegroundColorAttributeName: NSColor.secondaryLabelColor(),
        }).drawAtPoint_((x, y))

    @objc.python_method
    def line(self, points, color=None, width=1.8):
        (color or NSColor.controlAccentColor()).setStroke()
        p = NSBezierPath.bezierPath()
        p.setLineWidth_(width)
        p.moveToPoint_(points[0])
        for pt in points[1:]: p.lineToPoint_(pt)
        p.stroke()

    @objc.python_method
    def dot(self, x, y, r=3):
        NSColor.controlAccentColor().setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x-r, y-r, r*2, r*2)).fill()

    @objc.python_method
    def arrow(self, x, y, up=True):
        dy = 9 if up else -9
        self.line([(x, y-dy), (x, y+dy)])
        self.line([(x-4, y+dy-(4 if up else -4)), (x, y+dy), (x+4, y+dy-(4 if up else -4))])

    @objc.python_method
    def symbol(self, name, x, y, size=18):
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
        if image:
            image = image.imageWithSymbolConfiguration_(
                NSImageSymbolConfiguration.configurationWithPaletteColors_([NSColor.labelColor()])) or image
            image.drawInRect_(NSMakeRect(x, y, size, size))
        else:  # source-owned visible fallback; text keeps the exact semantic meaning
            self.dot(x+size/2, y+size/2, 4)

    def drawRect_(self, rect):
        if not hasattr(self, 'kind'): return
        w, h = self.bounds().size
        d = self.data
        if self.kind == 'gesture':
            g, action = d
            cy = h / 2
            self.dot(7, cy)
            if g == 'hold_swipe':
                NSColor.controlAccentColor().setStroke()
                NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(1, cy-6, 12, 12)).stroke()
            if 'swipe' in g:
                self.line([(12, cy), (39, cy), (34, cy+4)])
            elif g == 'hold':
                NSColor.controlAccentColor().setStroke()
                NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(1, cy-6, 12, 12)).stroke()
            else:
                self.line([(7, cy+7), (7, cy+12)])
            self.text('→', 45, cy-6, 13)
            self.symbol({'double':'cursorarrow.click.2', 'left':'cursorarrow.click',
                         'drag':'arrow.up.left.and.arrow.down.right', 'scroll':'arrow.up.arrow.down',
                         'right':'contextualmenu.and.cursorarrow', 'middle':'computermouse',
                         'space':'space', 'back':'arrow.backward', 'screen':'display.2',
                         'none':'nosign'}.get(action, 'cursorarrow'), 67, cy-9)
        elif self.kind == 'scroll':
            natural, gain, usable = d
            ink = art.tint("gestures")
            art.fill(art.wash(ink, .09), 0, 0, w, h, 11)
            if not usable:
                art.text("先把快速滑动设为滚动翻页", 6, h/2-8, w-12, 12,
                         NSColor.secondaryLabelColor(), center=True)
                return
            art.text("笔尖向上", 10, h/2-8, w*.29, 12, ink, True, True)
            art.text("→", w*.30, h/2-10, w*.12, 15, ink, center=True)
            art.text("内容向上" if natural else "内容向下", w*.42, h/2-8, w*.28, 12, ink, True, True)
            x = w*.82
            for i in range(3):
                dx = x+i*10
                length = min(29, 9+gain*9)
                y = h/2-length/2
                art.fill(art.wash(ink, .22+.33*i), dx, y, 3, length, 1.5)
            top = h/2+(length/2+2)*(1 if natural else -1)
            dy = -4 if natural else 4
            art.line(ink, 2, (x+17, top+dy), (x+21.5, top), (x+26, top+dy))
        elif self.kind == 'timeline':
            ms, maximum = d
            left, right, cy = 9, w-10, h-5
            self.line([(left, cy), (right, cy)], NSColor.separatorColor())
            if ms:
                marker = left + (right-left)*min(ms/maximum, 1)
                ink = art.tint("gestures")
                self.line([(left, cy), (marker, cy)], ink)
                art.dot(ink, marker, cy, 3)
                self.text('%d ms' % ms, w/2-25, 0)
                self.text('短', left, 0); self.text('长', right-10, 0)
            else:
                self.text('关闭 · 不触发', left, 0)
        elif self.kind == 'route':
            mode, enabled = d
            self.symbol('hand.tap', 4, 8, 22)
            self.text('→', 40, 10, 16)
            self.symbol('apple.logo' if mode == 'native' else 'cursorarrow' if mode == 'legacy' else 'nosign', 71, 8, 22)
            self.text('原生手指' if mode == 'native' else '模拟鼠标' if mode == 'legacy' else '未接入手指', 108, 10, 12)
            self.text('运行' if enabled else '暂停 / 等待', w-78, 10, 11)
        elif self.kind == 'state':
            on, name = d
            self.symbol(name if on else 'pause.circle', 2, h/2-9)
            self.text('已开启' if on else '已关闭', 28, h/2-7, 11)
