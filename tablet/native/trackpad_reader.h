/* One hot-pluggable evdev stream per reader. Reopen by name because the
 * kernel can allocate a different event number on each attach. */
#ifndef MIPAD_TRACKPAD_READER_H
#define MIPAD_TRACKPAD_READER_H

#include <errno.h>
#include <poll.h>
#include <unistd.h>

static int tg_next_event(int *fd, const char *name, int grab, struct input_event *event) {
    if (*fd < 0) {
        *fd = tg_open_keys(name, grab);
        if (*fd < 0) {
            usleep(1000000);
            return 0;
        }
    }
    for (;;) {
        struct pollfd p = { .fd = *fd, .events = POLLIN };
        int ready = poll(&p, 1, -1);
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0 || !(p.revents & POLLIN)) break;
        ssize_t n = syscall(SYS_read, *fd, event, sizeof(*event));
        if (n == (ssize_t)sizeof(*event)) return 1;
        if (n < 0 && (errno == EINTR || errno == EAGAIN)) continue;
        break;  /* EOF, short read, ENODEV or another permanent error */
    }
    syscall(SYS_close, *fd);  /* also releases EVIOCGRAB */
    *fd = -1;
    usleep(100000);
    return 0;
}

#endif
