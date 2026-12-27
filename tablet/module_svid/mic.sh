#!/system/bin/sh
# Fixed local entry for one USB session. No executable, path, arguments or
# configuration can be provided by the host. Revalidate before every start.
set -eu
umask 077
export PATH=/system/bin:/system/xbin
mod=/data/adb/modules/mipad_dptouch_fullsplit_local
box=/data/adb/ksu/bin/busybox
[ "$#" = 0 ] && [ "$0" = "$mod/mic.sh" ] &&
[ "$(id -u)" = 0 ] && [ "$(id -Z)" = u:r:ksu:s0 ] &&
[ "$(getenforce)" = Enforcing ] &&
[ "$(getprop ro.product.device)" = yingtian ] &&
[ "$(getprop ro.product.model)" = M367FC ] &&
[ "$(getprop ro.build.version.incremental)" = OS4.0.100.1.XBMCNXM ] &&
[ ! -L "$mod" ] && [ ! -L "$mod/bin/usb-writer" ] &&
[ ! -e "$mod/disable" ] && [ ! -e "$mod/remove" ] && [ ! -e "$mod/update" ] &&
[ ! -d /data/adb/modules_update/mipad_dptouch_fullsplit_local ] || exit 70
cd "$mod"
"$box" sha256sum -c files.sha256 >/dev/null || exit 71
state=/data/adb/mipad_dptouch_v102
[ ! -e "$state/off" ] && [ ! -L "$state/off" ] &&
[ "$(readlink /config/usb_gadget/g1/configs/b.1/function5)" = '../../../../usb_gadget/g1/functions/hid.mipad_mic' ] &&
[ ! -L "$mod/bin/classes.dex" ] && [ ! -L "$mod/lib/libmic-source.so" ] &&
[ ! -e "$state/usb-mic-off" ] && [ ! -L "$state/usb-mic-off" ] &&
[ -f "$state/pen-mode" ] && [ ! -L "$state/pen-mode" ] || exit 72
case "$(cat "$state/pen-mode")" in
 mic|inkmic) ;;
 *) exit 72;;
esac
exec "$mod/bin/usb-writer"
