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
    KEY_F20 = 190, KEY_F23 = 193, KEY_F24 = 194,
    KEY_PRINT = 210, KEY_BRIGHTNESSDOWN = 224, KEY_BRIGHTNESSUP, KEY_MICMUTE = 248,
    KEY_VOICECOMMAND = 0x246, KEY_ASSISTANT, KEY_SELECTIVE_SCREENSHOT = 0x27a
};
#endif

#include "function_keys.h"

static void test_pogo_function_row(void) {
    /* Captured on the Pad 9 Pro Max, IIC 0024. Fn+F1/F2 bracket the
     * six bare presses, proving that Fn and non-Fn use different codes. */
    static const unsigned sequence[][3] = {
        {0, 59, 0x003a}, {0, 60, 0x003b},
        {1, 224, 0x0f59}, {1, 225, 0x0f5a}, {0, 190, 0x0f5b},
        {0, 99, 0x0f5c}, {0, 194, 0x0f5d}, {0, 193, 0x0f5e},
        {0, 59, 0x003a}, {0, 60, 0x003b},
    };
    assert(tg_is_pogo_keyboard("Xiaomi Keyboard", 6, 0x15d9, 0xa3));
    assert(!tg_is_pogo_keyboard("Xiaomi Consumer", 6, 0x15d9, 0xa3));
    assert(!tg_is_pogo_keyboard("Xiaomi Keyboard", 5, 0x15d9, 0xa3));
    assert(!tg_is_pogo_keyboard("Xiaomi Keyboard", 6, 0x2717, 0xa3));
    assert(!tg_is_pogo_keyboard("Xiaomi Keyboard", 6, 0x15d9, 0xa4));
    for (unsigned i = 0; i < sizeof(sequence)/sizeof(*sequence); ++i) {
        unsigned consumer = sequence[i][0], code = sequence[i][1];
        uint16_t act = consumer ? 0 : tg_pogo_icon(code, 1);
        if (!act) act = tg_function_action(code, 1, consumer, 0);
        assert(act == sequence[i][2]);
    }
    for (unsigned code = 0; code < 768; ++code) {
        if (code != 190 && code != 99 && code != 194 && code != 193)
            assert(!tg_pogo_icon(code, 1));
        assert(!tg_pogo_icon(code, 0));
        assert(!tg_pogo_icon(code, 2));
        assert(!tg_pogo_icon(code, -1));
    }
    for (unsigned code = 183; code <= 194; ++code) {
        assert(!tg_function_action(code, 1, 0, 0));
        assert(!tg_function_action(code, 1, 1, 0));
    }
}

static void test_two_readers(void) {
    struct tg_icon_press a = {0}, b = {0};
    assert(tg_claim_icon(&a, 1, 1100, 10));
    assert(!tg_claim_icon(&a, 2, 1100, 220));  /* delayed copy */
    assert(tg_claim_icon(&a, 2, 2200, 260));
    assert(!tg_claim_icon(&a, 1, 2222222, 271)); /* different clock */
    assert(tg_claim_icon(&b, 1, 2222222, 271)); /* different key */
    assert(tg_claim_icon(&a, 2, 2300, 286));
    assert(tg_claim_icon(&a, 1, 2900, 400));
}

int main(void) {
    test_pogo_function_row();
    test_two_readers();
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
    puts("PASS: Pad 9 Pro Max bare F1–F6, dual readers, Fn+F1–F12, modifiers, media, hold and release");
    return 0;
}
