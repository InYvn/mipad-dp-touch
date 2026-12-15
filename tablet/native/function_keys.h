/* Linux evdev -> the existing 9-byte keyboard report. No change to the
 * trackpad or digitizer descriptors. Values are (modifier byte << 8) | usage.
 * The Mac bridge recognises all four modifiers + keypad 1..6 only on this
 * tablet. Its keyboard has no numpad. Even Fn+Fx with all modifiers is free.
 * Plain Fn+Fx is a real F key, including the non-contiguous Linux F11/F12. */
#ifndef MIPAD_FUNCTION_KEYS_H
#define MIPAD_FUNCTION_KEYS_H

#include <stdint.h>

#ifndef KEY_DO_NOT_DISTURB
#define KEY_DO_NOT_DISTURB 0x24f
#endif

static uint16_t tg_function_action(unsigned code, int value, int consumer, uint8_t mods) {
    if (value != 1 && value != 2) return 0;
    /* Only continuous adjustments repeat. Never toggle mute twice on hold. */
    if (value == 2 && code != KEY_BRIGHTNESSDOWN && code != KEY_BRIGHTNESSUP &&
        code != KEY_VOLUMEDOWN && code != KEY_VOLUMEUP) return 0;

    if (!consumer) {
        if (code >= KEY_F1 && code <= KEY_F10)
            return (uint16_t)((mods << 8) | (0x3a + code - KEY_F1));
        if (code == KEY_F11 || code == KEY_F12)
            return (uint16_t)((mods << 8) | (0x44 + code - KEY_F11));
    }
    /* Accept only explicit semantic events. Never guess from KEY_UNKNOWN,
     * the physical position of a key or from arbitrary scan bytes. */
    switch (code) {
        case KEY_BRIGHTNESSDOWN: return 0x0f59;
        case KEY_BRIGHTNESSUP:   return 0x0f5a;
        case KEY_MICMUTE:        return 0x0f5b;
        case KEY_SYSRQ:
        case KEY_PRINT:
        case KEY_SELECTIVE_SCREENSHOT: return 0x0f5c;
        case KEY_VOICECOMMAND:
        case KEY_ASSISTANT:      return 0x0f5d;
        case KEY_DO_NOT_DISTURB: return 0x0f5e;
        default: break;
    }
    /* The shared keyboard node already forwards ordinary audio keys. */
    if (!consumer) return 0;
    switch (code) {
        case KEY_PREVIOUSSONG: return 0x006b;
        case KEY_PLAYPAUSE:    return 0x006c;
        case KEY_NEXTSONG:     return 0x006d;
        case KEY_MUTE:         return 0x007f;
        case KEY_VOLUMEDOWN:   return 0x0081;
        case KEY_VOLUMEUP:     return 0x0080;
        case KEY_STOPCD:       return 0x00b7;
        default: return 0;
    }
}

#endif
