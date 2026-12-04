"""Which Mac family are we running on, for the device-stage illustration.

`hw.model` is cheap but Apple Silicon identifiers are opaque (`Mac16,10`),
so known machines come from a table and anything unknown asks
`system_profiler` once. The UI only needs a family, never a marketing name
with chip and year.
"""
import os
import subprocess
from functools import lru_cache

FAMILIES = ("MacBook", "Mac mini", "Mac Studio", "iMac", "Mac Pro", "Mac")

_BY_ID = {
    # MacBook Air
    "MacBookAir10,1": "MacBook", "Mac14,2": "MacBook", "Mac14,15": "MacBook",
    "Mac15,12": "MacBook", "Mac15,13": "MacBook",
    # MacBook Pro
    "MacBookPro17,1": "MacBook", "MacBookPro18,3": "MacBook", "MacBookPro18,4": "MacBook",
    "Mac14,5": "MacBook", "Mac14,6": "MacBook", "Mac14,9": "MacBook", "Mac14,10": "MacBook",
    "Mac15,3": "MacBook", "Mac15,6": "MacBook", "Mac15,7": "MacBook", "Mac15,8": "MacBook",
    "Mac16,1": "MacBook", "Mac16,2": "MacBook", "Mac16,5": "MacBook", "Mac16,6": "MacBook",
    "Mac16,7": "MacBook", "Mac16,8": "MacBook",
    # Mac mini
    "Macmini9,1": "Mac mini", "Mac14,3": "Mac mini", "Mac14,12": "Mac mini",
    "Mac16,10": "Mac mini", "Mac16,11": "Mac mini",
    # Mac Studio
    "Mac13,1": "Mac Studio", "Mac13,2": "Mac Studio",
    "Mac14,13": "Mac Studio", "Mac14,14": "Mac Studio",
    # Mac Pro
    "Mac14,8": "Mac Pro",
    # iMac
    "iMac21,1": "iMac", "iMac21,2": "iMac", "Mac15,4": "iMac", "Mac15,5": "iMac",
}

_BY_NAME = {
    "MacBook": "MacBook", "MacBook Air": "MacBook", "MacBook Pro": "MacBook",
    "Mac mini": "Mac mini", "Mac Studio": "Mac Studio", "iMac": "iMac",
    "iMac Pro": "iMac", "Mac Pro": "Mac Pro",
}


def _run(argv, timeout):
    try:
        out = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=timeout, check=False)
        return out.stdout.decode("utf-8", "replace").strip()
    except Exception:
        return ""


@lru_cache(maxsize=1)
def hw_model():
    return _run(["/usr/sbin/sysctl", "-n", "hw.model"], 2.0)


def _from_profiler():
    text = _run(["/usr/sbin/system_profiler", "SPHardwareDataType"], 3.0)
    for line in text.splitlines():
        if "Model Name:" in line:
            return _BY_NAME.get(line.split(":", 1)[1].strip())
    return None


def family_for_model(model):
    """Pure identifier mapping; None means the table cannot tell."""
    model = str(model or "").strip()
    if model in _BY_ID:
        return _BY_ID[model]
    for prefix, name in (("MacBook", "MacBook"), ("Macmini", "Mac mini"),
                         ("MacStudio", "Mac Studio"), ("iMac", "iMac"),
                         ("MacPro", "Mac Pro")):
        if model.startswith(prefix):
            return name
    return None


@lru_cache(maxsize=1)
def family():
    """Return one of FAMILIES; never raises and never blocks for long."""
    forced = os.environ.get("DPTOUCH_HOST_FAMILY", "").strip()
    if forced in FAMILIES:
        return forced
    model = hw_model()
    known = family_for_model(model)
    if known:
        return known
    # Bare `MacNN,N` not in the table: ask the system once, then fall back.
    return _from_profiler() or "Mac"


def label(fam=None):
    """Display name for the host caption (family only, per product decision)."""
    fam = fam or family()
    return "此 Mac" if fam == "Mac" else fam
