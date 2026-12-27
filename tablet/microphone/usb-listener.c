/*
 * KernelSU module USB control loop. No socket server, generic HID access,
 * shell parser, host identifier or file transfer. Only the module's exact
 * vendor collection is opened. USB audio goes directly to usb-writer.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/file.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "listener.h"

#define MOD "/data/adb/modules/mipad_dptouch_fullsplit_local"
#define STATE "/data/adb/mipad_dptouch_v102"
#define EXE MOD "/bin/usb-listener"
#define ROOT "/config/usb_gadget/g1"
#define CONTROL ROOT "/functions/" MP_HID_NAME
#define LINKS ROOT "/configs/b.1/function"
#define TARGET "../../../../usb_gadget/g1/functions/"
#define UDC "/sys/class/udc/cc500000.dwc3/state"

static int64_t now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (int64_t)t.tv_sec*1000+t.tv_nsec/1000000;
}

static int read_file(const char *path,void *data,size_t capacity) {
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) return -1;
    ssize_t n=read(fd,data,capacity);
    close(fd);
    return n>0 && (size_t)n<capacity ? (int)n : -1;
}

static int matches(const char *path,const char *text) {
    char bytes[64];
    int n=read_file(path,bytes,sizeof bytes);
    if (n>0 && bytes[n-1]=='\n') --n;
    return n>0 && (size_t)n==strlen(text) && !memcmp(bytes,text,n);
}

static int link_matches(const char *path,const char *text) {
    char data[128];
    ssize_t n=readlink(path,data,sizeof data);
    return n>0 && (size_t)n==strlen(text) && !memcmp(data,text,n);
}

static int current(const struct stat *ours) {
    struct stat s;
    static const char *const flags[]={MOD "/disable",MOD "/remove",MOD "/update",
        "/data/adb/modules_update/mipad_dptouch_fullsplit_local",STATE "/off",STATE "/usb-mic-off"};
    if (lstat(EXE,&s) || s.st_ino!=ours->st_ino || s.st_dev!=ours->st_dev) return 0;
    for (size_t i=0;i<sizeof flags/sizeof flags[0];i++)
        if (!lstat(flags[i],&s) || errno!=ENOENT) return 0;
    return matches(STATE "/pen-mode","mic") || matches(STATE "/pen-mode","inkmic");
}

static int attached(void) {
    return matches(UDC,"configured") && matches(ROOT "/UDC","cc500000.dwc3") &&
        link_matches(LINKS "3",TARGET "hid.mipad_pen") &&
        link_matches(LINKS "4",TARGET "uac2.mipad_mic") &&
        link_matches(LINKS "5",TARGET MP_HID_NAME);
}

static int open_hid(char path[32],struct stat *identity) {
    unsigned char desc[sizeof MPDescriptor+1];
    char dev[64],tail;
    int n=read_file(CONTROL "/dev",dev,sizeof dev);
    if (n<=0) return -1;
    dev[n]=0;
    unsigned ma,mi;
    if (sscanf(dev,"%u:%u %c",&ma,&mi,&tail)!=2 || ma==0 || mi<3 || mi>255 ||
        !matches(CONTROL "/report_length",MP_HID_LENGTH) ||
        !matches(CONTROL "/subclass","0") || !matches(CONTROL "/protocol","0") ||
        !matches(CONTROL "/no_out_endpoint","0") ||
        read_file(CONTROL "/report_desc",desc,sizeof desc)!=(int)sizeof MPDescriptor ||
        memcmp(desc,MPDescriptor,sizeof MPDescriptor)) return -1;
    snprintf(path,32,"/dev/hidg%u",mi);
    int fd=open(path,O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd>=0 && (fstat(fd,identity) || !S_ISCHR(identity->st_mode) ||
                   identity->st_rdev!=makedev(ma,mi) || !attached())) {
        close(fd); return -1;
    }
    return fd;
}

struct session {
    struct MPListener state;
    pid_t pid;
    int beat, log;
    char line[80];
    size_t used;
    int64_t closing;
};

static void stop(struct session *s) {
    if (s->beat>=0) { close(s->beat); s->beat=-1; }
    if (s->pid>0 && !s->closing) s->closing=now_ms();
    if (s->state.running) s->state.phase=MP_CLOSING;
}

static void messages(struct session *s) {
    char data[256];
    /* Fixed local status codes only. Never copy Android output to USB. */
    for (int i=0;i<8;i++) {
        ssize_t n=read(s->log,data,sizeof data);
        if (n<=0) return;
        for (ssize_t j=0;j<n;j++) {
            if (data[j]=='\n') {
                if (s->used<sizeof s->line && s->used>6 && !memcmp(s->line,"MIPAD ",6)) {
                    s->line[s->used]=0;
                    mp_status(&s->state,s->line+6);
                }
                s->used=0;
            } else if (s->used<sizeof s->line) s->line[s->used++]=data[j];
        }
    }
}

static void collect(struct session *s) {
    if (s->pid<=0) return;
    if (mp_expired(&s->state,now_ms())) stop(s);
    messages(s);
    if (s->closing && now_ms()-s->closing>7200) {
        kill(s->pid,SIGKILL);
        s->state.warning=1;
    }
    int status;
    pid_t r=waitpid(s->pid,&status,WNOHANG);
    if (r==0 || (r<0 && errno==EINTR)) return;
    messages(s);
    if (r<0 || !WIFEXITED(status) || WEXITSTATUS(status)>=10) s->state.warning=1;
    s->pid=0;
    stop(s);
    close(s->log);
    s->log=-1;
    mp_finished(&s->state);
}

static int launch(struct session *s) {
    int in[2],out[2];
    if (pipe2(in,O_CLOEXEC)) return 0;
    if (pipe2(out,O_CLOEXEC)) { close(in[0]); close(in[1]); return 0; }
    s->pid=fork();
    if (s->pid==0) {
        if (dup2(in[0],STDIN_FILENO)<0 || dup2(out[1],STDOUT_FILENO)<0) _exit(79);
        execl(MOD "/mic.sh",MOD "/mic.sh",NULL);
        _exit(80);
    }
    close(in[0]); close(out[1]);
    if (s->pid<0) { close(in[1]);close(out[0]);return 0; }
    s->used=0;
    s->closing=0;
    s->beat=in[1];s->log=out[0];
    if (fcntl(s->log,F_SETFL,O_NONBLOCK) || fcntl(s->beat,F_SETFL,O_NONBLOCK)) {
        stop(s); return 0;
    }
    return 1;
}

static int respond(struct session *s,int fd) {
    MPReport r;
    ssize_t n=read(fd,&r,sizeof r);
    if (n<0) return errno==EAGAIN || errno==EINTR;
    if (n==0) return 0;
    if (n!=sizeof r || !mp_valid(r)) return 1;
    enum MPAction action;
    int status=mp_decide(&s->state,r,now_ms(),&action);
    if (action==MPLaunch && !launch(s)) {
        if (s->pid<=0) mp_finished(&s->state);
        status=s->state.phase;
    } else if (action==MPLaunch || action==MPRenew) {
        if (write(s->beat,"+",1)!=1) { stop(s);status=MP_CLOSING; }
    } else if (action==MPRelease) stop(s);
    r.state=(uint8_t)status;
    struct pollfd p={.fd=fd,.events=POLLOUT};
    return poll(&p,1,45)==1 && (p.revents&POLLOUT) && write(fd,&r,sizeof r)==sizeof r;
}

static void serve(int hid,const char *path,struct stat *identity,struct stat *ours) {
    struct session s={.beat=-1,.log=-1};
    struct stat st;
    int64_t next=0;
    for (;;) {
        collect(&s);
        if (now_ms()>=next) {
            if (!current(ours) || !attached() || lstat(path,&st) ||
                st.st_dev!=identity->st_dev || st.st_ino!=identity->st_ino) break;
            next=now_ms()+(s.pid>0 ? 200 : 900);
        }
        struct pollfd p[2]={{.fd=hid,.events=POLLIN},{.fd=s.log,.events=POLLIN}};
        int r=poll(p,2,s.pid>0 ? 60 : 900);
        if (r<0 && errno==EINTR) continue;
        if (r<0 || p[0].revents&(POLLERR|POLLHUP|POLLNVAL)) break;
        if (p[0].revents&POLLIN) {
            if (!current(ours) || !attached() || !respond(&s,hid)) break;
        }
    }
    close(hid);
    stop(&s);
    while (s.pid>0) { collect(&s);usleep(25000); }
}

int main(int argc,char **argv) {
    struct rlimit limit={0,0};
    struct stat ours;
    if (argc!=1 || !argv || getuid()!=0 || setrlimit(RLIMIT_CORE,&limit)) return 64;
    int lock=open("/proc/self/exe",O_RDONLY|O_CLOEXEC);
    if (lock<0 || fstat(lock,&ours) || flock(lock,LOCK_EX|LOCK_NB)) return 65;
    signal(SIGPIPE,SIG_IGN);
    signal(SIGCHLD,SIG_DFL);
    while (current(&ours)) {
        if (!attached()) { sleep(1); continue; }
        char path[32];
        struct stat identity;
        int fd=open_hid(path,&identity);
        if (fd>=0) serve(fd,path,&identity,&ours);
        usleep(300000);
    }
    return 0;
}
