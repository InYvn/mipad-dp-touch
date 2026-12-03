"""TouchCanvas plugin: an immersive note window with a pressure-sensitive canvas.

Layout: the page fills the window, chrome floats on top — a slim caption bar
with the title, a collapsible note drawer, one floating brush bar, and the
page/zoom pills in the bottom corners. Nothing takes width away from the page.
"""

import os
import time

import AppKit as A
import objc
from Foundation import NSObject, NSTimer

from .canvas import TCView
from .model import BRUSHES, PAPERS, PAGE_SIZES, Library
from . import design as D
from .render import export_note

APP_TITLE = 'TouchCanvas'
DRAWER = 282
CAPTION = 60
BRUSH_BAR = 70
BRUSH_WIDTH = 624
AUTOSAVE_S = 0.6

PAPER_TITLES = {'blank': '空白', 'ruled': '横线', 'grid': '方格', 'dots': '点阵'}
SIZE_TITLES = {'free': '自由纸张 · 适应窗口', 'a4': 'A4', 'letter': 'Letter'}
TOOL_TITLES = {'fountain': '钢笔', 'ballpoint': '圆珠笔', 'highlighter': '荧光笔',
               'pencil': '铅笔', 'eraser': '橡皮擦'}
MODE_TITLES = (('pen', '笔'), ('mouse', '鼠标'))
MODE_ICONS = {'pen': 'pencil.tip', 'mouse': 'computermouse'}
COLOR_TITLES = ('墨黑', '蓝色', '朱红', '松绿', '金黄')

SWATCHES = ('#111111', '#1F6FEB', '#C62828', '#2E7D32', '#F9A825')


def _label(text, role='body', strong=False, secondary=False):
    field = A.NSTextField.labelWithString_(text)
    field.setFont_(D.typeface(role, strong))
    field.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
    if secondary:
        field.setTextColor_(A.NSColor.secondaryLabelColor())
    return field


def _ring_button(symbol, action, target, tooltip):
    return D.control('icon', symbol, tooltip, target, action)


def _material(corner=D.R_SURFACE):
    surface = D.Surface.alloc().initWithFrame_(D.rect(0, 0, 1, 1))
    surface.radius = corner
    return surface


class NoteRow(A.NSTableRowView):
    def drawSelectionInRect_(self, dirty):
        D.rounded(A.NSInsetRect(self.bounds(), 3, 2), D.R_CONTROL, D.color(self, 'selected'))

    def drawBackgroundInRect_(self, dirty):
        pass


class NoteCell(A.NSTableCellView):
    def drawRect_(self, dirty):
        if not hasattr(self, 'entry'):
            return
        title, stamp, image = self.entry
        size = self.bounds().size
        D.rounded(D.rect(12, 6, 48, 48), 7, D.color(self, 'panel'), D.color(self, 'line'))
        w, h = image.size()
        image.drawInRect_(D.rect(36-w/2, 30-h/2, w, h))
        D.text(self, title, D.rect(72, 30, max(1, size.width-88), 19), strong=True)
        D.text(self, stamp, D.rect(72, 13, max(1, size.width-88), 15), 'caption', 'secondary')

    def viewDidChangeEffectiveAppearance(self):
        objc.super(NoteCell, self).viewDidChangeEffectiveAppearance()
        self.setNeedsDisplay_(True)

class Chrome(A.NSView):
    """A transparent strip whose empty area lets clicks fall through to canvas."""

    def hitTest_(self, point):
        hit = objc.super(Chrome, self).hitTest_(point)
        return None if hit is self else hit


class SidebarSource(NSObject):
    """Table data source/delegate; forwards selection to the controller."""

    def initWithController_(self, controller):
        self = objc.super(SidebarSource, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def numberOfRowsInTableView_(self, table):
        return len(self.controller.visible_notes())

    def tableView_rowViewForRow_(self, table, row):
        return NoteRow.alloc().initWithFrame_(D.rect(0, 0, DRAWER-24, 60))

    def tableView_viewForTableColumn_row_(self, table, column, row):
        notes = self.controller.visible_notes()
        if row >= len(notes):
            return None
        note = notes[row]
        cell = table.makeViewWithIdentifier_owner_('note', self)
        if cell is None:
            cell = NoteCell.alloc().initWithFrame_(D.rect(0, 0, DRAWER-24, 60))
            cell.setIdentifier_('note')
        stamp = time.strftime('%Y-%m-%d  %H:%M', time.localtime(note.modified)) if note.modified else '无修改时间记录'
        cell.entry = (note.title, stamp, self.controller.note_thumbnail(note))
        cell.setAccessibilityLabel_(f'{note.title}，{stamp}')
        cell.setNeedsDisplay_(True)
        return cell

    def tableViewSelectionDidChange_(self, note):
        table = note.object()
        row = table.selectedRow()
        if self.controller.selecting or row < 0:
            return
        notes = self.controller.visible_notes()
        if row < len(notes):
            self.controller.select_note(notes[row].id)


class WindowDelegate(NSObject):
    def initWithController_(self, controller):
        self = objc.super(WindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowWillClose_(self, notification):
        self.controller.closed()

    def windowDidResize_(self, notification):
        self.controller.layout()

    def popoverDidClose_(self, notification):
        self.controller.panel_closed(notification.object())


class TouchController:
    """Lazily built window; also the plugin's host-facing object."""

    def __init__(self, on_hide=None, log=None, data_root=None):
        self.on_hide = on_hide
        self.log = log or (lambda _message: None)
        self.root = data_root or self._data_root()
        self.lib = Library(self.root)
        self.win = None
        self.view = None
        self.selecting = False
        self.dirty = False
        self.error = ''
        self._timer = None
        self._poll = None
        self._search = ''
        self._closing = False
        self._last_drain_log = 0.0
        self.drawer_open = False
        self.popover = None
        self._panel_key = None
        self._note_art = {}
        self._list_signature = None
        self._brush_settings = {}
        self._touch_issue = ''


    @staticmethod
    def _data_root():
        try:
            import dptouch_sdk
            return dptouch_sdk.data_dir('touchcanvas')
        except Exception:
            base = os.environ.get('TOUCHCANVAS_DATA')
            return base or os.path.expanduser(
                '~/Library/Application Support/MipadDPTouch/touchcanvas')

    # ------------------------------------------------------------ 生命周期
    @property
    def is_visible(self):
        return bool(self.win and self.win.isVisible())

    def toggle(self):
        if self.win is None:
            self.build()
        if self.win.isVisible():
            self.dismiss_panel()
            self.win.orderOut_(None)
            self.focus(False)
            if callable(self.on_hide):
                self.on_hide()
        else:
            self.show()

    def show(self):
        if self.win is None:
            self.build()
        self.win.makeKeyAndOrderFront_(None)
        A.NSApp.activateIgnoringOtherApps_(True)
        # Keep tablet contacts pointed at the canvas while it is on screen: a
        # stray system click on another window must not silently stop the ink.
        self.focus(True)
        self.refresh()
        self.view.setNeedsDisplay_(True)

    def close(self):
        self.dismiss_panel()
        self.save()
        self.focus(False)
        self._drop_observer()
        if self._poll is not None:
            self._poll.invalidate()
            self._poll = None
        if self.win is not None:
            self.win.setDelegate_(None)
            self.win.close()
            self.win = None
            self.view = None

    def closed(self):
        self.dismiss_panel()
        self.save()
        self.focus(False)
        self._drop_observer()
        if self._poll is not None:
            self._poll.invalidate()
            self._poll = None
        self._closing = True
        self.win = None
        self.view = None
        if callable(self.on_hide):
            self.on_hide()

    def _drop_observer(self):
        observer = getattr(self, '_quit_observer', None)
        if observer is not None:
            A.NSNotificationCenter.defaultCenter().removeObserver_(observer)
            self._quit_observer = None

    def focus(self, active):
        """Publish this window's interest in the tablet's finger contacts."""
        try:
            import dptouch_canvas_touch as CT
            ok = CT.mailbox().set_focus(id(self), bool(active))
            if active:
                self._touch_issue = '' if ok else '暂时无法接收手指输入。请关闭其他绘图窗口后重试。'
            self.log('画布焦点 -> %s (%s)' % ('有' if active else '无',
                                            '已接管' if ok else '被占用'))
        except Exception as exc:
            self._touch_issue = '当前宿主未提供平板触点。可用笔或鼠标书写。'
            self.log('触点总线不可用: %r' % (exc,))

    # ------------------------------------------------------------ 构建
    def build(self):
        rect = A.NSMakeRect(0, 0, 1080, 760)
        mask = (A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable |
                A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskResizable |
                A.NSWindowStyleMaskFullSizeContentView)
        self.win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, A.NSBackingStoreBuffered, False)
        self.win.setMinSize_(A.NSMakeSize(720, 520))
        self.win.setReleasedWhenClosed_(False)
        self.win.setTitlebarAppearsTransparent_(True)
        self.win.setTitleVisibility_(A.NSWindowTitleHidden)
        self.win.setTitle_(APP_TITLE)
        self.win.setMovableByWindowBackground_(False)
        self.delegate = WindowDelegate.alloc().initWithController_(self)
        self.win.setDelegate_(self.delegate)

        body = A.NSView.alloc().initWithFrame_(rect)
        self.body = body

        # The page gets the whole window.
        self.canvas = TCView.alloc().initWithFrame_library_changed_(
            rect, self.lib, self.changed)
        self.canvas.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewHeightSizable)
        body.addSubview_(self.canvas)
        self.view = self.canvas
        self.canvas.set_logger(self.log)
        self.canvas.accepts_contact = self._contact_on_canvas
        self.canvas.cursor_obstacles = self._cursor_obstacles

        self._build_caption()
        self._build_drawer()
        self._list_signature = None
        self._build_brush_bar()
        self._build_page_pill()
        self._build_zoom_pill()

        self.win.setContentView_(body)
        self.win.center()
        self.layout()
        if self.lib.view == (1.0, 0.0, 0.0):
            self.canvas.fit_page()
        self.refresh()
        self._poll = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
            1 / 60.0, True, lambda _timer: self._pump())
        self._quit_observer = A.NSNotificationCenter.defaultCenter(
        ).addObserverForName_object_queue_usingBlock_(
            A.NSApplicationWillTerminateNotification, None, None,
            lambda _note: self.save())

    def _build_caption(self):
        self.caption = Chrome.alloc().initWithFrame_(D.rect(0, 0, 1080, CAPTION))
        self.body.addSubview_(self.caption)
        self.drawer_button = D.control('top', 'sidebar.left', '笔记列表', self, 'onToggleDrawer:')
        self.mode = D.control('mode', MODE_ICONS['pen'], '输入模式：笔', self, 'onModePanel:')
        self.export_button = D.control('top', 'square.and.arrow.up', '导出', self, 'onExportMenu:')
        self.more_button = D.control('top', 'ellipsis', '更多', self, 'onMoreMenu:')
        self.warning_button = D.control('warning', 'exclamationmark.circle', '输入状态', self, 'onStatusPanel:')
        self.warning_button.setHidden_(True)
        for button in (self.drawer_button, self.mode, self.export_button, self.more_button, self.warning_button):
            self.caption.addSubview_(button)
        self.title_label = _label('', 'title', strong=True)
        self.subtitle_label = _label('', 'caption', secondary=True)
        for label in (self.title_label, self.subtitle_label):
            label.setAlignment_(A.NSTextAlignmentCenter)
            self.caption.addSubview_(label)

    def _build_drawer(self):
        self.drawer = _material()
        self.drawer.float_above()
        self.body.addSubview_(self.drawer)
        self.drawer.setHidden_(not self.drawer_open)
        self.drawer_title = _label('我的笔记', 'title', strong=True)
        self.drawer.addSubview_(self.drawer_title)
        self.new_button = _ring_button('plus', 'onNewNote:', self, '新建笔记')
        self.more = _ring_button('ellipsis', 'onDrawerMenu:', self, '笔记操作')
        self.drawer.addSubview_(self.new_button)
        self.drawer.addSubview_(self.more)
        self.search_bg = _material(D.R_CONTROL)
        self.search_bg.fill_role = 'panel'
        self.drawer.addSubview_(self.search_bg)
        self.search = A.NSSearchField.alloc().initWithFrame_(D.rect(0, 0, 100, D.HIT))
        self.search.setBezeled_(False)
        self.search.setBordered_(False)
        self.search.setDrawsBackground_(False)
        self.search.setPlaceholderString_('搜索笔记')
        self.search.setFont_(D.typeface('body'))
        self.search.setTarget_(self)
        self.search.setAction_('onSearch:')
        self.search.cell().setSendsSearchStringImmediately_(True)
        self.drawer.addSubview_(self.search)
        self.table = A.NSTableView.alloc().initWithFrame_(D.rect(0, 0, DRAWER-24, 60))
        self.table.setHeaderView_(None)
        self.table.setRowHeight_(60)
        self.table.setIntercellSpacing_(A.NSMakeSize(0, 2))
        self.table.setBackgroundColor_(A.NSColor.clearColor())
        self.table.setSelectionHighlightStyle_(A.NSTableViewSelectionHighlightStyleRegular)
        column = A.NSTableColumn.alloc().initWithIdentifier_('note')
        column.setWidth_(DRAWER-24)
        self.table.addTableColumn_(column)
        self.source = SidebarSource.alloc().initWithController_(self)
        self.table.setDataSource_(self.source)
        self.table.setDelegate_(self.source)
        self.note_scroll = A.NSScrollView.alloc().initWithFrame_(D.rect(0, 0, DRAWER-24, 100))
        self.note_scroll.setDrawsBackground_(False)
        self.note_scroll.setHasVerticalScroller_(True)
        self.note_scroll.setDocumentView_(self.table)
        self.drawer.addSubview_(self.note_scroll)

    def note_thumbnail(self, note):
        page = note.pages[0]
        signature = (note.modified, page.id, page.dimensions)
        record = self._note_art.get(note.id)
        if record is None or record[0] != signature:
            if len(self._note_art) >= 64:
                self._note_art.pop(next(iter(self._note_art)))
            record = (signature, D.thumbnail(page))
            self._note_art[note.id] = record
        return record[1]

    def _build_brush_bar(self):
        self.brush_bar = _material()
        self.brush_bar.float_above()
        self.body.addSubview_(self.brush_bar)
        self.tool_buttons = {}
        for index, tool in enumerate(BRUSHES):
            button = D.control('brush', None, TOOL_TITLES[tool], self, 'onTool:', tool,
                               D.rect(8+56*index, 3, 56, 64))
            button.setTag_(index)
            self.brush_bar.addSubview_(button)
            self.tool_buttons[tool] = button
        self._separator(292)
        self.swatches = {}
        for index, (swatch, label) in enumerate(zip(SWATCHES, COLOR_TITLES)):
            button = D.control('swatch', None, label, self, 'onColor:', swatch,
                               D.rect(298+D.HIT*index, 13, D.HIT, D.HIT))
            self.brush_bar.addSubview_(button)
            self.swatches[swatch] = button
        self._separator(522)
        self.undo_button = _ring_button('arrow.uturn.backward', 'onUndo:', self, '撤销')
        self.redo_button = _ring_button('arrow.uturn.forward', 'onRedo:', self, '重做')
        self.undo_button.setKeyEquivalent_('z')
        self.redo_button.setKeyEquivalent_('Z')
        for index, button in enumerate((self.undo_button, self.redo_button)):
            button.setFrame_(D.rect(528+D.HIT*index, 13, D.HIT, D.HIT))
            self.brush_bar.addSubview_(button)

    def _separator(self, x):
        line = D.Surface.alloc().initWithFrame_(D.rect(x, 19, 2, 32))
        line.radius, line.fill_role, line.outlined = 0, 'line', False
        self.brush_bar.addSubview_(line)

    def _build_page_pill(self):
        self.page_pill = _material(15)
        self.body.addSubview_(self.page_pill)
        self.page_prev = _ring_button('chevron.left', 'onPrevPage:', self, '上一页')
        self.page_next = _ring_button('chevron.right', 'onNextPage:', self, '下一页')
        self.page_add = _ring_button('plus', 'onAddPage:', self, '新建页')
        for x, button in ((0, self.page_prev), (84, self.page_next), (128, self.page_add)):
            button.setFrame_(D.rect(x, 0, D.HIT, D.HIT))
            self.page_pill.addSubview_(button)
        self.page_label = _label('1 / 1', 'metric', secondary=True)
        self.page_label.setAlignment_(A.NSTextAlignmentCenter)
        self.page_label.setFrame_(D.rect(44, 13, 40, 18))
        self.page_pill.addSubview_(self.page_label)

    def _build_zoom_pill(self):
        self.zoom_pill = _material(15)
        self.body.addSubview_(self.zoom_pill)
        self.zoom_out = _ring_button('minus', 'onZoomOut:', self, '缩小')
        self.zoom_label = D.control('metric', None, '100%', self, 'onZoomFit:')
        self.zoom_in = _ring_button('plus', 'onZoomIn:', self, '放大')
        for x, width, button in ((0, 44, self.zoom_out), (44, 54, self.zoom_label), (98, 44, self.zoom_in)):
            button.setFrame_(D.rect(x, 0, width, D.HIT))
            self.zoom_pill.addSubview_(button)

    def _pump(self):
        """Forward the tablet's contact snapshots while this window is up."""
        if not self.is_visible:
            return
        try:
            import dptouch_canvas_touch as CT
            queue = CT.mailbox()
        except Exception:
            return
        frames = queue.drain(id(self))
        if frames:
            if time.monotonic() - self._last_drain_log > 1.0:
                self._last_drain_log = time.monotonic()
                self.log('触点帧: %d 帧, 最新 %d 个触点'
                         % (len(frames), len(frames[-1].get('contacts', ()))))
            for frame in frames:
                if frame.get('cancelled'):
                    self._touch_issue = '手指输入已中断。若无法恢复，请检查平板连接后重试。'
                elif frame.get('contacts'):
                    self._touch_issue = ''
                self.view.receive_touch(frame)
        self._refresh_meter()
        self._refresh_status()

    # ------------------------------------------------------------ 布局
    def layout(self):
        if self.win is None or self.view is None:
            return
        bounds = self.body.bounds()
        w, h = bounds.size.width, bounds.size.height
        self.canvas.setFrame_(bounds)
        self.caption.setFrame_(D.rect(0, h-CAPTION, w, CAPTION))
        for x, button in ((74, self.drawer_button), (122, self.mode), (170, self.warning_button),
                          (w-104, self.export_button), (w-56, self.more_button)):
            button.setFrame_(D.rect(x, 8, D.HIT, D.HIT))
        self.title_label.setFrame_(D.rect(216, 26, w-432, 21))
        self.subtitle_label.setFrame_(D.rect(216, 9, w-432, 15))

        compact = w < D.WIDE_BREAK
        brush_y, pill_y = (54, 6) if compact else (14, 27)
        self.brush_bar.setFrame_(D.rect((w-BRUSH_WIDTH)/2, brush_y, BRUSH_WIDTH, BRUSH_BAR))
        self.page_pill.setFrame_(D.rect(D.SPACE_GUTTER, pill_y, 172, D.HIT))
        self.zoom_pill.setFrame_(D.rect(w-142-D.SPACE_GUTTER, pill_y, 142, D.HIT))
        bottom = brush_y + BRUSH_BAR + 8
        dh = min(510, max(200, h-CAPTION-bottom-8))
        self.drawer.setFrame_(D.rect(12, h-CAPTION-8-dh, DRAWER, dh))
        self.drawer_title.setFrame_(D.rect(18, dh-34, 140, 22))
        self.new_button.setFrame_(D.rect(DRAWER-100, dh-48, D.HIT, D.HIT))
        self.more.setFrame_(D.rect(DRAWER-52, dh-48, D.HIT, D.HIT))
        self.search_bg.setFrame_(D.rect(D.SPACE_GROUP, dh-97, DRAWER-2*D.SPACE_GROUP, D.HIT))
        self.search.setFrame_(D.rect(19, dh-85, DRAWER-38, 21))
        self.note_scroll.setFrame_(D.rect(12, 10, DRAWER-24, dh-116))
        if self._grow_free():
            self.changed()
        self.canvas.invalidate_pen_cursor()
        self.view.setNeedsDisplay_(True)

    def _cursor_obstacles(self):
        # During build the canvas may be asked for cursor rects before chrome exists.
        views = (getattr(self, name, None) for name in
                 ('caption', 'drawer', 'brush_bar', 'page_pill', 'zoom_pill'))
        return tuple(self.canvas.convertRect_fromView_(v.frame(), self.body)
                     for v in views if v is not None and not v.isHidden())

    def _free_dimensions(self):
        bounds = self.canvas.bounds().size
        x, top, bottom = self.canvas.page_margins(free=True)
        return max(1, bounds.width-2*x), max(1, bounds.height-top-bottom)

    def _grow_free(self):
        return self.lib.grow_free_page(*self._free_dimensions())

    def _contact_on_canvas(self, x, y):
        if self.popover is not None and self.popover.isShown():
            return False
        point = self.body.convertPoint_fromView_(A.NSPoint(x, y), self.canvas)
        if any(not view.isHidden() and A.NSPointInRect(point, view.frame())
               for view in (self.drawer, self.brush_bar, self.page_pill, self.zoom_pill)):
            return False
        top = self.caption.convertPoint_fromView_(point, self.body)
        if any(not button.isHidden() and A.NSPointInRect(top, button.frame())
               for button in (self.drawer_button, self.mode, self.export_button,
                              self.more_button, self.warning_button)):
            return False
        return True

    # ------------------------------------------------------------ 数据动作
    def visible_notes(self):
        query = self._search.lower()
        return [note for note in self.lib.notes if query in note.title.lower()]

    def select_note(self, note_id):
        self.lib.select(note_id)
        self.page_changed()

    def changed(self):
        """Any edit: refresh chrome, then autosave shortly afterwards."""
        self.dirty = True
        if self._timer is not None:
            self._timer.invalidate()
        self._timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
            AUTOSAVE_S, False, lambda _timer: self.save())
        self.refresh()

    def save(self):
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        if not self.dirty:
            return True
        try:
            self.lib.save()
        except Exception as exc:
            self.error = str(exc)
            self.log('保存失败: %r' % (exc,))
            self.refresh()
            return False
        self.dirty = False
        self.error = ''
        self.refresh()
        return True

    def refresh(self):
        if self.win is None:
            return
        self.selecting = True
        try:
            note = self.lib.note
            notes = self.visible_notes()
            signature = (note.id, tuple((n.id, n.modified, n.title) for n in notes))
            if signature != self._list_signature:
                self._list_signature = signature
                self.table.reloadData()
                current = next((i for i, n in enumerate(notes) if n.id == note.id), None)
                if current is not None:
                    self.table.selectRowIndexes_byExtendingSelection_(
                        A.NSIndexSet.indexSetWithIndex_(current), False)
                    self.table.scrollRowToVisible_(current)
                else:
                    self.table.deselectAll_(None)
            self.page_label.setStringValue_(f'{note.page_index+1} / {len(note.pages)}')
            self.page_prev.setEnabled_(note.page_index > 0)
            self.page_next.setEnabled_(note.page_index+1 < len(note.pages))
            mode = self.view.mode
            self.mode.configure('mode', MODE_ICONS[mode], '输入模式：' + dict(MODE_TITLES)[mode])
            for tool, button in self.tool_buttons.items():
                button.set_selected(tool == self.view.tool)
            for swatch, button in self.swatches.items():
                button.set_selected(swatch == self.view.color)
            self.undo_button.setEnabled_(self.lib.can_undo)
            self.redo_button.setEnabled_(self.lib.can_redo)
            self._refresh_meter()
            self._refresh_status()
            self.win.setDocumentEdited_(self.dirty)
            self.title_label.setStringValue_(note.title)
            self.win.setTitle_(f'{note.title} — {APP_TITLE}')
        finally:
            self.selecting = False

    def _refresh_meter(self):
        label = f'{round(self.lib.view[0]*100)}%'
        if self.zoom_label.label != label:
            self.zoom_label.configure('metric', None, label)
            self.zoom_label.setToolTip_('适合窗口')
            self.zoom_label.setAccessibilityLabel_(f'{label}，适合窗口')

    def _refresh_status(self):
        issue = self._input_issue()
        hidden = not bool(issue)
        if bool(self.warning_button.isHidden()) != hidden:
            self.warning_button.setHidden_(hidden)
        tooltip = issue or '输入状态'
        if self.warning_button.toolTip() != tooltip:
            self.warning_button.setToolTip_(tooltip)
        subtitle = '请检查操作状态' if self.error else '正在保存…' if self.dirty else '已保存'
        if self.subtitle_label.stringValue() != subtitle:
            self.subtitle_label.setStringValue_(subtitle)

    def _input_issue(self):
        if self.error:
            return self.error
        if self.view.mode == 'finger':
            return self._touch_issue
        return ''

    # ------------------------------------------------------------ 浮层
    def dismiss_panel(self):
        popover = self.popover
        self.popover = None
        self._panel_key = None
        if popover is not None and popover.isShown():
            popover.close()
        if hasattr(self, 'mode'):
            self.mode.set_selected(False)

    def panel_closed(self, panel):
        if self.popover is panel:
            self.popover = None
            self._panel_key = None
            self.mode.set_selected(False)

    def _present(self, sender, key, content, *, upward=False, force=False):
        reopen = (self._panel_key == key and self.popover is not None and self.popover.isShown())
        self.dismiss_panel()
        if reopen and not force:
            return
        controller = A.NSViewController.alloc().init()
        controller.setView_(content)
        popover = A.NSPopover.alloc().init()
        popover.setBehavior_(A.NSPopoverBehaviorTransient)
        popover.setAnimates_(False)
        popover.setDelegate_(self.delegate)
        popover.setContentViewController_(controller)
        popover.setContentSize_(content.frame().size)
        self.popover, self._panel_key = popover, key
        if sender.window() is not None and sender.window().isVisible():
            popover.showRelativeToRect_ofView_preferredEdge_(
                sender.bounds(), sender, A.NSMaxYEdge if upward else A.NSMinYEdge)

    def option_panel(self, title, options):
        width, height = 264, 42 + D.HIT*len(options) + 10
        panel = _material()
        panel.fill_role = 'panel'
        panel.outlined = False
        panel.setFrame_(D.rect(0, 0, width, height))
        heading = _label(title, 'title', strong=True)
        heading.setFrame_(D.rect(18, height-34, width-36, 22))
        panel.addSubview_(heading)
        for index, (label, glyph, action, value, selected) in enumerate(options):
            row = D.control('row', glyph, label, self, 'onOption:',
                             'submenu' if action == 'submenu' else None,
                             D.rect(8, height-42-D.HIT*(index+1), width-16, D.HIT))
            row.command = (action, value)
            row.set_selected(selected)
            panel.addSubview_(row)
        return panel

    def _options(self, sender, key, title, options, *, force=False):
        self._present(sender, key, self.option_panel(title, options), force=force)

    def onOption_(self, sender):
        action, value = sender.command
        self.dismiss_panel()
        if action == 'submenu':
            title, options = self._page_options(value)
            self._options(self.more_button, value, title, options, force=True)
        elif action == 'mode':
            self.view.set_mode(value)
            self.refresh()
        elif action == 'paper':
            if self.lib.set_paper(value):
                self.changed()
        elif action == 'size':
            if self.lib.set_size(value, self._free_dimensions()):
                self._grow_free()
                self.canvas.fit_page()
                self.changed()
        else:
            getattr(self, action.rstrip(':') + '_')(None)

    def onToggleDrawer_(self, sender):
        self.dismiss_panel()
        self.drawer_open = not self.drawer_open
        self.drawer.setHidden_(not self.drawer_open)
        self.drawer_button.set_selected(self.drawer_open)
        self.canvas.invalidate_pen_cursor()

    def mode_options(self):
        return [(title, MODE_ICONS[mode], 'mode', mode, mode == self.view.mode)
                for mode, title in MODE_TITLES]

    def onModePanel_(self, sender):
        self._options(sender, 'mode', '输入模式', self.mode_options())
        self.mode.set_selected(self._panel_key == 'mode')

    def onStatusPanel_(self, sender):
        issue = self._input_issue()
        if not issue:
            return
        panel = _material()
        panel.fill_role, panel.outlined = 'panel', False
        panel.setFrame_(D.rect(0, 0, 294, 116))
        heading = _label('需要注意', 'title', strong=True)
        heading.setFrame_(D.rect(16, 81, 262, 22))
        panel.addSubview_(heading)
        detail = A.NSTextField.wrappingLabelWithString_(issue)
        detail.setFrame_(D.rect(16, 12, 262, 62))
        detail.setFont_(D.typeface('body'))
        panel.addSubview_(detail)
        self._present(sender, 'issue', panel)

    def onDrawerMenu_(self, sender):
        rows = [('重命名…', 'pencil', 'onRenameNote:', None, False),
                ('复制笔记', 'plus.square.on.square', 'onDuplicateNote:', None, False),
                ('删除笔记', 'trash', 'onDeleteNote:', None, False),
                ('恢复上次删除', 'arrow.uturn.backward', 'onRestoreNote:', None, False)]
        self._options(sender, 'note', '笔记操作', rows)

    def onMoreMenu_(self, sender):
        title, rows = self._page_options('more')
        self._options(sender, 'more', title, rows)

    def onExportMenu_(self, sender):
        rows = [('导出 PNG…', 'photo', 'onExportPNG:', None, False),
                ('导出 PDF…', 'doc.richtext', 'onExportPDF:', None, False)]
        self._options(sender, 'export', '导出笔记', rows)

    def _page_options(self, key):
        back = [('返回页面选项', 'chevron.left', 'submenu', 'more', False)]
        if key == 'paper':
            return '纸张样式', back + [(PAPER_TITLES[k], None, 'paper', k, k == self.lib.page.paper) for k in PAPERS]
        if key == 'size':
            return '纸张尺寸', back + [(SIZE_TITLES[k], None, 'size', k, k == self.lib.page.size) for k in PAGE_SIZES]
        return '页面选项', [
            ('纸张样式', 'square.grid.3x3', 'submenu', 'paper', False),
            ('纸张尺寸', 'rectangle', 'submenu', 'size', False),
            ('复制本页', 'plus.square.on.square', 'onDuplicatePage:', None, False),
            ('删除本页', 'trash', 'onDeletePage:', None, False),
            ('适合窗口', 'arrow.up.left.and.down.right', 'onZoomFit:', None, False),

        ]

    # ------------------------------------------------------------ 动作
    def onNewNote_(self, sender):
        title = '笔记 %d' % (len(self.lib.notes) + 1)
        self.lib.create(title)
        self.page_changed()

    def onSearch_(self, sender):
        self._search = sender.stringValue()
        self.refresh()


    def onPrevPage_(self, sender):
        if self.lib.page_index > 0:
            self.lib.select_page(self.lib.page_index - 1)
            self.page_changed()

    def onNextPage_(self, sender):
        if self.lib.page_index + 1 < len(self.lib.note.pages):
            self.lib.select_page(self.lib.page_index + 1)
            self.page_changed()

    def onAddPage_(self, sender):
        self.lib.add_page()
        self.page_changed()

    def onDuplicatePage_(self, sender):
        self.lib.duplicate_page()
        self.page_changed()

    def onDeletePage_(self, sender):
        if not self.lib.delete_page():
            self.error = '一条笔记至少要保留一页'
            self.refresh()
            return
        self.page_changed()

    def onRenameNote_(self, sender):
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_('重命名笔记')
        alert.addButtonWithTitle_('保存')
        alert.addButtonWithTitle_('取消')
        field = A.NSTextField.alloc().initWithFrame_(A.NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(self.lib.note.title)
        alert.setAccessoryView_(field)
        alert.window().setInitialFirstResponder_(field)
        if alert.runModal() != A.NSAlertFirstButtonReturn:
            return
        try:
            self.lib.rename(field.stringValue())
        except ValueError as exc:
            self.error = '名字无效：%s' % (exc,)
        self.changed()

    def onDuplicateNote_(self, sender):
        self.lib.duplicate()
        self.page_changed()

    def onDeleteNote_(self, sender):
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_('删除「%s」？' % self.lib.note.title)
        alert.setInformativeText_('笔记会移到回收站，可以用「恢复上次删除」找回。')
        alert.addButtonWithTitle_('删除')
        alert.addButtonWithTitle_('取消')
        if alert.runModal() != A.NSAlertFirstButtonReturn:
            return
        self.lib.delete()
        self.page_changed()

    def onRestoreNote_(self, sender):
        if self.lib.restore_last_deleted() is None:
            self.error = '没有可恢复的笔记'
            self.refresh()
            return
        self.page_changed()

    def page_changed(self):
        self._grow_free()
        if self.lib.view == (1.0, 0.0, 0.0):
            self.canvas.fit_page()
        self.view.reset_input()
        self.view.refresh_page()
        self.changed()

    def onTool_(self, sender):
        tool = BRUSHES[sender.tag()]
        if tool == self.view.tool:
            self._present(sender, 'brush', self.brush_panel(), upward=True)
            return
        self.dismiss_panel()
        self._store_brush()
        width, alpha = self._brush_settings.get(tool, (self.view.width, 1.0))
        self.view.set_brush(tool, self.view.color, width, alpha)
        self.refresh()

    def onColor_(self, sender):
        self.view.set_brush(self.view.tool, sender.value, self.view.width)
        self.refresh()

    def _store_brush(self):
        self._brush_settings[self.view.tool] = self.view.width, self.view.opacity

    def brush_panel(self):
        width, height = 278, 241
        panel = _material()
        panel.fill_role, panel.outlined = 'panel', False
        panel.setFrame_(D.rect(0, 0, width, height))
        heading = _label(TOOL_TITLES[self.view.tool], 'title', strong=True)
        heading.setFrame_(D.rect(16, 207, 246, 22))
        panel.addSubview_(heading)
        self.brush_preview = D.BrushPreview.alloc().initWithFrame_(D.rect(16, 124, 246, 72))
        self.brush_preview.radius, self.brush_preview.fill_role = D.R_TILE, 'preview'
        panel.addSubview_(self.brush_preview)
        self.brush_metrics = {}
        for key, label, y, lo, hi, current, action in (
                ('width', '粗细', 68, 1, 24, self.view.width, 'onWidth:'),
                ('opacity', '不透明度', 15, 5, 100, self.view.opacity*100, 'onOpacity:')):
            name = _label(label, 'caption')
            name.setFrame_(D.rect(16, y+33, 140, 16))
            panel.addSubview_(name)
            metric = _label('', 'metric', secondary=True)
            metric.setAlignment_(A.NSTextAlignmentRight)
            metric.setFrame_(D.rect(166, y+33, 96, 16))
            panel.addSubview_(metric)
            slider = D.Track.alloc().initWithFrame_(D.rect(16, y-5, 246, D.HIT))
            slider.setMinValue_(lo)
            slider.setMaxValue_(hi)
            slider.setDoubleValue_(current)
            slider.setContinuous_(True)
            slider.setTarget_(self)
            slider.setAction_(action)
            slider.setAccessibilityLabel_(label)
            slider.setEnabled_(self.view.tool != 'eraser' or key == 'width')
            panel.addSubview_(slider)
            self.brush_metrics[key] = metric, slider
        self._refresh_brush_preview()
        return panel

    def _refresh_brush_preview(self):
        tool, width, alpha = self.view.tool, self.view.width, self.view.opacity
        self.brush_preview.stroke = D.PreviewSettings(tool, self.view.color, width, alpha)
        self.brush_metrics['width'][0].setStringValue_(f'{width:.1f} pt')
        self.brush_metrics['opacity'][0].setStringValue_('不适用' if tool == 'eraser' else f'{round(alpha*100)}%')
        self.brush_preview.setNeedsDisplay_(True)

    def onWidth_(self, sender):
        self.view.set_brush(self.view.tool, self.view.color, sender.doubleValue())
        self._store_brush()
        self._refresh_brush_preview()

    def onOpacity_(self, sender):
        if self.view.tool != 'eraser':
            self.view.set_brush(self.view.tool, self.view.color, self.view.width, sender.doubleValue()/100)
            self._store_brush()
            self._refresh_brush_preview()

    def onUndo_(self, sender):
        if self.lib.undo():
            self.view.refresh_page()
            self.changed()

    def onRedo_(self, sender):
        if self.lib.redo():
            self.view.refresh_page()
            self.changed()

    def onZoomIn_(self, sender):
        self.view.zoom_by(1.25)
        self.changed()

    def onZoomOut_(self, sender):
        self.view.zoom_by(0.8)
        self.changed()

    def onZoomFit_(self, sender):
        self._grow_free()
        self.view.fit_page()
        self.changed()

    def onExportPNG_(self, sender):
        self._export('png')

    def onExportPDF_(self, sender):
        self._export('pdf')

    def _export(self, fmt):
        panel = A.NSSavePanel.savePanel()
        panel.setNameFieldStringValue_('%s.%s' % (self.lib.note.title, fmt))
        if fmt == 'png':
            panel.setAllowedFileTypes_(['png'])
        else:
            panel.setAllowedFileTypes_(['pdf'])
        if panel.runModal() != A.NSModalResponseOK:
            return
        try:
            export_note(self.lib.note, panel.URL().path(), fmt)
        except Exception as exc:
            self.error = '导出失败：%s' % (exc,)
            self.log('导出失败: %r' % (exc,))
            self.refresh()
            return
        self.error = ''
        self.refresh()
