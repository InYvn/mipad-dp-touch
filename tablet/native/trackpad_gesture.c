/* Trackpad 3-finger gestures inside the vendor DP HAL.
 *
 * The HAL grabs the pogo trackpad (Xiaomi Touch, /dev/input/event*) and
 * forwards only mouse/keyboard HID to the Mac, so neither Android userspace
 * nor the Mac app can see finger counts. This observer runs inside the HAL:
 * it reads the same input_event stream (read() is interposed), recognises
 * 3-finger swipes, and emits Ctrl+Arrow HID keyboard reports through the
 * keyboard gadget fd the HAL already uses.
 *
 * Everything here is passive: buffers are never modified, and failures are
 * swallowed (a gesture must never disturb normal touch forwarding).
 */
#ifndef MIPAD_TRACKPAD_GESTURE_C
#define MIPAD_TRACKPAD_GESTURE_C

#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>
#include <linux/input.h>
#include <fcntl.h>
#include <android/log.h>

#define TG_MAX_FD 8
#define TG_MAX_SLOT 16

static int tg_evfd[TG_MAX_FD];
static int tg_kbd_fd = -1;
static int tg_slot = 0;
static int tg_tid[TG_MAX_SLOT];
static int tg_x[TG_MAX_SLOT];
static int tg_y[TG_MAX_SLOT];
static int tg_active = 0;
static int tg_fired = 0;
static int64_t tg_start_ms = 0;
static long tg_cx0 = 0, tg_cy0 = 0;
static int64_t tg_last_fire_ms = 0;
static int tg_tap_active = 0;
static int tg_tap_moved = 0;
static int64_t tg_tap_t0 = 0;
static long tg_tap_cx0 = 0, tg_tap_cy0 = 0;
static int64_t tg_rc_last_ms = 0;

static int64_t tg_now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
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
    for (int i = 0; i < TG_MAX_FD; i++)
        if (tg_evfd[i] == fd) tg_evfd[i] = -1;
}

/* The HAL writes the HID keyboard report (ID 5, 9 bytes) to its gadget fd. */
static void tg_on_write(int fd, const void *buf, size_t n) {
    /* Keyboard gadget (hid.usb0) uses report ID 1, 9 bytes; touch is 7. */
    if (n == 9 && buf && ((const unsigned char *)buf)[0] == 1 && tg_kbd_fd != fd) {
        tg_kbd_fd = fd;
        __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard fd=%d", fd);
    }
}

static void tg_ensure_kbd(void) {
    if (tg_kbd_fd >= 0) return;
    /* hid.usb0 is the keyboard+mouse combo (function1 -> /dev/hidg0). */
    int fd = (int)syscall(SYS_openat, AT_FDCWD, "/dev/hidg0", O_WRONLY | O_CLOEXEC, 0);
    if (fd < 0) fd = (int)syscall(SYS_openat, AT_FDCWD, "/dev/hidg1", O_WRONLY | O_CLOEXEC, 0);
    if (fd < 0) return;
    tg_kbd_fd = fd;
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "keyboard fd=%d (opened)", fd);
}

static void tg_emit(int usage) {
    tg_ensure_kbd();
    if (tg_kbd_fd < 0) return;
    unsigned char down[9] = {1, 0x01, 0x00, 0, 0, 0, 0, 0, 0};   /* LCtrl */
    unsigned char up[9] = {1, 0x00, 0x00, 0, 0, 0, 0, 0, 0};
    down[3] = (unsigned char)usage;
    syscall(SYS_write, tg_kbd_fd, down, sizeof(down));
    usleep(12000);
    syscall(SYS_write, tg_kbd_fd, up, sizeof(up));
}

static void tg_right_click(void) {
    tg_ensure_kbd();
    if (tg_kbd_fd < 0) return;
    /* hid.usb0 report ID 2: buttons, rel X, rel Y, wheel (7 bytes).
       Bit 1 = right button; zero deltas keep the cursor in place. */
    unsigned char down[7] = {2, 0x02, 0, 0, 0, 0, 0};
    unsigned char up[7] = {2, 0x00, 0, 0, 0, 0, 0};
    syscall(SYS_write, tg_kbd_fd, down, sizeof(down));
    usleep(30000);
    syscall(SYS_write, tg_kbd_fd, up, sizeof(up));
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "right-click fd=%d", tg_kbd_fd);
}

static void tg_reset(void) {
    /* Only gesture state: slot tracking IDs persist across SYN_REPORTs. */
    tg_active = 0;
    tg_fired = 0;
}

static void tg_eval(int64_t now) {
    int n = 0;
    long sx = 0, sy = 0;
    for (int i = 0; i < TG_MAX_SLOT; i++) {
        if (tg_tid[i] >= 0) { n++; sx += tg_x[i]; sy += tg_y[i]; }
    }
    long cx = n ? sx / n : 0, cy = n ? sy / n : 0;

    /* Two-finger tap -> secondary click. A scroll cancels it by movement. */
    if (n == 2 && !tg_tap_active && !tg_active) {
        tg_tap_active = 1;
        tg_tap_moved = 0;
        tg_tap_t0 = now;
        tg_tap_cx0 = cx;
        tg_tap_cy0 = cy;
    } else if (tg_tap_active && n == 2) {
        long dx = cx - tg_tap_cx0, dy = cy - tg_tap_cy0;
        if (dx < 0) dx = -dx;
        if (dy < 0) dy = -dy;
        if (dx > 60 || dy > 60) tg_tap_moved = 1;
    } else if (tg_tap_active && n < 2) {
        if (!tg_tap_moved && now - tg_tap_t0 <= 350 && now - tg_rc_last_ms > 400) {
            tg_rc_last_ms = now;
            tg_right_click();
        }
        tg_tap_active = 0;
        tg_tap_moved = 0;
    } else if (n > 2) {
        tg_tap_active = 0;
        tg_tap_moved = 0;
    }

    if (n != 3) { tg_reset(); return; }
    cx = sx / 3; cy = sy / 3;
    if (!tg_active) {
        tg_active = 1;
        tg_fired = 0;
        tg_start_ms = now;
        tg_cx0 = cx;
        tg_cy0 = cy;
        return;
    }
    if (tg_fired) return;
    long dx = cx - tg_cx0, dy = cy - tg_cy0;
    long adx = dx < 0 ? -dx : dx, ady = dy < 0 ? -dy : dy;
    if (now - tg_start_ms > 1200) return;
    if (adx < 150 && ady < 150) return;
    if (now - tg_last_fire_ms < 500) return;
    int usage;
    if (adx > ady) usage = dx < 0 ? 0x50 : 0x4F;   /* Left / Right */
    else           usage = dy < 0 ? 0x52 : 0x51;   /* Up / Down */
    tg_fired = 1;
    tg_last_fire_ms = now;
    __android_log_print(ANDROID_LOG_INFO, "MipadGesture", "fire usage=0x%02x dx=%ld dy=%ld kbd=%d",
                        usage, dx, dy, tg_kbd_fd);
    tg_emit(usage);
}

static void tg_scan(int fd, const void *buf, ssize_t len) {
    if (!tg_is_evdev(fd) || !buf || len < (ssize_t)sizeof(struct input_event)) return;
    if (len % (ssize_t)sizeof(struct input_event) != 0) return;
    const struct input_event *ev = (const struct input_event *)buf;
    size_t cnt = (size_t)len / sizeof(struct input_event);
    for (size_t i = 0; i < cnt; i++) {
        if (ev[i].type == EV_ABS) {
            if (ev[i].code == ABS_MT_SLOT) {
                if (ev[i].value >= 0 && ev[i].value < TG_MAX_SLOT) tg_slot = ev[i].value;
            } else if (ev[i].code == ABS_MT_TRACKING_ID) {
                int s = tg_slot;
                if (s >= 0 && s < TG_MAX_SLOT) tg_tid[s] = ev[i].value;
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

static void tg_init(void) {
    for (int i = 0; i < TG_MAX_FD; i++) tg_evfd[i] = -1;
    for (int i = 0; i < TG_MAX_SLOT; i++) { tg_tid[i] = -1; tg_x[i] = 0; tg_y[i] = 0; }
    tg_reset();
}

#endif
