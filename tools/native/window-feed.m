// A one-shot macOS window picker and a local display layer. No window enumeration,
// stream reuse, audio, microphone, recording, remote control or frame callbacks to Python.
#import <AppKit/AppKit.h>
#import <CoreMedia/CoreMedia.h>
#import <QuartzCore/QuartzCore.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <VideoToolbox/VideoToolbox.h>

static void onMain(dispatch_block_t block) {
    if (NSThread.isMainThread) block();
    else dispatch_async(dispatch_get_main_queue(), block);
}

static CGSize outputSize(CGSize points, double scale) {
    double w = points.width, h = points.height;
    if (!isfinite(w) || !isfinite(h) || !isfinite(scale) || scale <= 0 ||
        fmin(w,h) < 16 || fmax(w,h) > 32768 || fmax(w,h)/fmin(w,h) > 24) return CGSizeZero;
    // Keep the producer queue at three frames. Limit even very large Retina windows.
    scale = fmin(scale, fmin(2560.0/fmax(w,h), sqrt(3200000.0/(w*h))));
    return CGSizeMake(floor(w*scale/2)*2, floor(h*scale/2)*2);
}

static BOOL validChoice(SCContentFilter *filter) {
    if (filter.style != SCShareableContentStyleWindow || filter.includedWindows.count != 1)
        return NO;
    SCWindow *window = filter.includedWindows.firstObject;
    SCRunningApplication *owner = window.owningApplication;
    return window.windowID != 0 && window.windowLayer == 0 && owner.processID > 0 &&
           owner.processID != NSProcessInfo.processInfo.processIdentifier &&
           ![owner.bundleIdentifier isEqualToString:NSBundle.mainBundle.bundleIdentifier] &&
           ![owner.bundleIdentifier isEqualToString:@"io.github.inyvn.xiaomi-dptouch"];
}

static void withoutActions(dispatch_block_t block) {
    [CATransaction begin];
    [CATransaction setDisableActions:YES];
    block();
    [CATransaction commit];
}

// Only the state, dimensions and explicit start/stop/position calls cross the SDK.
// The picker and frame consumer never need another application's name or window title.
@interface DPTSingleWindowFeed : NSObject <SCContentSharingPickerObserver, SCStreamDelegate, SCStreamOutput>
@property(nonatomic, readonly) NSString *state;
@property(nonatomic, readonly) CGSize imageSize;
- (void)selectWindow;
- (BOOL)startInView:(NSView *)surface displayNumber:(CGDirectDisplayID)display;
- (void)setPictureFrame:(CGRect)frame;
- (void)stop;
@end

@implementation DPTSingleWindowFeed {
    SCContentSharingPicker *_picker;
    SCContentSharingPickerConfiguration *_oldConfig;
    NSNumber *_oldCount;
    SCContentFilter *_choice;
    SCStream *_stream;
    CALayer *_picture;
    __weak NSView *_surface;
    CGDirectDisplayID _display;
    BOOL _finished;
    BOOL _watching;
}

- (instancetype)init {
    if ((self = [super init])) _state = @"idle";
    return self;
}

- (SCContentSharingPicker *)systemPicker {
    return SCContentSharingPicker.sharedPicker;
}

- (void)watch {
    _watching = YES;
    NSNotificationCenter *center = NSWorkspace.sharedWorkspace.notificationCenter;
    for (NSString *name in @[NSWorkspaceWillSleepNotification, NSWorkspaceScreensDidSleepNotification,
                            NSWorkspaceSessionDidResignActiveNotification, NSWorkspaceActiveSpaceDidChangeNotification]) {
        [center addObserver:self selector:@selector(interrupted:) name:name object:nil];
    }
    for (NSString *name in @[NSApplicationDidChangeScreenParametersNotification,
                            NSApplicationDidHideNotification, NSApplicationWillTerminateNotification]) {
        [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(interrupted:) name:name object:nil];
    }
}

- (void)finish:(NSString *)result {
    if (_finished) return;
    _finished = YES;
    _state = result;
    _choice = nil;
    _imageSize = CGSizeZero;
    _surface = nil;
    CALayer *picture = _picture;
    _picture = nil;
    withoutActions(^{
        picture.contents = nil;
        [picture removeFromSuperlayer];
    });
    if (_watching) {
        [NSWorkspace.sharedWorkspace.notificationCenter removeObserver:self];
        [NSNotificationCenter.defaultCenter removeObserver:self];
        _watching = NO;
    }
    SCStream *stream = _stream;
    _stream = nil;
    if (stream) {
        [stream removeStreamOutput:self type:SCStreamOutputTypeScreen error:NULL];
        [stream stopCaptureWithCompletionHandler:nil];
    }
    if (_picker) {
        [_picker removeObserver:self];
        _picker.active = NO;
        _picker.defaultConfiguration = _oldConfig;
        _picker.maximumStreamCount = _oldCount;
        _oldConfig = nil;
        _oldCount = nil;
        _picker = nil;
    }
}

- (void)interrupted:(NSNotification *)note {
    onMain(^{ [self finish:@"changed"]; });
}

- (void)stop {
    onMain(^{ [self finish:@"stopped"]; });
}

- (void)selectWindow {
    if (!NSThread.isMainThread || ![_state isEqualToString:@"idle"]) return;
    SCContentSharingPicker *picker = self.systemPicker;
    if (!picker || picker.isActive) {
        [self finish:@"busy"];
        return;
    }
    _state = @"choosing";
    _picker = picker;
    _oldConfig = picker.defaultConfiguration;
    _oldCount = picker.maximumStreamCount;
    SCContentSharingPickerConfiguration *config = [SCContentSharingPickerConfiguration new];
    config.allowedPickerModes = SCContentSharingPickerModeSingleWindow;
    config.allowsChangingSelectedContent = NO;
    config.excludedBundleIDs = @[NSBundle.mainBundle.bundleIdentifier ?: @"io.github.inyvn.xiaomi-dptouch"];
    [self watch];
    [picker addObserver:self];
    picker.defaultConfiguration = config;
    picker.maximumStreamCount = @1;
    picker.active = YES;
    [picker presentPickerUsingContentStyle:SCShareableContentStyleWindow];

    __weak DPTSingleWindowFeed *weak = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 90*NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        DPTSingleWindowFeed *feed = weak;
        if ([feed.state isEqualToString:@"choosing"] || [feed.state isEqualToString:@"ready"])
            [feed finish:@"timeout"];
    });
}

- (void)contentSharingPicker:(SCContentSharingPicker *)picker didCancelForStream:(SCStream *)stream {
    onMain(^{ if (picker == self->_picker) [self finish:@"cancelled"]; });
}

- (void)contentSharingPickerStartDidFailWithError:(NSError *)error {
    onMain(^{ [self finish:@"failed"]; });
}

- (void)contentSharingPicker:(SCContentSharingPicker *)picker
        didUpdateWithFilter:(SCContentFilter *)filter forStream:(SCStream *)stream {
    onMain(^{
        if (self->_finished || picker != self->_picker) return;
        if (stream || ![self.state isEqualToString:@"choosing"] || !validChoice(filter)) {
            [self finish:@"rejected"];
            return;
        }
        CGSize size = outputSize(filter.contentRect.size, filter.pointPixelScale);
        if (size.width < 16 || size.height < 16) {
            [self finish:@"rejected"];
            return;
        }
        self->_choice = filter;
        self->_imageSize = size;
        self->_state = @"ready"; // The plugin must recheck its target before capture starts.
    });
}

- (BOOL)targetIsCurrent {
    NSWindow *panel = _surface.window;
    NSScreen *screen = panel.screen;
    return panel.isVisible && panel.isOnActiveSpace && screen && _display != 0 &&
           [screen.deviceDescription[@"NSScreenNumber"] unsignedIntValue] == _display &&
           NSEqualRects(panel.frame, screen.visibleFrame) && CGDisplayIsActive(_display) &&
           !CGDisplayIsAsleep(_display) && !CGDisplayIsMain(_display) &&
           !CGDisplayIsInMirrorSet(_display) && !NSApp.isHidden;
}

- (SCStream *)makeStream:(SCStreamConfiguration *)config {
    return [[SCStream alloc] initWithFilter:_choice configuration:config delegate:self];
}

- (BOOL)startInView:(NSView *)surface displayNumber:(CGDirectDisplayID)display {
    if (!NSThread.isMainThread || ![_state isEqualToString:@"ready"]) return NO;
    _surface = surface;
    _display = display;
    if (![self targetIsCurrent] || !surface.layer || !validChoice(_choice)) {
        [self finish:@"changed"];
        return NO;
    }
    _picture = [CALayer layer];
    _picture.contentsGravity = kCAGravityResize;
    _picture.hidden = YES;
    [surface.layer addSublayer:_picture];
    SCStreamConfiguration *config = [SCStreamConfiguration new];
    config.width = (size_t)_imageSize.width;
    config.height = (size_t)_imageSize.height;
    config.minimumFrameInterval = CMTimeMake(1, 30);
    config.pixelFormat = kCVPixelFormatType_32BGRA;
    config.queueDepth = 3;
    config.showsCursor = NO;
    config.capturesAudio = NO;
    config.captureMicrophone = NO;
    config.includeChildWindows = NO;
    config.ignoreShadowsSingleWindow = YES;
    config.scalesToFit = YES;
    config.preservesAspectRatio = YES;
    config.streamName = @"Mipad DP Touch · 单窗镜像";
    SCStream *stream = [self makeStream:config];
    _choice = nil;
    if (![stream addStreamOutput:self type:SCStreamOutputTypeScreen
              sampleHandlerQueue:dispatch_get_main_queue() error:NULL]) {
        [self finish:@"failed"];
        return NO;
    }
    _stream = stream;
    _state = @"starting";
    __weak DPTSingleWindowFeed *weak = self;
    [stream startCaptureWithCompletionHandler:^(NSError *error) {
        onMain(^{
            DPTSingleWindowFeed *feed = weak;
            if (!feed || stream != feed->_stream) {
                // Disconnect can win the race with startCapture.
                if (!error) [stream stopCaptureWithCompletionHandler:nil];
            } else if (error) {
                [feed finish:@"failed"];
            }
        });
    }];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 10*NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        DPTSingleWindowFeed *feed = weak;
        if ([feed.state isEqualToString:@"starting"]) [feed finish:@"timeout"];
    });
    return !_finished;
}

- (void)setPictureFrame:(CGRect)frame {
    if (!_picture || !NSThread.isMainThread || CGRectIsEmpty(frame) ||
        !isfinite(frame.origin.x) || !isfinite(frame.origin.y) ||
        !isfinite(frame.size.width) || !isfinite(frame.size.height)) return;
    withoutActions(^{
        self->_picture.frame = frame;
        self->_picture.hidden = NO;
    });
}

- (void)stream:(SCStream *)stream didStopWithError:(NSError *)error {
    onMain(^{ if (stream && stream == self->_stream) [self finish:@"ended"]; });
}

- (void)streamDidBecomeInactive:(SCStream *)stream {
    onMain(^{ if (stream && stream == self->_stream) [self finish:@"ended"]; });
}

- (void)outputVideoEffectDidStartForStream:(SCStream *)stream {
    onMain(^{ if (stream && stream == self->_stream) [self finish:@"rejected"]; });
}

- (void)stream:(SCStream *)stream didOutputSampleBuffer:(CMSampleBufferRef)sample
        ofType:(SCStreamOutputType)type {
    // The handler runs on the main queue, serialized with stop and layout changes.
    if (!stream || stream != _stream || _finished || type != SCStreamOutputTypeScreen) return;
    if (![self targetIsCurrent]) {
        [self finish:@"changed"];
        return;
    }
    if (!sample || !CMSampleBufferIsValid(sample)) {
        [self finish:@"failed"];
        return;
    }
    NSArray *rows = (__bridge NSArray *)CMSampleBufferGetSampleAttachmentsArray(sample, false);
    NSNumber *status = rows.firstObject[SCStreamFrameInfoStatus];
    if (!status) {
        [self finish:@"failed"];
        return;
    }
    if (status.integerValue == SCFrameStatusIdle || status.integerValue == SCFrameStatusStarted) return;
    if (status.integerValue != SCFrameStatusComplete) {
        [self finish:@"ended"];
        return;
    }
    CVPixelBufferRef pixels = CMSampleBufferGetImageBuffer(sample);
    CGImageRef frame = NULL;
    if (!pixels || !CMSampleBufferDataIsReady(sample) ||
        CVPixelBufferGetWidth(pixels) != (size_t)_imageSize.width ||
        CVPixelBufferGetHeight(pixels) != (size_t)_imageSize.height ||
        VTCreateCGImageFromCVPixelBuffer(pixels, NULL, &frame) != noErr || !frame) {
        [self finish:@"failed"];
        return;
    }
    withoutActions(^{ self->_picture.contents = (__bridge id)frame; });
    CGImageRelease(frame);
    _state = @"live";
}
@end
