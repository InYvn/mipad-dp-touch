/* Optional split-only palm protection. No timer, extra threads or synthetic
 * touches. Called with split_lock held. The stock v4 slotter still emits all
 * releases, including the final one when only rejected contacts remain. */
#ifndef MIPAD_PEN_GUARD_H
#define MIPAD_PEN_GUARD_H

#include <stdint.h>
#include <string.h>

enum { INK_GRACE_MS = 150, INK_TIMEOUT_MS = 1500 };
typedef struct {
    int64_t until;
    unsigned char visible[256];  /* IDs delivered before proximity */
    int holding;
    int had_contacts;
} InkGuard;

static void ink_reset(InkGuard *g) { memset(g, 0, sizeof(*g)); }

/* Only successfully routed, correctly framed report 3 packets count.
 * Repeated out-of-range reports must not keep extending the grace period. */
static void ink_pen(InkGuard *g, unsigned char flags, int64_t now) {
    if (flags & 8) g->until = now + INK_TIMEOUT_MS;
    else if (g->until > now + INK_GRACE_MS) g->until = now + INK_GRACE_MS;
}

enum InkResult { INK_PASS, INK_MASK, INK_SKIP };

static enum InkResult ink_touch(InkGuard *g, const unsigned char *b, size_t n,
                                int64_t now, unsigned char masked[REPORT_LEN]) {
    if (!b || n != REPORT_LEN || b[0] != 1 || b[61] > MAXC) return INK_PASS;
    unsigned char visible[256] = {0};
    int before = g->had_contacts, allowed = 0, hidden = 0;
    for (int i = 0; i < b[61]; ++i) {
        int off = 1 + i * 6;
        if (!(b[off] & 3)) continue;
        unsigned char id = b[off + 1];
        if ((g->holding || now < g->until) && !g->visible[id]) {
            if (!hidden) memcpy(masked, b, REPORT_LEN);
            masked[off] &= (unsigned char)~3;
            hidden = 1;
        } else {
            visible[id] = 1;
            allowed = 1;
        }
    }
    /* IDs may be reassigned while a palm is still touching. Re-open admission
     * only on an all-up report. An already visible pinch may always finish. */
    g->holding = hidden || (g->holding && allowed);
    g->had_contacts = allowed;
    memcpy(g->visible, visible, sizeof(visible));
    if (!hidden) return INK_PASS;
    return (allowed || before) ? INK_MASK : INK_SKIP;
}
#endif
