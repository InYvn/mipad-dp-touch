#import "../Routes.h"
#include "Demand.h"

MicInput tabletInput(BOOL includeClients);
#ifdef DPT_TEST_ALIGNMENT
NSArray<NSDictionary *> *measurementInputs(void);
BOOL validMeasurementInput(Device device, NSString *uid);
#endif
BOOL sessionUnlocked(void);
