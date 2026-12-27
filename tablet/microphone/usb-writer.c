/*
 * Module-local USB sink and lifetime guard. No microphone API, ALSA capture
 * device, no network, no general device selection and no persistent data.
 * The only possible target is this module's single UAC2 gadget playback PCM.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <sound/asound.h>
#include "worker.h"

#define ROOT "/config/usb_gadget/g1"
#define FUNC ROOT "/functions/uac2.mipad_mic"
#define LINK ROOT "/configs/b.1/function4"
enum { Hz=48000, Period=480, Periods=6, Bytes=Period*2 };

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec*1000+t.tv_nsec/1000000;
}

static int matches(const char *path, const char *expected) {
    char data[128];
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) return 0;
    ssize_t n=read(fd,data,sizeof data);
    close(fd);
    if (n<=0 || n==(ssize_t)sizeof data) return 0;
    if (data[n-1]=='\n') --n;
    return (size_t)n==strlen(expected) && !memcmp(data,expected,(size_t)n);
}

static int own_endpoint(void) {
    static const char destination[]="../../../../usb_gadget/g1/functions/uac2.mipad_mic";
    char path[sizeof destination];
    return readlink(LINK,path,sizeof path)==sizeof destination-1 &&
        !memcmp(path,destination,sizeof destination-1) &&
        matches(ROOT "/UDC","cc500000.dwc3") &&
        matches(FUNC "/function_name","Mipad Microphone") &&
        matches(FUNC "/c_chmask","0") && matches(FUNC "/p_chmask","1") &&
        matches(FUNC "/p_ssize","2") && matches(FUNC "/p_srate","48000") &&
        matches(FUNC "/p_mute_present","1") && matches(FUNC "/p_volume_present","0");
}

static int device_number(void) {
    int result=-1;
    for(int card=1;card<32;card++) {
        char name[80];
        snprintf(name,sizeof name,"/proc/asound/card%d/id",card);
        if (!matches(name,"UAC2Gadget") && !matches(name,"UAC2_Gadget")) continue;
        if (result!=-1) return -1;
        result=card;
    }
    return result;
}

static int card_controls(int card) {
    char name[80];
    struct snd_ctl_card_info info={0};
    snprintf(name,sizeof name,"/dev/snd/controlC%d",card);
    int fd=open(name,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if (fd<0) return -1;
    if (ioctl(fd,SNDRV_CTL_IOCTL_CARD_INFO,&info) || info.card!=card ||
        strncmp((char *)info.driver,"UAC2_Gadget",sizeof info.driver) ||
        strncmp((char *)info.name,"UAC2_Gadget",sizeof info.name)) {
        close(fd); return -1;
    }
    return fd;
}

static long read_ctl(int fd, snd_ctl_elem_iface_t iface, const char *name) {
    struct snd_ctl_elem_value item={0};
    item.id.iface=iface;
    snprintf((char *)item.id.name,sizeof item.id.name,"%s",name);
    if (ioctl(fd,SNDRV_CTL_IOCTL_ELEM_READ,&item)) return -1;
    return item.value.integer.value[0];
}

static int host(int ctl) {
    long rate=read_ctl(ctl,SNDRV_CTL_ELEM_IFACE_PCM,"Playback Rate");
    long enabled=read_ctl(ctl,SNDRV_CTL_ELEM_IFACE_MIXER,"PCM Playback Switch");
    if ((rate!=0 && rate!=Hz) || (enabled!=0 && enabled!=1)) return -1;
    return !enabled ? 2 : rate==Hz;
}

static void select_format(struct snd_pcm_hw_params *p, int what, unsigned value) {
    struct snd_mask *m=&p->masks[what-SNDRV_PCM_HW_PARAM_FIRST_MASK];
    *m=(struct snd_mask){0};
    m->bits[value/32]=1u<<(value%32);
}

static void exact(struct snd_pcm_hw_params *p, int what, unsigned value) {
    struct snd_interval *i=&p->intervals[what-SNDRV_PCM_HW_PARAM_FIRST_INTERVAL];
    *i=(struct snd_interval){.min=value,.max=value,.integer=1};
}

static int configure(int fd) {
    struct snd_pcm_hw_params p={0};
    memset(p.masks,0xff,sizeof p.masks);
    for (size_t i=0;i<sizeof p.intervals/sizeof p.intervals[0];i++) p.intervals[i].max=UINT_MAX;
    p.rmask=UINT_MAX;
    select_format(&p,SNDRV_PCM_HW_PARAM_ACCESS,SNDRV_PCM_ACCESS_RW_INTERLEAVED);
    select_format(&p,SNDRV_PCM_HW_PARAM_FORMAT,SNDRV_PCM_FORMAT_S16_LE);
    select_format(&p,SNDRV_PCM_HW_PARAM_SUBFORMAT,SNDRV_PCM_SUBFORMAT_STD);
    exact(&p,SNDRV_PCM_HW_PARAM_CHANNELS,1);
    exact(&p,SNDRV_PCM_HW_PARAM_RATE,Hz);
    exact(&p,SNDRV_PCM_HW_PARAM_PERIOD_SIZE,Period);
    exact(&p,SNDRV_PCM_HW_PARAM_PERIODS,Periods);
    if (ioctl(fd,SNDRV_PCM_IOCTL_HW_PARAMS,&p)) return -1;
    const int total=Period*Periods;
    struct snd_pcm_sw_params sw={.period_step=1,.avail_min=Period,.xfer_align=1,
        .start_threshold=Period*2,.stop_threshold=total,.boundary=total};
    while (sw.boundary<=(unsigned long)(LONG_MAX-total)/2) sw.boundary*=2;
    if (ioctl(fd,SNDRV_PCM_IOCTL_SW_PARAMS,&sw)) return -1;
    return ioctl(fd,SNDRV_PCM_IOCTL_PREPARE);
}

static int playback(int card) {
    if (!own_endpoint() || device_number()!=card) return -1;
    struct snd_pcm_info info={0};
    char name[80];
    snprintf(name,sizeof name,"/dev/snd/pcmC%dD0p",card);
    int fd=open(name,O_WRONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);
    if (fd<0) return -1;
    if (ioctl(fd,SNDRV_PCM_IOCTL_INFO,&info) || info.card!=card || info.stream!=SNDRV_PCM_STREAM_PLAYBACK ||
        info.device || strncmp((char *)info.id,"UAC2 PCM",sizeof info.id) || configure(fd)) {
        close(fd); return -1;
    }
    return fd;
}

static int send_period(int pcm, int ctl, int16_t *buf) {
    int64_t deadline=now_ms()+180;
    int offset=0;
    while (offset<Period && now_ms()<deadline) {
        if (host(ctl)!=1) return -1;
        struct snd_xferi x={.buf=buf+offset,.frames=(unsigned)(Period-offset)};
        int ret=ioctl(pcm,SNDRV_PCM_IOCTL_WRITEI_FRAMES,&x);
        long n=ret<0 ? -errno : x.result;
        if (n==-EPIPE) {
            if (ioctl(pcm,SNDRV_PCM_IOCTL_PREPARE)) return -1;
            continue;
        }
        if (n==-EINTR) continue;
        if (n==0 || n==-EAGAIN) {
            struct pollfd p={.fd=pcm,.events=POLLOUT};
            if (poll(&p,1,15)<0 && errno!=EINTR) return -1;
            continue;
        }
        if (n<0 || n>Period-offset) return -1;
        offset+=(int)n;
    }
    return offset==Period ? 0 : -1;
}

static void status(const char *value) {
    printf("MIPAD %s\n",value);
    fflush(stdout);
}

/* The listener sends exactly one '+' per current USB heartbeat. Its exit
 * closes this pipe. The worker only receives pulses while UAC is active. */
static int pulse(void) {
    unsigned char buf[16];
    ssize_t n=read(STDIN_FILENO,buf,sizeof buf);
    if (n<=0) return 0;
    for (ssize_t i=0;i<n;i++) if (buf[i]!='+') return 0;
    return 1;
}

static const char *state_error(int state) {
    return state<0 ? "CONTROL" : state==2 ? "MUTED" : "IDLE";
}

static const char *stream(int pcm,int ctl,int voice,int beat) {
    int16_t data[Period]={0};
    int64_t born=now_ms(), until=born+7500, expires=born+1150;
    if (host(ctl)!=1 || write(beat,"+",1)!=1) return "IDLE";
    while (now_ms()<until && now_ms()<expires && now_ms()-born<3610000) {
        struct pollfd p[2]={{.fd=STDIN_FILENO,.events=POLLIN},{.fd=voice,.events=POLLIN}};
        int r=poll(p,2,35);
        if (r<0 && errno==EINTR) continue;
        if (r<0 || (p[0].revents&(POLLHUP|POLLERR|POLLNVAL))) return "STOP";
        int state=host(ctl);
        if (state!=1) return state_error(state);
        if (p[0].revents&POLLIN) {
            if (!pulse() || write(beat,"+",1)!=1) return "STOP";
            expires=now_ms()+1150;
        }
        if (p[1].revents&(POLLHUP|POLLERR|POLLNVAL)) return "STOP";
        if (p[1].revents&POLLIN) {
            ssize_t n=recv(voice,data,Bytes,MSG_TRUNC|MSG_DONTWAIT);
            int ok=n==Bytes && send_period(pcm,ctl,data)==0;
            for (int i=0;i<Period;i++) ((volatile int16_t *)data)[i]=0;
            if (!ok) return n==0 ? "STOP" : "CONTROL";
            until=now_ms()+850;
        }
    }
    return now_ms()>=until ? "TIMEOUT" : "STOP";
}

int main(int argc,char **argv) {
    struct rlimit limit={0,0};
    if (argc!=1 || !argv || getuid()!=0 || setrlimit(RLIMIT_CORE,&limit)) return 64;
    signal(SIGPIPE,SIG_IGN);
    alarm(3640);
    if (!own_endpoint()) {status("NO_ENDPOINT");return 2;}
    int card=device_number();
    if (card<=0) {status("NO_CARD");return 3;}
    int ctl=card_controls(card);
    if (ctl<0) {status("CARD");return 4;}
    int lock=open(MIC_STATE "/activation.lock",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (lock<0 || flock(lock,LOCK_NB|LOCK_EX)) {status("BUSY");return 5;}
    status("WAIT");
    struct pollfd p={.fd=STDIN_FILENO,.events=POLLIN};
    if (poll(&p,1,1000)!=1 || p.revents!=POLLIN || !pulse()) return 6;
    /* Never start Android audio on a control command alone. */
    int state=host(ctl);
    if (state!=1) {status(state_error(state));return 7;}
    int pcm=playback(card);
    if (pcm<0) {status("FORMAT");return 8;}
    int beat,voice;
    pid_t worker=new_worker(&beat,&voice);
    if (worker<0) {status("MODULE");return 9;}
    const char *code=stream(pcm,ctl,voice,beat);
    close(beat);
    close(voice);
    (void)ioctl(pcm,SNDRV_PCM_IOCTL_DROP);
    close(pcm);
    close(ctl);
    if (strcmp(code,"STOP")) status(code);
    /* The Java worker must be allowed to restore its own pause. */
    int result;
    int64_t deadline=now_ms()+5600;
    while (now_ms()<deadline) {
        pid_t done=waitpid(worker,&result,WNOHANG);
        if (done==worker) return WIFEXITED(result) ? WEXITSTATUS(result) : 10;
        if (done<0 && errno!=EINTR) return 11;
        usleep(25000);
    }
    kill(worker,SIGKILL);
    (void)waitpid(worker,NULL,0);
    status("CHECK_OUTPUT");
    return 12;
}
