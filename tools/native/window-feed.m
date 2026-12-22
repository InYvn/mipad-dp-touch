// A one-shot macOS window or display picker and a local display layer. No enumeration,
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

static BOOL usableRect(CGRect rect) {
    return isfinite(rect.origin.x) && isfinite(rect.origin.y) &&
           isfinite(rect.size.width) && isfinite(rect.size.height) &&
           rect.size.width > 0 && rect.size.height > 0 &&
           fmax(rect.size.width, rect.size.height) <= 131072;
}

static BOOL usablePane(CGRect bounds, CGRect pane, CGRect image) {
    return usableRect(pane) && usableRect(image) && CGRectContainsRect(bounds,pane) &&
           CGRectIntersectsRect((CGRect){CGPointZero,pane.size},image);
}

// Display coordinates are global. SCStreamConfiguration.sourceRect is local
// to the selected display, even when that display is left of or above (0,0).
static BOOL canvasPair(CGDirectDisplayID source, CGDirectDisplayID output,
                       CGDirectDisplayID primary, CGRect bounds) {
    if (!source || !output || source == output) return NO;
    return primary == (CGPointEqualToPoint(bounds.origin,CGPointZero) ? source : output);
}

// Pin the verified tablet and its companion before the picker opens. Neither
// the selected window's location nor the menu bar determines the output.
static BOOL windowPair(CGDirectDisplayID output, CGDirectDisplayID control,
                       CGDirectDisplayID primary, CGDirectDisplayID currentPrimary) {
    return output && control && output != control && primary == currentPrimary &&
           (primary == output || primary == control);
}

// Render just the visible reference region into owned memory. Do not pin a
// ScreenCaptureKit buffer or keep the rest of the selected window in a still.
static CGImageRef copyReference(CGSize pane, CGRect image, CGImageRef source) {
    CGSize size = outputSize(pane,2);
    if (!source || CGSizeEqualToSize(size,CGSizeZero)) return NULL;
    CGColorSpaceRef color = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    if (!color) return NULL;
    CGContextRef ctx = CGBitmapContextCreate(NULL,(size_t)size.width,(size_t)size.height,
        8,0,color,kCGBitmapByteOrder32Little|kCGImageAlphaPremultipliedFirst);
    CGColorSpaceRelease(color);
    if (!ctx) return NULL;
    CGContextClearRect(ctx,(CGRect){CGPointZero,size});
    CGContextScaleCTM(ctx,size.width/pane.width,size.height/pane.height);
    CGContextDrawImage(ctx,image,source);
    CGImageRef result = CGBitmapContextCreateImage(ctx);
    CGContextRelease(ctx);
    return result;
}

// Only the state, dimensions and explicit start/stop/position calls cross the SDK.
// The picker and frame consumer never need another application's name or window title.
@interface DPTSingleWindowFeed : NSObject <SCContentSharingPickerObserver, SCStreamDelegate, SCStreamOutput>
@property(nonatomic, readonly) NSString *state;
@property(nonatomic, readonly) CGSize imageSize;
- (void)selectWindowForDisplay:(CGDirectDisplayID)display controlDisplay:(CGDirectDisplayID)control
               primaryDisplay:(CGDirectDisplayID)primary;
- (BOOL)startInView:(NSView *)surface displayNumber:(CGDirectDisplayID)display;
#ifndef DPT_WINDOW_ONLY
- (void)selectCanvasOnDisplay:(CGDirectDisplayID)source bounds:(CGRect)bounds region:(CGRect)region;
- (BOOL)showCanvasIn:(CGRect)area crop:(CGRect)crop clockwise:(NSInteger)turn;
#endif
- (void)setPictureFrame:(CGRect)frame;
- (BOOL)setPictureHeld:(BOOL)held;
- (BOOL)showFirstPane:(CGRect)a frame:(CGRect)first secondPane:(CGRect)b frame:(CGRect)second;
- (BOOL)setFirstPaneHeld:(BOOL)held;
- (void)stop;
@end

@implementation DPTSingleWindowFeed {
    SCContentSharingPicker *_picker;
    SCContentSharingPickerConfiguration *_oldConfig;
    NSNumber *_oldCount;
    SCContentFilter *_choice;
    SCStream *_stream;
    CALayer *_panes[2];
    CALayer *_pictures[2];
    CGRect _liveFirst;
    BOOL _held;
    __weak NSView *_surface;
    CGDirectDisplayID _display, _control, _primary;
    CGDirectDisplayID _source;
    CGRect _sourceBounds, _region;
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
    _source = _display = _control = _primary = 0;
    _sourceBounds = _region = CGRectZero;
    _held = NO;
    _liveFirst = CGRectZero;
    _surface = nil;
    withoutActions(^{
        for (int i = 0; i < 2; i++) {
            self->_pictures[i].contents = nil;
            [self->_pictures[i] removeFromSuperlayer];
            [self->_panes[i] removeFromSuperlayer];
            self->_pictures[i] = nil;
            self->_panes[i] = nil;
        }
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

- (BOOL)sourceIsCurrent {
    return _source && ((_source == CGMainDisplayID()) == CGPointEqualToPoint(_sourceBounds.origin,CGPointZero)) &&
        CGDisplayIsActive(_source) && !CGDisplayIsAsleep(_source) &&
        !CGDisplayIsInMirrorSet(_source) && CGRectEqualToRect(CGDisplayBounds(_source),_sourceBounds);
}

- (BOOL)windowPairIsCurrent {
    return windowPair(_display,_control,_primary,CGMainDisplayID()) && NSScreen.screens.count == 2 &&
#ifndef DPT_WINDOW_ONLY
           !CGDisplayIsBuiltin(_display) &&
#endif
           CGDisplayIsActive(_display) &&
           !CGDisplayIsAsleep(_display) && !CGDisplayIsInMirrorSet(_display) &&
           CGDisplayIsActive(_control) && !CGDisplayIsAsleep(_control) && !CGDisplayIsInMirrorSet(_control);
}

- (BOOL)accepts:(SCContentFilter *)filter {
#ifdef DPT_WINDOW_ONLY
    return !_source && validChoice(filter);
#else
    if (!_source) return validChoice(filter);
    if (![self sourceIsCurrent] || filter.style != SCShareableContentStyleDisplay ||
        filter.includedDisplays.count != 1) return NO;
    SCDisplay *selected = filter.includedDisplays.firstObject;
    // Keep the selected screen's exact ID and global frame pinned. A whole
    // display filter may describe that same extent in display-local points.
    CGRect local = (CGRect){CGPointZero,_sourceBounds.size};
    return selected.displayID == _source && CGRectEqualToRect(selected.frame,_sourceBounds) &&
           (CGRectEqualToRect(filter.contentRect,_sourceBounds) || CGRectEqualToRect(filter.contentRect,local));
#endif
}

- (void)present {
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
#ifdef DPT_WINDOW_ONLY
    config.allowedPickerModes = SCContentSharingPickerModeSingleWindow;
#else
    config.allowedPickerModes = _source ? SCContentSharingPickerModeSingleDisplay
                                        : SCContentSharingPickerModeSingleWindow;
#endif
    config.allowsChangingSelectedContent = NO;
    if (!_source)
        config.excludedBundleIDs = @[NSBundle.mainBundle.bundleIdentifier ?: @"io.github.inyvn.xiaomi-dptouch"];
    [self watch];
    [picker addObserver:self];
    picker.defaultConfiguration = config;
    picker.maximumStreamCount = @1;
    picker.active = YES;
#ifdef DPT_WINDOW_ONLY
    [picker presentPickerUsingContentStyle:SCShareableContentStyleWindow];
#else
    [picker presentPickerUsingContentStyle:_source ? SCShareableContentStyleDisplay
                                                   : SCShareableContentStyleWindow];
#endif

    __weak DPTSingleWindowFeed *weak = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 90*NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        DPTSingleWindowFeed *feed = weak;
        if ([feed.state isEqualToString:@"choosing"] || [feed.state isEqualToString:@"ready"])
            [feed finish:@"timeout"];
    });
}

- (void)selectWindowForDisplay:(CGDirectDisplayID)display controlDisplay:(CGDirectDisplayID)control
               primaryDisplay:(CGDirectDisplayID)primary {
    if (!NSThread.isMainThread || ![_state isEqualToString:@"idle"]) return;
    _display = display;
    _control = control;
    _primary = primary;
    if (![self windowPairIsCurrent]) {
        [self finish:@"changed"];
        return;
    }
    [self present];
}

#ifndef DPT_WINDOW_ONLY
- (void)selectCanvasOnDisplay:(CGDirectDisplayID)source bounds:(CGRect)bounds region:(CGRect)region {
    if (!NSThread.isMainThread || ![_state isEqualToString:@"idle"]) return;
    _source = source;
    _sourceBounds = bounds;
    _region = region;
    // No implicit "everything" when the requested source is empty or invalid.
    if (!source || !usableRect(bounds) || !usableRect(region) ||
        !CGRectEqualToRect(bounds,CGRectIntegral(bounds)) ||
        !CGRectEqualToRect(region,CGRectIntegral(region)) ||
        !CGRectContainsRect((CGRect){CGPointZero,bounds.size},region) ||
        MIN(region.size.width,region.size.height)<96 || ![self sourceIsCurrent]) {
        [self finish:@"rejected"];
        return;
    }
    [self present];
}
#endif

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
        if (!self->_source && ![self windowPairIsCurrent]) {
            [self finish:@"changed"];
            return;
        }
        if (stream || ![self.state isEqualToString:@"choosing"] || ![self accepts:filter]) {
            [self finish:@"rejected"];
            return;
        }
        CGSize size = outputSize(self->_source ? self->_region.size : filter.contentRect.size,
                                 filter.pointPixelScale);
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
    return panel.isVisible && panel.isOnActiveSpace && !panel.ignoresMouseEvents && screen && _display != 0 &&
           [screen.deviceDescription[@"NSScreenNumber"] unsignedIntValue] == _display &&
           (_source ? ([self sourceIsCurrent] && canvasPair(_source,_display,CGMainDisplayID(),_sourceBounds) &&
                       NSEqualRects(panel.frame,screen.frame) && CGDisplayIsActive(_display) &&
                       !CGDisplayIsAsleep(_display) && !CGDisplayIsInMirrorSet(_display))
                    : ([self windowPairIsCurrent] &&
                       NSEqualRects(panel.frame,screen.visibleFrame))) && !NSApp.isHidden;
}

- (SCStream *)makeStream:(SCStreamConfiguration *)config {
    return [[SCStream alloc] initWithFilter:_choice configuration:config delegate:self];
}

- (BOOL)startInView:(NSView *)surface displayNumber:(CGDirectDisplayID)display {
    if (!NSThread.isMainThread || ![_state isEqualToString:@"ready"]) return NO;
    if (!_source && display != _display) {
        [self finish:@"changed"];
        return NO;
    }
    _surface = surface;
    _display = display;
    if (![self targetIsCurrent] || !surface.layer || ![self accepts:_choice] ||
        (_source && _source==display)) {
        [self finish:@"changed"];
        return NO;
    }
    // Both viewports are clipped descendants of the same verified destination.
    // They share a single frame. Never launch a second picker or capture.
    withoutActions(^{
        for (int i = 0; i < 2; i++) {
            CALayer *pane = self->_panes[i] = [CALayer layer];
            CALayer *picture = self->_pictures[i] = [CALayer layer];
            pane.masksToBounds = YES;
            pane.hidden = YES;
            picture.contentsGravity = kCAGravityResize;
            [pane addSublayer:picture];
            [surface.layer addSublayer:pane];
        }
    });
    SCStreamConfiguration *config = [SCStreamConfiguration new];
    config.width = (size_t)_imageSize.width;
    config.height = (size_t)_imageSize.height;
    config.minimumFrameInterval = CMTimeMake(1, _source ? 60 : 30);
    config.pixelFormat = kCVPixelFormatType_32BGRA;
    config.queueDepth = 3;
    config.showsCursor = NO;
    config.capturesAudio = NO;
    config.captureMicrophone = NO;
    config.includeChildWindows = NO;
    config.ignoreShadowsSingleWindow = YES;
    config.scalesToFit = YES;
    config.preservesAspectRatio = !_source;
    if (_source) {
        // Set the source once. Focus changes are local layer projections within
        // these same bounds. Never rebuild the filter or expand the shared area.
        config.sourceRect = _region;
        if (!CGRectEqualToRect(config.sourceRect,_region)) {
            [self finish:@"failed"];
            return NO;
        }
    }
#ifdef DPT_WINDOW_ONLY
    config.streamName = @"TouchView · 单窗镜像";
#else
    config.streamName = _source ? @"Mipad DP Touch · 画布返显" : @"Mipad DP Touch · 单窗镜像";
#endif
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

#ifndef DPT_WINDOW_ONLY
- (BOOL)showCanvasIn:(CGRect)area crop:(CGRect)crop clockwise:(NSInteger)turn {
    if (!NSThread.isMainThread || !_source || !_pictures[0]) return NO;
    double span = crop.size.width;
    if (![self targetIsCurrent] || !usableRect(area) ||
        !CGRectContainsRect(_surface.layer.bounds,area) ||
        !CGRectContainsRect(CGRectMake(0,0,1,1),crop) ||
        !isfinite(crop.origin.x) || !isfinite(crop.origin.y) ||
        !(span==1. || span==.5 || span==.25) || crop.size.height!=span ||
        turn<0 || turn>270 || turn%90!=0) {
        [self finish:@"changed"];
        return NO;
    }
    // Plan.position uses inclusive screen coordinates, so a width W has
    // addressable range [0,W-1]. Reflect that same range in the image transform.
    double sw = _region.size.width, sh = _region.size.height;
    double fx = (sw-1)/sw, fy = (sh-1)/sh;
    BOOL sideways = turn%180!=0;
    double w = (sideways ? area.size.height : area.size.width)/(span*fx);
    double h = (sideways ? area.size.width : area.size.height)/(span*fy);
    CGAffineTransform rotation = CGAffineTransformMakeRotation(-turn*M_PI/180.);
    CGPoint delta = CGPointApplyAffineTransform(CGPointMake(
        (.5-CGRectGetMidX(crop)*fx)*w,(CGRectGetMidY(crop)*fy-.5)*h),rotation);
    withoutActions(^{
        CALayer *pane = self->_panes[0], *picture = self->_pictures[0];
        pane.frame = area;
        picture.bounds = CGRectMake(0,0,w,h);
        picture.position = CGPointMake(area.size.width*.5+delta.x,area.size.height*.5+delta.y);
        picture.affineTransform = rotation;
        pane.hidden = NO;
    });
    return YES;
}
#endif

- (void)setPictureFrame:(CGRect)frame {
    if (!NSThread.isMainThread || _source || !_pictures[0]) return;
    CGRect bounds = _surface.layer.bounds;
    if (![self targetIsCurrent] || !usablePane(bounds,bounds,frame)) {
        [self finish:@"changed"];
        return;
    }
    if (_held && _panes[1].hidden) {
        if (!CGRectEqualToRect(_panes[0].frame,bounds) || !CGRectEqualToRect(_liveFirst,frame))
            [self finish:@"changed"];
        return;
    }
    withoutActions(^{
        if (self->_held) self->_pictures[0].contents = self->_pictures[1].contents;
        self->_held = NO;
        self->_panes[1].hidden = YES;
        self->_pictures[1].contents = nil;
        self->_panes[0].frame = bounds;
        self->_liveFirst = frame;
        self->_pictures[0].frame = frame;
        self->_panes[0].hidden = NO;
    });
}

- (BOOL)showFirstPane:(CGRect)a frame:(CGRect)first secondPane:(CGRect)b frame:(CGRect)second {
    if (!NSThread.isMainThread || _source || !_pictures[0]) return NO;
    CGRect bounds = _surface.layer.bounds;
    if (![self targetIsCurrent] || !usablePane(bounds,a,first) || !usablePane(bounds,b,second) ||
        CGRectIntersectsRect(a,b) || (_held && (_panes[1].hidden || !CGRectEqualToRect(_panes[0].frame,a) ||
                                                !CGRectEqualToRect(_liveFirst,first)))) {
        [self finish:@"changed"];
        return NO;
    }
    withoutActions(^{
        self->_panes[0].frame = a;
        self->_panes[1].frame = b;
        if (!self->_held) {
            self->_liveFirst = first;
            self->_pictures[0].frame = first;
            self->_pictures[1].contents = self->_pictures[0].contents;
        }
        self->_pictures[1].frame = second;
        self->_panes[0].hidden = NO;
        self->_panes[1].hidden = NO;
    });
    return YES;
}

- (BOOL)holdVisibleArea:(BOOL)held single:(BOOL)single {
    if (!NSThread.isMainThread || _source || ![_state isEqualToString:@"live"] || _panes[0].hidden ||
        _panes[1].hidden != single || !_pictures[0].contents ||
        ((!single || _held) && !_pictures[1].contents)) return NO;
    if (![self targetIsCurrent]) {
        [self finish:@"changed"];
        return NO;
    }
    if (held == _held) return YES;
    CGRect area = _panes[0].bounds;
    CGImageRef still = held ? copyReference(area.size,_liveFirst,
                                          (__bridge CGImageRef)_pictures[0].contents) : NULL;
    if (held && !still) return NO;
    withoutActions(^{
        // When B is hidden, reuse that layer for only the latest live frame.
        // Unfreezing can immediately switch to it even if the source is idle.
        if (single && held) self->_pictures[1].contents = self->_pictures[0].contents;
        self->_pictures[0].frame = held ? area : self->_liveFirst;
        self->_pictures[0].contents = held ? (__bridge id)still : self->_pictures[1].contents;
        if (single && !held) self->_pictures[1].contents = nil;
        self->_held = held;
    });
    if (still) CGImageRelease(still);
    return YES;
}

- (BOOL)setFirstPaneHeld:(BOOL)held {
    return [self holdVisibleArea:held single:NO];
}

- (BOOL)setPictureHeld:(BOOL)held {
    return [self holdVisibleArea:held single:YES];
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
    withoutActions(^{
        if (!self->_held) self->_pictures[0].contents = (__bridge id)frame;
        if (self->_held || !self->_panes[1].hidden) self->_pictures[1].contents = (__bridge id)frame;
    });
    CGImageRelease(frame);
    _state = @"live";
}
@end
