"""Install only current, per-build preview ZIPs into a disposable test root."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dptouch_plugin as P
import package_dp_plugins as PKG


def plugin(pid, root):
    meta, blob = PKG.package(pid)
    if meta != P.preview(pid):
        raise AssertionError("run tools/package_dp_plugins.py --refresh after changing a preview")
    with patch.dict(os.environ, DPTOUCH_PLUGINS_DIR=str(root)):
        P.install_from_zip(blob, "preview", "2.5.0", base=root, pid=pid)
        return P.load(pid, base=root)


LAYOUT = {"primary": 1, "drawing": 20, "tablet": 20, "rotation": 0, "mirrored": False,
          "screens": [
              {"id": 1, "builtin": True, "name": "Mac", "rotation": 0,
               "frame": (0, 0, 1440, 900), "visible": (0, 56, 1440, 808), "work": (0, 36, 1440, 808)},
              {"id": 20, "builtin": False, "name": "MI DISPLAY", "rotation": 0,
               "frame": (-1704, 0, 1704, 1136), "visible": (-1704, 0, 1704, 1110),
               "work": (-1704, -210, 1704, 1110)}]}

# Keep the same IDs, but move the origin and menu bar to the tablet. The
# monitor extends below it. Screen order deliberately differs from LAYOUT.
TABLET_PRIMARY = {"primary": 20, "drawing": 20, "tablet": 20, "rotation": 0, "mirrored": False,
                  "screens": [
                      {"id": 20, "builtin": False, "name": "MI DISPLAY", "rotation": 0,
                       "frame": (0, 0, 1704, 1136), "visible": (0, 73, 1704, 1033),
                       "work": (0, 30, 1704, 1033)},
                      {"id": 1, "builtin": False, "name": "G27q-30", "rotation": 0,
                       "frame": (1704, -304, 2560, 1440), "visible": (1704, -304, 2560, 1410),
                       "work": (1704, 30, 2560, 1410)}]}
