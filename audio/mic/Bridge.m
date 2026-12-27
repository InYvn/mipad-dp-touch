#import "Bridge.h"
#import <CommonCrypto/CommonDigest.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>

static NSString *digest(NSData *bytes) {
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes.bytes, (CC_LONG)bytes.length,hash);
    NSMutableString *s = [NSMutableString string];
    for (size_t i=0; i<sizeof hash; i++) [s appendFormat:@"%02x",hash[i]];
    return s;
}

NSString *micCommand(MicMode mode, NSData *dex, NSData *source) {
    if (mode<MicSimulation || mode>MicLive || !dex.length || dex.length>131072 ||
        (mode!=MicSimulation && (!source.length || source.length>131072))) return nil;
    // A single, pinned USB shell receives one bounded file at a time.
    // Never write an executable anywhere shared with other Android apps.
    NSMutableString *cmd = [NSMutableString stringWithString:
      @"set -eu\numask 077\n"
      "test \"$(id -u)\" = 2000 && test \"$(getprop ro.product.device)\" = yingtian && "
      "test \"$(getprop ro.product.model)\" = M367FC && "
      "test \"$(getprop ro.build.version.incremental)\" = OS4.0.100.1.XBMCNXM || { echo 'MIPAD PROFILE'; exit 1; }\n"
      "test -x /system/bin/su || { echo 'MIPAD MODULE'; exit 1; }\n"
      "d=$(mktemp -d /data/local/tmp/mipad-uac-XXXXXXXX)\n"
      "case \"$d\" in /data/local/tmp/mipad-uac-????????" ") ;; *) exit 1;; esac\n"
      "cleanup() { cd /; rm -f \"$d/classes.dex\" \"$d/libmic-source.so\" && rmdir \"$d\" && echo 'MIPAD CLEAN'; }\n"
      "trap cleanup EXIT\ntrap '' HUP\ncd \"$d\"\n"];
    NSArray *files= mode==MicSimulation ? @[dex] : @[dex,source];
    for (NSUInteger i=0;i<files.count;i++) {
        NSData *bytes=files[i];
        NSString *name=i ? @"libmic-source.so" : @"classes.dex";
        [cmd appendFormat:@"echo 'MIPAD %@'\nhead -c %lu > %@\nchmod 500 %@\n"
          "test \"$(sha256sum %@ | cut -d ' ' -f1)\" = '%@' || exit 1\n",
          i ? @"LIB" : @"DEX",(unsigned long)bytes.length,name,name,name,digest(bytes)];
    }
    [cmd appendFormat:@"echo 'MIPAD RUN'\nCLASSPATH=\"$d/classes.dex\" app_process /system/bin MicSession %@\n",
       (@[@"simulate",@"brief",@"live"])[mode]];
    return cmd;
}

NSString *micMessage(NSString *code) {
    return @{
        @"START":@"正在核对有线连接和模块版本…",
        @"WAIT":@"正在等待应用读取平板输入…",
        @"LIVE":@"正在使用平板麦克风。平板暂停播放，声音经 USB 送到 Mac。",
        @"SIM":@"正在发送四个模拟脉冲。观察输入电平即可，没有打开麦克风。",
        @"STOP":@"本次使用已结束。",
        @"IDLE":@"Mac 已停止读取输入，已结束本次使用。",
        @"MUTED":@"Mac 输入已静音。取消静音后可重新开启。",
        @"SILENT":@"持续收到全零信号，已停止。请检查平板的麦克风隐私开关。",
        @"TIMEOUT":@"等待输入超时。请在应用中释放平板输入后再重新选择。",
        @"BUSY":@"模块正在执行其他操作，或另有会话正在使用麦克风。",
        @"PROFILE":@"当前系统版本未验证。请使用已验证版本的平板和模块。",
        @"MODULE":@"请确认平板模块已生效，且有线调试已有 KernelSU 授权。",
        @"NO_ENDPOINT":@"未检测到平板 USB 输入。请检查连接、模块版本和 USB 麦克风接口状态。",
        @"NO_CARD":@"未找到平板的 USB 音频声卡。请检查模块的接口状态。",
        @"CARD":@"无法确认平板的 USB 音频声卡，已停止。",
        @"CONTROL":@"无法确认 USB 麦克风的使用或静音状态，已停止。",
        @"FORMAT":@"无法配置 48 kHz 单声道输入，已停止。",
        @"PRIVACY":@"未确认 DP 前台、系统版本、通话空闲或麦克风权限。请检查后再试。",
        @"ROUTE":@"未确认平板已暂停播放。请重新进入 DP 输入后再试。",
        @"INPUT":@"内置麦克风未就绪或输入已改变，已停止。",
        @"CHECK_OUTPUT":@"未确认平板扬声器恢复。若平板无声，请退出并重新进入 DP 输入。",
        @"ADB":@"未找到 adb。请将 Android 平台工具放在 ~/Library/Android/sdk/platform-tools 或 ~/.local/bin。",
        @"PREPARING":@"正在准备平板的有线控制服务…",
        @"NO_KEY":@"没有找到本机调试密钥。请先在这台 Mac 上完成有线 USB 调试授权。",
        @"SERVER":@"无法启动有线控制服务。请检查 adb 版本及本机 5056 端口。",
        @"PORT":@"本机 5056 端口已被占用或无响应，稍后会自动重试。",
        @"USB":@"未找到唯一已授权的有线平板。请检查 USB 调试和连接。",
        @"LOST":@"连接中断，已停止续用。若平板无声，请退出并重新进入 DP 输入。",
        @"ERROR":@"启动未完成。请核对模块版本、USB 授权及 DP 输入状态。"
    }[code] ?: @"";
}

static double monotime(void) { return NSProcessInfo.processInfo.systemUptime; }

static BOOL sendBytes(int fd,const void *src,NSUInteger size) {
    double end=monotime()+4;
    while (size && monotime()<end) {
        struct pollfd ready={.fd=fd,.events=POLLOUT};
        int n=poll(&ready,1,150);
        if (n==0 || (n<0 && errno==EINTR)) continue;
        if (n<0 || !(ready.revents&POLLOUT)) return NO;
        ssize_t w=write(fd,src,MIN(size,1024u));
        if (w<0 && (errno==EINTR || errno==EAGAIN)) continue;
        if (w<=0) return NO;
        src=(const char *)src+w;
        size-=(NSUInteger)w;
    }
    return size==0;
}

@implementation MicBridge
- (NSString *)run:(MicMode)mode control:(MicControl *)control resources:(NSURL *)resources
          progress:(void (^)(NSString *))progress {
    // Resolve immediately before each use. A freshly restarted server can
    // have different transport IDs even when the sound endpoint is unchanged.
    NSString *status = [control prepareWhile:^BOOL{ return !self.stopped; }];
    if (![status isEqual:@"READY"]) return status;
    if (self.stopped) return @"STOP";
    NSData *dex=[NSData dataWithContentsOfURL:[resources URLByAppendingPathComponent:@"classes.dex"]];
    NSData *so=mode==MicSimulation ? nil :
        [NSData dataWithContentsOfURL:[resources URLByAppendingPathComponent:@"mic-source.bin"]];
    NSString *cmd=micCommand(mode,dex,so);
    if (!cmd) return @"ERROR";
    if (self.stopped) return @"STOP";
    NSPipe *in=[NSPipe pipe],*out=[NSPipe pipe];
    NSTask *proc=micProcess(control.tool,[control.destination arrayByAddingObjectsFromArray:
        @[@"shell",@"-T",cmd]],out,in);
    if (![proc launchAndReturnError:NULL]) return @"ERROR";
    int input=in.fileHandleForWriting.fileDescriptor,output=out.fileHandleForReading.fileDescriptor;
    (void)fcntl(input,F_SETNOSIGPIPE,1);
    (void)fcntl(input,F_SETFL,O_NONBLOCK);
    NSString *last=@"ERROR";
    BOOL clean=NO,warning=NO,live=NO,restored=NO,closed=NO;
    double deadline=monotime()+14, pulse=0;
    NSUInteger phase=0,used=0;
    char line[128];
    while(monotime()<deadline && !clean) {
        @autoreleasepool {
            if (self.stopped && !closed) {
                closed=YES;
                [in.fileHandleForWriting closeFile];
                deadline=monotime()+7;
            }
            if (!closed && phase==3 && monotime()>=pulse) {
                if (!sendBytes(input,"+",1)) {closed=YES;deadline=monotime()+6;}
                pulse=monotime()+.3;
            }
            struct pollfd ready={.fd=output,.events=POLLIN};
            int n=poll(&ready,1,80);
            if (n==0 || (n<0 && errno==EINTR)) continue;
            if (n<0) break;
            char bytes[512];
            ssize_t count=read(output,bytes,sizeof bytes);
            if (count<=0) break;
            for(ssize_t i=0;i<count;i++) {
                if (bytes[i]!='\n') {
                    if (used<sizeof line) line[used++]=bytes[i];
                    continue;
                }
                NSString *s=[[NSString alloc] initWithBytes:line length:used encoding:NSASCIIStringEncoding];
                used=0;
                if (![s hasPrefix:@"MIPAD "]) continue;
                NSString *code=[s substringFromIndex:6];
                if ([code isEqual:@"CLEAN"]) {clean=YES;break;}
                if ([code isEqual:@"CHECK_OUTPUT"]) {warning=YES;continue;}
                if ([code isEqual:@"RESTORED"]) {restored=YES;continue;}
                if (phase==0 && [code isEqual:@"DEX"] && !closed) {
                    if (!sendBytes(input,dex.bytes,dex.length)) goto stopped;
                    phase=so?1:2;
                } else if (phase==1 && [code isEqual:@"LIB"] && !closed) {
                    if (!sendBytes(input,so.bytes,so.length)) goto stopped;
                    phase=2;
                } else if (phase==2 && [code isEqual:@"RUN"] && !closed) {
                    phase=3;
                    deadline=monotime()+140;
                } else if (phase==3 && [code isEqual:@"LIVE"] && mode!=MicSimulation) {
                    live=YES;
                    if (!closed) deadline=monotime()+(mode==MicBrief?11:3610);
                    progress(code);
                } else if (phase==3 && [code isEqual:@"SIM"] && mode==MicSimulation) {
                    if (!closed) deadline=monotime()+11;
                    progress(code);
                } else if ([code isEqual:@"WAIT"]) progress(code);
                else if (micMessage(code).length) last=code;
            }
        }
    }
stopped:
    if (!closed) [in.fileHandleForWriting closeFile];
    for(int i=0;i<40 && proc.running;i++) usleep(25000);
    finishMicTask(proc);
    if (warning || (live && !restored)) return @"CHECK_OUTPUT";
    if (!clean && phase==3) return @"LOST";
    return self.stopped && !live ? @"STOP" : last;
}
@end
