#!/usr/bin/env bash
# 打一个能直接发给用户的 DMG：里面是 app + 「应用程序」快捷方式 + 首次打开说明。
# 用法： ./make_dmg.sh          （需要先跑过 ./build_app.sh）
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="Mipad DP Touch"
APP="dist-pyi/${APP_NAME}.app"
[ -d "$APP" ] || { echo "==> 没找到 $APP ，先跑 ./build_app.sh"; exit 1; }

VER=$(/usr/libexec/PlistBuddy -c "Print :CFBundleShortVersionString" "$APP/Contents/Info.plist")
[[ "$VER" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] &&
  [ "$VER" = "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$APP/Contents/Info.plist")" ] ||
  { echo "App 版本不一致，请重新构建。" >&2; exit 1; }
codesign --verify --deep --strict "$APP"
OUT="dist-pyi/Mipad-DP-Touch-${VER}.dmg"
STAGE=$(mktemp -d)
MNT=""
cleanup() {
  if [ -n "$MNT" ]; then
    hdiutil detach "$MNT" >/dev/null 2>&1 || true
    rmdir "$MNT" 2>/dev/null || true
  fi
  rm -rf "$STAGE"
}
trap cleanup EXIT

echo "==> 准备内容"
ditto "$APP" "$STAGE/$APP_NAME.app"
ln -s /Applications "$STAGE/应用程序"

cat > "$STAGE/首次打开请看这里.txt" <<TXT
首次打开
========

1. 保存批注、试写和其他工作，退出旧版 Mipad DP Touch。
   将 Mipad DP Touch 拖入「应用程序」，再从那里打开。
2. 这个版本使用本地临时签名，未经过 Apple 公证。请核对来源和安装包校验值。
   如果系统提示文件损坏，请停止安装，重新获取并核对文件。
3. 按 App 内提示授权辅助功能和输入监控。如需重新启动应用，按界面提示操作。
   从菜单栏打开主界面，进入「设备 → 快速开始」。

只使用触控笔或调整显示器时，安装 Mac App 即可。
需要手指触控、悬浮键盘或平板 USB 麦克风时，请使用 KernelSU 安装配套平板模块。
模块文件名为 mipad-dp-touch-module-v${VER}.zip，请保留 ZIP 原样。
模块生效后会自动启用。已接线时请先拔线，只有显示「待更新」时才需要热重启。

声音设置在「设置 → 声音」。只使用扬声器无需更新平板模块。
支持的固件会自动提供 USB 麦克风，无需在平板上切换模式。macOS 可能将它选为默认输入。
使用平板麦克风时，请将 Mac App 和平板模块一起更新到 ${VER}。
自动开麦默认关闭。每台 Mac 上只需打开一次「应用调用时自动开麦」。
通话或录音时在应用中选择平板输入。开麦期间平板暂停播放，请用 Mac 扬声器或耳机。

公开版本下载与校验值 https://github.com/InYvn/mipad-dp-touch/releases

可选插件在「扩展 → 全部」中按需安装。点「安装」，核对来源后选择「下载并安装」。
每个插件单独更新，已安装的插件可以离线使用。
TXT

echo "==> 生成 DMG（压缩格式，可能要十几秒）"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "$OUT" >/dev/null

echo "==> 自检：挂载 DMG，看看里面到底是什么"
hdiutil verify "$OUT" >/dev/null
MNT=$(mktemp -d)
hdiutil attach "$OUT" -nobrowse -readonly -mountpoint "$MNT" >/dev/null
ls -l "$MNT"
codesign --verify --deep --strict "$MNT/${APP_NAME}.app"
cmp "$APP/Contents/Info.plist" "$MNT/${APP_NAME}.app/Contents/Info.plist"
cmp "$APP/Contents/MacOS/MipadDPTouch" "$MNT/${APP_NAME}.app/Contents/MacOS/MipadDPTouch"
[ "$(readlink "$MNT/应用程序")" = /Applications ]
hdiutil detach "$MNT" >/dev/null
rmdir "$MNT"
MNT=""

echo
echo "==> 完成: $OUT"
echo "    SHA256: $(shasum -a 256 "$OUT" | awk '{print $1}')"
echo "    大小:   $(du -h "$OUT" | cut -f1)"
