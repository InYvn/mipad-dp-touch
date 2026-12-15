# 平板侧触控与悬浮键盘

平板模块将笔和手指触控拆分为两个接口，支持触控板手势和悬浮键盘功能键。只使用触控笔时无需安装平板模块。

## 安装与启用

适用于小米平板 9 Pro Max（yingtian / M367FC / O3 / xring_o3_asic），需要 KernelSU、root、Enforcing、arm64 和 Android 15（API 35）或以上。模块在启用时核对硬件和 DP-in HAL/init 兼容性，不匹配时会拒绝启用。

1. 从 [GitHub 最新正式版](https://github.com/InYvn/mipad-dp-touch/releases/latest)下载与 Mac App 同版的 `mipad-dp-touch-module-v*.zip`，保存到平板。已使用 v1.0 的用户请先按[主项目安装说明](../README.md#快速开始)处理旧版。
2. 在 KernelSU 的「模块 → 从存储安装」中选择 ZIP。安装只更新模块文件。如果仍显示待更新，使用设备已有的热重启方式切换文件，不要整机重启。
3. 拔掉平板 USB-C 线，打开 KernelSU 的 Mipad DP Touch 模块页面，选择「启用双接口」。模块卡片的「操作」也会执行启用。
4. 等页面提示「已准备，请接回 Mac」后再接线并进入 DP-in。在 Mac App 的「设备」页确认运行方式，在「手指触控」页检查接口。分别测试笔、触控和悬浮键盘。「已加载」仅表示 DP-in 服务加载了模块。

## 悬浮键盘功能键（未发布）

**单按 F1–F6** 请使用 `mipad-dp-touch-module-v2.4.2-test3.zip` 和配套源码版 Mac App。可以从已验证的 2.4.0、2.4.1、2.4.2-test1 或 test2 直接升级。KernelSU 热安装会更新文件，DP-in 仍可能使用此前加载的库。请拔掉 USB-C 线，打开模块页并点「启用双接口」。看到「请接回 Mac」后再插线，进入 DP-in 并点「检查状态」。显示「当前版本的双接口模块已加载」才表示切换成功。

如果 test1 或 test2 提示「切换失败，已恢复本轮改动前的覆盖」，请安装 test3 后再启用双接口。旧脚本会把路径末尾的换行误判为挂载变化。

如果仍提示旧版，请确认已安装的版本为 `2.4.2-test3`，且没有待更新项。此版本只接管项目已核对的旧版挂载。若提示「准备或挂载归属检查失败」，请保留提示，先核对版本与挂载状态。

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
python3 tablet/test_pen_split_package.py tablet/dist/mipad-dp-touch-module-v2.4.2-test3.zip
```

默认输出到 `tablet/dist/`，也可通过第二个参数指定目录。版本号来自 `module_svid/module.prop`，支持 `X.Y.Z` 和 `X.Y.Z-testN`。本地构建可能包含尚未发布的修改，文件名相同不代表与 GitHub 附件的字节一致。

`module/` 和 `package_module.py` 只用于复现归档的 2.2.1 包。日常构建使用 `build_module.sh`、`module_svid/` 和 `native/`。

## 离线测试

```sh
python3 tablet/test_pen_split_activation.py
node tablet/test_pen_split_webui.js
cc -Wall -Wextra -Werror tablet/native/test-function-keys.c -o /tmp/test-function-keys
/tmp/test-function-keys
cc -Wall -Wextra -Werror tablet/native/test-trackpad-reader.c -o /tmp/test-trackpad-reader
/tmp/test-trackpad-reader
cc -Wall -Wextra -Werror tablet/native/test-pen-split.c -o /tmp/test-pen-split
/tmp/test-pen-split
```

键盘测试覆盖 F1–F12 的组合键、图标键、长按与释放，并用管道模拟启动时设备缺失和反复重新连接。真机验收时，请分别检查进入 DP-in 后再接键盘、拔插后 Fn 功能键和媒体键恢复、按住修饰键时断开后不残留按键，以及三指拖移中断后鼠标释放。
