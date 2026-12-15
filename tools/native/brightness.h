// DDC/CI Get VCP Feature, strictly limited to luminance (0x10).
// No Set VCP, arbitrary packet, bus, display address or VCP parameters.
#ifndef MIPAD_BRIGHTNESS_H
#define MIPAD_BRIGHTNESS_H
#include <stdint.h>
#include <stddef.h>

enum BrightnessStatus { BL_INVALID, BL_UNSUPPORTED, BL_VALID };

static inline uint8_t bl_xor(const uint8_t *p, size_t bytes, uint8_t seed) {
    for (size_t i = 0; i < bytes; ++i) seed ^= p[i];
    return seed;
}

// IOAVService takes 0x51 separately as the I²C register. Try the usual
// DDC/CI checksum first, then the Apple Silicon convention without 0x51
// used in MonitorControl/Support/Arm64DDC.swift if no reply was usable.
static inline void bl_query(uint8_t packet[4], int alternate) {
    packet[0] = 0x82;
    packet[1] = 0x01; // Get
    packet[2] = 0x10;
    packet[3] = bl_xor(packet, 3, alternate ? 0x6e : 0x6e ^ 0x51);
}

static inline enum BrightnessStatus bl_decode(const uint8_t *p, size_t n,
                                             uint16_t *current, uint16_t *maximum) {
    if (!p || n != 11 || p[0] != 0x6e || p[1] != 0x88 || p[2] != 0x02 ||
        p[4] != 0x10 || bl_xor(p, n, 0x50)) return BL_INVALID;
    if (p[3] == 1) return BL_UNSUPPORTED;
    if (p[3] || p[5]) return BL_INVALID;
    uint16_t max = (uint16_t)(p[6] << 8 | p[7]);
    uint16_t value = (uint16_t)(p[8] << 8 | p[9]);
    if (!max || value > max) return BL_INVALID;
    *current = value;
    *maximum = max;
    return BL_VALID;
}

#endif
