/* Pure transaction logic; paths and syscalls live in pen-split-gadget.c. */
#include <errno.h>
#include <stddef.h>
#include <sys/types.h>

struct split_ops {
    int (*prepare)(void);
    int (*detach_touch)(void);
    int (*touch_desc)(int split);
    int (*attach_touch)(void);
    int (*link_pen)(void);
    int (*unlink_pen)(void);
    void (*discard_pen)(void);
    ssize_t (*bind)(int, const void *, size_t);
};

static int split_is_pen(const void *buf, size_t n) {
    return n == 10 && buf && ((const unsigned char *)buf)[0] == 3;
}

/* Only called with the original touch function linked, controller unbound,
 * and descriptor verified. Never bind a configuration we couldn't restore. */
static ssize_t split_bind(const struct split_ops *ops, int fd, const void *buf,
                          size_t n, int *active) {
    int detached = 0, changed = 0, linked = 0;
    *active = 0;
    if (ops->prepare()) goto fallback;
    if (ops->detach_touch()) goto fallback;
    detached = 1;
    if (ops->touch_desc(1)) goto fallback;
    changed = 1;
    if (ops->attach_touch()) goto fallback;
    detached = 0;
    if (ops->link_pen()) goto fallback;
    linked = 1;
    ssize_t r = ops->bind(fd, buf, n);
    if (r == (ssize_t)n) {
        *active = 1;
        return r;
    }

fallback:
    if (linked && ops->unlink_pen()) return -1;
    if (changed && !detached) {
        if (ops->detach_touch()) return -1;
        detached = 1;
    }
    if (changed && ops->touch_desc(0)) return -1;
    if (detached && ops->attach_touch()) return -1;
    ops->discard_pen();
    return ops->bind(fd, buf, n);
}
