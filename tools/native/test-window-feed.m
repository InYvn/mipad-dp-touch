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
@property CGDirectDisplayID displayID;
@property CGRect frame;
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
- (NSArray *)includedDisplays { return self.includedWindows; }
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
@property BOOL canvas;
@end
@implementation Picker
- (void)presentPickerUsingContentStyle:(SCShareableContentStyle)style {
    assert(self.active && self.delegate);
    assert(style==(self.canvas ? SCShareableContentStyleDisplay : SCShareableContentStyleWindow));
    assert(self.defaultConfiguration.allowedPickerModes ==
           (self.canvas ? SCContentSharingPickerModeSingleDisplay : SCContentSharingPickerModeSingleWindow));
    assert(!self.defaultConfiguration.allowsChangingSelectedContent);
    assert(self.defaultConfiguration.excludedBundleIDs.count == (self.canvas ? 0 : 1));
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
        _layer.bounds = CGRectMake(0,0,360,240);
    }
    return self;
}
- (SCContentSharingPicker *)systemPicker { return (id)self.testPicker; }
- (BOOL)targetIsCurrent { return self.safe; }
- (BOOL)windowPairIsCurrent { return self.safe; }
- (BOOL)sourceIsCurrent { return self.safe; }
- (void)watch {} // Never subscribe to the actual workspace.
- (SCStream *)makeStream:(SCStreamConfiguration *)cfg {
    if (self.testPicker.canvas) {
        assert(cfg.width == 240 && cfg.height == 192);
        assert(CGRectEqualToRect(cfg.sourceRect,CGRectMake(60,32,120,96)));
        assert(!cfg.preservesAspectRatio && CMTimeCompare(cfg.minimumFrameInterval,CMTimeMake(1,60))==0);
    } else {
        assert(cfg.width == 192 && cfg.height == 128 && cfg.preservesAspectRatio);
        assert(CMTimeCompare(cfg.minimumFrameInterval,CMTimeMake(1,30))==0);
    }
    assert(cfg.queueDepth == 3 && cfg.scalesToFit);
    assert(!cfg.showsCursor && !cfg.capturesAudio && !cfg.captureMicrophone);
    assert(!cfg.includeChildWindows && cfg.ignoreShadowsSingleWindow);
    return (id)self.testStream;
}
- (void)confirm:(Choice *)source {
    [self contentSharingPicker:(id)self.testPicker didUpdateWithFilter:(id)source forStream:nil];
}
- (void)prepare {
    [self selectWindowForDisplay:7 controlDisplay:19 primaryDisplay:7];
    [self selectWindowForDisplay:19 controlDisplay:7 primaryDisplay:7];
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
    [self selectWindowForDisplay:7 controlDisplay:19 primaryDisplay:19];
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

static void testReferencePixels(CMSampleBufferRef sample) {
    CGImageRef image = NULL;
    assert(VTCreateCGImageFromCVPixelBuffer(CMSampleBufferGetImageBuffer(sample),NULL,&image)==noErr);
    CGRect source = CGRectMake(0,0,96,64);
    CGImageRef full = copyReference(source.size,source,image);
    assert(full && CGImageGetWidth(full)==192 && CGImageGetHeight(full)==128);
    CFDataRef all = CGDataProviderCopyData(CGImageGetDataProvider(full));
    for (int x=0; x<=48; x+=12) {
        for (int y=0; y<=32; y+=8) {
            CGImageRef part = copyReference(CGSizeMake(48,32),CGRectOffset(source,-x,-y),image);
            assert(part && CGImageGetWidth(part)==96 && CGImageGetHeight(part)==64);
            CFDataRef data = CGDataProviderCopyData(CGImageGetDataProvider(part));
            for (int row=0; row<64; row++) {
                const UInt8 *from = CFDataGetBytePtr(all)+(64-2*y+row)*CGImageGetBytesPerRow(full)+x*8;
                const UInt8 *to = CFDataGetBytePtr(data)+row*CGImageGetBytesPerRow(part);
                assert(!memcmp(from,to,96*4));
            }
            CFRelease(data);
            CGImageRelease(part);
        }
    }
    CFRelease(all);
    CGImageRelease(full);
    CGImageRelease(image);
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
    assert(windowPair(7,19,7,7) && windowPair(7,19,19,19));
    assert(!windowPair(7,19,7,19) && !windowPair(7,19,19,7));
    assert(!windowPair(7,7,7,7) && !windowPair(7,19,3,3));
    assert(!windowPair(0,19,19,19) && !windowPair(7,0,7,7));
    for (int phase=0; phase<3; phase++) {
        Fixture *feed = [Fixture new];
        if (phase == 0) feed.safe = NO;
        [feed selectWindowForDisplay:7 controlDisplay:19 primaryDisplay:7];
        if (phase == 1) feed.safe = NO;
        [feed confirm:[Choice new]];
        // The display argument cannot redirect a ready stream to the controls.
        assert(![feed startInView:(id)feed displayNumber:19]);
        assert([feed.state isEqual:@"changed"] && !feed.testStream.starts);
        if (phase == 0) assert(!feed.testPicker.shown);
        else [feed checkStopped];
    }
    Fixture *busy = [Fixture new];
    busy.testPicker.active = YES;
    [busy selectWindowForDisplay:7 controlDisplay:19 primaryDisplay:19];
    assert([busy.state isEqual:@"busy"] && !busy.testPicker.shown && busy.testPicker.active);
    for (int kind=0; kind<9; kind++) {
        Fixture *feed = [Fixture new];
        [feed selectWindowForDisplay:7 controlDisplay:19 primaryDisplay:19];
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
    testReferencePixels(sample);
    const CGRect top = CGRectMake(0,124,360,116);
    const CGRect bottom = CGRectMake(0,0,360,116);
    const CGRect full = CGRectMake(0,0,360,240);
    const CGRect crop = CGRectMake(-80,-30,480,320);
    for (int kind=0; kind<7; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        assert([feed begin]);
        [feed.testStream complete:YES];
        assert([feed showFirstPane:top frame:full secondPane:bottom frame:crop]);
        frame(feed,sample,SCFrameStatusComplete);
        CALayer *a = feed.layer.sublayers.firstObject.sublayers.firstObject;
        CALayer *b = feed.layer.sublayers.lastObject.sublayers.firstObject;
        assert(a.contents && a.contents == b.contents);
        CGRect pane = bottom, image = crop;
        if (kind == 0) pane.origin.x -= 2;
        if (kind == 1) pane.origin.y += 15;
        if (kind == 2) image.origin.x = INFINITY;
        if (kind == 3) image.size.height = NAN;
        if (kind == 4) image.origin.x = -512;
        if (kind == 5) pane.size.width = -1;
        if (kind == 6) feed.safe = NO;
        assert(![feed showFirstPane:top frame:full secondPane:pane frame:image]);
        assert(!a.contents && !b.contents && [feed.state isEqual:@"changed"]);
        [feed checkStopped];
    }
    for (int kind=0; kind<7; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        assert([feed begin]);
        [feed.testStream complete:YES];
        [feed setPictureFrame:crop];
        assert(![feed setPictureHeld:YES]);
        frame(feed,sample,SCFrameStatusComplete);
        CALayer *first = feed.layer.sublayers.firstObject;
        CALayer *second = feed.layer.sublayers.lastObject;
        CALayer *a = first.sublayers.firstObject;
        CALayer *b = second.sublayers.firstObject;
        assert(first && !first.hidden && second.hidden && !b.contents);
        for (int k=0; k<8; k++) {
            id live = a.contents;
            assert(live && [feed setPictureHeld:YES]);
            assert(![feed setFirstPaneHeld:YES]);
            id still = a.contents;
            assert(still && still!=live && b.contents==live && second.hidden);
            [feed setPictureFrame:crop];
            assert([feed setPictureHeld:YES] && a.contents==still);
            assert(CGRectEqualToRect(a.frame,first.bounds));
            if (k%2) frame(feed,sample,SCFrameStatusComplete);
            id newest = b.contents;
            assert(newest && (k%2 ? newest!=live : newest==live));
            assert(a.contents==still && second.hidden);
            assert([feed setPictureHeld:NO] && a.contents==newest && !b.contents);
            assert(CGRectEqualToRect(a.frame,crop) && second.hidden);
        }
        assert([feed setPictureHeld:YES]);
        if (kind==0) frame(feed,sample,SCFrameStatusBlank);
        if (kind==1) [feed setPictureFrame:full];
        if (kind==2) [feed stop];
        if (kind==3) [feed interrupted:nil];
        if (kind==4) assert(![feed showFirstPane:top frame:full secondPane:bottom frame:crop]);
        if (kind==5) { feed.safe = NO; assert(![feed setPictureHeld:NO]); }
        if (kind==6) [feed streamDidBecomeInactive:(id)feed.testStream];
        frame(feed,sample,SCFrameStatusComplete);
        assert(!a.contents && !b.contents);
        assert(![feed setPictureHeld:NO]);
        [feed checkStopped];
    }


    for (int kind=0; kind<9; kind++) {
        Fixture *feed = [Fixture new];
        [feed prepare];
        assert([feed begin]);
        [feed.testStream complete:YES];
        assert(![feed begin]);
        assert(![feed setFirstPaneHeld:YES]);
        [feed setPictureFrame:CGRectMake(-80, -30, 480, 320)];
        CALayer *first = feed.layer.sublayers.firstObject;
        CALayer *second = feed.layer.sublayers.lastObject;
        CALayer *picture = first.sublayers.firstObject;
        CALayer *copy = second.sublayers.firstObject;
        assert(first != second && first.masksToBounds && second.masksToBounds);
        assert(picture && !first.hidden && picture.frame.origin.x == -80 && !picture.contents);
        assert(second.hidden && !copy.contents);
        frame(feed,sample,SCFrameStatusStarted);
        assert([feed.state isEqual:@"starting"] && !picture.contents);
        frame(feed,sample,SCFrameStatusComplete);
        assert([feed.state isEqual:@"live"] && picture.contents);
        frame(feed,sample,SCFrameStatusIdle);
        assert(picture.contents && ![feed setFirstPaneHeld:YES]);
        for (int iteration=0; iteration<4; iteration++) {
            assert([feed showFirstPane:top frame:full secondPane:bottom frame:crop]);
            assert(picture.contents == copy.contents && !second.hidden);
            assert(CGRectEqualToRect(first.frame,top) && CGRectEqualToRect(second.frame,bottom));
            assert(CGRectEqualToRect(picture.frame,full) && CGRectEqualToRect(copy.frame,crop));
            frame(feed,sample,SCFrameStatusComplete);
            assert(picture.contents && copy.contents == picture.contents);
            assert([feed setFirstPaneHeld:YES]);
            id still = picture.contents;
            assert(still && still!=copy.contents && CGRectEqualToRect(picture.frame,first.bounds));
            assert([feed setFirstPaneHeld:YES] && still==picture.contents);
            assert([feed showFirstPane:top frame:full secondPane:bottom frame:full]);
            assert(copy.contents!=still);
            id old = copy.contents;
            frame(feed,sample,SCFrameStatusComplete);
            assert(picture.contents==still && copy.contents!=old);
            if (iteration%2) {
                assert([feed setFirstPaneHeld:NO]);
                assert(copy.contents==picture.contents && CGRectEqualToRect(picture.frame,full));
            }
            [feed setPictureFrame:full];
            assert(CGRectEqualToRect(first.frame,full) && picture.contents && picture.contents!=still &&
                   !copy.contents && second.hidden);
        }
        assert([feed showFirstPane:CGRectMake(0,0,176,240) frame:crop
                        secondPane:CGRectMake(184,0,176,240) frame:full]);
        assert(feed.testStream.starts==1 && feed.testPicker.shown==1);
        assert([feed setFirstPaneHeld:YES]);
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
        assert(!picture.contents && !copy.contents && !picture.superlayer && !copy.superlayer);
        assert(![feed showFirstPane:top frame:full secondPane:bottom frame:crop]);
        [feed checkStopped];
    }
    CFRelease(sample);
}

#ifndef DPT_WINDOW_ONLY
static Choice *canvasChoice(Fixture *f) {
    f.testPicker.canvas = YES;
    [f selectCanvasOnDisplay:19 bounds:CGRectMake(0,0,1920,1080) region:CGRectMake(60,32,120,96)];
    assert([f.state isEqual:@"choosing"] && f.testPicker.shown==1);
    Choice *c = [Choice new];
    c.style = SCShareableContentStyleDisplay;
    c.displayID = 19;
    c.frame = c.contentRect = CGRectMake(0,0,1920,1080);
    return c;
}

static void testExtendedCanvas(void) {
    CGRect local = CGRectMake(0,0,1920,1080);
    CGRect region = CGRectMake(60,32,120,96);
    assert(canvasPair(19,7,19,local));
    assert(!canvasPair(19,7,7,local));
    for (int edge = 0; edge < 4; edge++) {
        CGRect bounds = CGRectOffset(local, (CGFloat[]){1704,-1920,11,-42}[edge],
                                     (CGFloat[]){0,-18,1136,-1080}[edge]);
        assert(canvasPair(19,7,7,bounds));
        assert(!canvasPair(19,7,19,bounds) && !canvasPair(19,7,14,bounds));
        assert(!canvasPair(19,19,19,bounds));
        for (int variant=0; variant<7; variant++) {
            Fixture *f = [Fixture new];
            f.testPicker.canvas = YES;
            CGRect rect = variant==6 ? CGRectOffset(CGRectMake(600,300,120,96),bounds.origin.x,bounds.origin.y)
                                     : region;
            [f selectCanvasOnDisplay:19 bounds:bounds region:rect];
            if (variant==6) {
                assert([f.state isEqual:@"rejected"] && !f.testPicker.shown);
                continue;
            }
            assert([f.state isEqual:@"choosing"]);
            Choice *c = [Choice new];
            c.style = SCShareableContentStyleDisplay;
            c.displayID = variant==2 ? 7 : 19;
            c.frame = variant==3 ? local : bounds;
            c.contentRect = variant==1 ? local : bounds;
            if (variant==4) c.contentRect = CGRectOffset(local,0,25);
            if (variant==5) c.contentRect = CGRectInset(bounds,0,1);
            [f confirm:c];
            if (variant<2) {
                assert([f begin]); // makeStream also checks the exact local sourceRect.
                assert(f.testStream.starts==1);
                [f stop];
            } else {
                assert([f.state isEqual:@"rejected"] && !f.testStream.starts);
            }
            [f checkStopped];
        }
    }
}

static void testCanvasColors(Fixture *f, CGRect crop, NSInteger turn) {
    // Red encodes source column, green encodes row. Render the complete layer
    // tree so clipping and actual image direction, not just affine math, count.
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGContextRef ctx = CGBitmapContextCreate(NULL,360,240,8,360*4,space,
        kCGImageAlphaPremultipliedLast|kCGBitmapByteOrder32Big);
    CGColorSpaceRelease(space);
    assert(ctx);
    [f.layer renderInContext:ctx];
    const uint8_t *rgba = CGBitmapContextGetData(ctx);
    assert(rgba[3]==0 && rgba[4*(359+239*360)+3]==0);
    for (int v=1; v<=3; v++) for (int u=1; u<=3; u++) {
        double a = u*.25,b = v*.25;
        double x = a, y = b;
        if (turn==90) { x = 1-b; y = a; }
        if (turn==180) { x = 1-a; y = 1-b; }
        if (turn==270) { x = b; y = 1-a; }
        size_t col = 18+324*x,row = 12+216*y;
        const uint8_t *p = rgba+4*(col+row*360);
        double red = 238*(crop.origin.x+crop.size.width*a);
        double green = 190*(crop.origin.y+crop.size.height*b);
        assert(abs(p[0]-(int)red)<4 && abs(p[1]-(int)green)<4 && p[3]==255);
    }
    CGContextRelease(ctx);
}


static void testCanvas(void) {
    CGRect bounds = CGRectMake(0,0,1920,1080);
    CGRect region = CGRectMake(60,32,120,96);
    CGRect area = CGRectMake(18,12,324,216);
    CGRect whole = CGRectMake(0,0,1,1);
    for (int bad=0; bad<8; bad++) {
        Fixture *f = [Fixture new];
        CGRect rect = region;
        if (bad==0) rect = CGRectZero;
        if (bad==1) rect.origin.x = -1;
        if (bad==2) rect.size.width = 95;
        if (bad==3) rect.origin.x = 10.5;
        if (bad==4) rect.size.height = NAN;
        if (bad==5) rect.origin.x = 1801;
        if (bad==6) f.safe = NO;
        [f selectCanvasOnDisplay:bad==7 ? 0 : 19 bounds:bounds region:rect];
        assert([f.state isEqual:@"rejected"] && !f.testPicker.shown && !f.testStream.starts);
    }
    for (int bad=0; bad<12; bad++) {
        Fixture *f = [Fixture new];
        Choice *c = canvasChoice(f);
        if (bad==0) c.style = SCShareableContentStyleWindow;
        if (bad==1) c.displayID = 7;
        if (bad==2) c.frame = CGRectMake(0,0,1800,1080);
        if (bad==3) c.contentRect = CGRectMake(0,25,1920,1055);
        if (bad==4) c.count = 0;
        if (bad==5) c.count = 2;
        if (bad==6) f.safe = NO;
        if (bad==7) [f contentSharingPicker:(id)f.testPicker didCancelForStream:nil];
        if (bad==8) c.pointPixelScale = 0;
        if (bad==9) [f stop];
        [f confirm:c];
        if (bad==10) c.displayID = 20;
        if (bad==11) assert(![f startInView:(id)f displayNumber:19]);
        assert(![f begin] && !f.testStream.starts);
        [f checkStopped];
    }
    CMSampleBufferRef sample = sampleBuffer(240,192);
    for (int loss=0; loss<8; loss++) {
        @autoreleasepool {
            Fixture *f = [Fixture new];
            [f confirm:canvasChoice(f)];
            assert([f begin]);
            f.testStream.started(nil);
            frame(f,sample,SCFrameStatusComplete);
            assert([f.state isEqual:@"live"] && f.testStream.starts==1);
            CALayer *pane = f.layer.sublayers[0], *picture = pane.sublayers.firstObject;
            assert(pane.masksToBounds && pane.hidden && picture.contents);
            assert(![f setPictureHeld:YES]);
            assert(![f showFirstPane:area frame:bounds secondPane:area frame:bounds]);
            for (int turn=0; turn<360; turn+=90) {
                for (int z=1; z<=4; z*=2) {
                    double span = 1./z;
                    for (int k=0; k<=4; k++) {
                        double a = k*(1-span)/4, b = (4-k)*(1-span)/4;
                        CGRect crop = CGRectMake(a,b,span,span);
                        assert([f showCanvasIn:area crop:crop clockwise:turn]);
                        assert(!pane.hidden && CGRectEqualToRect(pane.frame,area));
                        if (loss==0) testCanvasColors(f,crop,turn);
                        for (int i=0; i<=4; i++) for (int j=0; j<=4; j++) {
                            double u = i*.25,v = j*.25;
                            CGPoint from = CGPointMake((a+u*span)*(119./120.)*picture.bounds.size.width,
                                (1-(b+v*span)*(95./96.))*picture.bounds.size.height);
                            CGPoint result = [picture convertPoint:from toLayer:f.layer];
                            double x = u, y = v;
                            if (turn==90) { x = 1-v; y = u; }
                            if (turn==180) { x = 1-u; y = 1-v; }
                            if (turn==270) { x = v; y = 1-u; }
                            assert(fabs(result.x-(18+324*x))<.002 && fabs(result.y-(12+216*(1-y)))<.002);
                        }
                    }
                }
            }
            assert(f.testStream.starts==1);
            if (loss==0) [f stop];
            if (loss==1) [f confirm:[Choice new]];
            if (loss==2) assert(![f showCanvasIn:area crop:CGRectMake(.76,.1,.25,.25) clockwise:0]);
            if (loss==3) assert(![f showCanvasIn:area crop:whole clockwise:45]);
            if (loss==4) assert(![f showCanvasIn:bounds crop:whole clockwise:0]);
            if (loss==5) { f.safe = NO; frame(f,sample,SCFrameStatusComplete); }
            if (loss==6) [f interrupted:nil];
            if (loss==7) frame(f,sample,SCFrameStatusBlank);
            frame(f,sample,SCFrameStatusComplete);
            assert(!picture.contents && !picture.superlayer && !pane.superlayer);
            assert(![f showCanvasIn:area crop:whole clockwise:0]);
            assert(f.testStream.stops==1 && f.testStream.removals==1);
            [f checkStopped];
        }
    }
    CFRelease(sample);
}


#endif

int main(void) {
    @autoreleasepool {
        tests();
#ifdef DPT_WINDOW_ONLY
        assert(![DPTSingleWindowFeed instancesRespondToSelector:NSSelectorFromString(@"selectCanvasOnDisplay:bounds:region:")]);
        assert(![DPTSingleWindowFeed instancesRespondToSelector:NSSelectorFromString(@"showCanvasIn:crop:clockwise:")]);
        puts("PASS TouchView: no display selection or canvas selectors");
#else
        testCanvas();
        testExtendedCanvas();
        puts("PASS extended canvas: both primary roles, four origins, local crop and wrong-display rejection");
        puts("PASS canvas feed: cropped source, 12000 projections, 540 pixel checks and 8 fail-closed exits");
#endif
        puts("PASS window feed: single & dual holds, cropped reference pixels, latest frame, privacy and stale callbacks");
    }
    return 0;
}
