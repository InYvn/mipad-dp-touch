#import "Control.h"

NSString *micMessage(NSString *code);

@interface MicBridge : NSObject
@property(atomic) BOOL stopped;
- (NSString *)runWithControl:(MicControl *)control wanted:(BOOL (^)(void))wanted
                   progress:(void (^)(NSString *code))progress;
@end
