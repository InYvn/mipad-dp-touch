"""Explicit-open DP-in plugins share the standard GitHub installation flow."""
import dptouch_plugin as PLUG


def may_quit(app):
    """Only guard the user's Quit action. Never block system shutdown."""
    controllers = getattr(app, "_plug_ctls", {})
    unsaved = [m["name"] for m in PLUG.DISPLAY_PLUGINS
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
    if not PLUG.display_plugin(pid) or ctl.is_visible:
        ctl.toggle()
        return
    if pid != "touchtrace" and getattr(getattr(app,"_digitizer_ui",None),"routing",False) is True:
        app._warn("数位板模式正在使用", "请先用平板下方的按钮或菜单栏结束数位板模式。")
        return
    visible = [(key,active) for key,active in app._plug_ctls.items()
               if key != pid and PLUG.display_plugin(key) and active.is_visible]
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
    app._display_plugin_menu = {}
    for meta in PLUG.DISPLAY_PLUGINS:
        item = app._mk(app.mg_plug, meta["name"], "actDisplayPlugin:")
        item.setRepresentedObject_(meta["id"])
        item.setHidden_(True)
        app._display_plugin_menu[meta["id"]] = item
    sync_menu(app)


def sync_menu(app):
    for pid, item in getattr(app, "_display_plugin_menu", {}).items():
        meta = PLUG.display_plugin(pid)
        installed = PLUG.display_ready(pid, PLUG.installed(pid))
        item.setHidden_(not installed)
        if installed:
            shown = getattr(getattr(app, "_plug_ctls", {}).get(pid), "is_visible", False)
            item.setTitle_(("收起" if shown else "打开") + meta["name"])
            item.setEnabled_(not getattr(app, "_plug_busy", ""))


def notify(app, reason, log):
    """Only dispatch to our loaded display plugins. Never import code on a timer."""
    for pid, ctl in tuple(getattr(app, "_plug_ctls", {}).items()):
        if not PLUG.display_plugin(pid):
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
            log("屏幕插件 %s 已暂停 (%s): %s" % (pid, reason, type(e).__name__))
            try:
                ctl.hide()
            except Exception:
                pass
