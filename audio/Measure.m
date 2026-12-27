#import "Measure.h"
#import "mic/Input.h"
#import <AVFoundation/AVFoundation.h>
#include <unistd.h>

typedef struct {
    AudioUnit unit;
    float *samples;
    UInt32 capacity;
    atomic_uint written;
    atomic_bool failed;
    PreviewState *state;
} Measurement;

// Real time: one bounded write, no locks, allocation, file I/O or Objective-C.
static OSStatus takeInput(void *context, AudioUnitRenderActionFlags *flags, const AudioTimeStamp *stamp,
                          UInt32 bus, UInt32 frames, AudioBufferList *unused) {
    (void)unused;
    Measurement *m = context;
    UInt32 pos = atomic_load(&m->written);
    if (atomic_load(&m->state->cancelled) || atomic_load(&m->failed)) return noErr;
    if (frames > m->capacity - pos) {
        atomic_store(&m->failed, true);
        atomic_store(&m->state->cancelled, true);
        return noErr;
    }
    AudioBufferList data = { .mNumberBuffers = 1, .mBuffers = {
        {.mNumberChannels = 1, .mDataByteSize = frames * sizeof(float), .mData = m->samples + pos}
    }};
    OSStatus rc = AudioUnitRender(m->unit, flags, stamp, bus, frames, &data);
    if (rc || data.mBuffers[0].mDataByteSize != frames * sizeof(float) ||
        data.mBuffers[0].mData != m->samples + pos) {
        atomic_store(&m->failed, true);
        atomic_store(&m->state->cancelled, true);
        return noErr;
    }
    atomic_store(&m->written, pos + frames);
    return noErr;
}

static BOOL permitted(PreviewState *state) {
    if ([AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio] == AVAuthorizationStatusNotDetermined) {
        dispatch_semaphore_t sem = dispatch_semaphore_create(0);
        [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL granted) {
            (void)granted;
            dispatch_semaphore_signal(sem);
        }];
        while (!atomic_load(&state->cancelled) &&
               dispatch_semaphore_wait(sem, dispatch_time(DISPATCH_TIME_NOW, 100*NSEC_PER_MSEC))) {}
    }
    return [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio] == AVAuthorizationStatusAuthorized;
}

static BOOL selected(AudioUnit unit, Device device, NSString *uid) {
    Device current = 0;
    UInt32 bytes = sizeof current;
    return !AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global,
                                 0, &current, &bytes) && current == device && validMeasurementInput(device, uid);
}

static OSStatus configure(Measurement *m, Device d, double hz) {
    AudioComponentDescription desc = {kAudioUnitType_Output, kAudioUnitSubType_HALOutput,
                                      kAudioUnitManufacturer_Apple, 0, 0};
    AudioComponent component = AudioComponentFindNext(NULL, &desc);
    OSStatus rc = component ? AudioComponentInstanceNew(component, &m->unit) : kAudio_ParamError;
    UInt32 on = 1, off = 0;
    if (!rc) rc = AudioUnitSetProperty(m->unit, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Input,
                                        1, &on, sizeof on);
    if (!rc) rc = AudioUnitSetProperty(m->unit, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Output,
                                        0, &off, sizeof off);
    if (!rc) rc = AudioUnitSetProperty(m->unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global,
                                        0, &d, sizeof d);
    AudioStreamBasicDescription format = {hz, kAudioFormatLinearPCM,
        kAudioFormatFlagsNativeFloatPacked | kAudioFormatFlagIsNonInterleaved, 4, 1, 4, 1, 32, 0};
    if (!rc) rc = AudioUnitSetProperty(m->unit, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Output,
                                        1, &format, sizeof format);
    AURenderCallbackStruct callback = {takeInput, m};
    if (!rc) rc = AudioUnitSetProperty(m->unit, kAudioOutputUnitProperty_SetInputCallback, kAudioUnitScope_Global,
                                        0, &callback, sizeof callback);
    if (!rc) rc = AudioUnitInitialize(m->unit);
    return rc;
}

static NSString *observeProbes(NSString *uid, Device device, NSString *pair, float level,
                        PreviewState *state, PreviewProgress progress, Alignment *answer) {
    double hz = rate(device);
    if (!isfinite(hz) || hz < 12000 || hz > 192000) return @"测量麦克风采样率不受支持，请换一个输入。";
    Measurement m = {.capacity = (UInt32)(hz * 7), .state = state};
    size_t bytes = m.capacity * sizeof(float);
    m.samples = calloc(m.capacity, sizeof(float));
    if (!m.samples) return @"无法分配测量缓冲区。";
    NSString *error = nil;
    @try {
        @try {
            OSStatus rc = configure(&m, device, hz);
            if (rc || !selected(m.unit, device, uid) || !sessionUnlocked() || hz != rate(device))
                return @"无法打开指定的独立麦克风。请确认连接和采样率。";
            if (atomic_load(&state->cancelled)) return nil;
            progress(@"正在测量 · 请保持安静，等待两边各响四声");
            if (AudioOutputUnitStart(m.unit)) return @"麦克风未启动。请检查权限和连接。";
            for (int i = 0; i < 130 && atomic_load(&m.written) < hz * .12 &&
                    !atomic_load(&state->cancelled); ++i) usleep(10000);
            if (atomic_load(&state->cancelled)) return nil;
            if (atomic_load(&m.written) < hz * .12 || !selected(m.unit, device, uid))
                return @"未收到指定麦克风的输入。请检查外接设备。";
            if (!playAlignmentSignals(pair, level, state, &error) && !error) error = @"测量音播放未完成。";
            for (int i = 0; !error && i < 35 && !atomic_load(&state->cancelled); ++i) usleep(10000);
            if (!selected(m.unit, device, uid) || rate(device) != hz) error = @"输入已更换，已放弃本次测量。";
        } @finally {
            if (m.unit) {
                AudioOutputUnitStop(m.unit);
                AudioUnitUninitialize(m.unit);
                AudioComponentInstanceDispose(m.unit);
            }
        }
        if (atomic_load(&m.failed)) return @"麦克风输入中断或超时，请重试。";
        if (error || atomic_load(&state->cancelled)) return error;
        progress(@"已关闭麦克风 · 正在比较四组到达时间");
        switch (compareProbes(m.samples, atomic_load(&m.written), hz, answer)) {
            case Aligned: return nil;
            case NoSignal: return @"没有听清两边。请检查静音和摆放，适当提高试听音量。";
            case ClippedSignal: return @"输入失真。请降低试听音量，或将麦克风稍微移远。";
            case BeyondLimit: return @"测得的时差超过 200 毫秒，请检查设备和播放链路。";
            case InconsistentSignal: return @"多次测量结果不一致。请固定麦克风并在安静环境重试。";
        }
    } @finally {
        memset_s(m.samples, bytes, 0, bytes);
        free(m.samples);
    }
}

NSString *measureSpeakers(NSString *inputUID, float level, PreviewState *state,
                          PreviewProgress progress, Alignment *answer) {
    Device input = byUID(inputUID);
    if (!validMeasurementInput(input, inputUID)) return @"请选择已连接的独立测量麦克风。";
    progress(@"等待麦克风权限 · 仅在本机测时差，不保存录音");
    if (!permitted(state)) return @"请在「系统设置 → 隐私与安全性 → 麦克风」允许 Mipad DP Touch。";
    if (atomic_load(&state->cancelled)) return nil;
    if (!validMeasurementInput(input, inputUID) || !sessionUnlocked()) return @"输入或会话已改变，请重新选择。";
    // Compare devices, not their positions. This temporary zero-offset pair
    // always feeds the tablet with the first sweep and the Mac with the second.
    NSString *pair = [pairUID(Split) stringByAppendingFormat:@".preview.%@", NSUUID.UUID.UUIDString];
    NSString *error = nil;
    if (!preparePair(Split, pair, &error)) return error ?: @"无法准备左右声道。";
    @try {
        int offset;
        if (!verifyChannelMap(Split, pair, &error) || !readPairTiming(Split, pair, &offset) || offset)
            error = @"未能确认临时组合的左右声道和零补偿，已取消。";
        else if (!atomic_load(&state->cancelled))
            error = observeProbes(inputUID, input, pair, level, state, progress, answer);
    } @finally {
        removePair(Split, pair, &error);
    }
    return error;
}
