// Offline only. No CoreGraphics, IOKit or real display.
#include "brightness.h"
#include <assert.h>
#include <string.h>

static void check(uint8_t reply[11], enum BrightnessStatus expected) {
    uint16_t current = 234, maximum = 123;
    reply[10] = bl_xor(reply, 10, 0x50);
    assert(bl_decode(reply, 11, &current, &maximum) == expected);
    if (expected != BL_VALID) assert(current == 234 && maximum == 123);
}

int main(void) {
    uint8_t p[] = {0x6e,0x88,2,0,0x10,0,0,100,0,67,0x83};
    uint8_t q[4] = {0};
    uint16_t current, maximum;
    bl_query(q, 0);
    assert(!memcmp(q, (uint8_t[]){0x82,1,0x10,0xac}, 4));
    bl_query(q, 1);
    assert(!memcmp(q, (uint8_t[]){0x82,1,0x10,0xfd}, 4));
    for (size_t i = 0; i < sizeof(p); ++i) {
        assert(bl_decode(p, i, &current, &maximum) == BL_INVALID);
        for (int j = 0; j < 8; ++j) {
            p[i] ^= (1 << j);
            assert(bl_decode(p, sizeof(p), &current, &maximum) == BL_INVALID);
            p[i] ^= (1 << j);
        }
    }
    assert(bl_decode(p, 12, &current, &maximum) == BL_INVALID);
    for (unsigned i = 0; i < 6; ++i) {
        uint8_t save = p[i];
        p[i] += 1;
        check(p, i == 3 ? BL_UNSUPPORTED : BL_INVALID);
        p[i] = save;
    }
    p[3] = 2;
    check(p, BL_INVALID);
    p[3] = 0;
    p[9] = 101;
    check(p, BL_INVALID);
    p[9] = p[7] = 0;
    check(p, BL_INVALID);
    p[6] = p[7] = 255;
    for (unsigned i = 0; i <= 65535; ++i) {
        p[8] = i >> 8;
        p[9] = i & 255;
        check(p, BL_VALID);
        assert(bl_decode(p, 11, &current, &maximum) == BL_VALID);
        assert(current == i && maximum == 65535);
    }
    return 0;
}
