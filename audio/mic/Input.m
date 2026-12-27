#import "Input.h"
#import <CoreGraphics/CoreGraphics.h>

BOOL sessionUnlocked(void) {
    NSDictionary *state = CFBridgingRelease(CGSessionCopyCurrentDictionary());
    return [state[(__bridge NSString *)kCGSessionOnConsoleKey] boolValue] &&
           ![state[@"CGSSessionScreenIsLocked"] boolValue];
}

static BOOL tabletModel(Device device) {
    NSString *model = [objectProperty(device, kAudioDevicePropertyModelUID) uppercaseString];
    return [model hasSuffix:@":18D1:2D05"] || [model hasSuffix:@":2717:2D05"];
}

static BOOL tabletDevice(Device device) {
    if (scalar(device, kAudioDevicePropertyTransportType, GLOBAL) != kAudioDeviceTransportTypeUSB ||
        !tabletModel(device) || ![objectProperty(device, kAudioObjectPropertyManufacturer) isEqual:@"Xiaomi"] ||
        !scalar(device, kAudioDevicePropertyDeviceIsAlive, GLOBAL) || rate(device) != 48000 ||
        objectList(device, kAudioDevicePropertyStreams, OUTPUT).count) return NO;
    NSArray *streams = objectList(device, kAudioDevicePropertyStreams, INPUT);
    if (streams.count != 1) return NO;
    AudioStreamBasicDescription fmt = {0};
    UInt32 size = sizeof fmt;
    return !readProperty([streams[0] unsignedIntValue], kAudioStreamPropertyVirtualFormat, GLOBAL, &size, &fmt)
        && size == sizeof fmt && fmt.mChannelsPerFrame == 1 && fmt.mSampleRate == 48000
        && fmt.mFormatID == kAudioFormatLinearPCM;
}

static BOOL flag(Device d, Key selector, Scope scope, UInt32 *value) {
    UInt32 bytes = sizeof *value;
    return !readProperty(d, selector, scope, &bytes, value) && bytes == sizeof *value && *value <= 1;
}

MicInput tabletInput(BOOL includeClients) {
    Device found = 0;
    for (NSNumber *item in objectList(SYSTEM, kAudioHardwarePropertyDevices, GLOBAL)) {
        if (!tabletDevice(item.unsignedIntValue)) continue;
        if (found) return (MicInput){0};
        found = item.unsignedIntValue;
    }
    MicInput result = {.device = found};
    if (!found || !includeClients) return result;
    UInt32 muted, running;
    if (!flag(found, kAudioDevicePropertyMute, INPUT, &muted) ||
        !flag(found, kAudioDevicePropertyDeviceIsRunningSomewhere, GLOBAL, &running)) return result;
    if (muted) result.state = InputMuted;
    else if (!running) result.state = InputIdle;
    else {
        // Do not collect names or PIDs. A running device can still be idle
        // from the user's point of view (for example during HAL teardown).
        for (NSNumber *item in objectList(SYSTEM, kAudioHardwarePropertyProcessObjectList, GLOBAL)) {
            Device process = item.unsignedIntValue;
            if (scalar(process, kAudioProcessPropertyIsRunningInput, GLOBAL) &&
                [objectList(process, kAudioProcessPropertyDevices, INPUT) containsObject:@(found)]) {
                result.state = InputRead;
                break;
            }
        }
    }
    return result;
}

#ifdef DPT_TEST_ALIGNMENT
BOOL validMeasurementInput(Device device, NSString *uid) {
    if (!device || !uid.length || ![deviceUID(device) isEqual:uid] ||
        !scalar(device, kAudioDevicePropertyDeviceIsAlive, GLOBAL) ||
        !objectList(device, kAudioDevicePropertyStreams, INPUT).count) return NO;
    UInt32 type = scalar(device, kAudioDevicePropertyTransportType, GLOBAL);
    // A physical independent source only. Reject our gadget even if the name,
    // sample rate or USB channel layout changes. No virtual/mixdown devices.
    if (type == kAudioDeviceTransportTypeUSB) {
        if (tabletModel(device) || [deviceName(device) isEqual:@"Capture Inactive"] ||
            ![objectProperty(device, kAudioDevicePropertyModelUID) length]) return NO;
    } else if (type != kAudioDeviceTransportTypeContinuityCaptureWired &&
               type != kAudioDeviceTransportTypeContinuityCaptureWireless &&
               type != kAudioDeviceTransportTypeThunderbolt &&
               type != kAudioDeviceTransportTypeBuiltIn) return NO;
    return deviceName(device).length > 0;
}

NSArray<NSDictionary *> *measurementInputs(void) {
    NSMutableArray *result = [NSMutableArray array];
    for (NSNumber *item in objectList(SYSTEM, kAudioHardwarePropertyDevices, GLOBAL)) {
        Device d = item.unsignedIntValue;
        NSString *uid = deviceUID(d);
        if (!validMeasurementInput(d, uid)) continue;
        UInt32 type = scalar(d, kAudioDevicePropertyTransportType, GLOBAL);
        NSString *kind = type == kAudioDeviceTransportTypeUSB ? @"USB" :
            type == kAudioDeviceTransportTypeThunderbolt ? @"雷雳" :
            type == kAudioDeviceTransportTypeBuiltIn ? @"内置" : @"连续互通";
        [result addObject:@{@"uid":uid, @"name":deviceName(d) ?: @"麦克风", @"kind":kind}];
    }
    return result;
}
#endif
