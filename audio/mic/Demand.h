#pragma once
#include <stdbool.h>
#include <stdint.h>

// An active USB interface is insufficient. Only a fresh, stable request from
// an actual input client may start a session, and only after observing idle.
typedef enum { UnknownInput, InputIdle, InputRead, InputMuted } ReadState;
typedef struct {
    uint32_t device;
    ReadState state;
} MicInput;
typedef struct {
    uint32_t device;
    bool idle;
    unsigned reads;
} Demand;

static inline bool requestMic(Demand *d, MicInput input, bool allow) {
    if (!allow || !input.device || input.state == UnknownInput) {
        *d = (Demand){0};
        return false;
    }
    if (d->device != input.device) *d = (Demand){.device = input.device};
    if (input.state != InputRead) {
        d->idle = input.state == InputIdle;
        d->reads = 0;
        return false;
    }
    if (!d->idle || ++d->reads < 2) return false;
    d->idle = false;
    d->reads = 0;
    return true;
}
