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

cat > "$STAGE/首次打开请看这里.txt" <<'TXT'
首次打开
========

1. 保存工作，退出旧版 Mipad DP Touch。试用时建议保留旧 App。
   将 Mipad DP Touch 拖入「应用程序」，再从那里打开。
2. 这个版本使用本地临时签名，未经过 Apple 公证。请核对来源和安装包校验值。
   如果系统提示文件损坏，请停止安装，重新获取并核对文件。
3. 按 App 内提示授权辅助功能和输入监控。如需重新启动应用，按界面提示操作。
   从菜单栏打开主界面，进入「设备 → 快速开始」。

此磁盘映像仅含 Mac App。平板模块和可选插件请使用配套 ZIP。
平板模块生效后会自动启用，无需进入模块页操作。插件可在「扩展」里按需导入。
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
