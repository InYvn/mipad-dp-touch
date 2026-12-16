# 设备与宣传片素材

官网与 Mac 工作台共用《一根线》的设备模型与《向晚》海报。页面和 App 均读取本地导出图，运行时无需加载 Three.js 或浏览器渲染器。

## Mac 工作台

- `assets/workbench` 在仓库根目录。12 张 1920 × 600 透明 PNG 共用同一相机。主机、连线和平板画面由 `src/dptouch_workbench.py` 按设备家族、显示识别、触控路径和笔接管状态组合。
- 断开显示时不画连接线，屏幕保持熄灭。手指和笔的文字状态依然来自各自的接口。缺失图片时使用内置矢量图。
- 在 Mac 上执行 `.venv/bin/python tools/selftest_workbench_art.py /tmp/mipad-workbench`，可用隔离的示例状态检查深浅外观并输出 2 倍截图。连线、权限和笔接口需要另接真机验证。
- 影片项目中的 `v5/tools/export_art.py --out <目录>` 可重建工作台分层图、官网产品图和教程插图。导出前先确认镜头里的机型和所用的屏幕图稿。首页的工作台预览图保存在 `docs/assets/studio`。

## 配置说明与 README

网站配置说明和 README 共用 `docs/assets/settings-*.webp`。两套外观均从所在分支的 AppKit 窗口以 2 倍分辨率导出，设备、屏幕排列和权限使用隔离的示例数据。

1. 在 Mac 上准备项目的 Python 环境和带有 libwebp 的 FFmpeg。
2. 在仓库根目录运行 `.venv/bin/python tools/capture_settings.py`，生成深浅两套界面图和 `docs/assets/settings-manifest.json`。
3. 运行 `python3 tools/check_site.py`，核对页面锚点、README 引用和图像校验值。再打开 `docs/settings.html` 检查文字、截图和当前版本是否对应。

## 官网页面

`docs/assets/film` 中的宣传片为 76 秒完整版。影片和三段无声操作片段均按需加载。独立的 4K 母版和 32 秒剪辑版存放在影片工程。网页使用相对路径，可在仓库子路径和本地浏览器中打开。

用 Python 3.9 或更新版本运行 `python3 tools/check_site.py` 可检查静态资源、标签及页内链接。上线前还需核对稳定版链接、版本号以及图文对应关系。

## 来源

- 山峰照片来自 Sam Ferrara 的 [Sunset over Matterhorn](https://commons.wikimedia.org/wiki/File:Sunset_over_Matterhorn_(Unsplash).jpg)。海报排版、笔迹与产品构图为本项目制作。
- App 图标、界面、TouchKeys 和 TouchBar 素材来自项目。硬件上的品牌标识用于辨认对应设备。
- 《Afterglow》的编曲、采样及拟音清单见影片工程的 `v5/README.md` 与 `v5/sound/SOURCES.json`。
