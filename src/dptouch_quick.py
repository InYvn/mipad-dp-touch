"""A closed list of DP-in destinations. No dynamic selectors, paths or key bindings."""
from dataclasses import dataclass
import unicodedata


@dataclass(frozen=True)
class Group:
    name: str
    symbol: str
    headline: str
    line1: str
    line2: str
    color: int


GROUPS = {
    "desk":Group("扩展桌面","rectangle.on.rectangle","把工作窗口放到平板",
                 "按桌上的实际位置安排两块屏幕，","再把常用的几个窗口一起移过去。",0x375EBF),
    "draw":Group("手写与绘画","pencil.tip","把平板当作数位板",
                 "先试试笔感，再让笔尖指向 Mac 画布。","需要时，可把画面返显到笔尖下方。",0x0D806A),
    "teach":Group("批注与讲解","rectangle.inset.filled.and.person.filled","边讲边写",
                  "在平板上查看个人笔记、控制进度，","让观众看整页讲稿或白板。",0xAC522F),
    "compare":Group("镜像与校对","square.split.2x1","放大细节，两边对照",
                    "只把一个窗口显示在平板上，","或把原稿和改稿分别放到两块屏幕。",0x8051B1),
    "input":Group("手指、笔与键盘","hand.tap","选对输入方式",
                  "手指、笔和键盘各有独立设置。","检查缩放冲突，或试试键盘的图标键。",0x146F99),
    "check":Group("连接排查","waveform.path.ecg","检查连接、画面和触控",
                  "回看接口出现的顺序，检查画面细节，","再试试手指和笔尖的实际落点。",0xA54B64),
    "saved":Group("已固定","pin.fill","常用的操作放在手边",
                  "在下方点图钉可取消固定。","最多三个，设备工作台和菜单栏同步显示。",0x7052B0),
}
FIRST = "desk"
MAX_PINS = 3


@dataclass(frozen=True)
class Tool:
    title: str
    symbol: str
    description: str
    keywords: str
    page: str = ""
    section: int | None = None


TOOLS = {
    "desk":Tool("平板摆放","rectangle.2.swap","选择主屏、排列和档位。先试用 15 秒，确认后保存。",
                "左右 上下 显示器 档位 分辨率 位置 排列 缩放 屏幕组合 边缘 方向"),
    "touchport":Tool("窗口投送","macwindow","将窗口投到平板，保存多应用布局，拔线前收回。",
                     "分屏设计 平铺 移动 工作区 摆放 找回 并排 多窗口 分隔线"),
    "audio":Tool("亮度与声音","speaker.wave.2","单独调暗平板，或让播放设备随连接切换。",
                 "背光 音频 输出 耳机 屏幕 发声 DDC HDMI","display",2),
    "pressure":Tool("笔感向导","scribble","用三笔调整轻重，试写对比后再保存。",
                    "压感 压力 试写 画线 曲线 软硬"),
    "pad":Tool("数位板模式","pencil.and.outline","把笔映射到另一屏，试试局部精绘或画布返显。",
               "专业笔 画布导航 触控笔 放大 主屏 扩展屏 书写区 手绘板 数位屏 共享"),
    "touchtrace":Tool("透写台","square.on.square","叠放参考图，在下方的绘图应用里临摹。",
                      "描图 透明 洋葱皮 模板 灯塔 底图 旋转 网格 辅助线 消点 取线 透视 轴测 方格 街角"),
    "touchstage":Tool("双屏演示","rectangle.on.rectangle.angled","边放映边写个人笔记，逐步揭晓答案或切换白板。",
                      "分步 讲课 教学 白板 PDF 讲稿 批注 黑屏 计时 笔记 定格 观众 作业 双指控页 翻页 取字 手写识别 OCR 总览 缩略图 清单 编排 排练 复盘 倒计时 用时 复讲"),
    "touchink":Tool("屏幕批注","pencil.tip.crop.circle","直接在平板画面上圈画，按页整理和导出笔迹。",
                    "聚光灯 书写 画箭头 标记 草稿 复制 手写 PNG 摘录 取字 手写识别 OCR"),
    "mirror":Tool("方向与镜像","rectangle.on.rectangle","对齐横竖屏，试用主屏镜像或测量画面黑边。",
                  "旋转 黑边 落点 竖屏 同屏 画面比例 触点 显示器","display",1),
    "touchview":Tool("单窗镜像","macwindow.on.rectangle","在平板放大一个窗口，固定表头或定格批注。",
                     "单窗口 定格 对照 双区 共享 表格 图像 演示"),
    "touchproof":Tool("双屏校对","square.split.2x1","逐页比较文件，标出差异，整理意见并导出 PDF。",
                      "图片 滑动 比较 变化 原稿 改稿 内容配页 增删页 插页 缺页 批量收集 校对单 反馈"),
    "touchmeasure":Tool("双屏量尺","ruler","平板上标点，Mac 计算距离、夹角、面积和周长。",
                        "直尺 尺规 测量 定标 比例 折线 长度 角度 平面图 练习 斜拍 四角 正视图 透视校正 测量单 PDF"),
    "screen":Tool("屏幕与光标","display","对照分辨率和两屏大小，选择笔尖和光标所在的屏幕。",
                  "刷新率 Hz 点按 缩放 HiDPI 显示器 档位对照 目标 光标 跨屏 两屏等大 物理大小 字号 一样大","display",0),
    "touch":Tool("手指触控","hand.tap","查看系统原生和兼容触控的状态，调整触控手势。",
                 "原生 兼容 点击 拖动 双指 触摸 触控屏 滚动","touch"),
    "pen":Tool("触控笔","pencil.tip","切换导航交互与专业笔，调整笔感或对齐笔尖。",
               "侧键 手势 对齐 校准 偏移 稳笔 尖端 压感 画笔 数位板","gestures"),
    "keyboard":Tool("悬浮键盘","keyboard","检查图标键、触控板捏合与系统缩放冲突。",
                    "F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 Fn 功能键 音量 亮度 修饰键 滚动 放大 勿扰","keyboard"),
    "link":Tool("接线回放","point.3.connected.trianglepath.dotted","回看屏幕与两路输入的变化，对照重连前后状态。",
                "掉线 接口 连接 拔线 双接口 数据 断开 无信号 没反应 排查 摘要"),
    "test":Tool("触控检查","scope","对照实际点击和拖动，检查双指开合或专业笔压感。",
                "九点 连线 偏移 检测 落点 拖动 手指 触摸 断触 诊断 捏合"),
    "picture":Tool("画面检查","rectangle.inset.filled","在平板上看边界、细线、灰阶、纯色和移动，比较两次观察。",
                   "显示器 纯色 测试图 模糊 字体 颗粒 刷新率 细线 拖影 渐变 分辨率 色阶"),
    "permissions":Tool("系统权限","checkmark.shield","检查辅助功能和输入监控授权，查看引导。",
                       "桥接 没权限 无法输入 辅助功能 输入监控 授权 设备控制","permissions"),
}
SECTIONS = {
    "desk":("desk","touchport","audio"),
    "draw":("pressure","pad","touchtrace","touchmeasure"),
    "teach":("touchstage","touchink","mirror"),
    "compare":("touchview","touchproof","screen"),
    "input":("touch","pen","keyboard"),
    "check":("link","picture","test","permissions"),
}
PLUGINS = frozenset(("touchport","touchtrace","touchstage","touchink","touchproof","touchview","touchmeasure"))
PRACTICE = frozenset(("touchstage","touchview","touchproof","touchtrace","touchport","touchmeasure",
                      "pressure","desk","pad"))


def group_for(key):
    return next((name for name,tools in SECTIONS.items() if key in tools),FIRST)


def clean(value):
    if not isinstance(value,(tuple,list)):
        return ()
    unique = {}
    for name in value[:64]:
        if type(name) is str and name in TOOLS:
            unique[name] = None
        if len(unique)==MAX_PINS:
            break
    return tuple(unique)


def pinned(pins,tool):
    items = clean(pins)
    if type(tool) is not str or tool not in TOOLS:
        raise ValueError("无法固定此操作。")
    if tool in items:
        return tuple(t for t in items if t!=tool)
    if len(items)>=MAX_PINS:
        raise ValueError("已固定三个操作，请先在「已固定」中取消一个。")
    return items+(tool,)


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC",str(value)[:80]).casefold().split())


def matches(group,pins,query):
    query = normalize(query)
    if not query:
        return clean(pins) if group=="saved" else SECTIONS.get(group,SECTIONS[FIRST])
    hits = []
    for key,t in TOOLS.items():
        name = normalize(t.title)
        haystack = normalize(key+" "+t.title+" "+t.keywords)+" "+normalize(
            t.description+" "+GROUPS[group_for(key)].name)
        if all(part in haystack for part in query.split()):
            rank = (0 if query==name or query==key else 1 if query in name else 2)
            hits.append((rank,key))
    return tuple(n for _,n in sorted(hits,key=lambda h:h[0]))


def rows(group,pins,query,page):
    result = matches(group,pins,query)
    pages = max(1,(len(result)+2)//3)
    at = min(max(0,page),pages-1)
    return result[at*3:at*3+3],at,pages,len(result)


@dataclass(frozen=True)
class State:
    screen: str = "unknown"
    running: bool = False
    pro: bool = False
    ax: bool = False
    pad: bool = False
    pen: bool = False
    busy: bool = False


@dataclass(frozen=True)
class Action:
    verb: str
    caption: str
    hint: str
    enabled: bool = True


def resolve(key,state,*,plugin="",paired=False):
    """A route is an invitation to open UI. No one-click setting changes."""
    if key not in TOOLS:
        return Action("","不可用","此操作不存在。",False)
    if key in PLUGINS:
        if plugin=="visible":
            return Action("","使用中","已打开。请切换到对应窗口操作。",False)
        if state.busy:
            return Action("","请稍候","扩展操作尚未完成。",False)
        if plugin=="other":
            return Action("extensions","查看扩展","版本不匹配，请在扩展页核对配套版本。")
        if plugin!="ready":
            return Action("install","安装配套版…" if paired else "导入 ZIP…",
                          "可选插件 · 打开前先校验并由你确认安装。")
        if state.pad and key!="touchtrace":
            return Action("","数位板使用中","请先结束数位板模式。",False)
        if state.screen!="extended" or not state.running:
            if key=="touchport":
                return Action("open","在 Mac 试用","可在「工作区 → 分屏设计」离线排版。")
            if key in PRACTICE:
                return Action("open","在 Mac 试用","可先用内置练习。连接后再试平板上的操作。")
            return Action("open","打开插件","在独立的平板扩展屏上使用，打开后检查设备。")
        return Action("open","打开插件","已安装配套版 · 打开后核对当前屏幕。")
    if TOOLS[key].page:
        return Action("settings","去设置","打开相应设置页，不自动更改选项。")
    if key=="pad" and state.pad:
        return Action("","使用中","请在平板工具栏或触控笔设置中结束。",False)
    if key=="link":
        return Action("panel","打开回放…","接线前后都能打开，关闭后清空本次记录。")
    if key=="test":
        return Action("panel","打开检查…","在平板上操作前，会先检查屏幕和输入条件。")
    if key=="picture":
        return Action("panel","查看检查图…","可在 Mac 预览。确认后才会铺满平板，不改显示设置。")
    if key=="desk":
        return Action("panel","打开摆放…","仅打开布局预览。切档或试用需另行确认。")
    if key=="pad" and state.screen=="main" and state.pro and state.pen and state.ax:
        return Action("panel","设置书写区…","平板可保留为主屏，使用另一块扩展屏绘图。")
    if not state.pro or not state.pen or not state.ax or state.screen!="extended":
        return Action("panel","试试示例…" if key=="pressure" else "导航练习…",
                      "可先试用示例。实际书写需要专业笔和独立扩展屏。")
    return Action("panel","打开向导…" if key=="pressure" else "设置书写区…",
                  "仅打开设置，确认后再使用平板上的专业笔。")
