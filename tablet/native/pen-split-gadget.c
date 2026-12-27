/* Included by the v4 interposer for the audited split candidate only. */
#include <dirent.h>
#include <pthread.h>
#include <sys/sysmacros.h>
#include "pen-split.c"

#define GADGET "/config/usb_gadget/g1"
#define UDC_FILE GADGET "/UDC"
#define CONFIG GADGET "/configs/b.1"
#define TOUCH_FUNC GADGET "/functions/hid.usb1"
/* A private name makes stale-instance cleanup distinguishable from OEM links.
 * The actual /dev/hidgN number is assigned by configfs, not by this name. */
#define PEN_NAME "hid.mipad_pen"
#define PEN_FUNC GADGET "/functions/" PEN_NAME
#define TOUCH_LINK CONFIG "/function2"
#define PEN_LINK CONFIG "/function3"
#define LINK_PREFIX "../../../../usb_gadget/g1/functions/"
#define TOUCH_LEN 807u
#define COMBINED_LEN 914u
#define PEN_LEN (COMBINED_LEN - TOUCH_LEN)
#define TAG "MipadPenSplit"

static pthread_mutex_t split_lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned char combined_desc[COMBINED_LEN];
static char pen_path[32];
static dev_t pen_dev;
static int split_active, pen_fd = -1, owns_pen, route_error;

static ssize_t gadget_read(const char *path, void *buf, size_t n) {
    int fd = syscall(SYS_openat, AT_FDCWD, path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t r = syscall(SYS_read, fd, buf, n);
    int e = errno;
    syscall(SYS_close, fd);
    errno = e;
    return r;
}

static int gadget_write(const char *path, const void *buf, size_t n) {
    int fd = syscall(SYS_openat, AT_FDCWD, path, O_WRONLY | O_CLOEXEC);
    if (fd < 0) return -1;
    ssize_t r = syscall(SYS_write, fd, buf, n);
    int e = r < 0 ? errno : EIO;
    syscall(SYS_close, fd);
    errno = e;
    return r == (ssize_t)n ? 0 : -1;
}

static int link_is(const char *path, const char *dest) {
    char buf[256];
    ssize_t n = readlink(path, buf, sizeof(buf));
    return n >= 0 && (size_t)n == strlen(dest) && !memcmp(buf, dest, (size_t)n);
}

static int pending_vendor_layout(void) {
    if (!link_is(CONFIG "/function1", LINK_PREFIX "hid.usb0") ||
        !link_is(TOUCH_LINK, LINK_PREFIX "hid.usb1")) return 0;
    DIR *dir = opendir(CONFIG);
    if (!dir) return 0;
    struct dirent *de;
    int ok = 1;
    for (;;) {
        errno = 0;
        de = readdir(dir);
        if (!de) { if (errno) ok = 0; break; }
        const char *s = de->d_name;
        if (!strcmp(s, ".") || !strcmp(s, "..") || !strcmp(s, "strings") ||
            !strcmp(s, "MaxPower") || !strcmp(s, "bmAttributes") ||
            !strcmp(s, "function1") || !strcmp(s, "function2")) continue;
        if (!strcmp(s, "function0") && link_is(CONFIG "/function0", LINK_PREFIX "ffs.adb")) continue;
        ok = 0;
        break;
    }
    closedir(dir);
    return ok;
}

static int udc_unbound(void) {
    char b[32];
    ssize_t n = gadget_read(UDC_FILE, b, sizeof(b));
    if (n > 0 && b[n - 1] == '\n') --n;
    return n == 0 || (n == 4 && !memcmp(b, "none", 4)) ||
           (n == 6 && !memcmp(b, "(none)", 6));
}

static int matches_combined(const unsigned char *bytes, size_t n) {
    /* Full layout fingerprint, in addition to the package's exact HAL SHA gate.
     * Bytes are reused from configfs: no alternate touch layout is synthesized. */
    if (n != COMBINED_LEN || memcmp(bytes, "\x05\x0d\x09\x04", 4) ||
        memcmp(bytes + TOUCH_LEN, "\x05\x0d\x09\x02", 4)) return 0;
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < n; i++) hash = (hash ^ bytes[i]) * UINT64_C(1099511628211);
    return hash == UINT64_C(0x4cd3b47cd33d3253);
}

static int decimal_dev(const char *path, unsigned *ma, unsigned *mi) {
    char buf[64], tail;
    ssize_t n = gadget_read(path, buf, sizeof(buf) - 1);
    if (n <= 0) return -1;
    buf[n] = 0;
    return sscanf(buf, "%u:%u %c", ma, mi, &tail) == 2 ? 0 : -1;
}

static int prepare_pen(void) {
    unsigned ma, mi, touch_ma, touch_mi;
    if (mkdir(PEN_FUNC, 0755)) return -1;
    owns_pen = 1;
    if (gadget_write(PEN_FUNC "/protocol", "0", 1) ||
        gadget_write(PEN_FUNC "/subclass", "0", 1) ||
        gadget_write(PEN_FUNC "/no_out_endpoint", "1", 1) ||
        gadget_write(PEN_FUNC "/report_length", "10", 2) ||
        gadget_write(PEN_FUNC "/report_desc", combined_desc + TOUCH_LEN, PEN_LEN) ||
        decimal_dev(TOUCH_FUNC "/dev", &touch_ma, &touch_mi) ||
        decimal_dev(PEN_FUNC "/dev", &ma, &mi) || ma != touch_ma || touch_mi != 1 || mi <= 1 || mi > 255) {
        errno = EIO;
        return -1;
    }
    snprintf(pen_path, sizeof(pen_path), "/dev/hidg%u", mi);
    pen_dev = makedev(ma, mi);
    return 0;
}

static int detach_touch(void) {
    if (!udc_unbound() || !link_is(TOUCH_LINK, LINK_PREFIX "hid.usb1")) {
        errno = EBUSY;
        return -1;
    }
    return unlink(TOUCH_LINK);
}
static int write_touch_desc(int split) { return gadget_write(TOUCH_FUNC "/report_desc", combined_desc, split ? TOUCH_LEN : COMBINED_LEN); }
static int attach_touch(void) { return symlink(TOUCH_FUNC, TOUCH_LINK); }
static int link_pen(void) { return symlink(PEN_FUNC, PEN_LINK); }
static ssize_t bind_udc(int fd, const void *buf, size_t n) { return syscall(SYS_write, fd, buf, n); }
#ifdef MIPAD_USB_MIC
#include "usb-mic-gadget.h"
#endif
static int unlink_pen(void) {
#ifdef MIPAD_USB_MIC
    if (mic_remove()) return -1;
#endif
    if (!udc_unbound() || !link_is(PEN_LINK, LINK_PREFIX PEN_NAME)) {
        errno = EBUSY;
        return -1;
    }
    return unlink(PEN_LINK);
}
static void discard_pen(void) {
    if (owns_pen && (!rmdir(PEN_FUNC) || errno == ENOENT)) owns_pen = 0;
}
static const struct split_ops gadget_ops = {
    prepare_pen, detach_touch, write_touch_desc, attach_touch,
    link_pen, unlink_pen, discard_pen,
#ifdef MIPAD_USB_MIC
    mic_bind,
#else
    bind_udc,
#endif
};

static void close_pen(void) {
    if (pen_fd >= 0) syscall(SYS_close, pen_fd);
    pen_fd = -1;
}

/* A previous HAL may have exited while its configfs objects were still live.
 * Recover only our private function, and only after validating both halves. */
static void recover_split(void) {
    if (owns_pen || !link_is(PEN_LINK, LINK_PREFIX PEN_NAME)) return;
    unsigned char pen[PEN_LEN + 1], bytes[COMBINED_LEN + 1];
    if (gadget_read(PEN_FUNC "/report_desc", pen, sizeof(pen)) != PEN_LEN) return;
    ssize_t n = gadget_read(TOUCH_FUNC "/report_desc", bytes, sizeof(bytes));
    if (n == TOUCH_LEN) memcpy(bytes + TOUCH_LEN, pen, PEN_LEN);
    else if (n != COMBINED_LEN || memcmp(pen, bytes + TOUCH_LEN, PEN_LEN)) return;
    if (!matches_combined(bytes, COMBINED_LEN)) return;
    memcpy(combined_desc, bytes, COMBINED_LEN);
    owns_pen = 1;
}

/* UDC has already been released by the vendor or USB service; never unbind it
 * ourselves. The module's private link must not bleed into normal USB mode. */
static int cleanup_split(void) {
    close_pen();
    split_active = 0;
#ifdef MIPAD_USB_MIC
    mic_recover();
    if (mic_remove()) return -1;
#endif
    if (link_is(PEN_LINK, LINK_PREFIX PEN_NAME) && unlink_pen()) return -1;
    /* Vendor setup normally replaces the touch collection itself after unbind.
     * Restore it too if the same config is still intact (e.g. teardown/retry). */
    if (pending_vendor_layout()) {
        unsigned char bytes[TOUCH_LEN + 1];
        if (gadget_read(TOUCH_FUNC "/report_desc", bytes, sizeof(bytes)) == TOUCH_LEN &&
            !memcmp(bytes, combined_desc, TOUCH_LEN)) {
            if (detach_touch()) return -1;
            int restored = write_touch_desc(0);
            int saved = errno;
            if (attach_touch()) return -1;
            if (restored) { errno = saved; return -1; }
        }
    }
    discard_pen();
    return 0;
}

static ssize_t split_udc_write(int fd, const void *buf, size_t n) {
    if (!buf || !n) return bind_udc(fd, buf, n);
    static const char controller[] = "cc500000.dwc3";
    int before = errno;
    size_t text_n = n - (((const char *)buf)[n - 1] == '\n');
    int on = text_n == sizeof(controller) - 1 &&
             !memcmp(buf, controller, sizeof(controller) - 1);
    int off = text_n == 0 || (text_n == 4 && !memcmp(buf, "none", 4));
    pthread_mutex_lock(&split_lock);
    ssize_t r;
    int unbound = udc_unbound();
#ifdef MIPAD_INK_GUARD
    if (unbound) reset_ink_session();
#endif
    if (unbound) recover_split();
    if (unbound && owns_pen && cleanup_split()) {
        __android_log_print(ANDROID_LOG_INFO, TAG, "cleanup failed errno=%d", errno);
        /* Do not bind a partial configuration. Leave distinct vendor teardown
         * writes alone; on reconnect the vendor can reconstruct the links. */
        if (on) { errno = EIO; r = -1; goto done; }
    }
    if (on && udc_unbound() && pending_vendor_layout()) {
        unsigned char bytes[COMBINED_LEN + 1];
        ssize_t len = gadget_read(TOUCH_FUNC "/report_desc", bytes, sizeof(bytes));
        if (len == COMBINED_LEN && matches_combined(bytes, (size_t)len)) {
            memcpy(combined_desc, bytes, COMBINED_LEN);
            r = split_bind(&gadget_ops, fd, buf, n, &split_active);
            int saved = errno;
            route_error = 0;
            __android_log_print(ANDROID_LOG_INFO, TAG, "bind=%s rc=%zd errno=%d",
                                split_active ? "split" : "combined", r, r < 0 ? saved : 0);
            errno = r >= 0 ? before : saved;
            goto done;
        }
    }
    if (off && owns_pen) close_pen();
    errno = before;
    r = bind_udc(fd, buf, n);
    int saved = errno;
    if (off && udc_unbound()) {
#ifdef MIPAD_INK_GUARD
        reset_ink_session();
#endif
        recover_split();
        if (owns_pen && cleanup_split())
            __android_log_print(ANDROID_LOG_INFO, TAG, "teardown cleanup failed errno=%d", errno);
    }
    errno = saved;
done:
    pthread_mutex_unlock(&split_lock);
    return r;
}

static int udc_fd(int fd, size_t n) {
    if (n == 0 || n > 64) return 0;
    char link[64], path[128];
    snprintf(link, sizeof(link), "/proc/self/fd/%d", fd);
    ssize_t r = readlink(link, path, sizeof(path));
    return r == sizeof(UDC_FILE) - 1 && !memcmp(path, UDC_FILE, sizeof(UDC_FILE) - 1);
}

/* Only this pen path waits for the pen endpoint; the touch slot state and
 * 62-byte writes go through the same v4 functions as before. */
static int route_split_pen(const void *buf, size_t n, ssize_t *result) {
    if (!split_is_pen(buf, n)) return 0;
    int before = errno;
    pthread_mutex_lock(&split_lock);
    if (!split_active) { pthread_mutex_unlock(&split_lock); errno = before; return 0; }
    if (pen_fd < 0) {
        pen_fd = syscall(SYS_openat, AT_FDCWD, pen_path, O_WRONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
        if (pen_fd >= 0) {
            struct stat st;
            if (fstat(pen_fd, &st) || !S_ISCHR(st.st_mode) || st.st_rdev != pen_dev) {
                close_pen(); errno = ENODEV;
            }
        }
    }
    ssize_t r = -1;
    if (pen_fd >= 0) {
        int64_t deadline = now_ms() + 8;
        do {
            r = syscall(SYS_write, pen_fd, buf, n);
            if (r >= 0 || (errno != EAGAIN && errno != EINTR)) break;
            int wait = (int)(deadline - now_ms());
            if (wait <= 0) break;
            struct pollfd pfd = { .fd = pen_fd, .events = POLLOUT };
            (void)poll(&pfd, 1, wait);
        } while (now_ms() < deadline);
    }
    int saved = r >= 0 ? before : errno;
    if (r >= 0 && r != (ssize_t)n) { r = -1; saved = EIO; }
    if (r < 0) {
        if (saved != EAGAIN && saved != EINTR) close_pen();
        if (route_error != saved) __android_log_print(ANDROID_LOG_INFO, TAG, "pen write errno=%d", saved);
        route_error = saved;
    } else if (route_error != 0) {
        __android_log_print(ANDROID_LOG_INFO, TAG, "pen endpoint recovered");
        route_error = 0;
    }
#ifdef MIPAD_INK_GUARD
    if (r == (ssize_t)n) ink_pen(&ink, ((const unsigned char *)buf)[1], now_ms());
#endif
    *result = r;
    pthread_mutex_unlock(&split_lock);
    errno = saved;
    return 1;
}
