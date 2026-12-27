#import "Routes.h"

OSStatus readProperty(Device obj, Key key, Scope scope, UInt32 *bytes, void *value) {
    AudioObjectPropertyAddress p = ADDRESS(key, scope);
    return AudioObjectGetPropertyData(obj, &p, 0, NULL, bytes, value);
}

UInt32 scalar(Device obj, Key key, Scope scope) {
    UInt32 value = 0, size = sizeof value;
    if (!obj || readProperty(obj, key, scope, &size, &value) || size != sizeof value) return 0;
    return value;
}

double rate(Device dev) {
    Float64 hz = 0;
    UInt32 size = sizeof hz;
    return !dev || readProperty(dev, kAudioDevicePropertyNominalSampleRate, GLOBAL, &size, &hz) ? 0 : hz;
}

id objectProperty(Device dev, Key key) {
    CFTypeRef value = NULL;
    UInt32 size = sizeof value;
    if (!dev || readProperty(dev, key, GLOBAL, &size, &value) || !value) return nil;
    return CFBridgingRelease(value);
}

NSArray<NSNumber *> *objectList(Device obj, Key key, Scope scope) {
    Device ids[256];
    UInt32 bytes = sizeof ids;
    if (!obj || readProperty(obj, key, scope, &bytes, ids) ||
        bytes > sizeof ids || bytes % sizeof(Device)) return @[];
    NSMutableArray *result = [NSMutableArray array];
    for (UInt32 i = 0; i < bytes / sizeof(Device); ++i) if (ids[i]) [result addObject:@(ids[i])];
    return result;
}

NSString *deviceUID(Device dev) { return objectProperty(dev, kAudioDevicePropertyDeviceUID); }
NSString *deviceName(Device dev) { return objectProperty(dev, kAudioObjectPropertyName); }
Device currentOutput(void) { return scalar(SYSTEM, kAudioHardwarePropertyDefaultOutputDevice, GLOBAL); }

Device byUID(NSString *uid) {
    if (!uid.length) return 0;
    Device found = 0;
    for (NSNumber *item in objectList(SYSTEM, kAudioHardwarePropertyDevices, GLOBAL)) {
        if ([deviceUID(item.unsignedIntValue) isEqual:uid]) {
            if (found) return 0;
            found = item.unsignedIntValue;
        }
    }
    return found;
}

BOOL stereo48(Device dev) {
    if (rate(dev) != 48000) return NO;
    NSArray *streams = objectList(dev, kAudioDevicePropertyStreams, OUTPUT);
    if (streams.count != 1) return NO;
    AudioStreamBasicDescription fmt = {0};
    UInt32 size = sizeof fmt;
    return !readProperty([streams.firstObject unsignedIntValue], kAudioStreamPropertyVirtualFormat,
                         GLOBAL, &size, &fmt) && fmt.mChannelsPerFrame == 2 &&
           fmt.mSampleRate == 48000 && fmt.mFormatID == kAudioFormatLinearPCM &&
           (fmt.mFormatFlags & kAudioFormatFlagIsFloat) && fmt.mBitsPerChannel == 32;
}

BOOL selectableOutput(Device dev) {
    return dev && scalar(dev, kAudioDevicePropertyDeviceIsAlive, GLOBAL) &&
           scalar(dev, kAudioDevicePropertyDeviceCanBeDefaultDevice, OUTPUT) && deviceUID(dev).length;
}

Device physicalDevice(Playback mode) {
    if (mode != Local && mode != Tablet) return 0;
    Device found = 0;
    for (NSNumber *n in objectList(SYSTEM, kAudioHardwarePropertyDevices, GLOBAL)) {
        Device d = n.unsignedIntValue;
        UInt32 type = scalar(d, kAudioDevicePropertyTransportType, GLOBAL);
        if (!selectableOutput(d)) continue;
        NSString *name = deviceName(d).uppercaseString;
        if (mode == Local) {
            if (type != kAudioDeviceTransportTypeBuiltIn || ![name containsString:@"MAC MINI"]) continue;
        } else {
            if (type != kAudioDeviceTransportTypeDisplayPort && type != kAudioDeviceTransportTypeHDMI) continue;
            if (![name isEqual:@"MI DISPLAY"] && ![name isEqual:@"XIAOMI PAD 9 PRO MAX"]) continue;
        }
        if (found) return 0;
        found = d;
    }
    return found;
}

BOOL readMacLevel(NSString *uid, Float32 *value, BOOL *muted) {
    Device local = physicalDevice(Local);
    if (!local || ![deviceUID(local) isEqual:uid]) return NO;
    AudioObjectPropertyAddress p = ADDRESS(kAudioDevicePropertyVolumeScalar, OUTPUT);
    Boolean canEdit = NO;
    UInt32 bytes = sizeof *value;
    if (AudioObjectIsPropertySettable(local, &p, &canEdit) || !canEdit ||
        readProperty(local, p.mSelector, OUTPUT, &bytes, value) || bytes != sizeof *value ||
        !isfinite(*value) || *value < 0 || *value > 1) return NO;
    *muted = scalar(local, kAudioDevicePropertyMute, OUTPUT) != 0;
    return YES;
}

// Only called by the user's explicit Mac volume slider action, never on
// startup, testing, route changes, profile loading or application termination.
BOOL changeMacLevel(NSString *uid, Float32 value, NSString **error) {
    Float32 previous = 0;
    BOOL muted = YES;
    Device local = physicalDevice(Local);
    if (!isfinite(value) || value < 0 || value > 1 || !readMacLevel(uid, &previous, &muted) ||
        muted || ![deviceUID(local) isEqual:uid]) {
        if (error) *error = @"Mac mini 已静音或音量不可调。";
        return NO;
    }
    AudioObjectPropertyAddress p = ADDRESS(kAudioDevicePropertyVolumeScalar, OUTPUT);
    if (AudioObjectSetPropertyData(local, &p, 0, NULL, sizeof value, &value)) {
        if (error) *error = @"无法设置 Mac mini 音量。";
        return NO;
    }
    return YES;
}
