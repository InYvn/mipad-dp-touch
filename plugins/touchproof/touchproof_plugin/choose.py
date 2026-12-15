"""Every external read starts with a deliberate, single-file choice."""
import AppKit as A

from ._chrome import R


def file(side):
    chooser = A.NSOpenPanel.openPanel()
    chooser.setTitle_("打开原稿 A" if side==0 else "打开改稿 B")
    chooser.setAllowedFileTypes_(["pdf","png","jpg","jpeg"])
    chooser.setCanChooseDirectories_(False)
    chooser.setAllowsMultipleSelection_(False)
    chooser.setMessage_("只读打开 PDF（300 页、64 MB 以内）或单张 PNG、JPEG（32 MB 以内）。")
    if chooser.runModal()!=A.NSModalResponseOK:
        return None
    url = chooser.URL()
    if url and url.isFileURL():
        return str(url.path())
    return None


def page_number(value,limit):
    value = value.strip()
    if not 1<=len(value)<=3 or not value.isascii() or not value.isdecimal() or not 1<=int(value)<=limit:
        raise ValueError(f"请输入 1 至 {limit} 之间的页码。")
    return int(value)-1


def pages(order):
    prompt = A.NSAlert.alloc().init()
    prompt.setMessageText_("指定两版对应的页码")
    prompt.setInformativeText_("选择要一起看的两页。继续翻页时会沿用页码差，点「同号」可恢复。")
    prompt.addButtonWithTitle_("一起查看")
    prompt.addButtonWithTitle_("取消")
    form = A.NSView.alloc().initWithFrame_(R(0,0,292,86))
    fields = []
    for i,(letter,n) in enumerate(zip(("A 原稿","B 改稿"),order.counts)):
        label = A.NSTextField.labelWithString_(f"{letter}     共 {n} 页")
        label.setFrame_(R(2,52-40*i,166,25))
        form.addSubview_(label)
        field = A.NSTextField.alloc().initWithFrame_(R(176,51-40*i,105,26))
        field.setAccessibilityLabel_(letter+"页码")
        field.setStringValue_(str(1+(order.pages[i] or 0)))
        form.addSubview_(field)
        fields.append(field)
    fields[0].setNextKeyView_(fields[1])
    prompt.setAccessoryView_(form)
    prompt.window().setInitialFirstResponder_(fields[0])
    if prompt.runModal()!=A.NSAlertFirstButtonReturn:
        return None
    try:
        return order.paired(*(page_number(str(f.stringValue()),n)
                              for f,n in zip(fields,order.counts)))
    except ValueError:
        raise ValueError("请分别输入两份文件内实际存在的数字页码。") from None
