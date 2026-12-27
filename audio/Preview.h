#import "Routes.h"
#include <stdatomic.h>

typedef struct {
    atomic_bool cancelled;
    atomic_int offsetMS;
    BOOL pulses;
} PreviewState;

typedef void (^PreviewProgress)(NSString *message);
BOOL previewOutput(Playback mode, NSString *uid, float levelDB, PreviewState *state,
                   PreviewProgress progress, NSString **error);
BOOL verifyChannelMap(Playback mode, NSString *uid, NSString **error);
#ifdef DPT_TEST_ALIGNMENT
BOOL playAlignmentSignals(NSString *uid, float levelDB, PreviewState *state, NSString **error);
#endif
BOOL verifyPulseTiming(void);
BOOL verifyPreviewSamples(BOOL requireSpeech);
