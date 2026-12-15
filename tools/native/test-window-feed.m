// Compiled only by the offline test. All sources and the picker are fakes.
#import "window-feed.m"
#include <assert.h>
#include <unistd.h>

@interface Choice : NSObject
@property SCShareableContentStyle style;
@property NSUInteger count;
@property CGRect contentRect;
@property float pointPixelScale;
@property BOOL selfWindow;
@property NSInteger windowLayer;
@end
@implementation Choice
- (instancetype)init {
    if ((self = [super init])) {
        _count = 1;
        _style = SCShareableContentStyleWindow;
        _contentRect = CGRectMake(0,0,96,64);
        _pointPixelScale = 2;
    }
    return self;
}
- (NSArray *)includedWindows {
    if (!_count) return @[];
    return _count == 1 ? @[self] : @[self,self];
}
- (Choice *)owningApplication { return self; }
- (NSString *)bundleIdentifier { return @"example.fixture"; }
- (pid_t)processID { return getpid() + !_selfWindow; }
- (CGWindowID)windowID { return 234; }
@end

@interface Picker : NSObject
@property (getter=isActive) BOOL active;
@property (strong) SCContentSharingPickerConfiguration *defaultConfiguration;
@property (strong) NSNumber *maximumStreamCount;
@property (weak) id<SCContentSharingPickerObserver> delegate;
@property NSInteger shown;
@end
@implementation Picker
- (void)presentPickerUsingContentStyle:(SCShareableContentStyle)style {
    assert(self.active && self.delegate && style == SCShareableContentStyleWindow);
    assert(self.defaultConfiguration.allowedPickerModes == SCContentSharingPickerModeSingleWindow);
    assert(!self.defaultConfiguration.allowsChangingSelectedContent);
    assert(self.defaultConfiguration.excludedBundleIDs.count == 1);
    assert(self.maximumStreamCount.intValue == 1);
    self.shown++;
}
- (void)addObserver:(id)observer { self.delegate = observer; }
- (void)removeObserver:(id)observer { assert(observer == self.delegate); self.delegate = nil; }
@end

@interface Stream : NSObject
@property BOOL reject;
@property NSInteger starts, stops, removals;
@property (copy) void (^started)(NSError *);
@end
@implementation Stream
- (BOOL)addStreamOutput:(id)output type:(SCStreamOutputType)type
     sampleHandlerQueue:(dispatch_queue_t)queue error:(NSError **)error {
    assert(output && type == SCStreamOutputTypeScreen && queue == dispatch_get_main_queue());
    return !self.reject;
}
- (BOOL)removeStreamOutput:(id)output type:(SCStreamOutputType)type error:(NSError **)error {
    assert(output && type == SCStreamOutputTypeScreen);
    self.removals++;
    return YES;
}
- (void)startCaptureWithCompletionHandler:(void (^)(NSError *))handler {
    self.starts++;
    self.started = handler;
}
- (void)stopCaptureWithCompletionHandler:(void (^)(NSError *))handler { self.stops++; }
- (void)complete:(BOOL)ok {
    self.started(ok ? nil : [NSError errorWithDomain:@"example" code:1 userInfo:nil]);
    self.started = nil;
}
@end

@interface Fixture : DPTSingleWindowFeed
@property (strong) Picker *testPicker;
@property (strong) Stream *testStream;
@property (strong) CALayer *layer;
@property BOOL safe;
@end
@implementation Fixture
- (instancetype)init {
    if ((self = [super init])) {
        _testPicker = [Picker new];
        _testPicker.maximumStreamCount = @7;
        _testStream = [Stream new];
        _safe = YES;
        _layer = [CALayer layer];
    }
    return self;
}
- (SCContentSharingPicker *)systemPicker { return (id)self.testPicker; }
- (BOOL)targetIsCurrent { return self.safe; }
- (void)watch {} // Never subscribe to the actual workspace.
- (SCStream *)makeStream:(SCStreamConfiguration *)cfg {
    assert(cfg.width == 192 && cfg.height == 128 && cfg.queueDepth == 3);
    assert(!cfg.showsCursor && !cfg.capturesAudio && !cfg.captureMicrophone);
    assert(!cfg.includeChildWindows && cfg.ignoreShadowsSingleWindow);
    assert(cfg.scalesToFit && cfg.preservesAspectRatio);
    return (id)self.testStream;
}
- (void)confirm:(Choice *)source {
    [self contentSharingPicker:(id)self.testPicker didUpdateWithFilter:(id)source forStream:nil];
}
- (void)prepare {
    [self selectWindow];
    [self selectWindow];
    assert([self.state isEqual:@"choosing"] && self.testPicker.shown == 1);
    [self confirm:[Choice new]];
    assert([self.state isEqual:@"ready"] && !self.testStream.starts);
    assert(CGSizeEqualToSize(self.imageSize,CGSizeMake(192,128)));
}
- (BOOL)begin { return [self startInView:(id)self displayNumber:7]; }
- (void)checkStopped {
    assert(self.testPicker.maximumStreamCount.intValue == 7 && !self.testPicker.isActive);
    assert(!self.testPicker.delegate && self.testPicker.defaultConfiguration == nil);
    assert(!self.layer.sublayers.count && CGSizeEqualToSize(self.imageSize,CGSizeZero));
    [self stop];
    [self selectWindow];
    assert(self.testPicker.shown == 1);
}
@end

static CMSampleBufferRef sampleBuffer(size_t width, size_t height) {
    CVPixelBufferRef buffer = NULL;
    assert(CVPixelBufferCreate(NULL, width, height, kCVPixelFormatType_32BGRA,
                               (__bridge CFDictionaryRef)@{(id)kCVPixelBufferCGImageCompatibilityKey:@YES},
                               &buffer) == kCVReturnSuccess);
    CVPixelBufferLockBaseAddress(buffer, 0);
    uint8_t *base = CVPixelBufferGetBaseAddress(buffer);
    for (size_t row=0; row<height; row++) {
        uint8_t *pixels = base + row*CVPixelBufferGetBytesPerRow(buffer);
        for (size_t x=0; x<width; x++) {
            pixels[x*4] = 190;
            pixels[x*4+1] = row%255;
            pixels[x*4+2] = x%255;
            pixels[x*4+3] = 255;
        }
    }
    CVPixelBufferUnlockBaseAddress(buffer,0);
    CMVideoFormatDescriptionRef desc = NULL;
    assert(!CMVideoFormatDescriptionCreateForImageBuffer(NULL,buffer,&desc));
    CMSampleTimingInfo timing = {CMTimeMake(1,30), kCMTimeZero, kCMTimeInvalid};
    CMSampleBufferRef sample = NULL;
    assert(!CMSampleBufferCreateReadyWithImageBuffer(NULL,buffer,desc,&timing,&sample));
    CVPixelBufferRelease(buffer);
    CFRelease(desc);
    return sample;
}

static void frame(Fixture *feed, CMSampleBufferRef sample, SCFrameStatus status) {
    NSArray *rows = (__bridge NSArray *)CMSampleBufferGetSampleAttachmentsArray(sample, true);
    [rows.firstObject setObject:@(status) forKey:SCStreamFrameInfoStatus];
    [feed stream:(id)feed.testStream didOutputSampleBuffer:sample ofType:SCStreamOutputTypeScreen];
}

static void tests(void) {
    assert(CGSizeEqualToSize(outputSize(CGSizeMake(NAN,800),2), CGSizeZero));
    assert(CGSizeEqualToSize(outputSize(CGSizeMake(800,600),INFINITY), CGSizeZero));
    for (int w=240; w<8420; w+=179) {
        for (int h=514; h<4240; h+=166) {
            CGSize size = outputSize(CGSizeMake(w,h), 2);
            assert(size.width >= 16 && size.height >= 16);
            assert(fmax(size.width,size.height) <= 2560 && size.width*size.height <= 3200000);
            assert(fabs(size.width/size.height - (double)w/h) <= 2.01/size.height*(1+(double)w/h));
        }
    }
    Fixture *busy = [Fixture new];
    busy.testPicker.active = YES;
    [busy selectWindow];
    assert([busy.state isEqual:@"busy"] && !busy.testPicker.shown && busy.testPicker.active);
    for (int kind=0; kind<9; kind++) {
        Fixture *feed = [Fixture new];
        [feed selectWindow];
        Choice *c = [Choice new];
        if (kind == 0) c.style = SCShareableContentStyleDisplay;
        if (kind == 1) c.style = SCShareableContentStyleApplication;
        if (kind == 2) c.count = 2;
        if (kind == 3) c.count = 0;
        if (kind == 4) c.selfWindow = YES;
        if (kind == 5) c.contentRect = CGRectZero;
        if (kind == 6) c.windowLayer = 1;
        if (kind == 7) [feed contentSharingPicker:(id)feed.testPicker didCancelForStream:nil];
        if (kind == 8) [feed stop];
        [feed confirm:c];
        assert(!feed.testStream.starts && ![feed begin]);
        [feed checkStopped];
    }
    for (int kind=0; kind<3; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        if (kind == 0) feed.safe = NO;
        if (kind == 1) feed.testStream.reject = YES;
        if (kind == 2) [feed confirm:[Choice new]];
        assert(![feed begin] && !feed.testStream.starts);
        [feed checkStopped];
    }
    for (int kind=0; kind<2; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        assert([feed begin]);
        if (kind == 0) [feed stop];
        [feed.testStream complete:(kind == 0)];
        assert(feed.testStream.stops == (kind == 0 ? 2 : 1));
        [feed checkStopped];
    }
    CMSampleBufferRef sample = sampleBuffer(192,128);
    for (int kind=0; kind<9; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        assert([feed begin]);
        [feed.testStream complete:YES];
        assert(![feed begin]);
        [feed setPictureFrame:CGRectMake(-80, -30, 480, 320)];
        CALayer *picture = feed.layer.sublayers.firstObject;
        assert(picture && !picture.hidden && picture.frame.origin.x == -80 && !picture.contents);
        frame(feed,sample,SCFrameStatusStarted);
        assert([feed.state isEqual:@"starting"] && !picture.contents);
        frame(feed,sample,SCFrameStatusComplete);
        assert([feed.state isEqual:@"live"] && picture.contents);
        frame(feed,sample,SCFrameStatusIdle);
        assert(picture.contents);
        if (kind == 0) [feed stop];
        if (kind == 1) [feed streamDidBecomeInactive:(id)feed.testStream];
        if (kind == 2) [feed interrupted:nil];
        if (kind == 3) frame(feed,sample,SCFrameStatusBlank);
        if (kind == 4) frame(feed,sample,SCFrameStatusSuspended);
        if (kind == 5) frame(feed,sample,SCFrameStatusStopped);
        if (kind == 6) { feed.safe = NO; frame(feed,sample,SCFrameStatusComplete); }
        if (kind == 7) [feed outputVideoEffectDidStartForStream:(id)feed.testStream];
        if (kind == 8) {
            CMSampleBufferRef bad = sampleBuffer(160,120);
            frame(feed,bad,SCFrameStatusComplete);
            CFRelease(bad);
        }
        frame(feed,sample,SCFrameStatusComplete);
        assert(feed.testStream.removals == 1 && feed.testStream.stops == 1);
        assert(!picture.contents);
        [feed checkStopped];
    }
    CFRelease(sample);
}

int main(void) {
    @autoreleasepool {
        tests();
        puts("PASS window feed: mock selection, one-shot start, synthetic frames, privacy and stale callbacks");
    }
    return 0;
}
