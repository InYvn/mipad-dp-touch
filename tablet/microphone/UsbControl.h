/* Private USB HID reports. No host identity, pairing, files or shell commands.
 * The speaker/mic audio data never appears in these fixed-size reports. */
#ifndef MIPAD_USB_CONTROL_H
#define MIPAD_USB_CONTROL_H
#include <stdint.h>
#include <string.h>

#define MP_HID_NAME "hid.mipad_mic"
#define MP_HID_PAGE 0xff54
#define MP_HID_USAGE 0x27
#define MP_HID_BYTES 16
#define MP_HID_LENGTH "16"

/* Vendor-defined, not a keyboard, digitizer, consumer device or mouse.
 * No report IDs. One fixed 16-byte input and one fixed 16-byte output. */
static const uint8_t MPDescriptor[] = {
    0x06, MP_HID_PAGE & 255, MP_HID_PAGE >> 8,
    0x09, MP_HID_USAGE, 0xa1, 0x01,
    0x15, 0x00, 0x26, 0xff, 0x00, 0x75, 0x08, 0x95, MP_HID_BYTES,
    0x09, 0x28, 0x81, 0x02,
    0x09, 0x29, 0x91, 0x02, 0xc0
};

enum MPMicOp { MPProbe = 1, MPStart, MPPulse, MPEnd, MPStatus };
/* Wire values are part of the protocol. Only append new status codes. */
#define MP_STATES(X) \
    X(READY) X(START) X(WAIT) X(LIVE) X(CLOSING) X(STOP) X(IDLE) \
    X(MUTED) X(SILENT) X(TIMEOUT) X(BUSY) X(PROFILE) X(MODULE) \
    X(NO_ENDPOINT) X(NO_CARD) X(CARD) X(CONTROL) X(FORMAT) X(PRIVACY) \
    X(ROUTE) X(INPUT) X(CHECK_OUTPUT) X(ERROR) X(LOST)
#define MP_STATE(name) MP_##name,
enum MPMicState { MP_UNKNOWN, MP_STATES(MP_STATE) MP_LIMIT };
#undef MP_STATE

static inline const char *mp_name(int state) {
#define MP_NAME(name) #name,
    static const char *const names[] = {"", MP_STATES(MP_NAME)};
#undef MP_NAME
    return (state > MP_UNKNOWN && state < MP_LIMIT) ? names[state] : "";
}

typedef struct {
    uint8_t magic[4], version, operation, state, reserved;
    uint32_t request, sequence; /* Both supported CPUs are little-endian. */
} MPReport;
_Static_assert(sizeof(MPReport) == MP_HID_BYTES, "USB control report length");

static inline MPReport mp_request(uint8_t op, uint32_t id, uint32_t seq) {
    return (MPReport){{'M','P','D','M'}, 1, op, 0, 0, id, seq};
}

static inline int mp_valid(MPReport r) {
    return !memcmp(r.magic, "MPDM", 4) && r.version == 1 &&
           r.operation >= MPProbe && r.operation <= MPStatus &&
           !r.state && !r.reserved && r.request && r.sequence;
}

static inline int mp_reply(MPReport r, MPReport response) {
    int status = response.state;
    response.state = 0;
    return mp_valid(r) && status > MP_UNKNOWN && status < MP_LIMIT &&
           !memcmp(&r, &response, sizeof r) ? status : MP_UNKNOWN;
}

static inline int mp_active(int state) {
    return state == MP_START || state == MP_WAIT || state == MP_LIVE || state == MP_CLOSING;
}
#endif
