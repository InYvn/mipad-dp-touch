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


def review_file(action):
    loading = action=="rload"
    pdf = action=="rpdf"
    panel = A.NSOpenPanel.openPanel() if loading else A.NSSavePanel.savePanel()
    panel.setAllowedFileTypes_(["pdf" if pdf else "mdpproof"])
    if loading:
        panel.setTitle_("打开校对草稿")
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setMessage_("只载入与当前 A、B 原文件一致的校对草稿。")
    else:
        panel.setNameFieldStringValue_("双屏校对单.pdf" if pdf else "双屏校对.mdpproof")
        panel.setMessage_("包含所有记录、两版框内图像和文字意见，包括已核对的条目。"
                          if pdf else "保存匹配信息、页码、区域、处理状态和文字意见。重新打开时需原文件。")
    if panel.runModal()!=A.NSModalResponseOK:
        return None
    url = panel.URL()
    return str(url.path()) if url and url.isFileURL() else None


def pages(order,*,editing=False):
    prompt = A.NSAlert.alloc().init()
    prompt.setMessageText_("指定两版对应的页码")
    message = ("只改变预览。两页之间受影响的配对会拆开，其他配对保留。可撤销。" if editing else
               "将退出内容配页，后续翻页使用固定页码差。取消可保留配页。" if order.rows else
               "选择要一起看的两页。继续翻页时会沿用页码差，点「同号」可恢复。")
    prompt.setInformativeText_(message)
    prompt.addButtonWithTitle_("配为一组" if editing else "一起查看")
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
