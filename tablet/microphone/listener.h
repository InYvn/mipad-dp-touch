/* Pure request and lifetime policy, also used by the offline host tests.
 * The request number disambiguates delayed replies, it is not a credential.
 * Any physically connected USB host may use the mic, subject to tablet policy. */
#ifndef MIPAD_MIC_LISTENER_H
#define MIPAD_MIC_LISTENER_H
#include "UsbControl.h"

enum MPAction { MPNothing, MPLaunch, MPRenew, MPRelease };
struct MPListener {
    uint32_t request, sequence;
    int phase, result, running, live, restored, warning;
    int64_t expires, started;
};

static inline int mp_expired(const struct MPListener *l,int64_t now) {
    return l->running && l->phase!=MP_CLOSING && (now>=l->expires || now-l->started>=3610000);
}

static inline int mp_decide(struct MPListener *l,MPReport r,int64_t now,enum MPAction *action) {
    *action=MPNothing;
    if (!mp_valid(r)) return MP_UNKNOWN;
    if (mp_expired(l,now)) {
        *action=MPRelease; l->phase=MP_CLOSING;
    }
    if (r.operation==MPProbe) return l->running ? MP_BUSY : MP_READY;
    if (r.operation==MPStart) {
        if (l->running || (l->request && now-l->started<800)) return MP_BUSY;
        if (r.sequence!=1 || r.request==l->request) return MP_LOST;
        *l=(struct MPListener){.request=r.request,.sequence=1,.phase=MP_START,.running=1,
                               .started=now,.expires=now+1050};
        *action=MPLaunch;
        return MP_START;
    }
    if (r.request!=l->request || r.sequence<=l->sequence) return MP_LOST;
    l->sequence=r.sequence;
    if (!l->running || l->phase==MP_CLOSING) return l->phase;
    if (r.operation==MPEnd) {
        l->phase=MP_CLOSING;
        *action=MPRelease;
    } else if (r.operation==MPPulse) {
        *action=MPRenew;
        l->expires=now+1050;
    }
    return l->phase;
}

static inline void mp_status(struct MPListener *l,const char *code) {
    if (!strcmp(code,"RESTORED")) { l->restored=1; return; }
    if (!strcmp(code,"CHECK_OUTPUT")) { l->warning=1; return; }
    if (!strcmp(code,"LIVE")) {
        l->live=1;
        if (l->phase!=MP_CLOSING) l->phase=MP_LIVE;
        return;
    }
    if (!strcmp(code,"WAIT")) {
        if (l->phase==MP_START) l->phase=MP_WAIT;
        return;
    }
    for (int i=MP_STOP;i<MP_LIMIT;++i) {
        if (!strcmp(code,mp_name(i))) {
            if (!l->result || l->result==MP_STOP) l->result=i;
            return;
        }
    }
}

static inline void mp_finished(struct MPListener *l) {
    l->running=0;
    l->phase=l->warning || (l->live && !l->restored) ? MP_CHECK_OUTPUT :
             l->result ? l->result : MP_MODULE;
}
#endif
