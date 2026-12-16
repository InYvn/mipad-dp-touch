"""Built-in discovery and permissions for separately released DP-in plugins.

A catalog entry describes the project. Its latest version and checksum always
come from that project's release, never from the host version or this file.
"""


def _project(brand, name, symbol, blurb, access):
    pid = brand.lower()
    return dict(id=pid, brand=brand, name=name, symbol=symbol, blurb=blurb,
                access=access, entry=pid + "_plugin", repo="InYvn/" + brand,
                min_host="2.5.0", asset_re=rf"^{pid}-plugin-[0-9]+\.[0-9]+\.[0-9]+\.zip$")


DISPLAY_PLUGINS = (
    _project("TouchPort", "窗口投送", "rectangle.on.rectangle",
             "在双屏示意图上拖动分区和分隔线，安排最多四个应用。可先离线设计，接线后应用，拔线前收回。",
             "按需列出运行中的应用。通过辅助功能记录或移动普通窗口。投送时可还原应用唯一的最小化窗口，撤回时重新最小化。工作区仅在本机保存应用名称、标识和相对位置。不读取窗口标题或文档内容。"),
    _project("TouchInk", "屏幕批注", "pencil.tip",
             "在平板上分多页标注，按缩略图找回标记。框选手写摘录，可在本机取字、校对和复制。",
             "只覆盖平板可用画面。可保存全部笔迹或导出透明 PNG。取字只处理选中的画笔笔迹。主动复制时写入本机剪贴板。不截屏。"),
    _project("TouchStage", "双屏演示", "play.rectangle",
             "在平板上挑页和分步讲解，支持白板、笔记和双指控页。演讲倒计时，按观众页复盘两轮用时。",
             "读取自选讲稿、白板、步骤、笔迹、对照笔记和内置练习。确认后放映。双指控页需另行开启，限平板前台控场窗口。个人笔记仅随「导出对照」写入 PDF。本机取字只处理选中的画笔笔迹。本次保留两轮用时汇总。主动复制时写入本机剪贴板。"),
    _project("TouchTrace", "透写台", "square.on.square",
             "在平板上叠放底图或绘画辅助线。沿图找消点，画透视、轴测图和方格。跟随数位板精绘区。",
             "只读取你选的 PNG、JPEG 或内置线稿。手动显示在平板上，底图不接收操作。不会截屏或保存副本，屏幕共享时可能看见底图。"),
    _project("TouchView", "单窗镜像", "macwindow.on.rectangle",
             "平板上查看一个窗口，框选放大、定格圈画。双区对照时可边写 A 区，边看 B 区更新。",
             "你在系统选择器中共享一个窗口。同一窗口内的新标签和文件也可能显示。定格不会暂停共享，画面和临时批注只在本机内存中，恢复、换布局或结束时清空定格和笔迹。不采集声音或写入文件。"),
    _project("TouchProof", "双屏校对", "square.split.2x1",
             "按内容对齐增删页，平板核对改稿，另一屏看原稿。圈出改动、写意见并导出 PDF 校对单。",
             "只读打开所选的 PDF、图片和校对草稿。确认后双屏显示。未存意见可在本次运行中恢复。仅按需保存草稿或含两版局部画面的 PDF，不截图，不修改原稿。"),
    _project("TouchMeasure", "双屏量尺", "ruler",
             "在平板标点，Mac 看距离、夹角和面积。支持四角定标、正视图和 PDF 明细。",
             "仅在开始后覆盖平板的独立显示区域。不读取底图或截屏。测点暂存在本次运行中，手动复制才写入本机剪贴板。可保存含测点图和计算结果的 PDF。"),
)


# Read-only compatibility with previously installed 2.5.0 previews. No future
# release needs an entry here. The last digest authenticates the sorted file
# names and hashes because these older markers didn't store a tree digest.
LEGACY_INSTALLS = {
    "touchport": ("0.3.2",
        "3c98b5b82e24e1716a9594b7a2b4bb2c611ec3b887a19c8c7475799ee1469df0",
        "b1538ce9311a4636c54e371dfccd308a1a335eddc11876aa2a2b229065192e8d"),
    "touchink": ("0.4.0",
        "fb7523dc6251fa976c7374d9821805038894653b271d94d2088c7086b7758259",
        "573b092b0f9613031a701848bd8aee616bccf046fc3496614c8b6321c4ffff68"),
    "touchstage": ("0.9.0",
        "e86a5dc9a8b78083052fc6b88b69b0abc18249107dc0c666a455ab32f05b81e9",
        "dd6e5fd250b2849e888c08b07db6b55497ea550ca367a4cf811260787bdf52c6"),
    "touchtrace": ("0.3.1",
        "efab9a7a0cf8d6e7d881878b5eac7efd998ea9d5fd27b7c7a0a70bf9c70fd220",
        "095efef2ea0c16b7086f1ef9c4708908c42ade5207216f1e1a2a9c47abbbcbaa"),
    "touchview": ("0.3.1",
        "71f25a8d00d5f2b831040a1b8037ce376c53289bfc77a300e52fa7f39eb530e8",
        "37636505d1a418169dd6e76cbefbdcc35c1415c4bbd6d9c2a6daa8042ddf0217"),
    "touchproof": ("0.3.1",
        "ea0c5aefa39690765a99d6d0443905705fac38d48bde7f3f5c11e93cb9ce2c59",
        "c07083b0d444f79a04219dad5a71bff960d1d69730b94f5a3d1ae261b792dbae"),
    "touchmeasure": ("0.3.1",
        "8d82ecc36e6a4373637db603da581775b63677c44000466decb317f1f483731b",
        "ee719069f9aebdfeb1aae8ea93aa5edfad6d21d7960f2dcd07d77c313b2e1a56"),
}
