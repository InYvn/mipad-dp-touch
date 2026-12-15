/* Host test for a missing, attached, removed and reattached keyboard.
 * cc -Wall -Wextra -Werror test-trackpad-reader.c -o /tmp/test-trackpad-reader */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>

struct input_event { int value; };
static int next_fd = -1;
static int opens;
static int tg_open_keys(const char *name, int grab) {
    assert(!strcmp(name, grab ? "Xiaomi Consumer" : "Xiaomi Keyboard"));
    opens++;
    return next_fd;
}

/* The Android library bypasses its interposed read/close with direct syscalls.
 * Host pipes have no interposer. */
#define SYS_read read
#define SYS_close close
#define syscall(op, ...) op(__VA_ARGS__)
#define usleep(delay) ((void)(delay))
#include "trackpad_reader.h"

static void exercise(const char *name, int grab) {
    int fd = -1, pair[2];
    struct input_event ev;
    opens = 0;
    next_fd = -1;
    assert(!tg_next_event(&fd, name, grab, &ev));
    assert(fd == -1);
    for (int connection = 1; connection <= 3; connection++) {
        assert(pipe(pair) == 0);
        next_fd = pair[0];
        for (int i = 0; i < 2; i++) {
            struct input_event value = { 10 * connection + i };
            assert(write(pair[1], &value, sizeof(value)) == sizeof(value));
            assert(tg_next_event(&fd, name, grab, &ev));
            assert(ev.value == value.value);
            assert(opens == connection + 1);
        }
        close(pair[1]);
        assert(!tg_next_event(&fd, name, grab, &ev));
        assert(fd == -1);
        assert(fcntl(pair[0], F_GETFD) == -1 && errno == EBADF);
    }
}

int main(void) {
    exercise("Xiaomi Keyboard", 0);
    exercise("Xiaomi Consumer", 1);
    puts("PASS: keyboard and media readers survive late attach and repeated reconnect");
    return 0;
}
