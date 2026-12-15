#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可选插件：注册表 / 下载 / 校验 / 安装 / 加载。

设计约束（用户定过的）
----------------------
* **不随 App 打包**：正式插件按需从仓库下载，开发预览只接受本版清单指定的外置 ZIP。
* 安装前必须让用户看到来源、版本、大小；不偷偷装。
* 完整性：发版正文里必须写该资产的 SHA256，缺了就拒绝安装。
* 进程内加载：插件跑在 dptouch 进程里，共用它的「设备控制和数据访问」授权，
  不额外产生 Dock / 菜单栏图标。

注册表
------
`PLUGINS` 是唯一的事实来源：id / 仓库 / 资产名规则 / 入口包名 / 最低宿主版本。
新增插件只需在这里加一条，UI 与安装流程都按 id 走。

目录布局::

    ~/Library/Application Support/MipadDPTouch/plugins/
        touchkeys/installed.json + 0.1.0/…
        touchbar/installed.json + 0.1.0/…

这一层不 import AppKit，纯函数 + 文件操作，便于离线自检。
"""

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from dptouch_preview_catalog import PREVIEWS

UA = "MipadDPTouch"
API_TIMEOUT = 15
MAX_ZIP_BYTES = 20 << 20          # 插件包不该超过 20MB

PLUGINS = (
    {
        "id": "touchkeys",
        "name": "屏幕键盘",
        "brand": "TouchKeys",
        "blurb": "触屏副屏用的浮动键盘：点按合成真实按键，支持中英切换与焦点跟随。",
        "repo": "InYvn/TouchKeys",
        "asset_re": r"^touchkeys-plugin-(.+)\.zip$",
        "entry": "touchkeys_plugin",
        "min_host": "2.0.0",
        "symbol": "keyboard",
    },
    {
        "id": "touchbar",
        "name": "浮动工具栏",
        "brand": "TouchBar",
        "blurb": "跟随前台 App 的浮动工具条：按钮来自它自己的工具栏，点按即执行；可拖动、吸附侧边、调透明度。",
        "repo": "InYvn/TouchBar",
        "asset_re": r"^touchbar-plugin-(.+)\.zip$",
        "entry": "touchbar_plugin",
        "min_host": "2.1.0",
        "symbol": "rectangle.topthird.inset.filled",
    },
    {
        "id": "touchcanvas",
        "name": "手写画布",
        "brand": "TouchCanvas",
        "blurb": "压感书写、多页笔记、本地自动保存与 PNG/PDF 导出。",
        "repo": "InYvn/TouchCanvas",
        "asset_re": r"^touchcanvas-plugin-[0-9]+\.[0-9]+\.[0-9]+\.zip$",
        "entry": "touchcanvas_plugin",
        "min_host": "2.3.0",
        "symbol": "square.and.pencil",
    },
    {
        "id": "aiworkshop",
        "name": "AI 许愿工坊",
        "brand": "AI Workshop",
        "blurb": "统一模型服务：Kilo 免费开箱即用；自定义 API 走 OpenAI 兼容或 LiteLLM。",
        "repo": "InYvn/AIWorkshop",
        "asset_re": r"^aiworkshop-plugin-(.+)\.zip$",
        "entry": "aiworkshop_plugin",
        "min_host": "2.2.5",
        "symbol": "sparkles",
    },
)

DEFAULT_ID = "touchkeys"

# 外部工具：不是插件，装不进 App 进程。只做「下载官方安装包 + 打开官网」，
# 不镜像、不打包、不静默安装 —— 版权上只做跳转/代下，不做分发。
TOOLS = (
    {
        "id": "hyperconnect",
        "name": "小米互联服务",
        "tag": "小米官方",
        "blurb": "小米互联服务是一款运行在苹果设备上，并能和小米设备之间进行文件互传、数据流转和桌面共享等跨端协同和控制的应用。",
        "url": "https://hyperconnect.hyperos.mi.com/hyper-connect/HyperConnect_AI.dmg",
        "page": "https://os.mi.com/continuity/abilities/ab0016",
        "symbol": "display",
        "min_host": "2.0.0",
    },
    {
        "id": "dpinwindow",
        "name": "DP-in 窗口显示（DpinWindow）",
        "tag": "Android",
        "blurb": "平板侧小窗预览 DP-in 画面，保留其他操作。原作者 枫彡（@582856）· Apache-2.0；"
                 "安装后需在 LSPosed / Vector 启用 com.milink.service 作用域。",
        "url": "",
        "page": "https://github.com/582856/DpinWindow",
        "release": "https://github.com/582856/DpinWindow/releases",
        "kind": "link",
        "author": "枫彡（@582856）",
        "shot": "assets/dpinwindow.jpg",
        "symbol": "rectangle.on.rectangle",
        "min_host": "2.2.7",
    },
)


def tools():
    """全部外部工具（只读）。"""
    return TOOLS


def tool(tid):
    for t in TOOLS:
        if t["id"] == tid:
            return t
    raise PluginError("未知工具: %s" % tid)


def download_file(url, dest, progress=None, timeout=1800):
    """流式下载（不校验哈希）：外部工具只从官方地址拉，下完由调用方验签名。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = dest + ".part"
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress is not None:
                    try:
                        progress(done, total)
                    except Exception:
                        pass
        os.replace(tmp, dest)
        return dest
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# 旧代码兼容别名
PLUGIN_ID = DEFAULT_ID
PLUGIN_NAME = "屏幕键盘（TouchKeys）"
REPO = PLUGINS[0]["repo"]
RELEASES_PAGE = "https://github.com/%s/releases" % REPO


class PluginError(Exception):
    """带可读理由的失败。"""


# ---------------------------------------------------------------- 注册表

_HOST = None


def set_host(obj):
    """宿主在启动时注入自己，供插件调用受控能力（不认识具体插件）。"""
    global _HOST
    _HOST = obj


def host():
    return _HOST


def _local_meta(pid):
    """从已安装目录读本地插件（AI 生成的客制化插件）的清单。"""
    rec = installed(pid)
    if not rec:
        return None
    path = os.path.join(plugin_root(pid), rec["version"], "plugin.json")
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except Exception:
        return None
    if int(m.get("api", 0)) != 1:
        return None
    return {
        "id": pid,
        "name": m.get("name") or pid,
        "brand": m.get("brand") or "本地插件",
        "blurb": m.get("blurb") or m.get("description") or "",
        "version": m.get("version"),
        "entry": m.get("entry") or (pid + "_plugin"),
        "min_host": m.get("min_host") or "2.0.0",
        "symbol": m.get("symbol") or "puzzlepiece.extension",
        "repo": None,
        "source": "local",
    }


def local_plugins():
    """已安装但没有写进 PLUGINS 的插件 id 列表。"""
    base = plugins_dir()
    known = {p["id"] for p in (*PLUGINS, *PREVIEWS)}
    out = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for pid in names:
        if pid in known or pid.startswith(".") or not os.path.isdir(os.path.join(base, pid)):
            continue
        if _local_meta(pid):
            out.append(pid)
    return out


def registry():
    out = [dict(p) for p in (*PREVIEWS, *PLUGINS)]
    for pid in local_plugins():
        m = _local_meta(pid)
        if m:
            out.append(m)
    return out


def get(pid):
    for p in (*PLUGINS, *PREVIEWS):
        if p["id"] == pid:
            return dict(p)
    m = _local_meta(pid)
    if m:
        return m
    raise PluginError("未知插件 id：%r" % (pid,))


def plugin_ids():
    return [p["id"] for p in registry()]


def releases_page(pid=DEFAULT_ID):
    repo = get(pid).get("repo")
    if not repo:
        raise PluginError("本地插件没有发行页")
    return "https://github.com/%s/releases" % repo


# ---------------------------------------------------------------- 纯函数

def parse_version(s):
    """'v0.1.0' -> (0,1,0)；后缀丢掉。"""
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", str(s or ""))
    if not m:
        return (0, 0, 0)
    return tuple(int(x or 0) for x in m.groups())


def is_newer(remote, local):
    return parse_version(remote) > parse_version(local)


def parse_asset_sha256(body, asset_name):
    """从发版正文里抓该资产的 SHA256；找不到返回 None（调用方必须拒绝安装）。"""
    if not body:
        return None
    hexre = re.compile(r"\b([0-9a-fA-F]{64})\b")
    for line in str(body).splitlines():
        if asset_name and asset_name.lower() not in line.lower():
            continue
        m = hexre.search(line)
        if m:
            return m.group(1).lower()
    return None


def pick_asset(release, pid=DEFAULT_ID):
    """从 release JSON 里挑该插件的 zip；返回 (name, url, size) 或 None。"""
    pat = re.compile(get(pid)["asset_re"], re.I)
    for a in release.get("assets") or []:
        name = a.get("name") or ""
        if pat.match(name):
            return (name, a.get("browser_download_url") or "", int(a.get("size") or 0))
    return None


def _open(url, timeout=API_TIMEOUT, opener=None):
    if opener is not None:
        return opener(url, timeout)
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check(pid=DEFAULT_ID, opener=None):
    """读该插件仓库的 latest release。返回 ok/why/version/url/size/sha256/notes/asset/page。"""
    meta = get(pid)
    if not meta.get("repo"):
        return {"ok": False, "why": "本地插件请使用配套的 ZIP 文件", "id": pid}
    api = "https://api.github.com/repos/%s/releases/latest" % meta["repo"]
    page = releases_page(pid)
    out = {"ok": False, "why": "", "version": "", "url": "", "size": 0,
           "sha256": None, "notes": "", "asset": "", "page": page, "id": pid}
    try:
        raw = _open(api, opener=opener)
        rel = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except Exception as e:
        if pid == "touchcanvas" and isinstance(e, urllib.error.HTTPError) and e.code == 404:
            out["why"] = "TouchCanvas 暂无正式发布的插件版本；已安装版本不受影响。"
        else:
            out["why"] = "取插件发版信息失败：%r" % (e,)
        return out
    picked = pick_asset(rel, pid)
    if picked is None:
        out["why"] = "这个发版里没有匹配 %s 的资产" % meta["asset_re"]
        return out
    name, url, size = picked
    if pid == "touchcanvas":
        tag = rel.get("tag_name") or ""
        match = re.fullmatch(r"v([0-9]+\.[0-9]+\.[0-9]+)", tag)
        if (not match or rel.get("draft") or rel.get("prerelease")
                or name != "touchcanvas-plugin-%s.zip" % match[1]
                or url != "%s/download/%s/%s" % (page, tag, name)):
            out["why"] = "TouchCanvas 安装包名称、版本或下载来源不符合发版约定。"
            return out
        if not parse_asset_sha256(rel.get("body") or "", name):
            out["why"] = "发版正文没有该资产的 SHA256，拒绝安装。"
            return out
    out.update({"ok": True, "version": rel.get("tag_name") or rel.get("name") or "",
                "url": url, "size": size, "asset": name,
                "notes": (rel.get("body") or "")[:800],
                "sha256": parse_asset_sha256(rel.get("body") or "", name)})
    return out


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def download(url, dest, sha256=None, opener=None, timeout=600):
    """下载并校验；sha256 为 None 时**直接失败**（不允许无校验安装）。"""
    if not sha256:
        raise PluginError("发版正文没有该资产的 SHA256，拒绝安装。")
    h = hashlib.sha256()
    n = 0
    with open(dest, "wb") as f:
        if opener is not None:
            data = opener(url, timeout)
            chunks = [data]
        else:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            chunks = urllib.request.urlopen(req, timeout=timeout)
        try:
            for b in chunks:
                n += len(b)
                if n > MAX_ZIP_BYTES:
                    raise PluginError("插件包超过 %d MB，中止。" % (MAX_ZIP_BYTES >> 20))
                h.update(b)
                f.write(b)
        finally:
            if opener is None:
                chunks.close()
    got = h.hexdigest()
    if got.lower() != sha256.lower():
        os.unlink(dest)
        raise PluginError("SHA256 不符：期望 %s…，实际 %s…" % (sha256[:12], got[:12]))
    return dest, got


def read_manifest(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def validate_manifest(meta, host_version, pid=DEFAULT_ID):
    """检查 id / api / min_host；不通过抛 PluginError。"""
    if meta.get("id") != pid:
        raise PluginError("插件 id 不符：%r（期望 %r）" % (meta.get("id"), pid))
    if int(meta.get("api", 0)) != 1:
        raise PluginError("插件 API 版本 %r 不受支持" % (meta.get("api"),))
    mh = meta.get("min_host") or (get(pid) or {}).get("min_host") or "0.0.0"
    if parse_version(host_version) < parse_version(mh):
        raise PluginError("需要 App ≥ %s，当前 %s" % (mh, host_version))
    if not _version_name(meta.get("version")):
        raise PluginError("插件清单缺少有效的版本号")
    return meta


def safe_extract(zip_path, dest):
    """解压并挡住 ../ 与绝对路径。"""
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                raise PluginError("插件包里有非法路径：%r" % info.filename)
        z.extractall(dest)


# ---------------------------------------------------------------- 安装状态

def plugins_dir():
    """插件安装根目录。

    `DPTOUCH_PLUGINS_DIR` 只给自检/隔离测试用。打包版正常启动时忽略它：
    `open -a` 会继承启动它的终端环境，残留的临时路径会让已装插件全部显示
    「未安装」，新装插件也写进临时目录。开发态（非 frozen）与自检仍照旧认它，
    这样测试工具和历史脚本不受影响。
    """
    default = os.path.expanduser("~/Library/Application Support/MipadDPTouch/plugins")
    override = os.environ.get("DPTOUCH_PLUGINS_DIR")
    if not override:
        return default
    selftest = bool(os.environ.get("DPTOUCH_SELFTEST_WINDOW")
                    or os.environ.get("DPTOUCH_SELFTEST_PLUGIN"))
    if getattr(sys, "frozen", False) and not selftest:
        return default
    return os.path.expanduser(override)


def plugin_root(pid=DEFAULT_ID, base=None):
    if not pid or pid in (".", "..") or os.path.basename(pid) != pid:
        raise PluginError("无效的插件 id")
    return os.path.join(base or plugins_dir(), pid)


def _version_name(value):
    # A version is also a directory name. Never treat SDK data as plugin code.
    return re.fullmatch(r"v?[0-9][A-Za-z0-9._+-]*", str(value or ""))


def preview(pid):
    return next((p for p in PREVIEWS if p["id"] == pid), None)


def preview_bytes(pid, path):
    """Read once. Never hand the extractor a path that can change after confirmation."""
    item = preview(pid)
    if not item:
        raise PluginError("请选择本版配套的插件 ZIP。")
    # A companion ZIP is a file next to the bundle, outside its signature.
    # Don't follow a link or wait for a writer if it changes while opening.
    def regular(p, flags):
        return os.open(p, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    if os.path.islink(path) or not os.path.isfile(path):
        raise PluginError("请选择本版配套的插件 ZIP 原文件。")
    with open(path, "rb", opener=regular) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise PluginError("请选择本版配套的插件 ZIP 原文件。")
        blob = f.read(min(item["size"], MAX_ZIP_BYTES) + 1)
    _check_preview(item, blob)
    return blob


def _check_preview(item, blob):
    if (len(blob) != item["size"] or len(blob) > MAX_ZIP_BYTES or
            hashlib.sha256(blob).hexdigest() != item["sha256"]):
        raise PluginError("文件与本版 %s 不匹配。请使用配套的 %s。" % (item["brand"], item["asset"]))


def _verify_preview_directory(item, folder):
    if os.path.islink(folder):
        raise PluginError("预览插件目录无效")
    sources = {}
    remaining = item["size"]
    for name, expected in item["files"].items():
        path = os.path.join(folder, name)
        if (os.path.islink(os.path.dirname(path)) or os.path.islink(path) or
                not os.path.isfile(path) or os.path.getsize(path) > remaining):
            raise PluginError("预览插件文件有变动，请重新导入配套的 ZIP。")
        with open(path,"rb") as f:
            data = f.read(remaining+1)
        if len(data) > remaining or hashlib.sha256(data).hexdigest() != expected:
            raise PluginError("预览插件文件有变动，请重新导入配套的 ZIP。")
        sources[name] = data
        remaining -= len(data)
    return sources


class _PreviewLoader:
    """Execute exactly the inspected source, including its relative imports.

    The package is flat. Imports are resolved while its entry point loads.
    AppKit classes must be registered just once, even after a reinstall.
    There is no search path to local bytecode or unrelated plugin files.
    """
    def __init__(self, entry, folder, files):
        self.entry = entry
        self.folder = os.path.abspath(folder)
        self.files = files

    def find_spec(self, fullname, path=None, target=None):
        if fullname == self.entry:
            name = fullname + "/__init__.py"
        elif fullname.startswith(self.entry+"."):
            name = fullname.replace(".","/") + ".py"
        else:
            return None
        if name not in self.files:
            raise ModuleNotFoundError(fullname)
        return importlib.util.spec_from_file_location(
            fullname,os.path.join(self.folder,name),loader=self,
            submodule_search_locations=[] if fullname == self.entry else None)

    def create_module(self, spec):
        return None

    def get_data(self, path):
        name = os.path.relpath(path,self.folder)
        if name not in self.files:
            raise FileNotFoundError(name)
        return self.files[name]

    def exec_module(self, module):
        if module.__name__ == self.entry:
            module.__path__ = ()
        source = self.get_data(module.__file__)
        exec(compile(source,module.__file__,"exec",dont_inherit=True),module.__dict__)

    def load(self):
        if any(name.startswith(self.entry+".") for name in tuple(sys.modules)):
            raise PluginError("预览插件尚有旧组件，请重新启动 App。")
        sys.meta_path.insert(0,self)
        try:
            return importlib.import_module(self.entry)
        finally:
            sys.meta_path.remove(self)


def installed(pid=DEFAULT_ID, base=None):
    """读 installed.json；没装或坏了返回 None。"""
    root = plugin_root(pid, base)
    p = os.path.join(root, "installed.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("version") and os.path.isdir(os.path.join(root, d["version"])):
            return d
    except Exception:
        pass
    return None


def install_from_zip(zip_path, source, host_version, base=None, sha256=None, pid=DEFAULT_ID,
                     expected_version=None):
    """校验 → 解压到 <root>/<version> → 写 installed.json（原子替换）。"""
    root = plugin_root(pid, base)
    if os.path.islink(root):
        raise PluginError("无法使用符号链接作为插件目录")
    item = preview(pid)
    if item:
        blob = zip_path if isinstance(zip_path, bytes) else preview_bytes(pid, zip_path)
        _check_preview(item, blob)
        source, expected_version = "preview", item["version"]
    else:
        with open(zip_path, "rb") as z:
            blob = z.read(MAX_ZIP_BYTES + 1)
        if len(blob) > MAX_ZIP_BYTES:
            raise PluginError("插件包超过大小限制")
    digest = hashlib.sha256(blob).hexdigest()
    if sha256 and digest != sha256.lower():
        raise PluginError("插件包 SHA256 不匹配")
    os.makedirs(root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".install-", dir=root)
    try:
        payload = os.path.join(tmp, "package")
        os.mkdir(payload)
        safe_extract(io.BytesIO(blob), payload)
        if item:
            _verify_preview_directory(item, payload)
        meta = read_manifest(os.path.join(payload, "plugin.json"))
        validate_manifest(meta, host_version, pid)
        ver = str(meta["version"])
        if expected_version is not None and ver != expected_version.removeprefix("v"):
            raise PluginError("插件包版本 %s 与发行版本 %s 不一致" % (ver, expected_version))
        final = os.path.join(root, ver)
        if os.path.islink(final) or (os.path.lexists(final) and not os.path.isdir(final)):
            raise PluginError("插件版本目录不可用")
        rec = {"id": pid, "version": ver, "dir": ver, "source": source,
               "sha256": digest,
               "installed_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        marker = os.path.join(tmp, "installed.json")
        with open(marker, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
        # Keep a usable old program until the new marker is committed. Never
        # move the plugin's data directory, even on a same-version reinstall.
        backup = os.path.join(tmp, "before")
        replaced = False
        if os.path.isdir(final):
            os.replace(final, backup)
        try:
            os.replace(payload, final)
            replaced = True
            os.replace(marker, os.path.join(root, "installed.json"))
        except Exception:
            try:
                if replaced:
                    os.replace(final, payload)
                if os.path.isdir(backup):
                    os.replace(backup, final)
            except OSError as exc:
                tmp = None  # keep the previous version if the disk cannot be repaired
                raise PluginError("无法恢复旧版本，请检查插件目录中的 .install- 备份") from exc
            raise
        # 只清理旧版本目录。SDK 的 data 与安装目录同级，升级/重装不能清掉。
        for name in os.listdir(root):
            p = os.path.join(root, name)
            if name != ver and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", name) and os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
        return rec
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def uninstall(pid=DEFAULT_ID, base=None):
    """卸载程序和安装记录。保留 SDK 的 data/ 和插件自行保存的其他文件。"""
    root = plugin_root(pid, base)
    if os.path.islink(root):
        return False
    if not os.path.exists(root):
        return True
    try:
        rec = installed(pid, base)
        if rec:
            version = rec["version"]
            if not _version_name(version):
                return False
            shutil.rmtree(os.path.join(root, version))
        marker = os.path.join(root, "installed.json")
        if os.path.lexists(marker):
            os.unlink(marker)
        if not os.listdir(root):
            os.rmdir(root)
        return True
    except OSError:
        return False


def load(pid=DEFAULT_ID, base=None, force=False):
    """import 已安装的插件包，返回 module。

    ★同一进程内**只 import 一次**：插件里的 PyObjC 类（NSView/NSObject 子类）
    不能重复定义，否则 objc 会报「X is overriding existing Objective-C class」。
    更新后的代码要重启 App 才生效；`force` 只用于语义兼容，不再重新执行模块。
    """
    rec = installed(pid, base)
    if rec is None:
        raise PluginError("插件尚未安装")
    if not _version_name(rec.get("version")):
        raise PluginError("插件版本目录无效")
    entry = get(pid)["entry"]
    item = preview(pid)
    if item:
        if (rec.get("version") != item["version"] or rec.get("sha256") != item["sha256"] or
                rec.get("source") != "preview" or rec.get("id") != pid):
            raise PluginError("请先导入与当前 App 配套的预览插件。")
        sources = _verify_preview_directory(item, os.path.join(plugin_root(pid, base), rec["version"]))
    cached = sys.modules.get(entry)
    if cached is not None:
        if item and getattr(cached, "_preview_digest", None) != item["sha256"]:
            raise PluginError("请重新启动 App 使用已更新的插件。")
        return cached
    pkg_dir = os.path.join(plugin_root(pid, base), rec["version"])
    if item:
        mod = _PreviewLoader(entry, pkg_dir, sources).load()
        mod._preview_digest = item["sha256"]
        return mod
    if pkg_dir not in sys.path:
        sys.path.insert(0, pkg_dir)
    spec = importlib.util.spec_from_file_location(
        entry, os.path.join(pkg_dir, entry, "__init__.py"),
        submodule_search_locations=[os.path.join(pkg_dir, entry)])
    if spec is None or spec.loader is None:
        raise PluginError("插件包结构不对，找不到 %s/__init__.py" % entry)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[entry] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        # A failed import must not stay cached: the next attempt would return
        # the half-built module instead of retrying after the user reinstalls.
        sys.modules.pop(entry, None)
        raise
    return mod


def page_meta(pid):
    """已安装插件在 plugin.json 里声明的侧栏页；没有返回 None。

    约定（可选）::

        "page": {"id": "aiworkshop", "title": "AI 许愿工坊",
                 "icon": "sparkles", "order": 90}

    宿主只认 id/title/icon/order，不懂插件内部实现。
    """
    if preview(pid):
        return None  # local preview packages have no auto-loaded sidebar pages
    rec = installed(pid)
    if not rec:
        return None
    path = os.path.join(plugin_root(pid), rec["version"], "plugin.json")
    try:
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        return None
    page = meta.get("page")
    if not isinstance(page, dict):
        return None
    if not page.get("id") or not page.get("title"):
        return None
    out = dict(page)
    out.setdefault("icon", "puzzlepiece.extension")
    out.setdefault("order", 90)
    return out


def page_plugins():
    """[(pid, page_meta)]，按 order 排序；只包含已安装且声明了 page 的插件。"""
    out = []
    for pid in plugin_ids():
        m = page_meta(pid)
        if m:
            out.append((pid, m))
    return sorted(out, key=lambda x: int(x[1].get("order") or 90))


# ---------------------------------------------------------------- 离线自检

def selftest_offline():
    ok = 0
    bad = []

    def ck(name, cond, extra=""):
        nonlocal ok
        if cond:
            ok += 1
        else:
            bad.append("%s %s" % (name, extra))

    ck("内置目录顺序（手写画布在 AI 许愿工坊之前）", [p["id"] for p in PLUGINS] ==
       ["touchkeys", "touchbar", "touchcanvas", "aiworkshop"])
    ck("按 id 取元数据", get("touchbar")["repo"] == "InYvn/TouchBar")
    try:
        get("nope")
        ck("未知 id 报错", False)
    except PluginError:
        ck("未知 id 报错", True)

    body = ("## 插件\n"
            "touchkeys-plugin-0.1.0.zip  sha256: %s\n" % ("a1" * 32))
    ck("抓 SHA256", parse_asset_sha256(body, "touchkeys-plugin-0.1.0.zip") == "a1" * 32)
    ck("没有 SHA256", parse_asset_sha256("随便写写", "x.zip") is None)
    ck("版本比较", is_newer("v0.2.0", "0.1.0") and not is_newer("v0.1.0", "0.1.0"))

    rel = {"tag_name": "v0.1.0", "body": body,
           "assets": [{"name": "touchkeys-plugin-0.1.0.zip",
                       "browser_download_url": "https://example.invalid/t.zip",
                       "size": 1234}]}
    r = check("touchkeys", opener=lambda u, t: json.dumps(rel).encode())
    ck("check 成功", r["ok"], r.get("why"))
    ck("check 取到地址", r["url"].endswith("t.zip"))
    ck("check 取到 sha", r["sha256"] == "a1" * 32)

    rel2 = {"tag_name": "v0.1.0", "body": "touchbar-plugin-0.1.0.zip sha256: " + "b2" * 32,
            "assets": [{"name": "touchbar-plugin-0.1.0.zip",
                        "browser_download_url": "https://example.invalid/tb.zip", "size": 99}]}
    r2 = check("touchbar", opener=lambda u, t: json.dumps(rel2).encode())
    ck("第二个插件按自己的资产名匹配",
       r2["ok"] and r2["asset"] == "touchbar-plugin-0.1.0.zip", r2.get("why"))

    try:
        download("https://example.invalid/t.zip", os.path.join(tempfile.gettempdir(), "x.zip"),
                 sha256=None, opener=lambda u, t: b"data")
        ck("无 sha 拒绝", False)
    except PluginError:
        ck("无 sha 拒绝", True)

    # 环境里残留的 DPTOUCH_PLUGINS_DIR 不能把**打包版正常启动**的插件目录换走:
    # 那会让已装插件全部显示「未安装」, 装新插件也写到临时目录。
    _env = dict(os.environ)
    _had_frozen = hasattr(sys, "frozen")
    _frozen_was = getattr(sys, "frozen", None)
    _tmp = os.path.join(tempfile.gettempdir(), "not-used")
    try:
        os.environ["DPTOUCH_PLUGINS_DIR"] = _tmp
        for _k in ("DPTOUCH_SELFTEST_WINDOW", "DPTOUCH_SELFTEST_PLUGIN"):
            os.environ.pop(_k, None)
        setattr(sys, "frozen", True)
        ck("打包版忽略残留的插件目录覆盖",
           plugins_dir() == os.path.expanduser("~/Library/Application Support/MipadDPTouch/plugins"),
           plugins_dir())
        os.environ["DPTOUCH_SELFTEST_WINDOW"] = "exit"
        ck("打包版自检仍可用覆盖", plugins_dir() == _tmp, plugins_dir())
        os.environ.pop("DPTOUCH_SELFTEST_WINDOW")
        delattr(sys, "frozen")
        ck("开发态/测试工具仍可用覆盖", plugins_dir() == _tmp, plugins_dir())
    finally:
        if _had_frozen:
            sys.frozen = _frozen_was
        elif hasattr(sys, "frozen"):
            delattr(sys, "frozen")
        os.environ.clear()
        os.environ.update(_env)

    return {"ok": not bad, "passed": ok, "fail": bad}


if __name__ == "__main__":
    print(json.dumps(selftest_offline(), ensure_ascii=False))
