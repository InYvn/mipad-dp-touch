/* Host test for the pre-bind transaction and the byte-exact report router. */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "pen-split.c"

enum { PREPARE, DETACH, SHORTEN, ATTACH, LINK_PEN, BIND, UNLINK_PEN, RESTORE, DISCARD };
static int sequence[32], steps, failed_op = -1, failures_left, split_bound, state_touch, state_pen;
static int cleanup_fails;
static int event(int op) {
    sequence[steps++] = op;
    if (op == failed_op && failures_left-- > 0) { errno = EIO; return -1; }
    return 0;
}
static int prepare(void) { return event(PREPARE); }
static int detach(void) { assert(state_touch); if (event(DETACH)) return -1; state_touch = 0; return 0; }
static int touch_desc(int split) { assert(!state_touch); if (event(split ? SHORTEN : RESTORE)) return -1; split_bound = split; return 0; }
static int attach(void) { assert(!state_touch); if (event(ATTACH)) return -1; state_touch = 1; return 0; }
static int pen_link(void) { assert(state_touch && split_bound); if (event(LINK_PEN)) return -1; state_pen = 1; return 0; }
static int pen_unlink(void) { assert(state_pen); if (event(UNLINK_PEN) || cleanup_fails) { errno = EIO; return -1; } state_pen = 0; return 0; }
static void discard(void) { assert(!state_pen); event(DISCARD); }
static ssize_t bind_gadget(int fd, const void *buf, size_t n) {
    assert(fd == 42 && n == 3 && !memcmp(buf, "udc", 3));
    assert(state_touch && split_bound == state_pen);
    return event(BIND) ? -1 : (ssize_t)n;
}
static const struct split_ops ops = {prepare, detach, touch_desc, attach, pen_link, pen_unlink, discard, bind_gadget};
static void reset_mock(int fail, int times) {
    steps = split_bound = state_pen = cleanup_fails = 0;
    state_touch = 1; failed_op = fail; failures_left = times;
}
static ssize_t tx(int *split) { return split_bind(&ops, 42, "udc", 3, split); }

int main(void) {
    int active;
    reset_mock(-1, 0);
    assert(tx(&active) == 3 && active && state_pen && state_touch);
    const int happy[] = {PREPARE, DETACH, SHORTEN, ATTACH, LINK_PEN, BIND};
    assert(steps == sizeof(happy) / sizeof(*happy) && !memcmp(sequence, happy, sizeof(happy)));
    for (int op = PREPARE; op <= BIND; ++op) {
        reset_mock(op, 1);
        assert(tx(&active) == 3 && !active && !state_pen && state_touch && !split_bound);
        assert(sequence[steps-1] == BIND);
    }
    reset_mock(BIND, 2);
    assert(tx(&active) == -1 && errno == EIO && !active && state_touch && !state_pen && !split_bound);
    reset_mock(BIND, 1);
    cleanup_fails = 1;
    assert(tx(&active) == -1 && errno == EIO && !active && sequence[steps-1] == UNLINK_PEN);
    unsigned char pen[] = {3, 9, 1, 2, 3, 4, 0xff, 0x1f, 0xf0, 22};
    unsigned char touch[62] = {1}, feature[2] = {2, 5};
    assert(split_is_pen(pen, sizeof(pen)));
    assert(!split_is_pen(pen, sizeof(pen) - 1));
    assert(!split_is_pen(touch, sizeof(touch)));
    assert(!split_is_pen(feature, sizeof(feature)));
    assert(!split_is_pen(NULL, 0));
    puts("pen-split: 11 cases passed (transaction, fallback, pen routing)");
}
