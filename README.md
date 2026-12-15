<div align="center">
  <h1>
    <img src="docs/logo.png?v=2.4.1" width="170" alt="Mipad DP Touch Enhanced"/>
    <br/>
    Mipad DP Touch <img alt="Enhanced" src="https://img.shields.io/badge/-Enhanced-ff6900?style=flat-square">
  </h1>
  <p>小米平板 9 Pro Max，变身 Mac 原生触控屏。</p>
  <p>通过 USB-C DP-in 连接，接入 macOS 27.3 系统原生触控。轻点、拖拽、滚动、右键与多指手势，直接在屏幕上完成。搭配小米焦点触控笔 Pro，笔尖上的点击、滚动与拖拽也一并就位。</p>
  <p><a href="https://inyvn.github.io/mipad-dp-touch/">官网与操作教程</a> · <a href="https://github.com/InYvn/mipad-dp-touch/releases">下载安装包</a> · <a href="CHANGELOG.md">更新日志</a> · <a href="https://qm.qq.com/q/oGB1vlEU0K">QQ 交流群</a></p>

![平台](https://img.shields.io/badge/platform-macOS%2027-blue)
![版本](https://img.shields.io/badge/version-2.4.1-ff6900)
[![许可](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![QQ 群](https://img.shields.io/badge/QQ%E7%BE%A4-1136539169-12B7F5?logo=tencentqq&logoColor=white)](https://qm.qq.com/q/oGB1vlEU0K)

</div>

## 准备

> 当前源码包含 [2.4.1 发布后的修复](CHANGELOG.md#未发布)。使用已发布的 2.4.1 时，卸载 TouchCanvas 前请先备份 `~/Library/Application Support/MipadDPTouch/plugins/touchcanvas/data/`。源码版卸载插件会保留数据目录。

- 小米平板 9 Pro Max、小米焦点触控笔 Pro，以及支持视频传输的 USB-C 全功能线。
- Mac 运行 macOS 27；使用系统原生触控时运行 macOS 27.3 或以上。
- 平板进入 DP-in，通过 USB-C 连接 Mac。
- 手指触控使用平板侧模块 `mipad-dp-touch-module-v2.4.1.zip`，拆分笔与触控接口，保留双指缩放修正；安装需要平板 root 权限和匹配的硬件及固件。
- 悬浮键盘默认用 Fn + F1–F12 发送标准功能键。源码版增加了 F1–F6 的[图标功能和 Fn 备用开关](#悬浮键盘)。

## 按你的配置看功能

以下按 Mac 运行 **macOS 27**、App 使用默认「自动 · 推荐」列出；✅ 表示该配置可用，— 表示不提供该项功能。

| 用户配置 | DP-in 显示画面 | 笔操作 | 悬浮键盘 | 手指点击与拖拽 | 系统原生多点手势 | 自动触控位置修正 | App 显示器设置 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 无 App、无模块 | ✅ | 仅移动光标，无法点击 | — | — | — | — | — |
| 仅 App、无模块 | ✅ | 点击 · 滚动 · 拖拽 · 右键；专业笔模式（压感 · 倾斜） | — | — | — | — | ✅ |
| App + 模块，macOS 27.2 及以下 | ✅ | 点击 · 滚动 · 拖拽 · 右键；专业笔模式（压感 · 倾斜） | 触控板手势；F7–F12 媒体 / Fn+Fx 功能键 | ✅ 模拟鼠标 | — | — | ✅ |
| App + 模块，macOS 27.3 及以上 | ✅ | 点击 · 滚动 · 拖拽 · 右键；专业笔模式（压感 · 倾斜） | 触控板手势；F7–F12 媒体 / Fn+Fx 功能键 | ✅ 系统原生 | ✅ | ✅ | ✅ |

- **DP-in 显示画面**由平板硬件与系统提供，不依赖 App 或模块；App 的显示器设置提供分辨率、HiDPI 与刷新率档位选择，无需模块。
- **笔手势映射**通过 App 桥接笔的轻点、滚动、拖拽与右键，原厂笔接口无需模块即可使用。
- **兼容模拟**还提供手指双指滚动；**系统原生**模式下，手指输入与多点手势交给 macOS 处理。
- **自动触控位置修正**仅在设备通过验证后应用。正常退出会尝试恢复原始尺寸。若 App 重启后沿用了已有校正，请在出现「待确认恢复」时重新连接平板，并核对「显示器」页的状态。

### 悬浮键盘

官方悬浮键盘通过模块接入 Mac。**单按 F1–F6 无需 Fn**，请使用配套源码版 Mac App 和 `2.4.2-test4` 模块。已发布的 2.4.1 不包含这项更新。请按[模块升级说明](tablet/README.md#安装与启用)拔线安装，如有待更新请按提示热重启。文件生效后会自动启用，首次默认双接口，升级保留上次选择。

| 操作 | 行为 |
| --- | --- |
| 双指 | 滚动、轻点右键、左右滑翻页、捏合缩放 |
| 三指 | 上 / 下（调度中心 / App Exposé）、左 / 右（切换桌面）、轻点查询、长按拖移 |
| 右边缘双指左滑 | 通知中心（需 App 运行） |
| 单按 F1 / F2 | 降低 / 提高亮度，优先控制 Mac 内建屏 |
| 单按 F3 / F4 | 切换默认麦克风静音 / 打开 Mac 截屏工具 |
| 单按 F5 / F6 | 打开 Siri / 切换勿扰模式 |
| 普通 F7–F12 | 上一首、播放暂停、下一首、静音、音量 − / + |
| Fn + F1–F12 | 默认发送标准 F1–F12 |

- 在「设置 → 悬浮键盘 → 滚动」开启平滑滚动。源码版只处理能识别为已连接平板的滚轮和保留功能键，无法确认来源时保留系统原有行为。
- 双指捏合时如果整个桌面也跟着放大，可在「系统设置 → 无障碍 → 缩放」关闭「配合修饰键使用滚动手势缩放」。源码版检测到该选项开启时，会在「双指捏合」旁显示「打开系统缩放设置…」按钮。关闭后提示自动消失，App 不会代你修改设置。
- **单按图标键没反应**时，先确认模块页显示「当前版本的双接口模块已加载」，并检查 App 是否在运行且已获辅助功能与输入监控权限。使用旧模块或其他键盘固件时，可在「设置 → 悬浮键盘 → 查看功能键」开启「用 Fn + F1–F6 触发图标功能」。此开关只影响备用组合，关闭即可恢复标准 Fn + F1–F6。带其他修饰键的标准功能键和 Fn + F7–F12 保持原样。
- **Mac 内建屏不可调时**，App 只对唯一识别且未镜像的小米平板进行软件调光。画面亮度范围为 25%–100%，每次调节 5 个百分点。按 F2 调回 100%、暂停桥接、断开平板或退出 App 即可恢复。此功能不修改平板背光和自动亮度设置，无需 ADB。
- F3 需要默认输入设备支持系统静音。F5 需要启用 Siri。F6 通过控制中心识别并切换「勿扰模式」，会短暂打开专注模式面板。如果其他专注模式已开启，App 会保留当前设置。「设置 → 悬浮键盘 → 查看功能键 → 检查勿扰」可检查 App 能否读到开关，不会切换模式。
- 需要模块 2.4.1 及以上；安装或更新模块后按提示热重启，并拔插一次 DP。

## 快速开始

### 1. 安装 Mac App

从 [Releases](https://github.com/InYvn/mipad-dp-touch/releases) 选择 **2.4.1** 的 DMG，打开后将 **Mipad DP Touch.app** 拖入「应用程序」，然后打开 App。

首次打开被系统拦下时（ad-hoc 签名），在「系统设置 → 隐私与安全性 → 安全性」中点「仍要打开」并确认。

按 App 的分步引导完成**辅助功能**与**输入监控**授权，两项完成后点「重新启动应用」。

### 2. 准备平板触控模块

下载 [`mipad-dp-touch-module-v2.4.1.zip`](https://github.com/InYvn/mipad-dp-touch/releases/download/v2.4.1/mipad-dp-touch-module-v2.4.1.zip)，保存到平板，在 平板的模块管理器 → 模块 → 从存储安装中选择 ZIP → 确认启用 → 使用热重启模块完成热重启 → 重新连接 USB-C 或进入 DP-in。模块拆分笔与触控接口，保留双指缩放修正。

安装前提：KernelSU 管理器、root、Enforcing、arm64、Android 15（API 35）或以上，以及匹配的小米平板 9 Pro Max（yingtian / M367FC / O3 / xring_o3_asic）硬件与 HAL/init 固件契约。

已安装 v1.0，请先在管理器卸载旧模块并热重启，再安装 2.4.1。若安装器仍提示旧模块或不同运行时状态，请停止安装；该状态不能直接覆盖。同 ID 且运行时字节一致的 2.4.1 可覆盖重装。

### 3. 完成 macOS 原生触控设置

在 macOS 27.3 及以上，打开：

**系统设置 → 无障碍 → 触控 → 触控调节 → 设置**

完成系统引导，并保持**触控调节开启**。安装、打开 App 与完成这项系统设置的顺序不限。

App 的「手指触控」保持「自动 · 推荐」即可。连接后，在「设备」查看当前运行方式，在「显示器」查看自动位置修正状态。

## 触控与笔操作

### 手指原生触控

macOS 27.3 原生模式下，手指输入由系统处理。笔的动作、滚动方向和速度都在「设置 → 触控笔」里单独调整，不影响手指。

「设置 → 手指触控」提供「自动 · 推荐」「原生触控」「兼容模拟」三种选择。默认按系统版本与触摸接口自动选择：macOS 27.3 及以上优先使用系统原生触控，较早系统使用模拟鼠标的兼容模式；笔接口可独立使用。

### 触控笔手势

| 手势 | 默认动作 |
| --- | --- |
| 轻点 | 鼠标左键单击 |
| 快速滑动 | 滚动翻页 |
| 停住再滑 | 拖拽窗口、图标或滑块 |
| 停住不动后抬手 | 右键菜单 |

在「设置 → 触控笔」中点当前动作，通过分组菜单更换绑定。快速滑动可改为「拖拽 · 选中文字」；多屏使用时，可将手势绑定为「切换屏幕」，依次切换笔的光标基准屏。点「恢复默认」恢复默认绑定。

触控笔页顶部选择「导航交互」或「专业笔模式」。选专业笔但接口尚未接管时，引擎会回退到导航手势，页面会明确写「专业笔未接管，已回退至导航交互」，此时下方手势仍可修改；真正接管后手势区变灰停用。

滚动方向使用分段控件切换，速度通过滑条选择并显示具体倍率，也可恢复默认速度。高级选项可调整「停住再滑」与「停住不动」的判定时长。

## 设备工作台与设置

点击菜单栏图标 →「打开主界面…」，或按 **⌘,**。窗口顶部是「设备 / 扩展 / 设置」三个入口；进入设置后，左侧是七个分类。

![设备工作台](docs/assets/settings-overview.png?v=2.4.1)

**设备**：Mac 与平板的连接示意图，主机按本机家族绘制（MacBook / iMac 自带屏；Mac mini / Mac Studio / Mac Pro 只画机身，平板可作为唯一显示器）；下面是显示器、手指触控、触控笔三项独立状态，点任一项直接跳到对应设置。
**扩展**：已安装、可探索的插件与第三方工具，支持「全部 / 已安装 / 第三方工具」筛选；插件可打开、更新、卸载，未安装的从发行页获取。
**设置**：通用、外观、显示器、手指触控、触控笔、悬浮键盘、权限、诊断。

<details>
<summary>查看扩展、通用、外观、显示器、手指触控、触控笔、悬浮键盘、权限、诊断的界面</summary>

### 扩展

![扩展](docs/assets/settings-plugins.png?v=2.4.1)

### 通用

![通用](docs/assets/settings-general.png?v=2.4.1)

### 外观

![外观](docs/assets/settings-appearance.png?v=2.4.1)

### 显示器

![显示器](docs/assets/settings-display.png?v=2.4.1)

### 手指触控

![手指触控](docs/assets/settings-touch.png?v=2.4.1)

### 触控笔

![触控笔](docs/assets/settings-gestures.png?v=2.4.1)

### 权限

![权限](docs/assets/settings-permissions.png?v=2.4.1)

### 诊断

![诊断](docs/assets/settings-runtime.png?v=2.4.1)

</details>

| 分类 | 内容 |
| --- | --- |
| 设备 | 连接关系、显示器 / 手指触控 / 触控笔状态，直达对应设置 |
| 扩展 | 已安装与可探索的插件、第三方工具，安装 / 更新 / 卸载 |
| 通用 | 开机启动、自动启用桥接、保持唤醒、断开锁屏、自动检查更新 |
| 外观 | 跟随系统 / 浅色 / 深色 |
| 显示器 | 分辨率与刷新率、笔的光标基准屏、屏幕排列预览、位置修正 |
| 手指触控 | 自动 / 原生 / 兼容模拟、接收触摸接口、系统触控设置 |
| 触控笔 | 导航交互 / 专业笔模式、四类手势的动作绑定、滚动方向与速度 |
| 权限 | 辅助功能、输入监控、授权后重启 |
| 诊断 | 详细日志、触控可视化、高级选项、启动引导 |

「显示器」中，点击屏幕排列图上的在线屏幕即可选择笔的光标基准屏，也可选「自动」或用右侧菜单选择。分辨率点「更改…」，在面板中选择档位后点「应用」。

菜单栏提供桥接开关、显示缩放、光标基准屏、设置、日志和更新入口。菜单与窗口共用配置，设置保存在 `~/Library/Application Support/MipadDPTouch/config.json`。

## 更新与卸载

菜单栏「检查更新…」和高级选项中的「立即检查更新」可检查新版本。有更新时点「下载并安装」，App 会下载、校验 SHA256、替换并重新打开。「高级选项 → 自动检查更新」控制自动检查。

卸载 Mac App 时，退出 App，再从「应用程序」删除。平板模块通过平板的模块管理器卸载，详见[平板侧说明](tablet/README.md#卸载)。

## 可选插件：屏幕键盘（TouchKeys）

屏幕键盘**不随 App 打包**。菜单 →「插件 → 屏幕键盘（TouchKeys）…」：

1. 首次点开时先查公开仓库（`InYvn/TouchKeys`）的最新插件发版，弹窗写明来源、版本、大小；
2. 你点「下载并安装」后，App 才现场下载 `touchkeys-plugin-*.zip`，按发版正文里的 SHA256 校验，解压到 `~/Library/Application Support/MipadDPTouch/plugins/touchkeys/<version>/`；
3. 插件在 dptouch 进程内运行，**共用** App 的「设备控制和数据访问」权限，不会多出 Dock/菜单栏图标；
4. 「跟随输入框自动呼出」可在插件子菜单里开关；卸载走「插件 → 卸载屏幕键盘插件…」。

校验与兼容：发版正文没有该资产的 SHA256 就拒绝安装；`plugin.json` 里的 `id` / `api` / `min_host` 不匹配也拒绝。插件加载失败时菜单会给出错误，不会静默。

## 可选工具：DP-in 窗口显示（DpinWindow）

[DpinWindow](https://github.com/582856/DpinWindow) 是平板侧的 Android 应用：在平板上以小窗/全屏预览 DP-in 画面，同时保留平板的其他操作。原作者 **枫彡（[@582856](https://github.com/582856)）**，Apache-2.0。

![DpinWindow 运行截图](docs/dpinwindow.jpg)

1. 从 [Releases](https://github.com/582856/DpinWindow/releases) 下载 APK，传到平板安装；
2. 在 LSPosed / Vector 中启用模块，作用域勾选 `com.milink.service`；
3. 打开应用后连接 DP-in，点「开始预览」；双击画面可进入官方「屏幕扩展 pro」。

「扩展」页只提供项目主页入口，不镜像、不打包、不静默安装。

## 从源码构建

```bash
git clone https://github.com/InYvn/mipad-dp-touch.git
cd mipad-dp-touch
./build_app.sh      # 需要 uv，脚本准备 Python 环境并生成 dist-pyi/Mipad DP Touch.app
./make_dmg.sh       # 生成 DMG 安装包
```

## 文档

- [INSTALL.md](INSTALL.md)：安装、权限授权与卸载说明。
- [平板侧说明](tablet/README.md)：模块安装、热重启与卸载说明。
- [CHANGELOG.md](CHANGELOG.md)：版本更新记录。
- [官网](https://inyvn.github.io/mipad-dp-touch/)：操作教程。

## 交流

问题反馈、使用交流欢迎加 QQ 群：**1136539169**

<a href="https://qm.qq.com/q/oGB1vlEU0K"><img src="docs/qq-group.png" width="200" alt="QQ 群 1136539169"></a>

[点击加入 QQ 群](https://qm.qq.com/q/oGB1vlEU0K)

## 许可

本项目使用 **MIT License**，见 [LICENSE](LICENSE)。
