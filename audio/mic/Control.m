#import "Control.h"
#import <IOKit/IOKitLib.h>
#import <IOKit/hid/IOHIDDevice.h>

static CFStringRef const controlLoop = CFSTR("io.inyvn.dp.mic-private-hid");

uint32_t micRequestID(void) {
    uint32_t value;
    do { value=arc4random(); } while (!value);
    return value;
}

NSString *micState(int state) {
    return state == MP_UNKNOWN ? @"LOST" : [NSString stringWithUTF8String:mp_name(state)];
}

BOOL micInterface(NSDictionary *p) {
    int vendor=[p[@"VendorID"] intValue];
    return (vendor==0x2717 || vendor==0x18d1) &&
        [p[@"ProductID"] intValue]==0x2d05 && [p[@"Transport"] isEqual:@"USB"] &&
        [p[@"Product"] isEqual:@"Xiaomi Pad 9 Pro Max"] &&
        [p[@"PrimaryUsagePage"] intValue]==MP_HID_PAGE && [p[@"PrimaryUsage"] intValue]==MP_HID_USAGE &&
        [p[@"MaxInputReportSize"] intValue]==MP_HID_BYTES &&
        [p[@"MaxOutputReportSize"] intValue]==MP_HID_BYTES &&
        [p[@"ReportDescriptor"] isEqual:[NSData dataWithBytes:MPDescriptor length:sizeof MPDescriptor]];
}

// Check the location of the one supported physical tablet. Never open a
// keyboard, digitizer, Bluetooth HID, virtual interface or a second tablet.
static NSNumber *uniquePadLocation(void) {
    io_iterator_t entries=IO_OBJECT_NULL;
    if (IOServiceGetMatchingServices(kIOMainPortDefault,IOServiceMatching("IOUSBHostDevice"),&entries)
        !=KERN_SUCCESS) return nil;
    unsigned count=0;
    NSNumber *location=nil;
    io_service_t e;
    while ((e=IOIteratorNext(entries))) {
        CFMutableDictionaryRef props=NULL;
        if (IORegistryEntryCreateCFProperties(e,&props,kCFAllocatorDefault,0)==KERN_SUCCESS) {
            NSDictionary *d=CFBridgingRelease(props);
            int v=[d[@"idVendor"] intValue];
            if ((v==0x2717 || v==0x18d1) && [d[@"idProduct"] intValue]==0x2d05 &&
                [d[@"USB Product Name"] isEqual:@"Xiaomi Pad 9 Pro Max"]) {
                ++count;
                location=d[@"locationID"];
            }
        }
        IOObjectRelease(e);
    }
    IOObjectRelease(entries);
    return count==1 && location.unsignedIntValue ? location : nil;
}

static IOHIDDeviceRef findControl(void) {
    NSNumber *location=uniquePadLocation();
    if (!location) return NULL;
    io_iterator_t entries=IO_OBJECT_NULL;
    CFMutableDictionaryRef match=IOServiceMatching("IOHIDDevice");
    if (!match) return NULL;
    NSDictionary *filter=@{@"PrimaryUsagePage":@(MP_HID_PAGE),@"PrimaryUsage":@(MP_HID_USAGE),
                           @"LocationID":location};
    CFDictionarySetValue(match,CFSTR(kIOPropertyMatchKey),(__bridge CFDictionaryRef)filter);
    if (IOServiceGetMatchingServices(kIOMainPortDefault,match,&entries)!=KERN_SUCCESS) return NULL;
    io_service_t e;
    IOHIDDeviceRef result=NULL;
    unsigned count=0;
    while ((e=IOIteratorNext(entries))) {
        CFMutableDictionaryRef props=NULL;
        if (IORegistryEntryCreateCFProperties(e,&props,kCFAllocatorDefault,0)==KERN_SUCCESS) {
            NSDictionary *d=CFBridgingRelease(props);
            if ([d[@"LocationID"] isEqual:location] && micInterface(d)) {
                if (++count==1) result=IOHIDDeviceCreate(kCFAllocatorDefault,e);
            }
        }
        IOObjectRelease(e);
    }
    IOObjectRelease(entries);
    if (count!=1 && result) { CFRelease(result); result=NULL; }
    return result;
}

struct Exchange {
    MPReport request;
    int state;
    uint8_t buffer[MP_HID_BYTES];
};

static void received(void *context,IOReturn result,void *sender,IOHIDReportType type,
                     uint32_t reportID,uint8_t *bytes,CFIndex length) {
    (void)sender;
    struct Exchange *x=context;
    if (result!=kIOReturnSuccess || type!=kIOHIDReportTypeInput || reportID ||
        length!=sizeof(MPReport) || !bytes || x->state) return;
    MPReport response;
    memcpy(&response,bytes,sizeof response);
    x->state=mp_reply(x->request,response);
}

@implementation MicControl {
    IOHIDDeviceRef _device;
    struct Exchange _exchange;
}

- (int)exchange:(MPReport)request {
    if (!_device || !mp_valid(request)) return MP_UNKNOWN;
    _exchange.request=request;
    _exchange.state=MP_UNKNOWN;
    if (IOHIDDeviceSetReport(_device,kIOHIDReportTypeOutput,0,(const uint8_t *)&request,
                             sizeof request)!=kIOReturnSuccess) return MP_UNKNOWN;
    double deadline=NSProcessInfo.processInfo.systemUptime+0.43;
    while (!_exchange.state && NSProcessInfo.processInfo.systemUptime<deadline) {
        if (CFRunLoopRunInMode(controlLoop,0.035,true)==kCFRunLoopRunFinished) break;
    }
    return _exchange.state;
}

- (NSString *)openWhile:(BOOL (^)(void))wanted {
    if (!wanted()) return @"STOP";
    IOHIDDeviceRef device=findControl();
    if (!device) return @"NEED_MODULE";
    if (IOHIDDeviceOpen(device,kIOHIDOptionsTypeNone)!=kIOReturnSuccess) {
        CFRelease(device);return @"USB";
    }
    _device=device;
    IOHIDDeviceRegisterInputReportCallback(device,_exchange.buffer,sizeof _exchange.buffer,
                                            received,&_exchange);
    IOHIDDeviceScheduleWithRunLoop(device,CFRunLoopGetCurrent(),controlLoop);
    int status=[self exchange:mp_request(MPProbe,micRequestID(),1)];
    if (!wanted()) return @"STOP";
    if (status==MP_READY) return @"READY";
    return status==MP_BUSY ? @"BUSY" : @"USB";
}

- (NSString *)prepareWhile:(BOOL (^)(void))wanted {
    @try { return [self openWhile:wanted]; }
    @finally { [self close]; }
}

- (void)close {
    if (!_device) return;
    IOHIDDeviceUnscheduleFromRunLoop(_device,CFRunLoopGetCurrent(),controlLoop);
    IOHIDDeviceRegisterInputReportCallback(_device,_exchange.buffer,sizeof _exchange.buffer,NULL,NULL);
    IOHIDDeviceClose(_device,kIOHIDOptionsTypeNone);
    CFRelease(_device);
    _device=NULL;
}
@end
