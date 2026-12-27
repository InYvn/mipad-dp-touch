#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mipad DP Touch —— 菜单栏应用

把小米焦点触控笔 Pro 变成 macOS 上真正可用的输入设备：
笔尖轻点 = 点击，笔尖划动 = 滚动翻页（默认）或拖拽选择。

为什么需要它
------------
小米平板 9 Pro Max 用 DP-in 模式当 Mac 外接屏时，平板的触摸/笔是走独立 USB HID
接口上报的（DP 协议本身只带视频和音频）。macOS 会把笔的绝对坐标映射成光标位置，
但**不映射 TipSwitch**，于是笔能移光标却点不动；按下之后的移动也不会被合成
LeftMouseDragged，所以拖拽全部失效。本程序补齐这部分。

手指触控需要平板向 Mac 暴露触摸屏接口。App 分开识别手指和笔，详见 README。

用法
----
这是菜单栏应用（不占 Dock）。点菜单栏上的图标切换模式、调方向、看连接状态。
首次运行会引导开启两项系统权限。
"""

import json
import os
import shutil
import shlex
import subprocess
import sys
import threading
import time

# The preview process owns a temporary display transaction. It must not
# initialize NSApplication, input, log files, preferences or a second bridge.
if __name__ == "__main__" and sys.argv[1:2] == ["--dp-layout-preview"]:
    from dptouch_mirror import worker
    sys.exit(worker(sys.argv[2:]))

import objc
from AppKit import (NSAlert, NSApplication, NSApplicationActivationPolicyAccessory,
                    NSApplicationActivationPolicyRegular, NSMenu, NSMenuItem,
                    NSStatusBar, NSVariableStatusItemLength, NSWorkspace, NSBundle,
                    NSBitmapImageFileTypePNG, NSGraphicsContext, NSBezierPath,
                    NSBitmapImageRep, NSImage, NSDeviceRGBColorSpace,
                    NSImageSymbolConfiguration, NSCompositingOperationSourceOver,
                    NSView, NSTextView, NSFont, NSScrollView, NSColor)
from Foundation import (NSObject, NSTimer, NSRunLoop, NSDate, NSMakeRect,
                        NSMakeSize, NSMakePoint, NSZeroRect)

import dptouch_autostart as AS
import dptouch_audio as AUDIO
import dptouch_sound as SOUND
import dptouch_scroll as SCROLL
from dptouch_brightness import BrightnessProbe
import dptouch_display as DP
import dptouch_mapping as MAP
import dptouch_viewport as VIEWPORT
import dptouch_mirror as MIRROR
import dptouch_placement_ui as PLACEMENT
import dptouch_desk as DESK
import dptouch_resolution_ui as MODE_TRIAL
import dptouch_digitizer_ui as DIGITIZER
import dptouch_check_ui as INPUT_CHECK
import dptouch_picture_ui as PICTURE
import dptouch_link_ui as LINK
import dptouch_link as CONNECTION
import dptouch_quick as SHORTCUTS
import dptouch_quick_ui as QUICK
import dptouch_pressure_ui as PRESSURE
import dptouch_pro_pen as PP
import dptouch_pen_alignment as ALIGN
import dptouch_pen_guide as PEN_GUIDE
import dptouch_calibration as CAL
import dptouch_edid as EDID
import dptouch_engine as E
from dptouch_function_keys import FunctionKeys
from dptouch_gesture_bridge import IconCheck
import dptouch_update as UPD
import dptouch_plugin as PLUG
import dptouch_extensions as EXT
import dptouch_lock as LOCK
import dptouch_wake as WAKE
import dptouch_unlock as UNLOCK
import dptouch_window as UI
import hid_bridge as HB

APP_NAME = "Mipad DP Touch"
APP_VERSION = "2.6.1"


def _sync_system_appearance(mode=None):
    """固定 App 外观，避免构建期底色与绘制期文字颜色不一致。

    mode: "system" / "light" / "dark"（缺省=跟随系统）。
    """
    try:
        from AppKit import NSAppearance
        from Foundation import NSUserDefaults
        mode = str(mode or "system")
        if mode in ("light", "dark"):
            dark = mode == "dark"
        else:
            style = NSUserDefaults.standardUserDefaults().stringForKey_("AppleInterfaceStyle")
            dark = (style or "") == "Dark"
        NSApplication.sharedApplication().setAppearance_(
            NSAppearance.appearanceNamed_(
                "NSAppearanceNameDarkAqua" if dark else "NSAppearanceNameAqua"))
    except Exception:
        pass
CFG_DIR = os.path.expanduser("~/Library/Application Support/MipadDPTouch")
CFG_PATH = os.path.join(CFG_DIR, "config.json")
LOG_PATH = os.path.expanduser("~/Library/Logs/MipadDPTouch.log")
if os.environ.get("DPTOUCH_SELFTEST_WINDOW") or os.environ.get("DPTOUCH_SELFTEST_PLUGIN"):
    import tempfile
    CFG_DIR = os.environ.get("DPTOUCH_TEST_DIR") or tempfile.mkdtemp(prefix="dptouch-window-", dir=os.environ.get("TMPDIR"))
    os.makedirs(CFG_DIR, exist_ok=True)
    CFG_PATH = os.path.join(CFG_DIR, "config.json")
    LOG_PATH = os.path.join(CFG_DIR, "selftest.log")

# 改名前 (Xiaomi DP Touch) 的路径 —— 首次启动自动搬一次, 免得老用户的设置/日志丢
LEGACY_CFG_PATH = os.path.expanduser("~/Library/Application Support/XiaomiDPTouch/config.json")
LEGACY_LOG_PATH = os.path.expanduser("~/Library/Logs/XiaomiDPTouch.log")

DEFAULTS = {
    "natural": "system",
    "gain": 1.0,
    # Mac 端内置平滑滚动（像素级插值）。默认关，设置页可开。
    "smooth_scroll": False,
    "keyboard_fn_icons": False,   # 仅对已识别的悬浮键盘启用备用图标功能
    # 每个滚轮步对应的像素距离（内置平滑引擎）
    "smooth_px": SCROLL.PX_PER_NOTCH,
    "smooth_profile": SCROLL.DEFAULT_PROFILE,
    "smooth_speed": 1.0,
    # 手势 -> 动作 的按键绑定。默认 = 本工具一直以来的行为, 窗口里的「恢复默认」
    # 就是把这一份写回去; 唯一出处是 hid_bridge 顶部的 BIND_GESTURES 表。
    **{HB.bind_key(g): a for g, a in HB.DEFAULT_BINDS.items()},
    "allow_unknown": False,
    # 光标基准屏: 笔的绝对坐标铺到哪块屏上。
    #   "auto"   跟随光标 —— 不接管坐标, 光标在哪块屏笔就在那块屏生效 (默认, 老行为)
    #   "tablet" 平板那块屏 —— 接管坐标, 笔能把光标带到那块屏
    #   "<id>"   指定某块屏 (菜单里选的 CGDisplayID)
    "target_display": DP.TARGET_AUTO,
    # 拖拽位置源改用笔的绝对坐标 (高级选项; 用系统光标拖不动时才需要)
    "drag_pen": False,
    "pro_pen": False,
    "pen_pressure": 0,
    "pen_steady": 0,
    "pen_response": None,
    "pen_alignment": {},
    # 独占笔设备（kIOHIDOptionsTypeSeizeDevice）：macOS 27.3 起系统自己也会把笔当数位板
    # 处理（移动光标 + 点击），与 App 的合成事件叠加会导致一次点击触发多次、拖拽时
    # 同时出现系统自己的选择框。开启后系统不再收到这支笔，全部由 App 处理。
    "seize_pen": False,
    # 「停住再滑」/「停住不动」的判定时长
    "hold_ms": 250,
    "rc_hold_ms": 800,
    "enabled": True,
    # 开机自启 / 详细日志 (窗口里可切)
    "autostart": False,
    "debug_log": False,
    # 显示缩放 (HiDPI): 允许管没实测验证过的屏 / 上一次切换前的档位 (一键退回用)
    "display_allow_unknown": False,
    "display_saved": None,
    "desk_favorites": {},
    "dp_quick": [],
    "panel_rotation": "auto",
    "panel_fit": "auto",
    "mirror_viewports": {},
    "dp_audio_follow": False,
    "dp_audio_output": AUDIO.AUTO,
    "dp_mic_auto": False,
    "dp_tablet_right": False,
    # 输入模式: auto(两种接口都认, 默认) | pen(只认笔接口, 老行为) | touch(只认触摸+笔接口)
    #   「Mac 触控解锁」是在平板侧跑的脚本, 见仓库 tablet/mac-touch.sh —— 没跑过的用户
    #   平板上只会出现笔接口, auto 与 pen 对他们完全等价。
    "input_mode": "auto",
    # Persisted policy only. Engine resolves OS + live touch_iface before routing.
    # OS preference does not verify system touch gestures/capability, and inactivity
    # never triggers an automatic legacy fallback.
    "touch_mode": "auto",
    "legacy_touch_ack": False,
    # 位置校正 (EDID 物理尺寸 override, 只对小米平板屏): 修正系统看到的物理尺寸,
    #   消除原生触控落点偏移。由 src/dptouch_edid.py 的控制器 + 原生助手管理。
    "edid_correct": True,  # strict verified factory profile only; persisted manual False wins
    # 首启引导: 权限不齐时自动打开设置窗口 —— 只做一次(开机自启每次登录都弹会烦)
    "onboarded": False,
    # 引导停在第几步 (0-3): 授权后系统要求重启 App 时, 回来能接着走
    "onb_step": 0,
    # 外观: system / light / dark（启动引导第一步可选，之后跟随这里）
    "appearance": "system",
    # 检查更新: 启动后静默查一次 + 之后每天一次。只有这一处会联网。
    #   update_skip = 用户点了「以后再说」的那一版, 之后不再自动提醒 (手动查还查得到)
    "update_auto": True,
    "update_last_check": 0,
    "update_skip": "",
    # 断开平板后锁屏（只锁，不解锁）。默认关，用户在「运行与诊断」里开。
    "lock_on_disconnect": False,
    # 连接平板时保持显示器唤醒（锁屏界面留在平板上）。默认开。
    "wake_with_tablet": True,
    # 便利解锁（不安全）：密码存钥匙串，锁屏且平板刚插上时自动输入。默认关。
    "convenience_unlock": False,
}

GAINS = E.GAINS                  # 唯一出处; 设置窗口的「滚动速度」下拉用同一份

AX_PREFS_URLS = [
    "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_Accessibility",
]
INPUT_PREFS_URLS = [
    "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent",
    "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_ListenEvent",
]
# 系统设置 -> 显示器。面板原生那档 (1x 3408x2272) 不在 CG API 的枚举里, 只能在这里选。
DISPLAY_PREFS_URLS = [
    "x-apple.systempreferences:com.apple.Displays-Settings.extension",
]
ZOOM_PREFS_URLS = [
    "x-apple.systempreferences:com.apple.Accessibility-Settings.extension?AX_ZOOM_ENABLE_GESTURE",
    "x-apple.systempreferences:com.apple.preference.universalaccess?Zoom",
]


# --------------------------------------------------------------------------
# 配置持久化
# --------------------------------------------------------------------------

def macos_at_least(major, minor):
    """系统版本 >= (major, minor)? macOS 27.3+ 默认原生触控, 老系统保留桥接模拟。"""
    try:
        import platform
        v = (platform.mac_ver()[0] or "").split(".")
        a = (int(v[0]) if v and v[0].isdigit() else 0,
             int(v[1]) if len(v) > 1 and v[1].isdigit() else 0)
        return (a[0], a[1]) >= (major, minor)
    except Exception:
        return False


def _migrate_legacy_paths():
    """改名前 (Xiaomi DP Touch) 的配置与日志搬一次; 新路径已有则什么都不做。"""
    if os.environ.get("DPTOUCH_SELFTEST_WINDOW") or os.environ.get("DPTOUCH_SELFTEST_PLUGIN"):
        return
    try:
        if not os.path.exists(CFG_PATH) and os.path.exists(LEGACY_CFG_PATH):
            os.makedirs(CFG_DIR, exist_ok=True)
            shutil.copy2(LEGACY_CFG_PATH, CFG_PATH)
    except Exception as e:
        log("搬老配置失败 (不影响使用): %r" % (e,))
    try:
        if not os.path.exists(LOG_PATH) and os.path.exists(LEGACY_LOG_PATH):
            os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
            shutil.copy2(LEGACY_LOG_PATH, LOG_PATH)
    except Exception as e:
        log("搬老日志失败 (不影响使用): %r" % (e,))


def load_cfg():
    cfg = dict(DEFAULTS)
    _migrate_legacy_paths()
    raw = {}
    try:
        with open(CFG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    if raw:
        cfg.update(raw)
        # 老配置 (只有 mode / hold_drag, 还没有这四类手势的 bind_* 键) -> 翻译成等价的按键绑定。
        # 不翻译的话升级后手感会悄悄变回默认 (比如原来选的是「滑动选择」)。
        # 注意: 只看这四类手势的键 —— 更早版本还留过 bind_barrel / bind_eraser 这种死键,
        # 拿它们当"已经迁移过"会漏掉真正该做的那次翻译。
        if not any(HB.bind_key(g) in raw for g in HB.DEFAULT_BINDS):
            log("老配置迁移: 滑动方式 %r / 停住再划 %r / 停住不动 %r -> 按键绑定"
                % (raw.get("mode"), raw.get("hold_drag"), raw.get("rc_hold_ms")))
            for g, a in HB.legacy_binds(raw).items():
                cfg[HB.bind_key(g)] = a
        # 老配置的 takeover (用笔的绝对坐标驱动光标) -> 光标基准屏。
        # 当年它写死铺在系统主屏上, 接了第二块屏笔就跨不过去; 现在改成「哪块屏」可选。
        if "target_display" not in raw and "takeover" in raw:
            cfg["target_display"] = (DP.TARGET_TABLET if raw.get("takeover")
                                     else DP.TARGET_AUTO)
            log("老配置迁移: takeover %r -> 光标基准屏 %r"
                % (raw.get("takeover"), cfg["target_display"]))
        cfg["target_display"] = _clean_target(cfg.get("target_display"))
    from dptouch_mode import migrate
    cfg["touch_mode"] = migrate(raw)
    cfg["smooth_profile"], cfg["smooth_speed"] = SCROLL.settings(
        cfg["smooth_profile"], cfg["smooth_speed"])
    cfg["pro_pen"] = cfg.get("pro_pen") is True
    feel = PP.PenFeel.from_config(cfg)
    cfg.update(feel.settings())
    cfg["pen_alignment"] = ALIGN.clean(cfg.get("pen_alignment"))
    cfg["panel_rotation"] = MAP.rotation(cfg.get("panel_rotation"))
    cfg["panel_fit"] = MAP.fit(cfg.get("panel_fit"))
    cfg["mirror_viewports"] = VIEWPORT.clean(cfg.get("mirror_viewports"))
    cfg["desk_favorites"] = DESK.clean(cfg.get("desk_favorites"))
    cfg["dp_quick"] = list(SHORTCUTS.clean(cfg.get("dp_quick")))
    output = AUDIO.binding(cfg.get("dp_audio_output"))
    cfg["dp_audio_output"] = output or AUDIO.AUTO
    cfg["dp_audio_follow"] = cfg.get("dp_audio_follow") is True and output is not None
    cfg["dp_mic_auto"] = raw.get("dp_mic_auto") is True
    cfg["dp_tablet_right"] = raw.get("dp_tablet_right") is True
    cfg.pop("native_touch", None)
    if "native_touch" in raw and "touch_mode" not in raw:
        log("触控模式迁移: 旧布尔值无手动来源标记，不能区分手动与版本默认 -> 自动；如需手动模式请重新选择")
    return cfg


def _clean_target(v):
    """光标基准屏的合法值: auto / tablet / 数字 displayID。别的 (含空格、空串) 一律回 auto。"""
    v = "" if v is None else str(v).strip()
    if v in (DP.TARGET_AUTO, DP.TARGET_TABLET):
        return v
    return v if v.isdigit() else DP.TARGET_AUTO


def save_cfg(cfg):
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        tmp = CFG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CFG_PATH)
        return True
    except Exception as e:
        log("保存配置失败: %r" % (e,))
        return False


_LOG_F = [None]
_LOG_LK = threading.Lock()


def log(msg):
    """同时写日志文件和 (如果是终端启动) 标准输出"""
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
    try:
        with _LOG_LK:                      # HID 线程也会写日志, 加锁免得把行写花
            if _LOG_F[0] is None:
                os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
                _LOG_F[0] = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
            _LOG_F[0].write(line + "\n")
    except Exception:
        pass
    if sys.stdout is not None and getattr(sys.stdout, "isatty", lambda: False)():
        print(line)
        sys.stdout.flush()


def fanout_output():
    """把 C 层/Python 的 stdout+stderr 都导向日志文件, 免得 .app 里看不到"""
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        f = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        sys.stdout = f
        sys.stderr = f
        sys.__stdout__ = f
        sys.__stderr__ = f
    except Exception:
        pass


def open_prefs(urls):
    """返回是否成功请求指定子页。只能打开系统设置首页时由调用者提示手动路径。"""
    for u in urls:
        try:
            rc = subprocess.call(["/usr/bin/open", u],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if rc == 0:
                return True
        except Exception:
            pass
    try:
        subprocess.call(["/usr/bin/open", "-b", "com.apple.systempreferences"])
    except Exception:
        pass
    return False


# --------------------------------------------------------------------------
# 无头自检: 打印真实菜单树 (打包后的 app 也能验, 不需要点 GUI)
# --------------------------------------------------------------------------

def _sel(name):
    """Python 方法名 -> 真正的 ObjC 选择器。

    写错这一步的代价是**静默失效**: 菜单项照样显示、照样能点, 但 AppKit 找不到那个
    选择器, 点击被丢掉 —— 不打勾、不报错、日志一个字都没有。``def actFoo_(self, sender)``
    的选择器是 ``actFoo:``; 传 ``"actFoo_:"`` 会去找一个名叫 ``actFoo_:`` 的选择器 (不存在)。
    """
    name = str(name)
    if name.endswith("_:"):
        return name[:-2] + ":"          # actFoo_: -> actFoo:   (最常见的一种写错)
    if name.endswith("_"):
        return name[:-1] + ":"          # actFoo_  -> actFoo:
    return name


def _dump_menu(menu, depth=0):
    out = []
    for it in menu.itemArray():
        if it.isSeparatorItem():
            out.append("  " * depth + "----")
            continue
        mark = "✓ " if it.state() else ("- " if it.isEnabled() else "(灰) ")
        out.append("  " * depth + mark + str(it.title()).replace("\n", " "))
        sub = it.submenu()
        if sub is not None:
            out += _dump_menu(sub, depth + 1)
    return out


# --------------------------------------------------------------------------
# 菜单栏应用
# --------------------------------------------------------------------------

class _MaskedTextView(NSTextView):
    """不回显明文的密码输入框。

    不用 NSSecureTextField：它会打开 Secure Event Input，把屏幕键盘用
    CGEventPost 合成的按键吞掉（表现为“键盘点了没反应”）。
    这里自己保存真实文本，界面只画 ●，因此不触发安全输入。
    """

    def init(self):
        self = objc.super(_MaskedTextView, self).init()
        if self is not None:
            self._real = ""
        return self

    @objc.python_method
    def setupMasking(self):
        from Foundation import NSNotificationCenter
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self, "textChanged:", "NSTextDidChangeNotification", None)
        self._masking = False
        self._shown = 0

    def textChanged_(self, note):
        """把真实输入收进 _real，界面只留 ●。"""
        if getattr(self, "_masking", False):
            return
        try:
            s = str(self.string() or "")
        except Exception:
            return
        typed = "".join(c for c in s if c != "●")
        if typed:
            self._real = (getattr(self, "_real", "") or "") + typed
        else:
            gone = max(0, getattr(self, "_shown", 0) - len(s))
            if gone:
                self._real = (getattr(self, "_real", "") or "")[:max(0, len(self._real) - gone)]
        self._render()

    @objc.python_method
    def _render(self):
        self._masking = True
        try:
            self._shown = len(getattr(self, "_real", "") or "")
            self.setString_("●" * self._shown)
        finally:
            self._masking = False

    def deleteBackward_(self, sender=None):
        self._real = (getattr(self, "_real", "") or "")[:-1]
        self.setString_("●" * len(self._real))

    @objc.python_method
    def real(self):
        return getattr(self, "_real", "") or ""


class DPApp(NSObject):

    # ---------------- 生命周期 ----------------

    def init(self):
        self = objc.super(DPApp, self).init()
        if self is None:
            return None
        self.cfg = load_cfg()
        self.engine = E.Engine(log=log)
        # ★整份配置都要推过去。老写法只推 5 个键, 于是「长按时间 / 长按不动」
        #   这些每次启动都被引擎自己的默认值悄悄盖掉: 设置窗口里显示 0.6 秒, 背后实际跑 0.8 秒。
        self.engine.update(**dict(self.cfg))
        self.enabled = bool(self.cfg.get("enabled", True))
        self._quitting = False
        self.dp_audio = AUDIO.AudioFollow()
        self.sound = SOUND.Sound(log, tablet_right=self.cfg["dp_tablet_right"], on_side=self._save_stereo_side)
        self._sound_timer = None
        self.mirror_preview = MIRROR.Preview()
        self.brightness_probe = BrightnessProbe()
        self.icon_check = IconCheck()
        self.function_keys = FunctionKeys(log, self._keyboard_connected)
        from AppKit import (NSApplicationDidChangeScreenParametersNotification,
                            NSApplicationWillTerminateNotification)
        from Foundation import NSNotificationCenter
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self, "applicationDidChangeScreenParameters:",
            NSApplicationDidChangeScreenParametersNotification, None)
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self, "audioWillTerminate:", NSApplicationWillTerminateNotification, None)
        from AppKit import NSWorkspaceWillSleepNotification, NSWorkspaceDidWakeNotification
        workspace = NSWorkspace.sharedWorkspace().notificationCenter()
        workspace.addObserver_selector_name_object_(self, "soundSleep:", NSWorkspaceWillSleepNotification, None)
        workspace.addObserver_selector_name_object_(self, "soundWake:", NSWorkspaceDidWakeNotification, None)
        # 位置校正控制器 (EDID 几何 B): 状态/备份/日志落 CFG_DIR; 助手路径不写死。
        # 位置修正以平板屏身份和应用开关为准，不依赖触摸接口的枚举顺序。
        self.edid = EDID.EDIDController(state_dir=CFG_DIR, log=log,
                                        helper=EDID.find_helper())
        # 插件可调用的受控设置接口（插件不直接碰 cfg / 私有对象）
        import ai_settings as AIS
        self.settings_api = AIS.AISettingsBridge(self, log=log)
        PLUG.set_host(self)
        self._build_status_item()
        self._build_menu()
        self._viz = None              # 触控可视化覆盖层 (懒建)
        # 构建 UI 前先固定外观：init 阶段 NSApp 可能还没继承系统深色，
        # 底色会按浅色烘焙，而文字用 labelColor 解析成白色 → 白底白字。
        _sync_system_appearance(self.cfg.get("appearance"))
        # 设置窗口: 菜单栏应用也有一个看得见的主界面(状态 / 分步权限引导 / 全部选项)
        self.win = UI.SettingsWindow.alloc().initWithApp_appName_version_(
            self, APP_NAME, APP_VERSION)
        self._onboarding = None       # 启动引导 (懒建)
        # Mac 端平滑滚动：HID 滚轮是量化步进，内置引擎做像素级插值。
        self.smoother = None
        try:
            self.smoother = SCROLL.ScrollSmoother(
                log, self._tablet_event, px=self.cfg["smooth_px"], connected=self._keyboard_connected,
                profile=self.cfg["smooth_profile"], speed=self.cfg["smooth_speed"])
            if (self.cfg.get("smooth_scroll") is True and not os.environ.get("DPTOUCH_SELFTEST_WINDOW")
                    and not os.environ.get("DPTOUCH_SELFTEST_PLUGIN")):
                self.smoother.start()
        except Exception as _e:
            log("平滑滚动初始化失败: %r" % (_e,))
        self._boot()
        if "--sound-settings" in sys.argv[1:] and self.win._onboarding is None:
            self.win.page = self.win._settings_page = "sound"
            self.win._relayout(animate=False)
            self.open_settings()
            self._sync_sound(inspect=True)
            log("打开声音设置")
        self._timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "tick:", None, True)
        return self

    @objc.python_method
    def _hold_instance_lock(self):
        """单实例闸门。

        开了开机自启之后「登录时自动拉起」和「自己手动打开」可能撞在一起, 两个实例
        各发一遍鼠标事件 = 点一下变两下。用 flock 钉一个锁文件; 进程死了锁自动释放,
        所以不会有「上次崩了以后再也起不来」的坑。无头自检要能和已装的 app 并存, 放行。
        """
        if os.environ.get("DPTOUCH_SELFTEST_MENU") or os.environ.get("DPTOUCH_SELFTEST_DISPLAY") \
                or os.environ.get("DPTOUCH_SELFTEST_AUTOSTART") or os.environ.get("DPTOUCH_SELFTEST_AX") \
                or os.environ.get("DPTOUCH_SELFTEST_TARGET") \
                or os.environ.get("DPTOUCH_SELFTEST_SCREEN") \
                or os.environ.get("DPTOUCH_SELFTEST_UPDATE") \
                or os.environ.get("DPTOUCH_SELFTEST_WINDOW") or os.environ.get("DPTOUCH_SELFTEST_PLUGIN"):
            return True
        try:
            import fcntl
            os.makedirs(CFG_DIR, exist_ok=True)
            self._lock_f = open(os.path.join(CFG_DIR, "instance.lock"), "w")
            fcntl.flock(self._lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._lock_f.write("%d\n" % os.getpid())
            self._lock_f.flush()
            return True
        except Exception as e:
            log("单实例闸门: %r" % (e,))
            return False

    @objc.python_method
    def _boot(self):
        log("=" * 60)
        log("%s %s 启动 (pid %d)" % (APP_NAME, APP_VERSION, os.getpid()))
        if os.environ.get("DPTOUCH_PLUGINS_DIR"):
            log("插件目录: %s（环境里的 DPTOUCH_PLUGINS_DIR=%s %s）"
                % (PLUG.plugins_dir(), os.environ["DPTOUCH_PLUGINS_DIR"],
                   "已采用" if PLUG.plugins_dir() == os.path.expanduser(os.environ["DPTOUCH_PLUGINS_DIR"])
                   else "已忽略，打包版正常启动用默认目录"))
        log("系统「自然滚动」= %s | 滚动方向翻转为 %s"
            % (E.system_natural_scrolling(), self.engine.b.scroll_flip))
        self._menu_open = False
        self._locker = LOCK.LockDecider()
        self._wake = WAKE.WakeKeeper(log=log)
        self._unlocker = UNLOCK.UnlockDecider()
        # 记下「开机这一刻」的权限: 之后权限从无到有时, 窗口要提示「重启才生效」
        # (TCC 判定是进程级的, 运行中被授权不会立刻对这个老进程生效)
        self._boot_ax = bool(self.engine.ax_trusted())
        self._boot_input = None          # engine.start() 之后才知道
        # 检查更新: 网络在后台线程, 主线程每秒那一拍取结果 (从别的线程碰 AppKit 是雷)
        self._upd_in = None              # 后台线程放结果的信箱: (kind, data)
        self._upd_busy = ""              # "" / "check" / "download"
        self._upd_manual = False         # 这次是用户手动点的? (只有手动才提示「已是最新」)
        self._upd_progress = None        # (已下载, 总字节) —— 菜单项标题显示进度
        self._upd_pending = None         # 查到的新版本, 等用户点「下载并安装」
        self._upd_started = time.time()
        # 插件下载和版本查询在后台执行，主线程显示结果并征求安装确认。
        self._plug_in = None             # (kind, data, pid)
        self._tool_in = None             # (tid, {ok, why, path}) 外部工具下载结果
        self._tool_busy = ""             # 正在下载的工具 id
        self._tool_progress = (0, 0)     # (done, total) 字节
        self._plug_busy = ""             # "" / "check" / "updates" / "install"
        self._plug_progress = None
        self._plug_mod = None            # 已加载的插件模块
        self._plug_ctl = None            # 插件控制器（键盘面板，兼容旧路径）
        self._plug_ctls = {}             # pid -> 控制器
        self._plug_pending = None        # 当前查询或安装的插件
        self._plug_versions = {}         # 最近手动查询的版本，仅供展示
        self.kb_item = None              # 状态栏键盘图标（装了插件才有）
        if not self._hold_instance_lock():
            log("已有另一个实例在跑, 本次退出 (两个实例会把每次点击发两遍)")
            try:
                sys.stdout.flush()
            except Exception:
                pass
            os._exit(0)      # 直接退: 此刻还没开 HID 也没建状态, 不需要走 AppKit 收尾
            return
        if os.environ.get("DPTOUCH_SELFTEST_AX"):
            # 无头自检: 权限弹窗这条路径只能在打包后的 app 里验(助手进程没有 TCC 权限,
            # 点不到 GUI 按钮)。用 prompt=False, 不弹窗、可重复跑。
            import hid_bridge as _H
            log("自检 ax_request_permission(False) -> %r"
                % _H.ax_request_permission(False))
            if not (os.environ.get("DPTOUCH_SELFTEST_AUTOSTART")
                    or os.environ.get("DPTOUCH_SELFTEST_MENU")):
                sys.stdout.flush()
                NSApplication.sharedApplication().terminate_(None)   # 别继续走: 会开 HID 抢已装的 app
                return
        _sp = os.environ.get("DPTOUCH_SELFTEST_PLUGIN")
        if _sp:
            # 无头自检: 在**打包后的 app** 里加载一个本地插件并建窗。
            # 动态插件用的是冻结包的解释器与模块表, 只有这里能验出缺 stdlib 模块。
            try:
                NSApplication.sharedApplication()
                _mod = PLUG.load(_sp)
                _ctl = _mod.create(log=log)
                _ctl.build()
                if PLUG.display_plugin(_sp):
                    from dptouch_ui_selftest import verify_preview_files
                    _details = verify_preview_files(_sp,_mod,_ctl)
                    print("PLUGIN CHECK %s %s" % (_sp,_details),flush=True)
                print("PLUGIN OK %s %r" % (_sp, _ctl.win.title()), flush=True)
                _ctl.close()
                _rc = 0
            except BaseException as _e:
                import traceback as _tb
                _tb.print_exc()
                print("PLUGIN FAIL %s: %r" % (_sp, _e), flush=True)
                _rc = 1
            sys.stdout.flush()
            os._exit(_rc)
        _sw = os.environ.get("DPTOUCH_SELFTEST_WINDOW")
        if _sw:
            # 无头自检: 设置窗口的**布局质检**。助手看不到像素, 只能把每个控件的
            # frame 和它自己那句文字用 AppKit 实测的宽度比一遍:
            # 越界 / 重叠 / 文字被切都会报出来。三条权限状态各渲一次。
            def _p(s):
                print(s, flush=True)          # 崩溃时没 flush 的 stdout 会整段丢

            def _fake_st(ax, running, rc, devs=()):
                return {"running": running, "rc": rc, "ax": ax, "devices": list(devs),
                        "events": 1234, "fwd": 0, "scroll": 34, "click": 12, "drag": 5,
                        "rclick": 2, "down": 0, "binds": HB.binds_from_cfg(self.cfg),
                        "flip": False, "error": ""}

            # Final injection boundaries for the WHOLE isolated hook, including
            # shared pen click/fire paths. No self-test may click the desktop.
            from unittest.mock import patch as _ui_patch
            from contextlib import ExitStack
            self._ui_injection_guards = ExitStack()
            for _boundary in ("CGEventPost", "CGEventPostToPid", "CGWarpMouseCursorPosition",
                              "CGEventSetIntegerValueField", "CGEventCreateMouseEvent"):
                if hasattr(HB.cg, _boundary):
                    self._ui_injection_guards.enter_context(_ui_patch.object(HB.cg, _boundary, return_value=None))
            from dptouch_ui_selftest import verify_native_controls
            verify_native_controls(self, _p)
            _dev = (("小米平板 9 Pro Max", 0x18D1, 0x2D05, True),)
            _ui_cfg = dict(self.cfg)
            _ui_enabled = self.enabled
            _ui_status = self.engine.status
            try:
                for _mode in ("native", "legacy", "pen_only"):
                    for _policy in ("auto", "native", "legacy"):
                        for _inactive in (None, "paused", "disconnected", "permission", "stopped", "input"):
                            _snapshot = dict(_fake_st(True, True, 0, _dev), selected_mode=_mode,
                                             touch_mode=_policy, touch_iface=_mode != "pen_only")
                            self.enabled = _inactive != "paused"
                            if _inactive == "disconnected": _snapshot["devices"] = []
                            if _inactive == "permission": _snapshot["ax"] = False
                            if _inactive == "stopped": _snapshot["running"] = False
                            if _inactive == "input": _snapshot["rc"] = -1
                            self.engine.status = lambda: dict(_snapshot)
                            self.win.page = "overview"
                            self.win._last_st = dict(_snapshot)
                            self.win._relayout(animate=False)
                            assert "wb_display" in self.win.c and "wb_touch" in self.win.c and "wb_pen" in self.win.c
                            _wb_vals = [self.win.c["wb_" + _k].value.stringValue()
                                        for _k in ("display", "touch", "pen")]
                            assert all(_wb_vals), _wb_vals
                            assert not UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                            self.win.page = "gestures"
                            self.win._relayout(animate=False)
                            assert self.win.c["mapping_title"].stringValue() == "触控笔"
                            if _mode == "native":
                                assert self.win.c["mapping_scope"].stringValue() == "手指手势由系统处理，以下设置仅影响笔"
                            assert all(self.win.c["bind_" + g].isEnabled() for g in HB.DEFAULT_BINDS)
                            assert self.win.c["nat"].isEnabled() == ("scroll" in HB.binds_from_cfg(self.cfg).values())
                            assert self.win.c["gain"].isEnabled() == self.win.c["nat"].isEnabled()
                            # Interface selection also controls pen-bearing HID
                            # matching; it is NOT a native finger gesture editor.
                            self.win.page = "touch"
                            self.win._relayout(animate=False)
                            assert self.win.c["enhanced"].isEnabled()
                            self.win.page = "gestures"
                            self.win._relayout(animate=False)
                            _visual_layout = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                            assert not _visual_layout, _visual_layout
                            assert self.cfg == _ui_cfg, "rendering clobbered config"
                # 插件与工具页: 插件卡片 + 外部工具卡片都要过布局质检
                self.win.page = "plugins"
                self.win._relayout(animate=False)
                _plug_layout = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                assert not _plug_layout, _plug_layout
                assert "mk_hyperconnect_dl" in self.win.c
                _market = self.win.c.get("market_scroll")
                assert _market is not None, "插件与工具列表应可纵向滚动"
                _doc = _market.documentView()
                _clip = _market.contentView()
                assert _market.hasVerticalScroller() and not _market.hasHorizontalScroller()
                assert not UI.check_layout(_doc), UI.check_layout(_doc)
                _labels = [v.stringValue() for v in _doc.subviews() if hasattr(v, "stringValue")]
                assert _labels.count("手写画布") == 1 and _labels.count("TouchCanvas") == 1
                assert _labels.count("压感书写、多页笔记、本地自动保存与 PNG/PDF 导出。") == 1
                _by_text = {v.stringValue(): v for v in _doc.subviews() if hasattr(v, "stringValue")}
                assert (_by_text["压感书写、多页笔记、本地自动保存与 PNG/PDF 导出。"].frame().origin.y
                        < _by_text["手写画布"].frame().origin.y), \
                    "功能介绍应在标题下一行"
                if PLUG.installed("touchcanvas") and PLUG.installed("aiworkshop"):
                    _canvas = self.win.c["mk_touchcanvas_main"].frame().origin
                    _workshop = self.win.c["mk_aiworkshop_main"].frame().origin
                    assert (-_canvas.y, _canvas.x) < (-_workshop.y, _workshop.x), \
                        "手写画布应按从上到下、同排从左到右的顺序排在 AI 许愿工坊之前"
                _last = self.win.c["mk_dpinwindow_rel"]
                assert _last.frame().origin.y < _clip.bounds().origin.y
                _doc.scrollRectToVisible_(_last.frame())
                assert _clip.bounds().origin.y <= _last.frame().origin.y
                _offset = _clip.bounds().origin.y
                self.win._relayout(animate=False)
                assert abs(self.win.c["market_scroll"].contentView().bounds().origin.y - _offset) < 1
                _p("插件与工具纵向滚动、末项可达、刷新保位通过")
                _icon = self.win._plugin_icon("touchcanvas")
                assert (_icon is not None and _icon.respondsToSelector_("action")
                        and str(_icon.action()) == "onPluginPreview:"), \
                    "手写画布卡片应使用真实界面预览图，而不是占位图标"
                if PLUG.installed("touchcanvas"):
                    _update = self.win.c["mk_touchcanvas_upd"]
                    assert _update.title() == "更新"
                    with _ui_patch.object(self, "actPluginUpdate_") as _update_action:
                        assert NSApplication.sharedApplication().sendAction_to_from_(
                            _update.action(), _update.target(), _update)
                        _update_action.assert_called_once_with("touchcanvas")
                    _p("TouchCanvas 更新按钮 AppKit 派发通过")
                # 运行与诊断 -> 启动引导（用户要求留一个重看入口）
                self.win.page = "runtime"
                self.win._relayout(animate=False)
                assert "onboarding" in self.win.c, "运行与诊断里应有启动引导入口"
                _onb = self.win.c["onboarding"]
                assert _onb.title() == "打开引导" and str(_onb.action()) == "onOnboarding:"
                with _ui_patch.object(self, "show_onboarding") as _show_onb:
                    assert NSApplication.sharedApplication().sendAction_to_from_(
                        _onb.action(), _onb.target(), _onb)
                    _show_onb.assert_called_once()
                _p("运行与诊断 -> 启动引导 入口派发通过")
                import dptouch_motion as _onb_motion
                with _ui_patch.object(_onb_motion, "reduce_motion", return_value=False):
                    _guide = self.win.open_onboarding()
                    for _index in range(4):
                        assert _guide.index == _index
                        _primary = _guide.c["primary"]
                        assert NSApplication.sharedApplication().sendAction_to_from_(
                            _primary.action(), _primary.target(), _primary)
                _content = self.win.win.contentView()
                assert self.win._onboarding is None and "onboarding" in self.win.c
                assert _content.alphaValue() == 1.0 and _content.subviews()
                assert load_cfg().get("onboarded") and load_cfg().get("onb_step") == 0
                _p("启动引导 -> 主窗口：完成当帧恢复界面，进度已保存")
                if getattr(sys, "frozen", False):
                    # 同一条助手启动路径，命令只做内部自检，不读写在线显示器。
                    _probe = self.edid._spawn(["selftest"])
                    try:
                        assert _probe.wait(timeout=5) == 0
                        assert "pass" in getattr(_probe, "_edid_lines").get(timeout=2)
                    finally:
                        if _probe.poll() is None:
                            _probe.terminate()
                            _probe.wait(timeout=2)
                        if _probe.stdin is not None:
                            _probe.stdin.close()
                    _p("打包版位置校正助手：启动自检通过")
                self.win.page = "gestures"       # 后面几段用 bind_tap, 切回来
                self.win._relayout(animate=False)
                # Real AppKit dispatch, not a direct Python action call.
                _snapshot.update(selected_mode="native", touch_mode="auto", ax=True, running=True, rc=0, devices=list(_dev))
                self.enabled = True
                self.win.refresh(force=True)
                def _preview_pixels(_view):
                    _rect = _view.bounds()
                    _rep = _view.bitmapImageRepForCachingDisplayInRect_(_rect)
                    _view.cacheDisplayInRect_toBitmapImageRep_(_rect, _rep)
                    return bytes(_rep.TIFFRepresentation())
                assert not any(k.startswith(("gesture_preview_", "result_")) for k in self.win.c)
                from AppKit import NSMenuItem as _NSMenuItem
                def _pick_bind(_g, _a):
                    _item = _NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("", "onBindPick:", "")
                    _item.setTarget_(self.win)
                    _item.setRepresentedObject_("%s|%s" % (_g, _a))
                    return NSApplication.sharedApplication().sendAction_to_from_(
                        _item.action(), _item.target(), _item)
                assert _pick_bind("tap", "double")
                assert HB.binds_from_cfg(self.cfg)["tap"] == "double"
                assert self.engine.b.bind["tap"] == "double"
                assert HB.binds_from_cfg(load_cfg())["tap"] == "double"
                assert self.win.c["bind_tap"].title() == HB.action_title("tap", "double")
                # Read-only previews must follow real native action dispatch.
                for _natural in ("on", "off", "system"):
                    _ctrl = self.win.c["nat"]
                    _ctrl.selectItemAtIndex_([k for k, _ in UI.NAT_LABELS].index(_natural))
                    assert NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                    _expected = _natural == "on" or (_natural == "system" and self.win._sys_natural())
                    assert self.win.c["scroll_preview"].data[0] == _expected
                for _g, _title, _options, _note in UI.BIND_ROWS:
                    for _i, _action in enumerate(_options):
                        _ctrl = self.win.c["bind_" + _g]
                        assert _pick_bind(_g, _action)
                        assert HB.binds_from_cfg(self.cfg)[_g] == _action
                        assert _ctrl.title() == HB.action_title(_g, _action)
                        assert not any(k.startswith(("gesture_preview_", "result_")) for k in self.win.c)
                self.reset_binds()
                from dptouch_engine import GAINS as _visual_gains
                for _i, (_gain, _label) in enumerate(_visual_gains):
                    _ctrl = self.win.c["gain"]
                    _ctrl.selectItemAtIndex_(_i)
                    assert NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                    assert self.win.c["scroll_preview"].data[1] == float(_gain)
                self.set_bind("tap", "double")
                for _key, _values in (("hold_ms", UI._HOLD_MS), ("rc_hold", UI._RC_HOLD)):
                    for _i, _ms in enumerate(_values):
                        _ctrl = self.win.adv.c[_key]
                        _ctrl.selectItemAtIndex_(_i)
                        assert NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                        assert self.win.adv.c["time_" + _key].data[0] == _ms
                        assert not UI.check_layout(self.win.adv.win.contentView(), UI.AW, UI.AH)
                _p("可视反馈 AppKit 派发: 手势图示/结果文本已移除，映射选择器保留；三种滚动方向、全部时长档位与数值时间线通过")
                _pen = E.Engine(log=lambda _: None)
                _pen.touch_iface = True
                _pen.update(touch_mode="native", bind_tap="double")
                with _ui_patch.object(HB.cg, "CGEventCreateMouseEvent", return_value=None) as _pen_events:
                    for _value in (1, 0):
                        _pen.feed(13, 0x42, _value, 0, 1, rid=3)
                    assert [c.args[1] for c in _pen_events.call_args_list] == [1, 2, 1, 2]
                _p("模式概览/映射作用域: 54 状态布局、原生保留笔编辑、兼容恢复、AppKit 保存、刷新零配置改写 通过")
            finally:
                self.engine.status = _ui_status
                self.enabled = _ui_enabled
                self.cfg = _ui_cfg
                self.engine.update(**self.cfg)
                save_cfg(self.cfg)
                self.win.page = "overview"
                self.win._last_st = None
                self.win._relayout(animate=False)
            for _tag, _st_ in (("权限不齐", _fake_st(False, False, -536870174)),
                               ("只缺输入监控", _fake_st(True, False, -536870174)),
                               ("权限就绪", _fake_st(True, True, 0, _dev))):
                _p("=== 设置窗口: %s ===" % _tag)
                self.win.refresh(_st_, force=True)
                UI.dump_layout(self.win.win.contentView())
                _probs = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                _probs += UI.check_layout(self.win.adv.win.contentView(), UI.AW, UI.AH)
                _p("布局检查: %s" % ("全部通过" if not _probs else "%d 处问题" % len(_probs)))
                _p("  窗口高度: 布局算出 %g / 窗口实际 %s | 判定 done=%s running=%s"
                   % (self.win._H, self.win.win.contentView().frame(),
                      self.win._laid_perm_done,
                      (self.win._last_st or {}).get("running")))
                for _pr in _probs:
                    _p("  !! %s" % _pr)
                _p("头部状态行: %r" % (self.win.c["conn"].stringValue()
                                     if "conn" in self.win.c else "(连接状态已并入底部状态条)"))
                if "counters" in self.win.c:
                    _p("计数行:     %r" % self.win.c["counters"].stringValue())
                else:
                    _p("计数行:     (默认收起, 点右上「详情」展开)")
                _p("工作台设备: %r" % self.win.c["wb_pad"].stringValue()
                   if "wb_pad" in self.win.c else "(非设备页)")
                if "prefs_perm_ax_status" in self.win.c:
                    _p("权限摘要:   %r / %r" % (
                        self.win.c["prefs_perm_ax_status"].stringValue(),
                        self.win.c["prefs_perm_input_status"].stringValue()))
                    _p("重启提示:   %r visible=%s" % (self.win.c["prefs_perm_hint"].stringValue(),
                                                      not self.win.c["prefs_perm_relaunch"].isHidden()))
            # 「详情」展开后的排版也过一遍: 用户真会点它, 卡片会变高, 得确认不越界
            _p("=== 「详情」展开后的排版 ===")
            self.win._details = True
            self.win._relayout()
            self.win.refresh(_fake_st(True, True, 0, _dev), force=True)
            _probs = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
            _p("  展开后布局检查: %s" % ("全部通过" if not _probs else "%d 处问题" % len(_probs)))
            for _pr in _probs:
                _p("  !! %s" % _pr)
            _p("  计数行: %r" % (self.win.c["counters"].stringValue()
                                 if "counters" in self.win.c else "(没有计数行!)"))
            self.win._details = False
            self.win._relayout()
            _p("=== 增强模式开关（默认 auto = 两种数据格式都认）===")
            self.win.page = "touch"             # 接口开关在「手指触控」页
            self.win._relayout(animate=False)
            _keep_mode = self.cfg.get("input_mode")
            for _m in ("auto", "pen"):
                self.cfg["input_mode"] = _m
                self.win.refresh(_fake_st(True, True, 0, _dev), force=True)
                _hint = self.win.c.get("enhanced_hint")
                _p("  input_mode=%-4s -> 开关=%s  说明=%r"
                   % (_m, "开" if self.win.c["enhanced"].state() else "关",
                      _hint.stringValue() if _hint is not None
                      else self.win._enhanced_hint(self)))
            self.cfg["input_mode"] = _keep_mode
            self.win.page = "gestures"          # (下面几段都要读手势下拉)
            self.win._relayout(animate=False)
            _probs = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
            _p("  两种状态下布局检查: %s"
               % ("全部通过" if not _probs else "%d 处问题" % len(_probs)))
            for _pr in _probs:
                _p("  !! %s" % _pr)

            _p("=== 按键绑定表 (唯一出处 hid_bridge.BIND_GESTURES) ===")
            for _g, _t, _opts, _d in HB.BIND_GESTURES:
                _p("  %-6s 默认=%-8s 可绑: %s"
                   % (_t, HB.action_title(_g, _d),
                      " / ".join(HB.action_title(_g, a) for a in _opts)))
            _p("  当前绑定: %s" % HB.binds_from_cfg(self.cfg))
            _p("=== 老配置迁移 (升级后手感不变) ===")
            for _leg in ({"mode": "scroll", "hold_drag": True, "rc_hold_ms": 800},
                         {"mode": "select"},
                         {"mode": "scroll", "hold_drag": False, "rc_hold_ms": 0}):
                _p("  %-58s -> %s" % (str(_leg), HB.binds_from_cfg(_leg)))
            _p("=== 高级选项窗口 (独立小窗) ===")
            self.win.adv.refresh(force=True)
            UI.dump_layout(self.win.adv.win.contentView())
            _ap = UI.check_layout(self.win.adv.win.contentView(), UI.AW, UI.AH)
            _p("布局检查: %s" % ("全部通过" if not _ap else "%d 处问题" % len(_ap)))
            for _pr in _ap:
                _p("  !! %s" % _pr)
            _p("=== 按键绑定: 下拉 -> app -> engine -> Bridge 全链路 ===")
            _save_binds = globals()["save_cfg"]
            globals()["save_cfg"] = lambda cfg: None      # 别真写进用户配置
            try:
                _before = dict(HB.binds_from_cfg(self.cfg))
                self.set_bind("tap", "double")
                self.set_bind("swipe", "drag")
                self.win.refresh(force=True)
                _p("  改后 cfg      : %s" % HB.binds_from_cfg(self.cfg))
                _p("  下拉选中的项  : 轻点=%r 快速滑动=%r"
                   % (self.win.c["bind_tap"].title(),
                      self.win.c["bind_swipe"].title()))
                _p("  Bridge 实际生效: %s" % (self.engine.b.bind,))
                _p("  滚动方向可用  : %s (没有手势绑滚动 -> 应为 False)"
                   % bool(self.win.c["nat"].isEnabled()))
                _p("  滚动禁用提示  : %r (没有手势绑滚动时给悬停提示)"
                   % (self.win.c["nat"].toolTip() or ""))
                self.reset_binds()
                self.win.refresh(force=True)
                _ok = (HB.binds_from_cfg(self.cfg) == dict(HB.DEFAULT_BINDS)
                       and self.engine.b.bind == dict(HB.DEFAULT_BINDS)
                       and self.win.c["bind_tap"].title()
                       == HB.action_title("tap", HB.DEFAULT_BINDS["tap"]))
                _p("  恢复默认后    : cfg=%s 下拉=%r -> %s"
                   % (HB.binds_from_cfg(self.cfg),
                      self.win.c["bind_tap"].title(),
                      "通过" if _ok else "不通过"))
                # 新动作「切换屏幕」必须在每个手势的下拉里真选得到, 选了还要一路传到
                # Bridge (下拉 -> app -> engine -> Bridge), 光在表里加了不算数
                _miss = []
                for _g2, _t2, _o2, _d2 in HB.BIND_GESTURES:
                    _items = [HB.action_title(_g2, _a2) for _a2 in HB.gesture_actions(_g2)]
                    _p("  下拉 %s: %s" % (_t2, " / ".join(_items)))
                    if "切换屏幕" not in _items:
                        _miss.append(_t2)
                self.set_bind("hold", "screen")
                self.win.refresh(force=True)          # set_bind 只管状态, 界面靠这一下同步
                _p("  停住不动=切换屏幕 -> 下拉=%r Bridge=%r"
                   % (self.win.c["bind_hold"].title(),
                      self.engine.b.bind.get("hold")))
                _sok = (not _miss
                        and self.win.c["bind_hold"].title()
                        == HB.action_title("hold", "screen")
                        and self.engine.b.bind.get("hold") == "screen")
                _p("  切换屏幕可选  : %s%s" % ("通过" if _sok else "不通过",
                                             "" if not _miss else " 缺: %s" % _miss))
                for _g, _a in _before.items():
                    self.set_bind(_g, _a)                 # 还原成用户原来那份
                self.win.refresh(force=True)
            finally:
                globals()["save_cfg"] = _save_binds
            # 同一个坑在窗口里也会静默失效 (setAction_/setTarget_ 配错 -> 点了没反应、还不报错),
            # 所以每个控件的动作都当场问一次 ObjC: "这个选择器你真的认识吗?"
            _p("=== 控件动作审计 (每个动作都必须是真选择器) ===")
            _wbad, _wn = [], 0
            for _won, _wo in (("设置窗口", self.win), ("高级选项", self.win.adv)):
                for _k, _ctl in sorted(getattr(_wo, "c", {}).items()):
                    try:
                        _a = _ctl.action()
                    except Exception:
                        continue
                    if not _a:
                        continue
                    _a = str(_a)
                    _t = _ctl.target()
                    _wn += 1
                    if _t is not None:
                        _ok = bool(_t.respondsToSelector_(_a.encode()))
                    else:
                        _ok = any(_x.respondsToSelector_(_a.encode())
                                  for _x in (self, self.win, self.win.adv))
                    if not _ok:
                        _wbad.append((_won, _k, _a))
                        _p("  !! %s / %s (%s) action=%r 派发不到"
                           % (_won, _k, type(_ctl).__name__, _a))
                    elif _a.endswith("_:"):
                        _p("  ~ %s / %s (%s) action=%r 带下划线, 可疑"
                           % (_won, _k, type(_ctl).__name__, _a))
            _p("  有动作的控件 %d 个, 派发不到的 %d 个" % (_wn, len(_wbad)))
            _p("=== 权限分步模型 ===")
            for _ax, _in in ((False, False), (True, False), (True, True)):
                _p("ax=%-5s 输入监控=%-5s -> %s | %s"
                   % (_ax, _in, UI.perm_summary(_ax, _in)[0],
                      " / ".join("%s=%s" % (s["title"], s["state"])
                                 for s in UI.perm_steps(_ax, _in))))
            _p("=== 「重启才生效」判定 (开机时 ax=%s input=%s) ==="
               % (self._boot_ax, self._boot_input))
            for _now in ((False, False), (True, False), (True, True)):
                _p("  现在 %s -> %s" % (_now, UI.needs_relaunch(
                    self._boot_ax, self._boot_input, *_now)))
            # --- 首启引导自检: 用户吐槽"初始化的权限索取有点暴力" ---
            # 要证明四件事: (1) 只打开我们自己的窗口; (2) 绝不自己弹系统设置/系统授权框;
            #              (3) 只引导一次 —— 开了开机自启以后每次登录都弹窗会烦人;
            #              (4) 自检过程不写脏真配置。
            _calls = []
            _noguide = os.environ.pop("DPTOUCH_NO_GUIDE", None)   # 自检要真走引导逻辑
            _open_real, _save_real = self.open_settings, globals()["save_cfg"]
            _prefs_real = globals()["open_prefs"]
            _onb_real = self.cfg.get("onboarded")
            _guide_real = self.show_onboarding
            self.open_settings = lambda: _calls.append("窗口")
            self.show_onboarding = lambda *a, **k: _calls.append("引导") or None
            globals()["save_cfg"] = lambda cfg: None          # 别真写进用户配置
            globals()["open_prefs"] = \
                lambda urls: _calls.append("系统设置:%s" % (urls[0][:30],))
            try:
                self.cfg["onboarded"] = False
                self._first_run_guide(-536870174)
                _first = list(_calls)
                _calls = []
                self._first_run_guide(-536870174)             # 第二次: 不该再弹
                _second = list(_calls)
                _calls = []
                self.cfg["onboarded"] = True
                self._first_run_guide(0)                      # 权限齐了: 什么都不做
                _third = list(_calls)
            finally:
                self.open_settings, globals()["save_cfg"] = _open_real, _save_real
                self.show_onboarding = _guide_real
                globals()["open_prefs"] = _prefs_real
                self.cfg["onboarded"] = _onb_real
                if _noguide is not None:
                    os.environ["DPTOUCH_NO_GUIDE"] = _noguide
            _p("=== 首启引导 ===")
            _p("  第一次(权限不齐) -> 动作 %s" % (_first or ["无"]))
            _p("  第二次(同一会话) -> 动作 %s" % (_second or ["无"]))
            _p("  权限已齐         -> 动作 %s" % (_third or ["无"]))
            _p("  自检: %s" % ("通过" if (_first == ["引导"] and _second == ["引导"]
                                         and _third == ["窗口"]) else "不通过"))
            assert _first == ["引导"] and _second == ["引导"] and _third == ["窗口"], \
                (_first, _second, _third)
            _p("=== 重启命令 (「立即重启」会跑的那条) ===")
            _p("  %s" % (self.relaunch_cmd() or "(空)"))
            _p("=== 界面文案里的括号 (用户嫌多) ===")
            _bad = []
            _all = list(self.win.c.items()) + [("高级·%s" % _k, _v)
                                               for _k, _v in self.win.adv.c.items()]
            for _k, _v in _all:
                try:
                    _t = _v.title() if _v.__class__.__name__ == "NSButton" \
                        else (_v.stringValue() or "")
                except Exception:
                    _t = ""
                if "（" in _t or "(" in _t:
                    _bad.append("%s=%s" % (_k, _t))
            _p("  " + ("；".join(sorted(_bad)) if _bad else "一处都没有"))
            assert [p[0] for p in UI.PAGES] == [
                "overview", "plugins", "general", "appearance", "display", "sound",
                "touch", "gestures", "keyboard", "permissions", "runtime"]
            assert self.win.win.isOpaque(), "native titlebar requires opaque window backing"
            assert self.win.win.backgroundColor().alphaComponent() == 1
            assert not self.win.win.titlebarAppearsTransparent()
            UI.audit_native_titlebar(self.win.win, _p)
            for _reduced in (False, True):
                with _ui_patch.object(UI, "_reduce_transparency", return_value=_reduced):
                    self.win.refresh(force=True)
                    assert self.win._nav_reduced == _reduced
                    assert not UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
            _p("导航: 标准标题栏 + 应用内三段导航 · 两层布局均通过")
            # 顶部目的地与设置分类都走真 AppKit 派发, 不是直接调 Python。
            for _tab, _dest in (("tab_device", "overview"), ("tab_extensions", "plugins"),
                                ("tab_settings", "general")):
                _b = self.win.c[_tab]
                assert _b.keyEquivalent() in ("1", "2", "3")
                assert NSApplication.sharedApplication().sendAction_to_from_(_b.action(), _b.target(), _b)
                assert self.win.page == _dest, (self.win.page, _dest)
            for _key in ("appearance", "display", "sound", "touch", "gestures", "keyboard", "permissions", "runtime"):
                _b = self.win.c["nav_" + _key]
                assert NSApplication.sharedApplication().sendAction_to_from_(_b.action(), _b.target(), _b)
                assert self.win.page == _key
                assert not UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
            _p("顶部三段导航 + 设置分类: AppKit 派发与布局通过")
            self.win.page = "overview"
            self.win._relayout(animate=False)
            self.win.refresh(force=True)
            _p("=== 全部页面布局审计 (固定窗口 980x700, 新控件不得撑大) ===")
            for _pg in [p[0] for p in UI.PAGES]:
                self.win.page = _pg
                self.win._relayout(animate=False)
                self.win.refresh(_fake_st(True, True, 0, _dev), force=True)
                _probs = UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                _h_ok = abs(self.win._H - UI.H) < 1
                _p("  %-9s: %s | 窗口高度 %g (固定 %g)%s"
                   % (_pg, "通过" if not _probs and _h_ok else "%d 处问题" % len(_probs),
                      self.win._H, UI.H, "" if _h_ok else " !! 窗口被撑大了"))
                for _pr in _probs[:6]:
                    _p("      !! %s" % _pr)
                assert not _probs and _h_ok, (_pg, _probs, self.win._H)
                def _visible_texts(_view):
                    if _view.isHidden(): return []
                    _texts = []
                    if isinstance(_view, UI.NSTextField): _texts.append(str(_view.stringValue()))
                    if isinstance(_view, UI.NSButton) and not isinstance(_view, UI.NSPopUpButton): _texts.append(str(_view.title()))
                    for _child in _view.subviews(): _texts.extend(_visible_texts(_child))
                    return _texts
                _visible = _visible_texts(self.win.win.contentView())
                assert sum(_text.count("MIT License") for _text in _visible) == 1, (_pg, _visible)
                assert sum(("v" + APP_VERSION) in _text for _text in _visible) == 1, (_pg, _visible)
                if _pg == "overview":
                    assert all(k in self.win.c for k in ("wb_display", "wb_touch", "wb_pen", "wb_note"))
                    assert all(self.win.c["wb_" + k].value.stringValue()
                               for k in ("display", "touch", "pen"))
                if _pg == "permissions":
                    assert "prefs_perm_ax_status" in self.win.c
                if _pg == "sound":
                    assert "dp_mic_auto" in self.win.c and self.sound._driver is None
                    assert not self.win.c["sound_swap"].isEnabled()
                    assert self.win.c["sound_sides"].stringValue()
                    assert "sound_measure" not in self.win.c and "sound_once" not in self.win.c
                    assert self.win.c["sound_modes"].segmentCount() == 4
                    for expanded in (True, False):
                        details = self.win.c["sound_details"]
                        assert NSApplication.sharedApplication().sendAction_to_from_(
                            details.action(), details.target(), details)
                        assert ("sound_ms" in self.win.c) == expanded
                        assert not UI.check_layout(self.win.c["settings_scroll"].documentView())
                if _pg == "gestures":
                    assert "prefs_pen_nav" in self.win.c and "prefs_pen_pro" in self.win.c
                if _pg == "gestures":
                    assert not any(k.startswith(("gesture_preview_", "result_")) for k in self.win.c)
                    assert not any(t.startswith("结果 →") or t in ("left", "scroll", "drag", "right") for t in _visible)
                    assert all("bind_" + g in self.win.c for g, *_ in UI.BIND_ROWS)
                    assert "scroll_preview" in self.win.c
                self.win._relayout(animate=False)
                if _pg == "display":
                    from unittest.mock import patch as _test_patch
                    assert all(k in self.win.c for k in ("disp", "disp_dev", "disp_hint", "target"))
                    assert "touch_mode" not in self.win.c
                    _target = self.win.c["target"]
                    _target.selectItemAtIndex_(0)
                    with _test_patch.object(type(self), "set_target") as _set_target:
                        assert NSApplication.sharedApplication().sendAction_to_from_(_target.action(), _target.target(), _target)
                        _set_target.assert_called_once_with(self._tgt_opts[0][0])
                    _visual_cfg = dict(self.cfg)
                    _screens = [dict(id=701, name="离线测试屏 A", main=True, builtin=True,
                                     bounds=(0, 0, 1920, 1080), logical=(1920, 1080), match=""),
                                dict(id=702, name="离线测试屏 B", main=False, builtin=False,
                                     bounds=(1920, 0, 1280, 800), logical=(1280, 800), match="")]
                    with _test_patch.object(DP, "displays", return_value=_screens), \
                         _test_patch.object(self.edid, "tick"), _test_patch.object(self.edid, "reconfigure"), \
                         _test_patch.object(self.edid, "set_desired"):
                        for _did in (701, 702):
                            self.win.refresh(force=True)
                            _choices = list(self.target_choices())
                            _target = self.win.c["target"]
                            _target.selectItemAtIndex_([str(k) for k, _ in _choices].index(str(_did)))
                            assert NSApplication.sharedApplication().sendAction_to_from_(_target.action(), _target.target(), _target)
                            assert self.win.c["monitor_preview"].data[1] == _did
                            assert self.engine.target["id"] == _did
                        # Disconnection removes the missing monitor, and shows the
                        # engine's real fallback rather than an invented online target.
                        _screens.pop()
                        self.engine._sync_target()
                        self.win.refresh(force=True)
                        assert self.win.c["monitor_preview"].data[1] == 701
                        assert len(self.win.c["monitor_preview"].data[0]) == 1
                        assert "不在线" in self.win.c["target_note"].stringValue()
                        _screens.clear()
                        self.engine._sync_target()
                        self.win.refresh(force=True)
                        assert self.win.c["monitor_preview"].data == ([], None)
                    self.cfg = _visual_cfg
                    self.engine.update(**self.cfg)
                    save_cfg(self.cfg)
                    _p("    显示可视反馈: AppKit 目标切换 A/B、高亮实际解析屏、断开回退及零屏通过 · 离线 fixture")
                if _pg == "runtime":
                    _was_debug = bool(self.cfg["debug_log"])
                    _ctrl = self.win.c["debug"]
                    for _on in (not _was_debug, _was_debug):
                        _ctrl.setState_(int(_on))
                        assert NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                        assert self.win.c["state_debug"].data[0] == _on
                    _p("    常规可视反馈: AppKit 日志开关状态徽标变化通过 · 自启仅查询未注册")
                if _pg == "touch":
                    assert "disp" not in self.win.c and "target" not in self.win.c
                # 手指触控页: 触控选路与接口开关, 不再承载显示器/位置修正。
                if _pg == "touch":
                    for _k in ("touch_mode", "touch_actual", "touch_reason", "enhanced",
                               "disp_settings_btn"):
                        _p("    手指触控页控件 %-16s: %s" % (_k, "在" if _k in self.win.c else "缺失!"))
                        assert _k in self.win.c, _k
                        _control = self.win.c[_k]
                        if hasattr(_control, "action") and _control.action():
                            assert _control.target().respondsToSelector_(_control.action()), _k
                    from AppKit import NSSegmentedControl
                    assert isinstance(self.win.c["touch_mode"], NSSegmentedControl)
                    assert self.win.c["touch_mode"].segmentCount() == 3
                    _p("    原生三选一触控选路与接口开关: 通过")
                if _pg == "touch":
                    _probe = E.Engine(log=lambda _: None)
                    with _test_patch("platform.mac_ver", return_value=("27.3", (), "")), \
                         _test_patch.object(HB.cg, "CGEventCreateMouseEvent", return_value=None) as _posts, \
                         _test_patch.object(HB.cg, "CGEventPost"), _test_patch.object(HB.cg, "CGEventSetIntegerValueField"), \
                         _test_patch.object(_probe.b, "scroll_px"), _test_patch.object(_probe.b, "pinch_native"):
                        for _ in range(2):
                            for _page, _usage, _value in ((1, 0x31, 400), (1, 0x30, 600), (13, 0x42, 1), (13, 0x42, 0)):
                                _probe.feed(_page, _usage, _value, 0, 1000, rid=1)
                        assert _probe.status()["selected_mode"] == "native" and not _posts.called
                        for _value in (1, 0):
                            _probe.feed(13, 0x42, _value, 0, 1, rid=3)
                        assert {1, 2}.issubset({_call.args[1] for _call in _posts.call_args_list})
                        _p("    冻结/源码真实 Engine.feed: 首帧前自动原生、两轮手指零合成、笔 down/up 保留")
                    # Real AppKit target/action -> policy -> Engine -> persisted JSON.
                    # EDID calls are intercepted: never alter the live display.
                    _policy_cfg = dict(self.cfg)
                    _policy_engine_cfg = dict(self.engine.cfg)
                    _policy_iface = self.engine.touch_iface
                    with _test_patch.object(self.edid, "tick"), _test_patch.object(self.edid, "reconfigure"), \
                         _test_patch.object(self.edid, "set_desired") as _desired:
                        for _version in ("27.2", "27.3"):
                            for _iface in (False, True):
                                for _index, _policy in enumerate(("auto", "native", "legacy")):
                                    self.engine.touch_iface = _iface
                                    self.engine.update()
                                    with _test_patch("platform.mac_ver", return_value=(_version, (), "")), \
                                         _test_patch.object(type(self.win), "_confirm_legacy_touch", return_value=True):
                                        _ctrl = self.win.c["touch_mode"]
                                        _ctrl.selectItemAtIndex_(_index)
                                        assert NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                                        assert self.cfg["touch_mode"] == _policy
                                        assert load_cfg()["touch_mode"] == _policy
                                        _ms = self.engine.status()
                                        from dptouch_mode import resolve as _resolve_policy
                                        assert _ms["selected_mode"] == _resolve_policy(_policy, _iface, _version, True)["selected_mode"]
                                        assert _desired.call_args.args[1] == bool(_iface and _ms["native_touch"])
                                        self.win.refresh(force=True)
                                        assert self.win.c["route_preview"].data[0] == _ms["selected_mode"]
                                        assert not UI.check_layout(self.win.win.contentView(), UI.W, self.win._H)
                                        _p("    策略 AppKit: OS=%s touch=%s policy=%s actual=%s reason=%s" % (_version, _iface, _policy, _ms["selected_mode"], self.win.c["touch_reason"].stringValue()))
                        with _test_patch("platform.mac_ver", return_value=("27.3", (), "")), \
                             _test_patch.object(type(self.win), "_confirm_legacy_touch", return_value=False):
                            self.set_touch_mode("auto")
                            _ctrl = self.win.c["touch_mode"]
                            _ctrl.selectItemAtIndex_(2)
                            NSApplication.sharedApplication().sendAction_to_from_(_ctrl.action(), _ctrl.target(), _ctrl)
                            assert self.cfg["touch_mode"] == "auto" and _ctrl.indexOfSelectedItem() == 0
                            _p("    高级兼容模拟取消确认: 保持自动，未绕过警告")
                    self.cfg = _policy_cfg
                    self.engine.touch_iface = _policy_iface
                    self.engine.update(**_policy_engine_cfg)
                    save_cfg(self.cfg)
                    assert "calibrate" not in self.win.c
            self.win.page = "overview"
            self.win._relayout(animate=False)      # 收尾: 回到默认页
            if _sw == "exit" or _sw == "show" or _sw.startswith("shot"):
                if _sw != "exit":
                    from AppKit import NSAppearance
                    _appearance = os.environ.get("DPTOUCH_SHOT_APPEARANCE", "")
                    if _appearance in ("light", "dark"):
                        NSApplication.sharedApplication().setAppearance_(NSAppearance.appearanceNamed_(
                            "NSAppearanceNameAqua" if _appearance == "light" else "NSAppearanceNameDarkAqua"))
                    if os.environ.get("DPTOUCH_SHOT_REDUCED") == "1":
                        self._ui_injection_guards.enter_context(_ui_patch.object(UI, "_reduce_transparency", return_value=True))
                        self.win._relayout(animate=False)
                    _p("截图导航材质: %s" % self.win._nav_material)
                    # 真把窗口显示出来一次 (证明"界面能弹出来"), 读到状态就立刻收起
                    self.win.show()
                    _p("显示自检: isVisible=%s frame=%s"
                       % (bool(self.win.win.isVisible()), self.win.win.frame()))
                    # 出图用: 想拍「权限已完成」那一版就带上 DPTOUCH_SHOT_DONE=1。
                    # 必须放在 show() 之后 —— show() 会按引擎真实状态刷一遍, 先喂会被它覆盖。
                    if os.environ.get("DPTOUCH_SHOT_DONE"):
                        try:
                            _fake = _fake_st(True, True, 0, _dev)
                            # Representative screenshot fixture only; no hardware claim.
                            _fake.update(selected_mode="native", touch_mode="auto", touch_iface=True,
                                         native_touch=True, mode_reason="截图示例 · 自动选择原生触控")
                            # 连引擎的状态一起钉住: 否则每次刷新的递归都会去问真实引擎
                            # (自检里引擎没跑), 假状态刚喂进去就被顶回来。
                            self.engine.status = lambda: dict(_fake)
                            self.win._last_st = dict(_fake)     # _layout 的判定读的是这一份
                            if os.environ.get("DPTOUCH_SHOT_PRO") == "1":
                                self.cfg["pro_pen"] = True
                                _fake["pro_pen_ready"] = os.environ.get(
                                    "DPTOUCH_SHOT_PRO_READY", "1") == "1"
                            self.win.page = os.environ.get("DPTOUCH_SHOT_PAGE", "overview")
                            self.win._relayout(animate=False)   # 出图要确定尺寸, 不走动画
                            # show() 之前那次重排的动画可能还在跑, 收尾时会把我刚钉的尺寸
                            # 覆盖回去 -> 等它跑完再钉一次, 出图才是确定的那一版。
                            NSRunLoop.currentRunLoop().runUntilDate_(
                                NSDate.dateWithTimeIntervalSinceNow_(0.4))
                            self.win._relayout(animate=False)
                            _p("出图状态: 已喂「权限就绪」(布局算出 %g, 窗口内容 %s)"
                               % (self.win._H, self.win.win.contentView().frame()))
                        except Exception as _e:
                            _p("出图喂状态失败: %r" % (_e,))
                    if _sw.startswith("shot"):
                        # 把窗口内容离屏渲染成 PNG (给 README/文档配图用)。
                        # 走 AppKit 自己渲染, 所以要不了「屏幕录制」权限, 也不会
                        # 拍到桌面背景 —— 拍出来就是这一个窗口本身。
                        _path = _sw.split(":", 1)[1]
                        # 不激活的话红黄绿三个按钮是灰的, 出图看着像"窗口没被选中"
                        try:
                            self.win.win.makeKeyAndOrderFront_(None)
                            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
                        except Exception:
                            pass
                        NSRunLoop.currentRunLoop().runUntilDate_(
                            NSDate.dateWithTimeIntervalSinceNow_(0.8))
                        _shot_window = self.win.win
                        if os.environ.get("DPTOUCH_SHOT_PAGE") == "onboarding":
                            # 引导是整窗覆盖层: 冻结包里也能证明它能排四页
                            _onb = self.show_onboarding()
                            _onb.index = max(0, min(3, int(os.environ.get(
                                "DPTOUCH_SHOT_ONB_STEP", "0") or 0)))
                            self.win._relayout(animate=False)
                            # 品牌动画要跑完才看得出最终版式；需要时手动延长等待
                            _wait = float(os.environ.get("DPTOUCH_ONB_WAIT", "0") or 0)
                            NSRunLoop.currentRunLoop().runUntilDate_(
                                NSDate.dateWithTimeIntervalSinceNow_(max(0.2, _wait)))
                            _p("启动引导出图: 第 %d 步 (等 %.2fs, 舞台 t=%.0fms)"
                               % (_onb.index + 1, max(0.2, _wait),
                                  getattr(getattr(_onb, "_stage", None), "t_ms", -1)))
                        if os.environ.get("DPTOUCH_SHOT_ADVANCED") == "1":
                            self.win.adv.show()
                            _shot_window = self.win.adv.win
                            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.2))
                        if os.environ.get("DPTOUCH_SHOT_MODE_PANEL") == "1":
                            from unittest.mock import patch as _mode_patch
                            self._disp_tgt = dict(id=999, name="离线 fixture 平板屏")
                            self._disp_opts = [dict(w=1704,h=1136,pw=3408,ph=2272,hz=60,hidpi=True),
                                               dict(w=1280,h=800,pw=2560,ph=1600,hz=60,hidpi=True)]
                            with _mode_patch.object(DP, "current", return_value=dict(self._disp_opts[0])), \
                                 _mode_patch.object(DP, "panel_native", return_value=(3408,2272)):
                                self.win._sync_display()
                                self.win.mode_panel.setTitle_("更改分辨率 · 离线 fixture")
                                self.win.mode_panel.makeKeyAndOrderFront_(None)
                                self.win.c["disp"].selectItemAtIndex_(1)
                                self.win.onModeSelection_(self.win.c["disp"])
                            _shot_window = self.win.mode_panel
                            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.2))
                        _cv = _shot_window.contentView()
                        # ★给 README 出图: 连标题栏一起拍, 看起来才像"一个真窗口",
                        # 而不是飘在灰底上的一块内容。主题框 (contentView 的父视图) 自己会
                        # 画标题栏和红绿灯; 拿不到就退回只拍内容视图。
                        _fr = _cv.superview() or _cv
                        _rec_cv = _cv.bounds()
                        _rec = _fr.bounds()
                        # (a) 先把背景铺一层窗口背景色 —— 视图自己不画背景,
                        #     不然渲染出来底色是透明的 (看起来像黑底)
                        _rep = _fr.bitmapImageRepForCachingDisplayInRect_(_rec)
                        _bgc = _shot_window.backgroundColor()
                        if _bgc is not None:
                            _g = NSGraphicsContext.graphicsContextWithBitmapImageRep_(_rep)
                            NSGraphicsContext.saveGraphicsState()
                            NSGraphicsContext.setCurrentContext_(_g)
                            _bgc.setFill()
                            # 用像素尺寸铺满 (这个 context 的坐标系是像素)
                            NSBezierPath.fillRect_(
                                NSMakeRect(0, 0, _rep.pixelsWide(), _rep.pixelsHigh()))
                            NSGraphicsContext.restoreGraphicsState()
                        _fr.cacheDisplayInRect_toBitmapImageRep_(_rec, _rep)
                        # (a2) 窗口在屏幕上本来是圆角的, 离屏 cacheDisplay 出来是方的 ->
                        #      这里按系统半径把四角裁掉, README 配图才不像"贴在灰底上的方块"
                        try:
                            _pw, _ph = _rep.pixelsWide(), _rep.pixelsHigh()
                            _round = NSBitmapImageRep.alloc(
                            ).initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
                                None, _pw, _ph, 8, 4, True, False,
                                NSDeviceRGBColorSpace, 0, 0)
                            _gc = NSGraphicsContext.graphicsContextWithBitmapImageRep_(_round)
                            NSGraphicsContext.saveGraphicsState()
                            NSGraphicsContext.setCurrentContext_(_gc)
                            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                                NSMakeRect(0, 0, _pw, _ph), 20.0, 20.0).addClip()
                            _srci = NSImage.alloc().initWithSize_(NSMakeSize(_pw, _ph))
                            _srci.addRepresentation_(_rep)
                            _srci.drawAtPoint_fromRect_operation_fraction_(
                                NSMakePoint(0, 0), NSZeroRect,
                                NSCompositingOperationSourceOver, 1.0)
                            NSGraphicsContext.restoreGraphicsState()
                            _rep = _round
                        except Exception as _e:
                            _p("圆角裁切: 跳过 (%s)" % _e)
                        _dat = _rep.representationUsingType_properties_(
                            NSBitmapImageFileTypePNG, {})
                        _ok = bool(_dat.writeToFile_atomically_(_path, True))
                        _p("截图自检: ok=%s -> %s | %d×%d | %d 字节"
                           % (_ok, _path, _rep.pixelsWide(), _rep.pixelsHigh(),
                              len(_dat)))
                        # (b) 同一时刻再导一份 PDF (矢量, 文字必在), 便于比对/放大
                        try:
                            _pdf = _shot_window.dataWithPDFInsideRect_(_rec_cv)
                            _pok = bool(_pdf.writeToFile_atomically_(_path + ".pdf", True))
                            _p("PDF 自检: ok=%s -> %s.pdf | %d 字节"
                               % (_pok, _path, len(_pdf)))
                        except Exception as _e:
                            _p("PDF 自检: 失败 %s" % _e)
                    self.win.win.orderOut_(None)
                NSApplication.sharedApplication().terminate_(None)
                return
        _sa = os.environ.get("DPTOUCH_SELFTEST_AUTOSTART")
        if _sa:
            # 无头自检: 真机开/关一次开机自启, 打印系统实际状态 (菜单那条路等价)
            if _sa == "on":
                _ok, _m, _b = AS.enable()
                print("自启 on  -> ok=%s backend=%s | %s" % (_ok, _b, _m))
            elif _sa == "off":
                _ok, _m = AS.disable()
                print("自启 off -> ok=%s | %s" % (_ok, _m))
            print("自启 status: %s" % (AS.status(),))
            print("自启 status_line: %s" % AS.status_line())
            sys.stdout.flush()
            NSApplication.sharedApplication().terminate_(None)
            return
        _st = os.environ.get("DPTOUCH_SELFTEST_MENU")
        if _st:
            # 无头自检: 打印真实菜单树 + 显示器现状 (含「显示缩放」这组)
            print("=== 菜单树 ===")
            for _l in _dump_menu(self.item.menu()):
                print(_l)
            tgt, why, others = DP.summary(allow_unverified=self.cfg["display_allow_unknown"])
            print("=== 显示器 ===")
            print("目标屏: %s | %s" % (tgt and ("%s (id=%d, %s)" % (tgt["name"], tgt["id"],
                                                                   tgt["match"])), why))
            print("其它屏 %d 块: %s" % (len(others), [d["name"] for d in others] or "无"))
            if tgt is not None:
                print("HiDPI 档: %s" % [DP.label(m, DP.panel_native(tgt))
                                        for m in DP.options(tgt["id"],
                                                            panel=DP.panel_native(tgt))])
            if _st in ("wiring", "exit"):
                # 菜单项的**点击路径**必须单独验: 直接调 self.actTarget_(it) 只证明 Python 方法
                # 能跑, 证明不了 AppKit 会不会把点击派发到它 (target/action/selector 任一处不对,
                # 菜单看着正常、点了却静默无反应)。这里用菜单自己的派发入口。
                print("=== 菜单项的点击路径 (ObjC 层) ===")
                _sm = self.mg_tgt
                _p = self.mi_tgt_parent
                _btn = self.item.button()
                _bf = _btn.window().frame()
                print("状态栏按钮 frame = (%.0f,%.0f) %.0fx%.0f"
                      % (_bf.origin.x, _bf.origin.y, _bf.size.width, _bf.size.height))
                _ms = self.item.menu().size()
                _ss = _sm.size()
                print("主菜单 size = %.0fx%.0f | 光标基准屏子菜单 size = %.0fx%.0f | 子菜单项数 %d"
                      % (_ms.width, _ms.height, _ss.width, _ss.height, _sm.numberOfItems()))
                print("父项: title=%r action=%r target=%r enabled=%s"
                      % (_p.title(), _p.action(), _p.target(), bool(_p.isEnabled())))
                _orig = str(self.cfg.get("target_display") or DP.TARGET_AUTO)
                for _i, _it in enumerate(_sm.itemArray()):
                    if _it.isSeparatorItem():
                        print("  [%d] ----" % _i)
                        continue
                    print("  [%d] %-22r action=%r target=%r tag=%s enabled=%s state=%s"
                          % (_i, _it.title(), _it.action(), _it.target(), _it.tag(),
                             bool(_it.isEnabled()), _it.state()))
                    _tag = int(_it.tag())
                    _want = self._tgt_opts[_tag][0] if 0 <= _tag < len(self._tgt_opts) else None
                    if _want is None or _want == _orig or not _it.action():
                        print("      跳过 (want=%s, 当前 %s)" % (_want, _orig))
                        continue
                    print("      performActionForItemAtIndex_(%d) -> 期望切到 %s" % (_i, _want))
                    try:
                        _sm.performActionForItemAtIndex_(_i)
                        print("      现在: 配置=%s 生效=%s 打勾=%s"
                              % (self.cfg.get("target_display"),
                                 (self.engine.target or {}).get("value"),
                                 [x.title() for x in self.mi_tgt if x.action() and x.state()]))
                    except Exception as _e:
                        print("      !! 派发失败: %r" % (_e,))
                self.set_target(_orig)
                print("已还原 -> 配置 %s" % (self.cfg.get("target_display"),))
                print("=== 全菜单动作审计 (选择器必须真实存在) ===")
                _bad, _n = [], 0
                for _mi in (self.item.menu(), self.mg_tgt, self.mg_disp):
                    for _it in _mi.itemArray():
                        if _it.isSeparatorItem() or not _it.action():
                            continue
                        # 子菜单父项的 submenuAction: 是 AppKit 自己挂的, 不归我们管
                        if str(_it.action()) == "submenuAction:":
                            continue
                        _a = str(_it.action())
                        _t = _it.target()
                        _n += 1
                        _ok = bool(_t is not None and _t.respondsToSelector_(_a.encode()))
                        _warn = " <- 带下划线, 像是把 Python 方法名当选择器了" \
                            if _a.endswith("_:") else ""
                        print("  [%s] %-22r action=%-24r 派发得到=%s%s"
                              % (_mi.title(), _it.title(), _a, _ok, _warn))
                        if not _ok:
                            _bad.append((_mi.title(), _it.title(), _a))
                print("有动作的项 %d 个, 派发不到的 %d 个" % (_n, len(_bad)))
                for _b in _bad:
                    print("  !! 死项: 菜单 %r / 项 %r / action=%r" % _b)
                print("结论: %s"
                      % ("点击路径通 (每个动作都能派发)" if not _bad
                         else "**有 %d 个点不动的项**" % len(_bad)))
            sys.stdout.flush()
            if _st in ("wiring", "exit"):
                # 自检到此为止: 不再打开桥接 (免得和已装的 app 抢 HID / 弹权限窗)
                NSApplication.sharedApplication().terminate_(None)
                return
        _sd = os.environ.get("DPTOUCH_SELFTEST_DISPLAY")
        if _sd:
            # 无头自检: 真的走一遍菜单动作 (找菜单项 -> actDisplayScale_ -> 读回校验 -> 再切回)
            def _item_for(wh):
                for i, o in enumerate(self._disp_opts):
                    if (o["w"], o["h"]) == wh:
                        for it in self.mi_disp:
                            if it.tag() == i and it.action() is not None:
                                return it
                return None

            print("=== 显示缩放: 子菜单重建 x2 (覆盖 removeItem+重建 这条路径) ===")
            for _k in (1, 2):
                self._sync_display(force=True)
                print("  第 %d 次重建 ok: 子菜单项数 = %d" % (_k, self.mg_disp.numberOfItems()))
            print("=== 显示缩放: 走菜单动作 (不是直接调模块) ===")
            tgt = self._disp_tgt
            print("目标屏: %s" % (tgt and tgt["name"]))
            for wh in [(1280, 853), (1704, 1136)]:
                it = _item_for(wh)
                if it is None:
                    print("菜单里没有 %s -> 跳过" % (wh,))
                    continue
                print("点菜单项: %s" % it.title())
                self.actDisplayScale_(it)
                cur = DP.current(tgt["id"])
                self._sync_display(force=True)
                it2 = _item_for(wh)
                print("  -> 现在 UI %dx%d / fb %dx%d | 期望 %s -> %s | 菜单打勾 = %s"
                      % (cur["w"], cur["h"], cur["pw"], cur["ph"], wh,
                         (cur["w"], cur["h"]) == wh, bool(it2 is not None and it2.state())))
            print("存档 display_saved = %s" % (self.cfg.get("display_saved"),))
            sys.stdout.flush()
            if _sd == "exit":
                NSApplication.sharedApplication().terminate_(None)
                return
        _ssc = os.environ.get("DPTOUCH_SELFTEST_SCREEN")
        if _ssc:
            # 无头自检: 绑定动作「切换屏幕」整条链路 —— 笔上按一下 = HID 线程里的
            # engine.next_screen(); 主线程那一半 (取待办、写配置、把菜单的勾挪过去)
            # 就在 _tick_body 里, 所以这里直接调真的 _tick_body, 不另写一份模拟。
            # 断言的重点是「勾」: 上一版切完勾不动, 用户第一眼就看这个。
            _bad = []
            print("=== 切换屏幕: 按顺序遍历的顺序 ===")
            for _d in DP.order_displays():
                print("  id=%-4s %-26s %s%s"
                      % (_d["id"], _d.get("name"), DP.bounds_of(_d),
                         " (自带屏)" if _d.get("builtin") else ""))
            _orig = str(self.cfg.get("target_display") or DP.TARGET_AUTO)
            _seq0 = DP.order_displays()
            _vals = [v for v, _t in DP.target_choices()]
            print("=== 从最左那块 (%s) 起, 每按一次切下一块; 原配置 %s ==="
                  % (_seq0[0].get("name"), _orig))
            self.set_target(str(_seq0[0]["id"]))
            self._tick_body()
            for _i in range(min(len(_seq0), 4)):
                _v = self.engine.next_screen()          # ← 笔上按的那一下
                self._tick_body()                       # ← 主线程那一拍
                _r = self.engine.target or {}
                _b = self.engine.b
                _mark = [it.title() for it in self.mi_tgt
                         if it.action() is not None and it.state()]
                _title = self.mi_tgt_parent.title()
                _want = dict(self._tgt_opts).get(_v, "")
                _ok = bool(_v in _vals and _mark == [_want] and _want
                           and _title.startswith("光标基准屏："))
                if not _ok:
                    _bad.append(_v)
                print("  按 %d -> 值 %-7s 生效 %-10s 接管=%-5s 矩形=(%.0f,%.0f) %.0fx%.0f "
                      "菜单=%s 打勾=%s 配置=%s %s"
                      % (_i + 1, _v, _r.get("value"), _r.get("takeover"), _b.ox, _b.oy,
                         _b.w, _b.h, _title, _mark, self.cfg.get("target_display"),
                         "" if _ok else "!! 勾/标题没跟上"))
                sys.stdout.flush()
            self.set_target(_orig)
            print("已还原 -> %s (配置 %s)"
                  % (self.engine.target.get("label"), self.cfg.get("target_display")))
            if _ssc == "hidsim":
                # 用户点名的用法: 停住不动 -> 切换屏幕。这里喂合成 HID 报文走真实链路
                # (feed -> 绑定判定 -> 动作 -> 换基准屏), 顺带证明它不发任何鼠标键。
                print("=== 笔上真按一次: 停住不动 -> 切换屏幕 ===")
                _ob = str(self.cfg.get("bind_hold") or "right")
                _t0 = str(self.cfg.get("target_display") or DP.TARGET_AUTO)
                self._apply(bind_hold="screen")
                _e = self.engine
                _e.feed(0x01, 0x30, 50, 0, 100)      # 笔尖悬停在正中
                _e.feed(0x01, 0x31, 50, 0, 100)
                _e.feed(0x0D, 0x42, 1, 0, 1)         # 落下
                _e.b.hold_t0 -= 1.0                  # 停住一秒
                _e.feed(0x0D, 0x42, 0, 0, 1)         # 抬手 -> 「停住不动」就在这一刻判定
                _v = _e.pending_target          # 只看一眼, 别取走 (取走 tick 就补不上界面了)
                _b = _e.b
                self._tick_body()
                _mark = [it.title() for it in self.mi_tgt
                         if it.action() is not None and it.state()]
                _want = dict(self._tgt_opts).get(_v, "")
                _ok = bool(_v and _v != _t0 and not (_b.nrc or _b.nd or _b.nclk)
                           and _mark == [_want] and _want)
                if not _ok:
                    _bad.append("hidsim")
                print("  笔上长按 -> 待办 %-7s 原基准屏 %-7s 右键 %d / 拖拽 %d / 轻点 %d"
                      % (_v, _t0, _b.nrc, _b.nd, _b.nclk))
                print("  菜单=%s 打勾=%s %s"
                      % (self.mi_tgt_parent.title(), _mark,
                         "" if _ok else "!! 没切过去, 或者发了鼠标键"))
                self._apply(bind_hold=_ob)
                self.set_target(_orig)
                print("已还原: 停住不动=%s 基准屏=%s"
                      % (self.cfg.get("bind_hold"), self.cfg.get("target_display")))
            print("结论: %s" % ("每一步的勾和标题都跟上了" if not _bad
                              else "!! %d 步没跟上: %r" % (len(_bad), _bad)))
            sys.stdout.flush()
            NSApplication.sharedApplication().terminate_(None)
            return
        _su = os.environ.get("DPTOUCH_SELFTEST_UPDATE")
        if _su:
            # 无头自检: 更新这条链路。三档 ——
            #   offline 纯离线: 版本号比较 / 正文里抓 SHA256 / 更新脚本内容 (不联网)
            #   live    真去 GitHub 查一次。重点是**在打包后的 app 里**跑: PyInstaller
            #           少带 _ssl.so 这类坑只在 bundle 里才现形, 源码里跑是绿的也没用
            #   dry     假装本地是 0.0.1 -> 真下载最新版 + 真校验 SHA256, 但不换包
            _bad = []

            def _p(s):                # 不 flush 的 stdout 在 terminate 时会整段丢
                print(s, flush=True)

            _local = "0.0.1" if _su == "dry" else APP_VERSION
            _p("=== 检查更新: 本地 %s | 模式 %s ===" % (_local, _su))
            _ok0, _l0 = UPD.selftest_offline()
            for _l in _l0:
                _p("  " + _l)
            if not _ok0:
                _bad.append("offline")
            if _su != "offline":
                _t0 = time.time()
                try:
                    _r = UPD.check(_local)
                except Exception as _e:
                    _r = {"ok": False, "why": "%r" % (_e,)}
                _p("  查询 GitHub: ok=%s 最新=%s 有新版本=%s 用时 %.1fs"
                   % (_r.get("ok"), _r.get("version"), _r.get("newer"), time.time() - _t0))
                if not _r.get("ok"):
                    _p("  原因: %s" % _r.get("why"))
                    _bad.append("check")
                else:
                    if not isinstance(_r.get("newer"), bool):
                        _bad.append("newer 不是布尔")
                    if _r.get("newer"):
                        _p("  资产: %s (%s)" % (_r.get("asset") or "?",
                                               UPD.human_size(_r.get("size") or 0)))
                        _p("  更新说明: %s" % (_r.get("notes") or "").replace("\n", " ")[:120])
                        if not _r.get("sha256"):
                            _bad.append("新版本没有安装包 SHA256")
                        else:
                            _p("  安装包 SHA256: %s…" % _r["sha256"][:16])
                        if not (_r.get("url") or "").startswith("https://"):
                            _bad.append("下载链接不是 https")
                    else:
                        _p("  (已经是最新, 按设计不带下载链接和校验值)")
                    if _su == "dry" and _r.get("newer"):
                        _t1 = time.time()
                        _dst = UPD.new_dmg_path(_r.get("version"))
                        try:
                            _fp, _sha = UPD.download(_r["url"], _dst,
                                                     progress=lambda g, t: None,
                                                     expected_sha=_r.get("sha256"))
                            _sz = os.path.getsize(_fp)
                            _same = bool(_r.get("sha256")) and _sha == _r["sha256"]
                            _p("  下载 + 校验: %s (%s, %.1fs) -> %s"
                               % (_fp, UPD.human_size(_sz), time.time() - _t1,
                                  "SHA256 一致" if _same else "校验失败"))
                            if not _same:
                                _bad.append("安装包 SHA256 不一致")
                            if _r.get("size") and _sz != _r["size"]:
                                _bad.append("落盘大小和 API 报的资产大小不一致")
                            _sc = UPD.write_installer("/Applications/x.app", _fp, 1)
                            _p("  换包脚本预演: %s (%d 字节, 已落地且可执行=%s)"
                               % (_sc, os.path.getsize(_sc), os.access(_sc, os.X_OK)))
                            os.unlink(_sc)
                            os.unlink(_fp)      # 自检不留安装包
                        except Exception as _e:
                            _p("  下载或校验失败: %r" % (_e,))
                            _bad.append("dry")
            if _su == "flow":
                # 走到「查到新版本」之后的那些分支: 弹窗被 DPTOUCH_NO_ALERT 拦下 (只记日志),
                # 所以这里能安全地验「取后台结果 -> 分派 -> 不误写配置」这一段。
                _keep_last = self.cfg.get("update_last_check")
                _keep_skip = self.cfg.get("update_skip")
                self._upd_manual = True
                self._upd_busy = "check"
                self._upd_in = ("check", {"ok": True, "newer": True, "version": "9.9.9",
                                          "asset": "fake.dmg", "size": 1234,
                                          "url": "https://example.invalid/x.dmg",
                                          "sha256": "c" * 64, "notes": "自检用的假版本"})
                self._upd_tick()
                _p("  「查到新版本」-> 忙闲=%r 上次检查已记下=%s 跳过版本=%r (应为空)"
                   % (self._upd_busy, bool(self.cfg.get("update_last_check")),
                      self.cfg.get("update_skip")))
                if self._upd_busy or not self.cfg.get("update_last_check"):
                    _bad.append("后台结果没有被主线程取走")
                if self.cfg.get("update_skip"):
                    _bad.append("无头模式下不该写 update_skip")
                self._upd_manual = True
                self._upd_in = ("check", {"ok": False, "newer": False,
                                          "why": "自检: 假装连不上 GitHub"})
                self._upd_busy = "check"
                self._upd_tick()
                _p("  「检查失败」-> 忙闲=%r (应为空, 失败不能把状态卡住)" % self._upd_busy)
                if self._upd_busy:
                    _bad.append("失败后忙闲没清空")
                self._upd_manual = True
                self._upd_busy = "download"
                self._upd_progress = (7, 10)
                self._refresh_check_item()
                _p("  下载中菜单项标题: %r" % self.mi_check.title())
                if "70%" not in self.mi_check.title():
                    _bad.append("下载进度没反映到菜单项标题")
                self._upd_busy = ""
                self._upd_progress = None
                self._refresh_check_item()
                if "检查更新" not in self.mi_check.title():
                    _bad.append("菜单项标题没复原成「检查更新…」")
                self._apply(update_last_check=_keep_last, update_skip=_keep_skip)
                _p("  已还原: 上次检查=%r 跳过版本=%r" % (self.cfg.get("update_last_check"),
                                                          self.cfg.get("update_skip")))
            _p("结论: %s" % ("全部通过" if not _bad else "!! %r" % _bad))
            sys.stdout.flush()
            NSApplication.sharedApplication().terminate_(None)
            return
        _stg = os.environ.get("DPTOUCH_SELFTEST_TARGET")
        if _stg:
            # 无头自检: 真的走一遍「光标基准屏」切换 (和菜单动作同一条路径), 跑完还原配置
            print("=== 光标基准屏: 可选项 ===")
            for _v, _t in self.target_choices():
                print("  %-8s %s" % (_v, _t))
            _orig = str(self.cfg.get("target_display") or DP.TARGET_AUTO)
            print("=== 切换 (原值 %s) ===" % _orig)
            for _v in [s.strip() for s in _stg.split(",") if s.strip()]:
                self.set_target(_v)
                _r = self.engine.target or {}
                _b = self.engine.b
                _mark = [it.title() for it in self.mi_tgt
                         if it.action() is not None and it.state()]
                print("切到 %-7s -> 生效 %-10s 接管=%-5s 矩形=(%.0f,%.0f) %.0fx%.0f "
                      "菜单=%s 打勾=%s 配置=%s"
                      % (_v, _r.get("value"), _r.get("takeover"), _b.ox, _b.oy, _b.w, _b.h,
                         self.mi_tgt_parent.title(), _mark, self.cfg.get("target_display")))
            self.set_target(_orig)
            print("已还原 -> %s (配置 %s)"
                  % (self.engine.target.get("label"), self.cfg.get("target_display")))
            sys.stdout.flush()
            NSApplication.sharedApplication().terminate_(None)
            return
        if not self.enabled:
            log("配置为「不自动启用」, 桥接未打开")
            return
        rc = self.engine.start()
        self._boot_input = (rc == 0)
        log("IOHIDManagerOpen rc = %d (%s)" % (rc, "成功" if rc == 0 else "失败"))
        self.engine.set_debug(bool(self.cfg["debug_log"]))
        if rc == 0:
            self.engine.log("桥接已开启")
        self._first_run_guide(rc)

    @objc.python_method
    def _first_run_guide(self, rc):
        """权限不齐时**打开设置窗口**(引导在里面分步走)。

        这里只做两件事, 都不替用户做动作:
        * 不再一上来弹一整面文字 + 直接把系统设置面板拉起来 (那才是"暴力");
        * 不代用户去点系统设置 —— 「打开设置」那一下由用户自己在窗口里点。
        另外只在第一次这么做: 开了开机自启以后每次登录都弹窗会烦死人。
        """
        if os.environ.get("DPTOUCH_NO_GUIDE"):
            log("已跳过权限引导 (DPTOUCH_NO_GUIDE)")
            return
        # ★按「启动方式」决定弹不弹（与权限是否齐全无关）:
        #   手动启动(双击/菜单) -> 弹设置窗口, 用户就是想看界面;
        #   开机自启(登录项) -> 不弹, 每次登录都弹会烦死人。
        # 判定: 登录项由 launchd 拉起时会带 XPC_SERVICE_NAME(服务名); 手动启动时它是 "0"/空。
        # 判定: 登录项在登录后几十秒内被拉起, 所以「开机时长 < 3 分钟」= 自启。
        # (实测: XPC_SERVICE_NAME 每次启动都带 application.<bundle>.<pid>.<pid>, 不能用;
        #  argv 为空, 也没有 -psn_ 之类可区分。)
        try:
            import subprocess as _sp
            _bt = _sp.run(["/usr/sbin/sysctl", "-n", "kern.boottime"],
                          capture_output=True, text=True, timeout=3).stdout
            _up = time.time() - int(_bt.split("sec = ")[1].split(",")[0])
        except Exception:
            _up = -1.0
        if 0 <= _up < 180:
            log("开机自启拉起 (开机 %.0f 秒) -> 不弹设置窗口" % _up)
            return
        miss = [s["title"] for s in UI.perm_steps(self.engine.ax_trusted(), rc == 0)
                if not s["ok"]]
        if not self.cfg.get("onboarded"):
            log("手动启动 (开机 %.0f 秒) -> 打开启动引导%s"
                % (_up, ("（还缺: %s）" % "、".join(miss)) if miss else ""))
            try:
                self.show_onboarding(resume=True)
            except Exception as e:
                log("启动引导打不开, 退回设置窗口: %r" % (e,))
                self.open_settings()
            return
        log("手动启动 (开机 %.0f 秒) -> 打开设置窗口%s"
            % (_up, ("（还缺: %s）" % "、".join(miss)) if miss else ""))
        self.open_settings()

    # ---------------- 菜单 ----------------

    @objc.python_method
    def _build_status_item(self):
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self.item.button().setTitle_("\u270e")     # ✎
        self.item.button().setToolTip_(APP_NAME)

    @objc.python_method
    def _mk(self, menu, title, action=None, key="", tag=0, check=False):
        if action:
            action = _sel(action)
            if not self.respondsToSelector_(action.encode()):
                # 名字写错时 AppKit 会静默丢掉点击 —— 宁可日志里吵, 也不要用户点了没反应
                log("!! 菜单项动作不是合法选择器: %r <- %r (点击会静默失效)"
                    % (title, action))
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        if action:
            it.setTarget_(self)
        else:
            it.setEnabled_(False)
        it.setTag_(tag)
        if check:
            it.setState_(1)
        menu.addItem_(it)
        return it

    @objc.python_method
    def _sep(self, menu):
        """分隔符 —— 必须真的 addItem_ 进菜单, 否则之后 removeItem_ 会抛
        NSInternalInconsistencyException (而且菜单里根本没显示出来)。"""
        it = NSMenuItem.separatorItem()
        menu.addItem_(it)
        return it

    @objc.python_method
    def _sub(self, menu, title):
        """建一个子菜单, 返回**父菜单项** —— 改标题要改它 (改 NSMenu.title 不会同步)"""
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
        sm = NSMenu.alloc().initWithTitle_(title)
        sm.setAutoenablesItems_(False)
        it.setSubmenu_(sm)
        menu.addItem_(it)
        return it

    @objc.python_method
    def _build_menu(self):
        """菜单只留**常用开关**。

        设置项、权限说明、显示器档位全都搬到设置窗口 —— 菜单栏应用的正规做法是
        「菜单短、窗口全」。以前 20 多项、每项后面还挂一句括号解释, 自然不像正常软件。
        """
        m = NSMenu.alloc().init()
        m.setAutoenablesItems_(False)
        self.mi_status = self._mk(m, "正在启动…")
        self.mi_mic_stop = self._mk(m, "停止本次平板麦克风", "actEndMic:")
        self.mi_mic_stop.setHidden_(True)
        self.mi_grant = self._mk(m, "完成授权…", "actOpenWindow:")   # 权限不齐时才露面
        self.mi_enable = self._mk(m, "启用笔桥接", "actToggleEnable:", check=self.enabled)
        self.mi_pro_pen = self._mk(m, "触控笔专业模式（绘画）", "actToggleProPen:")
        self.mi_digitizer = self._mk(m, "数位板模式…", "actDigitizer:")
        # 增强模式 = 连触摸屏接口一起认（手指触控）。默认开: 没解锁的平板只给笔那一路,
        # 行为与 1.1 相同; 关掉它 = 只认笔接口（排查用）。
        self.mi_enhanced = self._mk(m, "增强模式（手指触控）", "actToggleEnhanced:")
        self.mi_counters = self._mk(m, "清零计数", "actClearCounters:")
        self._sep(m)

        # --- 显示缩放: 高频动作, 菜单里留一份 (档位与窗口是同一份) ---
        self.mi_disp_parent = self._sub(m, "显示缩放")
        self.mg_disp = self.mi_disp_parent.submenu()
        self.mi_disp = []        # 动态项, 每次扫描整组重建
        self._disp_opts = []     # 当前列出的档位 (tag -> 下标)
        self._disp_tgt = None
        self._disp_tick = 0
        self._sep(m)

        # --- 光标基准屏: 笔的绝对坐标铺到哪块屏上 (接了第二块屏时, 靠它换屏) ---
        self.mi_tgt_parent = self._sub(m, "光标基准屏")
        self.mg_tgt = self.mi_tgt_parent.submenu()
        self.mi_tgt = []         # 动态项, 每次整组重建
        self._tgt_opts = []      # 当前列出的条目 (tag -> 下标)
        self._tgt_tick = 0
        self._sep(m)

        self._mk(m, "打开主界面…", "actOpenWindow:", key=",")
        QUICK.add_menu(self,m)
        self._mk(m, "打开日志", "actOpenLog:")
        self.mi_viz = self._mk(m, "触控可视化", "actToggleViz:")
        self.mi_input_check = self._mk(m, "触控检查…", "actInputCheck:")
        self._mk(m, "无障碍键盘设置…", "actOpenKeyboardSettings:")

        # --- 插件: 默认不装, 用户点了才从 GitHub 现场拉 ---
        self.mi_plug_parent = self._sub(m, "插件")
        self.mg_plug = self.mi_plug_parent.submenu()
        self.mi_plug_kb = self._mk(self.mg_plug, "屏幕键盘：未安装…", "actKeyboardPlugin:")
        self.mi_plug_auto = self._mk(self.mg_plug, "跟随输入框自动呼出", "actKeyboardAuto:")
        self.mi_plug_check = self._mk(self.mg_plug, "检查插件更新…", "actPluginCheck:")
        self.mi_plug_uninstall = self._mk(self.mg_plug, "卸载屏幕键盘插件…", "actKeyboardUninstall:")
        self.mi_plug_auto.setEnabled_(False)
        self.mi_plug_uninstall.setEnabled_(False)
        EXT.add_menu(self)
        # 更新只在菜单里占一行: 标题会随进度变成「正在下载更新 42%」
        self.mi_check = self._mk(m, "检查更新…", "actCheckUpdate:")
        self._sep(m)
        self._mk(m, "退出 %s" % APP_NAME, "actQuit:", key="q")

        self.item.setMenu_(m)
        m.setDelegate_(self)      # 菜单显示期间不许改它 (见 menuWillOpen_ / tick_)
        self._reflect()
        self._sync_display(force=True)
        self._sync_target_menu(force=True)

    @objc.python_method
    def _reflect(self):
        """状态 -> 菜单。**只动菜单里真有的项** —— 设置项都在窗口里, 窗口自己刷。"""
        self.mi_enable.setState_(1 if self.enabled else 0)
        self.mi_pro_pen.setState_(1 if self.cfg.get("pro_pen") is True else 0)
        pad = DIGITIZER.active(self)
        self.mi_digitizer.setHidden_(not (pad or self.cfg.get("pro_pen") is True))
        self.mi_digitizer.setTitle_("结束数位板模式" if pad else "数位板模式…")
        if getattr(self, "mi_viz", None) is not None:
            _v = getattr(self, "_viz", None)
            self.mi_viz.setState_(1 if (_v is not None and _v.is_on) else 0)
        try:
            self.mi_enhanced.setState_(
                1 if str(self.cfg.get("input_mode", "auto")) in ("auto", "touch") else 0)
        except Exception:
            pass
        st = self.engine.status()
        miss = [s["title"] for s in UI.perm_steps(
            bool(st["ax"]), bool(st["running"]) and st["rc"] == 0) if not s["ok"]]
        self.mi_grant.setHidden_(not miss)

    @objc.python_method
    def save_onb_step(self, step):
        """只记引导进度, 不动引擎 (每翻一页都调, 不能牵动运行中的引擎)。"""
        try:
            self.cfg["onb_step"] = max(0, min(3, int(step)))
            save_cfg(self.cfg)
        except Exception:
            pass

    @objc.python_method
    def _apply(self, **kw):
        self.cfg.update(kw)
        self.engine.update(**kw)
        save_cfg(self.cfg)
        self._reflect()

    @objc.python_method
    def apply_pen_profile(self, source, before, after):
        """None for a stale change, False if active but not written to disk."""
        if (self._quitting or not self.enabled or self.cfg.get("pro_pen") is not True or
                PP.PenFeel.from_config(self.cfg) != before or
                not self.engine.set_pen_feel(source, before, after)):
            return None
        self.cfg.update(after.settings())
        saved = save_cfg(self.cfg)
        self._reflect()
        return saved

    # ---------------- 断开即锁屏 ----------------

    @objc.python_method
    def _tick_unlock(self, st):
        """便利解锁：屏幕已锁 + 平板刚插上 -> 输一次密码。默认关。"""
        if not self.cfg.get("convenience_unlock"):
            return
        present = bool((st or {}).get("devices"))
        try:
            locked = LOCK.screen_locked()
        except Exception:
            locked = False
        if not self._unlocker.update(time.monotonic(), present, locked):
            return
        pw = UNLOCK.load_password()
        if not pw:
            log("便利解锁: 钥匙串里没有密码，跳过")
            return
        log("便利解锁: 屏幕已锁且平板刚接入，正在输入密码")
        ok = UNLOCK.type_text(pw, enter=True)
        log("便利解锁: 已发送按键 (映射完整=%s)；若仍未解锁，多半是 Secure Input 拦了合成事件" % ok)

    def actToggleConvenienceUnlock_(self, sender):
        if self.cfg.get("convenience_unlock"):
            UNLOCK.delete_password()
            self._apply(convenience_unlock=False)
            self._unlocker = UNLOCK.UnlockDecider()
            log("便利解锁: 已关闭并删除钥匙串密码")
            return
        # 1) 风险提示
        i = self._ask("开启便利解锁？（不安全）",
                      "dptouch 会把登录密码存进钥匙串，并在「屏幕已锁 + 平板刚插上」时自动输入。\n\n"
                      "风险：\n"
                      "1. 任何能伪装成这块平板屏的 USB-C 设备都可能触发解锁（DP-in 设备身份可伪造）\n"
                      "2. 密码保存在本机钥匙串，以你的用户身份运行的进程可能读到\n"
                      "3. 锁屏 Secure Input 可能吞掉合成按键，导致解锁失败\n"
                      "4. 只对登录后的锁屏有效，FileVault 预启动界面无效\n"
                      "5. 密码仅支持 ASCII 可打印字符（键码注入；中文密码无法使用）\n\n"
                      "建议只在固定工位、威胁模型很低时开启。",
                      ["我了解风险，继续", "取消"])
        if i != 0:
            return
        # 2) 非模态窗口里输入密码（模态会吞掉屏幕键盘的点击）
        self._show_password_window()

    @objc.python_method
    def _show_password_window(self):
        """非模态密码窗口。

        不能用 NSAlert.runModal：模态循环只把事件派发给弹窗，屏幕键盘那个
        non-activating 面板收不到点击，看起来就是“键盘点了没反应”。
        """
        try:
            from AppKit import (NSWindow, NSWindowStyleMaskTitled,
                                NSWindowStyleMaskClosable, NSBackingStoreBuffered,
                                NSMakeRect, NSButton, NSTextField)
            if getattr(self, "_pw_win", None) is not None:
                self._pw_win.makeKeyAndOrderFront_(None)
                return
            style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
            w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(0, 0, 380, 150), style, NSBackingStoreBuffered, False)
            w.setTitle_("便利解锁：输入登录密码")
            w.center()
            v = w.contentView()

            lab = NSTextField.alloc().initWithFrame_(NSMakeRect(20, 112, 340, 18))
            lab.setStringValue_("密码只存本机钥匙串；仅支持英文/数字/符号（ASCII）。")
            lab.setBezeled_(False)
            lab.setDrawsBackground_(False)
            lab.setEditable_(False)
            lab.setSelectable_(False)
            lab.setFont_(NSFont.systemFontOfSize_(11.0))
            v.addSubview_(lab)

            fld = _MaskedTextView.alloc().initWithFrame_(NSMakeRect(20, 74, 340, 26))
            fld.setupMasking()
            fld.setEditable_(True)
            fld.setRichText_(False)
            fld.setFont_(NSFont.systemFontOfSize_(13.0))
            fld.setDrawsBackground_(True)
            v.addSubview_(fld)

            save = NSButton.alloc().initWithFrame_(NSMakeRect(260, 24, 100, 28))
            save.setTitle_("保存")
            save.setBezelStyle_(1)
            save.setTarget_(self)
            save.setAction_(_sel("pwSave:"))
            v.addSubview_(save)

            cancel = NSButton.alloc().initWithFrame_(NSMakeRect(160, 24, 92, 28))
            cancel.setTitle_("取消")
            cancel.setBezelStyle_(1)
            cancel.setTarget_(self)
            cancel.setAction_(_sel("pwCancel:"))
            v.addSubview_(cancel)

            self._pw_win, self._pw_field = w, fld
            w.makeKeyAndOrderFront_(None)
            w.makeFirstResponder_(fld)
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception as e:
            log("便利解锁: 密码窗口失败 %r" % (e,))

    def pwSave_(self, sender):
        pw = ""
        try:
            pw = self._pw_field.real()
        except Exception:
            pass
        self._close_pw_window()
        self._finish_password(pw)

    def pwCancel_(self, sender):
        self._close_pw_window()

    @objc.python_method
    def _close_pw_window(self):
        try:
            if getattr(self, "_pw_win", None) is not None:
                self._pw_win.orderOut_(None)
        except Exception:
            pass
        self._pw_win = None
        self._pw_field = None

    @objc.python_method
    def _finish_password(self, pw):
        if not pw:
            return
        ok, why = UNLOCK.store_password(pw)
        if not ok:
            self._warn("密码没有保存", why)
            return
        self._apply(convenience_unlock=True)
        log("便利解锁: 已开启（密码已存入钥匙串）")

    @objc.python_method
    def _tick_wake(self, st):
        """平板在线时阻止显示器休眠，锁屏界面才会留在平板上。"""
        present = bool((st or {}).get("devices"))
        self._wake.sync(present, bool(self.cfg.get("wake_with_tablet", True)))

    def actWakeWithTablet_(self, sender):
        self._apply(wake_with_tablet=not bool(self.cfg.get("wake_with_tablet", True)))
        log("连接平板时保持唤醒 = %s" % self.cfg.get("wake_with_tablet"))

    @objc.python_method
    def _tick_lock(self, st):
        """平板掉线 >= 8 秒后锁屏。只锁屏，不解锁，不碰密码。"""
        if (not self.cfg.get("lock_on_disconnect") or not self.enabled or
                not st or not st.get("running") or st.get("devices") is None):
            # 暂停、启动失败、无状态都无法证明物理断开。
            self._locker.reset()
            return
        if getattr(self, "_quitting", False):
            return
        if not self._locker.update(time.monotonic(), bool(st["devices"]), st.get("started_at")):
            return
        ext = LOCK.external_display_count()
        if ext != 0:
            log("锁屏: 平板已断开，但还有 %d 块外接屏，跳过" % ext
                if ext > 0 else "锁屏: 外接屏数量读不出来，跳过")
            return
        if LOCK.screen_locked():
            log("锁屏: 平板已断开，但屏幕已锁，跳过")
            return
        log("锁屏: 平板已断开 %.0f 秒" % self._locker.delay)
        if LOCK.lock_screen():
            log("锁屏已触发")
        else:
            log("锁屏失败: SACLockScreenImmediate 不可用")

    def actLockDisconnect_(self, sender):
        self._apply(lock_on_disconnect=not bool(self.cfg.get("lock_on_disconnect")))
        if not self.cfg.get("lock_on_disconnect"):
            self._locker.reset()
        log("断开平板后锁屏 = %s" % self.cfg.get("lock_on_disconnect"))

    # ---------------- 定时刷新 ----------------

    def tick_(self, timer):
        """每秒刷新。

        菜单显示期间**一个菜单项都不动** —— AppKit 不允许改正在显示的菜单; 在 Tahoe 的
        新状态栏 scene 架构下这么干会把菜单会话卡住, 之后所有点击 (包括我们合成的点击)
        都被那个半死的会话吃掉, 表现就是「点开菜单栏图标之后, 笔再点就没反应」。
        这一拍跳过, 下一拍 (≤1 秒) 会补上。
        """
        if getattr(self, "_menu_open", False):
            return
        try:
            self._tick_body()
            self._tick_err = ""
        except Exception as e:
            # 定时器回调里出错绝不能静默 (分隔符那次就是被吞掉才查了半天)
            msg = repr(e)
            if msg != getattr(self, "_tick_err", ""):
                self._tick_err = msg
                log("刷新异常: %s" % msg)

    @objc.python_method
    def _sync_target_menu(self, force=False):
        """重建「光标基准屏」子菜单。

        条目 = 跟随光标 + 平板那块屏 + 每块在线屏。父项标题直接写上当前值 ——
        菜单栏 App 一眼能看出笔现在铺在哪块屏上, 不用点开。
        """
        if getattr(self, "_menu_open", False) and not force:
            return            # 菜单正显示着: 不许改它 (见 tick_ 的说明)
        self._tgt_tick += 1
        if not force and (self._tgt_tick - 1) % 10 != 0:
            return
        for it in self.mi_tgt:
            if it.menu() is self.mg_tgt:
                self.mg_tgt.removeItem_(it)
        self.mi_tgt = []
        self._tgt_opts = self.target_choices()
        cur = str(self.cfg.get("target_display") or DP.TARGET_AUTO)
        for i, (val, title) in enumerate(self._tgt_opts):
            if val != DP.TARGET_AUTO and i > 0 and self._tgt_opts[i - 1][0] == DP.TARGET_AUTO:
                self.mi_tgt.append(NSMenuItem.separatorItem())
                self.mg_tgt.addItem_(self.mi_tgt[-1])
            self.mi_tgt.append(self._mk(self.mg_tgt, title, "actTarget:",
                                        tag=i, check=(val == cur)))
        short = next((t for v, t in self._tgt_opts if v == cur), "跟随光标").split(" · ")[0]
        if len(short) > 12:
            short = short[:11] + "…"
        self.mi_tgt_parent.setTitle_("光标基准屏：%s" % short)

    @objc.python_method
    def _tick_body(self):
        if self.mirror_preview.busy:
            self.mirror_preview.tick()
            MODE_TRIAL.tick(self)
            if not self.mirror_preview.busy:
                self._disp_tick = 0
        # 笔上「切换屏幕」: 生效那一半在 HID 线程里已经做完了 (笔要立刻能用), 这里补上
        # 主线程这一半 —— 写配置 + 让菜单的勾跟上。菜单一秒内刷新, 勾就跟着走。
        _v = self.engine.take_pending_target()
        if _v:
            self.set_target(_v)
        # Display reconnect/HiDPI can change bounds without a HID device callback
        # or a preference edit. Refresh the existing Bridge, never restart input.
        panel_infos = self.engine.refresh_displays()
        try:
            self._quick_screen = CONNECTION.screen_info(panel_infos)[0]
            QUICK.sync_menu(self)
        except Exception as e:
            self._quick_screen = "unknown"
            log("快速开始状态刷新失败: %r" % (e,))
        try:
            DIGITIZER.tick(self)
        except Exception as e:
            log("数位板模式已中止: %r" % (e,))
        INPUT_CHECK.tick(self)
        PICTURE.tick(self)
        PRESSURE.tick(self)
        st = self.engine.status()
        LINK.tick(self,panel_infos,st)
        self.function_keys.sync(self._keyboard_connected(), panel_enabled=self.enabled and not self._quitting)
        if self.icon_check.snapshot()[0] is not None and (
                not self.icon_check_ready() or not self.win.is_visible() or
                self.win.page != "keyboard" or not self.win.win.isKeyWindow()):
            self.icon_check.stop()
        if self.brightness_probe.child is not None:
            self.brightness_probe.tick(self.function_keys.panel_display_id() if self.enabled else None)
        PEN_GUIDE.tick(self)
        self._tick_panel_audio(panel_infos)
        self._sync_sound(inspect=True)
        self._tick_wake(st)
        self._tick_unlock(st)
        self._tick_lock(st)
        self.mi_status.setTitle_(self.engine.status_line_short())
        self._reflect()
        dirty = self._disp_tick == 0 and self.win.is_visible()
        self._sync_display()
        self.win.refresh(st, force=dirty)  # 布局变化后先刷新档位缓存，再更新窗口
        self._sync_target_menu()
        self._upd_tick()             # 检查更新: 排期 + 取后台结果
        self._plug_tick()            # 插件: 安装进度 + 焦点跟随
        self._tick_position()
        self._poll_calibration()
        PLACEMENT.tick(self)

    @objc.python_method
    def _tick_position(self):
        """Keep EDID reprobes separate from temporary layouts and DDC queries."""
        try:
            self.edid.set_desired(self.enabled,
                                  self.native_touch_active(),
                                  bool(self.cfg.get("edid_correct")))
            # Do not drop an existing guard. After the worker exits the
            # ordinary tick rechecks identity before applying or restoring.
            if not self.mirror_preview.busy and self.brightness_probe.child is None:
                self.edid.tick()
        except Exception as e:
            log("EDID 控制器异常: %r" % (e,))

    @objc.python_method
    def _sync_display(self, force=False):
        """重建「显示缩放」子菜单 (每 10 秒自动一次, 或点「重新扫描」立即)。

        菜单里只留**档位本身**。目标屏 / 帧缓冲 / 各种说明文字都在设置窗口里 ——
        菜单栏应用的菜单要短, 挂一堆括号解释就不像个正常软件了。
        红线条: 只操作平板那块屏。认不出/认出多块 -> 整组只显示原因, 一个动作都不给。
        """
        if getattr(self, "_menu_open", False) and not force:
            return            # 菜单正显示着: 不许改它 (见 tick_ 的说明)
        self._disp_tick += 1
        if not force and (self._disp_tick - 1) % 10 != 0:
            return
        for it in self.mi_disp:
            if it.menu() is self.mg_disp:        # 不在本菜单里就跳过: NSMenu 会抛异常
                self.mg_disp.removeItem_(it)
        self.mi_disp = []
        self._disp_opts = []
        tgt, why, _others = DP.summary(allow_unverified=self.cfg["display_allow_unknown"])
        self._disp_tgt = tgt
        self.mi_disp_parent.setTitle_("显示缩放")
        if self.mirror_preview.busy:
            if MODE_TRIAL.owns(self.mirror_preview):
                request = self.mirror_preview.before
                label = "查看试用组合…" if request.before.layout else "查看试用档位…"
                self.mi_disp.append(self._mk(self.mg_disp, label, "actShowModeTrial:"))
                self.mi_disp.append(self._mk(self.mg_disp, "恢复"+request.name, "actEndDisplayPreview:"))
            else:
                self.mi_disp.append(self._mk(self.mg_disp, "结束临时显示模式", "actEndDisplayPreview:"))
        elif tgt is None:
            self.mi_disp.append(self._mk(self.mg_disp, why))
        elif tgt.get("mirrored"):
            self.mi_disp.append(self._mk(self.mg_disp, "镜像中 · 请在系统显示器设置中调整"))
        else:
            panel = DP.panel_native(tgt)
            cur = DP.current(tgt["id"])
            for m in (DP.options(tgt["id"], panel=panel) if cur else ()):
                self._disp_opts.append(m)
                self.mi_disp.append(self._mk(
                    self.mg_disp, DP.label_short(m, panel), "actDisplayScale:",
                    tag=len(self._disp_opts) - 1,
                    check=DP.mode_key(m) == DP.mode_key(cur)))
            if not self._disp_opts:
                self.mi_disp.append(self._mk(self.mg_disp, "这块屏没有可选档位"))
        self.mi_disp.append(NSMenuItem.separatorItem())
        it = self._mk(self.mg_disp, "退回切换前的档位", "actDisplayRestore:")
        if self.mirror_preview.busy or not DP.can_restore(self.cfg.get("display_saved"), tgt):
            it.setEnabled_(False)
        self.mi_disp.append(it)
        self.mi_disp.append(NSMenuItem.separatorItem())
        self.mi_disp.append(self._mk(self.mg_disp, "平板摆放…", "actDisplayPlacement:"))
        self.mi_disp.append(self._mk(self.mg_disp, "画面检查…", "actPictureCheck:"))
        self.mi_disp.append(self._mk(self.mg_disp, "重新扫描显示器",
                                     "actDisplayRescan:"))
        self.mi_disp.append(self._mk(self.mg_disp, "打开「显示器」设置…",
                                     "actOpenDisplaySettings:"))

    # ---------------- 动作 ----------------

    @objc.python_method
    def _sync_sound(self, *, inspect=False, closing=False):
        visible = (not closing and self.win.page == "sound" and self.win.is_visible()
                   and not self.win.win.isMiniaturized())
        automatic = self.cfg.get("dp_mic_auto") is True
        self.sound.sync(self.enabled and not self._quitting, automatic, visible, inspect=inspect)
        state = self.sound.state
        active = state.get("micBusy", False)
        if not getattr(self, "_menu_open", False):
            label = ({"LIVE": "平板开麦", "WAIT": "等待输入", "START": "连接麦克风",
                      "CLOSING": "正在停麦"}.get(state.get("mic"), "平板麦克风") if active else "")
            title = "\u270e" + ("  " + label if label else "")
            if self.item.button().title() != title:
                self.item.button().setTitle_(title)
                self.item.button().setToolTip_(state.get("micText") if active else APP_NAME)
            self.mi_mic_stop.setHidden_(not active)
        # Keep polling until a pending layout change is saved, even if the
        # user leaves Sound immediately and automatic mic mode is disabled.
        quick = (visible or active or state.get("busy") == "side" or automatic and self.enabled)
        quick = quick and not self._quitting and not self.sound.sleeping
        if quick and self._sound_timer is None:
            self._sound_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                .3, self, "soundStatus:", None, True)
        elif not quick and self._sound_timer is not None:
            self._sound_timer.invalidate()
            self._sound_timer = None

    def soundStatus_(self, timer):
        try:
            self._sync_sound()
            if self.win.page == "sound" and self.win.is_visible():
                UI.SOUND_PAGE.refresh(self.win)
        except Exception as exc:
            timer.invalidate()
            self._sound_timer = None
            log("声音页面刷新失败: %r" % (exc,))

    def soundSleep_(self, notification):
        self.sound.sleeping = True
        self.sound.suspend()

    def soundWake_(self, notification):
        self.sound.sleeping = False
        self._sync_sound(inspect=True)

    def actEndMic_(self, sender):
        self.sound.command("endMic")

    @objc.python_method
    def _save_stereo_side(self, right):
        self.cfg["dp_tablet_right"] = bool(right)
        if not save_cfg(self.cfg):
            self.win.toast("左右声道已切换，但未能保存偏好。重建组合时请检查平板位置。")

    @objc.python_method
    def set_auto_mic(self, enabled):
        enabled = enabled is True
        self.cfg["dp_mic_auto"] = enabled
        if not save_cfg(self.cfg):
            self.cfg["dp_mic_auto"] = False
            self.win.toast("开关保存失败，本次运行已关闭自动开麦。请检查配置后再重启。")
        self._sync_sound()

    @objc.python_method
    def _tick_panel_audio(self, panel_infos=None):
        enabled = self.enabled and not self._quitting and self.cfg.get("dp_audio_follow") is True
        connected = False
        if enabled:
            try:
                panel, _ = DP.pick_target(infos=DP.input_displays() if panel_infos is None else panel_infos)
                connected = bool(panel and DP.match_kind(panel) == "known")
            except Exception:
                return  # a transient display enumeration error is not an unplug
        self.dp_audio.observe_display(enabled, connected, self.cfg.get("dp_audio_output", AUDIO.AUTO))

    @objc.python_method
    def set_panel_audio(self, follow, output):
        binding = AUDIO.binding(output)
        if binding is None:
            return
        self.cfg.update(dp_audio_follow=bool(follow), dp_audio_output=binding)
        save_cfg(self.cfg)
        self._tick_panel_audio()

    @objc.python_method
    def _end_panel_session(self, *, exiting=False):
        # A failed window cleanup must not prevent other independent handbacks.
        EXT.notify(self, "exit" if exiting else "pause", log)
        self.icon_check.stop()
        if getattr(self, "sound", None):
            try:
                self.sound.suspend(exiting)
            except Exception as e:
                log("停止声音组件失败: %r" % (e,))
        for name, cleanup, args in (("对齐窗口", PEN_GUIDE.discard, (self,)),
                                    ("触控检查", INPUT_CHECK.close, (self,)),
                                    ("画面检查", PICTURE.close, (self,)),
                                    ("笔感向导", PRESSURE.close, (self,)),
                                    ("数位板模式", DIGITIZER.close, (self,)),
                                    ("亮度查询", self.brightness_probe.cancel, ()),
                                    ("临时布局", self.mirror_preview.stop, ()),
                                    ("档位试用", MODE_TRIAL.close, (self,)),
                                    ("摆放窗口", PLACEMENT.close, (self,)),
                                    ("调光层", self.function_keys.sync, (False,)),
                                    ("声音输出", self.dp_audio.stop, ())):
            try:
                cleanup(*args)
            except Exception as e:
                log("清理%s失败: %r" % (name, e))
        if exiting:
            LINK.close(self)
            self.mirror_preview.wait_for_exit()

    def audioWillTerminate_(self, notification):
        if not self._quitting:
            self._end_panel_session(exiting=True)

    def actDigitizer_(self, sender):
        PICTURE.interrupt(self)
        DIGITIZER.toggle(self)

    def actInputCheck_(self, sender):
        PICTURE.interrupt(self)
        INPUT_CHECK.open_panel(self)

    def actPictureCheck_(self, sender):
        PICTURE.open_panel(self)

    def actConnectionCheck_(self, sender):
        LINK.open_panel(self,APP_VERSION)

    def actPressureGuide_(self, sender):
        PRESSURE.open_panel(self)

    def actToggleProPen_(self, sender):
        on = self.cfg.get("pro_pen") is not True
        self._apply(pro_pen=on)
        log("触控笔专业模式 -> %s" % ("开" if on else "关"))

    def actToggleEnhanced_(self, sender):
        """增强模式: 开 = 连触摸屏接口一起认（手指触控）, 关 = 只认笔接口（1.1 行为）。

        默认就是开的 —— 没解锁的平板只输出笔那一路, 开着和 1.1 行为一字不差;
        解锁过的平板不用动任何开关就能用手指。关掉它主要是排查用（比如只想要笔）。
        """
        on = str(self.cfg.get("input_mode", "auto")) not in ("auto", "touch")
        self.set_input_mode("auto" if on else "pen")
        try:
            self.mi_enhanced.setState_(1 if on else 0)
        except Exception:
            pass
        try:
            st = self.engine.status()
            log("增强模式 -> %s（当前%s检测到触摸屏接口）"
                % ("开" if on else "关", "" if st.get("touch_iface") else "未"))
        except Exception:
            log("增强模式 -> %s" % ("开" if on else "关"))
        try:
            self.win.refresh(force=True)
        except Exception:
            pass

    def actToggleEnable_(self, sender):
        self.enabled = not self.enabled
        self._locker.reset()
        if self.enabled:
            rc = self.engine.start()
            if rc != 0:
                self._first_run_guide(rc)
        else:
            self._end_panel_session()
            self.engine.stop()
        self.cfg["enabled"] = self.enabled
        save_cfg(self.cfg)
        self._reflect()
        # 暂停时通知控制器恢复本会话持有的校正，并核对结果。
        self._tick_position()

    def actClearCounters_(self, sender):
        self.engine.zero_counters()      # 连 Bridge 的计数一起清 (HID 线程在动那批字段)
        log("计数已清零")

    def actNatural_(self, sender):
        self.set_natural(str(sender.representedObject()))

    def actGain_(self, sender):
        self.set_gain(sender.representedObject())

    def actUnknown_(self, sender):
        self._apply(allow_unknown=not self.cfg["allow_unknown"])

    def actDispAllow_(self, sender):
        """允许管理未实测的屏幕 (默认关: 多屏环境里认错屏的代价太大)"""
        self._apply(display_allow_unknown=not self.cfg["display_allow_unknown"])
        self._sync_display(force=True)
        self._sync_target_menu(force=True)      # 「平板那块屏」这一项跟着它出现/消失

    # ---------------- 光标基准屏 ----------------

    @objc.python_method
    def target_choices(self):
        """「光标基准屏」的条目 (值, 标题) —— 菜单与高级选项共用这一份。

        值 = "auto"(跟随光标) / "tablet"(平板那块屏) / "<displayID>"(具体某块屏)。
        """
        return DP.target_choices(allow_unknown=bool(self.cfg["display_allow_unknown"]))

    @objc.python_method
    def set_target(self, value):
        """把笔的绝对坐标铺到哪块屏上 —— 决定笔能不能到别的屏去。

        "auto"   不接管坐标: 光标在哪块屏, 笔就在那块屏生效 (老行为, 默认)
        其它值   接管坐标: 笔移到哪, 光标就在那块屏上到哪 —— 多屏时靠它换屏
        """
        value = str(value or DP.TARGET_AUTO)
        if value == str(self.cfg.get("target_display") or DP.TARGET_AUTO):
            return
        self._apply(target_display=value)
        r = getattr(self.engine, "target", None) or {}
        log("光标基准屏 -> %s (%s)" % (r.get("label", value), value))
        if r.get("note"):
            log("光标基准屏提示: %s" % r["note"])
        self._sync_target_menu(force=True)
        try:
            self.win.refresh(force=True)
            self.win.adv.refresh(force=True)
        except Exception:
            pass

    def actTarget_(self, sender):
        """菜单里选了「光标基准屏」—— tag 是 _tgt_opts 里的下标 (和显示缩放同一套)"""
        opts = list(self._tgt_opts)
        i = max(0, int(sender.tag()))
        if i < len(opts):
            self.set_target(opts[i][0])

    def actDragPen_(self, sender):
        """拖拽位置源改用笔的绝对坐标 (高级选项; 系统光标拖不动时才需要)"""
        self._apply(drag_pen=not bool(self.cfg["drag_pen"]))

    # ---------------- 开机自启 / 详细日志 ----------------

    def actAutostart_(self, sender):
        want = not bool(self.cfg["autostart"])
        ok, msg = AS.set_enabled(want)
        self.cfg["autostart"] = bool(want and ok)
        save_cfg(self.cfg)
        log("开机自启 -> %s: %s" % ("开" if want else "关", msg))
        self._reflect()
        if not ok:
            self._warn("开机自启没设置成功", "%s\n\n(已记进日志: %s)" % (msg, LOG_PATH))
        elif want and "批准" in msg:
            AS.open_login_items()      # 需要用户去系统设置里点一下, 直接把他送过去

    def actDebugLog_(self, sender):
        self._apply(debug_log=not bool(self.cfg["debug_log"]))
        self.engine.set_debug(self.cfg["debug_log"])
        log("详细日志 -> %s" % ("开" if self.cfg["debug_log"] else "关"))

    # ---------------- 菜单开关护栏 ----------------

    def menuWillOpen_(self, menu):
        """菜单开始显示: 标记住, 期间不碰任何菜单项 (见 tick_)。"""
        self._menu_open = True
        log("菜单已打开")

    def menuDidClose_(self, menu):
        self._menu_open = False
        # 菜单开着这段时间攒下的半按 / 划动残留丢掉, 免得带进下一次触摸
        try:
            self.engine.reset_transient()
        except Exception as e:
            log("菜单关闭复位失败: %r" % (e,))
        log("菜单已关闭")

    # ---------------- 显示缩放 ----------------

    @objc.python_method
    def _warn(self, title, body):
        if os.environ.get("DPTOUCH_NO_ALERT"):
            log("!! %s: %s" % (title, body))     # 无头模式: 只记日志, 不弹窗
            return
        a = NSAlert.alloc().init()
        a.setMessageText_(title)
        a.setInformativeText_(body)
        a.addButtonWithTitle_("好")
        a.runModal()

    @objc.python_method
    def _remember_prev(self, tgt, prev):
        """记下切换前那档, 让「退回」变成一键来回 (并且绑身份, 插拔后不会张冠李戴)"""
        if not prev:
            return
        self._apply(display_saved={"vendor": tgt["vendor"], "model": tgt["model"],
                                   "panel_key": DP.panel_key(tgt), "rotation": tgt.get("rotation", 0),
                                   "name": tgt["name"], "w": prev["w"], "h": prev["h"],
                                   "hz": prev["hz"], "hidpi": prev["hidpi"]})

    @objc.python_method
    def _after_display_change(self):
        """换尺寸后绝对坐标的归一化基准就变了 -> 重建 Bridge (不碰 IOHIDManager, 笔不中断)"""
        try:
            w, h = self.engine.resync_display()
            log("坐标范围已按 UI %dx%d 刷新" % (w, h))
        except Exception as e:
            log("刷新坐标范围失败: %r" % (e,))
        self._sync_display(force=True)

    def actDisplayScale_(self, sender):
        i = int(sender.tag())
        if (self.mirror_preview.busy or not 0<=i<min(len(self._disp_opts),len(self.mi_disp))
                or self.mi_disp[i] is not sender):
            return
        before = DP.catalog_key(self._disp_tgt,self._disp_opts)
        self._sync_display(force=True)
        if DP.catalog_key(self._disp_tgt,self._disp_opts)!=before:
            self._warn("显示器或档位已变化","已重新扫描，请核对后再选择档位。")
            return
        self.apply_display_index(i)

    def actEndDisplayPreview_(self, sender):
        self.mirror_preview.stop()

    def actShowModeTrial_(self, sender):
        MODE_TRIAL.reveal(self)

    def actDisplayPlacement_(self, sender):
        PICTURE.interrupt(self)
        PLACEMENT.open_panel(self)

    @objc.python_method
    def remember_desk(self,angle,favorite):
        value = DESK.update(self.cfg.get("desk_favorites"),angle,favorite)
        # A local preset only. Do not reconfigure input or a connected display.
        if not save_cfg(dict(self.cfg,desk_favorites=value)):
            return False
        self.cfg["desk_favorites"] = value
        return True

    @objc.python_method
    def apply_display_index(self, i):
        """切到「显示缩放」列表里的第 i 档 —— 菜单与窗口共用这一条路径。

        返回 True = 已经在这一档(或切换成功)。已经在的那档直接返回: 窗口的下拉每次
        重建都会重新选一次, 不能因为这个平白跑一遍显示器配置事务。
        """
        PICTURE.interrupt(self)
        if self.mirror_preview.busy:
            return False
        tgt = self._disp_tgt
        if tgt is None or not (0 <= i < len(self._disp_opts)):
            return False
        m = self._disp_opts[i]
        panel = DP.panel_native(tgt)
        cur = DP.current(tgt["id"])
        if not cur:
            self._warn("无法读取当前档位", "请等待显示器连接稳定后再试。")
            return False
        if DP.mode_key(m) == DP.mode_key(cur):
            log("显示缩放: 已经是 %s, 不动" % DP.label(m, panel))
            return True
        r = DP.apply(tgt["id"], m["ref"], m["w"], m["h"], m["hz"],
                     allow_unverified=self.cfg["display_allow_unknown"], hidpi=m["hidpi"], expected=tgt)
        log("显示缩放 -> %s | %s" % (DP.label(m, panel), r["msg"]))
        if not r["ok"]:
            self._warn("切换失败", r["msg"])
            return False
        self._remember_prev(tgt, r.get("prev"))
        self._after_display_change()
        return True

    def actDisplayRestore_(self, sender):
        PICTURE.interrupt(self)
        if self.mirror_preview.busy:
            return
        saved = self.cfg.get("display_saved")
        tgt = self._disp_tgt
        if not saved or tgt is None:
            return
        if not DP.can_restore(saved, tgt):
            self._warn("无法退回原档位", "请确认已连接同一块平板，且屏幕方向和镜像设置与切档前一致。")
            return
        m = DP.find_mode(tgt["id"], saved["w"], saved["h"], hz=saved.get("hz"),
                         hidpi=saved.get("hidpi"))
        if m is None:
            self._warn("这一档系统不通过 API 给",
                       "UI %d×%d 不在 CGDisplayCopyAllDisplayModes 的枚举结果里"
                       "（面板原生 1x 档就是这样）。\n\n"
                       "请用「打开「显示器」设置…」在系统设置里选回去。"
                       % (saved["w"], saved["h"]))
            return
        panel = DP.panel_native(tgt)
        r = DP.apply(tgt["id"], m["ref"], m["w"], m["h"], m["hz"],
                     allow_unverified=self.cfg["display_allow_unknown"], hidpi=m["hidpi"], expected=tgt)
        log("显示缩放 退回 -> %s | %s" % (DP.label(m, panel), r["msg"]))
        if not r["ok"]:
            self._warn("退回失败", r["msg"])
            return
        self._remember_prev(tgt, r.get("prev"))      # 再点一次就切回去 = 一键来回
        self._after_display_change()

    def actDisplayRescan_(self, sender):
        self._sync_display(force=True)
        log("显示: 已重新扫描 (%s)"
            % (self._disp_tgt["name"] if self._disp_tgt else "未找到平板屏"))

    def actDisplayAllowUnknown_(self, sender):
        self._apply(display_allow_unknown=not self.cfg["display_allow_unknown"])
        log("显示: 允许管理未实测的屏 = %s" % self.cfg["display_allow_unknown"])
        self._sync_display(force=True)

    def actOpenDisplaySettings_(self, sender):
        open_prefs(DISPLAY_PREFS_URLS)

    # ---------------- 设置窗口打交道的入口 ----------------
    # 窗口不自己留状态: 读 app.engine / app.cfg / app.enabled, 写一律走这里的方法。

    @objc.python_method
    def log(self, msg):
        log(msg)

    @objc.python_method
    def open_settings(self):
        self.win.show()

    # ---------------- 启动引导 ----------------

    @objc.python_method
    def show_onboarding(self, resume=False):
        """打开启动引导（首次启动自动，之后从「运行与诊断」重看）。

        引导是主窗口里的一层覆盖：整个应用窗口都被它占满，退出后回到设置页。
        resume=True 时从配置里记住的那一步接着走（权限要重启才生效的场景）。
        """
        ctl = self.win.open_onboarding(resume=resume)
        log("启动引导: 已打开 (第 %d 步)" % (ctl.index + 1))
        return ctl

    @objc.python_method
    def set_appearance_mode(self, mode):
        """切换外观: system / light / dark。底色是烘焙进 CALayer 的，必须整窗重建。"""
        mode = str(mode or "system")
        if mode not in ("system", "light", "dark"):
            mode = "system"
        _sync_system_appearance(mode)
        self._apply(appearance=mode)
        try:
            self.win._relayout(animate=False)
        except Exception as e:
            log("切换外观后重排失败: %r" % (e,))
        log("外观 -> %s" % mode)
        return mode

    def actToggleViz_(self, sender):
        self.toggle_viz()

    @objc.python_method
    def toggle_viz(self):
        """开/关系统级触控覆盖层；返回新状态。"""
        if self._viz is None:
            import dptouch_touchviz as TV
            self._viz = TV.TouchOverlay(self.engine, log=log)
        on = self._viz.toggle()
        log("触控可视化: %s" % ("开" if on else "关"))
        if on and self._viz.own_front():
            try:
                self.win.toast("已开启 · 覆盖层显示在所有窗口之上", 3.2)
            except Exception:
                pass
        try:
            self._reflect()
            if self.win is not None:
                self.win.set_viz_state(on)
        except Exception:
            pass
        return on

    def actOpenWindow_(self, sender):
        self.open_settings()

    def actQuickStart_(self,sender):
        QUICK.begin(self.win)
        self.open_settings()

    def actQuickPin_(self,sender):
        QUICK.menu_pin(self,sender)

    @objc.python_method
    def remember_quick(self,values):
        items = list(SHORTCUTS.clean(values))
        if not save_cfg(dict(self.cfg,dp_quick=items)):
            return False
        self.cfg["dp_quick"] = items
        QUICK.sync_menu(self)
        return True

    @objc.python_method
    def autostart_status(self):
        """开机自启的**系统实际状态** (用户可能在系统设置里改过, 不能只看 cfg)。"""
        try:
            return AS.status()
        except Exception as e:
            return {"enabled": False, "detail": "状态读不出来: %r" % (e,)}

    @objc.python_method
    def perm_step(self, i):
        """窗口里第 i 步的「打开设置」: 0 = 辅助功能, 1 = 输入监控。

        只有用户点这一步的时候才去打开面板 / 触发系统弹窗 —— 不代他做决定。
        """
        if int(i) == 0:
            self.actOpenAx_(None)
        else:
            self.actOpenInput_(None)

    @objc.python_method
    def set_bind(self, gesture, action):
        """改一个手势绑的动作 (窗口下拉与「恢复默认」都走这里)。"""
        if gesture not in HB.DEFAULT_BINDS or action not in HB.BIND_TITLES:
            return
        kw = {HB.bind_key(gesture): action}
        # 「停住不动」的判定时长本来就是 0 (=关) 的话, 绑上动作顺手把它打开 ——
        # 否则用户绑了却永远触发不了, 看着就是"没反应"。
        if gesture == "hold" and action != "none" and not int(self.cfg.get("rc_hold_ms") or 0):
            kw["rc_hold_ms"] = 800
        self._apply(**kw)
        log("按键绑定: %s -> %s" % (HB.gesture_title(gesture), HB.action_title(gesture, action)))

    @objc.python_method
    def reset_binds(self):
        """「恢复默认」: 写回 DEFAULT_BINDS (默认 = 本工具一直以来的行为)。"""
        self._apply(**{HB.bind_key(g): a for g, a in HB.DEFAULT_BINDS.items()})
        log("按键绑定: 已恢复默认")

    @objc.python_method
    def set_natural(self, key):
        if key not in E.NATURAL_OPTS:
            return
        self._apply(natural=key)
        log("滚动方向 -> %s" % key)

    @objc.python_method
    def _tablet_event(self, event):
        from dptouch_event_source import from_tablet
        return self.enabled and not self._quitting and from_tablet(event, self.engine)

    @objc.python_method
    def _keyboard_connected(self):
        return (self.enabled and not self._quitting and self.engine.running and
                any(known for _, _, _, known in self.engine.devices))

    @objc.python_method
    def icon_check_ready(self):
        return bool(self._keyboard_connected() and _GESTURE_BRIDGE and _GESTURE_BRIDGE.can_check())

    @objc.python_method
    def _queue_function_key(self, number):
        # Do not call AppKit, CoreAudio or Accessibility from the event tap.
        from Foundation import NSOperationQueue
        session = self.engine.started_at
        queued = time.monotonic()
        interval = self.icon_check.claim()

        def perform():
            if (time.monotonic() - queued < 1 and self._keyboard_connected() and
                    self.icon_check.snapshot()[0] is None and self.icon_check.claim() is interval and
                    self.engine.started_at == session):
                self.function_keys.perform(number)

        NSOperationQueue.mainQueue().addOperationWithBlock_(perform)

    def applicationDidChangeScreenParameters_(self, notification):
        # AppKit may relocate windows to another display during a disconnect.
        PICTURE.interrupt(self)
        INPUT_CHECK.close(self)
        PRESSURE.close(self)
        DIGITIZER.close(self)
        EXT.notify(self, "display", log)
        self._disp_tick = self._tgt_tick = 0
        PEN_GUIDE.discard(self)
        self.brightness_probe.cancel()
        self.function_keys.sync(False)

    @objc.python_method
    def set_keyboard_fn_icons(self, on):
        self.cfg["keyboard_fn_icons"] = bool(on)
        save_cfg(self.cfg)

    @objc.python_method
    def set_smooth_scroll(self, on):
        self._apply(smooth_scroll=bool(on))
        sm = getattr(self, "smoother", None)
        if sm is not None:
            if on:
                sm.start()
            else:
                sm.stop()
        log("平滑滚动 -> %s" % ("开" if on else "关"))

    @objc.python_method
    def set_scroll_feel(self, profile, speed):
        profile, speed = SCROLL.settings(profile, speed)
        if self.smoother is not None:
            self.smoother.feel = (profile, speed)
        self.cfg.update(smooth_profile=profile, smooth_speed=speed)
        save_cfg(self.cfg)

    @objc.python_method
    def set_gain(self, g):
        try:
            g = float(g)
        except Exception:
            return
        if not any(abs(g - v) < 1e-9 for v, _ in GAINS):
            return
        self._apply(gain=g)
        log("滚动速度 -> %.2gx" % g)

    @objc.python_method
    def set_hold_ms(self, ms):
        """「停住再滑」判定多久算停住 (ms)"""
        import hid_bridge as HB2
        try:
            ms = int(ms)
        except Exception:
            return
        if ms not in HB2.HOLD_MS_OPTS:
            return
        self._apply(hold_ms=ms)
        log("「停住再滑」判定 -> %d ms" % ms)

    @objc.python_method
    def set_rc_hold(self, ms):
        """「停住不动」判定多久 (0 = 关)"""
        import hid_bridge as HB2
        try:
            ms = int(ms)
        except Exception:
            return
        if ms not in HB2.RC_HOLD_MS_OPTS:
            return
        self._apply(rc_hold_ms=ms)
        log("「停住不动」判定 -> %s" % ("关" if not ms else "%.1f s" % (ms / 1000.0)))

    @objc.python_method
    def set_input_mode(self, mode):
        """输入模式: auto | pen | touch（认哪种 HID 接口; 改完会重建管理器, 笔会断一下）"""
        import hid_bridge as HB2
        mode = str(mode or "")
        if mode not in HB2.INPUT_MODES:
            return
        if mode == self.cfg.get("input_mode"):
            return
        self._apply(input_mode=mode)
        log("输入模式 -> %s" % HB2.input_mode_title(mode))

    @objc.python_method
    def native_touch_active(self):
        st = self.engine.status()
        return bool(st.get("touch_iface") and st.get("native_touch"))

    @objc.python_method
    def set_touch_mode(self, mode, acknowledged=False):
        from dptouch_mode import POLICIES, modern
        if mode not in POLICIES:
            return False
        if mode == "legacy" and modern() and not acknowledged:
            return False
        self._apply(touch_mode=mode, legacy_touch_ack=bool(mode == "legacy" and acknowledged))
        self.edid.reconfigure()
        self._tick_position()
        return True

    @objc.python_method
    def set_native_touch(self, on):
        """原生触控模式: 开 = 手指事件由 macOS 系统直接处理 (桥接只计数不合成,
        否则与系统双发); 关 = 老行为 (桥接模拟)。笔路径两种模式下一字不改。

        开这个开关不会替用户在系统里开触控手势 —— 那一步在系统设置 (设置页里有
        「打开『显示器』设置…」入口)。
        """
        # Compatibility entry point never bypasses legacy acknowledgement.
        return self.set_touch_mode("native" if on else "legacy")

    @objc.python_method
    def set_edid_correct(self, on):
        """位置校正 (EDID 几何 B): 开 = 管理平板屏的物理尺寸 override,
        关 = 恢复工厂 EDID。目标必须唯一匹配且没有第三方 override, 否则拒绝。"""
        on = bool(on)
        if on == bool(self.cfg.get("edid_correct")):
            return
        self._apply(edid_correct=on)
        self.edid.reconfigure()
        self._tick_position()
        log("位置校正 -> %s" % ("开" if on else "关"))
        try:
            self.win.refresh(force=True)
        except Exception:
            pass

    @objc.python_method
    def edid_status(self):
        """位置校正控制器现状 (设置页状态行 / 诊断共用这一份)。"""
        try:
            return self.edid.status()
        except Exception as e:
            return {"state": "unsupported", "detail": "控制器不可用: %r" % (e,),
                    "helper": None, "helper_ok": False}

    def actOpenTouchSettings_(self, sender):
        open_prefs(["x-apple.systempreferences:com.apple.Touch-Settings.extension"])

    def actOpenZoomSettings_(self, sender):
        if not open_prefs(ZOOM_PREFS_URLS):
            self.win.toast("请打开「系统设置 → 无障碍 → 缩放」")

    @objc.python_method
    def start_calibration(self):
        """User measurement route is withdrawn; stale callers fail closed."""
        return False

    @objc.python_method
    def _poll_calibration(self):
        """Do not resume or analyze a historical user measurement session."""
        return None

    @objc.python_method
    def relaunch_cmd(self):
        """重启用什么命令: 装在 .app 里就 open -a 那个 bundle, 开发态就直接跑脚本。

        单独抽出来是为了能被无头自检验到 —— 真跑一次会把 App 重启掉, 没法在自检里做。
        """
        try:
            bundle = NSBundle.mainBundle().bundlePath()
        except Exception:
            bundle = ""
        if bundle.endswith(".app"):
            return "/usr/bin/open -a %s" % shlex.quote(bundle)
        if sys.argv and sys.argv[0]:
            return "%s %s" % (shlex.quote(sys.executable),
                              shlex.quote(os.path.abspath(sys.argv[0])))
        return ""

    @objc.python_method
    def actRelaunch_(self, sender=None):
        """重启本程序 —— 授权后 TCC 要求新进程才生效, 这一步本来要用户自己去退出再打开。"""
        log("重启: 由设置窗口里的「立即重启」触发")
        self._end_panel_session(exiting=True)
        try:
            self.edid.shutdown("重启")
        except Exception as e:
            log("EDID 控制器退出失败: %r" % (e,))
        try:
            self.engine.stop()
        except Exception:
            pass
        cmd = self.relaunch_cmd()
        if cmd:
            # 先退再起: 锁文件随进程退出释放, 睡 1 秒保证新实例能拿到锁
            subprocess.Popen(["/bin/sh", "-c", "sleep 1; " + cmd])
        try:
            sys.stdout.flush()
        except Exception:
            pass
        os._exit(0)      # 硬退: 不让半死的 AppKit 会话拖住重启

    # ---------------- 插件: 屏幕键盘（TouchKeys） ----------------
    @objc.python_method
    def _plug_sync(self):
        """把插件状态写回菜单。菜单显示期间不动（AppKit 会卡住会话）。"""
        if getattr(self, "_menu_open", False):
            return
        it = getattr(self, "mi_plug_kb", None)
        if it is None:
            return
        rec = PLUG.installed()
        keyboard = (self._plug_pending or {}).get("pid") == PLUG.DEFAULT_ID
        if keyboard and self._plug_busy == "check":
            title = "屏幕键盘：正在查询版本…"
        elif keyboard and self._plug_busy == "install":
            title = "屏幕键盘：正在安装…"
        elif rec:
            title = ("屏幕键盘：收起" if (self._plug_ctl is not None
                                       and self._plug_ctl.is_visible)
                     else "屏幕键盘：显示")
        else:
            title = "屏幕键盘：未安装…"
        if it.title() != title:
            it.setTitle_(title)
        self.mi_plug_auto.setEnabled_(bool(rec))
        if rec and self._plug_ctl is not None:
            self.mi_plug_auto.setState_(1 if getattr(self._plug_ctl, "auto", False) else 0)
        else:
            self.mi_plug_auto.setState_(0)
        self.mi_plug_uninstall.setEnabled_(bool(rec) and not self._plug_busy)
        self.mi_plug_check.setEnabled_(not self._plug_busy)
        EXT.sync_menu(self)
        self._sync_kb_item()

    @objc.python_method
    def _sync_kb_item(self):
        """装了插件就在状态栏放一个键盘图标：单击直接呼出/收起，不用先开菜单。"""
        rec = PLUG.installed()
        bar = NSStatusBar.systemStatusBar()
        if rec is None:
            if self.kb_item is not None:
                bar.removeStatusItem_(self.kb_item)
                self.kb_item = None
                log("状态栏键盘图标已移除")
            return
        if self.kb_item is None:
            it = bar.statusItemWithLength_(NSVariableStatusItemLength)
            btn = it.button()
            btn.setToolTip_("屏幕键盘（TouchKeys）")
            btn.setTarget_(self)
            btn.setAction_("actKeyboardPlugin:")
            self.kb_item = it
            log("状态栏键盘图标已添加")
        on = self._plug_ctl is not None and self._plug_ctl.is_visible
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "keyboard.fill" if on else "keyboard", None)
        if img is not None:
            cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(15.0, 0.0)
            img = img.imageWithSymbolConfiguration_(cfg)
            img.setTemplate_(True)
            self.kb_item.button().setImage_(img)
        else:
            self.kb_item.button().setTitle_("⌨")

    @objc.python_method
    def _plug_ensure(self, pid="touchkeys", force=False):
        """加载插件包并建控制器（主线程）。"""
        ctl = self._plug_ctls.get(pid)
        if ctl is not None and not force:
            return ctl
        if ctl is not None and force:
            try:
                ctl.close()
            except Exception:
                pass
        _cached = pid in self._plug_ctls
        mod = PLUG.load(pid)
        if force and _cached:
            log("插件 %s 的代码已在进程内，更新将在重启 App 后生效" % pid)
        ctl = mod.create(on_hide=self._plug_on_hide, log=log)
        self._plug_ctls[pid] = ctl
        if pid == "touchkeys":
            self._plug_mod, self._plug_ctl = mod, ctl
        log("插件已加载: %s %s" % (pid, getattr(mod, "VERSION", "?")))
        return ctl

    @objc.python_method
    def _plug_on_hide(self):
        self._plug_sync()
        self.win.market_changed(full=False)

    def actDisplayPlugin_(self, sender):
        pid = str(sender.representedObject())
        if PLUG.display_ready(pid, PLUG.installed(pid)):
            self.actPluginToggle_(pid)

    @objc.python_method
    def _plug_warn_perm(self):
        """插件跑在宿主进程里：宿主没权限时按键会被系统静默丢弃。"""
        try:
            ok = bool(self.engine.ax_trusted())
        except Exception:
            ok = True
        if ok:
            return
        self._warn("还差一步授权",
                   "屏幕键盘要在本进程里合成按键，需要「设备控制和数据访问」权限：\n\n"
                   "系统设置 → 隐私与安全性 → 设备控制和数据访问 → 打开 Mipad DP Touch\n\n"
                   "授权后要退出并重新打开 App 才生效。")

    def actKeyboardPlugin_(self, sender):
        if self._plug_busy:
            return
        if PLUG.installed():
            try:
                ctl = self._plug_ensure()
            except Exception as e:
                log("插件加载失败: %r" % (e,))
                self._warn("插件加载失败",
                           "%s\n\n可以在「插件 → 卸载屏幕键盘插件…」后重新安装。" % e)
                return
            ctl.toggle()
            if ctl.is_visible:
                self._plug_warn_perm()
            self._plug_sync()
            return
        # 没装：先去后台查发版信息，再让用户确认（不静默下载）
        self.actPluginInstall_(PLUG.DEFAULT_ID)

    @objc.python_method
    def plugin_controller(self, pid):
        """给窗口的插件页取控制器（按需加载）。"""
        return self._plug_ensure(pid)

    def actPluginToggle_(self, pid):
        if not pid or self._plug_busy:
            return
        PICTURE.interrupt(self)
        # 声明了 page 的插件：不弹独立窗口，直接切到侧栏那一页
        try:
            page = PLUG.page_meta(pid)
        except Exception:
            page = None
        if page:
            key = "plugin:%s" % pid
            if self.win.page == key:
                self.win.page = "overview"
            else:
                try:
                    self._plug_ensure(pid)
                except Exception as e:
                    log("插件加载失败(%s): %r" % (pid, e))
                    self._warn("插件加载失败", "%s\n\n可以在「插件与工具」里卸载后重装。" % e)
                    return
                self.win.page = key
            self.win._relayout(animate=False)
            try:
                self.win.market_changed(full=False)
            except Exception:
                pass
            return
        try:
            ctl = self._plug_ensure(pid)
        except Exception as e:
            log("插件加载失败(%s): %r" % (pid, e))
            self._warn("插件加载失败", "%s\n\n可以在「插件与工具」里卸载后重装。" % e)
            return
        try:
            EXT.toggle(self,pid,ctl)
        except Exception as e:
            self._warn("插件未能打开", str(e))
            return
        self._plug_sync()
        try:
            self.win.market_changed(full=False)
        except Exception:
            pass

    def actPluginInstall_(self, pid):
        if not pid or self._plug_busy:
            return
        self._plug_busy = "check"
        self._plug_pending = {"pid": pid}
        self._plug_sync()
        try:
            self.win.market_changed()
        except Exception:
            pass
        threading.Thread(target=self._plug_worker_check, args=(pid,), daemon=True).start()

    def actPluginUpdate_(self, pid):
        """检查该插件是否有新版；有就走安装流程，没有就提示已是最新。"""
        self.actPluginInstall_(pid)

    def actPluginUninstall_(self, pid):
        if not pid or self._plug_busy:
            return
        rec = PLUG.installed(pid)
        if not rec:
            return
        meta = PLUG.get(pid)
        kept = "笔记和附件" if pid == "touchcanvas" else "插件数据"
        if PLUG.display_plugin(pid):
            if not EXT.may_uninstall(self, meta):
                return
        elif self._ask("卸载%s插件？" % meta["name"],
                     "仅移除插件程序，保留%s。重新安装后可继续使用。\n\n数据目录\n%s"
                     % (kept, os.path.join(PLUG.plugin_root(pid), "data")), ["卸载", "取消"]) != 0:
            return
        ctl = self._plug_ctls.pop(pid, None)
        try:
            if ctl is not None:
                ctl.close()
        except Exception:
            pass
        ok = PLUG.uninstall(pid)
        if ok:
            self._plug_versions.pop(pid, None)
        if pid == "touchkeys":
            self._plug_mod = self._plug_ctl = None
        # 卸载后它的侧栏页没了：别把用户留在空页上
        if self.win.page == "plugin:%s" % pid:
            self.win.page = "overview"
        log("插件卸载(%s): %s" % (pid, "成功" if ok else "失败"))
        if not ok:
            self._warn("卸载失败", "未能完整移除插件程序，请重启后重试。请保留 data 目录。")
        self._plug_sync()
        try:
            self.win.market_changed()
        except Exception:
            pass

    # ---------------- 外部工具（官方下载 / 官网） ----------------

    def actToolDownload_(self, tid):
        """下载外部工具的官方安装包：不镜像、不打包、不静默安装。"""
        if not tid or self._tool_busy:
            return
        meta = PLUG.tool(tid)
        dest = os.path.expanduser("~/Downloads/%s.dmg" % meta["name"])
        body = ("会从官方地址下载安装包：\n%s\n\n保存到：%s\n\n"
                "下载完成后会校验签名并打开安装包，需要你手动拖进「应用程序」。" % (meta["url"], dest))
        if self._ask("下载%s？" % meta["name"], body, ["下载", "取消"]) != 0:
            return
        self._tool_busy = tid
        self._tool_progress = (0, 0)
        try:
            self.win.market_changed()
        except Exception:
            pass
        threading.Thread(target=self._tool_worker_download, args=(tid, dest),
                         daemon=True).start()

    @objc.python_method
    def _tool_worker_download(self, tid, dest):
        meta = PLUG.tool(tid)
        try:
            def prog(done, total):
                self._tool_progress = (done, total)
            PLUG.download_file(meta["url"], dest, progress=prog)
            ok, why = self._verify_dmg(dest)
            out = {"ok": ok, "why": why, "path": dest}
        except Exception as e:
            out = {"ok": False, "why": "%s: %s" % (e.__class__.__name__, e), "path": dest}
        self._tool_in = (tid, out)

    @objc.python_method
    def _verify_dmg(self, path):
        """DMG 格式 + 挂载后校验 App 签名与 Team ID（小米 DG75VEYT9V）。"""
        import shutil
        import subprocess
        import tempfile
        if not path.endswith(".dmg") or not os.path.exists(path) or os.path.getsize(path) < (1 << 20):
            return False, "文件不是有效的 DMG"
        mnt = tempfile.mkdtemp(prefix="dptouch-dmg-")
        try:
            r = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly",
                                "-mountpoint", mnt, path],
                               capture_output=True, text=True)
            if r.returncode != 0:
                return False, "挂载失败: %s" % ((r.stderr or r.stdout).strip()[:200])
            app = None
            for root, dirs, _files in os.walk(mnt):
                for d in dirs:
                    if d.endswith(".app"):
                        app = os.path.join(root, d)
                        break
                if app:
                    break
            if not app:
                return False, "安装包里没有 App"
            v = subprocess.run(["codesign", "--verify", "--deep", "--strict", app],
                               capture_output=True, text=True)
            if v.returncode != 0:
                return False, "签名校验失败: %s" % ((v.stderr or "").strip()[:200])
            d = subprocess.run(["codesign", "-dv", "--verbose=4", app],
                               capture_output=True, text=True)
            txt = (d.stderr or "") + (d.stdout or "")
            if "DG75VEYT9V" not in txt:
                return False, "签名 Team ID 不是小米"
            return True, ""
        finally:
            subprocess.run(["hdiutil", "detach", "-force", mnt], capture_output=True)
            shutil.rmtree(mnt, ignore_errors=True)

    @objc.python_method
    def _tool_after_download(self, tid, out):
        self._tool_busy = ""
        self._tool_progress = (0, 0)
        meta = PLUG.tool(tid)
        if not out.get("ok"):
            self._warn("下载%s失败" % meta["name"],
                       "%s\n\n可以打开官网手动下载：%s" % (out.get("why") or "原因不明", meta["page"]))
        else:
            self._ask("下载完成",
                      "安装包已保存到：\n%s\n\n即将打开安装包，请把「%s」拖进「应用程序」。"
                      % (out["path"], meta["name"]), ["打开", "稍后"])
            try:
                NSWorkspace.sharedWorkspace().openFile_(out["path"])
            except Exception:
                pass
        try:
            self.win.market_changed()
        except Exception:
            pass

    def actToolOpen_(self, tid):
        from Foundation import NSURL
        meta = PLUG.tool(tid)
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(meta["page"]))

    def actToolRelease_(self, tid):
        """打开外部工具的发行页。"""
        try:
            from Foundation import NSURL
            meta = PLUG.tool(tid)
            url = meta.get("release") or ""
            if url:
                NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(url))
        except Exception as e:
            self.log("打开发行页失败: %r" % (e,))

    def actToolShot_(self, tid):
        """放大外部工具的运行截图（点击 / ESC 关闭）。"""
        try:
            meta = PLUG.tool(tid)
            UI.show_shot(meta.get("shot") or "")
        except Exception as e:
            self.log("放大预览失败: %r" % (e,))

    def actPluginCheck_(self, sender):
        """手动查询所有已安装官方插件。每一项仍由用户在扩展页单独确认。"""
        if self._plug_busy:
            return
        pids = PLUG.installed_projects()
        if not pids:
            self._warn("没有可检查的插件", "请先在「扩展」中安装需要的插件。")
            return
        self._plug_busy = "updates"
        self._plug_sync()
        self.win.market_changed()
        threading.Thread(target=self._plug_worker_updates, args=(pids,), daemon=True).start()

    @objc.python_method
    def _plug_worker_updates(self, pids):
        try:
            versions = PLUG.check_projects(pids)
        except Exception as exc:
            log("插件版本查询失败: %s" % type(exc).__name__)
            versions = dict.fromkeys(pids)
        self._plug_in = ("updates", versions, None)

    @objc.python_method
    def _plug_after_updates(self, versions):
        self._plug_versions = versions
        updates, failed = [], []
        for pid, remote in versions.items():
            record = PLUG.installed(pid)
            if not record:
                continue
            name = PLUG.get(pid)["name"]
            if not remote:
                failed.append(name)
            elif PLUG.is_newer(remote, record["version"]):
                updates.append("%s  %s → %s" % (name, record["version"], remote))
        if updates:
            title = "%d 个插件可更新" % len(updates)
            body = "\n".join(updates) + "\n\n在「扩展 → 已安装」中点对应插件的「更新」。"
        elif failed:
            title = "未能完成全部检查"
            body = "已成功查询的插件没有新版本。" if len(failed) < len(versions) else ""
        else:
            title = "插件已是最新"
            body = "已检查 %d 个插件。" % len(versions)
        if failed:
            body += "\n\n暂时无法查询%s，请稍后重试。现有版本可以继续使用。" % "、".join(failed)
        self._warn(title, body.strip())

    def actKeyboardAuto_(self, sender):
        try:
            ctl = self._plug_ensure()
        except Exception as e:
            self._warn("插件加载失败", str(e))
            return
        ctl.set_auto(not getattr(ctl, "auto", False))
        if getattr(ctl, "auto", False):
            self._plug_warn_perm()
        self._plug_sync()

    def actKeyboardUninstall_(self, sender):
        self.actPluginUninstall_(PLUG.DEFAULT_ID)

    @objc.python_method
    def _plug_worker_check(self, pid="touchkeys"):
        try:
            res = PLUG.check(pid)
        except Exception as e:
            res = {"ok": False, "why": "查询出错（%s: %s）" % (e.__class__.__name__, e)}
        self._plug_in = ("check", res, pid)

    @objc.python_method
    def _plug_worker_install(self, res, pid="touchkeys"):
        try:
            rec = PLUG.install_release(res, APP_VERSION, pid, res["before"])
            out = {"ok": True, "rec": rec}
        except Exception as e:
            out = {"ok": False, "why": str(e)}
        self._plug_in = ("install", out, pid)

    @objc.python_method
    def _plug_after_check(self, res, pid="touchkeys"):
        meta = PLUG.get(pid)
        if not res.get("ok") or res.get("id") != pid:
            self._warn("插件信息查询失败", res.get("why") or "插件来源不符。")
            return
        rec = PLUG.installed(pid)
        remote = res["version"]
        self._plug_versions[pid] = remote
        action = "安装"
        if rec:
            local = rec["version"]
            if PLUG.is_newer(remote, local):
                action = "更新"
            elif PLUG.is_newer(local, remote):
                self._warn("已安装较新版本", "%s 当前为 %s，保留现有版本。" % (meta["name"], local))
                return
            elif PLUG.needs_repair(pid, rec):
                action = "重新安装"
            else:
                self._warn("已是最新", "%s 已是最新版（%s）。" % (meta["name"], local))
                return
        version = "%s → %s" % (rec["version"], remote) if rec else remote
        body = ("来源：%s\n版本：%s\n大小：%s\n\n" %
                (res["page"], version, UPD.human_size(res["size"])))
        if PLUG.display_plugin(pid):
            body += meta["access"] + "\n\n插件与 App 共用权限。"
            if meta["entry"] in sys.modules:
                body += "本次运行继续使用已加载的代码，重启 App 后使用新版本。"
            else:
                body += "确认后下载并校验，点「打开」才运行。"
        else:
            body += ("安装位置：%s\n\n插件在 App 进程内运行，共用它的「设备控制和数据访问」权限。"
                     % PLUG.plugin_root(pid))
        if self._ask("%s%s插件？" % (action, meta["name"]), body, ["下载并" + action, "取消"]) != 0:
            return
        if rec != PLUG.installed(pid):
            self._warn("安装状态已改变", "请重新检查插件版本。")
            return
        self._plug_busy = "install"
        self._plug_sync()
        self.win.market_changed()
        threading.Thread(target=self._plug_worker_install,
                         args=(dict(res, before=rec), pid), daemon=True).start()

    @objc.python_method
    def _plug_after_install(self, out, pid="touchkeys"):
        if not out.get("ok"):
            self._warn("插件安装失败", out.get("why") or "原因不明。")
            return
        rec = out.get("rec") or {}
        log("插件安装完成: %s %s" % (pid, rec.get("version")))
        display = PLUG.display_plugin(pid)
        if display:
            # Never close the previous session or show a capture/annotation surface on install.
            if PLUG.restart_required(pid, rec):
                self._warn(display["name"] + "已更新",
                           "已安装 %s。请先保存工作，重启 App 后使用新版本。" % rec["version"])
            else:
                self.win.toast(display["name"] + "已安装，点「打开」即可使用。")
            return
        if pid == "touchcanvas" and PLUG.get(pid)["entry"] in sys.modules:
            self._plug_sync()
            self.win.market_changed()
            self._warn("TouchCanvas 已更新", "已安装 %s。退出并重新打开 Mipad DP Touch 后，新版本才会生效。"
                       % rec.get("version"))
            return
        try:
            ctl = self._plug_ensure(pid, force=True)
            # 声明了侧栏页的插件：装完切到那一页，不弹独立窗口
            _page = None
            try:
                _page = PLUG.page_meta(pid)
            except Exception:
                _page = None
            if _page:
                self.win.page = "plugin:%s" % pid
                self.win._relayout(animate=False)
            else:
                ctl.show()
            if pid == "touchkeys":
                self._plug_warn_perm()
        except Exception as e:
            log("插件安装后加载失败: %r" % (e,))
            self._warn("插件已下载但加载失败", str(e))
            return
        self._plug_sync()
        try:
            self.win.market_changed()
        except Exception:
            pass

    @objc.python_method
    def _plug_tick(self):
        EXT.notify(self, "tick", log)
        t = self._tool_in
        if t:
            self._tool_in = None
            try:
                self._tool_after_download(*t)
            except Exception as e:
                log("工具下载收尾异常: %r" % (e,))
        p = self._plug_in
        if p:
            self._plug_in = None
            kind, data, pid = p
            try:
                if kind == "check":
                    self._plug_after_check(data, pid)
                elif kind == "updates":
                    self._plug_after_updates(data)
                else:
                    self._plug_after_install(data, pid)
            finally:
                # Keep the lock through the confirmation panel, including its nested event loop.
                if kind == "install" or self._plug_busy != "install":
                    self._plug_busy = ""
                    self._plug_pending = None
                    self.win.market_changed()
        if self._plug_ctl is not None:
            try:
                self._plug_ctl.tick()
            except Exception as e:
                log("插件 tick 异常: %r" % (e,))
        self._plug_sync()

    # ---------------- 检查更新 ----------------
    #
    # 职责切分: 网络与文件逻辑全在 dptouch_update 里 (纯函数, 离线可测, 见
    # tools/selftest_update.py); 这里只管「什么时候查」「弹什么」「退出之后谁去换包」。
    # 后台线程只往 self._upd_in 里放结果, 主线程每秒那一拍取走 ——
    # 从别的线程里碰 AppKit 是雷 (这台机器上踩过)。

    UPD_ITEM_TITLE = "检查更新…"
    UPD_AUTO_DELAY = 12          # 启动后先等一会儿再静默查, 不和启动抢
    UPD_INTERVAL = 24 * 3600     # 之后每天一次

    @objc.python_method
    def installed_app_path(self):
        """本程序自己的 .app 路径; 开发态 (直接跑 src/dptouch.py) 返回空串。

        更新只对装好的 App 有意义 —— 开发态没有可替换的 bundle。
        """
        try:
            b = NSBundle.mainBundle().bundlePath()
        except Exception:
            b = ""
        return b if b.endswith(".app") else ""

    @objc.python_method
    def update_due(self, now=None, last=None):
        """该不该自动查一次。判据只有这一处, 自检直接调它。"""
        if not self.cfg.get("update_auto", True):
            return False
        if not self.installed_app_path():
            return False
        if any(k.startswith("DPTOUCH_SELFTEST_") for k in os.environ):
            return False                     # 自检期间不联网, 别把自检结果搅浑
        if self._upd_busy:
            return False
        now = time.time() if now is None else now
        last = float(self.cfg.get("update_last_check") or 0) if last is None else float(last)
        if last <= 0:
            return now - self._upd_started >= self.UPD_AUTO_DELAY
        return now - last >= self.UPD_INTERVAL

    @objc.python_method
    def check_update(self, manual=False):
        if self._upd_busy:
            if manual:
                self._warn("正在忙", "上一次检查或下载还没结束, 稍等一下。")
            return False
        if not self.installed_app_path():
            if manual:
                self._warn("开发态不检查更新", "更新是给装好的 App 用的。")
            return False
        self._upd_busy = "check"
        self._upd_manual = bool(manual)
        log("检查更新: %s" % ("手动" if manual else "自动"))
        threading.Thread(target=self._upd_worker_check, daemon=True).start()
        return True

    @objc.python_method
    def _upd_worker_check(self):
        try:
            res = UPD.check(APP_VERSION)
        except Exception as e:               # 线程里抛出去的异常没人接, 兜住
            res = {"ok": False, "newer": False,
                   "why": "检查出错（%s: %s）" % (e.__class__.__name__, e)}
        self._upd_in = ("check", res)

    @objc.python_method
    def _upd_worker_download(self, res):
        try:
            dmg = UPD.new_dmg_path(res.get("version"))
            UPD.download(res["url"], dmg, progress=self._upd_set_progress,
                         expected_sha=res.get("sha256"))
            out = {"ok": True, "path": dmg}
        except Exception as e:
            out = {"ok": False, "why": str(e), "path": ""}
        self._upd_in = ("dl", out)

    @objc.python_method
    def _upd_set_progress(self, got, total):
        self._upd_progress = (got, total)     # 主线程那一拍读它改菜单项标题

    @objc.python_method
    def _refresh_check_item(self):
        it = getattr(self, "mi_check", None)
        if it is None:
            return
        want = self.UPD_ITEM_TITLE
        if self._upd_busy == "check":
            want = "正在检查更新…"
        elif self._upd_busy == "download":
            pg = self._upd_progress
            want = ("正在下载更新 %d%%" % (100 * pg[0] // pg[1])
                    if pg and pg[1] else "正在下载更新…")
        if it.title() != want:
            it.setTitle_(want)

    @objc.python_method
    def _upd_tick(self):
        """每秒那一拍: 排期 + 取后台结果 + 刷新菜单项标题。"""
        if not self._upd_busy and self.update_due():
            self.check_update(manual=False)
        p = self._upd_in
        if p:
            self._upd_in = None
            kind, data = p
            self._upd_busy = ""
            self._upd_progress = None
            if kind == "check":
                self.cfg["update_last_check"] = int(time.time())
                save_cfg(self.cfg)
                self._upd_on_check(data)
            else:
                self._upd_on_download(data)
        self._refresh_check_item()

    @objc.python_method
    def _ask(self, title, body, buttons):
        """要用户选一个的问询。返回被点按钮的下标; 无头模式返回 None。

        和 _warn 分开: 那个是「知道了」, 这个是「选一个」。
        """
        if os.environ.get("DPTOUCH_NO_ALERT"):
            log("!! %s: %s [%s] (无头模式: 不弹窗)" % (title, body, " / ".join(buttons)))
            return None
        a = NSAlert.alloc().init()
        a.setMessageText_(title)
        a.setInformativeText_(body)
        for b in buttons:
            a.addButtonWithTitle_(b)
        return int(a.runModal()) - 1000        # NSAlertFirstButtonReturn == 1000

    @objc.python_method
    def _notes_alert(self, title, headline, notes, buttons):
        """带 Markdown 渲染的弹窗：正文放进可滚动的只读文本视图。"""
        a = NSAlert.alloc().init()
        a.setMessageText_(title)
        a.setInformativeText_(headline or "")
        for b in buttons:
            a.addButtonWithTitle_(b)
        try:
            import dptouch_markdown as MD
            tv = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, 470, 250))
            tv.setEditable_(False)
            tv.setSelectable_(True)
            tv.setDrawsBackground_(True)
            tv.setBackgroundColor_(NSColor.textBackgroundColor())
            tv.setTextContainerInset_(NSMakeSize(10, 8))
            tv.textStorage().setAttributedString_(MD.to_attributed(notes))
            sv = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, 470, 250))
            sv.setHasVerticalScroller_(True)
            sv.setBorderType_(1)
            sv.setDocumentView_(tv)
            a.setAccessoryView_(sv)
        except Exception as e:
            log("更新说明渲染失败, 退回纯文本: %r" % (e,))
            a.setInformativeText_("%s\n\n%s" % (headline or "", notes or ""))
        return int(a.runModal()) - 1000

    @objc.python_method
    def _upd_on_check(self, res):
        manual = self._upd_manual
        self._upd_manual = False
        if not res.get("ok"):
            log("检查更新失败: %s" % res.get("why"))
            if manual:
                self._warn("检查更新失败", res.get("why") or "原因不明。")
            return
        v = res.get("version") or ""
        if not res.get("newer"):
            log("检查更新: 已是最新 (%s)" % v)
            if manual:
                self._warn("已是最新", "当前版本 %s 就是最新版。" % APP_VERSION)
            return
        if not manual and v and v == str(self.cfg.get("update_skip") or ""):
            log("检查更新: %s 上次选了「以后再说」, 不再自动提醒" % v)
            return
        log("检查更新: 有新版本 %s (%s %s)"
            % (v, res.get("asset") or "", UPD.human_size(res.get("size") or 0)))
        self._upd_pending = res
        headline = "当前 %s → 最新 %s%s" % (
            APP_VERSION, v,
            "（下载 %s）" % UPD.human_size(res.get("size") or 0) if res.get("size") else "")
        pick = self._notes_alert("有新版本 %s" % v, headline,
                                 res.get("notes") or "（这一版没有写更新说明）",
                                 ["下载并安装", "以后再说"])
        if pick is None:
            return
        if pick == 0:
            self._upd_download(res)
        else:
            self._apply(update_skip=v)      # 这一版不再自动提醒; 手动查还查得到
            log("更新: 用户选了「以后再说」(%s)" % v)

    @objc.python_method
    def _upd_download(self, res):
        if self._upd_busy:
            return
        self._upd_busy = "download"
        self._upd_progress = (0, res.get("size") or 0)
        self._refresh_check_item()
        log("更新: 开始下载 %s" % res.get("url"))
        threading.Thread(target=self._upd_worker_download, args=(res,), daemon=True).start()

    @objc.python_method
    def _upd_on_download(self, out):
        if not out.get("ok"):
            log("更新: 下载或校验失败 —— %s" % out.get("why"))
            self._warn("下载失败", "%s\n\n可以过一会儿再试, 或去 GitHub 页面手动下载。"
                       % out.get("why"))
            return
        log("更新: 下载并校验通过 -> %s" % out["path"])
        pick = self._ask("更新已就绪",
                         "点「立即更新」会退出程序, 自动替换并重新打开（几秒）。\n"
                         "更新后如果笔又不好使了, 在设置窗口里重新授权一次即可。",
                         ["立即更新", "稍后"])
        if pick is None:
            return
        if pick != 0:
            log("更新: 用户选了「稍后」, 安装包留在 %s" % out["path"])
            return
        self.install_update(out["path"])

    @objc.python_method
    def install_update(self, dmg):
        """写出安装脚本 -> 起一个脱离本进程的 sh 去换包 -> 硬退。

        换包不能在本进程里做: 要替换的正是正在跑的这份 bundle。脚本里每一处路径都带
        引号, 且任何一步失败都回滚 (见 dptouch_update.installer_script)。
        """
        app = self.installed_app_path()
        if not app:
            self._warn("不能自动更新", "当前不是安装版。")
            return
        try:
            script = UPD.write_installer(app, dmg, os.getpid())
        except Exception as e:
            log("更新: 写安装脚本失败 —— %r" % (e,))
            self._warn("更新失败", "写安装脚本失败：%s" % e)
            return
        log("更新: 交给后台脚本换包 (本进程 pid %d) -> %s" % (os.getpid(), script))
        self._end_panel_session(exiting=True)
        try:
            self.edid.shutdown("更新换包")
        except Exception as e:
            log("EDID 控制器退出失败: %r" % (e,))
        try:
            self.engine.stop()
        except Exception:
            pass
        subprocess.Popen(["/bin/sh", script], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL)
        try:
            sys.stdout.flush()
        except Exception:
            pass
        os._exit(0)      # 硬退: 脚本在等这个 pid 消失

    def actCheckUpdate_(self, sender=None):
        self.check_update(manual=True)

    def actUpdateAuto_(self, sender=None):
        self._apply(update_auto=not bool(self.cfg.get("update_auto", True)))
        log("自动检查更新 -> %s" % ("开" if self.cfg.get("update_auto", True) else "关"))

    def actOpenAx_(self, sender):
        import hid_bridge as H
        open_prefs(AX_PREFS_URLS)
        H.ax_request_permission(True)

    def actOpenInput_(self, sender):
        open_prefs(INPUT_PREFS_URLS)

    def actRecheck_(self, sender):
        """授权后 macOS 要求进程重启才生效 —— 这里重建 HID 连接并刷新权限状态。"""
        rc = self.engine.restart()
        self.engine.reset_counters()
        self._reflect()
        log("重新检测: IOHIDManagerOpen rc=%d | 辅助功能=%s"
            % (rc, self.engine.status()["ax"]))
        if rc == 0:
            body = "拿笔在平板上轻点一下试试。"
        else:
            body = ("去「系统设置 → 隐私与安全性 → 输入监控」把 %s 打开, 再点一次。\n"
                    "(HID rc=%d)" % (APP_NAME, rc))
        a = NSAlert.alloc().init()
        a.setMessageText_("就绪" if rc == 0 else "还差一项权限")
        a.setInformativeText_(body)
        a.addButtonWithTitle_("好")
        a.runModal()

    def actOpenKeyboardSettings_(self, sender):
        """跳到系统设置「无障碍 → 键盘」那一页（只跳转，不代用户点开关）。

        系统那套「无障碍键盘」的开关用程序改不了（偏好域被保护、进程杀不动、
        面板是 NSPanel 不跟随隐藏）—— 实测四轮，只剩「跳过去让用户自己点」这条正路。
        """
        url = "x-apple.systempreferences:com.apple.preference.universalaccess?Keyboard"
        try:
            subprocess.call(["/usr/bin/open", url])
            log("已跳转: 无障碍键盘设置")
        except Exception as e:
            log("跳转无障碍键盘设置失败: %r" % (e,))

    def actOpenLog_(self, sender):
        if not os.path.exists(LOG_PATH):
            log("(日志刚刚创建)")
        subprocess.call(["/usr/bin/open", "-a", "Console", LOG_PATH])

    def actDiagnostics_(self, sender):
        st = self.engine.status()
        alert = NSAlert.alloc().init()
        alert.setMessageText_("诊断结果")
        lines = [
            "桥接: %s" % ("运行中" if st["running"] else "已停止"),
            "IOHIDManagerOpen rc: %d" % st["rc"],
            "辅助功能权限: %s" % ("已授权" if st["ax"] else "未授权"),
            "设备: %s" % ("、".join(d[0] for d in st["devices"]) or "无"),
            "HID 事件 %d / 转发 %d (滚动 %d, 点击 %d)" % (st["events"], st["fwd"], st["scroll"], st["click"]),
            "手势绑定: %s" % " / ".join(
                "%s %s" % (HB.gesture_title(g), HB.action_title(g, v))
                for g, v in HB.binds_from_cfg(self.cfg).items()),
            "方向翻转: %s | 增益 %.2g" % (st["flip"], self.cfg["gain"]),
            "系统自然滚动: %s" % E.system_natural_scrolling(),
            "",
            "EDID 位置校正: %s" % self._edid_diag_line(),
            "",
            "日志: %s" % LOG_PATH,
        ]
        if st["error"]:
            lines.insert(0, "最近错误: %s\n" % st["error"])
        alert.setInformativeText_("\n".join(lines))
        alert.addButtonWithTitle_("好")
        alert.runModal()


    @objc.python_method
    def _edid_diag_line(self):
        """诊断弹窗里的位置校正一行 (与设置页状态行同一份状态)。"""
        try:
            es = self.edid.status()
        except Exception as e:
            return "控制器不可用 (%r)" % (e,)
        txt = {"applied": "已应用", "disabled": "未启用", "unsupported": "不可用",
               "ambiguous": "目标不唯一", "checking": "检查中", "failed": "失败",
               "restore_pending": "待确认恢复"}.get(
                   es.get("state"), es.get("state"))
        if es.get("state") == "applied" and es.get("readback_after"):
            ra = es["readback_after"]
            txt = "已应用 · 系统读回 %.1f×%.1f mm" % (ra[0], ra[1])
        if es.get("detail"):
            txt += " (%s)" % es["detail"][:80]
        txt += " | 助手: %s" % (es.get("helper") or "缺失")
        return txt

    def actQuit_(self, sender):
        if not self._quitting and not EXT.may_quit(self):
            return
        self._quitting = True
        self._end_panel_session(exiting=True)
        self.function_keys.focus.cancel()
        try:
            self._wake.close()
        except Exception:
            pass
        log("退出")
        try:
            self.edid.shutdown("退出")
        except Exception as e:
            log("EDID 控制器退出失败: %r" % (e,))
        try:
            self.engine.stop()
        except Exception:
            pass
        NSApplication.sharedApplication().terminate_(None)


_GESTURE_BRIDGE = None


def main():
    # Window self-tests dispatch real actions: never write the user's config.
    global CFG_DIR, CFG_PATH, LOG_PATH
    if os.environ.get("DPTOUCH_SELFTEST_WINDOW"):
        import tempfile
        original_config = CFG_PATH
        CFG_DIR = tempfile.mkdtemp(prefix="dptouch-window-selftest-")
        CFG_PATH = os.path.join(CFG_DIR, "config.json")
        # Do not discover or load a user's installed extensions in automated UI runs.
        if os.environ.get("DPTOUCH_SELFTEST_WINDOW") == "exit" and not os.environ.get("DPTOUCH_PLUGINS_DIR"):
            os.environ["DPTOUCH_PLUGINS_DIR"] = os.path.join(CFG_DIR, "plugins")
        if os.path.isfile(original_config):
            shutil.copy2(original_config, CFG_PATH)
        if os.environ.get("DPTOUCH_SELFTEST_LOG"):
            LOG_PATH = os.path.abspath(os.environ["DPTOUCH_SELFTEST_LOG"])
    fanout_output()
    AS.set_logger(log)
    # 崩溃现场: .ips 只有 ObjC 帧。这里把 Python 栈也写一份, 下次崩了能直接看到行号。
    try:
        import faulthandler
        import signal as _signal
        _crash = open(os.path.join(os.path.dirname(LOG_PATH), "MipadDPTouch-crash.log"),
                      "a", encoding="utf-8", buffering=1)
        for _sig in (_signal.SIGTRAP, _signal.SIGSEGV, _signal.SIGBUS,
                     _signal.SIGABRT, _signal.SIGILL):
            try:
                faulthandler.register(_sig, file=_crash, all_threads=True)
            except Exception:
                pass
    except Exception:
        pass
    try:
        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        delegate = DPApp.alloc().init()
        if delegate is None:
            log("初始化失败")
            return 1
        # 只处理已识别平板的功能键和保留手势。
        try:
            import dptouch_gesture_bridge as _gb
            global _GESTURE_BRIDGE
            _GESTURE_BRIDGE = _gb.GestureBridge(
                log, delegate._tablet_event, delegate._queue_function_key,
                lambda: delegate.cfg.get("keyboard_fn_icons") is True, check=delegate.icon_check)
            _GESTURE_BRIDGE.start()
        except Exception as _e:
            log("悬浮键盘桥启动失败: %r" % (_e,))
        app.run()
    except Exception:
        import traceback
        log("崩溃:\n" + traceback.format_exc())
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
