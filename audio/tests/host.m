// Integration test of the actual controller with no HAL, Android or network.
#import "../Host.m"
#include <assert.h>
#include <unistd.h>

static atomic_uint reading, calls, writes;
static atomic_bool awake = true;
static atomic_uint prepares, closes;
static atomic_bool connected = true, hold, lost, fail;
static atomic_int savedLayout = Split;
static atomic_bool denySide;
static atomic_uint sideWrites, verified;

MicInput tabletInput(BOOL watch) {
    if (!atomic_load(&connected)) return (MicInput){0};
    return (MicInput){7, watch ? atomic_load(&reading) : UnknownInput};
}
BOOL sessionUnlocked(void) {return atomic_load(&awake);}
NSString *micMessage(NSString *s) {return s;}
@implementation MicControl
- (NSString *)prepareWhile:(BOOL (^)(void))wanted {
    atomic_fetch_add(&prepares, 1);
    atomic_store(&lost, false);
    while (wanted() && atomic_load(&hold)) usleep(1000);
    if (!wanted()) return @"STOP";
    return atomic_load(&fail) ? @"USB" : @"READY";
}
- (BOOL)lostServer { return atomic_load(&lost); }
- (void)close { atomic_fetch_add(&closes, 1); }
@end
@implementation MicBridge
- (NSString *)run:(MicMode)mode control:(MicControl *)control resources:(NSURL *)resources progress:(void (^)(NSString *))progress {
    assert(control);
    (void)resources;
    atomic_fetch_add(&calls,1);
    assert(mode == MicLive);
    progress(@"LIVE");
    for (int i=0; i<600 && !self.stopped; ++i) usleep(10000);
    assert(self.stopped);
    return @"IDLE";
}
@end

Device currentOutput(void) {return 1;}
NSString *deviceUID(Device d) {return [NSString stringWithFormat:@"%d",d];}
NSString *deviceName(Device d) {return d==7 ? @"test USB" : @"test output";}
BOOL stereo48(Device d) {return d==1 || d==2;}
Device physicalDevice(Playback m) {return (Device)m+1;}
Device byUID(NSString *u) {return u.intValue == 4 && !atomic_load(&savedLayout) ? 0 : u.intValue;}
NSString *pairUID(Playback m) {return deviceUID((Device)(isSplit(m) ? Split : m)+1);}
BOOL readSplitLayout(NSString *uid, Playback *layout) {
    assert([uid isEqual:@"4"]);
    if (!byUID(uid)) return NO;
    *layout = atomic_load(&savedLayout);
    return YES;
}
BOOL switchSplitLayout(NSString *uid, Playback target, NSString **error) {
    assert([uid isEqual:@"4"] && byUID(uid) && isSplit(target));
    if (atomic_load(&denySide)) {
        *error = @"denied";
        return NO;
    }
    atomic_store(&savedLayout,(int)target);
    atomic_fetch_add(&sideWrites,1);
    return YES;
}
BOOL readPairTiming(Playback m, NSString *uid, int *value) {
    if (!byUID(uid) || (isSplit(m) && m != atomic_load(&savedLayout))) return NO;
    *value=76;return YES;
}
BOOL readMacLevel(NSString *uid, Float32 *value, BOOL *mute) {
    (void)uid; *value=.42; *mute=NO;return YES;
}
BOOL changeMacLevel(NSString *uid, Float32 value, NSString **error) {
    (void)uid; (void)value; (void)error; abort();
}
BOOL applyPairTiming(NSString *a, NSString *b, int ms, NSString **error) {
    (void)a; (void)b; (void)error;
    assert(ms == -47);
    atomic_fetch_add(&writes,1);
    return YES;
}
BOOL previewOutput(Playback mode, NSString *uid, float db, PreviewState *state,
                   PreviewProgress progress, NSString **error) {
    (void)progress; (void)error;
    assert(mode == SplitTabletRight && [uid isEqual:@"4"] && db == -22 && state->pulses);
    atomic_fetch_add(&verified,1);
    return YES;
}

@implementation SpeakerSession
- (void)observe {}
- (NSString *)restore {return nil;}
- (NSString *)choose:(Playback)m {(void)m;abort();}
- (NSString *)addPairs {return nil;}
- (NSString *)removePairs {abort();}
- (NSString *)preview:(Playback)m decibels:(float)db state:(PreviewState *)s progress:(PreviewProgress)p {
    (void)m; (void)db; (void)s; (void)p; abort();
}
@end

static void waitCode(DPTSoundHost *host, NSString *key, NSString *value) {
    for (int i=0; i<250; ++i) {
        if ([[host snapshot][key] isEqual:value]) return;
        usleep(10000);
    }
    NSLog(@"Expected %@=%@, got %@",key,value,[host snapshot]);
    abort();
}
static void observe(DPTSoundHost *host, ReadState s) {
    atomic_store(&reading,s);
    [host observeInput];
    [host observeInput];
}
static void start(DPTSoundHost *host) {
    observe(host,InputIdle);
    observe(host,InputRead);
    waitCode(host,@"mic",@"LIVE");
}
static void settings(DPTSoundHost *host, BOOL automatic, BOOL visible) {
    [host configure:@{@"enabled":@YES,@"auto":@(automatic),@"visible":@(visible)}];
}

int main(void) {
    @autoreleasepool {
        NSString *dir = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        NSFileManager *fm = NSFileManager.defaultManager;
        assert([fm createDirectoryAtPath:dir withIntermediateDirectories:NO attributes:nil error:NULL]);
        for (NSString *n in @[@"classes.dex",@"mic-source.bin"])
            assert([fm createFileAtPath:[dir stringByAppendingPathComponent:n] contents:nil attributes:nil]);
        DPTSoundHost *host = [[DPTSoundHost alloc] initWithResources:dir];
        settings(host,NO,YES);
        observe(host,InputIdle); observe(host,InputRead);
        waitCode(host,@"device",@"test USB");
        assert(!atomic_load(&calls) && !atomic_load(&prepares));
        // Already attached at login, even without opening the settings window.
        settings(host,YES,NO);
        observe(host,InputRead);
        waitCode(host,@"control",@"READY");
        for (int i=0; i<20; ++i) observe(host,InputRead);
        assert(!atomic_load(&calls) && atomic_load(&prepares)==1);
        atomic_store(&lost,true);
        observe(host,InputRead);
        waitCode(host,@"control",@"READY");
        assert(atomic_load(&prepares)==2);
        atomic_store(&connected,false);
        observe(host,InputIdle);
        waitCode(host,@"control",@"");
        atomic_store(&fail,true);
        atomic_store(&connected,true);
        observe(host,InputIdle);
        waitCode(host,@"control",@"USB");
        assert([[host snapshot][@"micText"] isEqual:@"USB"]);
        assert(atomic_load(&closes)==1);
        atomic_store(&fail,false);
        waitCode(host,@"control",@"READY");
        assert(atomic_load(&prepares)==4 && !atomic_load(&calls));
        // A disconnect in the middle of a retry cancels the old attempt.
        atomic_store(&hold,true);
        atomic_store(&lost,true);
        observe(host,InputIdle);
        waitCode(host,@"control",@"PREPARING");
        atomic_store(&connected,false);
        observe(host,InputIdle);
        atomic_store(&hold,false);
        // Reconnect with an already-busy input. Do not briefly expose Idle
        // to the real observer timer between reconnect and the first read.
        atomic_store(&reading,InputRead);
        atomic_store(&connected,true);
        settings(host,YES,YES);
        observe(host,InputRead);
        waitCode(host,@"control",@"READY");
        assert(atomic_load(&closes)==2 && !atomic_load(&calls));
        assert(![[host snapshot][@"micBusy"] boolValue]);
        [host suspend:@NO];
        assert(![[host snapshot][@"control"] length] && atomic_load(&closes)==3);
        settings(host,YES,NO);
        observe(host,InputRead);
        waitCode(host,@"control",@"READY");
        assert(!atomic_load(&calls)); // no unexpected capture on wake
        start(host);
        settings(host,YES,NO);
        observe(host,InputRead);
        assert([[host snapshot][@"micBusy"] boolValue]);
        observe(host,InputIdle);
        waitCode(host,@"mic",@"IDLE");
        start(host);
        atomic_store(&awake,false);
        observe(host,InputRead);
        waitCode(host,@"mic",@"IDLE");
        atomic_store(&awake,true);
        observe(host,InputRead);
        assert(atomic_load(&calls)==2);
        start(host);
        [host command:@{@"key":@"endMic"}];
        waitCode(host,@"mic",@"IDLE");
        observe(host,InputRead);
        assert(atomic_load(&calls)==3);
        start(host);
        settings(host,NO,YES);
        waitCode(host,@"mic",@"IDLE");
        observe(host,InputRead);
        // Stale UI actions cannot start a microphone, even with an active
        // USB client and an otherwise valid request.
        for (NSInteger mode=MicSimulation; mode<=MicLive; ++mode)
            [host command:@{@"key":@"mic",@"mode":@(mode),@"level":@(-22)}];
        assert(![[host snapshot][@"micBusy"] boolValue]);
        settings(host,NO,NO);
        waitCode(host,@"mic",@"IDLE");
        assert(atomic_load(&calls)==4);
        settings(host,NO,YES);
        NSDictionary *swap = @{@"key":@"side",@"value":@1,@"level":@(-22)};
        NSDictionary *reset = @{@"key":@"side",@"value":@0,@"level":@(-22)};
        [host command:@{@"key":@"side",@"value":@2,@"level":@(-22)}];
        [host command:swap];
        waitCode(host,@"busy",@"");
        assert([[host snapshot][@"tabletRight"] boolValue] && [[host snapshot][@"sideVersion"] intValue]==1);
        assert([[host snapshot][@"splitMS"] intValue]==76 && atomic_load(&sideWrites)==1);
        [host command:@{@"key":@"verify",@"level":@(-22)}];
        waitCode(host,@"busy",@"");
        assert(atomic_load(&verified)==1);
        atomic_store(&denySide,true);
        [host command:reset];
        waitCode(host,@"busy",@"");
        assert([[host snapshot][@"message"] isEqual:@"denied"]);
        assert([[host snapshot][@"tabletRight"] boolValue] && [[host snapshot][@"sideVersion"] intValue]==1);
        atomic_store(&denySide,false);
        [host command:@{@"key":@"measure",@"uid":@"external",@"level":@(-22)}];
        waitCode(host,@"busy",@"");
        assert(!atomic_load(&writes) && ![host snapshot][@"inputs"]);
        assert(![host snapshot][@"suggestion"] && ![host snapshot][@"result"]);
        assert([[host snapshot][@"message"] isEqual:@"denied"]);
        assert([[host snapshot][@"splitMS"] intValue]==76);
        [host command:@{@"key":@"apply",@"value":@(-47),@"level":@(-22)}];
        waitCode(host,@"busy",@"");
        assert(atomic_load(&writes)==1);
        settings(host,YES,YES);
        start(host);
        [host command:reset];
        assert(atomic_load(&sideWrites)==1 && [[host snapshot][@"sideVersion"] intValue]==1);
        assert([[host snapshot][@"message"] containsString:@"麦克风"]);
        [host suspend:@YES];
        assert(![[host snapshot][@"micBusy"] boolValue]);
        assert(![[host snapshot][@"control"] length]);
        // A missing aggregate must not make the switch create or select one.
        atomic_store(&savedLayout,0);
        host = [[DPTSoundHost alloc] initWithResources:dir];
        [host configure:@{@"enabled":@YES,@"visible":@YES,@"tabletRight":@YES}];
        [host command:@{@"key":@"add",@"level":@(-22)}]; // mock, does not create devices
        waitCode(host,@"busy",@"");
        assert([[host snapshot][@"tabletRight"] boolValue] && ![host snapshot][@"splitMS"]);
        [host command:reset];
        waitCode(host,@"busy",@"");
        assert(![[host snapshot][@"tabletRight"] boolValue] && [[host snapshot][@"sideVersion"] intValue]==1);
        assert(!atomic_load(&savedLayout) && atomic_load(&sideWrites)==1);
        [host suspend:@YES];
        assert([fm removeItemAtPath:dir error:NULL]);
        puts("Host: auto-only, page hide, stop, lock, opt out, retired commands, stereo swap, manual sync and quit OK");
    }
}
