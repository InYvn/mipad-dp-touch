/* Launch only the worker installed in this module. No arguments, code or
 * paths from USB. The child neither runs su nor inherits the USB device. */
#ifndef MIPAD_MIC_WORKER_H
#define MIPAD_MIC_WORKER_H
#include <grp.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/wait.h>
#define MIC_MODULE "/data/adb/modules/mipad_dptouch_fullsplit_local"
#define MIC_STATE "/data/adb/mipad_dptouch_v102"

static void launch_worker(int pulse, int pcm) {
    /* Only the two read groups needed to check DP ownership and playback
     * transitions. No audio group. AAudio goes through Android policy. */
    const gid_t groups[]={1007,3009};
    if (dup2(pulse,STDIN_FILENO)<0 || dup2(pcm,3)<0 || fcntl(3,F_SETFD,0)<0 ||
        prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0) || setgroups(2,groups) ||
        setresgid(2000,2000,2000) || setresuid(2000,2000,2000) ||
        getuid()!=2000 || geteuid()!=2000 || getgid()!=2000 || getegid()!=2000 ||
        chdir("/") || setenv("PATH","/system/bin",1) ||
        setenv("CLASSPATH",MIC_MODULE "/bin/classes.dex",1)) _exit(75);
    /* The only inherited descriptors are 0, 1 (status), 2 and 3 (PCM).
     * All device, lock, and parent pipe descriptors are close-on-exec. */
    execl("/system/bin/app_process","app_process","/system/bin","MicSession",NULL);
    _exit(76);
}

static pid_t new_worker(int *pulse,int *pcm) {
    int beat[2],data[2];
    if (pipe2(beat,O_CLOEXEC)) return -1;
    if (socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_CLOEXEC,0,data)) {
        close(beat[0]); close(beat[1]); return -1;
    }
    pid_t pid=fork();
    if (!pid) launch_worker(beat[0],data[1]);
    close(beat[0]); close(data[1]);
    if (pid<0) { close(beat[1]); close(data[0]); return -1; }
    *pulse=beat[1]; *pcm=data[0];
    return pid;
}
#endif
