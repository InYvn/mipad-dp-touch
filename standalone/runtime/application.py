"""One Dock app and one built-in controller. No status daemon or launch item."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import AppKit as A
import objc

import dptouch_sdk as SDK
import displays
import product as P


def alert(title, message, accept=None):
    a = A.NSAlert.alloc().init()
    a.setMessageText_(title)
    a.setInformativeText_(message)
    # Return/Escape must never discard unsaved work.
    a.addButtonWithTitle_('取消' if accept else '好').setKeyEquivalent_('\r')
    if accept:
        a.addButtonWithTitle_(accept)
    return a.runModal() == A.NSAlertSecondButtonReturn


class ScreenChoice(A.NSObject):
    def selected_(self, sender):
        self.go.setEnabled_(sender.indexOfSelectedItem() > 0)


def chooser(desktop):
    recommended = desktop.recommended()
    a = A.NSAlert.alloc().init()
    a.setMessageText_(P.PROMPT)
    a.setInformativeText_(P.DETAIL + '\n\n' + P.ACCESS)
    go = a.addButtonWithTitle_(P.ACTION)
    a.addButtonWithTitle_('取消').setKeyEquivalent_('\x1b')
    picker = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(A.NSMakeRect(0,0,370,30), False)
    picker.menu().setAutoenablesItems_(False)
    picker.addItemWithTitle_('请选择显示器…')
    picker.itemAtIndex_(0).setEnabled_(False)
    for index, screen in enumerate(desktop.screens, 1):
        title = screen.title(desktop.primary)
        if screen.id == recommended:
            title = '推荐 · 小米平板  ' + title
        picker.addItemWithTitle_(title)
        if screen.id == recommended or len(desktop.screens) == 1:
            picker.selectItemAtIndex_(index)
    handler = ScreenChoice.alloc().init()
    handler.go = go
    picker.setTarget_(handler)
    picker.setAction_('selected:')
    handler.selected_(picker)
    a.setAccessoryView_(picker)
    a.window().setInitialFirstResponder_(picker)
    return a, picker, handler


def ask_display(desktop):
    a, picker, handler = chooser(desktop)
    # A blank choice is never interpreted as the main display.
    if a.runModal() != A.NSAlertFirstButtonReturn:
        return None
    i = picker.indexOfSelectedItem()
    if not 1 <= i <= len(desktop.screens):
        raise displays.Unavailable('请先从列表中选择显示器。')
    return desktop.screens[i-1].id


def add(menu, label, selector, target=None, key=''):
    item = menu.addItemWithTitle_action_keyEquivalent_(label, selector, key)
    if target is not None:
        item.setTarget_(target)
    return item


class Launcher(A.NSObject):
    @objc.python_method
    def menus(self, app):
        bar = A.NSMenu.alloc().init()
        def menu(label):
            out = A.NSMenu.alloc().initWithTitle_(label)
            add(bar, label, None).setSubmenu_(out)
            return out
        main = menu(P.BRAND)
        add(main, '关于 ' + P.BRAND + ' 与访问权限…', 'about:', self)
        if P.BRAND == 'TouchPort':
            add(main, '辅助功能授权…', 'permissions:', self)
        main.addItem_(A.NSMenuItem.separatorItem())
        add(main, '隐藏 ' + P.BRAND, 'hide:', app, 'h')
        add(main, '退出 ' + P.BRAND, 'terminate:', app, 'q')
        edit = menu('编辑')
        add(edit, '撤销', 'undo:', key='z')
        add(edit, '重做', 'redo:', key='Z')
        edit.addItem_(A.NSMenuItem.separatorItem())
        for text, key, sel in [('剪切','x','cut:'),('复制','c','copy:'),
                               ('粘贴','v','paste:'),('全选','a','selectAll:')]:
            add(edit, text, sel, key=key)
        window = menu('窗口')
        add(window, '显示' + P.NAME, 'show:', self, '1')
        if P.ROLE:
            add(window, '重新选屏…', 'change:', self, '2')
        add(window, '关闭窗口', 'performClose:', key='w')
        app.setMainMenu_(bar)
        self.menu = bar

    @objc.python_method
    def setup(self, create, testing=False):
        self._quitting = self.selecting = self.failed = False
        self._ink_text_ui = None
        self.screen = displays.Binding()
        self.bound = False
        self.epoch = 0
        self.testing = testing
        self.timer = None
        SDK.binding = self.screen
        SDK.owner = self
        if P.BRAND == 'TouchStage':
            from gestures import Navigation
            self.gestures = Navigation()
        self.controller = create(on_hide=self.hidden)
        self._plug_ctls = {P.BRAND.lower(): self.controller}
        self.menus(A.NSApp)

    def applicationDidFinishLaunching_(self, note):
        self.timer = A.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            .25, self, 'tick:', None, True)
        if P.ROLE:
            center = A.NSWorkspace.sharedWorkspace().notificationCenter()
            for name in (A.NSWorkspaceWillSleepNotification, A.NSWorkspaceScreensDidSleepNotification,
                         A.NSWorkspaceSessionDidResignActiveNotification):
                center.addObserver_selector_name_object_(self, 'sleep:', name, None)
            A.NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
                self, 'changed:', A.NSApplicationDidChangeScreenParametersNotification, None)
        self.show_(None)

    def about_(self, _):
        text = P.ACCESS
        if P.ROLE:
            text += '\n\n⌘1 显示窗口，⌘2 重新选屏。休眠或屏幕布局变化后，请重新选屏。'
        alert(f'{P.BRAND}  {P.VERSION}  ·  {P.NAME}', text)

    def permissions_(self, _):
        if P.BRAND == 'TouchPort':
            import permission
            permission.explain()

    def applicationDockMenu_(self, app):
        # Non-activating panels do not own the menu bar while the user draws.
        menu = A.NSMenu.alloc().init()
        add(menu, '显示' + P.NAME, 'show:', self)
        if P.ROLE:
            add(menu, '重新选屏…', 'change:', self)
        if P.BRAND == 'TouchPort':
            add(menu, '辅助功能授权…', 'permissions:', self)
        add(menu, '关于与访问权限…', 'about:', self)
        return menu

    @objc.python_method
    def hidden(self, *_):
        self.screen.clear()
        self.bound = False

    @objc.python_method
    def clear_output(self, reason):
        self.hidden()
        ctl = self.controller
        if reason == 'choose' and P.BRAND == 'TouchProof' and getattr(ctl,'win',None):
            # Keep pending review edits in memory while removing both outputs.
            ctl.stop_output()
            ctl.layout = None
            ctl.win.orderOut_(None)
        elif hasattr(ctl, 'suspend'):
            ctl.suspend('display' if reason == 'choose' else reason)

    def sleep_(self, _):
        self.epoch += 1
        if P.ROLE:
            self.clear_output('sleep')

    def changed_(self, _):
        self.epoch += 1
        if self.bound and self.screen.layout() is None:
            self.clear_output('display')

    def applicationWillHide_(self, _):
        if P.ROLE and not self.selecting:
            self.clear_output('pause')

    def applicationDidUnhide_(self, _):
        if P.ROLE and not self.bound and not self.selecting:
            self.show_(None)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.show_(None)
        return True

    def change_(self, _):
        self.present(True)

    def show_(self, _):
        self.present(False)

    @objc.python_method
    def present(self, change):
        if self.selecting or self._quitting or A.NSApp.modalWindow():
            return
        ctl = self.controller
        if ctl.is_visible and not change:
            w = getattr(ctl,'win',None)
            if w:
                if w.isMiniaturized():
                    w.deminiaturize_(None)
                w.orderFrontRegardless()
            return
        if change and any(getattr(ctl,k,None) for k in (
                'task','job','dialog','exporting','modal','choosing','review_job',
                'transcribing','pending','editor','placing')):
            alert('当前操作尚未结束', '请先完成或取消操作，再重新选屏。')
            return
        self.selecting = True
        try:
            if P.ROLE:
                if change and ctl.is_visible:
                    if P.BRAND == 'TouchView' and ctl.mode != 'sample':
                        if not alert('结束当前镜像并重新选屏？','临时标记也会清除。','结束镜像'):
                            return
                    self.clear_output('choose')
                self.hidden()
                desktop = self.screen.read()
                if P.ROLE != 'overlay' and len(desktop.screens) > 2:
                    raise displays.Unavailable('此工具需要一对独立屏幕，请先只保留两块扩展屏。')
                if P.ROLE == 'pair' and len(desktop.screens) == 1:
                    if change:
                        alert('当前只有一块屏幕', '可先使用单屏预览。连接扩展屏幕后，按 ⌘2 重新选屏。')
                else:
                    A.NSApp.activateIgnoringOtherApps_(True)
                    epoch = self.epoch
                    target = ask_display(desktop)
                    if target is None:
                        return
                    if epoch != self.epoch:
                        raise displays.Unavailable('选屏时显示环境发生了变化，请重新确认。')
                    self.screen.select(desktop, target)
                    if P.BRAND == 'TouchStage':
                        if not P.presenter_fits(self.screen.layout()):
                            raise displays.Unavailable('讲者屏需要至少 670 × 535 点可用空间，请换一块屏幕。')
                    self.bound = True
            if P.BRAND == 'TouchPort':
                A.NSApp.deactivate()
            ctl.show()
            self.failed = False
        except displays.Unavailable as exc:
            self.hidden()
            alert('无法选屏', str(exc) + '\n\n按 ⌘2 或点 Dock 图标重试。')
        except Exception:
            self.clear_output('pause')
            if self.testing:
                raise
            alert('暂时无法打开' + P.NAME, '请检查可用空间和显示设置，点 Dock 图标重试。')
        finally:
            self.selecting = False

    def tick_(self, _):
        if self.selecting or self._quitting or self.failed:
            return
        try:
            if self.bound and self.screen.layout() is None:
                self.clear_output('display')
                return
            c = self.controller
            if c.is_visible and hasattr(c, 'tick'):
                c.tick()
        except Exception:
            self.failed = True
            self.clear_output('pause')
            if self.testing:
                raise
            alert('已暂停' + P.NAME, '为保护当前内容，已停止输出。点 Dock 图标重试。')

    def applicationShouldTerminate_(self, _):
        c = self.controller
        if P.BRAND == 'TouchCanvas' and not c.save():
            alert('笔记尚未保存', '请检查本机可用空间和数据目录权限，再尝试退出。')
            return A.NSTerminateCancel
        if getattr(c,'unsaved',False) and not alert(
                '仍有未保存的内容', '退出会丢失未保存的工作。请先返回窗口保存。', '放弃并退出'):
            return A.NSTerminateCancel
        return A.NSTerminateNow

    def applicationWillTerminate_(self, _):
        self._quitting = True
        if self.timer:
            self.timer.invalidate()
        A.NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
        A.NSNotificationCenter.defaultCenter().removeObserver_(self)
        self.controller.close()
        self.hidden()
        SDK.owner = SDK.binding = None


def smoke(create, app):
    """Build real, hidden native views. No system picker, AX query or file import."""
    with TemporaryDirectory(prefix=P.BRAND+'-check-') as tmp:
        SDK._test_root = Path(tmp)
        delegate = Launcher.alloc().init()
        delegate.setup(create, testing=True)
        c = delegate.controller
        try:
            assert not c.is_visible and SDK.dp_layout() is None
            c.build()
            assert c.win and not c.win.isVisible()
            if P.ROLE:
                from displays import Desktop, Screen
                f = (0,0,1440,900)
                frame = (1440,0,1704,1136)
                d = Desktop(7,(Screen(7,'内建',f,f,f,True,1,2,0,2),
                               Screen(8,'外接',frame,frame,(1440,-236,1704,1136),False,25001,4,0,2)))
                d.checked([7,8])
                box, popup, choice = chooser(d)
                assert popup.indexOfSelectedItem() == 2 and not box.window().isVisible()
                assert choice.go.isEnabled()
                popup.selectItemAtIndex_(0)
                choice.selected_(popup)
                assert not choice.go.isEnabled()
                assert delegate.applicationDockMenu_(app).numberOfItems() >= 3
                delegate.screen.read = lambda:d
                for dest in (7,8):
                    delegate.screen.select(d,dest)
                    assert SDK.dp_layout()['tablet'] == dest
                    P.verify_layout(c, SDK.dp_layout())
                delegate.screen.clear()
            if P.BRAND == 'TouchCanvas':
                assert Path(c.root).parent == Path(tmp)
            assert not c.is_visible
        finally:
            delegate.applicationWillTerminate_(None)
            SDK._test_root = None
    print(P.BRAND, P.VERSION, 'SELFTEST OK', flush=True)


def main(create):
    app = A.NSApplication.sharedApplication()
    if '--selftest' in sys.argv:
        app.setActivationPolicy_(A.NSApplicationActivationPolicyProhibited)
        smoke(create,app)
        return
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    delegate = Launcher.alloc().init()
    try:
        delegate.setup(create)
    except Exception:
        alert('无法启动 ' + P.BRAND, '请检查应用是否完整，以及本机应用支持目录是否可写。')
        return
    app.setDelegate_(delegate)
    app.run()
