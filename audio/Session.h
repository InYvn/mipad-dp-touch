#import "Preview.h"

// Use only from the host's serial queue. Respect manual changes in System Settings.
@interface SpeakerSession : NSObject
@property(nonatomic) BOOL tabletRight;
@property(nonatomic, readonly, copy) NSString *original;
@property(nonatomic, readonly, copy) NSString *selected;
- (void)observe;
- (NSString *)choose:(Playback)mode;
- (NSString *)restore;
- (NSString *)addPairs;
- (NSString *)removePairs;
- (NSString *)preview:(Playback)mode decibels:(float)level state:(PreviewState *)state
            progress:(PreviewProgress)progress;
@end
