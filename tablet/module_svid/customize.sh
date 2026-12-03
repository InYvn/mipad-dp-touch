#!/system/bin/sh
# 升级自 2.2.1（接管 HAL 的版本）：清掉旧的运行时目录，它属于旧控制器，这里不再使用。
rm -rf /data/adb/mipad_fullsplit_local
set_perm_recursive "$MODPATH" 0 0 0755 0644
set_perm "$MODPATH/bin/hal-patch" 0 0 0755

# 安装只布置模块文件；是否能应用由运行时验证实际 DP-in 组件。
if [ "${KSU_HAS_HOT_INSTALL:-false}" = true ]; then
 export MODULE_HOT_INSTALL_REQUEST=true
 ui_print '已请求热安装文件；启用双接口请拔线后打开模块页面。'
else
 ui_print '如仍显示待更新，请使用设备已有的热重启方式；不要整机重启。'
fi
