#!/usr/bin/env python3
"""Developer fixtures for host integration tests. Never used by the App or the App build."""
import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dptouch_plugin as P

# Run integration tests against the original compatibility set, independent of
# what each project's latest release is. Normal installations always use latest.
ARTIFACTS = ROOT / "build" / "dp-plugin-fixtures"


def source(pid):
    version, digest, _ = P.LEGACY_INSTALLS[pid]
    name = f"{pid}-plugin-{version}.zip"
    url = f"{P.releases_page(pid)}/download/v{version}/{name}"
    return name, url, digest


def verified(pid, directory=ARTIFACTS):
    name, _, expected = source(pid)
    path = directory / name
    if path.is_symlink() or not path.is_file() or path.stat().st_size > P.MAX_ZIP_BYTES:
        raise FileNotFoundError(f"{name} missing. Run python3 tools/fetch_dp_plugins.py")
    blob = path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError("Unexpected SHA256 for " + name)
    return blob


def install(pid, base, directory=ARTIFACTS, host="2.5.0"):
    version, digest, _ = P.LEGACY_INSTALLS[pid]
    return P.install_from_zip(verified(pid, directory), P.releases_page(pid), host, base=base,
                              sha256=digest, pid=pid, expected_version="v" + version)


def fetch(pid, directory):
    name, url, digest = source(pid)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    if not target.exists() and not target.is_symlink():
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            path = Path(tmp) / name
            P.download(url, path, sha256=digest, timeout=60)
            os.link(path, target)
    verified(pid, directory)
    print("Verified", name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    for project in P.DISPLAY_PLUGINS:
        fetch(project["id"], args.output)
