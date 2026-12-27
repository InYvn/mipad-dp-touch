#include "Alignment.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

static float left[ProbeFrames], right[ProbeFrames];
static uint32_t seed = 7;
static float noise(void) {
    seed = seed * 1664525u + 1013904223u;
    return (float)((double)seed / 2147483648.0 - 1.0);
}
static float at(float *samples, double pos) {
    if (pos < 0 || pos >= ProbeFrames - 1) return 0;
    int i = (int)pos;
    return samples[i] + (samples[i+1] - samples[i]) * (pos - i);
}
static AlignmentResult fixture(double rate, double offset, double onset, int fault, Alignment *answer) {
    size_t count = (size_t)(rate * (4.5 + onset / 1000.));
    float *input = calloc(count, sizeof(float));
    assert(input);
    for (size_t i = 0; i < count; ++i) {
        double clock = (1.000087 * i / rate - onset / 1000.) * 48000.;
        double l = clock - fmax(0, offset) * 48;
        double r = clock - fmax(0, -offset) * 48;
        if (fault == 4 && clock > 48000 * 1.85) r -= 48*29;
        float a = fault == 1 ? 0 : .31f * (at(left,l) + .36f*at(left,l-735));
        float b = fault == 2 ? 0 : -.74f * (at(right,r) - .25f*at(right,r-500));
        input[i] = fault == 3 ? noise() * .016f : a + b + noise() * .003f;
        if (fault == 5 && i > 8000 && i < 8500) input[i] = 1;
        if (fault == 6 && clock > 2500 * 48 && clock < 2750 * 48) input[i] = 0;
    }
    AlignmentResult status = compareProbes(input, count, rate, answer);
    free(input);
    return status;
}
int main(void) {
    makeProbes(left, right, -23);
    for (int i=0; i<ProbeFrames; i++) {
        assert(isfinite(left[i]+right[i]) && !(left[i] && right[i]));
        assert(fabs(left[i]+right[i]) < .071);
    }
    Alignment test = {0};
    const int delays[] = {-200, -123, -1, 0, 1, 76, 200};
    const int rates[] = {16000, 24000, 44100, 48000, 96000};
    for (unsigned k=0; k<sizeof rates/sizeof rates[0]; ++k) {
        for (unsigned j=0; j<sizeof delays/sizeof delays[0]; ++j) {
            int delay = delays[j];
            AlignmentResult status = fixture(rates[k], delay, 90.7 + 103*j, 0, &test);
            if (status != Aligned || test.offsetMS != delay || test.pairs != 4) {
                fprintf(stderr,"rate=%d delay=%d status=%d detected=%d pairs=%d\n",
                        rates[k],delay,status,test.offsetMS,test.pairs);
                return 1;
            }
        }
    }
    for (int fault=1; fault<=5; ++fault) assert(fixture(48000,76,152,fault,&test) != Aligned);
    assert(fixture(48000,76,152,6,&test) == Aligned && test.pairs == 3 && test.offsetMS == 76);
    assert(fixture(24000,230,200,0,&test) == BeyondLimit);
    assert(compareProbes(NULL,144000,24000,&test) != Aligned);
    assert(compareProbes(left,ProbeFrames,NAN,&test) != Aligned);
    puts("Arrival estimates: signed delay, 5 sample rates, asymmetry, phase, echo, noise, clock drift, missing or clipped channel, jitter, dropout and range OK");
}
