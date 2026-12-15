"""Small host-side lifecycle for the optional DP-in preview packages.

This module is intentionally ignorant of the plugins' AppKit classes. Preview
packages are separate artifacts and are only loaded after explicit Open.
"""
import os
import dptouch_plugin as PLUG


def choose(meta):
    from AppKit import NSOpenPanel, NSModalResponseOK
    panel = NSOpenPanel.openPanel()
    panel.setTitle_("导入" + meta["name"])
    panel.setMessage_("请选择与当前预览版配套的 " + meta["asset"])
    panel.setPrompt_("检查插件")
    panel.setCanChooseDirectories_(False)
    panel.setCanChooseFiles_(True)
    panel.setAllowsMultipleSelection_(False)
    panel.setAllowedFileTypes_(["zip"])
    if panel.runModal() == NSModalResponseOK and panel.URL() and panel.URL().isFileURL():
        return str(panel.URL().path())
    return None


def install(app, pid, version):
    meta = PLUG.preview(pid)
    if not meta or app._plug_busy:
        return
    app._plug_busy = "preview"
    try:
        before = PLUG.installed(pid)
        if before and before.get("source") != "preview":
            raise PLUG.PluginError("本机已装有同名插件，请先核对已安装的版本。")
        path = choose(meta)
        if not path:
            return
        blob = PLUG.preview_bytes(pid, path)
        message = ("本地预览包  ·  %s  ·  %.1f KB\n%s\n\n%s\n\n"
                   "已核对本版 SHA-256。插件与 App 共用权限，安装后点「打开」才运行。"
                   % (meta["version"], len(blob) / 1024, os.path.basename(path), meta["access"]))
        if app._ask("安装%s（%s）？" % (meta["name"], meta["brand"]),
                    message, ["安装", "取消"]) != 0:
            return
        if before != PLUG.installed(pid):
            raise PLUG.PluginError("已安装的版本发生变化，请重新选择。")
        PLUG.install_from_zip(blob, "preview", version, pid=pid)
        app.win.market_changed()
    except (OSError, PLUG.PluginError, ValueError) as e:
        app._warn("未能导入预览插件", str(e))
    finally:
        app._plug_busy = ""
        app._plug_sync()


def matches(meta, record):
    return bool(record and record.get("source") == "preview" and record.get("id") == meta["id"]
                and record.get("version") == meta["version"] and record.get("sha256") == meta["sha256"])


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
