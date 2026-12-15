// A one-shot process for selected pen strokes. Fixed grayscale input via stdin,
// bounded UTF-8 JSON via stdout. No files, app activation or screen access.
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <Vision/Vision.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>

enum { kBadInput = 2, kUnavailable = 3, kFailed = 4, kTooMuch = 5 };

static BOOL dimensions(const uint8_t *h, size_t *w, size_t *height) {
    if (memcmp(h, "INK1", 4) != 0) return NO;
    *w = ((size_t)h[4] << 8) | h[5];
    *height = ((size_t)h[6] << 8) | h[7];
    return *w >= 32 && *height >= 32 && *w <= 3200 && *height <= 3200 &&
           *height * *w <= 4800000;
}

static CGImageRef readInk(void) {
    uint8_t header[8];
    size_t w, h;
    if (fread(header, 1, sizeof(header), stdin) != sizeof(header) ||
        !dimensions(header, &w, &h)) return NULL;
    NSMutableData *bytes = [NSMutableData dataWithLength:w*h];
    if (!bytes || fread(bytes.mutableBytes, 1, w*h, stdin) != w*h ||
        fgetc(stdin) != EOF || ferror(stdin)) return NULL;
    CGColorSpaceRef gray = CGColorSpaceCreateDeviceGray();
    CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)bytes);
    CGImageRef result = provider ? CGImageCreate(w, h, 8, 8, w, gray, (CGBitmapInfo)kCGImageAlphaNone,
                      provider, NULL, false, kCGRenderingIntentDefault) : NULL;
    if (provider) CGDataProviderRelease(provider);
    CGColorSpaceRelease(gray);
    return result;
}

static int scan(CGImageRef ink, NSString *primary) {
    NSError *error = nil;
    VNRecognizeTextRequest *request = [[VNRecognizeTextRequest alloc] init];
    request.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    request.minimumTextHeight = .009;
    NSArray *languages = [request supportedRecognitionLanguagesAndReturnError:&error];
    if (error || ![languages containsObject:primary]) return kUnavailable;
    BOOL latin = [primary isEqualToString:@"en-US"];
    request.recognitionLanguages = latin || ![languages containsObject:@"en-US"]
                                      ? @[primary] : @[primary,@"en-US"];
    request.usesLanguageCorrection = !latin;
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:ink options:@{}];
    if (![handler performRequests:@[request] error:&error] || error) return kFailed;
    NSMutableArray *lines = [NSMutableArray array];
    if (request.results.count > 160) return kTooMuch;
    for (VNRecognizedTextObservation *obs in request.results) {
        CGRect r = CGRectIntersection(CGRectMake(0,0,1,1),obs.boundingBox);
        if (CGRectIsEmpty(r) || !isfinite(r.origin.x + r.origin.y + r.size.width + r.size.height))
            continue;
        NSMutableArray *choices = [NSMutableArray array];
        for (VNRecognizedText *item in [obs topCandidates:3]) {
            NSString *text = item.string;
            if (text.length > 1024) return kTooMuch;
            if (text.length && ![choices containsObject:text]) [choices addObject:text];
        }
        if (choices.count)
            [lines addObject:@{@"box":@[@(r.origin.x),@(r.origin.y),@(r.size.width),@(r.size.height)],
                               @"choices":choices}];
    }
    NSData *out = [NSJSONSerialization dataWithJSONObject:@{@"schema":@1,@"lines":lines}
                                                  options:0 error:&error];
    if (error || !out) return kFailed;
    if (out.length > 196608) return kTooMuch;
    return fwrite(out.bytes, 1, out.length, stdout)==out.length ? 0 : kFailed;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2) return kBadInput;
        if (strcmp(argv[1],"selftest")==0) {
            size_t w, h;
            uint8_t good[] = {'I','N','K','1',4,0,1,128};
            uint8_t bad[] = {'I','N','K','1',12,128,12,128};
            return (dimensions(good,&w,&h) && w==1024 && h==384 &&
                      !dimensions(bad,&w,&h)) ? 0 : 1;
        }
        NSString *key = [NSString stringWithUTF8String:argv[1]];
        if (!key) return kBadInput;
        NSString *lang = @{@"zh":@"zh-Hans", @"tw":@"zh-Hant",
                           @"en":@"en-US"}[key];
        if (!lang) return kBadInput;
        CGImageRef ink = readInk();
        if (!ink) return kBadInput;
        int code = kFailed;
        @try { code = scan(ink,lang); }
        @catch (NSException *exception) { code = kFailed; }
        CGImageRelease(ink);
        return code;
    }
}
