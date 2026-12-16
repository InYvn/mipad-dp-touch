# 原生组件

## 单窗显示与画布返显

在 macOS 和 SDK 均为 15.2 或更新版本的环境中，运行 `bash tools/native/build-window-feed.sh`。脚本构建 `build/native/libDPTWindowFeed.dylib`，并用模拟选择器、模拟流和内存中的合成帧自检。低版本构建环境跳过这个组件，其他功能和插件的离线示例仍可用。

组件由打包脚本签入 App，在用户请求单窗镜像或画布返显时按需加载。单窗镜像的[系统窗口选择器](https://developer.apple.com/documentation/screencapturekit/sccontentsharingpicker)限制为[单个窗口](https://developer.apple.com/documentation/screencapturekit/sccontentsharingpickermode/singlewindow)，并再次检查[选中的窗口](https://developer.apple.com/documentation/screencapturekit/sccontentfilter/includedwindows)。不枚举其他窗口，不向插件返回标题或图像帧。插件负责核对 DP-in 身份、设置显示区域并停止会话。单窗镜像允许平板作主屏或扩展屏。打开选择器前锁定平板、控制屏和系统主屏的编号。选择返回、开始显示和接收画面时复核两屏状态，只在平板的可用区域绘制。主屏切换或目标不符时结束会话并清空画面。自检不会唤起系统选择器或采集桌面。

画布返显用独立的一次性会话，选择范围是[一块显示器](https://developer.apple.com/documentation/screencapturekit/sccontentsharingpickermode/singledisplay)。只有[选中显示器](https://developer.apple.com/documentation/screencapturekit/sccontentfilter/includeddisplays)与专业笔绑定的绘图屏标识、尺寸和位置都匹配时，才会创建流。平板可作为主屏或扩展屏，返显目标与采集源必须是两块独立屏幕。按绘图屏的局部坐标显式填写[采集区域](https://developer.apple.com/documentation/screencapturekit/scstreamconfiguration/sourcerect)，只在本地改变精绘范围。根据笔坐标的首尾端点和旋转角投影到平板，不能定格或分区。原生自检覆盖模拟选择器、坐标渐变帧、四向旋转裁切与停止时的清理。

双区对照仍使用一条流。两个裁切层只挂在同一块已验证的副屏上。手动定格时，组件把 A 区可见范围绘制到独立的位图上下文并生成[内存图像](https://developer.apple.com/documentation/coregraphics/cgcontext/makeimage%28%29)，不额外保留采集缓冲区。B 区继续接收同一窗口的新帧。恢复 A、切换排列和停止都会丢弃定格。原生自检使用带坐标渐变的合成帧，核对裁切后的像素、两区同步、定格、恢复和中途停止。

## 原生 EDID B 助手

派生自 **arlint/vedid**，MIT，Copyright (c) 2026 Austin Arlint。完整许可证见 `LICENSE`。许可证也嵌入二进制，可用 `vedid license` 读取。位置校正使用 RAM-only 的 `IOAVServiceSetVirtualEDIDMode`，不会写 EEPROM。亮度查询单独发出 DDC/CI 读取请求。此助手不切换模式、刷新率、主屏、镜像或旋转。

应用和撤销校正前，`guard` 分别读取即时布局。若校正触发系统重排，只有原始 AV 服务、两块独立扩展屏及主屏身份均能核对，且布局稳定时，才会通过 `kCGConfigureForSession` 尝试恢复非主屏原点并读回。不会写入永久排列，也不会拿启动时的快照覆盖退出前的系统设置。两次结果分别记在 `arrangementRestore`，与校正是否成功分开。打包时 `test-placement.m` 用模拟显示器和事务验证四个方向、屏幕重新编号、偏移及中途变化。

### 构建与只读验证

在仓库根目录：

```sh
mkdir -p build/native
clang -fobjc-arc -arch arm64 -arch x86_64 -mmacosx-version-min=13.0 -Wall -O2 \
  -framework Foundation -framework AppKit -framework CoreGraphics -framework IOKit \
  -F/System/Library/PrivateFrameworks -framework CoreDisplay \
  tools/native/vedid.m -o build/native/vedid
build/native/vedid selftest
.venv/bin/python tools/selftest_edid.py
clang -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
  tools/native/test-brightness.c -o build/native/test-brightness
build/native/test-brightness
.venv/bin/python tools/selftest_brightness.py
```

产物 `build/native/vedid` 包含 arm64 和 x86_64，Rosetta 下拒绝执行。实际显示覆盖路径只预期用于 Apple Silicon。App 打包由上层 `build_app.sh` 负责。上述命令不会安装或启用任何覆盖。

只读命令：

- `help` / `--help`、`license` / `--license`、`selftest`。
- `list`：在线屏身份与几何；`snapshot`：全屏模式、逻辑/物理像素、刷新率、原点、旋转、镜像。
- `readback --display ID`：该屏当前几何及模式。
- `brightness --display ID` 在 Apple Silicon 上手动查询 DDC/CI 亮度。仅接受唯一、清醒、非镜像的小米外屏，复核显示服务和原厂或位置校正 B 的固件特征。这个读取命令需要经 I²C 发送固定的 Get VCP 0x10 请求，最多两次。没有 Set VCP 命令。只有完整、校验通过且数值合理的回复才能显示读数。无回复不等于设备明确报告不支持。协议参考 [ddcutil 的 getvcp 说明](https://www.ddcutil.com/command_getvcp/) 和 [MonitorControl 的 Apple Silicon 实现](https://github.com/MonitorControl/MonitorControl/blob/main/MonitorControl/Support/Arm64DDC.swift)。
- `dump --display ID [--out FILE|-]`：AV EDID；默认 stdout JSON 的 `edid` 是 base64。
- `validate --edid FILE`：离线长度/头/扩展计数/每块 checksum 校验。
- `check-patch --factory FILE --edid FILE`：离线、独立重建 B 后逐字节比较。
- `check-factory --factory FILE`：离线检查已支持的工厂固件 profile。
- `preflight --display ID --factory FILE --edid FILE --vendor 25001 --product 4 --name 'MI DISPLAY' --native 3408x2272`：运行真实解析和所有前置安全检查，返回 `stage=ready, readonly=true`；**不会调用任何 set/reset**。

`selftest` 不枚举、不写显示器；默认 Python 自检也不启动 guard。缺失原生二进制将使 Python 自检失败，不再静默跳过。

### 有写入能力的唯一命令

**仅在单独获准的真机验证或 App 用户启用时执行：**

```text
guard --display ID --factory FACTORY_FILE --edid B_FILE \
  --vendor 25001 --product 4 --name 'MI DISPLAY' --native 3408x2272
```

不提供无生命周期保护的 `apply` / `reset`，这两个入口总是拒绝。`--factory` 与全部身份参数都是 guard 必需项；旧版不带 factory 的直接调用必须更新。

安全边界：

1. 非内建屏、CG vendor/product/serial 与 EDID 完整身份一致；名称与首选时序精确匹配；同型号在线屏必须唯一。
2. 根据 CoreDisplay location 解析控制器范围，并用 AV EDID 完整身份过滤。Apple Silicon 上 framebuffer shim 和 AV epic 可能不在同一直接子树，因此按同一设备族作用域和控制器 epic 名对应；不使用遍历中“遇到位置之后随便选第一个”的状态。多个服务命中时拒绝。
3. 在原 AV handle 上再次比较调用方工厂文件全部字节；要求当前有效尺寸与工厂声明相符。只支持归档验证过的 384B 固件 profile：对序列号/生产日期/base checksum 归零后比较 SHA-256。**不是锁定某个序列号**，但新固件也会保守拒绝，需要独立审查后扩充 profile。
4. 原生边界独立重建 **282×188 mm、base 28×19 cm** 的 B，逐字节相等才接受。合法 CTA DTD start=0 表示没有 DTD，跳过；身份、时序、扩展和其他字节不能改。
5. SIGTERM/SIGINT/SIGHUP/SIGPIPE 处理安装在写入前。guard 保留最初的 IORegistry service 和 IOAV handle；EOF/信号后只可能通过该 handle 恢复，必须仍是原 registry ID，且当前 EDID 是自己的 payload。已恢复的 factory 不再次 reset；断连/身份改变/第三方 payload 则不写。
6. apply 必须同时通过 EDID、有效尺寸、原服务和全屏配置快照回读。恢复必须回读 factory 字节和原尺寸。不能把 SPI 成功码当成功。
7. stdout 每阶段一个 JSON：第一行 `applied` / `apply-failed` / `refused`；已发生写入时最终有 `restored`。`restored=true` 只在回读确认后出现。失败输出含 API rc、EDID/几何/服务/配置检查结果、前后快照；stdout 非阻塞，父进程不读输出也不能把恢复卡住。

Python 控制器 API 保持 `set_desired` / `tick` / `reconfigure` / `status` / `shutdown`。仅 app-enabled + native + correction 三者为真才启动 guard；稳定 tick 不重写。备份以完整设备身份和 factory SHA-256 分开命名，同一个支持目录可以服务后来接入的另一个序列号；同一身份的未知 EDID 变化拒绝。状态 JSON 保留原生 apply/restore 报告。stdout 由线程按完整行读取，调用方超时有界；stderr 持续排空并只保留最后 16 KiB。恢复超时不 SIGKILL、不丢失仍存活 guard 的所有权、不启动另一个 guard。

### 验证边界

本轮独立审查实际完成 universal clang 编译、签名、原生 selftest、离线 payload/profile 校验、真实 `dump`/`snapshot`/`preflight`、arm64 ASan+UBSan 自检与 preflight。**本轮没有执行任何真机 apply/reset/guard，也没有验证真实父进程崩溃后的硬件恢复。**

上游使用私有 SPI：覆盖后 `IOAVServiceCopyEDID` 是否反映有效 payload 必须由获准的真机试验确认。本实现严格要求一致，不会降级成只看尺寸就宣称 applied；若 SPI 只返回 factory，会报失败并尝试通过原 handle 立即恢复。SIGKILL、系统断电、内核/API 永久卡死不可由进程保证恢复；并发第三方写入也没有原子 compare-and-swap 契约。插拔、唤醒、多屏及真实触控效果仍需上层独立验收。
