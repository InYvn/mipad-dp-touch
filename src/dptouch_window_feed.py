"""Optional native output for one window or a digitizer canvas, never both.

Importing this module does not load ScreenCaptureKit. No lookup in the working
directory, a downloaded plugin directory or an environment-provided path.
"""
from pathlib import Path
import sys


_LIBRARY = "libDPTWindowFeed.dylib"
_handle = None


def library():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent.parent / "Frameworks" / _LIBRARY
    return Path(__file__).resolve().parents[1] / "build/native" / _LIBRARY


def available():
    from Foundation import NSProcessInfo
    path = library()
    return (NSProcessInfo.processInfo().isOperatingSystemAtLeastVersion_((15, 2, 0))
            and path.is_absolute() and not path.is_symlink() and path.is_file())


def create():
    """An idle, single-use relay. Only an explicit selectWindow shows the OS picker."""
    global _handle
    import ctypes
    import objc
    if not available():
        raise RuntimeError("此版本未提供系统共享选择器。")
    if _handle is None:
        _handle = ctypes.CDLL(str(library()))
    return objc.lookUpClass("DPTSingleWindowFeed").alloc().init()
