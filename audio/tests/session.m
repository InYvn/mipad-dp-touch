// Exercise user ownership and failed operations without touching HAL.
#import "Session.h"
#include <assert.h>

static BOOL alive[5], denyMap, denySet;
static Device output;
static Playback prepared, removed, played;
static NSUInteger changes, removals;
static NSArray *uids;

Device currentOutput(void) { return output; }
NSString *deviceUID(Device id) { return id && id < 5 && alive[id] ? uids[id] : nil; }
static Device slot(Playback m) { return (Device)(isSplit(m) ? Split : m) + 1; }
NSString *pairUID(Playback m) { return uids[slot(m)]; }
Device byUID(NSString *uid) {
    for (Device i = 1; i <= 4; i++) if ([deviceUID(i) isEqual:uid]) return i;
    return 0;
}
Device physicalDevice(Playback m) { return alive[m + 1] ? (Device)m + 1 : 0; }
Device preparePair(Playback m, NSString *uid, NSString **error) {
    (void)error;
    assert(isSplit(m) || m == Together);
    assert([uid hasPrefix:pairUID(m)]);
    prepared = m;
    alive[slot(m)] = YES;
    return slot(m);
}
BOOL setOutput(NSString *uid, NSString *expected, NSString **error) {
    if (denySet || !byUID(uid) || ![deviceUID(output) isEqual:expected]) {
        if (error) *error = @"denied";
        return NO;
    }
    ++changes;
    output = byUID(uid);
    return YES;
}
BOOL verifyChannelMap(Playback mode, NSString *uid, NSString **error) {
    assert(mode == prepared && [uid isEqual:pairUID(mode)]);
    if (denyMap && error) *error = @"changed";
    return !denyMap;
}
BOOL removePair(Playback m, NSString *uid, NSString **error) {
    (void)uid; (void)error;
    assert((isSplit(m) || m == Together) && slot(m) != output);
    removed = m;
    alive[slot(m)] = NO;
    ++removals;
    return YES;
}
BOOL previewOutput(Playback mode, NSString *uid, float level, PreviewState *state,
                   PreviewProgress progress, NSString **error) {
    (void)uid; (void)level; (void)progress;
    played = mode;
    assert(!atomic_load(&state->cancelled));
    if (error) *error = @"mocked render failure";
    return NO;
}
static SpeakerSession *reset(void) {
    alive[1] = alive[2] = YES;
    alive[3] = alive[4] = denySet = denyMap = NO;
    changes = removals = 0;
    output = 1;
    return [SpeakerSession new];
}
int main(void) {
    @autoreleasepool {
        uids = @[@"", @"local", @"tablet", @"together", @"split"];
        SpeakerSession *s = reset();
        assert(![s choose:Tablet] && output == 2);
        assert(![s choose:Together] && output == 3);
        assert(![s choose:Split] && output == 4);
        assert([s removePairs] && !removals);
        assert(![s restore] && output == 1 && !s.selected && !s.original);
        assert(![s removePairs] && !alive[3] && !alive[4]);

        s = reset();
        assert(![s choose:Together]);
        output = 2; // user picked another destination
        assert(![s restore] && output == 2 && changes == 1);
        assert(![s choose:Split] && ![s restore] && output == 2);

        s = reset();
        assert(![s choose:Split]);
        alive[1] = NO;
        assert([s restore] && output == 4 && s.original);
        alive[1] = YES;
        assert(![s restore] && output == 1);

        s = reset();
        denyMap = YES;
        assert([s choose:Split] && output == 1 && !alive[4] && !changes && removals == 1);
        alive[3] = YES;
        assert([s addPairs] && alive[3] && !alive[4]);
        denyMap = NO; denySet = YES;
        assert([s choose:Together] && alive[3] && output == 1);
        denySet = NO;
        assert(![s addPairs] && alive[3] && alive[4] && !changes);

        s = reset();
        PreviewState state = {0};
        assert([s preview:Split decibels:-20 state:&state progress:nil]);
        assert(!changes && removals == 1 && !alive[4]);
        atomic_store(&state.cancelled, true);
        assert(![s preview:Together decibels:-20 state:&state progress:nil]);
        assert(!changes && removals == 2 && !alive[3]);

        s = reset();
        s.tabletRight = YES;
        atomic_store(&state.cancelled, false);
        assert([s preview:Split decibels:-20 state:&state progress:nil]);
        assert(prepared == SplitTabletRight && played == prepared && removed == prepared);
        assert(!changes && removals == 1 && !alive[4]);
        assert(![s addPairs] && prepared == SplitTabletRight && alive[3] && alive[4]);
        assert(![s choose:Split] && prepared == SplitTabletRight && output == 4);
        assert(![s restore] && output == 1);
        assert(![s removePairs] && removed == SplitTabletRight && !alive[3] && !alive[4]);
        denyMap = YES;
        assert([s choose:Split] && !alive[4] && removed == SplitTabletRight && output == 1);
        puts("OK: restoration, both stereo layouts, manual changes, unavailable outputs, rollback and preview cleanup");
    }
    return 0;
}
