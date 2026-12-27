#import "Preview.h"
#include <unistd.h>

NSString *pairUID(Playback mode) {
    if (mode == Together) return @"io.inyvn.mipaddptouch.audio.together.v1";
    // Keep the original UID for existing system outputs and per-app routing.
    if (isSplit(mode)) return @"io.inyvn.mipaddptouch.audio.tablet-left.v1";
    return nil;
}

NSString *routeName(Playback mode) {
    switch (mode) {
        case Local: return @"Mac mini 扬声器";
        case Tablet: return @"平板扬声器";
        case Together: return @"平板 + Mac mini · 同时播放";
        case Split: return @"平板左 · Mac mini 右";
        case SplitTabletRight: return @"Mac mini 左 · 平板右";
    }
    return nil;
}

static BOOL refuse(NSString **error, NSString *reason) {
    if (error) *error = reason;
    return NO;
}

static BOOL isPreview(Playback mode, NSString *uid) {
    NSString *base = pairUID(mode);
    return base && [uid hasPrefix:[base stringByAppendingString:@".preview."]];
}

static BOOL ourName(Playback mode, NSString *uid) {
    NSString *base = pairUID(mode);
    return base && (isPreview(mode, uid) || [uid isEqual:base] || [uid hasPrefix:[base stringByAppendingString:@".check."]]);
}

static BOOL matches(Device d, NSString *uid, Playback mode) {
    if (!ourName(mode, uid) || ![deviceUID(d) isEqual:uid] ||
        scalar(d, kAudioObjectPropertyClass, GLOBAL) != kAudioAggregateDeviceClassID ||
        ![deviceName(d) isEqual:routeName(mode)]) return NO;
    NSDictionary *desc = objectProperty(d, kAudioAggregateDevicePropertyComposition);
    NSArray *subs = desc[@kAudioAggregateDeviceSubDeviceListKey];
    return [desc[@kAudioAggregateDeviceUIDKey] isEqual:uid] &&
           [desc[@kAudioAggregateDeviceIsPrivateKey] boolValue] == isPreview(mode, uid) &&
           [desc[@kAudioAggregateDeviceIsStackedKey] boolValue] == (mode == Together) &&
           ![desc[@kAudioAggregateDeviceTapListKey] count] && subs.count == 2 &&
           [subs[0][@kAudioSubDeviceUIDKey] isEqual:desc[@kAudioAggregateDeviceMainSubDeviceKey]] &&
           [subs[1][@kAudioSubDeviceDriftCompensationKey] boolValue];
}

static BOOL ready(Device d, NSString *uid, Playback mode, NSString *mac, NSString *pad) {
    if (!matches(d, uid, mode) || (!isPreview(mode, uid) && !selectableOutput(d)) || rate(d) != 48000) return NO;
    NSArray *members = objectProperty(d, kAudioAggregateDevicePropertyFullSubDeviceList);
    if (![members isEqual:@[mac, pad]]) return NO;
    NSArray *active = objectList(d, kAudioAggregateDevicePropertyActiveSubDeviceList, GLOBAL);
    if (active.count != 2 || ![deviceUID([active[0] unsignedIntValue]) isEqual:mac] ||
        ![deviceUID([active[1] unsignedIntValue]) isEqual:pad]) return NO;
    NSArray *streams = objectList(d, kAudioDevicePropertyStreams, OUTPUT);
    return mode == Together ? stereo48(d) : streams.count == 2 &&
           scalar([streams[0] unsignedIntValue], kAudioStreamPropertyStartingChannel, GLOBAL) == 1 &&
           scalar([streams[1] unsignedIntValue], kAudioStreamPropertyStartingChannel, GLOBAL) == 3;
}

static void stereoChannels(Playback mode, UInt32 lr[2]) {
    // Physical order and clock never change. Mac mini is 1/2, tablet 3/4.
    lr[0] = mode == Split ? 3 : 1;
    lr[1] = mode == SplitTabletRight ? 4 : 2;
}

static BOOL channelsMatch(Device d, Playback mode) {
    UInt32 lr[2] = {0}, bytes = sizeof lr;
    UInt32 expected[2];
    stereoChannels(mode, expected);
    return !readProperty(d, kAudioDevicePropertyPreferredChannelsForStereo, OUTPUT, &bytes, lr) &&
           bytes == sizeof lr && !memcmp(lr, expected, sizeof lr);
}

BOOL readSplitLayout(NSString *uid, Playback *layout) {
    Device d = byUID(uid);
    if (!d || !layout) return NO;
    Playback mode = splitLayout([deviceName(d) isEqual:routeName(SplitTabletRight)]);
    if (!matches(d, uid, mode) || !channelsMatch(d, mode)) return NO;
    *layout = mode;
    return YES;
}

static BOOL setChannels(Device d, Playback mode) {
    UInt32 lr[2];
    stereoChannels(mode, lr);
    AudioObjectPropertyAddress p = ADDRESS(kAudioDevicePropertyPreferredChannelsForStereo, OUTPUT);
    if (AudioObjectSetPropertyData(d, &p, 0, NULL, sizeof lr, lr)) return NO;
    for (int i = 0; i < 30; ++i) {
        if (channelsMatch(d, mode)) return YES;
        usleep(20000);
    }
    return NO;
}

static BOOL setName(Device d, Playback mode) {
    CFStringRef name = (__bridge CFStringRef)routeName(mode);
    AudioObjectPropertyAddress p = ADDRESS(kAudioObjectPropertyName, GLOBAL);
    if (AudioObjectSetPropertyData(d, &p, 0, NULL, sizeof name, &name)) return NO;
    for (int i = 0; i < 30; ++i) {
        if ([deviceName(d) isEqual:routeName(mode)]) return YES;
        usleep(20000);
    }
    return NO;
}

Device preparePair(Playback mode, NSString *uid, NSString **error) {
    if (!ourName(mode, uid)) return refuse(error, @"未知播放模式。");
    Device local = physicalDevice(Local), tablet = physicalDevice(Tablet);
    if (!local || !tablet) return refuse(error, @"请确认 Mac mini 和唯一的小米平板均已连接。");
    if (!stereo48(local) || !stereo48(tablet))
        return refuse(error, @"请在「音频 MIDI 设置」中将两个输出都设为 48 kHz 双声道。");
    NSString *mac = deviceUID(local), *pad = deviceUID(tablet);
    if (!mac.length || !pad.length || [mac isEqual:pad]) return refuse(error, @"输出设备已变更。");
    Device d = byUID(uid);
    BOOL fresh = !d;
    if (!fresh && !matches(d, uid, mode)) return refuse(error, @"发现同标识的其他设备，已保留原配置。");
    if (fresh) {
        // These composition flags are CFNumbers. In particular the drift
        // setting is ignored on some macOS versions if passed as CFBoolean.
        NSDictionary *layout = @{
            @kAudioAggregateDeviceUIDKey: uid,
            @kAudioAggregateDeviceNameKey: routeName(mode),
            @kAudioAggregateDeviceIsPrivateKey: @(isPreview(mode, uid) ? 1 : 0),
            @kAudioAggregateDeviceMainSubDeviceKey: mac,
            @kAudioAggregateDeviceIsStackedKey: @(mode == Together ? 1 : 0),
            @kAudioAggregateDeviceSubDeviceListKey: @[
                @{@kAudioSubDeviceUIDKey: mac},
                @{@kAudioSubDeviceUIDKey: pad, @kAudioSubDeviceDriftCompensationKey: @1,
                  @kAudioSubDeviceDriftCompensationQualityKey: @(kAudioAggregateDriftCompensationHighQuality)}
            ]};
        OSStatus rc = AudioHardwareCreateAggregateDevice((__bridge CFDictionaryRef)layout, &d);
        if (rc || !d) return refuse(error, [NSString stringWithFormat:@"无法创建音频设备（%d）。", rc]);
    }
    for (int i = 0; i < 40 && !ready(d, uid, mode, mac, pad); ++i) usleep(25000);
    if (ready(d, uid, mode, mac, pad)) {
        if (fresh && isSplit(mode)) setChannels(d, mode);
        if (channelsMatch(d, mode)) return d;
    }
    // Leave pre-existing devices alone, including layouts customised in Audio MIDI Setup.
    if (fresh && [deviceUID(d) isEqual:uid] && currentOutput() != d) AudioHardwareDestroyAggregateDevice(d);
    return refuse(error, @"组合设备或声道已变更。可先移除本工具的组合，再重新选择。");
}

BOOL removePair(Playback mode, NSString *uid, NSString **error) {
    Device d = byUID(uid);
    if (!d) return YES;
    if (!matches(d, uid, mode)) return refuse(error, @"组合设备已被修改，未移除。");
    if (currentOutput() == d || scalar(SYSTEM, kAudioHardwarePropertyDefaultSystemOutputDevice, GLOBAL) == d ||
        (!isPreview(mode, uid) && scalar(d, kAudioDevicePropertyDeviceIsRunningSomewhere, GLOBAL)))
        return refuse(error, @"设备仍在使用。请先切换输出并结束使用它的应用。");
    if (AudioHardwareDestroyAggregateDevice(d)) return refuse(error, @"移除失败，请稍后再试。");
    for (int i = 0; i < 20 && byUID(uid); ++i) usleep(25000);
    return !byUID(uid) || refuse(error, @"组合设备尚未消失。");
}

BOOL setOutput(NSString *destination, NSString *expected, NSString **error) {
    Device d = byUID(destination);
    if (!selectableOutput(d) || ![deviceUID(d) isEqual:destination] ||
        ![deviceUID(currentOutput()) isEqual:expected]) return refuse(error, @"播放设备已改变，已取消切换。");
    if ([destination isEqual:expected]) return YES;
    AudioObjectPropertyAddress p = ADDRESS(kAudioHardwarePropertyDefaultOutputDevice, GLOBAL);
    if (AudioObjectSetPropertyData(SYSTEM, &p, 0, NULL, sizeof d, &d))
        return refuse(error, @"系统未允许切换输出。");
    for (int i = 0; i < 50; ++i) {
        if ([deviceUID(currentOutput()) isEqual:destination]) return YES;
        usleep(20000);
    }
    return refuse(error, @"系统尚未确认输出切换，请检查声音设置。");
}

// HAL exposes compensation on the aggregate's OWNED subdevice objects.
// ActiveSubDeviceList instead identifies the physical hardware. Never write
// to the physical devices here or infer subdevice order from the object list.
typedef struct { Device sub[2]; Float64 frames[2]; } PairTiming;

static BOOL readFrames(Device sub, Float64 *value) {
    UInt32 size = sizeof *value;
    return sub && !readProperty(sub, kAudioSubDevicePropertyExtraLatency, OUTPUT, &size, value)
        && size == sizeof *value && isfinite(*value);
}

static BOOL pairTiming(Playback mode, NSString *uid, PairTiming *result) {
    Device d = byUID(uid);
    NSString *mac = deviceUID(physicalDevice(Local)), *pad = deviceUID(physicalDevice(Tablet));
    if (!d || !mac || !pad || !ready(d, uid, mode, mac, pad) || !channelsMatch(d, mode)) return NO;
    *result = (PairTiming){0};
    for (NSNumber *num in objectList(d, kAudioObjectPropertyOwnedObjects, GLOBAL)) {
        Device sub = num.unsignedIntValue;
        if (scalar(sub, kAudioObjectPropertyClass, GLOBAL) != kAudioSubDeviceClassID) continue;
        NSString *key = deviceUID(sub);
        int slot = [key isEqual:mac] ? Local : [key isEqual:pad] ? Tablet : -1;
        if (slot < 0 || result->sub[slot] || !readFrames(sub, &result->frames[slot])) return NO;
        result->sub[slot] = sub;
    }
    return result->sub[0] && result->sub[1];
}

BOOL readPairTiming(Playback mode, NSString *uid, int *ms) {
    PairTiming p;
    if (!ms || !pairTiming(mode, uid, &p)) return NO;
    Float64 difference = (p.frames[Local] - p.frames[Tablet]) / FramesPerMS;
    if (!isfinite(difference) || fabs(difference) > DelayLimit) return NO;
    *ms = (int)lround(difference);
    return YES;
}

// Change the existing aggregate in place. No device recreation, default
// output change or latency write is necessary, even while it is selected.
BOOL switchSplitLayout(NSString *uid, Playback target, NSString **error) {
    Device d = byUID(uid);
    Playback before;
    PairTiming original, after;
    if (!isSplit(target) || !d || !readSplitLayout(uid, &before) ||
        !pairTiming(before, uid, &original) || d != byUID(uid))
        return refuse(error, @"左右组合已更改或不可用，未切换声道。");
    if (before == target) return verifyChannelMap(target, uid, error);
    if (setChannels(d, target) && matches(d, uid, before) && setName(d, target) &&
        pairTiming(target, uid, &after) && d == byUID(uid) &&
        !memcmp(original.frames, after.frames, sizeof original.frames) &&
        verifyChannelMap(target, uid, NULL)) return YES;

    // Only undo our own two known values. Never overwrite a custom channel
    // assignment, a user rename or a new device which has reused a HAL ID.
    if (byUID(uid) == d && (matches(d, uid, before) || matches(d, uid, target)) &&
        (channelsMatch(d, before) || channelsMatch(d, target))) {
        if (channelsMatch(d, target)) setChannels(d, before);
        if (matches(d, uid, target)) setName(d, before);
        if (pairTiming(before, uid, &after) && !memcmp(original.frames, after.frames, sizeof original.frames))
            return refuse(error, @"未能确认新声道，已保留原来的左右位置。");
    }
    return refuse(error, @"无法确认左右声道，请在「音频 MIDI 设置」中检查组合。");
}

static BOOL setFrames(Device sub, Float64 expected, Float64 frames) {
    Float64 actual = 0;
    if (scalar(sub, kAudioObjectPropertyClass, GLOBAL) != kAudioSubDeviceClassID ||
        !readFrames(sub, &actual) || actual != expected) return NO;
    if (expected == frames) return YES;
    AudioObjectPropertyAddress p = ADDRESS(kAudioSubDevicePropertyExtraLatency, OUTPUT);
    if (AudioObjectSetPropertyData(sub, &p, 0, NULL, sizeof frames, &frames)) return NO;
    for (int n = 0; n < 15; ++n) {
        if (readFrames(sub, &actual) && actual == frames) return YES;
        usleep(15000);
    }
    return NO;
}

BOOL applyPairTiming(NSString *both, NSString *split, int ms, NSString **error) {
    PairTiming old[2];
    Playback layout;
    if (ms < -DelayLimit || ms > DelayLimit ||
        !readSplitLayout(split, &layout) || !pairTiming(Together, both, &old[0]) ||
        !pairTiming(layout, split, &old[1]))
        return refuse(error, @"组合或声道已变更，未应用补偿。");
    Float64 target[2] = { MAX(ms, 0) * FramesPerMS, MAX(-ms, 0) * FramesPerMS };
    int applied = 0;
    for (int i = 0; i < 4; ++i) {
        int k = i / 2, ch = i % 2;
        if (!setFrames(old[k].sub[ch], old[k].frames[ch], target[ch])) break;
        ++applied;
    }
    int a, b;
    if (applied == 4 && readPairTiming(Together, both, &a) && readPairTiming(layout, split, &b)
        && a == ms && b == ms) return YES;
    BOOL restored = YES;
    while (applied) {
        --applied;
        int k = applied / 2, ch = applied % 2;
        if (!setFrames(old[k].sub[ch], target[ch], old[k].frames[ch])) restored = NO;
    }
    return refuse(error, restored ? @"系统未确认补偿，已撤销已确认的修改。"
                                  : @"补偿未能全部还原，请检查组合设置。");
}
