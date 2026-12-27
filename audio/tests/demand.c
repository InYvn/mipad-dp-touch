#include "mic/Demand.h"
#include <assert.h>
#include <stdio.h>

int main(void) {
    Demand gate = {0};
    MicInput idle = {41,InputIdle}, read = {41,InputRead}, muted = {41,InputMuted};
    for (int i=0; i<20; ++i) assert(!requestMic(&gate,read,false));
    for (int i=0; i<20; ++i) assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,idle,true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,muted,true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,read,true));
    for (int session=0; session<8; ++session) {
        assert(!requestMic(&gate,idle,true));
        assert(!requestMic(&gate,read,true));
        assert(requestMic(&gate,read,true));
        for (int i=0; i<100; ++i) assert(!requestMic(&gate,read,true));
    }
    assert(!requestMic(&gate,idle,true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,read,false));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,idle,true));
    assert(!requestMic(&gate,(MicInput){0},true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,idle,true));
    read.device++;
    assert(!requestMic(&gate,read,true));
    assert(!requestMic(&gate,read,true));
    puts("USB demand: opt-in, startup busy, mute, reconnect, cancellation, consecutive calls OK");
}
