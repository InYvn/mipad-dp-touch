// Work only with the snapshots bracketing a single verified IOAV transition.
// The caller also checks the retained service and the live topology at commit.
#pragma once
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#include <math.h>
#include <unistd.h>

typedef struct {
    CGDirectDisplayID secondary;
    int32_t x, y;
    BOOL moved;
} Placement;

static BOOL IndependentScreen(NSDictionary *s) {
    for (NSString *key in @[@"id",@"main",@"active",@"asleep",@"mirrored",@"mirror",@"builtin"]) {
        if (![s[key] isKindOfClass:NSNumber.class]) return NO;
    }
    if (![s[@"id"] unsignedIntValue] || ![s[@"active"] boolValue] ||
        [s[@"asleep"] boolValue] || [s[@"mirrored"] boolValue] || [s[@"mirror"] unsignedIntValue])
        return NO;
    for (NSString *key in @[@"x",@"y",@"w",@"h"]) {
        if (![s[key] isKindOfClass:NSNumber.class]) return NO;
        double n=[s[key] doubleValue];
        if (!isfinite(n) || trunc(n)!=n || fabs(n)>100000) return NO;
    }
    return [s[@"w"] intValue]>0 && [s[@"h"] intValue]>0 &&
        ([s[@"main"] boolValue] == (![s[@"x"] intValue] && ![s[@"y"] intValue]));
}

// Preserve custom offsets verbatim. If re-enumeration also changes the tablet's
// logical size, retain edge and centre alignment without selecting a mode.
static int32_t PlacementOffset(int32_t offset,int32_t oldSpan,int32_t mainSize,int32_t subSize) {
    int32_t span=mainSize-subSize;
    if (oldSpan==span || offset==0) return offset;
    // The factory mode may temporarily make both screens the same size.
    // Collapsing every alignment to zero here loses the user's position on
    // the next launch. Keep the exact offset while the edges still overlap.
    if (span==0 && abs(offset)<mainSize) return offset;
    if (offset==oldSpan) return span;
    if (abs(2*offset-oldSpan)<=1) return (int32_t)floor(span/2.);
    return offset;
}

static Placement PairPlacement(NSArray *before,NSArray *after,
                               CGDirectDisplayID oldTablet,CGDirectDisplayID newTablet) {
    Placement skip={0};
    if (before.count!=2 || after.count!=2 || !oldTablet || !newTablet) return skip;
    int i=[before[0][@"id"] unsignedIntValue]==oldTablet ? 0 : 1;
    int j=[after[0][@"id"] unsignedIntValue]==newTablet ? 0 : 1;
    NSDictionary *pad=before[i], *now=after[j], *other=before[1-i], *peer=after[1-j];
    if ([pad[@"id"] unsignedIntValue]!=oldTablet || [now[@"id"] unsignedIntValue]!=newTablet ||
        [other[@"id"] unsignedIntValue]==oldTablet || [peer[@"id"] unsignedIntValue]==newTablet ||
        [pad[@"builtin"] boolValue] || [now[@"builtin"] boolValue] ||
        ([pad[@"vendor"] isEqual:other[@"vendor"]] && [pad[@"model"] isEqual:other[@"model"]]))
        return skip;
    if (!IndependentScreen(pad) || !IndependentScreen(now) ||
        !IndependentScreen(other) || !IndependentScreen(peer)) return skip;
    // Only the tablet may get a new display number. Its physical IOAV service
    // and EDID were verified separately. Never follow another changing screen.
    for (NSString *key in @[@"vendor",@"model",@"rotation",@"main",@"builtin"]) {
        if (![pad[key] isEqual:now[key]] || ![other[key] isEqual:peer[key]]) return skip;
    }
    for (NSString *key in @[@"id",@"serial",@"w",@"h",@"pixelWidth",@"pixelHeight",@"hz"]) {
        if (![other[key] isEqual:peer[key]]) return skip;
    }
    BOOL tabletMain=[pad[@"main"] boolValue];
    if (tabletMain==[other[@"main"] boolValue]) return skip;
    NSDictionary *main=tabletMain ? pad : other, *sub=tabletMain ? other : pad;
    NSDictionary *newMain=tabletMain ? now : peer, *newSub=tabletMain ? peer : now;
    int x=[sub[@"x"] intValue], y=[sub[@"y"] intValue];
    int w=[sub[@"w"] intValue], h=[sub[@"h"] intValue];
    int mw=[main[@"w"] intValue], mh=[main[@"h"] intValue];
    int sw=[newSub[@"w"] intValue], sh=[newSub[@"h"] intValue];
    int aw=[newMain[@"w"] intValue], ah=[newMain[@"h"] intValue];
    int sx=[newSub[@"x"] intValue], sy=[newSub[@"y"] intValue];
    // Overlaps and gaps can occur while the desktop is still reconfiguring.
    if (!(((sx==-sw || sx==aw) && sy>-sh && sy<ah) ||
          ((sy==-sh || sy==ah) && sx>-sw && sx<aw))) return skip;
    if ((x==-w || x==mw) && y>-h && y<mh) {
        x=x<0 ? -sw : aw;
        y=PlacementOffset(y,mh-h,ah,sh);
        if (y<=-sh || y>=ah) return skip;
    } else if ((y==-h || y==mh) && x>-w && x<mw) {
        y=y<0 ? -sh : ah;
        x=PlacementOffset(x,mw-w,aw,sw);
        if (x<=-sw || x>=aw) return skip;
    } else return skip;
    BOOL moved=x!=sx || y!=sy;
    return (Placement){[newSub[@"id"] unsignedIntValue],x,y,moved};
}

typedef struct {
    BOOL attempted;
    BOOL restored;
    BOOL unchanged;
    __unsafe_unretained NSString *error;
} RestoreResult;

static NSString *RestoreStatus(RestoreResult r) {
    if (r.unchanged) return @"unchanged";
    if (r.attempted) return r.restored ? @"restored" : @"failed";
    return @"not-attempted";
}

// Restore only an observed reflow of the same extended pair. No saved
// preference, no modeset, no change of main display and no retrying writes.
static NSArray *Snapshot(void);
static BOOL SameService(CGDirectDisplayID d,uint64_t originalID);

static RestoreResult RestoreArrangement(NSArray *before, CGDirectDisplayID previousID,
                                        CGDirectDisplayID currentID, uint64_t serviceID) {
    RestoreResult r={0};
    if (before.count!=2 || !previousID || !currentID || !serviceID) return r;
    // EDID readback can precede the WindowServer arrangement update. Allow
    // it to settle briefly. A changing desktop is not safe to overwrite.
    usleep(150000);
    NSArray *stable=Snapshot();
    usleep(100000);
    if (![stable isEqualToArray:Snapshot()]) {
        r.error=@"desktop changed during readback";
        return r;
    }
    Placement p=PairPlacement(before,stable,previousID,currentID);
    if (!p.secondary) { r.error=@"unverified pair"; return r; }
    if (!p.moved) { r.unchanged=YES; return r; }
    r.attempted=YES;
    CGDisplayConfigRef cfg=NULL;
    if (!SameService(currentID,serviceID) || ![stable isEqualToArray:Snapshot()] ||
        CGBeginDisplayConfiguration(&cfg)!=kCGErrorSuccess || !cfg) {
        r.error=@"display changed or configuration unavailable";
        return r;
    }
    if (CGConfigureDisplayOrigin(cfg,p.secondary,p.x,p.y)!=kCGErrorSuccess ||
        !SameService(currentID,serviceID) || ![stable isEqualToArray:Snapshot()]) {
        CGCancelDisplayConfiguration(cfg);
        r.error=@"origin restore cancelled";
        return r;
    }
    if (CGCompleteDisplayConfiguration(cfg,kCGConfigureForSession)!=kCGErrorSuccess) {
        r.error=@"origin restore rejected";
        return r;
    }
    for (int i=0;i<8;i++) {
        Placement actual=PairPlacement(before,Snapshot(),previousID,currentID);
        if (actual.secondary==p.secondary && !actual.moved && actual.x==p.x && actual.y==p.y &&
            SameService(currentID,serviceID)) {
            r.restored=YES;
            return r;
        }
        usleep(75000);
    }
    r.error=@"origin readback mismatch";
    return r;
}
