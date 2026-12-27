#import <Foundation/Foundation.h>

// All operations except lostServer run on the sound host's serial USB queue.
// Preparing a transport never runs an Android shell or opens an audio stream.
@interface MicControl : NSObject
@property(nonatomic, readonly, copy) NSString *tool;
@property(nonatomic, readonly, copy) NSArray<NSString *> *destination;
- (NSString *)prepareWhile:(BOOL (^)(void))wanted;
- (BOOL)lostServer;
- (void)close;
@end

NSString *micTransportID(NSString *devices, NSString *serial);
NSTask *micProcess(NSString *tool, NSArray *arguments, NSPipe *out, NSPipe *in);
void finishMicTask(NSTask *task);
