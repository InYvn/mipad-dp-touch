// Fake USB inventory and a subprocess fixture. Never touches IOKit, the
// system ADB daemon, the tablet, the network, or a microphone.
#import "mic/Control.h"
#include <assert.h>
#include <signal.h>
#include <unistd.h>

@interface MicControl (Test)
@property(atomic, readonly) NSTask *owned;
@end

static NSString *const match = @"pad123 device usb:1 product:pad model:M367FC device:yingtian transport_id:11\n";
static NSString *const other = @"pad789 device usb:2 product:pad model:M367FC device:yingtian transport_id:22\n";
static NSString *identifier = @"pad123";
static BOOL key = YES, missing, cancelStart;
static NSDictionary *existing;
static unsigned probes;
static NSTask *stalled;

@interface TestControl : MicControl
@end
@implementation TestControl
- (NSString *)findTool { return missing ? nil : NSBundle.mainBundle.executablePath; }
- (NSString *)serial { return identifier; }
- (BOOL)hasKey { return key; }
- (BOOL)vacant:(NSString *)port {
    if (stalled && self.owned == stalled) return YES;
    return !existing[port] && !([port isEqual:@"5056"] && self.owned.running);
}
- (NSString *)devices:(NSArray *)server wanted:(BOOL (^)(void))wanted {
    assert(server.count == 4 && [server[0] isEqual:@"-H"] && [server[1] isEqual:@"127.0.0.1"] &&
           [server[2] isEqual:@"-P"]);
    ++probes;
    if (!wanted()) return nil;
    if (existing[server[3]] == NSNull.null) return nil;
    if (existing[server[3]]) return existing[server[3]];
    assert([server[3] isEqual:@"5056"] && self.owned.running);
    return match;
}
@end

static NSString *prepare(TestControl *control) {
    return [control prepareWhile:^BOOL{ return !cancelStart || control.owned == nil; }];
}
static void ready(TestControl *control, NSString *port) {
    assert([prepare(control) isEqual:@"READY"]);
    NSArray *expected = @[@"-H",@"127.0.0.1",@"-P",port,@"-t",@"11"];
    assert([control.destination isEqual:expected]);
}

// The only process that may be launched is a loopback-only foreground
// server pinned to the single USB serial. Let a stranded fixture time out.
static int fake(int argc, const char *argv[]) {
    assert(argc==7 && !strcmp(argv[1],"-P") && !strcmp(argv[2],"5056"));
    assert(!strcmp(argv[3],"--one-device") && !strcmp(argv[4],"pad123"));
    assert(!strcmp(argv[5],"server") && !strcmp(argv[6],"nodaemon"));
    assert(!strcmp(getenv("ADB_MDNS"),"0") && !strcmp(getenv("ADB_MDNS_AUTO_CONNECT"),"0"));
    assert(!getenv("ADB_SERVER_SOCKET") && !getenv("ANDROID_SERIAL"));
    sleep(8);
    return 1;
}
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc > 1) return fake(argc, argv);
        TestControl *c = [TestControl new];
        assert([[c prepareWhile:^BOOL{ return NO; }] isEqual:@"STOP"]);
        for (NSString *invalid in @[@"", @"-fake", @"ip:5555", @"name\n", @"a b", @"x"]) {
            identifier = invalid;
            assert([prepare(c) isEqual:@"USB"] && !c.owned);
        }
        identifier = @"pad123";
        missing = YES;
        assert([prepare(c) isEqual:@"ADB"]);
        missing = NO; key = NO;
        assert([prepare(c) isEqual:@"NO_KEY"] && !c.owned && !probes);
        existing = @{@"5037":match};
        ready(c,@"5037");
        assert(!c.owned);
        existing = @{@"5056":match,@"5037":other};
        ready(c,@"5056");
        assert(!c.owned);
        [c close];
        key = YES;
        existing = @{@"5056":NSNull.null};
        assert([prepare(c) isEqual:@"PORT"] && !c.owned);
        for (NSDictionary *inventory in @[@{@"5056":other}, @{@"5056":@""},
              @{@"5037":@"pad123\tunauthorized usb:1\n"}, @{@"5037":@"pad123 offline usb:1\n"},
              @{@"5056":[match stringByAppendingString:other]}]) {
            existing = inventory;
            assert([prepare(c) isEqual:@"USB"] && !c.owned && !c.destination);
        }
        existing = @{};
        cancelStart = YES;
        assert([prepare(c) isEqual:@"STOP"] && !c.owned);
        cancelStart = NO;
        ready(c,@"5056");
        NSTask *original = c.owned;
        assert(original.running && !c.lostServer);
        ready(c,@"5056");
        assert(original == c.owned);
        [original terminate];
        [original waitUntilExit];
        assert(c.lostServer);
        ready(c,@"5056");
        NSTask *second = c.owned;
        assert(second.running && second != original);
        stalled = second;
        ready(c,@"5056");
        assert(!second.running && c.owned.running && c.owned != stalled);
        second = c.owned;
        identifier = nil;
        assert([prepare(c) isEqual:@"USB"] && !second.running && !c.destination);
        identifier = @"pad123";
        ready(c,@"5056");
        NSTask *last = c.owned;
        [c close];
        assert(!last.running && !c.owned && !c.destination);
        puts("Wired service: exact identity, key, busy ports, reuse, cancellation, crash recovery, detach and cleanup OK");
    }
}
