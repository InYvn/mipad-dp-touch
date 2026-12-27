#import "Bridge.h"
#include <assert.h>
#include <signal.h>
#include <unistd.h>

@interface FixtureControl : MicControl
@end
@implementation FixtureControl
- (NSString *)findTool { return NSBundle.mainBundle.executablePath; }
- (NSString *)serial { return @"fake"; }
- (BOOL)vacant:(NSString *)port { return ![port isEqual:@"5056"]; }
- (BOOL)hasKey { return NO; }
@end

static void reply(const char *s) {
    fprintf(stdout,"MIPAD %s\n",s);fflush(stdout);
}
static int mock(int argc, const char *argv[]) {
    assert(argc>=7 && !strcmp(argv[2],"127.0.0.1"));
    if (!strcmp(argv[5],"devices")) {
        puts("fake device usb:1 product:tablet model:M367FC device:yingtian transport_id:176");
        puts("wifi:5555 device product:tablet model:M367FC device:yingtian transport_id:182");
        return 0;
    }
    assert(argc==10 && !strcmp(argv[5],"-t") && !strcmp(argv[6],"176"));
    assert(!strcmp(argv[7],"shell") && !strcmp(argv[8],"-T"));
    const char *cmd=argv[9];
    reply("DEX");
    int scenario=getchar();
    for(int i=0;i<17999;i++) assert(getchar()==0);
    if (strstr(cmd,"MicSession simulate")) assert(scenario=='s');
    else {
        assert(scenario!='s');
        reply("LIB");
        for(int i=0;i<12000;i++) assert(getchar()==0);
    }
    reply("RUN");
    assert(getchar()=='+');
    reply("WAIT");
    if (scenario=='x') return 0;
    if (scenario=='p') {reply("PRIVACY");reply("CLEAN");return 0;}
    reply(scenario=='s'?"SIM":"LIVE");
    if (scenario=='d') return 0;
    if (scenario=='c') assert(getchar()==EOF);
    else {assert(getchar()=='+');assert(getchar()=='+');}
    if (scenario!='s') reply(scenario=='f'?"CHECK_OUTPUT":"RESTORED");
    reply(scenario=='m'?"MUTED":"STOP");
    reply("CLEAN");
    return 0;
}

static void testTransport(void) {
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *temp=[fm.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString];
    assert([fm createDirectoryAtURL:temp withIntermediateDirectories:NO attributes:nil error:NULL]);
    NSData *fakeSource=[NSMutableData dataWithLength:12000];
    assert([fakeSource writeToURL:[temp URLByAppendingPathComponent:@"mic-source.bin"] atomically:YES]);
    NSDictionary *expect=@{@"s":@"STOP",@"c":@"STOP",@"m":@"MUTED",@"d":@"CHECK_OUTPUT",
        @"p":@"PRIVACY",@"x":@"LOST",@"f":@"CHECK_OUTPUT",@"r":@"STOP"};
    for (NSString *scenario in expect) {
        NSMutableData *dex=[NSMutableData dataWithLength:18000];
        ((char *)dex.mutableBytes)[0]=scenario.UTF8String[0];
        assert([dex writeToURL:[temp URLByAppendingPathComponent:@"classes.dex"] atomically:YES]);
        MicBridge *bridge=[MicBridge new];
        MicMode mode=[scenario isEqual:@"s"]? MicSimulation : [scenario isEqual:@"r"]?MicBrief:MicLive;
        NSMutableArray *received=[NSMutableArray new];
        NSString *result=[bridge run:mode control:[FixtureControl new] resources:temp progress:^(NSString *s){
            [received addObject:s]; if ([s isEqual:@"LIVE"] && [scenario isEqual:@"c"]) bridge.stopped=YES;
        }];
        assert([result isEqual:expect[scenario]]);
        assert([received.firstObject isEqual:@"WAIT"]);
        if (mode==MicSimulation) assert([received.lastObject isEqual:@"SIM"]);
    }
    assert([fm removeItemAtURL:temp error:NULL]);
    puts("Mock USB lifecycle: idle, test-only, consent failure, cancel, heartbeat, mute, disconnect, restore OK");
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        signal(SIGPIPE,SIG_IGN);
        if (argc>1 && !strcmp(argv[1],"-H")) return mock(argc,argv);
        NSString *one=@"abc2134    device usb:0-1 product:pad model:M367FC device:yingtian transport_id:19\n";
        NSString *wireless=@"test:5555  device product:pad model:M367FC device:yingtian transport_id:20\n";
        assert([micTransportID([wireless stringByAppendingString:one],@"abc2134") isEqual:@"19"]);
        assert(!micTransportID(wireless,@"test:5555"));
        assert(!micTransportID(one,@"xyz2134"));
        assert(!micTransportID([one stringByAppendingString:one],@"abc2134"));
        for (NSString *s in @[@"device ",@"usb:",@"M367FC",@"yingtian ",@"19"])
            assert(!micTransportID([one stringByReplacingOccurrencesOfString:s withString:@"x"],@"abc2134"));
        NSData *dex=[@"fake-dex" dataUsingEncoding:NSUTF8StringEncoding];
        NSData *lib=[@"fake-lib" dataUsingEncoding:NSUTF8StringEncoding];
        assert(!micCommand(MicLive,dex,nil));
        assert(!micCommand(-1,dex,lib));
        NSString *sim=micCommand(MicSimulation,dex,nil);
        assert([sim containsString:@"MicSession simulate"] && ![sim containsString:@"MIPAD LIB"]);
        assert(![sim containsString:@"MicSession live"]);
        for (NSInteger mode=MicSimulation; mode<=MicLive;mode++) {
            NSString *s=micCommand(mode,dex,lib);
            assert([s containsString:@"trap cleanup EXIT"] && [s containsString:@"sha256sum"]);
            for (NSString *forbidden in @[@"su -c",@"setenforce",@"appops",@"pm grant",@"tcpip",@"push ",@"logcat -c"])
                assert(![s containsString:forbidden]);
            assert([s containsString:@"MIPAD LIB"]==(mode!=MicSimulation));
        }
        puts("Mac USB selection, simulated-only payload, no permissions or implicit capture OK");
        testTransport();
    }
    return 0;
}
