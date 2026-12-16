#!/system/bin/sh
# 升级自 2.2.1（接管 HAL 的版本）：清掉旧的运行时目录，它属于旧控制器，这里不再使用。
rm -rf /data/adb/mipad_fullsplit_local
set_perm_recursive "$MODPATH" 0 0 0755 0644
set_perm "$MODPATH/bin/hal-patch" 0 0 0755
set_perm "$MODPATH/service.sh" 0 0 0755
set_perm "$MODPATH/action.sh" 0 0 0755
set_perm "$MODPATH/uninstall.sh" 0 0 0755

# KernelSU and compatible installers consume this request after committing
# the update. Older managers may ignore it and start service.sh at boot.
# Never launch from MODPATH: at this point it may still be modules_update.
export MODULE_HOT_INSTALL_REQUEST=true
export MODULE_HOT_RUN_SCRIPT=service.sh
ui_print 'Mipad DP Touch · 小米平板 9 Pro Max'
ui_print '模块会自动启用，无需打开模块页。已连接时会等本次拔线后再切换。'
if [ "${KSU_HAS_HOT_INSTALL:-false}" = true ]; then
 ui_print '已请求热安装，准备完成后可直接连接 Mac。'
fi
ui_print '仅当管理器显示「待更新」时，拔线后按原方式热重启。不要整机重启。'
