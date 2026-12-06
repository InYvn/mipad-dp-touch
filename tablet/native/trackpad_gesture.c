/* Trackpad gestures inside the vendor DP HAL.
 *
 * The HAL grabs the pogo trackpad (Xiaomi Touch, /dev/input/event*) and
 * forwards only mouse/keyboard HID to the Mac, so neither Android userspace
 * nor the Mac app can see finger counts. This observer runs inside the HAL:
 * it reads the same input_event stream (read() is interposed), recognises
 * trackpad gestures, and emits HID keyboard/mouse reports through the
 * keyboard gadget fd the HAL already uses.
 *
 * Gesture -> action mapping comes from the system property
 * persist.mipad_dptouch.gestures: 13 slots x 4 hex chars (MMUU = modifier
 * mask, HID usage). FF01 = right click, 0000 = disabled. Missing or invalid
 * values fall back to the defaults below, so the module works out of the box.
 *
 * Everything here is passive: buffers are never modified, and failures are
 * swallowed (a gesture must never disturb normal touch forwarding).
 */
#ifndef MIPAD_TRACKPAD_GESTURE_C
#define MIPAD_TRACKPAD_GESTURE_C

#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <linux/input.h>
#include <fcntl.h>
#include <android/log.h>
#include <sys/system_properties.h>
#include <sys/ioctl.h>
#include <pthread.h>
#include <errno.h>

#define TG_MAX_FD 8
#define TG_MAX_SLOT 16
#define TG_SLOTS 13
#define TG_CFG_PROP "persist.mipad_dptouch.gestures"

/* Slot order: 3up 3down 3left 3right 2tap 2swipeL 2swipeR pinchIn pinchOut
 * 3tap 4spread 4pinch 5pinch. Defaults mirror the macOS gestures we can
 * express as shortcuts. */
static const uint16_t tg_defaults[TG_SLOTS] = {
    0x0152, /* Ctrl+Up        Mission Control */
    0x0151, /* Ctrl+Down      App Exposé */
    0x0150, /* Ctrl+Left      space left */
    0x014F, /* Ctrl+Right     space right */
    0xFF01, /* right click */
    0x0830, /* two-finger swipe left  -> page forward */
    0x082F, /* two-finger swipe right -> page back */
    0x082D, /* pinch in               -> zoom out */
    0x082E, /* pinch out              -> zoom in */
    0x0907, /* three-finger tap       -> look up */
    0x0000, /* four-finger spread     (hardware reports max 3 contacts) */
    0x0000, /* four-finger pinch      (hardware reports max 3 contacts) */
    0x0000, /* five-finger pinch      (hardware reports max 3 contacts) */
};

static uint16_t tg_cfg[TG_SLOTS];
static int tg_cfg_valid;
static int64_t tg_cfg_log_ms;
static int64_t tg_n_log_ms;

static int tg_evfd[TG_MAX_FD];
static int tg_kbd_fd = -1;
static int tg_kbd_evfd = -1;
static pthread_mutex_t tg_kbd_mtx = PTHREAD_MUTEX_INITIALIZER;
static int tg_slot = 0;
static int tg_tid[TG_MAX_SLOT];
static int tg_x[TG_MAX_SLOT];
static int tg_y[TG_MAX_SLOT];
static int64_t tg_t0[TG_MAX_SLOT];

/* Gesture candidate (one at a time, for the finger count that started it). */
static int tg_cand_n;
static int tg_cand_fired;
static int64_t tg_cand_t0;
static long tg_cand_cx, tg_cand_cy, tg_cand_spread;

static int64_t tg_last_fire_ms;
static int tg_drag_on, tg_drag_armed;
static long tg_drag_x, tg_drag_y;

static int64_t tg_now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int tg_hex(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* Config can ride in a trailer appended to our own DSO file. The module
 * rewrites only the bytes beyond the ELF (mapped pages stay untouched), so
 * changes apply on the next gesture without a HAL restart. */
static int tg_read_trailer(char *out, int cap) {
    const char *path = "/odm/lib64/libanc_supermoon.so";
    int fd = (int)syscall(SYS_openat, AT_FDCWD, path, O_RDONLY | O_CLOEXEC, 0);
    if (fd < 0) {
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "trailer open errno=%d", errno);
        return -errno;
    }
    off_t sz = lseek(fd, 0, SEEK_END);
    if (sz < 64) { syscall(SYS_close, fd); return -1; }
    int n = sz > 512 ? 512 : (int)sz;
    if (lseek(fd, sz - n, SEEK_SET) < 0) { syscall(SYS_close, fd); return -1; }
    char buf[513];
    ssize_t r = syscall(SYS_read, fd, buf, (size_t)n);
    int e = errno;
    syscall(SYS_close, fd);
    if (r <= 0) { errno = e; return -1; }
    buf[r] = 0;
    char *p = memmem(buf, (size_t)r, "MIPADCFG:", 9);
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "trailer sz=%lld r=%zd magic=%d",
                        (long long)sz, r, p ? 1 : 0);
    if (!p) return -1;
    p += 9;
    int i = 0;
    while (i < cap - 1 && p[i] && p[i] != '\n' && i < TG_SLOTS * 4) { out[i] = p[i]; i++; }
    out[i] = 0;
    return i;
}

static int tg_read_file(const char *path, char *buf, int cap) {
    int fd = (int)syscall(SYS_openat, AT_FDCWD, path, O_RDONLY | O_CLOEXEC, 0);
    if (fd < 0) return -errno;
    ssize_t r = syscall(SYS_read, fd, buf, (size_t)(cap - 1));
    int e = errno;
    syscall(SYS_close, fd);
    if (r < 0) { errno = e; return -e; }
    buf[r] = 0;
    return (int)r;
}

/* Re-read on every gesture so edits apply immediately, no HAL restart.
 * Sources in order: system property, vendor data file, module file.
 * Invalid or missing values keep the defaults. */
static void tg_load_cfg(void) {
    if (!tg_cfg_valid) memcpy(tg_cfg, tg_defaults, sizeof(tg_cfg));
    char buf[256];
    memset(buf, 0, sizeof(buf));
    int n = __system_property_get(TG_CFG_PROP, buf);
    int src = 0;
    if (n < TG_SLOTS * 4) {
        n = tg_read_trailer(buf, sizeof(buf));
        src = 1;
    }
    if (n < TG_SLOTS * 4) {
        n = tg_read_file("/dev/mipad_gestures", buf, sizeof(buf));
        src = 5;
    }
    if (n < TG_SLOTS * 4) {
        n = tg_read_file("/config/usb_gadget/g1/strings/0x407/serialnumber", buf, sizeof(buf));
        src = 2;
    }
    if (n < TG_SLOTS * 4) {
        n = tg_read_file("/data/vendor/mipad_dptouch/gestures.conf", buf, sizeof(buf));
        src = 3;
    }
    if (n < TG_SLOTS * 4) {
        n = tg_read_file("/data/adb/modules/mipad_dptouch_fullsplit_local/gestures.conf", buf, sizeof(buf));
        src = 4;
    }
    int64_t now = tg_now_ms();
    if (now - tg_cfg_log_ms > 1500) {
        tg_cfg_log_ms = now;
        char probe[PROP_VALUE_MAX];
        memset(probe, 0, sizeof(probe));
        int pn = __system_property_get("ro.build.version.sdk", probe);
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                            "cfg src=%d n=%d probe=%d val=%.52s", src, n, pn, buf);
    }
    if (n < TG_SLOTS * 4) return;
    uint16_t tmp[TG_SLOTS];
    for (int i = 0; i < TG_SLOTS; i++) {
        int a = tg_hex(buf[i * 4]), b = tg_hex(buf[i * 4 + 1]);
        int c = tg_hex(buf[i * 4 + 2]), d = tg_hex(buf[i * 4 + 3]);
        if (a < 0 || b < 0 || c < 0 || d < 0) return;
        tmp[i] = (uint16_t)((a << 12) | (b << 8) | (c << 4) | d);
    }
    memcpy(tg_cfg, tmp, sizeof(tg_cfg));
    tg_cfg_valid = 1;
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "config loaded: %.52s", buf);
}

static int tg_is_evdev(int fd) {
    for (int i = 0; i < TG_MAX_FD; i++)
        if (tg_evfd[i] == fd) return 1;
    return 0;
}

static void tg_on_open(const char *path, int fd) {
    if (!path || fd < 0 || strncmp(path, "/dev/input/event", 16) != 0) return;
    {
        char name[64];
        memset(name, 0, sizeof(name));
        if (syscall(SYS_ioctl, fd, EVIOCGNAME(sizeof(name) - 1), name) < 0) return;
        if (strstr(name, "Xiaomi Keyboard")) {
            tg_kbd_evfd = fd;
            __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard-evdev fd=%d", fd);
            return;
        }
        /* Trackpad only: "Xiaomi Touch"; the screen is "Xiaomi_Touch_Input_0". */
        if (!strstr(name, "Xiaomi Touch")) return;
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "trackpad fd=%d name=%s", fd, name);
    }
    for (int i = 0; i < TG_MAX_FD; i++) {
        if (tg_evfd[i] == fd) return;
        if (tg_evfd[i] < 0) { tg_evfd[i] = fd; return; }
    }
}

static void tg_on_close(int fd) {
    if (fd == tg_kbd_fd) tg_kbd_fd = -1;
    if (fd == tg_kbd_evfd) tg_kbd_evfd = -1;
    for (int i = 0; i < TG_MAX_FD; i++)
        if (tg_evfd[i] == fd) tg_evfd[i] = -1;
}

/* The HAL writes the HID keyboard report (report ID 1, 9 bytes) to its
 * keyboard+mouse gadget fd; remember it so we can emit our own reports. */
static void tg_on_write(int fd, const void *buf, size_t n) {
    if (n == 9 && buf && ((const unsigned char *)buf)[0] == 1 && tg_kbd_fd != fd) {
        tg_kbd_fd = fd;
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard fd=%d", fd);
    }
}

static void tg_ensure_kbd(void) {
    if (tg_kbd_fd >= 0) return;
    int fd = (int)syscall(SYS_openat, AT_FDCWD, "/dev/hidg0", O_WRONLY | O_CLOEXEC, 0);
    if (fd < 0) fd = (int)syscall(SYS_openat, AT_FDCWD, "/dev/hidg1", O_WRONLY | O_CLOEXEC, 0);
    if (fd < 0) return;
    tg_kbd_fd = fd;
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard fd=%d (opened)", fd);
}

static void tg_right_click(void) {
    tg_ensure_kbd();
    if (tg_kbd_fd < 0) return;
    unsigned char down[7] = {2, 0x02, 0, 0, 0, 0, 0};
    unsigned char up[7] = {2, 0x00, 0, 0, 0, 0, 0};
    syscall(SYS_write, tg_kbd_fd, down, sizeof(down));
    usleep(30000);
    syscall(SYS_write, tg_kbd_fd, up, sizeof(up));
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "right-click fd=%d", tg_kbd_fd);
}

static void tg_mouse(int buttons, int dx, int dy) {
    tg_ensure_kbd();
    if (tg_kbd_fd < 0) return;
    unsigned char r[7] = {2, (unsigned char)buttons,
                          (unsigned char)(dx & 0xFF), (unsigned char)((dx >> 8) & 0xFF),
                          (unsigned char)(dy & 0xFF), (unsigned char)((dy >> 8) & 0xFF), 0};
    syscall(SYS_write, tg_kbd_fd, r, sizeof(r));
}

static void tg_emit_action(uint16_t act) {
    if (!act) return;
    if (act == 0xFF01) { tg_right_click(); return; }
    tg_ensure_kbd();
    if (tg_kbd_fd < 0) return;
    unsigned char down[9] = {1, (unsigned char)(act >> 8), 0x00, 0, 0, 0, 0, 0, 0};
    unsigned char up[9] = {1, 0x00, 0x00, 0, 0, 0, 0, 0, 0};
    down[3] = (unsigned char)(act & 0xFF);
    pthread_mutex_lock(&tg_kbd_mtx);
    syscall(SYS_write, tg_kbd_fd, down, sizeof(down));
    usleep(12000);
    syscall(SYS_write, tg_kbd_fd, up, sizeof(up));
    pthread_mutex_unlock(&tg_kbd_mtx);
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "action=0x%04x fd=%d", act, tg_kbd_fd);
}

static void tg_fire(int slot, long dx, long dy, long ds) {
    tg_load_cfg();
    int64_t now = tg_now_ms();
    if (now - tg_last_fire_ms < 350) return;
    tg_last_fire_ms = now;
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                        "gesture=%d dx=%ld dy=%ld ds=%ld act=0x%04x",
                        slot, dx, dy, ds, tg_cfg[slot]);
    tg_emit_action(tg_cfg[slot]);
}

static void tg_count(int *n, long *cx, long *cy) {
    int c = 0;
    long sx = 0, sy = 0;
    for (int i = 0; i < TG_MAX_SLOT; i++) {
        if (tg_tid[i] >= 0) { c++; sx += tg_x[i]; sy += tg_y[i]; }
    }
    *n = c;
    *cx = c ? sx / c : 0;
    *cy = c ? sy / c : 0;
}

/* Rough spread: mean Manhattan distance from the centroid. */
static long tg_spread(int n, long cx, long cy) {
    if (n < 2) return 0;
    long s = 0;
    for (int i = 0; i < TG_MAX_SLOT; i++) {
        if (tg_tid[i] < 0) continue;
        long dx = tg_x[i] - cx, dy = tg_y[i] - cy;
        s += labs(dx) + labs(dy);
    }
    return s / n;
}

static int tg_fresh(int n, int64_t now) {
    for (int i = 0; i < TG_MAX_SLOT; i++) {
        if (tg_tid[i] >= 0 && now - tg_t0[i] > 160) return 0;
    }
    (void)n;
    return 1;
}

static void tg_finish(int n, int64_t now, long cx, long cy, long sp) {
    if (tg_drag_on) {
        tg_mouse(0x00, 0, 0);
        tg_drag_on = 0;
        tg_drag_armed = 0;
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "drag end");
    }
    if (!tg_cand_n || tg_cand_fired) { tg_cand_n = 0; return; }
    long dx = cx - tg_cand_cx, dy = cy - tg_cand_cy;
    long adx = labs(dx), ady = labs(dy);
    long ds = sp - tg_cand_spread;
    long dur = now - tg_cand_t0;
    if (tg_cand_n == 2 && dur <= 320 && adx < 45 && ady < 45 && labs(ds) < 35) {
        tg_fire(4, dx, dy, ds);           /* two-finger tap */
    } else if (tg_cand_n == 3 && dur <= 320 && adx < 45 && ady < 45) {
        tg_fire(9, dx, dy, ds);           /* three-finger tap */
    }
    tg_cand_n = 0;
}

static void tg_eval(int64_t now) {
    int n; long cx, cy;
    tg_count(&n, &cx, &cy);
    if (n >= 4 && now - tg_n_log_ms > 1000) {
        tg_n_log_ms = now;
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "contacts=%d", n);
    }
    long sp = tg_spread(n, cx, cy);

    /* Start a candidate when a fresh multi-finger touch lands. */
    if (!tg_cand_n && n >= 2 && tg_fresh(n, now)) {
        tg_cand_n = n;
        tg_cand_fired = 0;
        tg_cand_t0 = now;
        tg_cand_cx = cx;
        tg_cand_cy = cy;
        tg_cand_spread = sp;
    }

    if (tg_cand_n && n < tg_cand_n) {
        tg_finish(n, now, cx, cy, sp);
        return;
    }
    if (tg_cand_n && n > tg_cand_n) {
        tg_cand_n = 0;                    /* fingers added mid-gesture */
        return;
    }
    if (!tg_cand_n) return;

    long dx = cx - tg_cand_cx, dy = cy - tg_cand_cy;
    long adx = labs(dx), ady = labs(dy);
    long ds = sp - tg_cand_spread;
    long dur = now - tg_cand_t0;
    if (tg_cand_fired) return;

    if (tg_cand_n == 2) {
        /* Pinch: spread change dominates and the centroid stays put. */
        if (dur < 700 && labs(ds) > 100 && labs(ds) > adx && adx < 90 && ady < 90) {
            tg_cand_fired = 1;
            tg_fire(ds < 0 ? 7 : 8, dx, dy, ds);      /* pinch in / out */
            return;
        }
        /* Right-edge swipe: start near the right edge, move left. Emits F13,
         * which the Mac app turns into Fn+N (Notification Center). */
        if (dur < 700 && dx < 0 && adx > 130 && adx > ady * 2 &&
            labs(ds) < 70 && tg_cand_cx > 3100) {
            tg_cand_fired = 1;
            __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                                "edge swipe -> F13 dx=%ld start_x=%ld", dx, tg_cand_cx);
            tg_emit_action(0x0068);
            return;
        }
        /* Horizontal two-finger swipe: clearly sideways, not a scroll. */
        if (dur < 700 && adx > 130 && adx > ady * 2 && labs(ds) < 70) {
            tg_cand_fired = 1;
            tg_fire(dx < 0 ? 5 : 6, dx, dy, ds);      /* left / right */
            return;
        }
    } else if (tg_cand_n == 3) {
        if (tg_drag_on) {
            long ddx = cx - tg_drag_x, ddy = cy - tg_drag_y;
            if (ddx || ddy) {
                tg_mouse(0x01, (int)ddx, (int)ddy);
                tg_drag_x = cx;
                tg_drag_y = cy;
            }
            return;
        }
        if (dur > 450 && adx < 30 && ady < 30) {
            tg_drag_armed = 1;
            tg_drag_on = 1;
            tg_drag_x = cx;
            tg_drag_y = cy;
            tg_mouse(0x01, 0, 0);
            __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "drag start");
            return;
        }
        if (dur < 1200 && (adx > 150 || ady > 150)) {
            tg_cand_fired = 1;
            if (adx > ady) tg_fire(dx < 0 ? 2 : 3, dx, dy, ds);
            else           tg_fire(dy < 0 ? 0 : 1, dx, dy, ds);
            return;
        }
    } else if (tg_cand_n == 4) {
        if (dur < 800 && labs(ds) > 120) {
            tg_cand_fired = 1;
            tg_fire(ds > 0 ? 10 : 11, dx, dy, ds);    /* spread / pinch */
            return;
        }
    } else if (tg_cand_n == 5) {
        if (dur < 800 && labs(ds) > 80) {
            tg_cand_fired = 1;
            tg_fire(12, dx, dy, ds);                  /* five-finger pinch */
            return;
        }
    }
}

static void tg_scan(int fd, const void *buf, ssize_t len) {
    if (!buf || len < (ssize_t)sizeof(struct input_event)) return;
    if (len % (ssize_t)sizeof(struct input_event) != 0) return;
    const struct input_event *ev = (const struct input_event *)buf;
    size_t cnt = (size_t)len / sizeof(struct input_event);
    if (tg_kbd_evfd < 0 && fd >= 0) {
        char nm[64];
        memset(nm, 0, sizeof(nm));
        if (syscall(SYS_ioctl, fd, EVIOCGNAME(sizeof(nm) - 1), nm) >= 0 &&
            strstr(nm, "Xiaomi Keyboard")) {
            tg_kbd_evfd = fd;
            __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                                "keyboard-evdev fd=%d (detected)", fd);
        }
    }
    if (fd == tg_kbd_evfd) {
        for (size_t i = 0; i < cnt; i++)
            if (ev[i].type == EV_KEY)
                __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                                    "key10 code=%u value=%d", ev[i].code, ev[i].value);
        return;
    }
    if (!tg_is_evdev(fd)) return;
    for (size_t i = 0; i < cnt; i++) {
        if (ev[i].type == EV_ABS) {
            if (ev[i].code == ABS_MT_SLOT) {
                if (ev[i].value >= 0 && ev[i].value < TG_MAX_SLOT) tg_slot = ev[i].value;
            } else if (ev[i].code == ABS_MT_TRACKING_ID) {
                int s = tg_slot;
                if (s >= 0 && s < TG_MAX_SLOT) {
                    int id = ev[i].value;
                    if (id >= 0 && tg_tid[s] < 0) tg_t0[s] = tg_now_ms();
                    tg_tid[s] = id;
                }
            } else if (ev[i].code == ABS_MT_POSITION_X) {
                int s = tg_slot;
                if (s >= 0 && s < TG_MAX_SLOT) tg_x[s] = ev[i].value;
            } else if (ev[i].code == ABS_MT_POSITION_Y) {
                int s = tg_slot;
                if (s >= 0 && s < TG_MAX_SLOT) tg_y[s] = ev[i].value;
            }
        } else if (ev[i].type == EV_SYN && ev[i].code == SYN_REPORT) {
            tg_eval(tg_now_ms());
        }
    }
}

/* The keyboard's F11/F12 keys are wired as Consumer volume up/down, which
 * Android consumes and the HAL never forwards. Grab the consumer node and
 * turn those two keys into real HID F11/F12 for the Mac; other common media
 * keys are forwarded as keyboard-page usages so grabbing does not lose them. */
static int tg_find_event_by_name(const char *want) {
    for (int i = 0; i < 32; i++) {
        char path[40];
        snprintf(path, sizeof(path), "/dev/input/event%d", i);
        int fd = (int)syscall(SYS_openat, AT_FDCWD, path, O_RDONLY | O_NONBLOCK | O_CLOEXEC, 0);
        if (fd < 0) continue;
        char name[64] = {0};
        if (ioctl(fd, EVIOCGNAME(sizeof(name)), name) >= 0 && strcmp(name, want) == 0)
            return fd;
        syscall(SYS_close, fd);
    }
    return -1;
}

/* Passive keyboard reader: the HAL does not read this node, so open it
 * ourselves (no grab) to see what Fn+Fx actually emits. */
static void *tg_keyboard_thread(void *arg) {
    (void)arg;
    int fd = tg_find_event_by_name("Xiaomi Keyboard");
    if (fd < 0) {
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard not found");
        return NULL;
    }
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard reader fd=%d", fd);
    int mod_counts[4] = {0, 0, 0, 0};      /* ctrl, shift, alt, gui */
    struct input_event ev;
    for (;;) {
        ssize_t r = syscall(SYS_read, fd, &ev, sizeof(ev));
        if (r == (ssize_t)sizeof(ev)) {
            if (ev.type != EV_KEY) continue;
            int bit = -1;
            switch (ev.code) {
                case KEY_LEFTCTRL: case KEY_RIGHTCTRL: bit = 0; break;
                case KEY_LEFTSHIFT: case KEY_RIGHTSHIFT: bit = 1; break;
                case KEY_LEFTALT: case KEY_RIGHTALT: bit = 2; break;
                case KEY_LEFTMETA: case KEY_RIGHTMETA: bit = 3; break;
            }
            if (bit >= 0) {
                if (ev.value == 1) mod_counts[bit]++;
                else if (ev.value == 0 && mod_counts[bit] > 0) mod_counts[bit]--;
                continue;
            }
            if (ev.value != 1) continue;   /* press only; report sends its own up */
            int usage = -1;
            if (ev.code >= KEY_F1 && ev.code <= KEY_F10)
                usage = 0x3A + (ev.code - KEY_F1);
            else if (ev.code == KEY_F11) usage = 0x44;
            else if (ev.code == KEY_F12) usage = 0x45;
            if (usage >= 0) {
                uint16_t mods = 0;
                if (mod_counts[0]) mods |= 0x01;
                if (mod_counts[1]) mods |= 0x02;
                if (mod_counts[2]) mods |= 0x04;
                if (mod_counts[3]) mods |= 0x08;
                __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                                    "fn-key code=%u -> 0x%04x", ev.code,
                                    (unsigned)((mods << 8) | usage));
                tg_emit_action((uint16_t)((mods << 8) | usage));
            }
        } else if (r < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
            usleep(20000);
        } else {
            usleep(10000);
        }
    }
    return NULL;
}

static void *tg_consumer_thread(void *arg) {
    (void)arg;
    int fd = tg_find_event_by_name("Xiaomi Consumer");
    if (fd < 0) {
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "consumer not found");
        return NULL;
    }
    if (ioctl(fd, EVIOCGRAB, 1) < 0) {
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                            "consumer grab failed errno=%d", errno);
        syscall(SYS_close, fd);
        return NULL;
    }
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "consumer grabbed fd=%d", fd);
    struct input_event ev;
    for (;;) {
        ssize_t r = syscall(SYS_read, fd, &ev, sizeof(ev));
        if (r == (ssize_t)sizeof(ev)) {
            if (ev.type == EV_KEY && ev.value == 1) {
                uint16_t act = 0;
                switch (ev.code) {
                    case KEY_VOLUMEDOWN:     act = 0x0081; break;  /* volume down */
                    case KEY_VOLUMEUP:       act = 0x0080; break;  /* volume up */
                    case KEY_MUTE:           act = 0x007F; break;
                    case KEY_PLAYPAUSE:      act = 0x006C; break;  /* reserved -> Mac play/pause */
                    case KEY_NEXTSONG:       act = 0x006D; break;  /* reserved -> Mac next */
                    case KEY_PREVIOUSSONG:   act = 0x006B; break;  /* reserved -> Mac prev */
                    case KEY_STOPCD:         act = 0x00B7; break;
                    case KEY_BRIGHTNESSDOWN: continue;  /* Android ignores brightness keys here */
                    case KEY_BRIGHTNESSUP:   continue;
                    default: break;
                }
                if (act) {
                    __android_log_print(ANDROID_LOG_INFO, "MipadGesture",
                                        "consumer key=%d -> 0x%04x", ev.code, act);
                    tg_emit_action(act);
                }
            }
        } else if (r < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
            usleep(20000);
        } else {
            usleep(10000);
        }
    }
    return NULL;
}

static void tg_init(void) {
    for (int i = 0; i < TG_MAX_FD; i++) tg_evfd[i] = -1;
    for (int i = 0; i < TG_MAX_SLOT; i++) { tg_tid[i] = -1; tg_x[i] = 0; tg_y[i] = 0; tg_t0[i] = 0; }
    tg_cand_n = 0;
    tg_last_fire_ms = 0;
    tg_load_cfg();
    pthread_t cth;
    if (pthread_create(&cth, NULL, tg_consumer_thread, NULL) == 0) pthread_detach(cth);
    pthread_t kth;
    if (pthread_create(&kth, NULL, tg_keyboard_thread, NULL) == 0) pthread_detach(kth);
}

#endif
