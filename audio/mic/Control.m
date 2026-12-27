#import "Control.h"
#import <IOKit/IOKitLib.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>

static NSString *const privatePort = @"5056";

NSString *micTransportID(NSString *devices, NSString *serial) {
    if (!serial.length) return nil;
    NSString *match = nil;
    NSRegularExpression *pattern = [NSRegularExpression regularExpressionWithPattern:
        @"^(\\S+)\\s+device\\s+.*\\busb:\\S+\\s+.*\\bmodel:M367FC\\s+device:yingtian\\s+transport_id:([1-9][0-9]{0,9})\\s*$"
        options:0 error:NULL];
    for (NSString *line in [devices componentsSeparatedByString:@"\n"]) {
        NSTextCheckingResult *r = [pattern firstMatchInString:line options:0 range:NSMakeRange(0,line.length)];
        if (!r) continue;
        if (match || ![[line substringWithRange:[r rangeAtIndex:1]] isEqual:serial]) return nil;
        match = [line substringWithRange:[r rangeAtIndex:2]];
    }
    return match;
}

static id property(io_service_t entry, CFStringRef key) {
    return CFBridgingRelease(IORegistryEntryCreateCFProperty(entry, key, kCFAllocatorDefault, 0));
}

static BOOL validSerial(NSString *serial) {
    return [serial isKindOfClass:NSString.class] && serial.length >= 4 && serial.length <= 64 &&
        [serial rangeOfString:@"^[A-Za-z0-9][A-Za-z0-9_.-]*\\z" options:NSRegularExpressionSearch].location == 0;
}

// The audio endpoint is the trigger. Pin the ADB transport independently
// to the same supported USB hardware. Never accept a wireless serial.
static NSString *tabletSerial(void) {
    io_iterator_t entries = IO_OBJECT_NULL;
    if (IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("IOUSBHostDevice"),
                                     &entries) != KERN_SUCCESS) return nil;
    NSString *serial = nil;
    unsigned count = 0;
    io_service_t entry;
    while ((entry = IOIteratorNext(entries))) {
        int vendor = [property(entry, CFSTR("idVendor")) intValue];
        if ((vendor == 0x18d1 || vendor == 0x2717) &&
            [property(entry, CFSTR("idProduct")) intValue] == 0x2d05 &&
            [property(entry, CFSTR("USB Product Name")) isEqual:@"Xiaomi Pad 9 Pro Max"]) {
            ++count;
            serial = property(entry, CFSTR("USB Serial Number"));
        }
        IOObjectRelease(entry);
    }
    BOOL unique = count == 1 && IOIteratorIsValid(entries);
    IOObjectRelease(entries);
    return unique && validSerial(serial) ? serial : nil;
}

NSTask *micProcess(NSString *tool, NSArray *arguments, NSPipe *out, NSPipe *in) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:tool];
    task.arguments = arguments;
    task.standardOutput = out ? (id)out : NSFileHandle.fileHandleWithNullDevice;
    task.standardInput = in ? (id)in : NSFileHandle.fileHandleWithNullDevice;
    task.standardError = NSFileHandle.fileHandleWithNullDevice;
    NSMutableDictionary *env = [NSProcessInfo.processInfo.environment mutableCopy];
    [env removeObjectsForKeys:@[@"ADB_SERVER_SOCKET", @"ANDROID_ADB_SERVER_ADDRESS",
        @"ANDROID_ADB_SERVER_PORT", @"ANDROID_SERIAL", @"ADB_TRACE", @"ADB_VENDOR_KEYS"]];
    env[@"ADB_MDNS"] = @"0";
    env[@"ADB_MDNS_AUTO_CONNECT"] = @"0";
    env[@"ADB_LOCAL_TRANSPORT_MAX_PORT"] = @"0";
    task.environment = env;
    return task;
}

void finishMicTask(NSTask *task) {
    if (!task.running) return;
    [task terminate];
    for (int i = 0; i < 25 && task.running; ++i) usleep(20000);
    if (task.running) kill(task.processIdentifier, SIGKILL);
}

// Treat ambiguous failures as occupied. Never replace a pre-existing server.
static BOOL portVacant(NSString *port) {
    struct sockaddr_in addr = {.sin_len = sizeof addr, .sin_family = AF_INET,
        .sin_port = htons((uint16_t)port.intValue), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return NO;
    BOOL vacant = NO;
    if (fcntl(fd, F_SETFL, O_NONBLOCK) == 0 &&
        connect(fd, (struct sockaddr *)&addr, sizeof addr) < 0) {
        if (errno == ECONNREFUSED) vacant = YES;
        else if (errno == EINPROGRESS) {
            struct pollfd p = {.fd=fd, .events=POLLOUT};
            int error = 0;
            socklen_t len = sizeof error;
            vacant = poll(&p,1,100) > 0 && !getsockopt(fd,SOL_SOCKET,SO_ERROR,&error,&len)
                     && error == ECONNREFUSED;
        }
    }
    close(fd);
    return vacant;
}

@interface MicControl ()
@property(nonatomic, readwrite, copy) NSString *tool;
@property(nonatomic, readwrite, copy) NSArray<NSString *> *destination;
@property(atomic, strong) NSTask *owned;
@property(nonatomic, copy) NSString *ownedSerial;
@end

@implementation MicControl
- (NSString *)findTool {
    for (NSString *file in @[@"~/.local/bin/adb", @"~/Library/Android/sdk/platform-tools/adb",
                              @"/opt/homebrew/bin/adb", @"/usr/local/bin/adb"]) {
        if ([NSFileManager.defaultManager isExecutableFileAtPath:file.stringByExpandingTildeInPath])
            return file.stringByExpandingTildeInPath;
    }
    return nil;
}
- (NSString *)serial { return tabletSerial(); }
- (BOOL)hasKey {
    return [NSFileManager.defaultManager isReadableFileAtPath:@"~/.android/adbkey".stringByExpandingTildeInPath];
}
- (BOOL)vacant:(NSString *)port { return portVacant(port); }

- (NSString *)devices:(NSArray *)server wanted:(BOOL (^)(void))wanted {
    NSPipe *out = [NSPipe pipe];
    NSTask *proc = micProcess(self.tool, [server arrayByAddingObjectsFromArray:@[@"devices", @"-l"]], out, nil);
    if (![proc launchAndReturnError:NULL]) return nil;
    // The first client after login may wait for USB authorization and
    // process initialization. Cancellation still wins on each 20 ms tick.
    double end = NSProcessInfo.processInfo.systemUptime + 4;
    while (proc.running && wanted() && NSProcessInfo.processInfo.systemUptime < end) usleep(20000);
    if (proc.running) { finishMicTask(proc); return nil; }
    if (proc.terminationStatus) return nil;
    return [[NSString alloc] initWithData:[out.fileHandleForReading readDataToEndOfFile] encoding:NSUTF8StringEncoding];
}

- (BOOL)lostServer {
    NSTask *task = self.owned;
    return task && !task.running;
}
- (void)close {
    finishMicTask(self.owned);
    self.owned = nil;
    self.ownedSerial = nil;
    self.destination = nil;
}

- (NSString *)prepareWhile:(BOOL (^)(void))wanted {
    self.destination = nil;
    if (!wanted()) return @"STOP";
    NSString *serial = [self serial];
    if (self.owned && (![serial isEqual:self.ownedSerial] || self.lostServer)) [self close];
    if (!validSerial(serial)) return @"USB";
    self.tool = [self findTool];
    if (!self.tool) return @"ADB";
    // Explicit -H makes probes client-only. A running developer server on
    // either port takes precedence, but only for the exact wired tablet.
    BOOL canStart = NO, occupied = NO;
    for (NSString *port in @[privatePort, @"5037"]) {
        if (!wanted()) return @"STOP";
        if ([self vacant:port]) {
            if ([port isEqual:privatePort]) canStart = YES;
            continue;
        }
        NSArray *server = @[@"-H", @"127.0.0.1", @"-P", port];
        NSString *devices = [self devices:server wanted:wanted];
        if ([port isEqual:privatePort] && !devices && !self.owned) occupied = YES;
        NSString *target = micTransportID(devices, serial);
        if (target) {
            if (!wanted() || ![serial isEqual:[self serial]]) return @"STOP";
            self.destination = [server arrayByAddingObjectsFromArray:@[@"-t", target]];
            return @"READY";
        }
        // Do not compete with a server which already owns this USB device
        // while it is offline, waiting for authorization, or ambiguous.
        for (NSString *row in [devices componentsSeparatedByString:@"\n"]) {
            if ([row hasPrefix:[serial stringByAppendingString:@" "]] ||
                [row hasPrefix:[serial stringByAppendingString:@"\t"]]) canStart = NO;
        }
    }
    if (!wanted()) return @"STOP";
    if (occupied) return @"PORT";
    if (!canStart) return @"USB";
    if (self.owned) {
        // A surviving child which never bound its socket must not prevent
        // future attempts. A healthy daemon awaiting USB consent stays up.
        if (![self vacant:privatePort]) return @"USB";
        [self close];
    }
    if (![self hasKey]) return @"NO_KEY";
    if (![serial isEqual:[self serial]] || !wanted()) return @"STOP";
    // A foreground child gives us a process handle. No login item, global
    // kill-server, wireless discovery or unrestricted start-server fallback.
    NSTask *task = micProcess(self.tool, @[@"-P", privatePort, @"--one-device", serial,
                                           @"server", @"nodaemon"], nil, nil);
    if (![task launchAndReturnError:NULL]) return @"SERVER";
    self.owned = task;
    self.ownedSerial = serial;
    NSArray *server = @[@"-H", @"127.0.0.1", @"-P", privatePort];
    double end = NSProcessInfo.processInfo.systemUptime + 7;
    unsigned retryUS = 100000;
    while (wanted() && task.running && NSProcessInfo.processInfo.systemUptime < end) {
        for (unsigned elapsed = 0; wanted() && elapsed < retryUS; elapsed += 50000) usleep(50000);
        retryUS = MIN(800000u, retryUS * 2);
        if (!wanted() || !task.running || [self vacant:privatePort]) continue;
        NSString *target = micTransportID([self devices:server wanted:wanted], serial);
        if (target && wanted() && task.running && [serial isEqual:[self serial]]) {
            self.destination = [server arrayByAddingObjectsFromArray:@[@"-t", target]];
            return @"READY";
        }
    }
    if (!wanted()) { [self close]; return @"STOP"; }
    if (!task.running || [self vacant:privatePort]) { [self close]; return @"SERVER"; }
    return @"USB";
}
@end
