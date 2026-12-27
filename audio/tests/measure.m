// Route the real measurement callback through a deterministic in-memory input.
// Neither an audio device nor a microphone permission prompt is used.
#import "Measure.h"
#import "mic/Input.h"
#import <AVFoundation/AVFoundation.h>
#include <assert.h>

enum Test { Good, Refused, Locked, Changed, BadTiming, Cancelled, DataError, Overflow };
static enum Test test;
static int pairs, units, starts, plays, permissions, delay;
static Device bound;
static AURenderCallbackStruct callback;
static float left[ProbeFrames], right[ProbeFrames], samples[ProbeFrames];
static const float *packet;

@interface TestPermission : NSObject
@end
@implementation TestPermission
+ (AVAuthorizationStatus)authorizationStatusForMediaType:(AVMediaType)type {
    assert([type isEqual:AVMediaTypeAudio]);
    permissions++;
    return test == Refused ? AVAuthorizationStatusDenied : AVAuthorizationStatusAuthorized;
}
+ (void)requestAccessForMediaType:(AVMediaType)t completionHandler:(void (^)(BOOL))handler {
    (void)t; (void)handler; abort();
}
@end

static OSStatus setProp(AudioUnitPropertyID key, AudioUnitScope scope, UInt32 element, const void *p, UInt32 n) {
    if (key == kAudioOutputUnitProperty_EnableIO) {
        assert(n == sizeof(UInt32));
        assert((scope == kAudioUnitScope_Input && element == 1 && *(UInt32 *)p == 1) ||
               (scope == kAudioUnitScope_Output && element == 0 && *(UInt32 *)p == 0));
    } else if (key == kAudioOutputUnitProperty_CurrentDevice) {
        assert(n == sizeof(Device) && scope == kAudioUnitScope_Global && !element);
        bound = *(Device *)p;
    } else if (key == kAudioUnitProperty_StreamFormat) {
        const AudioStreamBasicDescription *fmt = p;
        assert(n == sizeof *fmt && fmt->mChannelsPerFrame == 1 && fmt->mSampleRate == 48000);
        assert(element == 1 && scope == kAudioUnitScope_Output);
    } else {
        assert(key == kAudioOutputUnitProperty_SetInputCallback && n == sizeof callback);
        callback = *(AURenderCallbackStruct *)p;
    }
    return noErr;
}
static OSStatus render(UInt32 frames, AudioBufferList *data) {
    if (test == DataError) return kAudio_ParamError;
    assert(data->mNumberBuffers == 1 && data->mBuffers[0].mDataByteSize == frames * sizeof(float));
    memcpy(data->mBuffers[0].mData, packet, frames * sizeof(float));
    return noErr;
}
static void deliver(const float *input, UInt32 frames) {
    packet = input;
    AudioUnitRenderActionFlags flags = 0;
    AudioTimeStamp time = {0};
    assert(callback.inputProc(callback.inputProcRefCon, &flags, &time, 1, frames, NULL) == noErr);
}
static OSStatus begin(void) {
    assert(bound == 19 && pairs == 1 && units == 1);
    starts++;
    memset(samples, 0, sizeof samples);
    deliver(samples, 6000);
    return noErr;
}
static OSStatus testComponent(AudioComponent desc, AudioUnit *unit) {
    assert(desc && !units);
    ++units;
    *unit = (AudioUnit)&units;
    return noErr;
}
// Shadow only the external APIs in this test translation unit.
#define AVCaptureDevice TestPermission
#define AudioComponentFindNext(a,b) ((AudioComponent)(b))
#define AudioComponentInstanceNew testComponent
#define AudioUnitSetProperty(unit,key,s,e,v,b) setProp(key,s,e,v,b)
#define AudioUnitGetProperty(unit,key,s,e,v,b) ((void)(unit), (void)(b), *(v) = bound, noErr)
#define AudioUnitInitialize(unit) noErr
#define AudioOutputUnitStart(unit) begin()
#define AudioUnitRender(u,f,t,b,n,data) ((void)(u),(void)(f),(void)(t),(void)(b),render(n,data))
#define AudioOutputUnitStop(unit) ((void)(unit))
#define AudioUnitUninitialize(unit) ((void)(unit))
#define AudioComponentInstanceDispose(unit) ((void)(unit), --units)
#import "../Measure.m"

Device byUID(NSString *uid) { return [uid isEqual:@"independent"] ? 19 : 0; }
BOOL validMeasurementInput(Device d, NSString *uid) { return d && d == byUID(uid); }
BOOL sessionUnlocked(void) { return test != Locked; }
double rate(Device d) { assert(d == 19); return 48000; }
NSString *pairUID(Playback m) { assert(m == Split); return @"split"; }
Device preparePair(Playback m, NSString *uid, NSString **error) {
    (void)error;
    assert(m == Split && [uid hasPrefix:@"split.preview."] && !pairs);
    ++pairs; return 21;
}
BOOL verifyChannelMap(Playback m, NSString *uid, NSString **error) {
    (void)error;
    return m == Split && [uid hasPrefix:@"split.preview."];
}
BOOL readPairTiming(Playback m, NSString *uid, int *ms) {
    *ms = test == BadTiming ? 76 : 0;
    return verifyChannelMap(m, uid, NULL);
}
BOOL removePair(Playback m, NSString *uid, NSString **error) {
    assert(!units && pairs == 1 && verifyChannelMap(m, uid, error));
    --pairs; return YES;
}
BOOL playAlignmentSignals(NSString *uid, float db, PreviewState *s, NSString **error) {
    assert([uid hasPrefix:@"split.preview."] && db == -22 && !*error && bound == 19);
    ++plays;
    if (test == Cancelled) { atomic_store(&s->cancelled, true); return YES; }
    if (test == Overflow) { deliver(NULL, 7 * 48000 + 1); return YES; }
    makeProbes(left, right, db);
    for (int i=0; i<ProbeFrames; ++i) {
        int l = i - MAX(delay,0)*48, r = i + MIN(delay,0)*48;
        samples[i] = (l < 0 ? 0 : left[l]) + (r < 0 ? 0 : right[r]);
    }
    for (int pos=0; pos<ProbeFrames; pos+=512) deliver(samples+pos, MIN(512,ProbeFrames-pos));
    if (test == Changed) bound = 20;
    return YES;
}

static void run(enum Test scenario, NSString *uid, int expectedStarts, int expectedPlays) {
    test = scenario;
    permissions = plays = starts = bound = 0;
    PreviewState s = {0};
    Alignment a = {0};
    NSString *err = measureSpeakers(uid, -22, &s, ^(NSString *msg){assert(msg.length);}, &a);
    assert(!units && !pairs && starts == expectedStarts && plays == expectedPlays);
    if (!byUID(uid)) assert(!permissions);
    if (scenario == Good && byUID(uid)) assert(!err && a.pairs == 4 && a.offsetMS == delay);
    else assert((err.length || atomic_load(&s.cancelled)) && !a.pairs);
}
int main(void) {
    @autoreleasepool {
        run(Good, @"tablet", 0, 0);
        run(Refused, @"independent", 0, 0);
        run(Locked, @"independent", 0, 0);
        run(BadTiming, @"independent", 0, 0);
        run(DataError, @"independent", 1, 0);
        run(Overflow, @"independent", 1, 1);
        run(Cancelled, @"independent", 1, 1);
        run(Changed, @"independent", 1, 1);
        delay = 76; run(Good, @"independent", 1, 1);
        delay = -47; run(Good, @"independent", 1, 1);
        puts("Measurement: selected input, denial, lock, zero compensation, change, cancel, overflow, cleanup and signed estimates OK");
    }
}
