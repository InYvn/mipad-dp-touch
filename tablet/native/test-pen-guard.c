/* Offline replay against the same v4 slotter used by the Android build. */
#include <assert.h>
#include <stdio.h>
#include "fullsplit-v4.c"
#include "pen-guard.h"

static InkGuard guard;
static RX rx;
static unsigned char in[REPORT_LEN], last[REPORT_LEN];
static int sent;

static ssize_t sink(int fd, const void *buf, size_t n) {
    assert(fd == 7 && n == REPORT_LEN);
    ++sent;
    memcpy(last, buf, n);
    return (ssize_t)n;
}

static void start(void) {
    ink_reset(&guard);
    rx_reset(&rx);
    memset(in, 0, sizeof(in));
    memset(last, 0, sizeof(last));
    in[0] = 1;
    sent = 0;
}

static void contact(int i, int flags, int id, int x) {
    unsigned char *p = in + 1 + i * 6;
    p[0] = (unsigned char)flags;
    p[1] = (unsigned char)id;
    p[2] = (unsigned char)x;
    p[3] = (unsigned char)(x >> 8);
    p[4] = 1;
    p[5] = 0;
}

static enum InkResult report(int64_t t, int count) {
    unsigned char snapshot[REPORT_LEN];
    in[61] = (unsigned char)count;
    memcpy(snapshot, in, sizeof(in));
    InkFrame frame = { .guard = guard, .slots = rx };
    ssize_t rc = ink_send(&frame, 1, 7, in, t, sink);
    assert(rc == REPORT_LEN);
    ink_settle(&guard, &rx, &frame, rc);
    assert(!memcmp(snapshot, in, sizeof(in)));
    return frame.action;
}

static ssize_t failure;
static ssize_t fail_write(int fd, const void *buf, size_t n) {
    assert(fd == 7 && n == REPORT_LEN && buf);
    errno = EAGAIN;
    return failure;
}

static void drop(int64_t t, int count) {
    in[61] = (unsigned char)count;
    InkFrame frame = { .guard = guard, .slots = rx };
    ssize_t rc = ink_send(&frame, 1, 7, in, t, fail_write);
    assert(rc == failure);
    ink_settle(&guard, &rx, &frame, rc);
}

static void interrupted_writes(void) {
    for (failure = -1; failure < REPORT_LEN; ++failure) {
        start();
        contact(0, 3, 17, 110);
        drop(10, 1);  /* a rejected down is not an ongoing gesture */
        ink_pen(&guard, 9, 11);
        assert(report(12, 1) == INK_SKIP && !sent);
        assert(report(13, 0) == INK_PASS);

        start();
        contact(0, 3, 18, 111);
        assert(report(20, 1) == INK_PASS);
        contact(0, 3, 18, 222);
        drop(21, 1);
        ink_pen(&guard, 8, 22);
        contact(0, 3, 30, 92);
        drop(23, 1);  /* release failed while a palm remained */
        assert(guard.had_contacts && !guard.visible[18] && !guard.visible[30]);
        assert(report(2000, 1) == INK_MASK && sent == 2);
        assert(last[61] == 0 && !last[1] && last[2] == 18 && last[3] == 111);
        assert(report(2001, 1) == INK_SKIP && sent == 2);
        assert(report(2002, 0) == INK_PASS && !guard.holding);
    }
    start();
    InkFrame frame = { .guard = guard, .slots = rx };
    ssize_t rc = ink_send(&frame, 1, 7, in, 100, sink);
    ink_pen(&guard, 8, 102);  /* concurrent pen hover during delivery */
    ink_settle(&guard, &rx, &frame, rc);
    contact(0, 3, 3, 123);
    assert(report(110, 1) == INK_SKIP);
}

static void palm_first(void) {
    start();
    ink_pen(&guard, 8, 100);
    contact(0, 3, 2, 1000);
    assert(report(110, 1) == INK_SKIP);
    ink_pen(&guard, 9, 125);
    assert(report(130, 1) == INK_SKIP);
    ink_pen(&guard, 0, 180);
    assert(report(5000, 1) == INK_SKIP && !sent);
    contact(0, 3, 38, 1500); /* ID churn is not an all-up */
    assert(report(5010, 1) == INK_SKIP && !sent);
    contact(0, 0, 38, 0);
    assert(report(5020, 1) == INK_PASS && last[61] == 0);
    contact(0, 3, 38, 670);
    assert(report(5030, 1) == INK_PASS && last[61] == 1);
}

static void pinch_then_palm(void) {
    start();
    contact(0, 3, 75, 100);
    contact(1, 3, 21, 200);
    assert(report(100, 2) == INK_PASS && last[61] == 2);
    ink_pen(&guard, 9, 110);
    contact(0, 3, 5, 9); /* reject the new palm even if it takes slot 0 */
    contact(1, 3, 21, 220);
    contact(2, 3, 75, 105);
    assert(report(120, 3) == INK_MASK && last[61] == 2);
    assert(last[2] == 75 && last[3] == 105 && last[8] == 21 && last[9] == 220);
    contact(1, 3, 21, 230);
    assert(report(130, 2) == INK_MASK && last[61] == 1);
    assert(!last[1] && last[2] == 75 && last[3] == 105);
    assert(last[7] == 3 && last[8] == 21 && last[9] == 230);
    assert(report(140, 1) == INK_MASK && !last[61]);
    assert(!last[7] && last[8] == 21 && last[9] == 230);
    assert(sent == 4 && report(160, 1) == INK_SKIP && sent == 4);
    assert(report(170, 0) == INK_PASS);
    assert(report(180, 1) == INK_SKIP);
    assert(report(200, 0) == INK_PASS);
    ink_pen(&guard, 0, 205);
    assert(report(400, 1) == INK_PASS && last[61] == 1);
}

static void expiry_and_reconnect(void) {
    start();
    contact(0, 3, 48, 100);
    ink_pen(&guard, 0, 10); /* no prior proximity */
    assert(report(11, 1) == INK_PASS);
    report(12, 0);
    ink_pen(&guard, 8, 20);
    ink_pen(&guard, 0, 40);
    ink_pen(&guard, 0, 145);
    assert(report(40 + INK_GRACE_MS - 1, 1) == INK_SKIP);
    report(40 + INK_GRACE_MS, 0);
    assert(report(40 + INK_GRACE_MS, 1) == INK_PASS);
    report(200, 0);
    ink_pen(&guard, 9, 300);
    assert(report(300 + INK_TIMEOUT_MS, 1) == INK_PASS); /* missed exit */
    report(3000, 0);
    ink_pen(&guard, 9, 3100);
    assert(report(3110, 1) == INK_SKIP);
    ink_reset(&guard);
    assert(report(3120, 1) == INK_PASS);
}

static void unrelated(void) {
    start();
    ink_pen(&guard, 8, 100);
    unsigned char buf[REPORT_LEN] = {0};
    InkGuard before = guard;
    in[61] = 1;
    contact(0, 3, 1, 50);
    for (int n = 0; n < REPORT_LEN; ++n) {
        assert(ink_touch(&guard, in, (size_t)n, 101, buf) == INK_PASS);
    }
    in[0] = 3;
    assert(ink_touch(&guard, in, sizeof(in), 102, buf) == INK_PASS);
    in[0] = 1; in[61] = MAXC + 1;
    assert(ink_touch(&guard, in, sizeof(in), 103, buf) == INK_PASS);
    assert(!memcmp(&before, &guard, sizeof(guard)));
    for (int i = 0; i < MAXC; ++i) contact(i, 3, 245 + i, i);
    assert(report(104, MAXC) == INK_SKIP && !sent);
    report(105, 0);
    assert(report(3000, MAXC) == INK_PASS && last[61] == MAXC);
}

int main(void) {
    interrupted_writes();
    palm_first();
    pinch_then_palm();
    expiry_and_reconnect();
    unrelated();
    puts("PASS: pen priority + v4, hover, multi-contact masking, release, timeout and reconnect");
    return 0;
}
