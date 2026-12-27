#!/usr/bin/env python3
"""Assemble a local test kit from ./build_app.sh. Never launch the app or upload files."""
import argparse
import hashlib
from io import BytesIO
import os
from pathlib import Path
import plistlib
import posixpath
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


APP = "Mipad DP Touch.app"
EXE = "Contents/MacOS/MipadDPTouch"
ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "src" / "dptouch_display_plugins.py"
sys.path.insert(0, str(ROOT / "tablet"))
import package_pen_split as tablet

ARTIFACTS = ROOT / "build/dp-preview"
GUIDES = ("docs/dp-in-preview.md", "docs/dp-in-plugins.md", "tablet/README.md", "docs/dp-in-exercises.txt",
          "audio/README.md", "audio/mic/README.md", "docs/dp-in-microphone.md")
SAMPLES = ("assets/plugin-previews/沿海笔记.mdpnotes", "assets/plugin-previews/勾股练习.mdpboard",
           "assets/plugin-previews/山间校对.mdpproof",
           "assets/plugin-previews/沿江漫步-A.pdf","assets/plugin-previews/沿江漫步-B.pdf")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def verify_host(bundle, registry):
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", bundle], check=True)
    info = plistlib.loads((bundle / "Contents/Info.plist").read_bytes())
    if (info.get("CFBundleIdentifier") != "io.github.inyvn.xiaomi-dptouch"
            or info.get("CFBundleExecutable") != "MipadDPTouch"
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", info.get("CFBundleShortVersionString", ""))
            or info.get("CFBundleVersion") != info.get("CFBundleShortVersionString")
            or info.get("DPPluginRegistrySHA256") != digest(registry)):
        raise ValueError("Host metadata or plugin registry mismatch. Rebuild with ./build_app.sh")
    return info["CFBundleShortVersionString"]


def module_bytes(path, version):
    """Use only the just-built module, including its actual installer and native code."""
    if path.is_symlink() or path.name != f"mipad-dp-touch-module-v{version}.zip":
        raise ValueError("Expected the tablet ZIP for App " + version)
    blob = path.read_bytes()
    with ZipFile(BytesIO(blob)) as archive:
        if "lib/fullsplit-v4.so" not in archive.namelist():
            raise ValueError("Missing compatibility library")
        actual, expected = tablet.module_files(
            ROOT / "tablet/native/build/fullsplit-pen-split.so", archive.read("lib/fullsplit-v4.so"))
        if actual != version:
            raise ValueError("The tablet module and Mac App versions differ")
        tablet.verify_archive(archive, expected)
    return blob


def documents(revision):
    """Include only linked product images and the original practice documents."""
    repo = "https://github.com/InYvn/mipad-dp-touch/blob/" + (revision or "main")
    data = {"LICENSE": (ROOT / "LICENSE").read_bytes()}
    for name in GUIDES:
        doc = (ROOT / name).read_text(encoding="utf-8")
        if name == "tablet/README.md":
            doc = doc.replace("(../README.md#", "(" + repo + "/README.md#")
        data[name] = doc.encode()
        for link in re.findall(r"\]\(([^)]+)\)", doc):
            if link.startswith(("#", "https://", "http://")):
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), link.split("#")[0]))
            if target in GUIDES or target in data:
                continue
            if (target not in SAMPLES and not re.fullmatch(
                    r"assets/(?:dp-|plugin-previews/touch)[a-z-]+\.png", target)):
                raise ValueError("Unrecognized local link in %s: %s" % (name, link))
            path = ROOT / target
            if path.resolve() != path or not path.is_file():
                raise ValueError("Missing or linked asset: " + target)
            data[target] = path.read_bytes()
    if not all(name in data for name in SAMPLES):
        raise ValueError("All practice documents must be linked by the guide.")
    return data


def contents(version, arch, revision, binary_hash, module=None):
    data = documents(revision)
    if module is not None:
        data["tablet/" + module.name] = module_bytes(module, version)
        tablet_step = ("在平板上用 KernelSU 安装 tablet/" + module.name + "，保留 ZIP 原样。\n"
                       "   模块会自动启用，首次默认普通双接口，升级保留触控模式。无需打开模块页。\n"
                       "   已接线时会等拔线后再切换。仅当显示「待更新」时，拔线后按原方式热重启。")
    else:
        tablet_step = "此包只包含 Mac 端。平板可沿用现有模块，安装方法见 tablet/README.md。"
    guide = (ROOT / "docs/dp-in-quickstart.txt").read_text(encoding="utf-8")
    identity = ("源码版本  " + revision + "\n" if revision else "") + "App 可执行文件 SHA-256  " + binary_hash
    data["先读我.txt"] = guide.format(architecture=arch, version=version, tablet_step=tablet_step,
                                     identity=identity).encode()
    data["SHA256SUMS"] = "".join(
        "%s  %s\n" % (digest(blob), name) for name, blob in sorted(data.items())
    ).encode()
    return data


def append_documents(archive, kit, data):
    # ditto preserves the signed bundle, but does not set the ZIP UTF-8 flag
    # on Chinese filenames. Write the guides and samples with explicit names.
    with ZipFile(archive, "a", compression=ZIP_DEFLATED) as z:
        for relative, blob in data.items():
            path = kit / relative
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(blob)
            z.write(path, kit.name + "/" + relative)


def publish(output, revision=None, module=None):
    if revision and not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Supply the full 40-digit source commit ID.")
    registry = REGISTRY.read_bytes()
    bundle = ROOT / "dist-pyi" / APP
    version = verify_host(bundle, registry)
    binary_hash = digest((bundle / EXE).read_bytes())
    arch = subprocess.check_output(["/usr/bin/lipo", "-archs", bundle / EXE], text=True).strip()
    data = contents(version, "Mac · " + arch, revision, binary_hash, module)
    name = "Mipad-DP-Touch-Preview-" + (version + "-" if module is not None else "")
    name += revision[:7] if revision else binary_hash[:12]
    output.mkdir(exist_ok=True, parents=True)
    target = output / (name + ".zip")
    if target.exists():
        raise FileExistsError("Will not overwrite " + str(target))
    with tempfile.TemporaryDirectory(prefix=".kit-", dir=output) as tmp:
        kit = Path(tmp) / name
        archive = Path(tmp) / target.name
        check = Path(tmp) / "unpacked"
        kit.mkdir()
        subprocess.run(["/usr/bin/ditto", bundle, kit / APP], check=True)
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        kit, archive], check=True)
        append_documents(archive, kit, data)
        with ZipFile(archive) as z:
            bad = z.testzip()
            if bad:
                raise ValueError("Invalid ZIP entry: " + bad)
            if not {name + "/" + relative for relative in data}.issubset(z.namelist()):
                raise ValueError("Preview document filename did not round-trip through ZIP")
        subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, check], check=True)
        restored = check / name
        verify_host(restored / APP, registry)
        if digest((restored / APP / EXE).read_bytes()) != binary_hash:
            raise ValueError("Host binary changed during packaging.")
        for relative, blob in data.items():
            if (restored / relative).read_bytes() != blob:
                raise ValueError("Artifact changed during packaging: " + relative)
        # Atomic, no replacement even if two builds race to the same destination.
        os.link(archive, target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ARTIFACTS)
    parser.add_argument("--revision", help="Full source commit ID, for a clean archived checkout only")
    parser.add_argument("--module", type=Path, help="Include a matching ZIP built by tablet/build_module.sh")
    args = parser.parse_args()
    try:
        result = publish(args.output.resolve(), args.revision, args.module)
    except (BadZipFile, OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(digest(result.read_bytes()), result)
