"""TouchCanvas plugin: a native note window with a pressure-sensitive canvas."""

import os
import time
import time

import AppKit as A
import objc
from Foundation import NSObject, NSTimer

from .canvas import TCView
from .model import BRUSHES, PAPERS, SIZES, Library, Stroke
from .render import export_note

APP_TITLE = 'TouchCanvas'
SIDEBAR = 220
BAR = 44
BRUSH_BAR = 56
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
    image = A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, description)
    return image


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


def _button(title, action, target, key='', tooltip=''):
    button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(0, 0, 30, 24))
    button.setBezelStyle_(A.NSBezelStyleRounded)
    button.setTitle_(title)
    button.setTarget_(target)
    button.setAction_(action)
    if key:
        button.setKeyEquivalent_(key)
    if tooltip:
        button.setToolTip_(tooltip)
    return button


def _icon_button(symbol, action, target, tooltip):
    button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(0, 0, 30, 26))
    button.setBezelStyle_(A.NSBezelStyleRounded)
    image = _symbol(symbol, tooltip)
    if image is not None:
        button.setImage_(image)
    else:
        button.setTitle_(tooltip[:1])
    button.setTarget_(target)
    button.setAction_(action)
    button.setToolTip_(tooltip)
    return button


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
            cell = A.NSTableCellView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 200, 26))
            cell.setIdentifier_('note')
            text = _label('', 13.0)
            text.setFrame_(A.NSMakeRect(6, 3, 188, 20))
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
                A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskResizable)
        self.win = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, mask, A.NSBackingStoreBuffered, False)
        self.win.setTitle_(APP_TITLE)
        self.win.setMinSize_(A.NSMakeSize(820, 560))
        self.win.setReleasedWhenClosed_(False)
        self.delegate = WindowDelegate.alloc().initWithController_(self)
        self.win.setDelegate_(self.delegate)
        root = A.NSView.alloc().initWithFrame_(rect)

        self.sidebar = A.NSVisualEffectView.alloc().initWithFrame_(
            A.NSMakeRect(0, 0, SIDEBAR, rect.size.height))
        self.sidebar.setMaterial_(A.NSVisualEffectMaterialSidebar)
        self.sidebar.setBlendingMode_(A.NSVisualEffectBlendingModeBehindWindow)
        self.sidebar.setState_(A.NSVisualEffectStateFollowsWindowActiveState)
        root.addSubview_(self.sidebar)

        self.title_label = _label('我的笔记', 13.0, bold=True)
        self.title_label.setFrame_(A.NSMakeRect(16, rect.size.height - 32, 150, 20))
        self.title_label.setAutoresizingMask_(A.NSViewMinYMargin)
        self.sidebar.addSubview_(self.title_label)
        self.new_button = _icon_button('plus', 'onNewNote:', self, '新建笔记')
        self.new_button.setFrame_(A.NSMakeRect(SIDEBAR - 72, rect.size.height - 34, 28, 24))
        self.new_button.setAutoresizingMask_(A.NSViewMinYMargin)
        self.sidebar.addSubview_(self.new_button)
        self.more = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(SIDEBAR - 42, rect.size.height - 34, 30, 24), True)
        self.more.setBordered_(False)
        self.more.addItemWithTitle_('⋯')
        for title, action in (('重命名…', 'onRenameNote:'), ('复制笔记', 'onDuplicateNote:'),
                              ('删除笔记', 'onDeleteNote:'), ('恢复上次删除', 'onRestoreNote:'),
                              ('', None), ('复制本页', 'onDuplicatePage:'),
                              ('删除本页', 'onDeletePage:')):
            if action is None:
                self.more.menu().addItem_(A.NSMenuItem.separatorItem())
                continue
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, '')
            item.setTarget_(self)
            self.more.menu().addItem_(item)
        self.more.setAutoresizingMask_(A.NSViewMinYMargin)
        self.sidebar.addSubview_(self.more)

        self.search = A.NSSearchField.alloc().initWithFrame_(
            A.NSMakeRect(12, rect.size.height - 66, SIDEBAR - 24, 24))
        self.search.setAutoresizingMask_(A.NSViewMinYMargin)
        self.search.setTarget_(self)
        self.search.setAction_('onSearch:')
        self.sidebar.addSubview_(self.search)

        self.table = A.NSTableView.alloc().initWithFrame_(
            A.NSMakeRect(8, 8, SIDEBAR - 16, rect.size.height - 84))
        self.table.setAutoresizingMask_(A.NSViewHeightSizable | A.NSViewMinYMargin)
        self.table.setHeaderView_(None)
        self.table.setRowHeight_(30)
        self.table.setBackgroundColor_(A.NSColor.clearColor())
        self.table.setSelectionHighlightStyle_(A.NSTableViewSelectionHighlightStyleSourceList)
        column = A.NSTableColumn.alloc().initWithIdentifier_('note')
        column.setWidth_(SIDEBAR - 16)
        self.table.addTableColumn_(column)
        self.source = SidebarSource.alloc().initWithController_(self)
        self.table.setDataSource_(self.source)
        self.table.setDelegate_(self.source)
        scroll = A.NSScrollView.alloc().initWithFrame_(
            A.NSMakeRect(8, 8, SIDEBAR - 16, rect.size.height - 84))
        scroll.setAutoresizingMask_(A.NSViewHeightSizable | A.NSViewMinYMargin)
        scroll.setDrawsBackground_(False)
        scroll.setHasVerticalScroller_(True)
        scroll.setDocumentView_(self.table)
        self.sidebar.addSubview_(scroll)

        self.content = A.NSView.alloc().initWithFrame_(
            A.NSMakeRect(SIDEBAR, 0, rect.size.width - SIDEBAR, rect.size.height))
        self.content.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewHeightSizable)
        root.addSubview_(self.content)

        self.bar = A.NSView.alloc().initWithFrame_(
            A.NSMakeRect(0, rect.size.height - BAR, rect.size.width - SIDEBAR, BAR))
        self.bar.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewMinYMargin)
        self.content.addSubview_(self.bar)

        self.canvas = TCView.alloc().initWithFrame_library_changed_(
            A.NSMakeRect(0, 0, rect.size.width - SIDEBAR, rect.size.height - BAR),
            self.lib, self.changed)
        self.canvas.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewHeightSizable)
        self.content.addSubview_(self.canvas)
        self.view = self.canvas
        self.canvas.set_logger(self.log)

        self._build_bar()
        self._build_brush_bar()
        self.win.setContentView_(root)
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

    def _pump(self):
        """Forward the tablet's contact snapshots while this window is key."""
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

    def _build_bar(self):
        x = 12
        self.mode = A.NSSegmentedControl.alloc().initWithFrame_(
            A.NSMakeRect(x, 9, 156, 26))
        self.mode.setSegmentStyle_(A.NSSegmentStyleRounded)
        self.mode.setSegmentCount_(len(MODE_TITLES))
        for index, (_value, title) in enumerate(MODE_TITLES):
            self.mode.setLabel_forSegment_(title, index)
            self.mode.setWidth_forSegment_(50, index)
        self.mode.setSelectedSegment_(0)
        self.mode.setTarget_(self)
        self.mode.setAction_('onMode:')
        self.bar.addSubview_(self.mode)

        x += 168
        self.paper = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(x, 9, 96, 26), False)
        for key in PAPERS:
            self.paper.addItemWithTitle_(PAPER_TITLES[key])
        self.paper.setTarget_(self)
        self.paper.setAction_('onPaper:')
        self.bar.addSubview_(self.paper)

        x += 104
        self.size = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(x, 9, 96, 26), False)
        for key in SIZES:
            self.size.addItemWithTitle_(SIZE_TITLES[key])
        self.size.setTarget_(self)
        self.size.setAction_('onSize:')
        self.bar.addSubview_(self.size)

        self.page_prev = _icon_button('chevron.left', 'onPrevPage:', self, '上一页')
        self.page_prev.setFrame_(A.NSMakeRect(x + 108, 9, 28, 26))
        self.bar.addSubview_(self.page_prev)
        self.page_label = _label('1 / 1', 12.0)
        self.page_label.setFrame_(A.NSMakeRect(x + 138, 12, 52, 18))
        self.bar.addSubview_(self.page_label)
        self.page_next = _icon_button('chevron.right', 'onNextPage:', self, '下一页')
        self.page_next.setFrame_(A.NSMakeRect(x + 190, 9, 28, 26))
        self.bar.addSubview_(self.page_next)
        self.page_add = _icon_button('plus.square', 'onAddPage:', self, '新建页')
        self.page_add.setFrame_(A.NSMakeRect(x + 222, 9, 28, 26))
        self.bar.addSubview_(self.page_add)

        self.export = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(0, 9, 92, 26), True)
        self.export.addItemWithTitle_('导出')
        for title, action in (('导出 PNG…', 'onExportPNG:'), ('导出 PDF…', 'onExportPDF:')):
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, '')
            item.setTarget_(self)
            self.export.menu().addItem_(item)
        self.bar.addSubview_(self.export)
        self.export.setFrame_(A.NSMakeRect(self.bar.bounds().size.width - 104, 9, 92, 26))
        self.export.setAutoresizingMask_(A.NSViewMinXMargin)

        self.zoom_out = _icon_button('minus.magnifyingglass', 'onZoomOut:', self, '缩小')
        self.zoom_out.setFrame_(A.NSMakeRect(self.bar.bounds().size.width - 196, 9, 30, 26))
        self.zoom_out.setAutoresizingMask_(A.NSViewMinXMargin)
        self.bar.addSubview_(self.zoom_out)
        self.zoom_fit = _icon_button('arrow.up.left.and.down.right.magnifyingglass',
                                     'onZoomFit:', self, '适合窗口')
        self.zoom_fit.setFrame_(A.NSMakeRect(self.bar.bounds().size.width - 164, 9, 30, 26))
        self.zoom_fit.setAutoresizingMask_(A.NSViewMinXMargin)
        self.bar.addSubview_(self.zoom_fit)
        self.zoom_in = _icon_button('plus.magnifyingglass', 'onZoomIn:', self, '放大')
        self.zoom_in.setFrame_(A.NSMakeRect(self.bar.bounds().size.width - 132, 9, 30, 26))
        self.zoom_in.setAutoresizingMask_(A.NSViewMinXMargin)
        self.bar.addSubview_(self.zoom_in)

    def _build_brush_bar(self):
        self.brush_bar = A.NSVisualEffectView.alloc().initWithFrame_(
            A.NSMakeRect(0, 0, 620, BRUSH_BAR))
        self.brush_bar.setMaterial_(A.NSVisualEffectMaterialHUDWindow)
        self.brush_bar.setBlendingMode_(A.NSVisualEffectBlendingModeWithinWindow)
        self.brush_bar.setState_(A.NSVisualEffectStateActive)
        self.brush_bar.setWantsLayer_(True)
        self.brush_bar.layer().setCornerRadius_(BRUSH_BAR / 2)
        self.brush_bar.layer().setMasksToBounds_(True)
        self.content.addSubview_(self.brush_bar)

        self.tool_buttons = {}
        x = 8
        for tool in BRUSHES:
            button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(x, 10, 38, 36))
            button.setBezelStyle_(A.NSBezelStyleRounded)
            image = _symbol(TOOL_SYMBOLS[tool], TOOL_TITLES[tool])
            if image is not None:
                button.setImage_(image)
            else:
                button.setTitle_(TOOL_TITLES[tool])
            button.setToolTip_(TOOL_TITLES[tool])
            button.setTarget_(self)
            button.setAction_('onTool:')
            button.setTag_(BRUSHES.index(tool))
            button.setButtonType_(A.NSButtonTypeToggle)
            self.brush_bar.addSubview_(button)
            self.tool_buttons[tool] = button
            x += 40

        x += 8
        self.swatches = {}
        for color in SWATCHES:
            button = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(x, 16, 22, 22))
            button.setButtonType_(A.NSButtonTypeToggle)
            button.setBordered_(False)
            button.setTitle_('')          # A bordered NSButton otherwise draws "Button".
            button.setWantsLayer_(True)
            layer = button.layer()
            layer.setBackgroundColor_(
                A.NSColor.colorWithSRGBRed_green_blue_alpha_(
                    int(color[1:3], 16) / 255, int(color[3:5], 16) / 255,
                    int(color[5:7], 16) / 255, 1).CGColor())
            layer.setCornerRadius_(11)
            layer.setBorderWidth_(2)
            layer.setBorderColor_(A.NSColor.clearColor().CGColor())
            button.setToolTip_(color)
            button.setTarget_(self)
            button.setAction_('onColor:')
            self.brush_bar.addSubview_(button)
            self.swatches[color] = button
            x += 26

        x += 8
        self.width_slider = A.NSSlider.alloc().initWithFrame_(A.NSMakeRect(x, 16, 80, 24))
        self.width_slider.setMinValue_(1.0)
        self.width_slider.setMaxValue_(24.0)
        self.width_slider.setDoubleValue_(self.canvas.width)
        self.width_slider.setTarget_(self)
        self.width_slider.setAction_('onWidth:')
        self.brush_bar.addSubview_(self.width_slider)
        x += 88
        self.undo_button = _icon_button('arrow.uturn.backward', 'onUndo:', self, '撤销')
        self.undo_button.setFrame_(A.NSMakeRect(x, 13, 28, 30))
        self.undo_button.setKeyEquivalent_('z')
        self.brush_bar.addSubview_(self.undo_button)
        self.redo_button = _icon_button('arrow.uturn.forward', 'onRedo:', self, '重做')
        self.redo_button.setFrame_(A.NSMakeRect(x + 32, 13, 28, 30))
        self.redo_button.setKeyEquivalent_('Z')
        self.brush_bar.addSubview_(self.redo_button)
        x += 76
        self.finger_ink = A.NSButton.alloc().initWithFrame_(A.NSMakeRect(x, 16, 104, 22))
        self.finger_ink.setButtonType_(A.NSButtonTypeSwitch)
        self.finger_ink.setTitle_('手指书写')
        self.finger_ink.setToolTip_('关闭时手指只平移/缩放画布，书写请用笔')
        self.finger_ink.setTarget_(self)
        self.finger_ink.setAction_('onFingerInk:')
        self.finger_ink.setState_(A.NSControlStateValueOn if self._finger_ink_saved()
                                  else A.NSControlStateValueOff)
        self.brush_bar.addSubview_(self.finger_ink)
        self.view.set_finger_ink(self._finger_ink_saved())
        self.status = _label('', 10.5, color=A.NSColor.secondaryLabelColor())
        self.status.setFrame_(A.NSMakeRect(12, 6, SIDEBAR - 24, 30))
        self.status.setLineBreakMode_(A.NSLineBreakByWordWrapping)
        self.status.setMaximumNumberOfLines_(2)
        self.status.setAutoresizingMask_(A.NSViewMaxYMargin)
        self.sidebar.addSubview_(self.status)

    # ------------------------------------------------------------ 布局
    def layout(self):
        if self.win is None or self.view is None:
            return
        size = self.win.contentView().bounds().size
        sand = 18
        width = min(620, max(420, size.width - SIDEBAR - 2 * sand))
        x = SIDEBAR + (size.width - SIDEBAR - width) / 2
        self.brush_bar.setFrame_(A.NSMakeRect(x - SIDEBAR, sand, width, BRUSH_BAR))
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
            page = self.lib.page
            self.page_label.setStringValue_('%d / %d' % (note.page_index + 1, len(note.pages)))
            self.paper.selectItemAtIndex_(PAPERS.index(page.paper))
            self.size.selectItemAtIndex_(list(SIZES).index(page.size))
            self.mode.setSelectedSegment_(
                [value for value, _ in MODE_TITLES].index(self.view.mode))
            self.width_slider.setDoubleValue_(self.view.width)
            for tool, button in self.tool_buttons.items():
                button.setState_(A.NSControlStateValueOn if tool == self.view.tool
                                 else A.NSControlStateValueOff)
            for color, button in self.swatches.items():
                border = (A.NSColor.labelColor() if color == self.view.color
                          else A.NSColor.clearColor())
                button.layer().setBorderColor_(border.CGColor())
                button.setState_(A.NSControlStateValueOn if color == self.view.color
                                 else A.NSControlStateValueOff)
            self.undo_button.setEnabled_(self.lib.can_undo)
            self.redo_button.setEnabled_(self.lib.can_redo)
            hint = ''
            if self.view.mode == 'pen' and not self.view.has_tablet():
                hint = '未检测到数位笔 · 可切换手指或鼠标模式'
            elif self.view.mode == 'finger' and not self._touch_ready():
                hint = '手指模式需要平板触点 · 鼠标模式可直接用'
            elif self.view.mode == 'finger' and not self.view.arbiter.finger_ink:
                hint = '手指模式：单指/双指拖动平移，捏合缩放 · 书写请用笔'
            self.status.setStringValue_(self.error or hint)
            self.status.setTextColor_(A.NSColor.systemRedColor() if self.error
                                      else A.NSColor.secondaryLabelColor())
            self.win.setDocumentEdited_(self.dirty)
            self.win.setTitle_('%s — %s' % (note.title, APP_TITLE))
        finally:
            self.selecting = False

    def _touch_ready(self):
        try:
            import dptouch_canvas_touch as CT
            return CT.mailbox().interested()
        except Exception:
            return False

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

    def onFingerInk_(self, sender):
        enabled = sender.state() == A.NSControlStateValueOn
        self.view.set_finger_ink(enabled)
        A.NSUserDefaults.standardUserDefaults().setBool_forKey_(
            enabled, 'touchcanvas.fingerInk')
        self.refresh()

    def onMode_(self, sender):
        mode = MODE_TITLES[max(0, sender.selectedSegment())][0]
        self.view.set_mode(mode)
        self.changed()

    def onPaper_(self, sender):
        self.lib.set_paper(PAPERS[sender.indexOfSelectedItem()])
        self.changed()

    def onSize_(self, sender):
        self.lib.set_size(list(SIZES)[sender.indexOfSelectedItem()])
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

    def onZoomOut_(self, sender):
        self.view.zoom_by(0.8)

    def onZoomFit_(self, sender):
        self.view.fit_page()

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
