#import "Preview.h"
#ifdef DPT_TEST_ALIGNMENT
#include "Alignment.h"
#endif
#import <AVFoundation/AVFoundation.h>
#include <math.h>
#include <unistd.h>

// The probes are generated locally, never derived from a recording.
// The only data handed to the real-time thread is immutable stereo float PCM.
enum { Hz = 48000, Gap = Hz * 3 / 10, Intro = Hz * 3 / 10, Tail = Hz / 4, Period = 38400, Burst = 1440, Lead = 7200, Beats = 15 };
typedef struct {
    const float *channels[2];
    UInt32 count;
    atomic_uint frames;
    PreviewState *timing;
    int offset;
    BOOL tabletRight;
} Engine;

@interface Program : NSObject
@property(nonatomic, strong) NSMutableData *left, *right;
@property(nonatomic, strong) NSMutableArray<NSString *> *labels;
@property(nonatomic, strong) NSMutableArray<NSNumber *> *starts;
@property(nonatomic) BOOL spoken, pulses;
@end
@implementation Program
@end

// AVSpeechSynthesizer uses the installed system voice. Some macOS versions
// signal the end with a single empty frame instead of a zero-length buffer.
static NSData *speak(NSString *text, PreviewState *state) {
    AVSpeechSynthesisVoice *voice = [AVSpeechSynthesisVoice voiceWithLanguage:@"zh-CN"];
    if (!voice || atomic_load(&state->cancelled)) return nil;
    AVSpeechUtterance *words = [AVSpeechUtterance speechUtteranceWithString:text];
    words.voice = voice;
    words.rate = 0.48f;
    NSMutableData *samples = [NSMutableData data];
    __block double hz = 0;
    __block BOOL invalid = NO;
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    AVSpeechSynthesizer *synth = [[AVSpeechSynthesizer alloc] init];
    [synth writeUtterance:words toBufferCallback:^(AVAudioBuffer *part) {
        if (![part isKindOfClass:[AVAudioPCMBuffer class]]) {
            invalid = YES;
            dispatch_semaphore_signal(done);
            return;
        }
        AVAudioPCMBuffer *pcm = (AVAudioPCMBuffer *)part;
        if (pcm.frameLength <= 1) {
            dispatch_semaphore_signal(done);
        } else if (!pcm.floatChannelData || !pcm.format.channelCount ||
                   pcm.format.isInterleaved || samples.length > 4 * Hz * sizeof(float) ||
                   (hz && hz != pcm.format.sampleRate)) {
            invalid = YES;
        } else {
            hz = pcm.format.sampleRate;
            [samples appendBytes:pcm.floatChannelData[0] length:pcm.frameLength * sizeof(float)];
        }
    }];
    for (int i = 0; ; i++) {
        if (!dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 25000000))) break;
        if (i >= 100 || atomic_load(&state->cancelled)) {
            [synth stopSpeakingAtBoundary:AVSpeechBoundaryImmediate];
            return nil;
        }
    }
    const float *src = samples.bytes;
    NSUInteger n = samples.length / sizeof(float);
    if (invalid || hz < 8000 || hz > 96000 || n < hz * .12 || n > hz * 4) return nil;
    float peak = 0;
    for (NSUInteger i = 0; i < n; ++i) peak = fmaxf(peak, fabsf(src[i]));
    if (peak < .0001f || !isfinite(peak)) return nil;
    NSUInteger count = (NSUInteger)((n - 1) * Hz / hz);
    NSMutableData *result = [NSMutableData dataWithLength:count * sizeof(float)];
    float *dst = result.mutableBytes;
    for (NSUInteger i = 0; i < count; ++i) {
        double position = i * hz / Hz;
        NSUInteger k = (NSUInteger)position;
        double v = src[k] + (src[k + 1] - src[k]) * (position - k);
        double edge = fmin(1., fmin(i, count - 1 - i) / 240.);
        dst[i] = isfinite(v) ? (float)(edge * v / peak) : 0;
    }
    return result;
}

static NSData *beep(int frequency) {
    int n = Hz * 3 / 4;
    NSMutableData *samples = [NSMutableData dataWithLength:n * sizeof(float)];
    float *dst = samples.mutableBytes;
    for (int i = 0; i < n; ++i) {
        double ramp = fmin(1., fmin(i, n - i - 1) / 1200.);
        dst[i] = (float)(.5 * ramp * sin(2 * M_PI * frequency * i / Hz));
    }
    return samples;
}

static Program *sequence(Playback mode, float levelDB, PreviewState *state, BOOL allowSpeech) {
    Program *p = [Program new];
    p.left = [NSMutableData dataWithLength:Intro * sizeof(float)];
    p.right = [NSMutableData dataWithLength:Intro * sizeof(float)];
    p.labels = [NSMutableArray array];
    p.starts = [NSMutableArray array];
    p.spoken = allowSpeech;
    NSArray *phrases, *names;
    if (mode == SplitTabletRight) {
        phrases = @[@"左边，电脑。", @"右边，平板。", @"两边一起。"];
        names = @[@"左边 · Mac mini", @"右边 · 平板", @"两边一起"];
    } else if (mode == Split) {
        phrases = @[@"左边，平板。", @"右边，电脑。", @"两边一起。"];
        names = @[@"左边 · 平板", @"右边 · Mac mini", @"两边一起"];
    } else if (mode == Together) {
        phrases = @[@"平板和电脑，同时播放。"];
        names = @[@"两边同时播放"];
    } else if (mode == Tablet) {
        phrases = @[@"这里是平板扬声器。"];
        names = @[@"仅平板"];
    } else {
        phrases = @[@"这里是电脑扬声器。"];
        names = @[@"仅 Mac mini"];
    }
    float gain = powf(10.f, fminf(-6, fmaxf(-42, levelDB)) / 20.f);
    for (NSUInteger i = 0; i < phrases.count; ++i) {
        if (atomic_load(&state->cancelled)) return nil;
        NSData *clip = p.spoken ? speak(phrases[i], state) : nil;
        if (!clip) {
            p.spoken = NO;
            clip = beep(i == 1 ? 1100 : 780);
        }
        NSUInteger begin = p.left.length / sizeof(float), count = clip.length / sizeof(float);
        [p.starts addObject:@(begin)];
        [p.labels addObject:names[i]];
        NSUInteger pad = i + 1 == phrases.count ? Tail : Gap;
        [p.left increaseLengthBy:(count + pad) * sizeof(float)];
        [p.right increaseLengthBy:(count + pad) * sizeof(float)];
        float *left = p.left.mutableBytes, *right = p.right.mutableBytes;
        const float *src = clip.bytes;
        for (NSUInteger j = 0; j < count; ++j) {
            float v = src[j] * gain;
            if (!isSplit(mode) || i != 1) left[begin + j] = v;
            if (!isSplit(mode) || i != 0) right[begin + j] = v;
        }
    }
    return p;
}

// All calibration signals are synthesised in memory. Latch one offset per
// pulse so dragging the control never cuts an impulse in half or repeats it.
static Program *pulses(float levelDB) {
    Program *p = [Program new];
    p.left = [NSMutableData dataWithLength:Burst * sizeof(float)];
    p.right = p.left;
    p.pulses = YES;
    float *dst = p.left.mutableBytes;
    float gain = powf(10.f, fminf(-6, fmaxf(-42, levelDB)) / 20.f);
    for (int n = 0; n < Burst; ++n) {
        double t = (double)n / Hz;
        double window = fmin(1., n / 48.) * exp(-150. * t) * fmin(1., (Burst - n - 1) / 96.);
        dst[n] = (float)(gain * window * (.65 * sin(2 * M_PI * 930. * t) + .35 * sin(2 * M_PI * 2050. * t)));
    }
    return p;
}

static void pulseBlock(Engine *e, UInt32 base, UInt32 frames, float *left, float *right) {
    for (UInt32 j = 0; j < frames; ++j) {
        int point = (int)((base + j) % Period);
        if (!point) {
            int delta = atomic_load(&e->timing->offsetMS);
            e->offset = MAX(-DelayLimit, MIN(DelayLimit, delta)) * FramesPerMS;
            // Positive delay belongs to the Mac even if it is on the left.
            if (e->tabletRight) e->offset = -e->offset;
        }
        int l = point - Lead - MAX(-e->offset, 0);
        int r = point - Lead - MAX(e->offset, 0);
        left[j] = l >= 0 && l < Burst ? e->channels[0][l] : 0;
        right[j] = r >= 0 && r < Burst ? e->channels[1][r] : 0;
    }
}

static OSStatus render(void *ref, AudioUnitRenderActionFlags *flags, const AudioTimeStamp *time,
                       UInt32 bus, UInt32 frames, AudioBufferList *out) {
    (void)flags; (void)time; (void)bus;
    if (!out || out->mNumberBuffers != 2) return kAudio_ParamError;
    Engine *engine = ref;
    UInt32 base = atomic_load(&engine->frames);
    UInt32 take = base < engine->count ? MIN(frames, engine->count - base) : 0;
    for (int ch = 0; ch < 2; ++ch) {
        AudioBuffer b = out->mBuffers[ch];
        float *samples = b.mData;
        if (!samples || b.mNumberChannels != 1 || b.mDataByteSize < frames * sizeof(float))
            return kAudio_ParamError;
        if (take && !engine->timing) memcpy(samples, engine->channels[ch] + base, take * sizeof(float));
        memset(samples + take, 0, (frames - take) * sizeof(float));
    }
    if (engine->timing) pulseBlock(engine, base, take, out->mBuffers[0].mData, out->mBuffers[1].mData);
    atomic_store(&engine->frames, base + take);
    return noErr;
}

static BOOL runUnit(Playback mode, NSString *uid, Program *program, PreviewState *state,
                    PreviewProgress progress, BOOL useDefault, NSString **error) {
    Device dev = byUID(uid);
    if (!dev || rate(dev) != Hz || (useDefault && dev != currentOutput())) {
        if (error) *error = @"输出设备已改变或不支持 48 kHz。";
        return NO;
    }
    AudioComponentDescription spec = { kAudioUnitType_Output,
        useDefault ? kAudioUnitSubType_DefaultOutput : kAudioUnitSubType_HALOutput,
        kAudioUnitManufacturer_Apple, 0, 0 };
    AudioComponent component = AudioComponentFindNext(NULL, &spec);
    AudioUnit unit = NULL;
    OSStatus rc = component ? AudioComponentInstanceNew(component, &unit) : kAudio_ParamError;
    Engine engine = {.channels = {program.left.bytes, program.right.bytes},
                     .count = (UInt32)(program.left.length / sizeof(float))};
    if (program.pulses) {
        engine.timing = state;
        engine.tabletRight = mode == SplitTabletRight;
        engine.count = Period * Beats;
    }
    AURenderCallbackStruct cb = { render, &engine };
    AudioStreamBasicDescription fmt = { Hz, kAudioFormatLinearPCM,
        kAudioFormatFlagsNativeFloatPacked | kAudioFormatFlagIsNonInterleaved, 4, 1, 4, 2, 32, 0 };
    if (!rc && !useDefault) rc = AudioUnitSetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
                                                    kAudioUnitScope_Global, 0, &dev, sizeof dev);
    if (!rc) rc = AudioUnitSetProperty(unit, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input,
                                       0, &fmt, sizeof fmt);
    if (!rc) rc = AudioUnitSetProperty(unit, kAudioUnitProperty_SetRenderCallback, kAudioUnitScope_Input,
                                       0, &cb, sizeof cb);
    if (!rc) rc = AudioUnitInitialize(unit);
    Device active = 0;
    UInt32 size = sizeof active;
    if (!rc) rc = AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global,
                                       0, &active, &size);
    if (!rc && active != dev) rc = kAudio_ParamError;
    SInt32 map[4] = {0};
    size = sizeof map;
    if (!rc) rc = AudioUnitGetProperty(unit, kAudioOutputUnitProperty_ChannelMap, kAudioUnitScope_Output,
                                       0, map, &size);
    const SInt32 padLeft[] = {-1, 1, 0, -1}, padRight[] = {0, -1, -1, 1}, both[] = {0, 1};
    const SInt32 *expected = mode == SplitTabletRight ? padRight : mode == Split ? padLeft : both;
    UInt32 expectedSize = isSplit(mode) ? sizeof padLeft : sizeof both;
    if (!rc && (size != expectedSize || memcmp(map, expected, expectedSize))) rc = kAudio_ParamError;
    if (!rc && ![deviceUID(dev) isEqual:uid]) rc = kAudio_ParamError;
    if (!rc && program && state && !atomic_load(&state->cancelled)) {
        rc = AudioOutputUnitStart(unit);
        NSUInteger next = 0;
        int limit = (int)(engine.count / (Hz / 50)) + 100;
        while (!rc && limit-- > 0 && !atomic_load(&state->cancelled)) {
            UInt32 n = atomic_load(&engine.frames);
            if (n >= engine.count) break;
            if (next < program.starts.count && n >= program.starts[next].unsignedIntValue) {
                if (progress) progress(program.labels[next]);
                ++next;
            }
            usleep(20000);
            if (useDefault && currentOutput() != dev) break;
            if (limit % 10 == 0 && ![deviceUID(dev) isEqual:uid]) break;
        }
        AudioOutputUnitStop(unit);
    }
    if (unit) {
        AudioUnitUninitialize(unit);
        AudioComponentInstanceDispose(unit);
    }
    if (state && atomic_load(&state->cancelled)) return YES;
    if (rc || (program && atomic_load(&engine.frames) < engine.count)) {
        if (error) *error = [NSString stringWithFormat:@"声道检查或试听未完成（%d）。", rc];
        return NO;
    }
    return YES;
}

BOOL previewOutput(Playback mode, NSString *uid, float levelDB, PreviewState *state,
                   PreviewProgress progress, NSString **error) {
    Program *p = state->pulses ? pulses(levelDB) : sequence(mode, levelDB, state, YES);
    if (!p) return NO;
    return runUnit(mode, uid, p, state, progress, NO, error);
}

BOOL verifyChannelMap(Playback mode, NSString *uid, NSString **error) {
    return runUnit(mode, uid, nil, NULL, nil, NO, error);
}

#ifdef DPT_TEST_ALIGNMENT
BOOL playAlignmentSignals(NSString *uid, float levelDB, PreviewState *state, NSString **error) {
    Program *p = [Program new];
    p.left = [NSMutableData dataWithLength:sizeof(float)*ProbeFrames];
    p.right = [NSMutableData dataWithLength:sizeof(float)*ProbeFrames];
    makeProbes(p.left.mutableBytes, p.right.mutableBytes, levelDB);
    return runUnit(Split, uid, p, state, nil, NO, error);
}
#endif

BOOL toneCheck(Playback mode, NSString *uid, NSString **error) {
    PreviewState state = {0};
    Program *p = sequence(mode, -26, &state, NO);
    return runUnit(mode, uid, p, &state, nil, YES, error);
}

static BOOL verifySideSamples(Playback mode, BOOL requireSpeech) {
    PreviewState state = {0};
    Program *p = sequence(mode, -20, &state, requireSpeech);
    if (!p || p.spoken != requireSpeech || p.starts.count != 3 || p.left.length != p.right.length) return NO;
    if (![p.labels[0] isEqual:mode == Split ? @"左边 · 平板" : @"左边 · Mac mini"] ||
        ![p.labels[1] isEqual:mode == Split ? @"右边 · Mac mini" : @"右边 · 平板"]) return NO;
    const float *l = p.left.bytes, *r = p.right.bytes;
    NSUInteger n = p.left.length / sizeof(float);
    double power[3] = {0};
    for (NSUInteger i = 0; i < n; ++i) {
        int part = i < p.starts[1].unsignedIntValue ? 0 : i < p.starts[2].unsignedIntValue ? 1 : 2;
        if ((part == 0 && r[i] != 0) || (part == 1 && l[i] != 0) || (part == 2 && l[i] != r[i]) ||
            !isfinite(l[i] + r[i]) || fabsf(l[i]) > .10001f || fabsf(r[i]) > .10001f) return NO;
        power[part] += l[i] * l[i] + r[i] * r[i];
    }
    return power[0] > 1 && power[1] > 1 && power[2] > 1;
}

BOOL verifyPreviewSamples(BOOL requireSpeech) {
    return verifySideSamples(Split, requireSpeech) && verifySideSamples(SplitTabletRight, requireSpeech);
}

static BOOL verifySideTiming(BOOL reversed) {
    Program *p = pulses(-18);
    PreviewState state = { .pulses = YES };
    Engine e = { .channels = {p.left.bytes, p.right.bytes}, .timing = &state, .tabletRight = reversed };
    float l[257], r[257];
    const int offsets[] = {-200, -71, -1, 0, 1, 38, 200};
    for (NSUInteger test = 0; test < sizeof offsets / sizeof offsets[0]; ++test) {
        atomic_store(&state.offsetMS, offsets[test]);
        int firstL = -1, firstR = -1;
        for (int j = 0; j < Period; j += 257) {
            int count = MIN(257, Period - j);
            pulseBlock(&e, j, count, l, r);
            for (int i = 0; i < count; ++i) {
                if (!isfinite(l[i] + r[i]) || fabsf(l[i]) > 0.126f || fabsf(r[i]) > 0.126f) return NO;
                if (firstL < 0 && l[i] != 0) firstL = j + i;
                if (firstR < 0 && r[i] != 0) firstR = j + i;
            }
        }
        int macMinusPad = reversed ? firstL - firstR : firstR - firstL;
        if (firstL < Lead || firstR < Lead || macMinusPad != offsets[test] * FramesPerMS) return NO;
    }
    return YES;
}

BOOL verifyPulseTiming(void) {
    return verifySideTiming(NO) && verifySideTiming(YES);
}
