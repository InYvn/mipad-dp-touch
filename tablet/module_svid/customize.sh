#!/system/bin/sh
# 升级自 2.2.1（接管 HAL 的版本）：清掉旧的运行时目录，它属于旧控制器，这里不再使用。
rm -rf /data/adb/mipad_fullsplit_local
set_perm_recursive "$MODPATH" 0 0 0755 0644
set_perm "$MODPATH/bin/hal-patch" 0 0 0755

# Only the live module may activate. Never run service.sh from staging.
if [ "${KSU_HAS_HOT_INSTALL:-false}" = true ]; then
 export MODULE_HOT_INSTALL_REQUEST=true
 export MODULE_HOT_RUN_SCRIPT=service.sh
 ui_print '已请求热安装。文件生效后将自动启用，若显示待更新请按原方式热重启。'
else
 ui_print '请按原方式热重启使模块文件生效，不要整机重启。热重启后将自动启用。'
fi
ui_print '请先拔掉 USB-C 线。首次默认双接口，升级保留上次选择。不必点「启用双接口」。'
ui_print '待模块页显示「已准备」后再接回 Mac。'
