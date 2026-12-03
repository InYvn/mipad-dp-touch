#!/usr/bin/env python3
"""Headless TouchCanvas self-test: window, ink placement, actions, exports.

Run with the App venv (PyObjC required):
    <venv>/bin/python plugins/touchcanvas/selftest.py
Never opens a user library: every run uses a temporary directory.
"""
import os
import json
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / 'src'))

import AppKit as A
import Quartz as Q

from touchcanvas_plugin import VERSION, create
from touchcanvas_plugin.model import Library, Sample, Stroke
from touchcanvas_plugin.render import export_note

failures = []
checks = [0]


def check(name, condition, detail=''):
    checks[0] += 1
    if not condition:
        failures.append(name)
        print('  ✗ %s%s' % (name, (' — ' + detail) if detail else ''))


def render(view, width, height):
    rep = view.bitmapImageRepForCachingDisplayInRect_(A.NSMakeRect(0, 0, width, height))
    view.cacheDisplayInRect_toBitmapImageRep_(A.NSMakeRect(0, 0, width, height), rep)
    return rep


def shot(controller, path, width=1080, height=760):
    """Render the whole window offscreen; no screen recording permission."""
    window = controller.win
    window.setContentSize_(A.NSMakeSize(width, height))
    controller.canvas.setFrame_(controller.body.bounds())
    controller.layout()
    controller.canvas.fit_page()
    content = window.contentView()
    bounds = content.bounds()
    rep = content.bitmapImageRepForCachingDisplayInRect_(bounds)
    A.NSGraphicsContext.saveGraphicsState()
    A.NSGraphicsContext.setCurrentContext_(
        A.NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep))
    A.NSColor.windowBackgroundColor().set()
    A.NSBezierPath.fillRect_(A.NSMakeRect(0, 0, rep.pixelsWide(), rep.pixelsHigh()))
    A.NSGraphicsContext.restoreGraphicsState()
    content.cacheDisplayInRect_toBitmapImageRep_(bounds, rep)
    data = rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
    check('窗口截图写出', bool(data and data.writeToFile_atomically_(path, True)), path)


def alpha(rep, x, y, scale=1):
    color = rep.colorAtX_y_(int(x * scale), int(y * scale))
    return 0.0 if color is None else color.alphaComponent()


def dark(rep, x, y, scale=1):
    color = rep.colorAtX_y_(int(x * scale), int(y * scale))
    return 1.0 if color is None else color.brightnessComponent()


def main():
    app = A.NSApplication.sharedApplication()
    temp = tempfile.TemporaryDirectory()
    controller = create(log=lambda message: None)
    controller.root = Path(temp.name)
    controller.lib = Library(controller.root)
    controller.build()
    view = controller.view
    view.setFrame_(A.NSMakeRect(0, 0, 400, 500))

    print('== 1. 窗口与画布')
    check('标题是 TouchCanvas', 'TouchCanvas' in controller.win.title(), controller.win.title())
    check('窗口可调整大小', bool(controller.win.styleMask() & A.NSWindowStyleMaskResizable))
    check('版本号', VERSION == json.loads((HERE / 'plugin.json').read_text())['version'])

    print('== 2. 墨迹落在页面对应位置（不是上下颠倒）')
    controller.lib.set_size('letter')
    controller.lib.set_view(1.0, 0.0, 0.0)
    controller.lib.add_stroke(Stroke('fountain', '#000000', 12,
                                    [Sample(50, 50, .6, 0, 0), Sample(150, 50, .6, 0, 0)]))
    view.refresh_page()
    rep = render(view, 400, 500)
    scale = rep.pixelsWide() / 400.0        # 2 on a Retina display
    check('笔迹出现在采样点', dark(rep, 100, 50, scale) < .35,
          'brightness=%.2f' % dark(rep, 100, 50, scale))
    check('垂直翻转会落在 250，那里应为纸', dark(rep, 100, 250, scale) > .9,
          'brightness=%.2f' % dark(rep, 100, 250, scale))
    check('纸为不透明白底', alpha(rep, 390, 480) > .95)

    print('== 3. 工具、模式与缩放')
    panel = controller.option_panel('输入模式', controller.mode_options())
    mode_row = next(v for v in panel.subviews() if getattr(v, 'command', None) == ('mode', 'mouse'))
    check('输入模式选项由 AppKit 派发', app.sendAction_to_from_(mode_row.action(), mode_row.target(), mode_row))
    check('切到鼠标模式', view.mode == 'mouse')
    controller.onTool_(type('S', (), {'tag': lambda self: 4})())
    check('切到橡皮擦', view.tool == 'eraser')
    check('橡皮擦半径不小于笔宽', view.width >= 1.0)
    controller.view.zoom_by(1.5)
    check('放大后 zoom > 1', controller.lib.view[0] > 1.0)
    controller.view.fit_page()
    check('适合窗口后 zoom 在范围里', .2 <= controller.lib.view[0] <= 8)

    print('== 4. 撤销 / 重做 / 自动保存')
    before = len(controller.lib.page.strokes)
    controller.lib.add_stroke(Stroke('ballpoint', '#1F6FEB', 3, [Sample(20, 300)]))
    controller.onUndo_(None)
    check('撤销一笔', len(controller.lib.page.strokes) == before)
    controller.onRedo_(None)
    check('重做一笔', len(controller.lib.page.strokes) == before + 1)
    controller.save()
    reopened = Library(controller.root)
    check('保存后可重新打开', len(reopened.page.strokes) == before + 1)

    print('== 5. 笔记与多页')
    count = len(controller.lib.notes)
    controller.onNewNote_(None)
    check('新建笔记', len(controller.lib.notes) == count + 1)
    controller.onAddPage_(None)
    check('新增页', len(controller.lib.note.pages) == 2)
    controller.onPrevPage_(None)
    check('上一页', controller.lib.page_index == 0)
    controller.onNextPage_(None)
    check('下一页', controller.lib.page_index == 1)

    print('== 6. 导出 PNG / PDF')
    for index in range(len(controller.lib.note.pages)):
        controller.lib.select_page(index)
        controller.lib.set_size('letter')
    folder = Path(temp.name)
    png = folder / 'note.png'
    pdf = folder / 'note.pdf'
    export_note(controller.lib.note, png, 'png', scale=1)
    export_note(controller.lib.note, pdf, 'pdf')
    bitmap = A.NSBitmapImageRep.imageRepWithData_(A.NSData.dataWithContentsOfFile_(str(png)))
    check('PNG 尺寸按 Letter', bitmap is not None and
          (bitmap.pixelsWide(), bitmap.pixelsHigh()) == (612, 792))
    document = Q.CGPDFDocumentCreateWithURL(A.NSURL.fileURLWithPath_(str(pdf)))
    check('PDF 含全部页', document is not None and
          Q.CGPDFDocumentGetNumberOfPages(document) == len(controller.lib.note.pages))

    print('== 7. 关闭即保存')
    controller.lib.add_stroke(Stroke('highlighter', '#F9A825', 10, [Sample(60, 60)]))
    controller.changed()
    controller.save()
    saved = Library(controller.root)
    check('保存后内容仍在', any(s.tool == 'highlighter' for s in saved.page.strokes))

    print('== 8. 窗口布局')
    controller.win.setContentSize_(A.NSMakeSize(1080, 760))
    controller.layout()
    content = controller.body.bounds()
    bar = controller.brush_bar.frame()
    check('浮动栏在内容区内', bar.size.width <= content.size.width,
          '%.0f > %.0f' % (bar.size.width, content.size.width))
    check('浮动栏与两侧留白 >= 8pt', bar.origin.x >= 8 and
          bar.origin.x + bar.size.width <= content.size.width - 8,
          'x=%.0f w=%.0f content=%.0f' % (bar.origin.x, bar.size.width, content.size.width))
    check('浮动栏水平居中', abs((bar.origin.x + bar.size.width / 2) -
                              content.size.width / 2) <= 2)
    check('侧栏默认收起', controller.drawer.isHidden())
    controller.onToggleDrawer_(None)
    check('侧栏可展开', not controller.drawer.isHidden())
    controller.onToggleDrawer_(None)
    caption = controller.caption.frame()
    check('标题栏贴住窗口顶部', abs((caption.origin.y + caption.size.height) -
                                  content.size.height) <= 1,
          'y=%.0f h=%.0f content=%.0f' % (caption.origin.y, caption.size.height,
                                          content.size.height))
    page_pill = controller.page_pill.frame()
    zoom_pill = controller.zoom_pill.frame()
    check('页码浮标在左下', page_pill.origin.x < 40 and page_pill.origin.y < 60)
    check('缩放浮标在右下', zoom_pill.origin.x + zoom_pill.size.width <= content.size.width - 8)
    def boxes_overlap(a, b):
        return not (a.origin.x + a.size.width <= b.origin.x or
                    b.origin.x + b.size.width <= a.origin.x or
                    a.origin.y + a.size.height <= b.origin.y or
                    b.origin.y + b.size.height <= a.origin.y)

    check('工具栏不与页码浮标重叠', not boxes_overlap(bar, page_pill))
    check('工具栏不与缩放浮标重叠', not boxes_overlap(bar, zoom_pill))
    check('撤销按钮反映状态', controller.undo_button.isEnabled() == controller.lib.can_undo)


    if '--shot' in sys.argv:
        # A representative page, so the render shows real ink rather than a dot.
        controller.lib.select_page(0)
        controller.lib.set_paper('ruled')
        controller.lib.set_size('a4')
        for tool, color, width, pts in (
            ('fountain', '#111111', 3.2, [(90, 90, .2), (150, 120, .6), (210, 95, .9), (270, 130, .5)]),
            ('ballpoint', '#1F6FEB', 2.0, [(90, 170, .5), (200, 175, .7), (300, 168, .4)]),
            ('highlighter', '#F9A825', 14, [(90, 210), (230, 210)]),
            ('pencil', '#2E7D32', 2.4, [(90, 250, .5, .6, .2), (170, 260, .8, .7, .1)]),
        ):
            samples = [Sample(x, y, *(tuple(rest) + (0.0,) * max(0, 3 - len(rest))))
                       for x, y, *rest in pts]
            controller.lib.add_stroke(Stroke(tool, color, width, samples))
        controller.view.set_brush('fountain', '#111111', 3.2)
        controller.refresh()
        controller.view.fit_page()
        target = '/tmp/touchcanvas-window.png'
        shot(controller, target)
        print('截图: %s' % target)
    controller.close()
    temp.cleanup()
    print('\n共 %d 项检查, 失败 %d' % (checks[0], len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
