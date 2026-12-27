/* Simulated configfs. No USB controller, kernel privileges or audio input. */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define GADGET "/fake"
#define CONFIG GADGET "/configs/b.1"
#define PEN_NAME "hid.mipad_pen"
#define PEN_LINK CONFIG "/function3"
#define LINK_PREFIX "../../../../usb_gadget/g1/functions/"
#define ANDROID_LOG_INFO 4
#define __android_log_print(level,tag,format,number) ((void)(number))

static int owns_pen, folder, link4, bound, calls, bad, fail_attr, reads, writes;
static int unlink_fails, rmdir_fails, bad_link, bind_fails, bind_uncertain, old_pen, bad_mkdir;
static char attrs[16][80], values[16][80];

static int mock_stat(const char *p, struct stat *st);
static int mock_mkdir(const char *p, mode_t mode);
static int mock_link(const char *target, const char *path);
static int mock_unlink(const char *p);
static int mock_rmdir(const char *p);
static int link_is(const char *p, const char *target);
static int udc_unbound(void) { return !bound; }
static int gadget_write(const char *p, const void *buf, size_t n);
static ssize_t gadget_read(const char *p, void *buf, size_t n);
static ssize_t bind_udc(int fd, const void *buf, size_t n);
#define mkdir mock_mkdir
#define lstat mock_stat
#define symlink mock_link
#define unlink mock_unlink
#define rmdir mock_rmdir
#include "usb-mic-gadget.h"

static int mock_stat(const char *p, struct stat *st) {
    (void)st;
    assert(!strcmp(p,MIC_FUNC) || !strcmp(p,MIC_LINK));
    if (!strcmp(p,MIC_FUNC) ? folder : link4) return 0;
    errno=ENOENT; return -1;
}
static int mock_mkdir(const char *p, mode_t mode) {
    assert(!bound && !folder && !strcmp(p,MIC_FUNC) && mode==0755);
    if (bad_mkdir) return -1;
    folder=1; return 0;
}
static int mock_link(const char *target, const char *p) {
    assert(!bound && folder && !link4 && !strcmp(target,MIC_FUNC) && !strcmp(p,MIC_LINK));
    if (bad_link) return -1;
    link4=1;return 0;
}
static int mock_unlink(const char *p) {
    assert(!bound && link4==1 && !strcmp(p,MIC_LINK));
    if (unlink_fails) return -1;
    link4=0; return 0;
}
static int mock_rmdir(const char *p) {
    assert(!bound && !link4 && !strcmp(p,MIC_FUNC));
    if (rmdir_fails) { errno=EBUSY; return -1; }
    folder=0; return 0;
}
static int link_is(const char *p, const char *target) {
    if (!strcmp(p,PEN_LINK)) return !old_pen && !strcmp(target,LINK_PREFIX PEN_NAME);
    return !strcmp(p,MIC_LINK) && link4==1 && !strcmp(target,LINK_PREFIX MIC_NAME);
}
static int gadget_write(const char *p, const void *buf, size_t n) {
    assert(!bound && folder && !link4 && !strncmp(p,MIC_FUNC "/",sizeof MIC_FUNC));
    assert(n<80 && writes<16 && strlen(p)<80);
    if (writes==fail_attr) return -1;
    strcpy(attrs[writes],p);
    memcpy(values[writes],buf,n);
    values[writes][n]='\0'; writes++;
    return 0;
}
static ssize_t gadget_read(const char *p, void *buf, size_t n) {
    if (reads++==bad) return snprintf(buf,n,"wrong\n");
    for (int i=0;i<writes;i++) if (!strcmp(p,attrs[i])) return snprintf(buf,n,"%s\n",values[i]);
    return -1;
}
static ssize_t bind_udc(int fd, const void *src, size_t n) {
    assert(!bound && fd==8 && n==3 && !memcmp(src,"udc",3));
    calls++;
    if (bind_uncertain) { bound=1; return -1; }
    if (calls<=bind_fails) return -1;
    bound=1;return (ssize_t)n;
}
static void reset(void) {
    owns_pen=1; folder=link4=mic_owned=bound=calls=reads=writes=0;
    bad=fail_attr=-1;
    unlink_fails=rmdir_fails=bad_link=bind_fails=bind_uncertain=old_pen=bad_mkdir=0;
}
static ssize_t commit(void) {return mic_bind(8,"udc",3);}
static void fallback(void) {
    assert(commit()==3 && !link4 && !folder && !mic_owned && bound);
}
int main(void) {
    reset(); assert(commit()==3 && mic_owned && link4 && folder && calls==1);
    assert(mic_matches(MIC_FUNC "/c_chmask","0") && mic_matches(MIC_FUNC "/p_chmask","1"));
    assert(mic_matches(MIC_FUNC "/p_srate","48000") && mic_matches(MIC_FUNC "/p_ssize","2"));
    assert(mic_matches(MIC_FUNC "/p_mute_present","1") && mic_matches(MIC_FUNC "/p_volume_present","0"));
    assert(mic_remove()<0 && link4);
    bound=0; assert(!mic_remove() && !folder && !link4 && !mic_owned);
    for(size_t i=0;i<sizeof mic_attrs/sizeof mic_attrs[0];i++) {
        reset(); fail_attr=(int)i;fallback();
        reset(); bad=(int)i;fallback();
    }
    reset();bad_mkdir=1;fallback();
    reset();bad_link=1;fallback();
    reset();bind_fails=1;fallback();assert(calls==2);
    reset();bind_fails=2;assert(commit()<0 && !link4 && !mic_owned && calls==2);
    reset();bind_uncertain=1;assert(commit()<0 && mic_owned && link4 && calls==1);
    reset();bind_fails=1;unlink_fails=1;assert(commit()<0 && link4 && mic_owned && calls==1);
    reset();fail_attr=1;rmdir_fails=1;assert(commit()<0 && mic_owned && calls==0);
    reset();folder=1;assert(commit()==3 && !writes && !mic_owned && folder);
    reset();link4=2;assert(commit()<0 && !writes && !mic_owned && !calls && link4==2);
    reset();owns_pen=0;fallback();assert(!writes);
    reset();old_pen=1;fallback();assert(!writes);
    reset();assert(commit()==3);bound=0;mic_owned=0;bad=reads;mic_recover();assert(!mic_owned);
    mic_recover();assert(mic_owned);link4=2;assert(mic_remove()<0 && link4==2);
    link4=1;assert(mic_remove()==0 && !mic_owned);
    puts("USB mic: input only, descriptor readback, cleanup, foreign links, retry and recovery OK");
}
