#import "Preview.h"
#include <unistd.h>

static BOOL verifyLayout(NSString *uid, Device initial, Playback mode, int expected) {
    Playback detected;
    int ms;
    if (!initial || byUID(uid) != initial || !readSplitLayout(uid, &detected) || detected != mode ||
        !readPairTiming(mode, uid, &ms) || ms != expected || !verifyChannelMap(mode, uid, NULL)) return NO;
    printf("%s channel map verified, same device, signed offset=%d ms\n", routeName(mode).UTF8String, ms);
    return YES;
}

// No signal, no default switch. Private scratch devices disappear at process exit.
static BOOL checkLayout(void) {
    NSString *suffix = [@".preview." stringByAppendingString:NSUUID.UUID.UUIDString];
    NSString *both = [pairUID(Together) stringByAppendingString:suffix];
    NSString *split = [pairUID(Split) stringByAppendingString:suffix];
    NSString *prior = deviceUID(currentOutput()), *error = nil;
    if (!prior || byUID(both) || byUID(split)) return NO;
    Device stereo = preparePair(Split, split, &error);
    int ms = 0;
    BOOL ok = stereo && preparePair(Together, both, &error) &&
        applyPairTiming(both, split, 76, &error) && verifyLayout(split, stereo, Split, 76) &&
        switchSplitLayout(split, SplitTabletRight, &error) &&
        verifyLayout(split, stereo, SplitTabletRight, 76) &&
        switchSplitLayout(split, SplitTabletRight, &error) &&
        readPairTiming(Together, both, &ms) && ms == 76 &&
        applyPairTiming(both, split, -42, &error) &&
        verifyLayout(split, stereo, SplitTabletRight, -42) &&
        switchSplitLayout(split, Split, &error) && verifyLayout(split, stereo, Split, -42) &&
        readPairTiming(Together, both, &ms) && ms == -42 &&
        removePair(Split, split, &error);
    if (ok) {
        stereo = preparePair(SplitTabletRight, split, &error);
        ok = verifyLayout(split, stereo, SplitTabletRight, 0);
    }
    Playback layout = Split;
    readSplitLayout(split, &layout);
    BOOL removed = removePair(layout, split, NULL);
    removed = removePair(Together, both, NULL) && removed;
    if (error) fprintf(stderr, "%s\n", error.UTF8String);
    printf("private pairs cleaned=%d, default unchanged=%d\n", removed, [deviceUID(currentOutput()) isEqual:prior]);
    return ok && removed && [deviceUID(currentOutput()) isEqual:prior];
}

// Run with a newly generated UUID. Never touch the user's saved pair UIDs.
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc == 2 && !strcmp(argv[1], "layout")) return checkLayout() ? 0 : 1;
        if (argc == 2 && !strcmp(argv[1], "status")) {
            for (Playback kind = Together; kind <= Split; ++kind) {
                Playback mode = kind;
                if (kind == Split) readSplitLayout(pairUID(Split), &mode);
                int ms = 0;
                NSString *key = pairUID(mode);
                if (!readPairTiming(mode, key, &ms)) {
                    printf("%s unavailable\n", routeName(mode).UTF8String);
                    continue;
                }
                printf("%s default=%d map=%d signed offset=%d ms\n",
                       routeName(mode).UTF8String, byUID(key) == currentOutput(),
                       verifyChannelMap(mode, key, NULL), ms);
            }
            return 0;
        }
        if (argc != 3 || ![[NSUUID alloc] initWithUUIDString:@(argv[2])]) return 2;
        NSString *both = [pairUID(Together) stringByAppendingFormat:@".check.%s", argv[2]];
        NSString *split = [pairUID(Split) stringByAppendingFormat:@".check.%s", argv[2]];
        NSString *previous = deviceUID(currentOutput());
        NSString *error = nil;
        BOOL ok = NO;
        if (!strcmp(argv[1], "create")) {
            if (byUID(both) || byUID(split)) return 3;
            ok = preparePair(Together, both, &error) && preparePair(Split, split, &error) &&
                 applyPairTiming(both, split, 37, &error);
        } else if (!strcmp(argv[1], "verify")) {
            int first = 0, second = 0;
            BOOL mapped = verifyChannelMap(Together, both, &error) && verifyChannelMap(Split, split, &error);
            ok = readPairTiming(Together, both, &first) && readPairTiming(Split, split, &second) &&
                 first == 37 && second == 37 && mapped;
            printf("second process channel maps=%d delay properties=%d,%d ms\n", mapped, first, second);
        } else if (!strcmp(argv[1], "clean")) {
            BOOL a = removePair(Together, both, &error);
            BOOL b = removePair(Split, split, &error);
            ok = a && b;
        }
        if (error) fprintf(stderr, "%s\n", error.UTF8String);
        printf("default unchanged=%d\n", [deviceUID(currentOutput()) isEqual:previous]);
        return ok && [deviceUID(currentOutput()) isEqual:previous] ? 0 : 1;
    }
}
