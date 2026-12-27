#import "Session.h"

@interface SpeakerSession ()
@property(nonatomic, readwrite, copy) NSString *original;
@property(nonatomic, readwrite, copy) NSString *selected;
@end

@implementation SpeakerSession
- (void)observe {
    if (!self.selected) return;
    NSString *current = deviceUID(currentOutput());
    if (current && ![current isEqual:self.selected]) {
        self.original = nil;
        self.selected = nil;
    }
}

- (NSString *)choose:(Playback)mode {
    [self observe];
    NSString *prior = deviceUID(currentOutput());
    if (!prior) return @"没有可恢复的输出，已取消切换。";
    NSString *error = nil;
    if (mode == Split) mode = splitLayout(self.tabletRight);
    BOOL pair = mode == Together || isSplit(mode);
    NSString *uid = pair ? pairUID(mode) : deviceUID(physicalDevice(mode));
    BOOL fresh = pair && !byUID(uid);
    Device d = pair ? preparePair(mode, uid, &error) : byUID(uid);
    if (!d) return error ?: @"未找到唯一的输出设备。";
    BOOL ok = (!pair || verifyChannelMap(mode, uid, &error)) && setOutput(uid, prior, &error);
    if (!ok) {
        if (fresh) removePair(mode, uid, NULL);
        return error ?: @"系统未接受所选输出。";
    }
    if (![prior isEqual:uid]) {
        if (!self.original) self.original = prior;
        self.selected = uid;
        if ([self.original isEqual:uid]) self.selected = self.original = nil;
    }
    return nil;
}

- (NSString *)restore {
    [self observe];
    if (!self.selected) return nil;
    NSString *error = nil;
    if (!setOutput(self.original, self.selected, &error)) return error;
    self.selected = self.original = nil;
    return nil;
}

- (NSString *)addPairs {
    NSString *error = nil;
    Playback layouts[] = {Together, splitLayout(self.tabletRight)};
    BOOL fresh[2] = {0};
    for (int i = 0; i < 2; ++i) {
        Playback mode = layouts[i];
        NSString *uid = pairUID(mode);
        fresh[i] = !byUID(uid);
        if (!preparePair(mode, uid, &error) || !verifyChannelMap(mode, uid, &error)) {
            for (int j = 0; j <= i; ++j)
                if (fresh[j]) removePair(layouts[j], pairUID(layouts[j]), NULL);
            return error ?: @"配对未完成。";
        }
    }
    return nil;
}

- (NSString *)removePairs {
    [self observe];
    NSString *active = deviceUID(currentOutput());
    if ([active isEqual:pairUID(Together)] || [active isEqual:pairUID(Split)] ||
        [self.original isEqual:pairUID(Together)] || [self.original isEqual:pairUID(Split)])
        return @"请先退出组合输出，再移除组合。";
    NSString *error = nil;
    Playback layout = splitLayout(self.tabletRight);
    if (!removePair(Together, pairUID(Together), &error) ||
        !removePair(layout, pairUID(layout), &error)) return error;
    return nil;
}

- (NSString *)preview:(Playback)mode decibels:(float)level state:(PreviewState *)state
            progress:(PreviewProgress)progress {
    NSString *error = nil;
    if (mode == Split) mode = splitLayout(self.tabletRight);
    BOOL pair = isSplit(mode) || mode == Together;
    NSString *uid = pair ? [pairUID(mode) stringByAppendingFormat:@".preview.%@", NSUUID.UUID.UUIDString]
                         : deviceUID(physicalDevice(mode));
    if (pair && !preparePair(mode, uid, &error)) return error;
    @try {
        if (!atomic_load(&state->cancelled) &&
            !previewOutput(mode, uid, level, state, progress, &error) && !error)
            error = @"未能生成试听信号。";
    } @finally {
        if (pair) removePair(mode, uid, &error);
    }
    return error;
}
@end
