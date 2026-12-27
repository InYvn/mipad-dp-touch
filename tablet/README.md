# 平板侧触控、悬浮键盘和 USB 麦克风

平板模块将笔和手指触控拆分为两个接口，支持触控板手势和悬浮键盘功能键。只使用触控笔时无需安装平板模块。

## 安装与启用

适用于小米平板 9 Pro Max（yingtian / M367FC / O3 / xring_o3_asic），需要 KernelSU、root、Enforcing、arm64 和 Android 15（API 35）或以上。模块在启用时核对硬件和 DP-in HAL/init 兼容性，不匹配时会拒绝启用。

1. 将配套的 `mipad-dp-touch-module-v2.6.1.zip` 原样保存到平板，用 [2.6.1 发布页](https://github.com/InYvn/mipad-dp-touch/releases/tag/v2.6.1)提供的 SHA-256 核对文件。仍在用 v1.0 的用户请先按[主项目安装说明](../README.md#快速开始)卸载旧模块。
2. 在 KernelSU 的「模块 → 从存储安装」选择该 ZIP。**安装生效后模块自动启用，无需打开模块页或点启用。** 首次默认普通双接口，升级保留上次选的触控模式。若已接线，模块等到拔线后才切换，不会打断当前连接。
3. 仅当管理器仍显示「待更新」时，拔线后按设备原有方式热重启。不要整机重启。准备好后用全功能 USB-C 线接回 Mac，进入 DP-in 即可。

[KernelSU 热安装](https://kernelsu.org/zh_CN/guide/module.html#hot-install)生效后会运行 `service.sh`。只暂存更新的设备（如此前实测的 KernelSU 3.3.1）在热重启后执行同一流程。模块不会自行重启设备。仅通过兼容模式验证的旧固件继续使用兼容模式。

**可选检查**。模块页会自动显示进度。「已准备」表示可以接回 Mac，「已加载」表示正在运行的服务已加载对应模式。也可在 Mac App 的「手指触控」页确认接口。若自动启用失败，请保留提示。遇到「回退未确认」时请保持拔线，暂停重试和重启。

## 可选的 USB 麦克风

小米平板 9 Pro Max 使用 OS4.0.100.1.XBMCNXM 时，**普通双接口和笔优先默认提供 USB 麦克风**。首次安装和从 2.5.0 升级都不用手动切换。兼容模式和未验证的固件不会添加 USB 输入。

1. 连接 Mac，进入 DP-in。macOS 使用自带的 USB 音频驱动，可能会将平板设为默认输入。只接线不会启动采音。
2. 将 Mac App 和平板模块一起更新到 2.6.1。在 Mac 打开 Mipad DP Touch 的[设置 → 声音](../audio/mic/README.md)，开启一次「应用调用时自动开麦」。在通话或录音应用中选择平板输入。开麦期间平板暂停 DP 播放，可用 Mac 扬声器或耳机。
3. 要停止使用，关闭 Mac 自动开麦即可。要移除输入设备或降级到 2.6.0 或更早版本，请先关闭自动开麦，拔线，在模块页展开「USB 麦克风接口（可选）」并点「关闭接口」，确认「已准备」。此选择会保留，切换触控模式不影响它。再次需要时，拔线后点「恢复接口」。兼容模式无需额外关闭接口。

## 写字时避免手掌误触

「笔优先」默认关闭。需要时拔线，在 KernelSU 模块页展开「切换触控模式（可选）」，点「笔优先」。显示「已准备」后接回。此模式对所有应用生效。先让笔靠近屏幕，再放下手掌。已开始的手指手势可以继续，后续新触点会被过滤。想重新缩放时，移开笔，抬起全部触点，稍等再用双指。要恢复默认行为或降级到不支持笔优先的版本，先拔线并选「普通双接口」。

笔优先使用单独的双接口库。只有确认笔报告已成功发送才会启动保护。正常离笔后保留 150 毫秒的缓冲。若漏收离笔报告，最后一次有效笔报告 1.5 秒后不再阻止下一组触控。被拦下的接触需要全部抬起，以免手掌在画面上突然变成点击。触控报告发送失败时，模块保留上一次成功发送的触点和位置，收到下一帧后再处理松手。

固件未提供可靠的触点面积，手掌先于笔落下仍可能被识别为触控。当前只做过离线回放，实机悬停范围、长时间停笔和恢复时机仍需[真机验证](../docs/dp-in-preview.md)。

## 悬浮键盘功能键

要**单按 F1–F6** 使用图标功能，请把 Mac App 和平板模块都更新到 2.5.0 或更高版本。普通双接口与笔优先均支持单按。如果之前主动选过兼容模式，升级会沿用该模式。需要单按功能时，先拔线，在「切换触控模式（可选）」中选「普通双接口」。

如果仍提示旧版，请检查是否还有待更新项。若提示「准备或挂载归属检查失败」，请保留提示，先核对版本与挂载状态。

小米平板 9 Pro Max 的官方悬浮键盘（IIC 固件 0024）在 DP-in 下实测有两条按键通道。

| 单按 | 平板输入设备 | Linux 键码 | Mac 功能 |
| --- | --- | --- | --- |
| F1 / F2 | Xiaomi Consumer | BRIGHTNESSDOWN / BRIGHTNESSUP（224 / 225） | 降低 / 提高亮度 |
| F3 | Xiaomi Keyboard | F20（190） | 切换麦克风静音 |
| F4 | Xiaomi Keyboard | SYSRQ（99） | 打开截屏工具 |
| F5 | Xiaomi Keyboard | F24（194） | 打开 Siri |
| F6 | Xiaomi Keyboard | F23（193） | 切换勿扰模式 |

模块只对核实过的 IIC 键盘（总线 0006，设备 15D9:00A3）启用这组扩展键映射。DP-in 服务独占键盘时，模块从服务已读取的输入中识别这四个特殊键，并保留原始输入。两个通道都收到同一按键时只转发一次。使用条件见[悬浮键盘说明](../README.md#悬浮键盘)。

模块复用原有键盘 HID 报告。图标键使用 Ctrl + Shift + Option + Command 加数字小键盘 1–6，与标准 F 键和原来的媒体快捷键分开。Mac 端按来源和按下、松开配对处理。模块不根据未知扫描码猜测操作，不修改 Android 的亮度，也不改变触控板、笔和手指的识别逻辑。

单按图标键无需开启 Fn 备用开关。若其他固件上单按没有反应，且 Fn + F1–F12 能发送标准功能键，可在新版 App「设置 → 悬浮键盘 → 查看功能键」开启备用方式。关闭备用开关即可恢复标准 Fn + F1–F6。

## 回退与卸载

需要回退时，拔线后在模块页面展开「切换触控模式（可选）」，点「兼容模式」，等提示再插线。该操作保留旧 v4 手指路径。若显示「回退未确认」，请保持拔线，保留提示信息，暂停重复操作或重启。

要完全卸载，先拔掉 DP-in 线，再用 KernelSU 卸载模块。清理期间保持断开。若仍提示旧状态或输入未恢复，请先保留管理器提示，暂停安装。

## 从源码构建当前模块

在 Mac 上准备 Python 3、Android NDK r27c、JDK 17 或更高版本、D8（放进 PATH 或设置 `R8_JAR`）和 [v2.2.5 原版模块 ZIP](https://github.com/InYvn/mipad-dp-touch/releases/download/v2.2.5/mipad-dp-touch-module-v2.2.5.zip)。构建脚本从旧包提取兼容模式所需的库，并核对原包、库和补丁工具的 SHA-256。在仓库根目录运行以下命令。

```sh
export ANDROID_NDK_HOME="$HOME/android-ndk-r27c"
./tablet/build_module.sh "$HOME/Downloads/mipad-dp-touch-module-v2.2.5.zip"
python3 tablet/test_pen_split_package.py tablet/dist/mipad-dp-touch-module-v2.6.1.zip
```

默认输出到 `tablet/dist/`，也可通过第二个参数指定目录。版本号来自 `module_svid/module.prop`，支持 `X.Y.Z` 和 `X.Y.Z-testN`。本地构建可能包含尚未发布的修改，文件名相同不代表与 GitHub 附件的字节一致。

`module/` 和 `package_module.py` 只用于复现归档的 2.2.1 包。日常构建使用 `build_module.sh`、`module_svid/` 和 `native/`。

## 离线测试

```sh
python3 tablet/test_pen_split_activation.py
python3 tablet/test_pen_split_auto.py
node tablet/test_pen_split_webui.js
cc -Wall -Wextra -Werror tablet/native/test-function-keys.c -o /tmp/test-function-keys
/tmp/test-function-keys
cc -Wall -Wextra -Werror tablet/native/test-trackpad-reader.c -o /tmp/test-trackpad-reader
/tmp/test-trackpad-reader
cc -Wall -Wextra -Werror tablet/native/test-pen-split.c -o /tmp/test-pen-split
/tmp/test-pen-split
cc -Wall -Wextra -Werror tablet/native/test-usb-mic-gadget.c -o /tmp/test-usb-mic-gadget
/tmp/test-usb-mic-gadget
cc -std=c11 -Wall -Wextra -Werror tablet/native/test-pen-guard.c -o /tmp/test-pen-guard
/tmp/test-pen-guard
```

键盘测试覆盖 F1–F12 的组合键、图标键、长按与释放，并用管道模拟启动时设备缺失和反复重新连接。真机验收时，请分别检查进入 DP-in 后再接键盘、拔插后 Fn 功能键和媒体键恢复、按住修饰键时断开后不残留按键，以及三指拖移中断后鼠标释放。
