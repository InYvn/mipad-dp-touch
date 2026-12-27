/* Exercise the Mac bridge against the actual module state machine. No USB. */
#import "Bridge.h"
#include "../../tablet/microphone/listener.h"
#include <assert.h>

enum Scenario { Normal, Abort, Denied, Disconnect, LostReply, WrongModule, FailedRestore };
@interface Harness : MicControl {
    struct MPListener _tablet;
}
@property enum Scenario scenario;
@property unsigned starts, releases, beats, probes, closes;
@property BOOL wanted;
@end
@implementation Harness
- (int)exchange:(MPReport)r {
    if (self.scenario==Disconnect && self.starts) return MP_UNKNOWN;
    enum MPAction action;
    int state=mp_decide(&_tablet,r,(int64_t)(NSProcessInfo.processInfo.systemUptime*1000),&action);
    switch (action) {
    case MPLaunch:
        ++self.starts;
        if (self.scenario==Denied) {mp_status(&_tablet,"PRIVACY");mp_finished(&_tablet);}
        else mp_status(&_tablet,"LIVE");
        if (self.scenario==LostReply) return MP_UNKNOWN;
        break;
    case MPRenew:
        ++self.beats;
        if (self.beats>=2) self.wanted=NO;
        break;
    case MPRelease:
        ++self.releases;
        if (self.scenario!=FailedRestore) mp_status(&_tablet,"RESTORED");
        mp_status(&_tablet,"STOP");mp_finished(&_tablet);
        break;
    case MPNothing:break;
    }
    return state;
}
- (NSString *)openWhile:(BOOL (^)(void))wanted {
    ++self.probes;
    if (self.scenario==WrongModule) return @"NEED_MODULE";
    if (!wanted()) return @"STOP";
    if (self.scenario==Abort) self.wanted=NO;
    return micState([self exchange:mp_request(MPProbe,7,1)]);
}
- (void)close {++self.closes;}
@end
static void check(enum Scenario scenario,NSString *expect,unsigned starts,unsigned releases) {
    Harness *h=[Harness new];h.scenario=scenario;h.wanted=YES;
    MicBridge *bridge=[MicBridge new];
    __block BOOL live=NO;
    NSString *result=[bridge runWithControl:h wanted:^BOOL{return h.wanted;}
        progress:^(NSString *s){if ([s isEqual:@"LIVE"]) live=YES;}];
    assert([result isEqual:expect]);
    assert(h.probes==1 && h.closes==1 && h.starts==starts && h.releases==releases);
    assert(live==(scenario==Normal || scenario==FailedRestore));
}
int main(void) {
    @autoreleasepool {
        check(Normal,@"STOP",1,1);
        check(Abort,@"STOP",0,0);
        check(Denied,@"PRIVACY",1,0);
        check(Disconnect,@"LOST",1,0);
        check(LostReply,@"STOP",1,1);
        check(WrongModule,@"NEED_MODULE",0,0);
        check(FailedRestore,@"CHECK_OUTPUT",1,1);
        for (int i=MP_STOP;i<MP_LIMIT;i++) assert(micMessage(micState(i)).length);
        puts("Mac and tablet: probe, cancel, two-way USB, loss, old module, privacy and restore warning OK");
    }
}
