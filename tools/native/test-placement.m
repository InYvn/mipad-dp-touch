// Offline: every display read, service check and write uses local test state.
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#include <assert.h>
#include <unistd.h>

static NSArray *desktop;
static uint32_t tablet, moved;
static int px, py, begins, cancels, commits, checks, reads;
static int failService, changeAt;
static BOOL rejectOrigin, rejectCommit, noReadback;
static NSArray *Snapshot(void) {
    return ++reads==changeAt ? @[] : desktop;
}
static BOOL SameService(CGDirectDisplayID d,uint64_t serviceID) {
    assert(d==tablet && serviceID==123);
    return ++checks!=failService;
}
static CGError Begin(CGDisplayConfigRef *cfg) {
    begins++;
    assert(begins==1);
    *cfg=(CGDisplayConfigRef)&begins;
    return kCGErrorSuccess;
}
static CGError Origin(CGDisplayConfigRef cfg,CGDirectDisplayID did,int32_t x,int32_t y) {
    assert(cfg && !moved);
    moved=did; px=x; py=y;
    return rejectOrigin ? kCGErrorFailure : kCGErrorSuccess;
}
static void Cancel(CGDisplayConfigRef cfg) {
    assert(cfg && !commits);
    cancels++;
}
static CGError Complete(CGDisplayConfigRef cfg,CGConfigureOption option) {
    commits++;
    assert(cfg && option==kCGConfigureForSession && !cancels && commits==1);
    if (rejectCommit) return kCGErrorFailure;
    if (!noReadback) {
        NSMutableArray *screens=[NSMutableArray array];
        for (NSDictionary *s in desktop) {
            NSMutableDictionary *d=[s mutableCopy];
            if ([s[@"id"] unsignedIntValue]==moved) {
                assert(![s[@"main"] boolValue]);
                d[@"x"]=@(px); d[@"y"]=@(py);
            }
            [screens addObject:d];
        }
        desktop=screens;
    }
    return kCGErrorSuccess;
}
#define CGBeginDisplayConfiguration Begin
#define CGConfigureDisplayOrigin Origin
#define CGCancelDisplayConfiguration Cancel
#define CGCompleteDisplayConfiguration Complete
#define usleep(usec) ((void)0)
#include "placement.h"

static NSMutableDictionary *Screen(uint32_t did,BOOL pad,BOOL main,int x,int y) {
    return [@{@"id":@(did),@"vendor":@(pad ? 25001 : 14),@"model":@(pad ? 4 : 20),
              @"serial":@(pad ? 12 : 10),@"builtin":@NO,@"active":@YES,@"asleep":@NO,
              @"mirrored":@NO,@"mirror":@0,@"main":@(main),@"rotation":@0,
              @"x":@(main ? 0 : x),@"y":@(main ? 0 : y),
              @"w":@(pad ? 1704 : 2560),@"h":@(pad ? 1136 : 1440),
              @"pixelWidth":@(pad ? 3408 : 2560),@"pixelHeight":@(pad ? 2272 : 1440),
              @"hz":@(pad ? 120 : 72)} mutableCopy];
}
static NSArray *Pair(uint32_t tid,BOOL tabletMain,int x,int y) {
    return @[Screen(tid,YES,tabletMain,x,y),Screen(3,NO,!tabletMain,x,y)];
}
static void Reset(NSArray *after,uint32_t tid) {
    desktop=after; tablet=tid;
    moved=begins=cancels=commits=checks=reads=failService=changeAt=0;
    rejectOrigin=rejectCommit=noReadback=NO;
}

// During a real restart the 1704 x 1136 tablet passed through a factory
// mode of 2560 x 1440, the very same dimensions as the external display.
static void CheckEqualSizeCycle(void) {
    for (int tabletMain=0;tabletMain<2;tabletMain++) {
        int mw=tabletMain ? 1704 : 2560, mh=tabletMain ? 1136 : 1440;
        int sw=tabletMain ? 2560 : 1704, sh=tabletMain ? 1440 : 1136;
        for (int side=0;side<4;side++) {
            int span=side<2 ? mh-sh : mw-sw;
            int offsets[]={0,span/2,span,24,-19};
            for (int k=0;k<5;k++) {
                int x=side<2 ? (side==0 ? -sw : mw) : offsets[k];
                int y=side<2 ? offsets[k] : (side==2 ? -sh : mh);
                NSArray *before=Pair(2,tabletMain,x,y);
                NSArray *factory=Pair(8,tabletMain,2560,0);
                factory[0][@"w"]=@2560; factory[0][@"h"]=@1440;
                Reset(factory,8);
                RestoreResult reset=RestoreArrangement(before,2,8,123);
                assert(reset.unchanged || reset.restored);
                NSArray *onLaunch=desktop;
                Reset(Pair(2,tabletMain,mw,0),2);
                RestoreResult apply=RestoreArrangement(onLaunch,8,2,123);
                assert(apply.unchanged || apply.restored);
                NSDictionary *secondary=desktop[tabletMain ? 1 : 0];
                assert([secondary[@"x"] intValue]==x && [secondary[@"y"] intValue]==y);
            }
        }
    }
    // If keeping the original offset would disconnect the two screens,
    // a valid edge alignment takes precedence.
    assert(PlacementOffset(1800,1800,900,900)==0);
    assert(PlacementOffset(-1200,-2400,900,900)==0);
}

int main(void) {
    @autoreleasepool {
        CheckEqualSizeCycle();
        // A user rearranges the desktop after launch. On exit and on the
        // following launch it is this latest position that must survive.
        for (int main=0;main<2;main++) {
            int mw=main ? 1704 : 2560, mh=main ? 1136 : 1440;
            int sw=main ? 2560 : 1704, sh=main ? 1440 : 1136;
            int origins[][2]={{-sw,-19},{mw,31},{28,-sh},{-100,mh}};
            for (int k=0;k<4;k++) {
                int x=origins[k][0],y=origins[k][1];
                NSArray *manual=Pair(2,main,x,y);
                Reset(Pair(8,main,mw,0),8);
                RestoreResult reset=RestoreArrangement(manual,2,8,123);
                assert(reset.restored && commits==1 && moved==(main ? 3 : 8) && px==x && py==y);
                NSArray *factory=desktop;
                Reset([Pair(2,main,0,-sh) reverseObjectEnumerator].allObjects,2);
                RestoreResult apply=RestoreArrangement(factory,8,2,123);
                assert(apply.restored && commits==1 && moved==(main ? 3 : 2) && px==x && py==y);
                Reset(manual,2);
                RestoreResult same=RestoreArrangement(manual,2,2,123);
                assert([RestoreStatus(same) isEqual:@"unchanged"] && !begins);
            }
        }
        NSArray *baseline=Pair(2,YES,-2560,-152);
        NSArray *scaled=Pair(2,YES,1368,0);
        scaled[0][@"w"]=@1368; scaled[0][@"h"]=@912;
        Reset(scaled,2);
        assert(RestoreArrangement(baseline,2,2,123).restored && px==-2560 && py==-264);
        for (NSDictionary *bad in @[@{@"serial":@888},@{@"rotation":@90},@{@"mirrored":@YES},
                                      @{@"asleep":@YES},@{@"active":@NO},@{@"id":@4},
                                      @{@"x":@0.25},@{@"x":@1705},@{@"x":@-5},@{@"y":@1136},
                                      @{@"w":@1920},@{@"hz":@60}]) {
            NSArray *screens=Pair(2,YES,1704,0);
            [screens[1] addEntriesFromDictionary:bad];
            Reset(screens,2);
            assert(!RestoreArrangement(baseline,2,2,123).attempted && !begins);
        }
        for (NSString *key in @[@"main",@"asleep",@"mirrored",@"mirror",@"active",@"x",@"w"]) {
            NSArray *screens=Pair(2,YES,1704,0);
            [screens[1] removeObjectForKey:key];
            Reset(screens,2);
            assert(!RestoreArrangement(baseline,2,2,123).attempted && !begins);
        }
        Reset(Pair(2,YES,1704,0),2);
        assert(!RestoreArrangement(Pair(2,YES,-5,0),2,2,123).attempted && !begins);
        assert(!RestoreArrangement(baseline,2,2,0).attempted && !begins);
        for (NSArray *other in @[@[],@[baseline[0]],Pair(2,NO,2560,0),
                                   [baseline arrayByAddingObject:Screen(9,NO,NO,1704,0)]]) {
            Reset(other,2);
            assert(!RestoreArrangement(baseline,2,2,123).attempted && !begins);
        }
        for (int k=0;k<8;k++) {
            Reset(Pair(2,YES,1704,0),2);
            if (k==0) changeAt=2;
            if (k==1) failService=1;
            if (k==2) rejectOrigin=YES;
            if (k==3) failService=2;
            if (k==4) changeAt=4;
            if (k==5) rejectCommit=YES;
            if (k==6) noReadback=YES;
            if (k==7) changeAt=3;
            RestoreResult result=RestoreArrangement(baseline,2,2,123);
            assert(!result.restored && result.error);
            assert(commits==(k==5 || k==6) && cancels==(k>=2 && k<=4));
        }
        puts("PASS EDID layout: 40 equal-size cycles, both main roles, four sides, latest offsets, renumbering, scale and interruption");
    }
    return 0;
}
