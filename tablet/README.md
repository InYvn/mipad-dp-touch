# 平板侧触控与悬浮键盘

平板模块将笔和手指触控拆分为两个接口，支持触控板手势和悬浮键盘功能键。只使用触控笔时无需安装平板模块。

## 安装与启用

适用于小米平板 9 Pro Max（yingtian / M367FC / O3 / xring_o3_asic），需要 KernelSU、root、Enforcing、arm64 和 Android 15（API 35）或以上。模块在启用时核对硬件和 DP-in HAL/init 兼容性，不匹配时会拒绝启用。

1. 从 [GitHub 最新正式版](https://github.com/InYvn/mipad-dp-touch/releases/latest)下载与 Mac App 同版的 `mipad-dp-touch-module-v*.zip`，保存到平板。已使用 v1.0 的用户请先按[主项目安装说明](../README.md#快速开始)处理旧版。
2. 拔掉平板 USB-C 线，在 KernelSU 的「模块 → 从存储安装」中选择 ZIP。如果仍显示待更新，按设备原有方式热重启。不要整机重启。
3. **源码版 2.4.2-test4 起自动启用。** 首次安装默认使用普通双接口，升级保留上次选择。已接线时会等待拔线。模块页会自动刷新进度，显示「已准备」后可接回 Mac，无需点「启用双接口」。
4. 进入 DP-in 后可在模块页点「检查状态」。显示「当前版本的双接口模块已加载」表示正在运行的服务已切换到新版。在 Mac App 的「手指触控」页确认接口，分别测试触控笔、手指和悬浮键盘。

[KernelSU 的热安装](https://kernelsu.org/zh_CN/guide/module.html#hot-install)支持在新文件生效后执行脚本。此模块在支持热安装的管理器中请求立即运行 `service.sh`。采用待更新方式的设备（包括实测的 KernelSU 3.3.1）会在热重启后执行相同的启动流程。模块不会自行重启设备。

手动按钮用于切换模式或重试。若此前选择过兼容模式，想用单按 F1–F6，请在拔线后手动切回双接口。若自动启用失败，请保留模块页的提示。遇到「回退未确认」时请保持拔线，暂停重试和重启。

## 写字时避免手掌误触（test5，默认关闭）

拔线后在 KernelSU 模块页选择「启用笔优先」，显示「已准备」再接回。此模式对所有应用生效。笔先靠近屏幕，再放下手掌。已经开始的手指手势能继续，新触点会被过滤。想重新缩放时，移开笔，抬起全部触点，稍等再用双指。要恢复普通触控，拔线后选择「启用双接口」。回到 test4 或更早版本之前也请先切回普通双接口。

笔优先使用单独的双接口库。只有确认笔报告已成功发送才会启动保护。正常离笔后保留 150 毫秒的缓冲。若漏收离笔报告，最后一次有效笔报告 1.5 秒后不再阻止下一组触控。被拦下的接触需要全部抬起，以免手掌在画面上突然变成点击。触控报告发送失败时，模块保留上一次成功发送的触点和位置，收到下一帧后再处理松手。

固件未提供可靠的触点面积，手掌先于笔落下仍可能被识别为触控。当前只做过离线回放，实机悬停范围、长时间停笔和恢复时机仍需[真机验证](../docs/dp-in-preview.md)。

## 悬浮键盘功能键（未发布）

**单按 F1–F6** 可继续使用 `mipad-dp-touch-module-v2.4.2-test4.zip` 和配套源码版 Mac App。test5 保留同一普通双接口库，只有试用笔优先才需要更新。热安装和热重启都可能保留先前运行的库，自动启用会先核对挂载归属，再等 USB-C 断开后切换。切换完成前请保持拔线。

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

需要回退时，拔线后在模块页面点「恢复兼容模式」，等提示再插线。该操作保留旧 v4 手指路径。若显示「回退未确认」，请保持拔线，保留提示信息，暂停重复操作或重启。

要完全卸载，先拔掉 DP-in 线，再用 KernelSU 卸载模块。清理期间保持断开。若仍提示旧状态或输入未恢复，请先保留管理器提示，暂停安装。

## 从源码构建当前模块

在 Mac 上准备 Python 3、Android NDK r27c 和 [v2.2.5 原版模块 ZIP](https://github.com/InYvn/mipad-dp-touch/releases/download/v2.2.5/mipad-dp-touch-module-v2.2.5.zip)。构建脚本从旧包提取兼容模式所需的库，并核对原包、库和补丁工具的 SHA-256。在仓库根目录运行以下命令。

```sh
export ANDROID_NDK_HOME="$HOME/android-ndk-r27c"
./tablet/build_module.sh "$HOME/Downloads/mipad-dp-touch-module-v2.2.5.zip"
python3 tablet/test_pen_split_package.py tablet/dist/mipad-dp-touch-module-v2.4.2-test5.zip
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
cc -std=c11 -Wall -Wextra -Werror tablet/native/test-pen-guard.c -o /tmp/test-pen-guard
/tmp/test-pen-guard
```

键盘测试覆盖 F1–F12 的组合键、图标键、长按与释放，并用管道模拟启动时设备缺失和反复重新连接。真机验收时，请分别检查进入 DP-in 后再接键盘、拔插后 Fn 功能键和媒体键恢复、按住修饰键时断开后不残留按键，以及三指拖移中断后鼠标释放。
