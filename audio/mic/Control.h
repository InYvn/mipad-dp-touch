#import <Foundation/Foundation.h>
#import "../../tablet/microphone/UsbControl.h"

// Operations are scoped to a single block on the host's serial USB queue.
// A readiness probe never requests a session and keeps no HID device open.
@interface MicControl : NSObject
- (NSString *)prepareWhile:(BOOL (^)(void))wanted;
- (NSString *)openWhile:(BOOL (^)(void))wanted;
- (int)exchange:(MPReport)request;
- (void)close;
@end

BOOL micInterface(NSDictionary *properties);
uint32_t micRequestID(void);
NSString *micState(int state);
