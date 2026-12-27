#import <Foundation/Foundation.h>
#import <AudioToolbox/AudioToolbox.h>
#import <CoreAudio/CoreAudio.h>

// All speaker control-plane calls run on the host's serial control queue.
// HAL IDs are process-local and may be recycled; persist only our own UIDs.
typedef AudioObjectID Device;
typedef AudioObjectPropertyScope Scope;
typedef AudioObjectPropertySelector Key;
#define GLOBAL kAudioObjectPropertyScopeGlobal
#define INPUT kAudioObjectPropertyScopeInput
#define OUTPUT kAudioObjectPropertyScopeOutput
#define SYSTEM kAudioObjectSystemObject
#define ADDRESS(key, scope) (AudioObjectPropertyAddress){key, scope, kAudioObjectPropertyElementMain}

OSStatus readProperty(Device obj, Key key, Scope scope, UInt32 *bytes, void *value);
UInt32 scalar(Device obj, Key key, Scope scope);
double rate(Device dev);
id objectProperty(Device dev, Key key);
NSArray<NSNumber *> *objectList(Device obj, Key key, Scope scope);
NSString *deviceUID(Device dev);
NSString *deviceName(Device dev);
Device byUID(NSString *uid);
Device currentOutput(void);
BOOL stereo48(Device dev);
BOOL selectableOutput(Device dev);

// The settings page has four outputs. Both split layouts share one device UID.
typedef NS_ENUM(NSInteger, Playback) { Local, Tablet, Together, Split, SplitTabletRight };
static inline BOOL isSplit(Playback mode) { return mode == Split || mode == SplitTabletRight; }
static inline Playback splitLayout(BOOL tabletRight) { return tabletRight ? SplitTabletRight : Split; }
BOOL readSplitLayout(NSString *uid, Playback *layout);
BOOL switchSplitLayout(NSString *uid, Playback target, NSString **error);
NSString *pairUID(Playback mode);
NSString *routeName(Playback mode);
Device physicalDevice(Playback mode);
Device preparePair(Playback mode, NSString *uid, NSString **error);
BOOL removePair(Playback mode, NSString *uid, NSString **error);
BOOL setOutput(NSString *destination, NSString *expected, NSString **error);
BOOL toneCheck(Playback mode, NSString *destination, NSString **error);

// Signed milliseconds. Negative adds timing to the tablet, positive to Mac mini.
enum { DelayLimit = 200, FramesPerMS = 48 };
BOOL readMacLevel(NSString *uid, Float32 *value, BOOL *muted);
BOOL changeMacLevel(NSString *uid, Float32 value, NSString **error);
BOOL applyPairTiming(NSString *both, NSString *split, int ms, NSString **error);
BOOL readPairTiming(Playback mode, NSString *uid, int *ms);
