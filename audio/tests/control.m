/* No live HID devices. Exercise the exact transport gates and tablet policy. */
#import "../mic/Control.h"
#include "../../tablet/microphone/listener.h"
#include <assert.h>

static void interfaceTests(void) {
    NSDictionary *d=@{@"Product":@"Xiaomi Pad 9 Pro Max", @"Transport":@"USB",
        @"ProductID":@0x2d05, @"VendorID":@0x2717, @"PrimaryUsagePage":@(MP_HID_PAGE),
        @"PrimaryUsage":@(MP_HID_USAGE), @"ReportDescriptor":[NSData dataWithBytes:MPDescriptor
        length:sizeof MPDescriptor], @"MaxInputReportSize":@16, @"MaxOutputReportSize":@16};
    assert(micInterface(d));
    for (NSString *key in d) {
        NSMutableDictionary *m=[d mutableCopy];
        [m removeObjectForKey:key];assert(!micInterface(m));
    }
    NSMutableDictionary *p=[d mutableCopy];
    p[@"VendorID"]=@0x18d1;assert(micInterface(p));
    p[@"PrimaryUsagePage"]=@13;
    p[@"PrimaryUsage"]=@2;assert(!micInterface(p));
    p[@"PrimaryUsage"]=@4;assert(!micInterface(p));
    p[@"PrimaryUsagePage"]=@1;p[@"PrimaryUsage"]=@6;assert(!micInterface(p));
    p=[d mutableCopy];p[@"Transport"]=@"Bluetooth";assert(!micInterface(p));
    p=[d mutableCopy];p[@"ReportDescriptor"]=[NSData data];assert(!micInterface(p));
}

static void reports(void) {
    MPReport probe=mp_request(MPProbe,micRequestID(),1), reply=probe;
    assert(mp_valid(probe) && !mp_reply(probe,reply));
    reply.state=MP_READY;
    assert(mp_reply(probe,reply)==MP_READY && !mp_valid(reply));
    for (size_t i=0;i<sizeof(MPReport);++i) {
        MPReport stale=reply;
        ((uint8_t *)&stale)[i]^=0x80;
        assert(!mp_reply(probe,stale));
    }
    for (int i=0;i<=255;++i) {
        MPReport r=mp_request(i,1,1);
        assert(!!mp_valid(r)==(i>=MPProbe && i<=MPStatus));
    }
    assert(!mp_valid(mp_request(MPStart,1,0)));
    assert(!mp_valid(mp_request(MPStart,0,1)));
    assert(![micState(MP_LOST) isEqual:@""]);
}

static void lifecycle(void) {
    struct MPListener s={0};
    enum MPAction action;
    #define run(op,id,n,t) mp_decide(&s,mp_request(op,id,n),t,&action)
    assert(run(MPProbe,10,1,0)==MP_READY && action==MPNothing && !s.running);
    assert(run(MPPulse,10,2,10)==MP_LOST && action==MPNothing);
    assert(run(MPStart,10,2,10)==MP_LOST && action==MPNothing);
    assert(run(MPStart,10,1,20)==MP_START && action==MPLaunch);
    assert(run(MPStart,10,1,30)==MP_BUSY && action==MPNothing);
    assert(run(MPStart,11,1,40)==MP_BUSY && action==MPNothing);
    assert(run(MPEnd,11,2,50)==MP_LOST && action==MPNothing);
    mp_status(&s,"WAIT");
    assert(run(MPPulse,10,2,250)==MP_WAIT && action==MPRenew);
    mp_status(&s,"LIVE");
    assert(run(MPStatus,10,3,600)==MP_LIVE && action==MPNothing);
    assert(run(MPPulse,10,2,900)==MP_LOST && action==MPNothing);
    assert(!mp_expired(&s,1299));
    // No message, replay or status query can extend the lease.
    assert(run(MPPulse,10,4,1300)==MP_CLOSING && action==MPRelease);
    assert(run(MPPulse,10,5,1310)==MP_CLOSING && action==MPNothing);
    mp_status(&s,"STOP");
    mp_finished(&s);
    assert(run(MPStatus,10,6,1400)==MP_CHECK_OUTPUT);
    assert(run(MPStart,10,1,1420)==MP_LOST);
    // A new connection needs no pairing or secret.
    assert(run(MPStart,24,1,1500)==MP_START && action==MPLaunch);
    mp_status(&s,"LIVE");
    assert(run(MPEnd,24,2,1600)==MP_CLOSING && action==MPRelease);
    mp_status(&s,"RESTORED");mp_status(&s,"STOP");mp_finished(&s);
    assert(run(MPStatus,24,3,1650)==MP_STOP);
    assert(run(MPStart,27,1,2500)==MP_START && action==MPLaunch);
    mp_status(&s,"PRIVACY");mp_status(&s,"STOP");mp_finished(&s);
    assert(run(MPPulse,27,2,2560)==MP_PRIVACY && action==MPNothing);
    assert(run(MPStart,33,1,3550)==MP_START);
    mp_status(&s,"LIVE");mp_status(&s,"MUTED");mp_status(&s,"RESTORED");
    mp_finished(&s);
    assert(run(MPStatus,33,2,3800)==MP_MUTED);
    assert(run(MPStart,34,1,4400)==MP_START);
    s.expires=INT64_MAX;
    assert(mp_expired(&s,4400+3610000));
    #undef run
}

int main(void) {
    @autoreleasepool {
        interfaceTests();reports();lifecycle();
        puts("USB control: exact vendor collection, stale messages, lease, stop, privacy and restoration OK");
    }
}
