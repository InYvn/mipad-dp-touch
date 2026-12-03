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
from .model import BRUSHES, PAPERS, SIZES, Library, Stroke
from .render import export_note

APP_TITLE = 'TouchCanvas'
DRAWER = 232
CAPTION = 48
BRUSH_BAR = 72
BRUSH_WIDTH = 596
AUTOSAVE_S = 0.6

PAPER_TITLES = {'blank': '空白', 'ruled': '横线', 'grid': '方格', 'dots': '点阵'}
SIZE_TITLES = {'a4': 'A4', 'letter': 'Letter'}
TOOL_TITLES = {'fountain': '钢笔', 'ballpoint': '圆珠笔', 'highlighter': '荧光笔',
               'pencil': '铅笔', 'eraser': '橡皮擦'}
TOOL_SYMBOLS = {'fountain': 'pencil.tip', 'ballpoint': 'pencil',
                'highlighter': 'highlighter', 'pencil': 'pencil.line',
                'eraser': 'eraser'}
MODE_TITLES = (('pen', '笔'), ('finger', '手指'), ('mouse', '鼠标'))
SWATCHES = ('#111111', '#1F6FEB', '#C62828', '#2E7D32', '#F9A825')


def _symbol(name, description):
    return A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, description)


def _label(text, size=13.0, bold=False, color=None):
    field = A.NSTextField.labelWithString_(text)
    field.setFont_(A.NSFont.systemFontOfSize_weight_(
        size, A.NSFontWeightSemibold if bold else A.NSFontWeightRegular))
    if color is not None:
        field.setTextColor_(color)
    field.setBezeled_(False)
    field.setDrawsBackground_(False)
    field.setEditable_(False)
    field.setSelectable_(False)
    return field


def _ring_button(symbol, action, target, tooltip):
    """A borderless glyph button for floating chrome."""
    button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(0, 0, 26, 24))
    button.setBordered_(False)
    button.setTitle_('')
    image = _symbol(symbol, tooltip)
    if image is not None:
        button.setImage_(image)
        button.setContentTintColor_(A.NSColor.secondaryLabelColor())
    else:
        button.setTitle_(tooltip[:1])
    button.setTarget_(target)
    button.setAction_(action)
    button.setToolTip_(tooltip)
    return button


def _material(corner, material=A.NSVisualEffectMaterialHUDWindow):
    view = A.NSVisualEffectView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 10, 10))
    view.setMaterial_(material)
    view.setBlendingMode_(A.NSVisualEffectBlendingModeWithinWindow)
    view.setState_(A.NSVisualEffectStateActive)
    view.setWantsLayer_(True)
    view.layer().setCornerRadius_(corner)
    view.layer().setMasksToBounds_(True)
    return view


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

    def tableView_viewForTableColumn_row_(self, table, column, row):
        notes = self.controller.visible_notes()
        if row >= len(notes):
            return None
        cell = table.makeViewWithIdentifier_owner_('note', self)
        if cell is None:
            cell = A.NSTableCellView.alloc().initWithFrame_(
                A.NSMakeRect(0, 0, DRAWER - 32, 28))
            cell.setIdentifier_('note')
            text = _label('', 13.0)
            text.setFrame_(A.NSMakeRect(6, 4, DRAWER - 44, 20))
            text.setAutoresizingMask_(A.NSViewWidthSizable)
            cell.addSubview_(text)
            cell.setTextField_(text)
        cell.textField().setStringValue_(notes[row].title)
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
        self.view.setNeedsDisplay_(True)

    def close(self):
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
        self.save()
        self.focus(False)
        self._drop_observer()
        if self._poll is not None:
            self._poll.invalidate()
            self._poll = None
        self._closing = True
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
            self.log('画布焦点 -> %s (%s)' % ('有' if active else '无',
                                            '已接管' if ok else '被占用'))
        except Exception as exc:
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

        self._build_caption()
        self._build_drawer()
        self._build_brush_bar()
        self._build_page_pill()
        self._build_zoom_pill()

        self.win.setContentView_(body)
        self.win.center()
        self.refresh()
        self.canvas.fit_page()
        self.layout()
        self._poll = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(
            1 / 60.0, True, lambda _timer: self._pump())
        self._quit_observer = A.NSNotificationCenter.defaultCenter(
        ).addObserverForName_object_queue_usingBlock_(
            A.NSApplicationWillTerminateNotification, None, None,
            lambda _note: self.save())

    def _build_caption(self):
        """Slim chrome: drawer toggle, mode, centred title, share and menu."""
        self.caption = Chrome.alloc().initWithFrame_(
            A.NSMakeRect(0, 0, 1080, CAPTION))
        self.caption.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewMinYMargin)
        self.body.addSubview_(self.caption)

        self.drawer_button = _ring_button('sidebar.left', 'onToggleDrawer:', self, '笔记列表')
        self.drawer_button.setFrame_(A.NSMakeRect(78, 11, 28, 26))
        self.caption.addSubview_(self.drawer_button)

        self.mode = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(110, 10, 84, 28), False)
        for _value, title in MODE_TITLES:
            self.mode.addItemWithTitle_(title)
        self.mode.setTarget_(self)
        self.mode.setAction_('onModePopup:')
        self.caption.addSubview_(self.mode)

        self.title_label = _label('', 13.0, bold=True)
        self.title_label.setAlignment_(A.NSTextAlignmentCenter)
        self.title_label.setFrame_(A.NSMakeRect(300, 22, 480, 18))
        self.title_label.setAutoresizingMask_(A.NSViewWidthSizable)
        self.caption.addSubview_(self.title_label)

        self.subtitle_label = _label('', 10.5, color=A.NSColor.tertiaryLabelColor())
        self.subtitle_label.setAlignment_(A.NSTextAlignmentCenter)
        self.subtitle_label.setFrame_(A.NSMakeRect(300, 8, 480, 14))
        self.subtitle_label.setAutoresizingMask_(A.NSViewWidthSizable)
        self.caption.addSubview_(self.subtitle_label)

        self.export_button = _ring_button('square.and.arrow.up', 'onExportMenu:', self, '导出')
        self.export_button.setFrame_(A.NSMakeRect(1080 - 76, 11, 28, 26))
        self.export_button.setAutoresizingMask_(A.NSViewMinXMargin)
        self.caption.addSubview_(self.export_button)

        self.more_button = _ring_button('ellipsis', 'onMoreMenu:', self, '更多')
        self.more_button.setFrame_(A.NSMakeRect(1080 - 40, 11, 28, 26))
        self.more_button.setAutoresizingMask_(A.NSViewMinXMargin)
        self.caption.addSubview_(self.more_button)

    def _build_drawer(self):
        self.drawer = _material(14, A.NSVisualEffectMaterialSidebar)
        self.drawer.setFrame_(A.NSMakeRect(14, 14, DRAWER, 600))
        self.drawer.setAutoresizingMask_(A.NSViewHeightSizable | A.NSViewMaxYMargin)
        self.body.addSubview_(self.drawer)
        self.drawer.setHidden_(True)

        self.drawer_title = _label('我的笔记', 13.0, bold=True)
        self.drawer_title.setFrame_(A.NSMakeRect(16, 552, 120, 20))
        self.drawer_title.setAutoresizingMask_(A.NSViewMinYMargin)
        self.drawer.addSubview_(self.drawer_title)

        self.new_button = _ring_button('plus', 'onNewNote:', self, '新建笔记')
        self.new_button.setFrame_(A.NSMakeRect(DRAWER - 68, 550, 26, 24))
        self.new_button.setAutoresizingMask_(A.NSViewMinYMargin | A.NSViewMinXMargin)
        self.drawer.addSubview_(self.new_button)

        self.more = _ring_button('ellipsis.circle', 'onDrawerMenu:', self, '更多')
        self.more.setFrame_(A.NSMakeRect(DRAWER - 36, 550, 26, 24))
        self.more.setAutoresizingMask_(A.NSViewMinYMargin | A.NSViewMinXMargin)
        self.drawer.addSubview_(self.more)

        self.search = A.NSSearchField.alloc().initWithFrame_(
            A.NSMakeRect(12, 516, DRAWER - 24, 24))
        self.search.setAutoresizingMask_(A.NSViewMinYMargin)
        self.search.setTarget_(self)
        self.search.setAction_('onSearch:')
        self.drawer.addSubview_(self.search)

        self.table = A.NSTableView.alloc().initWithFrame_(
            A.NSMakeRect(8, 8, DRAWER - 16, 498))
        self.table.setAutoresizingMask_(A.NSViewHeightSizable | A.NSViewMinYMargin)
        self.table.setHeaderView_(None)
        self.table.setRowHeight_(30)
        self.table.setBackgroundColor_(A.NSColor.clearColor())
        self.table.setSelectionHighlightStyle_(A.NSTableViewSelectionHighlightStyleSourceList)
        column = A.NSTableColumn.alloc().initWithIdentifier_('note')
        column.setWidth_(DRAWER - 16)
        self.table.addTableColumn_(column)
        self.source = SidebarSource.alloc().initWithController_(self)
        self.table.setDataSource_(self.source)
        self.table.setDelegate_(self.source)
        scroll = A.NSScrollView.alloc().initWithFrame_(
            A.NSMakeRect(8, 8, DRAWER - 16, 500))
        scroll.setAutoresizingMask_(A.NSViewHeightSizable | A.NSViewMinYMargin)
        scroll.setDrawsBackground_(False)
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self.table)
        self.drawer.addSubview_(scroll)

    def _build_brush_bar(self):
        self.brush_bar = _material(BRUSH_BAR / 2)
        self.brush_bar.setFrame_(A.NSMakeRect(0, 14, BRUSH_WIDTH, BRUSH_BAR))
        self.body.addSubview_(self.brush_bar)

        self.tool_buttons = {}
        x = 10
        for tool in BRUSHES:
            button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(x, 8, 52, 56))
            button.setBordered_(False)
            button.setButtonType_(A.NSButtonTypeToggle)
            button.setImagePosition_(getattr(A, 'NSImagePositionImageAbove', A.NSImageAbove))
            image = _symbol(TOOL_SYMBOLS[tool], TOOL_TITLES[tool])
            if image is not None:
                button.setImage_(image)
            button.setAttributedTitle_(
                A.NSAttributedString.alloc().initWithString_attributes_(
                    TOOL_TITLES[tool],
                    {A.NSFontAttributeName: A.NSFont.systemFontOfSize_(10.0),
                     A.NSForegroundColorAttributeName: A.NSColor.secondaryLabelColor()}))
            button.setToolTip_(TOOL_TITLES[tool])
            button.setTarget_(self)
            button.setAction_('onTool:')
            button.setTag_(BRUSHES.index(tool))
            button.setWantsLayer_(True)
            button.layer().setCornerRadius_(10)
            self.brush_bar.addSubview_(button)
            self.tool_buttons[tool] = button
            x += 54

        self._separator(x + 2)
        x += 14
        self.swatches = {}
        for color in SWATCHES:
            button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(x, 26, 20, 20))
            button.setButtonType_(A.NSButtonTypeToggle)
            button.setBordered_(False)
            button.setTitle_('')
            button.setWantsLayer_(True)
            layer = button.layer()
            layer.setBackgroundColor_(
                A.NSColor.colorWithSRGBRed_green_blue_alpha_(
                    int(color[1:3], 16) / 255, int(color[3:5], 16) / 255,
                    int(color[5:7], 16) / 255, 1).CGColor())
            layer.setCornerRadius_(10)
            layer.setBorderWidth_(2)
            layer.setBorderColor_(A.NSColor.clearColor().CGColor())
            button.setToolTip_(color)
            button.setTarget_(self)
            button.setAction_('onColor:')
            self.brush_bar.addSubview_(button)
            self.swatches[color] = button
            x += 24

        self._separator(x + 4)
        x += 16
        self.undo_button = _ring_button('arrow.uturn.backward', 'onUndo:', self, '撤销')
        self.undo_button.setFrame_(A.NSMakeRect(x, 24, 26, 24))
        self.undo_button.setKeyEquivalent_('z')
        self.brush_bar.addSubview_(self.undo_button)
        self.redo_button = _ring_button('arrow.uturn.forward', 'onRedo:', self, '重做')
        self.redo_button.setFrame_(A.NSMakeRect(x + 28, 24, 26, 24))
        self.redo_button.setKeyEquivalent_('Z')
        self.brush_bar.addSubview_(self.redo_button)

        x += 62
        self.width_slider = A.NSSlider.alloc().initWithFrame_(A.NSMakeRect(x, 26, 64, 20))
        self.width_slider.setMinValue_(1.0)
        self.width_slider.setMaxValue_(24.0)
        self.width_slider.setDoubleValue_(self.canvas.width)
        self.width_slider.setTarget_(self)
        self.width_slider.setAction_('onWidth:')
        self.brush_bar.addSubview_(self.width_slider)

    def _separator(self, x):
        line = A.NSBox.alloc().initWithFrame_(A.NSMakeRect(x, 18, 1, BRUSH_BAR - 36))
        line.setBoxType_(A.NSBoxSeparator)
        self.brush_bar.addSubview_(line)

    def _build_page_pill(self):
        self.page_pill = _material(14)
        self.page_pill.setFrame_(A.NSMakeRect(16, 36, 122, 28))
        self.body.addSubview_(self.page_pill)

        prev = _ring_button('chevron.left', 'onPrevPage:', self, '上一页')
        prev.setFrame_(A.NSMakeRect(6, 1, 24, 24))
        self.page_pill.addSubview_(prev)
        self.page_label = _label('1 / 1', 11.0, color=A.NSColor.secondaryLabelColor())
        self.page_label.setAlignment_(A.NSTextAlignmentCenter)
        self.page_label.setFrame_(A.NSMakeRect(30, 5, 46, 16))
        self.page_pill.addSubview_(self.page_label)
        nxt = _ring_button('chevron.right', 'onNextPage:', self, '下一页')
        nxt.setFrame_(A.NSMakeRect(76, 1, 24, 24))
        self.page_pill.addSubview_(nxt)
        add = _ring_button('plus', 'onAddPage:', self, '新建页')
        add.setFrame_(A.NSMakeRect(100, 1, 20, 24))
        self.page_pill.addSubview_(add)

    def _build_zoom_pill(self):
        self.zoom_pill = _material(14)
        self.zoom_pill.setFrame_(A.NSMakeRect(1080 - 138, 36, 122, 28))
        self.zoom_pill.setAutoresizingMask_(A.NSViewMinXMargin)
        self.body.addSubview_(self.zoom_pill)

        out = _ring_button('minus', 'onZoomOut:', self, '缩小')
        out.setFrame_(A.NSMakeRect(4, 1, 24, 24))
        self.zoom_pill.addSubview_(out)
        self.zoom_label = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(28, 2, 66, 24))
        self.zoom_label.setBordered_(False)
        self.zoom_label.setTitle_('100%')
        self.zoom_label.setFont_(A.NSFont.monospacedDigitSystemFontOfSize_weight_(
            11.0, A.NSFontWeightRegular))
        self.zoom_label.setTarget_(self)
        self.zoom_label.setAction_('onZoomFit:')
        self.zoom_label.setToolTip_('适合窗口')
        self.zoom_pill.addSubview_(self.zoom_label)
        zoom_in = _ring_button('plus', 'onZoomIn:', self, '放大')
        zoom_in.setFrame_(A.NSMakeRect(96, 1, 24, 24))
        self.zoom_pill.addSubview_(zoom_in)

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
                self.view.receive_touch(frame)

    # ------------------------------------------------------------ 布局
    def layout(self):
        if self.win is None or self.view is None:
            return
        size = self.win.contentView().bounds().size
        height = size.height
        self.caption.setFrame_(A.NSMakeRect(0, height - CAPTION, size.width, CAPTION))
        # Caption-local coordinates: the labels live inside the caption strip.
        self.title_label.setFrame_(A.NSMakeRect(220, 22, max(120, size.width - 440), 18))
        self.subtitle_label.setFrame_(A.NSMakeRect(220, 8, max(120, size.width - 440), 14))
        self.export_button.setFrame_(A.NSMakeRect(size.width - 76, 11, 28, 26))
        self.more_button.setFrame_(A.NSMakeRect(size.width - 40, 11, 28, 26))

        self.drawer.setFrame_(A.NSMakeRect(14, 14, DRAWER, max(160, height - CAPTION - 26)))

        width = BRUSH_WIDTH
        if size.width < BRUSH_WIDTH + 60:
            width = max(360, size.width - 40)
        sand = max(14, (size.width - width) / 2)
        self.brush_bar.setFrame_(A.NSMakeRect(sand, 16, width, BRUSH_BAR))
        self.width_slider.setHidden_(width < 520)
        pill_y = 16 + (BRUSH_BAR - 28) / 2      # vertically centred on the brush bar
        self.page_pill.setFrame_(A.NSMakeRect(16, pill_y, 122, 28))
        self.zoom_pill.setFrame_(A.NSMakeRect(size.width - 138, pill_y, 122, 28))
        self.view.setNeedsDisplay_(True)

    # ------------------------------------------------------------ 数据动作
    def visible_notes(self):
        query = self._search.lower()
        return [note for note in self.lib.notes if query in note.title.lower()]

    def select_note(self, note_id):
        self.lib.select(note_id)
        self.changed()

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
            self.table.reloadData()
            notes = self.visible_notes()
            current = [i for i, note in enumerate(notes) if note.id == self.lib.note.id]
            if current:
                self.table.selectRowIndexes_byExtendingSelection_(
                    A.NSIndexSet.indexSetWithIndex_(current[0]), False)
                self.table.scrollRowToVisible_(current[0])
            else:
                self.table.deselectAll_(None)
            note = self.lib.note
            self.page_label.setStringValue_(
                '%d / %d' % (note.page_index + 1, len(note.pages)))
            self.mode.selectItemAtIndex_(
                [value for value, _ in MODE_TITLES].index(self.view.mode))
            self.width_slider.setDoubleValue_(self.view.width)
            for tool, button in self.tool_buttons.items():
                chosen = tool == self.view.tool
                button.setState_(A.NSControlStateValueOn if chosen
                                 else A.NSControlStateValueOff)
                button.layer().setBackgroundColor_(
                    (A.NSColor.controlAccentColor().colorWithAlphaComponent_(0.14).CGColor()
                     if chosen else A.NSColor.clearColor().CGColor()))
                button.setContentTintColor_(A.NSColor.controlAccentColor() if chosen
                                            else A.NSColor.labelColor())
            for color, button in self.swatches.items():
                button.layer().setBorderColor_(
                    (A.NSColor.labelColor() if color == self.view.color
                     else A.NSColor.clearColor()).CGColor())
            self.undo_button.setEnabled_(self.lib.can_undo)
            self.redo_button.setEnabled_(self.lib.can_redo)
            self.zoom_label.setTitle_('%d%%' % round(self.lib.view[0] * 100))
            self.win.setDocumentEdited_(self.dirty)
            self.title_label.setStringValue_(note.title)
            self.subtitle_label.setStringValue_(self.status_text())
        finally:
            self.selecting = False

    def status_text(self):
        if self.error:
            return self.error
        if self.view.mode == 'pen' and not self.view.has_tablet():
            return '未检测到数位笔 · 可切换手指或鼠标模式'
        if self.view.mode == 'finger' and not self._touch_ready():
            return '手指模式需要平板触点 · 鼠标模式可直接用'
        if self.view.mode == 'finger' and not self.view.arbiter.finger_ink:
            return '手指：单指/双指拖动平移，捏合缩放 · 书写请用笔'
        return '正在保存…' if self.dirty else '已保存'

    def _touch_ready(self):
        try:
            import dptouch_canvas_touch as CT
            return CT.mailbox().interested()
        except Exception:
            return False

    # ------------------------------------------------------------ 菜单
    def onToggleDrawer_(self, sender):
        self.drawer_open = not self.drawer_open
        self.drawer.setHidden_(not self.drawer_open)
        self.drawer_button.setContentTintColor_(
            A.NSColor.controlAccentColor() if self.drawer_open
            else A.NSColor.secondaryLabelColor())

    def onDrawerMenu_(self, sender):
        self._show(self._note_menu(), sender)

    def onMoreMenu_(self, sender):
        self._show(self._page_menu(), sender)

    def onExportMenu_(self, sender):
        menu = A.NSMenu.alloc().init()
        for title, action in (('导出 PNG…', 'onExportPNG:'), ('导出 PDF…', 'onExportPDF:')):
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, '')
            item.setTarget_(self)
            menu.addItem_(item)
        self._show(menu, sender)

    def _show(self, menu, sender):
        point = A.NSPoint(0, sender.bounds().size.height + 4)
        menu.popUpMenuPositioningItem_atLocation_inView_(None, point, sender)

    def _note_menu(self):
        menu = A.NSMenu.alloc().init()
        for title, action in (('重命名…', 'onRenameNote:'), ('复制笔记', 'onDuplicateNote:'),
                              ('删除笔记', 'onDeleteNote:'), ('恢复上次删除', 'onRestoreNote:')):
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, '')
            item.setTarget_(self)
            menu.addItem_(item)
        return menu

    def _page_menu(self):
        menu = A.NSMenu.alloc().init()
        for title, action in (('复制本页', 'onDuplicatePage:'), ('删除本页', 'onDeletePage:'),
                              ('新建页', 'onAddPage:')):
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, '')
            item.setTarget_(self)
            menu.addItem_(item)
        menu.addItem_(A.NSMenuItem.separatorItem())

        paper = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('纸张', '', '')
        paper.setSubmenu_(A.NSMenu.alloc().init())
        for key in PAPERS:
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                PAPER_TITLES[key], 'onPaperItem:', '')
            item.setTarget_(self)
            item.setRepresentedObject_(key)
            item.setState_(A.NSControlStateValueOn if key == self.lib.page.paper
                           else A.NSControlStateValueOff)
            paper.submenu().addItem_(item)
        menu.addItem_(paper)

        size = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_('尺寸', '', '')
        size.setSubmenu_(A.NSMenu.alloc().init())
        for key in SIZES:
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                SIZE_TITLES[key], 'onSizeItem:', '')
            item.setTarget_(self)
            item.setRepresentedObject_(key)
            item.setState_(A.NSControlStateValueOn if key == self.lib.page.size
                           else A.NSControlStateValueOff)
            size.submenu().addItem_(item)
        menu.addItem_(size)
        menu.addItem_(A.NSMenuItem.separatorItem())

        finger = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            '手指书写（实验）', 'onFingerInkMenu:', '')
        finger.setTarget_(self)
        finger.setState_(A.NSControlStateValueOn if self.view.arbiter.finger_ink
                         else A.NSControlStateValueOff)
        menu.addItem_(finger)

        fit = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            '适合窗口', 'onZoomFit:', 'f')
        fit.setTarget_(self)
        menu.addItem_(fit)
        return menu

    # ------------------------------------------------------------ 动作
    def onNewNote_(self, sender):
        title = '笔记 %d' % (len(self.lib.notes) + 1)
        self.lib.create(title)
        self.changed()

    def onSearch_(self, sender):
        self._search = sender.stringValue()
        self.refresh()

    @staticmethod
    def _finger_ink_saved():
        defaults = A.NSUserDefaults.standardUserDefaults()
        return bool(defaults.boolForKey_('touchcanvas.fingerInk'))

    def onFingerInkMenu_(self, sender):
        enabled = not self.view.arbiter.finger_ink
        self.view.set_finger_ink(enabled)
        A.NSUserDefaults.standardUserDefaults().setBool_forKey_(
            enabled, 'touchcanvas.fingerInk')
        self.refresh()

    def onModePopup_(self, sender):
        index = max(0, sender.indexOfSelectedItem())
        self.view.set_mode(MODE_TITLES[index][0])
        self.changed()

    def onPaperItem_(self, sender):
        self.lib.set_paper(sender.representedObject())
        self.changed()

    def onSizeItem_(self, sender):
        self.lib.set_size(sender.representedObject())
        self.canvas.fit_page()
        self.changed()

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
        self.view.reset_input()
        self.view.refresh_page()
        self.changed()

    def onTool_(self, sender):
        tool = BRUSHES[sender.tag()]
        self.view.set_brush(tool, self.view.color, self.view.width)
        self.refresh()

    def onColor_(self, sender):
        color = [key for key, button in self.swatches.items() if button is sender][0]
        self.view.set_brush(self.view.tool, color, self.view.width)
        self.refresh()

    def onWidth_(self, sender):
        self.view.set_brush(self.view.tool, self.view.color, sender.doubleValue())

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
        self.refresh()

    def onZoomOut_(self, sender):
        self.view.zoom_by(0.8)
        self.refresh()

    def onZoomFit_(self, sender):
        self.view.fit_page()
        self.refresh()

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
