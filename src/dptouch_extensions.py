"""Small host-side lifecycle for the optional DP-in preview packages.

This module is intentionally ignorant of the plugins' AppKit classes. Preview
packages are separate artifacts and are only loaded after explicit Open.
"""
from pathlib import Path
import re
import sys
import dptouch_plugin as PLUG


def companion_dir(app):
    """Only suggest a location. Don't access Downloads when drawing the gallery."""
    folder = getattr(app, "_preview_folder", None)
    if isinstance(folder, Path):
        return folder
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        if (exe.is_absolute() and exe.parts[-4:] ==
                ("Mipad DP Touch.app", "Contents", "MacOS", "MipadDPTouch")):
            root = exe.parents[3]
            if re.fullmatch(r"Mipad-DP-Touch-Preview-(?:[0-9]+\.[0-9]+\.[0-9]+-)?"
                            r"[0-9a-f]{7,40}(?: (?:\d+|\(\d+\)))?", root.name):
                return root / "Plugins"
    return None


def choose(meta, reason=""):
    from AppKit import NSOpenPanel, NSModalResponseOK
    panel = NSOpenPanel.openPanel()
    panel.setTitle_("导入" + meta["name"])
    panel.setMessage_(reason + "请选择试用包文件夹、Plugins 文件夹或 " + meta["asset"])
    panel.setPrompt_("检查插件")
    panel.setCanChooseDirectories_(True)
    panel.setCanChooseFiles_(True)
    panel.setAllowsMultipleSelection_(False)
    panel.setAllowedFileTypes_(["zip"])
    if panel.runModal() == NSModalResponseOK and panel.URL() and panel.URL().isFileURL():
        return str(panel.URL().path())
    return None


def _from_folder(folder, meta):
    if folder.is_symlink() or not folder.is_dir():
        raise PLUG.PluginError("找不到配套插件文件夹。")
    return folder / meta["asset"]


def _source(app, meta):
    """Only after a click, try the one pinned filename. Fall back to an explicit choice."""
    folder = companion_dir(app)
    reason = ""
    if folder:
        try:
            path = _from_folder(folder, meta)
            return path, PLUG.preview_bytes(meta["id"], path), True
        except (OSError, PLUG.PluginError):
            reason = "原位置的配套 ZIP 缺失、无法读取或校验不符。\n"
    selected = choose(meta, reason) if reason else choose(meta)
    if not selected:
        return None
    path = Path(selected)
    if path.is_dir():
        if path.is_symlink():
            raise PLUG.PluginError("请选择原文件夹。")
        if not (path / meta["asset"]).is_file():
            path = path / "Plugins"
        path = _from_folder(path, meta)
    return path, PLUG.preview_bytes(meta["id"], path), False


def install(app, pid, version):
    meta = PLUG.preview(pid)
    if not meta or app._plug_busy:
        return
    app._plug_busy = "preview"
    try:
        before = PLUG.installed(pid)
        if before and before.get("source") != "preview":
            raise PLUG.PluginError("本机已装有同名插件，请先核对已安装的版本。")
        source = _source(app, meta)
        if not source:
            return
        path, blob, paired = source
        origin = "配套预览包" if paired else "本地预览包"
        message = ("%s  ·  %s  ·  %.1f KB\n%s\n\n%s\n\n"
                   "已核对本版 SHA-256。插件与 App 共用权限，安装后点「打开」才运行。"
                   % (origin, meta["version"], len(blob) / 1024, path, meta["access"]))
        if app._ask("安装%s（%s）？" % (meta["name"], meta["brand"]),
                    message, ["安装", "取消"]) != 0:
            return
        if before != PLUG.installed(pid):
            raise PLUG.PluginError("已安装的版本发生变化，请重新选择。")
        PLUG.install_from_zip(blob, "preview", version, pid=pid)
        # This session only. Do not save a file bookmark or search other locations.
        app._preview_folder = path.parent
        app.win.market_changed()
    except (OSError, PLUG.PluginError, ValueError) as e:
        app._warn("未能导入预览插件", str(e))
    finally:
        app._plug_busy = ""
        app._plug_sync()


def matches(meta, record):
    return bool(record and record.get("source") == "preview" and record.get("id") == meta["id"]
                and record.get("version") == meta["version"] and record.get("sha256") == meta["sha256"])


def may_quit(app):
    """Only guard the user's Quit action. Never block system shutdown."""
    controllers = getattr(app, "_plug_ctls", {})
    unsaved = [m["name"] for m in PLUG.PREVIEWS
               if getattr(controllers.get(m["id"]), "unsaved", False) is True]
    if not unsaved:
        return True
    return app._ask("插件里还有未保存的内容",
                    "、".join(unsaved) + "还有更改。退出会丢弃未保存的内容，并取消正在进行的导出。"
                    "如需保留，请返回插件保存。",
                    ["返回", "放弃并退出"]) == 1


def may_uninstall(app, meta):
    """Exports and explicitly saved plugin data are independent of installed code."""
    ctl = getattr(app,"_plug_ctls",{}).get(meta["id"])
    note = "将移除插件程序并结束本次会话。已导出的文件不受影响。"
    if meta["id"] == "touchport":
        note = "将移除插件并清空撤回记录和未保存的调整。已保存的工作区留在本机，窗口位置不变。"
    elif meta["id"]=="touchproof" and getattr(ctl,"unsaved",False) is True:
        note = "卸载会丢弃未存的校对意见和暂存内容，并取消当前任务。已保存的草稿和 PDF 不受影响。"
    elif meta["id"]=="touchmeasure" and getattr(ctl,"unsaved",False) is True:
        note = "卸载会清除还没复制的测量记录。如需保留，请先在量尺窗口复制记录。"
    elif getattr(ctl, "unsaved", False) is True:
        note = "有未导出的批注。卸载将清除这些批注并取消正在进行的导出。已导出的文件不受影响。"
    return app._ask("卸载%s？" % meta["name"],note,["取消","卸载"]) == 1


def toggle(app, pid, ctl):
    """Keep the presenter and full-screen drawing layer from covering each other.

    Only switch after the requested window actually opens. A cancelled mirror
    prompt, an unavailable display or a failed load must not hide previous work.
    """
    if not PLUG.preview(pid) or ctl.is_visible:
        ctl.toggle()
        return
    if pid != "touchtrace" and getattr(getattr(app,"_digitizer_ui",None),"routing",False) is True:
        app._warn("数位板模式正在使用", "请先用平板下方的按钮或菜单栏结束数位板模式。")
        return
    visible = [(key,active) for key,active in app._plug_ctls.items()
               if key != pid and PLUG.preview(key) and active.is_visible]
    for key,active in visible:
        if key == "touchstage" and active.live:
            app._warn("放映正在进行", "请先在双屏演示里结束放映，再打开其他屏幕插件。")
            return
        if ((key == "touchstage" and active.job) or (key == "touchport" and active.task)
                or (key == "touchink" and active.exporting)
                or (key == "touchproof" and getattr(active,"review_job",None) is not None)
                or (key in ("touchtrace","touchview","touchproof") and active.choosing)):
            app._warn("插件正在处理", "请等当前操作结束，再切换屏幕插件。")
            return
    ctl.toggle()
    if ctl.is_visible:
        for _,active in visible:
            active.hide()


def add_menu(app):
    app._preview_menu = {}
    for meta in PLUG.PREVIEWS:
        item = app._mk(app.mg_plug, meta["name"], "actPreviewPlugin:")
        item.setRepresentedObject_(meta["id"])
        item.setHidden_(True)
        app._preview_menu[meta["id"]] = item
    sync_menu(app)


def sync_menu(app):
    for pid, item in getattr(app, "_preview_menu", {}).items():
        meta = PLUG.preview(pid)
        installed = matches(meta, PLUG.installed(pid))
        item.setHidden_(not installed)
        if installed:
            shown = getattr(getattr(app, "_plug_ctls", {}).get(pid), "is_visible", False)
            item.setTitle_(("收起" if shown else "打开") + meta["name"])
            item.setEnabled_(not getattr(app, "_plug_busy", ""))


def notify(app, reason, log):
    """Only dispatch to our loaded previews. Never import code on a timer."""
    for pid, ctl in tuple(getattr(app, "_plug_ctls", {}).items()):
        if not PLUG.preview(pid):
            continue
        try:
            if reason == "tick":
                if getattr(ctl, "is_visible", False):
                    ctl.tick()
            elif reason == "exit":
                ctl.close()
            else:
                ctl.suspend(reason)
        except Exception as e:
            log("预览插件 %s 已暂停 (%s): %s" % (pid, reason, type(e).__name__))
            try:
                ctl.hide()
            except Exception:
                pass
