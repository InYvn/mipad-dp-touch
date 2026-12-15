/* Host-side evdev fixtures. Android builds use the NDK's input-event-codes.h. */
#include <assert.h>
#include <stdio.h>

#ifdef __linux__
#include <linux/input-event-codes.h>
#else
enum {
    KEY_F1 = 59, KEY_F10 = 68, KEY_F11 = 87, KEY_F12 = 88, KEY_SYSRQ = 99,
    KEY_MUTE = 113, KEY_VOLUMEDOWN, KEY_VOLUMEUP,
    KEY_NEXTSONG = 163, KEY_PLAYPAUSE, KEY_PREVIOUSSONG, KEY_STOPCD,
    KEY_PRINT = 210, KEY_BRIGHTNESSDOWN = 224, KEY_BRIGHTNESSUP, KEY_MICMUTE = 248,
    KEY_VOICECOMMAND = 0x246, KEY_ASSISTANT, KEY_SELECTIVE_SCREENSHOT = 0x27a
};
#endif

#include "function_keys.h"

int main(void) {
    static const unsigned icons[][2] = {
        {224, 0x0f59}, {225, 0x0f5a}, {248, 0x0f5b},
        {99, 0x0f5c}, {210, 0x0f5c}, {0x27a, 0x0f5c},
        {0x246, 0x0f5d}, {0x247, 0x0f5d}, {0x24f, 0x0f5e}
    };
    static const unsigned media[][2] = {
        {165, 0x6b}, {164, 0x6c}, {163, 0x6d}, {113, 0x7f},
        {114, 0x81}, {115, 0x80}, {166, 0xb7}
    };
    for (unsigned i = 0; i < 12; ++i) {
        unsigned code = i < 10 ? 59 + i : 87 + i - 10;
        for (unsigned mods = 0; mods < 16; ++mods) {
            assert(tg_function_action(code, 1, 0, mods) == (mods << 8) + 0x3a + i);
            assert(!tg_function_action(code, 1, 1, mods));
            assert(!tg_function_action(code, 0, 0, mods));
            assert(!tg_function_action(code, 2, 0, mods));
        }
    }
    for (int consumer = 0; consumer <= 1; ++consumer) {
        for (unsigned i = 0; i < sizeof(icons)/sizeof(*icons); ++i) {
            unsigned code = icons[i][0], action = icons[i][1];
            assert(tg_function_action(code, 1, consumer, 2) == action);
            assert(tg_function_action(code, 2, consumer, 0) == (i < 2 ? action : 0));
            assert(!tg_function_action(code, 0, consumer, 0));
            assert(!tg_function_action(code, -1, consumer, 0));
        }
        /* Letter, modifier, Num Lock (just after F10), unknown, unrelated Fn. */
        const unsigned unrelated[] = {30, 42, 69, 240, 0x1d0};
        for (unsigned i = 0; i < sizeof(unrelated)/sizeof(*unrelated); ++i)
            assert(!tg_function_action(unrelated[i], 1, consumer, 0));
    }
    for (unsigned i = 0; i < sizeof(media)/sizeof(*media); ++i) {
        unsigned code = media[i][0], action = media[i][1];
        assert(tg_function_action(code, 1, 1, 0) == action);
        assert(tg_function_action(code, 2, 1, 0) == (code == 114 || code == 115 ? action : 0));
        assert(!tg_function_action(code, 1, 0, 0));
        assert(!tg_function_action(code, 0, 1, 0));
    }
    puts("PASS: F1–F12, modifiers, consumer icons, media, hold and release");
    return 0;
}
