#import "Control.h"

typedef NS_ENUM(NSInteger, MicMode) { MicSimulation, MicBrief, MicLive };

NSString *micCommand(MicMode mode, NSData *dex, NSData *source);
NSString *micMessage(NSString *code);

// The transport carries only a signed-in user's start/stop, fixed helpers
// and status. No recording or playback API is needed by the Mac control UI.
@interface MicBridge : NSObject
@property(atomic) BOOL stopped;
- (NSString *)run:(MicMode)mode control:(MicControl *)control resources:(NSURL *)resources progress:(void (^)(NSString *code))progress;
@end
