# 独立 macOS 应用构建工具

用户请直接选择[独立应用下载](../docs/standalone-apps.md)。每一款都可以单独运行，安装不依赖本仓库、Python 或平板模块。

## 从应用仓库构建

使用 Apple 芯片 Mac、原生 Python 3.12 和 Xcode 命令行工具。编译 TouchView 时需要提供 ScreenCaptureKit 相关接口的 macOS 15.2 或更新 SDK。每个独立仓库均自带构建代码、所需模块和测试入口。在相应仓库的根目录运行以下命令。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r standalone/requirements.txt
.venv/bin/python standalone/build.py
```

成功后可在 `dist/` 找到通过验证的 DMG。首次构建依赖的下载只在开发阶段发生。App 不会运行安装脚本、下载其他插件或查找宿主。默认使用本地临时签名，不创建证书、修改钥匙串信任或更改系统权限。需要分发 Developer ID 签名的包时，请另行安排签名与公证。

## 实现与权限边界

- `app.json` 定义该应用的入口说明和选屏角色。读取应用仓库自己的 `plugin.json` 确定版本。构建时只复制确定的一个包，在临时副本上应用 `display.patch`，原来的插件 ZIP 可继续按原方式构建。差异文件只修改该应用内的界面、角色校验和事件接收方式。更新插件时需同步检查涉及的代码，差异失配会中止构建。
- `runtime/displays.py` 使用 AppKit 与 Core Graphics 核对主屏、旋转、坐标、缩放和可见区域。小米面板只用于推荐。经历镜像、休眠、断开或坐标变化后原选择失效。直接在目标上绘制的窗口还会核对实际落屏。工具不会改系统排列、主屏或分辨率。
- 键盘、工具栏保留各自的菜单栏入口。TouchPort 只在用户操作时引导授权。其余应用的包内不带辅助功能框架绑定。TouchStage 用讲者视图收到的触控板事件。TouchInk 与 TouchStage 只把选中笔迹交给本机取字组件。
- TouchView 仅在单窗模式下编译原生组件。`DPT_WINDOW_ONLY` 移除共享屏幕的选择入口，限制系统选择器为单窗口，同时拒绝整屏、多个窗口、当前进程的窗口和非普通窗口。主程序原生组件默认保留画布返显。
- TouchCanvas 和 TouchPort 分别使用自己的 Application Support 目录。测试使用临时目录，键盘模拟测试拦截发键调用。测试无需授予系统控制权限。

## 维护共享工具

本目录维护共享源文件。同步工具只复制对应应用需要的文件。在目标仓库的 `standalone/kit.json` 中记录 SHA-256，遇到本地编辑先报错，不覆盖。`app.json`、应用自检和界面差异由各自的仓库维护。

```sh
.venv/bin/python standalone/vendor.py ../TouchInk
.venv/bin/python standalone/vendor.py --check ../TouchInk
.venv/bin/python -m unittest discover -s standalone/tests
.venv/bin/python standalone/tests/launch.py
bash standalone/tests/native.sh
.venv/bin/python standalone/build.py ../TouchInk
```

镜像只含 App、「应用程序」快捷方式和安装说明。构建器核对冻结的 Python 模块、原生组件、版本号、代码签名及链接范围，并分别运行原始 App 和只读镜像内的离屏自检。镜像挂载在系统临时目录，所有 App 文件均与本地构建逐项比对。

## 发布

按独立版本发布到对应仓库的 `vX.Y.Z`。保留 `id-plugin-X.Y.Z.zip` 及同一行的独立 SHA-256，另给 DMG 单独一行。已发布的插件版本新增 DMG 时，在发布说明中链接该独立应用对应的源码提交，不移动旧标签。发布后用公开链接回读两个文件，并通过宿主的版本解析和临时目录安装测试。主项目无需发版。
