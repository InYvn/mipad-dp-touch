#import "Bridge.h"
#include <unistd.h>

NSString *micMessage(NSString *code) {
    return @{
        @"START":@"正在核对有线连接和模块版本…",
        @"WAIT":@"正在等待应用读取平板输入…",
        @"LIVE":@"正在使用平板麦克风。平板暂停播放，声音经 USB 送到 Mac。",
        @"STOP":@"本次使用已结束。",
        @"IDLE":@"Mac 已停止读取输入，已结束本次使用。",
        @"MUTED":@"Mac 输入已静音。取消静音后可重新开启。",
        @"SILENT":@"持续收到全零信号，已停止。请检查平板的麦克风隐私开关。",
        @"TIMEOUT":@"等待输入超时。请在应用中释放平板输入后再重新选择。",
        @"BUSY":@"模块正在执行其他操作，或另有会话正在使用麦克风。",
        @"PROFILE":@"当前系统版本未验证。请使用已验证版本的平板和模块。",
        @"MODULE":@"请检查平板模块是否已生效，或重新接线。",
        @"NO_ENDPOINT":@"未检测到平板 USB 输入。请检查连接、模块版本和 USB 麦克风接口状态。",
        @"NO_CARD":@"未找到平板的 USB 音频声卡。请检查模块的接口状态。",
        @"CARD":@"无法确认平板的 USB 音频声卡，已停止。",
        @"CONTROL":@"无法确认 USB 麦克风的使用或静音状态，已停止。",
        @"FORMAT":@"无法配置 48 kHz 单声道输入，已停止。",
        @"PRIVACY":@"未确认 DP 前台、系统版本、通话空闲或麦克风权限。请检查后再试。",
        @"ROUTE":@"未确认平板已暂停播放。请重新进入 DP 输入后再试。",
        @"INPUT":@"内置麦克风未就绪或输入已改变，已停止。",
        @"CHECK_OUTPUT":@"未确认平板扬声器恢复。若平板无声，请退出并重新进入 DP 输入。",
        @"PREPARING":@"正在检查平板的 USB 控制接口…",
        @"NEED_MODULE":@"未找到 USB 控制接口。请更新平板模块至 2.6.1 或更高版本，再重新接线。",
        @"USB":@"平板的 USB 控制接口未就绪，稍后会自动重试。",
        @"LOST":@"连接中断，已停止续用。若平板无声，请退出并重新进入 DP 输入。",
        @"ERROR":@"启动未完成。请核对模块版本、USB 连接及 DP 输入状态。"
    }[code] ?: @"";
}

static double monotime(void) { return NSProcessInfo.processInfo.systemUptime; }


@implementation MicBridge
- (NSString *)runWithControl:(MicControl *)control wanted:(BOOL (^)(void))wanted
                   progress:(void (^)(NSString *))progress {
    @try {
        NSString *status=[control openWhile:^BOOL{ return !self.stopped && wanted(); }];
        if (![status isEqual:@"READY"]) return status;
        if (self.stopped || !wanted()) return @"STOP";

        uint32_t request=micRequestID(), sequence=1;
        int state=[control exchange:mp_request(MPStart,request,sequence)];
        BOOL closing=NO,live=NO;
        double deadline=monotime()+10;
        int shown=MP_UNKNOWN;
        while (mp_active(state) || state==MP_UNKNOWN) {
            @autoreleasepool {
                if (!closing && state==MP_LIVE && !live) {
                    live=YES;
                    deadline=monotime()+3602;
                }
                if (!closing && (state==MP_UNKNOWN || state==MP_CLOSING || self.stopped ||
                                 monotime()>=deadline || !wanted())) {
                    closing=YES;
                    deadline=monotime()+7;
                    state=[control exchange:mp_request(MPEnd,request,++sequence)];
                    continue;
                }
                if (closing && (state==MP_UNKNOWN || monotime()>=deadline)) return @"LOST";
                if (state!=shown && !closing) {
                    shown=state;
                    progress(micState(state));
                }
                double next=monotime()+(closing ? .09 : .22);
                while (monotime()<next && (closing || !self.stopped)) usleep(18000);
                int op=closing ? MPStatus : MPPulse;
                if (!closing && (self.stopped || !wanted())) {
                    closing=YES;
                    deadline=monotime()+7;
                    op=MPEnd;
                }
                state=[control exchange:mp_request(op,request,++sequence)];
            }
        }
        return state==MP_READY ? @"LOST" : micState(state);
    } @finally {
        [control close];
    }
}
@end
