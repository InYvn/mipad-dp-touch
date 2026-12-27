#import "Preview.h"
#include "Alignment.h"

// The only host microphone entry point. Always requires an explicit independent
// device UID, a click on Measure and the system's authorization for this app.
NSString *measureSpeakers(NSString *inputUID, float level, PreviewState *state,
                          PreviewProgress progress, Alignment *answer);
