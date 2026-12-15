"""Optional DisplayPort audio following. No recording, gain or alert routing.

CoreAudio device IDs are transient. Keep only a fingerprint of the opaque
device UID in preferences. Match the UID again at each write, including when
giving the user's previous output back.
"""
import ctypes as C
from dataclasses import dataclass
import hashlib
import re


AUTO = 'auto'
DISPLAY_TRANSPORTS = (b'dprt', b'hdmi')
SYSTEM = 1  # kAudioObjectSystemObject


def binding(value):
    if value == AUTO:
        return AUTO
    if isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value):
        return value
    return None  # invalid saved binding must never silently select auto


@dataclass(frozen=True)
class Output:
    number: int
    key: str
    name: str
    transport: bytes

    @property
    def display(self):
        return self.transport in DISPLAY_TRANSPORTS


def unique(outputs, key):
    matches = [item for item in outputs if item.key == key]
    return matches[0] if len(matches) == 1 else None


def choose(outputs, preferred):
    if preferred != AUTO:
        item = unique(outputs, binding(preferred))
        return item if item and item.display else None
    matches = [item for item in outputs if item.display and
               " ".join(item.name.upper().split()) in ("MI DISPLAY", "XIAOMI PAD 9 PRO MAX")]
    return unique(outputs, matches[0].key) if len(matches) == 1 else None


def _address(selector, scope=b'glob'):
    return (C.c_uint32 * 3)(int.from_bytes(selector, 'big'), int.from_bytes(scope, 'big'), 0)


class CoreAudio:
    """Only the system default *output* selector is writable through this API."""
    def __init__(self):
        lib = C.CDLL('/System/Library/Frameworks/CoreAudio.framework/CoreAudio')
        args = [C.c_uint32, C.c_void_p, C.c_uint32, C.c_void_p]
        self._size = lib.AudioObjectGetPropertyDataSize
        self._size.argtypes = args + [C.POINTER(C.c_uint32)]
        self._get = lib.AudioObjectGetPropertyData
        self._get.argtypes = args + [C.POINTER(C.c_uint32), C.c_void_p]
        self._set = lib.AudioObjectSetPropertyData
        self._set.argtypes = args + [C.c_uint32, C.c_void_p]
        self._writable = lib.AudioObjectIsPropertySettable
        self._writable.argtypes = [C.c_uint32, C.c_void_p, C.POINTER(C.c_uint8)]
        cf = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        self._string = cf.CFStringGetCString
        self._string.argtypes = [C.c_void_p, C.c_char_p, C.c_long, C.c_uint32]
        self._string.restype = C.c_uint8
        self._release = cf.CFRelease
        self._release.argtypes = [C.c_void_p]
        self._release.restype = None

    def _scalar(self, number, selector, scope=b'glob', typ=C.c_uint32):
        result = typ()
        size = C.c_uint32(C.sizeof(result))
        if (self._get(number, _address(selector, scope), 0, None, C.byref(size), C.byref(result))
                or size.value != C.sizeof(result)):
            return None
        return result.value

    def _text(self, number, selector):
        ref = self._scalar(number, selector, typ=C.c_void_p)
        if not ref:
            return ''
        try:
            buf = C.create_string_buffer(4096)
            if self._string(ref, buf, len(buf), 0x08000100):  # kCFStringEncodingUTF8
                return buf.value.decode('utf-8')
            return ''
        finally:
            self._release(ref)

    def _key(self, number):
        uid = self._text(number, b'uid ')
        return hashlib.sha256(uid.encode()).hexdigest() if uid else ''

    def current(self):
        number = self._scalar(SYSTEM, b'dOut')
        return self._key(number) if number else ''

    def outputs(self):
        address = _address(b'dev#')
        size = C.c_uint32()
        if (self._size(SYSTEM, address, 0, None, C.byref(size)) or
                size.value % 4 or not 0 < size.value <= 4096):
            return ()
        ids = (C.c_uint32 * (size.value // 4))()
        if (self._get(SYSTEM, address, 0, None, C.byref(size), ids)
                or size.value > C.sizeof(ids) or size.value % 4):
            return ()
        out = []
        for number in ids[:size.value // 4]:
            if (not number or self._scalar(number, b'livn') != 1 or
                    self._scalar(number, b'dflt', b'outp') != 1):
                continue
            key = self._key(number)
            if not key:
                continue
            transport = self._scalar(number, b'tran') or 0
            name = self._text(number, b'lnam').strip()
            out.append(Output(number, key, name, transport.to_bytes(4, 'big')))
        return tuple(out)

    def request(self, destination, expected):
        """Request a switch only if the previously observed output is still current."""
        address = _address(b'dOut')
        writable = C.c_uint8()
        if (not expected or not destination.key or
                self._writable(SYSTEM, address, C.byref(writable)) or not writable.value):
            return False
        number = destination.number
        if (self._scalar(number, b'livn') != 1 or self._scalar(number, b'dflt', b'outp') != 1
                or self._key(number) != destination.key or self.current() != expected):
            return False
        target = C.c_uint32(number)
        return self._set(SYSTEM, address, 0, None, C.sizeof(target), C.byref(target)) == 0


class AudioFollow:
    """One switch attempt per attachment. Releasing ownership is conditional.

    A successful AudioObjectSetPropertyData request does not prove that HAL
    has completed the change. Observe the actual default on subsequent ticks.
    No polling loop, sleeping or reasserting output after a manual change.
    """
    def __init__(self, backend=None):
        self.backend = backend
        self.options = ()
        self.message = '未开启'
        self._reset()

    def _reset(self):
        self._missing = False
        self.session = None
        self.before = ''
        self.held = ''   # last confirmed app-selected route, retained during a rebind
        self.target = ''
        self.phase = 'idle'
        self.waits = 0

    def _audio(self):
        if self.backend is None:
            self.backend = CoreAudio()
        return self.backend

    def _outputs(self):
        outputs = self._audio().outputs()
        self.options = tuple(o for o in outputs if o.display)
        return outputs

    def inspect(self):
        """Populate the preference menu without changing the audio route."""
        try:
            self._outputs()
        except Exception:
            self.options = ()
        return self.options

    def _done(self, message, *, relinquish=False):
        if relinquish:
            self.held = ''
        self.phase = 'done'
        self.message = message

    def stop(self):
        """Best-effort handback. Never overwrite a newer choice or guess a fallback."""
        message = ''
        try:
            if self.before and (self.held or self.phase == 'pending'):
                audio = self._audio()
                current = audio.current()
                if (current and current != self.before and
                        (current == self.held or (self.phase == 'pending' and current == self.target))):
                    previous = unique(self._outputs(), self.before)
                    if not previous:
                        message = '原输出不可用，保留系统选择'
                    elif not audio.request(previous, current):
                        message = '未能恢复原输出，请检查系统声音设置'
                    elif audio.current() == self.before:
                        message = '已恢复原输出'
                    else:
                        message = '已请求恢复原输出，请以系统为准'
        except Exception:
            message = '无法核对声音输出，请检查系统声音设置'
        finally:
            self._reset()
            self.message = message or '未开启'

    def observe_display(self, enabled, connected, preferred=AUTO):
        """Ignore one missing screen sample during a mode change or EDID refresh.

        A single empty list must not erase a manual headphone choice or send
        audio back to the speakers while a mirror group is being recreated.
        Disabling the feature and stopping the app remain immediate.
        """
        if enabled and not connected and self.session is not None and not self._missing:
            self._missing = True
            if self.phase == 'waiting':
                self.target = ''
            return
        self._missing = False
        self.tick(enabled, connected, preferred)

    def tick(self, enabled, connected, preferred=AUTO):
        try:
            self._tick(enabled, connected, preferred)
        except Exception:
            # A transient CoreAudio problem must not stop the HID bridge. If
            # the request was submitted, retain the original handback token.
            self.message = '暂时无法读取系统声音输出'
            if self.phase not in ('pending', 'owned'):
                self.phase = 'done'

    def _tick(self, enabled, connected, preferred):
        if not enabled or not connected:
            if self.session is not None:
                self.stop()
            if enabled and self.message == '未开启':
                self.message = '等待连接已识别的小米平板'
            if not enabled and self.message.startswith('等待'):
                self.message = '未开启'
            return
        if self.session != preferred:
            # Changing a binding must not send sound back to the speakers
            # between display outputs. First settle an in-flight request.
            if self.phase == 'pending':
                live = self._audio().current()
                if live == self.target:
                    self.held = live
                elif (not live or live == (self.held or self.before)) and self.waits < 3:
                    self.waits += 1
                    return
                elif live and live != (self.held or self.before):
                    self.session = preferred
                    self._done('声音输出已更改，本次连接不再切换', relinquish=True)
                    return
            if not self.held:
                self._reset()
            self.session = preferred
            self.phase = 'waiting'
            self.target = ''
            self.waits = 0
        if self.phase == 'done':
            return
        audio = self._audio()
        current = audio.current()
        if self.phase in ('owned', 'pending'):
            if current == self.target:
                self.phase = 'owned'
                self.held = current
                self.message = '已切换到平板音频'
            elif current and (self.phase == 'owned' or current != (self.held or self.before)):
                self._done('声音输出已更改，本次连接不再切换', relinquish=True)
            elif self.phase == 'pending':
                self.waits += 1
                if self.waits >= 3:
                    self._done('未确认切换，请检查系统声音设置')
            return

        if preferred is None or not binding(preferred):
            self._done('已保存的输出无效，请重新选择')
            return
        if not current:
            self.target = ''
            self.message = '等待系统声音输出就绪'
            return
        if not self.before:
            self.before = current
        outputs = self._outputs()
        candidate = choose(outputs, preferred)
        if candidate and current == candidate.key:
            if current == self.held:
                self.target, self.phase = current, 'owned'
                self.message = '已切换到平板音频'
            else:
                self._done('系统已在使用平板音频', relinquish=True)
            return
        if current != (self.held or self.before):
            self._done('声音输出已更改，本次连接不再切换', relinquish=True)
            return
        if not candidate:
            self.target = ''
            self.message = ('未找到唯一的平板音频，可手动选择' if preferred == AUTO
                            else '等待已绑定的声音输出')
            return
        if not unique(outputs, self.before):
            self.target = ''
            self.message = '无法确认原输出，暂不切换'
            return
        if self.target != candidate.key:
            self.target = candidate.key
            self.message = '正在确认平板音频'
            return  # same route and endpoint must survive two consecutive polls
        if not audio.request(candidate, current):
            self._done('切换未成功，请检查系统声音设置')
            return
        self.phase = 'pending'
        self.message = '正在切换声音输出'
