/* Linux evdev -> the existing 9-byte keyboard report. No change to the
 * trackpad or digitizer descriptors. Values are (modifier byte << 8) | usage.
 * The Mac bridge recognises all four modifiers + keypad 1..6 only on this
 * tablet. Its keyboard has no numpad. Even Fn+Fx with all modifiers is free.
 * Plain Fn+Fx is a real F key, including the non-contiguous Linux F11/F12. */
#ifndef MIPAD_FUNCTION_KEYS_H
#define MIPAD_FUNCTION_KEYS_H

#include <stdint.h>
#include <string.h>

#ifndef KEY_DO_NOT_DISTURB
#define KEY_DO_NOT_DISTURB 0x24f
#endif

/* Pad 9 Pro Max IIC keyboard, firmware 0024. Bare F3..F6 are *not*
 * the standard F3..F6 keys. Do not apply these aliases to other keyboards,
 * the consumer collection, or to the F13/F16..F18 gesture transport. */
static int tg_is_pogo_keyboard(const char *name, unsigned bus, unsigned vendor, unsigned product) {
    return bus == 0x06 && vendor == 0x15d9 && product == 0x00a3 &&
           strcmp(name, "Xiaomi Keyboard") == 0;
}

static uint16_t tg_pogo_icon(unsigned code, int value) {
    if (value != 1) return 0; /* Ignore releases and hardware repeats. */
    switch (code) {
        case KEY_F20:   return 0x0f5b; /* F3: microphone */
        case KEY_SYSRQ: return 0x0f5c; /* F4: screenshot */
        case KEY_F24:   return 0x0f5d; /* F5: assistant */
        case KEY_F23:   return 0x0f5e; /* F6: Do Not Disturb */
        default:        return 0;
    }
}

struct tg_icon_press {
    int64_t event_us, seen_ms;
    int source;
};

/* The HAL and the passive reader may see the same kernel event. A different
 * EVIOCSCLOCKID can give the two copies different timestamps. Only apply the
 * short arrival-time fallback across readers, never across different keys. */
static int tg_claim_icon(struct tg_icon_press *last, int source, int64_t event_us, int64_t now_ms) {
    if (last->source && last->source != source &&
        ((event_us && last->event_us == event_us) || now_ms - last->seen_ms < 50))
        return 0;
    *last = (struct tg_icon_press){event_us, now_ms, source};
    return 1;
}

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
