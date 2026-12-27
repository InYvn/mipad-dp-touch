// Simulated Core Audio inventory. Never enumerates hardware or opens a stream.
#import "mic/Input.h"
#include <assert.h>

enum { Pad = 10, Duplicate, Mic, Phone, WiredPhone, Virtual, Aggregate, OutputOnly,
       Other, Client = 50, PadStream = 60 };
static BOOL duplicate, wrongFormat, hasOutput, running, muted, unreadable, reading, otherInput;
static unsigned clientQueries;

NSArray<NSNumber *> *objectList(Device obj, Key key, Scope scope) {
    if (obj == SYSTEM && key == kAudioHardwarePropertyDevices && scope == GLOBAL) {
        NSArray *all = @[@(Phone), @(Mic), @(Pad), @(Virtual), @(Aggregate), @(OutputOnly),
                         @(WiredPhone), @(Other)];
        return duplicate ? [all arrayByAddingObject:@(Duplicate)] : all;
    }
    if (obj == SYSTEM && key == kAudioHardwarePropertyProcessObjectList && scope == GLOBAL) {
        clientQueries++;
        return @[@(Client)];
    }
    if (obj == Client && key == kAudioProcessPropertyDevices && scope == INPUT)
        return @[@(otherInput ? Mic : Pad)];
    if (key == kAudioDevicePropertyStreams) {
        if (scope == INPUT && obj != OutputOnly) return @[@(PadStream)];
        if (scope == OUTPUT && (obj == OutputOnly || (obj == Pad && hasOutput))) return @[@77];
    }
    return @[];
}

UInt32 scalar(Device obj, Key key, Scope scope) {
    assert(scope == GLOBAL);
    if (obj == Client && key == kAudioProcessPropertyIsRunningInput) return reading;
    if (key == kAudioDevicePropertyDeviceIsAlive) return obj != 0;
    if (key == kAudioDevicePropertyTransportType) {
        switch (obj) {
            case Phone: return kAudioDeviceTransportTypeContinuityCaptureWireless;
            case WiredPhone: return kAudioDeviceTransportTypeContinuityCaptureWired;
            case Virtual: return kAudioDeviceTransportTypeVirtual;
            case Aggregate: return kAudioDeviceTransportTypeAggregate;
            default: return kAudioDeviceTransportTypeUSB;
        }
    }
    return 0;
}

OSStatus readProperty(Device obj, Key key, Scope scope, UInt32 *length, void *value) {
    if (obj == PadStream && key == kAudioStreamPropertyVirtualFormat && scope == GLOBAL) {
        assert(*length == sizeof(AudioStreamBasicDescription));
        *(AudioStreamBasicDescription *)value = (AudioStreamBasicDescription){
            .mChannelsPerFrame = wrongFormat ? 2u : 1u, .mSampleRate = 48000, .mFormatID = kAudioFormatLinearPCM
        };
        return noErr;
    }
    if (obj != Pad || unreadable) return kAudioHardwareUnspecifiedError;
    assert(*length == sizeof(UInt32));
    if (key == kAudioDevicePropertyMute && scope == INPUT) *(UInt32 *)value = muted;
    else if (key == kAudioDevicePropertyDeviceIsRunningSomewhere && scope == GLOBAL) *(UInt32 *)value = running;
    else return kAudioHardwareUnknownPropertyError;
    return noErr;
}

id objectProperty(Device obj, Key key) {
    if (key == kAudioObjectPropertyManufacturer) return obj == Mic ? @"Test" : @"Xiaomi";
    assert(key == kAudioDevicePropertyModelUID);
    if (obj == Pad) return @"Audio:18d1:2d05";
    if (obj == Duplicate) return @"Audio:2717:2D05";
    return @"Audio:0001:1234";
}
double rate(Device obj) { (void)obj; return 48000; }
NSString *deviceUID(Device obj) { return [NSString stringWithFormat:@"uid-%u", obj]; }
NSString *deviceName(Device obj) { return obj == Other ? @"Capture Inactive" : @"Test input"; }

int main(void) {
    @autoreleasepool {
        running = reading = YES;
        MicInput inactive = tabletInput(NO);
        assert(inactive.device == Pad && inactive.state == UnknownInput && !clientQueries);
        running = NO;
        assert(tabletInput(YES).state == InputIdle && !clientQueries);
        running = muted = YES;
        assert(tabletInput(YES).state == InputMuted && !clientQueries);
        muted = NO; unreadable = YES;
        assert(tabletInput(YES).state == UnknownInput && !clientQueries);
        unreadable = NO; reading = NO;
        assert(tabletInput(YES).state == UnknownInput);
        reading = otherInput = YES;
        assert(tabletInput(YES).state == UnknownInput);
        otherInput = NO;
        assert(tabletInput(YES).state == InputRead);
        duplicate = YES;
        assert(!tabletInput(YES).device);
        duplicate = NO; wrongFormat = YES;
        assert(!tabletInput(YES).device);
        wrongFormat = NO; hasOutput = YES;
        assert(!tabletInput(YES).device);
        // Renamed, duplicate or changed-format tablets must never become
        // calibration candidates. No virtual or aggregate inputs either.
        duplicate = YES;
        NSSet *uids = [NSSet setWithArray:[measurementInputs() valueForKey:@"uid"]];
        NSSet *expected = [NSSet setWithArray:@[deviceUID(Phone), deviceUID(WiredPhone), deviceUID(Mic)]];
        assert([uids isEqual:expected]);
        assert(!validMeasurementInput(Mic, deviceUID(Phone)) && !validMeasurementInput(Mic, @""));
        puts("Inputs: opt-out, real client vs other device, unreadable mute, duplicates, USB and Continuity selection OK");
    }
}
