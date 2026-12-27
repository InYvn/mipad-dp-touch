#import "Preview.h"
#include <unistd.h>
#include <poll.h>

static OSStatus zeroOutput(Device device, const AudioTimeStamp *now, const AudioBufferList *in,
                           const AudioTimeStamp *inTime, AudioBufferList *out,
                           const AudioTimeStamp *outTime, void *ref) {
    (void)device; (void)now; (void)in; (void)inTime; (void)outTime;
    atomic_uint *cycles = ref;
    if (out) for (UInt32 i = 0; i < out->mNumberBuffers; ++i) {
        AudioBuffer b = out->mBuffers[i];
        if (b.mData) memset(b.mData, 0, b.mDataByteSize);
    }
    atomic_fetch_add(cycles, 1);
    return noErr;
}

// Exercise actual device activation with completely silent output buffers.
// This observes running flags, not the level of any physical sound.
static BOOL testActivation(Device aggregate) {
    Device local = physicalDevice(Local), pad = physicalDevice(Tablet);
    AudioDeviceIOProcID proc = NULL;
    atomic_uint cycles = 0;
    if (AudioDeviceCreateIOProcID(aggregate, zeroOutput, &cycles, &proc)) return NO;
    BOOL started = AudioDeviceStart(aggregate, proc) == noErr;
    BOOL macOn = NO, padOn = NO;
    if (started) {
        for (int i = 0; i < 35; ++i) {
            usleep(25000);
            macOn = scalar(local, kAudioDevicePropertyDeviceIsRunningSomewhere, GLOBAL);
            padOn = scalar(pad, kAudioDevicePropertyDeviceIsRunningSomewhere, GLOBAL);
            if (macOn && padOn && atomic_load(&cycles) > 10) break;
        }
        AudioDeviceStop(aggregate, proc);
    }
    AudioDeviceDestroyIOProcID(aggregate, proc);
    printf("silent callbacks=%u Mac running=%d tablet running=%d\n", atomic_load(&cycles), macOn, padOn);
    return started && macOn && padOn && atomic_load(&cycles) > 0;
}

static BOOL testTiming(void) {
    Device before = currentOutput();
    NSString *nonce = NSUUID.UUID.UUIDString;
    NSString *both = [pairUID(Together) stringByAppendingFormat:@".preview.%@", nonce];
    NSString *split = [pairUID(Split) stringByAppendingFormat:@".preview.%@", nonce];
    NSString *message = nil;
    BOOL ok = NO;
    @try {
        if (!preparePair(Together, both, &message) || !preparePair(Split, split, &message)) return NO;
        const int steps[] = {0, 1, -1, 50, -30, DelayLimit, -DelayLimit, 0};
        for (NSUInteger i = 0; i < sizeof steps / sizeof steps[0]; ++i) {
            int a = 999, b = 999;
            if (!applyPairTiming(both, split, steps[i], &message) || !readPairTiming(Together, both, &a) ||
                !readPairTiming(Split, split, &b) || a != steps[i] || b != a) return NO;
            printf("request %d ms, HAL readback %d / %d ms\n", steps[i], a, b);
        }
        ok = !applyPairTiming(both, split, DelayLimit + 1, NULL) &&
             !applyPairTiming(split, both, 10, NULL) && currentOutput() == before;
    } @finally {
        if (!removePair(Together, both, NULL)) ok = NO;
        if (!removePair(Split, split, NULL)) ok = NO;
        if (message) fprintf(stderr, "%s\n", message.UTF8String);
    }
    return ok;
}

// Hardware integration check. Only --listen plus a '+' on stdin can enable sound.
int main(int argc, char **argv) {
    @autoreleasepool {
        setbuf(stdout, NULL);
        if (argc == 2 && !strcmp(argv[1], "--timing")) return testTiming() ? 0 : 1;
        if (argc == 2 && !strcmp(argv[1], "--samples")) return verifyPreviewSamples(NO) && verifyPulseTiming() ? 0 : 1;
        if (argc == 2 && !strcmp(argv[1], "--speech")) {
            __block BOOL finished = NO, ok = NO;
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
                BOOL passed = verifyPreviewSamples(YES);
                dispatch_async(dispatch_get_main_queue(), ^{ok = passed; finished = YES;});
            });
            while (!finished) [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:.05]];
            puts(ok ? "speech isolated, both identical, peak within limit" : "speech unavailable");
            return ok ? 0 : 1;
        }
        BOOL listen = argc == 2 && !strcmp(argv[1], "--listen");
        if (!listen && (argc != 2 || strcmp(argv[1], "--silent"))) return 2;
        Device before = currentOutput();
        if (!before || (listen && before != physicalDevice(Local))) return 3;
        NSString *original = deviceUID(before);
        Device alerts = scalar(SYSTEM, kAudioHardwarePropertyDefaultSystemOutputDevice, GLOBAL);
        NSString *failure = nil;
        BOOL ok = verifyChannelMap(Local, deviceUID(physicalDevice(Local)), &failure) &&
                  verifyChannelMap(Tablet, deviceUID(physicalDevice(Tablet)), &failure);
        if (!ok) {fprintf(stderr, "physical: %s\n", failure.UTF8String); return 1;}
        for (Playback mode = Together; mode <= Split; mode++) {
            NSString *preview = [pairUID(mode) stringByAppendingFormat:@".preview.%@", NSUUID.UUID.UUIDString];
            Device temp = preparePair(mode, preview, &failure);
            BOOL visible = temp && byUID(preview) == temp && !selectableOutput(temp);
            BOOL mapped = visible && verifyChannelMap(mode, preview, &failure) && testActivation(temp);
            BOOL removed = removePair(mode, preview, &failure);
            printf("preview local=%d mapped=%d removed=%d\n", visible, mapped, removed);
            if (!(visible && mapped && removed)) {ok = NO; break;}
            NSString *uid = [pairUID(mode) stringByAppendingFormat:@".check.%@", NSUUID.UUID.UUIDString];
            Device d = preparePair(mode, uid, &failure);
            if (!d) { ok = NO; break; }
            printf("mode=%ld name=%s selectable=%d\n", (long)mode, deviceName(d).UTF8String, selectableOutput(d));
            @try {
                ok = d == preparePair(mode, uid, &failure) && !removePair(Local, uid, NULL) &&
                     verifyChannelMap(mode, uid, &failure);
                if (ok && listen) ok = setOutput(uid, original, &failure);
                if (ok && listen && mode == Split) {
                    usleep(200000);
                    printf("ready\n");
                    struct pollfd request = {STDIN_FILENO, POLLIN, 0};
                    char go = 0;
                    ok = poll(&request, 1, 5500) > 0 && read(0, &go, 1) == 1 && go == '+';
                    if (ok) ok = toneCheck(mode, uid, &failure);
                    printf("tone complete=%d\n", ok);
                }
            } @finally {
                if ([deviceUID(currentOutput()) isEqual:uid])
                    ok = setOutput(original, uid, &failure) && ok;
                usleep(170000);
                BOOL cleaned = removePair(mode, uid, &failure);
                ok = ok && cleaned && before == currentOutput() &&
                     scalar(SYSTEM, kAudioHardwarePropertyDefaultSystemOutputDevice, GLOBAL) == alerts;
                printf("restored=%d alerts unchanged=%d removed=%d\n", before == currentOutput(),
                       scalar(SYSTEM, kAudioHardwarePropertyDefaultSystemOutputDevice, GLOBAL) == alerts, cleaned);
            }
            if (!ok) break;
        }
        if (failure) fprintf(stderr, "%s\n", failure.UTF8String);
        return ok ? 0 : 1;
    }
}
