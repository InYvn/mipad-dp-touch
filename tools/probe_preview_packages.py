#!/usr/bin/env python3
"""Open only a disposable build's plugin self-test. Never trigger a normal launch."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))
import dptouch_plugin as P


def probe(bundle, artifacts):
    with (bundle/"Contents"/"Info.plist").open("rb") as f:
        info = plistlib.load(f)
    if (info.get("CFBundleIdentifier") != "io.github.inyvn.xiaomi-dptouch"
            or info.get("CFBundleExecutable") != "MipadDPTouch"):
        raise ValueError("Select the newly built Mipad DP Touch.app")
    exe = bundle/"Contents"/"MacOS"/"MipadDPTouch"
    with tempfile.TemporaryDirectory(prefix="mdp-preview-probe-") as tmp:
        plugins = Path(tmp)/"plugins"
        for item in P.PREVIEWS:
            path = artifacts/item["asset"]
            P.install_from_zip(path,"preview",info["CFBundleShortVersionString"],
                               base=plugins,pid=item["id"])
        clean = {k:v for k,v in os.environ.items() if not k.startswith("DPTOUCH_")}
        for item in P.PREVIEWS:
            pid = item["id"]
            test_dir = Path(tmp)/pid
            test_dir.mkdir()
            env = dict(clean,DPTOUCH_PLUGINS_DIR=str(plugins),DPTOUCH_TEST_DIR=str(test_dir),
                       DPTOUCH_SELFTEST_PLUGIN=pid,DPTOUCH_NO_ALERT="1")
            run = subprocess.run([str(exe)],cwd=tmp,env=env,timeout=25,capture_output=True)
            log = test_dir/"selftest.log"
            report = log.read_text(encoding="utf-8") if log.exists() else ""
            passed = "PLUGIN OK " + pid + " "
            checked = "PLUGIN CHECK " + pid + " "
            if run.returncode or passed not in report or checked not in report or "Traceback" in report:
                raise RuntimeError(f"{pid}: {run.returncode}\n{report[-1800:]}\n"
                                   +run.stderr.decode("utf-8","replace")[-800:])
            print(next(line for line in report.splitlines() if checked in line))
            print(next(line for line in report.splitlines() if passed in line))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app",type=Path)
    parser.add_argument("--artifacts",type=Path,default=ROOT/"build"/"dp-plugins")
    args = parser.parse_args()
    probe(args.app.resolve(),args.artifacts.resolve())
