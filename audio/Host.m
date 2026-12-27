// In-process audio controller for the main settings window. Only immutable
// snapshots cross into AppKit. HAL operations never wait for the USB shell.
#import "Session.h"
#import "mic/Input.h"
#import "mic/Bridge.h"

@interface DPTSoundHost : NSObject {
    dispatch_queue_t _actions, _observer, _usb;
    dispatch_source_t _clock;
    dispatch_group_t _jobs;
    NSURL *_payload;
    BOOL _available, _enabled, _auto, _visible, _closed, _awake, _updating;
    NSUInteger _revision;
    MicInput _input;
    Demand _demand;
    Device _bound;
    MicBridge *_bridge;
    MicControl *_control;
    Device _controlDevice;
    NSUInteger _controlEpoch, _controlFailures;
    NSString *_controlStatus;
    BOOL _checkingControl;
    double _nextCheck;
    NSString *_code, *_inputName;
    SpeakerSession *_speakers;
    BOOL _layoutInitialized;
    NSUInteger _sideVersion;
    NSDictionary *_devices;
    NSString *_action, *_message;
    PreviewState _preview;
    id _activity;
}
@end

@implementation DPTSoundHost
- (instancetype)initWithResources:(NSString *)path {
    if (!(self = [super init])) return nil;
    _actions = dispatch_queue_create("io.inyvn.dp.speakers", DISPATCH_QUEUE_SERIAL);
    _observer = dispatch_queue_create("io.inyvn.dp.input-status", DISPATCH_QUEUE_SERIAL);
    _usb = dispatch_queue_create("io.inyvn.dp.usb-control", DISPATCH_QUEUE_SERIAL);
    _jobs = dispatch_group_create();
    _speakers = [SpeakerSession new];
    _control = [MicControl new];
    _code = @"OFF";
    _message = @"";
    _awake = YES;
    _payload = [NSURL fileURLWithPath:[NSString stringWithUTF8String:path.UTF8String] isDirectory:YES];
    _available = YES;
    for (NSString *file in @[@"classes.dex", @"mic-source.bin"]) {
        NSURL *url = [_payload URLByAppendingPathComponent:file];
        if (![NSFileManager.defaultManager isReadableFileAtPath:url.path]) _available = NO;
    }
    _clock = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, _observer);
    __weak DPTSoundHost *weak = self;
    dispatch_source_set_event_handler(_clock, ^{
        @autoreleasepool { [weak observeInput]; }
    });
    dispatch_source_set_timer(_clock, DISPATCH_TIME_FOREVER, DISPATCH_TIME_FOREVER, 0);
    dispatch_resume(_clock);
    return self;
}

// Called under the controller lock. A dormant settings page with automation
// disabled has no periodic microphone or speaker queries.
- (void)reschedule {
    if (_closed) return;
    BOOL quick = _bridge || (_enabled && _auto && _available) || _action;
    uint64_t interval = quick ? 200*NSEC_PER_MSEC : NSEC_PER_SEC;
    dispatch_source_set_timer(_clock, quick || _visible ? DISPATCH_TIME_NOW : DISPATCH_TIME_FOREVER,
                              interval, 25*NSEC_PER_MSEC);
}

- (void)stopMic {
    if (!_bridge) return;
    _bridge.stopped = YES;
    _code = @"CLOSING";
}

// Called with the controller lock. Closing goes behind the session's cleanup
// on the same queue, so shutting down cannot cut off DP playback restoration.
- (void)releaseControl {
    if (!_controlDevice) return;
    _controlDevice = 0;
    _controlStatus = nil;
    _checkingControl = NO;
    _controlFailures = 0;
    ++_controlEpoch;
    dispatch_group_async(_jobs, _usb, ^{
        @autoreleasepool { [self->_control close]; }
    });
}

// The 200 ms observer only schedules work. Never make AppKit or the audio
// observer wait for USB enumeration, a subprocess, or the user's approval.
- (void)watchControl:(Device)device {
    if (device != _controlDevice) {
        [self releaseControl];
        _controlDevice = device;
        _nextCheck = 0;
    }
    if (!device || _checkingControl || _bridge) return;
    BOOL lost = [_control lostServer];
    if (!lost && NSProcessInfo.processInfo.systemUptime < _nextCheck) return;
    if (!_controlStatus || lost) _controlStatus = @"PREPARING";
    _checkingControl = YES;
    NSUInteger epoch = _controlEpoch;
    dispatch_group_async(_jobs, _usb, ^{
        @autoreleasepool {
            NSString *status = [self->_control prepareWhile:^BOOL{
                @synchronized(self) {
                    return !self->_closed && self->_controlEpoch == epoch && self->_controlDevice == device;
                }
            }];
            @synchronized(self) {
                if (self->_closed || self->_controlEpoch != epoch) return;
                self->_checkingControl = NO;
                self->_controlStatus = [status isEqual:@"STOP"] ? @"USB" : status;
                BOOL ok = [status isEqual:@"READY"];
                if (ok && !self->_bridge &&
                    [@[@"USB",@"SERVER",@"PORT",@"NO_KEY",@"ADB"] containsObject:self->_code]) self->_code = @"OFF";
                self->_controlFailures = ok ? 0 : MIN(5u, self->_controlFailures + 1);
                double delay = ok ? 60.0 : (double)(1u << (self->_controlFailures - 1));
                self->_nextCheck = NSProcessInfo.processInfo.systemUptime + delay;
            }
        }
    });
}

- (void)configure:(NSDictionary *)cfg {
    BOOL enabled = [cfg[@"enabled"] boolValue], automatic = [cfg[@"auto"] boolValue];
    BOOL visible = [cfg[@"visible"] boolValue];
    @synchronized(self) {
        if (_closed) return;
        // Seed once, before enqueuing speaker work. After that only _actions
        // owns the layout. Periodic settings updates must not undo a click.
        if (!_layoutInitialized) {
            _speakers.tabletRight = [cfg[@"tabletRight"] boolValue];
            _layoutInitialized = YES;
        }
        if (_enabled == enabled && _auto == automatic && _visible == visible) return;
        if (_enabled != enabled || _auto != automatic) {
            _demand = (Demand){0};
            ++_revision;
            if (!enabled || !automatic) {
                [self stopMic];
                [self releaseControl];
            }
        }
        if (!visible && _visible) {
            // A side change is a preference write. Finish it even if the
            // window is closed immediately after clicking the switch.
            if (_action && ![_action isEqual:@"side"]) atomic_store(&_preview.cancelled, true);
        }
        _enabled = enabled;
        _auto = automatic;
        _visible = visible;
        [self reschedule];
    }
    if (visible) [self refreshOutputs];
}

// The demand observer is the sole way to start a session. A click, a
// connected device or an input already in use on launch is insufficient.
- (void)startMicForDemand {
    if (_closed || !_enabled || !_auto || !_awake || !_available || !_input.device ||
        _input.state != InputRead || _action || _bridge) return;
    _bound = _input.device;
    _code = @"START";
    MicBridge *bridge = [MicBridge new];
    _bridge = bridge;
    _demand = (Demand){0};
    _activity = [NSProcessInfo.processInfo beginActivityWithOptions:NSActivityUserInitiatedAllowingIdleSystemSleep
        reason:@"平板 USB 麦克风会话"];
    [self reschedule];
    Device expected = _bound;
    dispatch_group_async(_jobs, _usb, ^{
        @autoreleasepool {
            MicInput current = tabletInput(YES);
            NSString *result = @"STOP";
            if (!bridge.stopped && sessionUnlocked() && current.device == expected &&
                current.state == InputRead) {
                result = [bridge run:MicLive control:self->_control resources:self->_payload progress:^(NSString *code) {
                    @synchronized(self) {
                        if (!bridge.stopped) self->_code = code;
                    }
                }];
            }
            @synchronized(self) {
                self->_bridge = nil;
                self->_bound = 0;
                self->_code = result;
                self->_nextCheck = 0;
                [NSProcessInfo.processInfo endActivity:self->_activity];
                self->_activity = nil;
                [self reschedule];
            }
        }
    });
}

- (void)observeInput {
    BOOL watch;
    NSUInteger revision;
    @synchronized(self) {
        if (_closed || (!_visible && !_bridge && !_action && (!_enabled || !_auto || !_available))) return;
        watch = _enabled && _auto && _available;
        revision = _revision;
    }
    BOOL awake = sessionUnlocked();
    MicInput current = tabletInput(watch && awake);
    NSString *name = current.device ? deviceName(current.device) : nil;
    @synchronized(self) {
        if (_closed || _revision != revision) return;
        _input = current;
        _inputName = name;
        _awake = awake;
        if (!awake && _action) atomic_store(&_preview.cancelled, true);
        if (_bridge && (!awake || current.device != _bound || current.state != InputRead)) [self stopMic];
        [self watchControl:watch && awake ? current.device : 0];
        BOOL request = requestMic(&_demand, current, watch && awake && !_action);
        if (request && !_bridge) [self startMicForDemand];
        else if (request && _bridge.stopped) {
            // A new client arrived during restoration. Recheck it after cleanup.
            _demand.idle = true;
        }
    }
}

- (void)refreshOutputs {
    @synchronized(self) {
        if (_closed || _updating || _action) return;
        _updating = YES;
        dispatch_group_async(_jobs, _actions, ^{
            @autoreleasepool {
                [self readOutputs];
                @synchronized(self) { self->_updating = NO; }
            }
        });
    }
}

- (void)readOutputs {
    [_speakers observe];
    Device mac = physicalDevice(Local), pad = physicalDevice(Tablet), output = currentOutput();
    int together = 0, split = 0;
    Playback layout = splitLayout(_speakers.tabletRight);
    if (readSplitLayout(pairUID(Split), &layout)) _speakers.tabletRight = layout == SplitTabletRight;
    BOOL a = readPairTiming(Together, pairUID(Together), &together);
    BOOL b = readPairTiming(layout, pairUID(Split), &split);
    Float32 volume = 0;
    BOOL muted = YES;
    BOOL level = mac && readMacLevel(deviceUID(mac), &volume, &muted);
    int mode = -1;
    if (output && mac == output) mode = Local;
    else if (output && pad == output) mode = Tablet;
    else if (a && output == byUID(pairUID(Together))) mode = Together;
    else if (b && output == byUID(pairUID(Split))) mode = Split;
    NSMutableDictionary *info = [@{
        @"current":deviceName(output) ?: @"未检测到输出", @"mode":@(mode),
        @"mac":@(mac != 0), @"tablet":@(pad != 0), @"pair":@(stereo48(mac) && stereo48(pad)),
        @"level":@(level ? (int)lround(volume*100) : -1), @"muted":@(muted),
        @"restore":@(_speakers.selected != nil),
        @"tabletRight":@(_speakers.tabletRight),
        @"hasPair":@(byUID(pairUID(Together)) || byUID(pairUID(Split)))
    } mutableCopy];
    if (a) info[@"togetherMS"] = @(together);
    if (b) info[@"splitMS"] = @(split);
    @synchronized(self) { _devices = [info copy]; }
}

- (NSDictionary *)snapshot {
    @synchronized(self) {
        NSMutableDictionary *r = [(_devices ?: @{}) mutableCopy];
        BOOL autoReady = _auto && _enabled && _available && _awake;
        BOOL ready = NO;
        NSString *text = micMessage(_code);
        BOOL idle = [@[@"OFF",@"STOP",@"IDLE"] containsObject:_code];
        if ([_code isEqual:@"CLOSING"]) text = @"正在停麦并检查平板扬声器…";
        else if (!_bridge && ![_code isEqual:@"CHECK_OUTPUT"]) {
            if (!_available) text = @"此构建未包含平板采音组件。";
            else if (!_enabled) text = @"桥接已暂停";
            else if (!_input.device) text = @"等待平板 USB 输入 · 请检查连接和模块版本";
            else if (autoReady && ![_controlStatus isEqual:@"READY"])
                text = micMessage(_controlStatus ?: @"PREPARING");
            else if (!idle && ![_code isEqual:@"MUTED"]) text = micMessage(_code);
            else if (!autoReady) text = @"应用调用时开启，释放输入后关闭。开麦时平板暂停播放。";
            else if (_input.state == InputMuted) text = @"输入已静音";
            else if (_input.state == UnknownInput) text = @"正在确认输入是否空闲";
            else if (_input.state == InputRead && !_demand.idle) text = @"已有应用占用输入 · 释放后，下次调用才会开麦";
            else {
                text = @"自动模式已就绪 · 等待应用使用平板输入";
                ready = YES;
            }
        }
        [r addEntriesFromDictionary:@{
            @"available":@(_available), @"device":_inputName ?: @"", @"mic":_code,
            @"control":_controlStatus ?: @"", @"micReady":@(ready),
            @"micBusy":@(_bridge != nil), @"micText":text ?: @"", @"auto":@(_auto),
            @"busy":_action ?: @"", @"message":_message, @"sideVersion":@(_sideVersion)
        }];
        return r;
    }
}

- (void)post:(NSString *)message {
    @synchronized(self) { _message = [message copy]; }
}

- (NSString *)runSpeaker:(NSString *)key mode:(Playback)mode value:(int)value level:(float)level {
    NSString *error = nil;
    if ([key isEqual:@"choose"]) return [_speakers choose:mode];
    if ([key isEqual:@"restore"]) return [_speakers restore];
    if ([key isEqual:@"add"]) return [_speakers addPairs];
    if ([key isEqual:@"remove"]) return [_speakers removePairs];
    if ([key isEqual:@"side"]) {
        NSString *split = pairUID(Split);
        // Preview and future creation also work before a public pair exists.
        if (byUID(split) && !switchSplitLayout(split, splitLayout(value != 0), &error))
            return error ?: @"未能切换左右声道。";
        _speakers.tabletRight = value != 0;
        return nil;
    }
    if ([key isEqual:@"volume"]) {
        changeMacLevel(deviceUID(physicalDevice(Local)), value / 100.f, &error);
    } else if ([key isEqual:@"apply"]) {
        error = [_speakers addPairs];
        if (!error) applyPairTiming(pairUID(Together), pairUID(Split), value, &error);
    } else if ([key isEqual:@"verify"]) {
        int saved;
        Playback layout = splitLayout(_speakers.tabletRight);
        if (!readPairTiming(layout, pairUID(Split), &saved)) return @"未找到可核对的左右组合。";
        previewOutput(layout, pairUID(Split), level, &_preview, nil, &error);
    } else {
        error = [_speakers preview:mode decibels:level state:&_preview
                         progress:^(NSString *s) { [self post:s]; }];
    }
    return error;
}

- (void)command:(NSDictionary *)cmd {
    NSString *key = [NSString stringWithUTF8String:[cmd[@"key"] UTF8String] ?: ""];
    int mode = [cmd[@"mode"] intValue], value = [cmd[@"value"] intValue];
    float level = [cmd[@"level"] floatValue];
    @synchronized(self) {
        if (_closed) return;
        if ([key isEqual:@"endMic"]) { [self stopMic]; _demand = (Demand){0}; return; }
        if ([key isEqual:@"cancel"]) { atomic_store(&_preview.cancelled, true); return; }
        if (!_enabled || !_visible || !_awake) return;
        if ([key isEqual:@"offset"]) {
            if ([_action isEqual:@"pulses"] && value >= -DelayLimit && value <= DelayLimit)
                atomic_store(&_preview.offsetMS, value);
            return;
        }
        if (_action) return;
        NSDictionary *success = @{@"choose":@"已切换系统播放设备", @"restore":@"已恢复原输出",
            @"side":value ? @"左声道 · Mac mini　右声道 · 平板" : @"左声道 · 平板　右声道 · Mac mini",
            @"add":@"已核对两个组合的左右声道", @"remove":@"已移除组合", @"volume":@"已调整 Mac mini 音量",
            @"apply":@"已写入两个组合并核对补偿值", @"verify":@"组合核对完成", @"pulses":@"同步试听结束",
            @"preview":@"试听结束"};
        if (!success[key] || mode < Local || mode > Split || value < -DelayLimit || value > DelayLimit ||
            ([key isEqual:@"side"] && value != 0 && value != 1) ||
            !isfinite(level) || level < -42 || level > -6) return;
        if (_bridge && !([key isEqual:@"choose"] && mode == Local) && ![key isEqual:@"volume"]) {
            _message = @"请先结束平板麦克风会话。";
            return;
        }
        _action = key;
        _message = [key isEqual:@"pulses"] ? @"拖动滑块试听，下一声起生效" :
            [key isEqual:@"verify"] ? @"正在核对已保存的左右组合" : @"正在准备…";
        _preview.pulses = [key isEqual:@"pulses"] || [key isEqual:@"verify"];
        atomic_store(&_preview.cancelled, false);
        atomic_store(&_preview.offsetMS, [key isEqual:@"pulses"] ? value : 0);
        [self reschedule];
        dispatch_group_async(_jobs, _actions, ^{
            @autoreleasepool {
                NSString *error = nil;
                BOOL started = !atomic_load(&self->_preview.cancelled);
                if (started)
                    error = [self runSpeaker:key mode:mode value:value level:level];
                [self readOutputs];
                @synchronized(self) {
                    if (started && !error && [key isEqual:@"side"]) {
                        if ([self->_devices[@"tabletRight"] boolValue] == (value != 0)) ++self->_sideVersion;
                        else error = @"左右声道已更改，请重新核对。";
                    }
                    if (error) self->_message = error;
                    else if (atomic_load(&self->_preview.cancelled)) self->_message = @"已停止";
                    else if ([success[key] length]) self->_message = success[key];
                    self->_action = nil;
                    [self reschedule];
                }
            }
        });
    }
}

- (void)suspend:(NSNumber *)exiting {
    @synchronized(self) {
        if (_closed) return;
        _enabled = NO;
        _visible = NO;
        _demand = (Demand){0};
        ++_revision;
        [self stopMic];
        [self releaseControl];
        atomic_store(&_preview.cancelled, true);
        if (exiting.boolValue) {
            _closed = YES;
            dispatch_source_cancel(_clock);
        } else [self reschedule];
        dispatch_group_async(_jobs, _actions, ^{
            @autoreleasepool { [self->_speakers restore]; }
        });
    }
    // Allow finally blocks on both sides of the cable to finish. If the
    // application is killed the tablet independently expires its heartbeat.
    dispatch_group_wait(_jobs, dispatch_time(DISPATCH_TIME_NOW, 3*NSEC_PER_SEC));
}
@end
