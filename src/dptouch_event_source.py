"""Attribute reserved keys and wheel ticks to a connected tablet, or pass them through."""
import ctypes as C
from functools import lru_cache

import Quartz as Q
import hid_bridge as H

# Undocumented CGEvent sender field. Missing/unknown senders must always pass
# through. The registry ID is per service, unlike a keyboard layout or key code.
_SENDER_ID = 87
_PARENTS = 0x01 | 0x02  # kIORegistryIterateRecursively | kIORegistryIterateParents


def _number(service, name):
    key = H.cfstr(name)
    try:
        ref = H.iokit.IORegistryEntrySearchCFProperty(service, b"IOService", key, None, _PARENTS)
    finally:
        H.cf.CFRelease(key)
    if not ref:
        return None
    try:
        n = C.c_int32()
        if (H.cf.CFGetTypeID(ref) == H.cf.CFNumberGetTypeID() and
                H.cf.CFNumberGetValue(ref, H.SINT32, C.byref(n))):
            return n.value
    finally:
        H.cf.CFRelease(ref)
    return None


@lru_cache(maxsize=64)
def sender_identity(sender):
    """Look up each registry ID once, outside the normal per-tick path."""
    io, cf = H.iokit, H.cf
    io.IORegistryEntryIDMatching.argtypes = [C.c_uint64]
    io.IORegistryEntryIDMatching.restype = C.c_void_p
    io.IOServiceGetMatchingService.argtypes = [C.c_uint32, C.c_void_p]
    io.IOServiceGetMatchingService.restype = C.c_uint32
    io.IORegistryEntrySearchCFProperty.argtypes = [
        C.c_uint32, C.c_char_p, C.c_void_p, C.c_void_p, C.c_uint32]
    io.IORegistryEntrySearchCFProperty.restype = C.c_void_p
    io.IOObjectRelease.argtypes = [C.c_uint32]
    cf.CFGetTypeID.argtypes = [C.c_void_p]
    cf.CFGetTypeID.restype = cf.CFNumberGetTypeID.restype = C.c_ulong
    match = io.IORegistryEntryIDMatching(sender)
    service = io.IOServiceGetMatchingService(0, match) if match else 0  # consumes match
    if not service:
        return None
    try:
        for vendor, product in ((b"VendorID", b"ProductID"), (b"idVendor", b"idProduct")):
            vid, pid = _number(service, vendor), _number(service, product)
            if vid is not None and pid is not None:
                return vid, pid
    finally:
        io.IOObjectRelease(service)
    return None


def sender_id(event):
    return Q.CGEventGetIntegerValueField(event, _SENDER_ID)


def from_tablet(event, engine):
    # Engine publishes a fresh devices list on each device change. Never wait
    # for the HID thread's lock in a system event tap.
    devices = engine.devices
    if not engine.running or not devices:
        return False
    try:
        sender = sender_id(event)
        if sender <= 0:
            return False
        pair = sender_identity(sender)
        return any(known and (vid, pid) == pair for _, vid, pid, known in devices)
    except Exception:
        return False
