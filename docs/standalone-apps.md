# 独立 Mac 应用下载

适用于 **Apple 芯片 Mac，macOS 13 或更新版本**。每款应用可以单独下载和运行。无需安装 Mipad DP Touch、平板模块或 Python。普通显示器也能用。

点击版本号直接下载 DMG，点击应用名查看发布说明。核对[各版本的 SHA-256](standalone-SHA256SUMS.txt) 后打开 DMG，将 App 拖到「应用程序」，推出镜像后从「应用程序」打开。

| 应用 | 独立下载 | 屏幕和使用范围 |
| --- | --- | --- |
| [屏幕键盘 · TouchKeys](https://github.com/InYvn/TouchKeys/releases/tag/v0.1.3) | [DMG 0.1.3](https://github.com/InYvn/TouchKeys/releases/download/v0.1.3/TouchKeys-0.1.3.dmg) | 屏幕键盘默认手动显示。点菜单栏的键盘图标或 Dock 图标收放。只为 TouchKeys 开启所需的控制权限。跟随输入框默认关闭。 |
| [浮动工具栏 · TouchBar](https://github.com/InYvn/TouchBar/releases/tag/v0.1.6) | [DMG 0.1.6](https://github.com/InYvn/TouchBar/releases/download/v0.1.6/TouchBar-0.1.6.dmg) | 常驻菜单栏。展开菜单选择「辅助功能授权…」后可跟随前台窗口。只用音量按钮时可不授权。 |
| [手写画布 · TouchCanvas](https://github.com/InYvn/TouchCanvas/releases/tag/v0.1.2) | [DMG 0.1.2](https://github.com/InYvn/TouchCanvas/releases/download/v0.1.2/TouchCanvas-0.1.2.dmg) | 默认可用鼠标或触控板书写。在左上角切换数位笔，系统需先能识别笔输入。独立笔记与宿主插件笔记分别保存。 |
| [屏幕批注 · TouchInk](https://github.com/InYvn/TouchInk/releases/tag/v0.4.0) | [DMG 0.4.0](https://github.com/InYvn/TouchInk/releases/download/v0.4.0/TouchInk-0.4.0.dmg) | 选择一块屏幕后点「覆盖所选屏幕」。点「穿透」可操作下方窗口。退出前请保存笔迹。 |
| [窗口投送 · TouchPort](https://github.com/InYvn/TouchPort/releases/tag/v0.3.2) | [DMG 0.3.2](https://github.com/InYvn/TouchPort/releases/download/v0.3.2/TouchPort-0.3.2.dmg) | 选择默认投送屏和要移动的应用，再点布局。单屏可排列窗口，跨屏投送及实际应用双屏工作区需要两块扩展屏。 |
| [双屏演示 · TouchStage](https://github.com/InYvn/TouchStage/releases/tag/v0.9.0) | [DMG 0.9.0](https://github.com/InYvn/TouchStage/releases/download/v0.9.0/TouchStage-0.9.0.dmg) | 单屏可排练。双屏时先选讲者屏，再点「开始放映」并确认观众屏。个人笔记留在讲者屏，触控板双指控页只响应讲稿区域。 |
| [单窗镜像 · TouchView](https://github.com/InYvn/TouchView/releases/tag/v0.3.1) | [DMG 0.3.1](https://github.com/InYvn/TouchView/releases/download/v0.3.1/TouchView-0.3.1.dmg) | 单屏可练习。实时镜像需要 macOS 15.2 或更高版本及两块扩展屏。先选输出屏，再通过系统选择器共享一个窗口。 |
| [透写台 · TouchTrace](https://github.com/InYvn/TouchTrace/releases/tag/v0.3.1) | [DMG 0.3.1](https://github.com/InYvn/TouchTrace/releases/download/v0.3.1/TouchTrace-0.3.1.dmg) | 单屏可预览。双屏时选底图屏，在另一屏调整，点「显示底图」后叠加。独立版不改变笔的落点。 |
| [双屏校对 · TouchProof](https://github.com/InYvn/TouchProof/releases/tag/v0.3.1) | [DMG 0.3.1](https://github.com/InYvn/TouchProof/releases/download/v0.3.1/TouchProof-0.3.1.dmg) | 单屏可校对。双屏时先选显示 B 改稿的屏幕，另一屏显示 A 原稿，确认后才开始双屏对照。 |
| [双屏量尺 · TouchMeasure](https://github.com/InYvn/TouchMeasure/releases/tag/v0.3.1) | [DMG 0.3.1](https://github.com/InYvn/TouchMeasure/releases/download/v0.3.1/TouchMeasure-0.3.1.dmg) | 单屏可练习。双屏时选测量屏，在另一屏看记录。开始测量后再标点，画面缩放后请重新定标。 |

## 选屏和输入

双屏功能需要两块处于扩展模式的屏幕。窗口投送和双屏工具目前最多支持两块屏幕。选屏时可看到名称、尺寸、主屏标记和坐标，识别到小米平板时优先推荐。确认后才使用所选屏幕。屏幕休眠、拔线或重排后，按 ⌘2 或右键点 Dock 图标重新选择。没有确认时不会自动改投其他屏幕。独立版不修改系统排列或主屏。

独立 App 使用 macOS 已能识别的鼠标、触控板、键盘和数位笔。它们不包含小米平板触控桥接、专业笔驱动、悬浮键盘映射或数位板模式。需要这些能力时可以继续使用 Mipad DP Touch 和配套模块。建议同一种功能只运行一份，尤其是屏幕键盘。

## 访问权限与数据

- **TouchKeys** 仅在同意后请求发送按键。自动跟随输入框是单独选择。**TouchPort** 和 **TouchBar** 控制其他应用需要辅助功能。独立授权与宿主分开，升级后可能需要重新确认。可在[系统设置里管理应用的辅助功能权限](https://support.apple.com/zh-cn/guide/mac-help/mh43185/mac)。
- **TouchView** 通过 [macOS 系统选择器](https://developer.apple.com/documentation/screencapturekit/sccontentsharingpicker) 获取所选单个窗口。拒绝时仍能练习。不会申请全屏录制，不采集麦克风或系统音频。停止镜像时会清除定格画面和临时标记。
- 其余应用不需要控制其他应用。批注、量尺和透写台只绘制自己的图层，不截取桌面。TouchInk 和 TouchStage 的取字功能只在本机识别框选笔迹。无需授予任一独立应用输入监控或完全磁盘访问。
- **TouchCanvas** 笔记自动保存到 `~/Library/Application Support/TouchCanvas/library.json`，**TouchPort** 工作区保存在 `~/Library/Application Support/TouchPort/`。独立版不会读取或合并原插件的数据。卸载前请按需备份。

**0.1.3 隐私修复**　独立版和插件版都已停止记录虚拟键名。旧版可能在本机的 `~/Library/Logs/TouchKeys.log` 或宿主的 `~/Library/Logs/MipadDPTouch.log` 中留下点击的键名。更新不会清理历史记录。请勿分享这些原始日志。若曾用旧版输入敏感信息，请按实际风险处置相关记录和凭据。

## 首次打开和更新

此构建采用本地临时签名，未经 Apple 公证。请先核对下载来源和发布页的 SHA-256。若仅因开发者未经验证被拦截，确认文件可信后可参考 [Apple 的打开说明](https://support.apple.com/zh-cn/102445)。若提示损坏、包含恶意软件或校验不一致，请停止安装。

独立版的更新可从各自的 GitHub Release 下载并覆盖安装。宿主用户仍可在「扩展」中一键安装或更新插件，保留的 ZIP 由宿主校验，无须手动导入。AI 许愿工坊继续以宿主插件形式提供。

[查看独立构建方法](../standalone/README.md) · [回到插件指南](dp-in-plugins.md)
