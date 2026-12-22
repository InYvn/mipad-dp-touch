"""Only included in TouchPort. Never prompt on launch or during polling."""
import AppKit as A
import ApplicationServices as AX


def trusted():
    return bool(AX.AXIsProcessTrusted())


def explain():
    a = A.NSAlert.alloc().init()
    if trusted():
        a.setMessageText_('TouchPort 已获得辅助功能权限')
    else:
        a.setMessageText_('允许 TouchPort 移动所选窗口？')
    a.setInformativeText_(
        '投送和撤回需要读取、调整所选窗口的位置、大小及最小化状态。'
        '不读取文档内容，不需要录屏或输入监控。未授权也能预览和设计布局。\n\n'
        '请在「系统设置 → 隐私与安全性 → 辅助功能（设备控制和数据访问）」中允许 TouchPort，'
        '然后回到应用重新操作。')
    a.addButtonWithTitle_('打开系统设置…')
    a.addButtonWithTitle_('返回').setKeyEquivalent_('\x1b')
    if a.runModal() == A.NSAlertFirstButtonReturn:
        if not trusted():
            AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
        A.NSWorkspace.sharedWorkspace().openURL_(A.NSURL.URLWithString_(
            'x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_Accessibility'))
