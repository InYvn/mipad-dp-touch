// Original two-speaker time-of-arrival test. Only a difference is needed,
// so conversion latency and constant delay on the measuring microphone cancel.
#include "Alignment.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

enum { Rounds = 4, ToneMS = 42, K = 12, Width = K * ToneMS, Tolerance = 4 * K };
static const int startMS[2][Rounds] = {
    {300, 1660, 2070, 3370},
    {750, 1210, 2520, 2920}
};

// Opposite frequency sweeps let us reject a missing speaker rather than
// mistaking a reflection of the other one for the second channel.
static double chirp(int side, double fraction, double phase) {
    double edge = fmin(1., 9 * fmin(fraction, 1. - fraction));
    double amplitude = .5 - .5 * cos(edge * M_PI);
    double hz = side ? 3900 - 1550 * fraction : 800 + 1550 * fraction;
    return amplitude * sin(2. * M_PI * hz * fraction * ToneMS * .001 + phase);
}

void makeProbes(float *left, float *right, float levelDB) {
    float gain = powf(10, fminf(-14, fmaxf(-42, levelDB)) / 20);
    for (int ch = 0; ch < 2; ch++) {
        float *out = ch ? right : left;
        memset(out, 0, sizeof(float) * ProbeFrames);
        for (int r = 0; r < Rounds; r++)
            for (int i = 0; i < 48 * ToneMS; i++)
                out[48 * startMS[ch][r] + i] = gain * chirp(ch, (double)i / (48 * ToneMS), 0);
    }
}

static void correlate(const float *samples, int size, int side, float *scores) {
    float a[Width], b[Width];
    double energy = 0;
    for (int i = 0; i < Width; ++i) {
        a[i] = chirp(side, (double)i / Width, 0);
        b[i] = chirp(side, (double)i / Width, M_PI / 2);
        energy += a[i] * a[i];
    }
    for (int j = 0; j <= size - Width; ++j) {
        float x = 0, y = 0, e = 0;
        for (int i = 0; i < Width; ++i) {
            float v = samples[j+i];
            x += a[i] * v;
            y += b[i] * v;
            e += v * v;
        }
        double peak = sqrt(x*x + y*y);
        // Require both absolute strength and agreement with the sweep.
        // Avoid selecting the much quieter but spectrally cleaner tail.
        if (peak > energy * .00005 && peak > .25 * sqrt(energy * e))
            scores[j] = (float)peak;
    }
}

// Find a cluster of at least three independent matches at the expected
// spacings. Keep individual arrival times for a relative jitter check.
static AlignmentResult arrivals(const float *scores, int n, int side, int *marks) {
    int end = n - Width - startMS[side][Rounds-1]*K - Tolerance;
    float best = 0;
    int center = -1;
    for (int t = 0; t <= end; t += K) {
        float sum = 0, strongest = 0;
        int matches = 0;
        for (int r = 0; r < Rounds; r++) {
            int mid = startMS[side][r]*K + t;
            float peak = 0;
            for (int j = mid - Tolerance; j <= mid + Tolerance; ++j) peak = fmaxf(peak, scores[j]);
            if (peak > 0) matches++;
            sum += peak;
            strongest = fmaxf(strongest, peak);
        }
        // A single loud transient should not dominate.
        if (matches >= 3 && sum - strongest > best) {
            best = sum - strongest;
            center = t;
        }
    }
    if (center < 0) return NoSignal;
    for (int r = 0; r < Rounds; ++r) {
        int base = startMS[side][r]*K;
        float peak = 0;
        marks[r] = -1;
        for (int j = base + center - Tolerance; j <= base + center + Tolerance; j++) {
            if (scores[j] > peak) {
                peak = scores[j];
                marks[r] = j - base;
            }
        }
        if (peak < best / 20) marks[r] = -1;
    }
    return Aligned;
}

AlignmentResult compareProbes(const float *samples, size_t count, double rate, Alignment *result) {
    if (!samples || !result || !isfinite(rate) || rate < 12000 || rate > 192000 ||
        count < rate * 3.45 || count > rate * 9.) return NoSignal;
    int n = (int)floor((count - 1) * (1000*K) / rate);
    float *work = calloc(2*n, sizeof *work);
    if (!work) return NoSignal;
    AlignmentResult status = NoSignal;
    int clipped = 0;
    for (int i = 0; i < n; ++i) {
        double index = i * rate / (1000*K);
        size_t j = (size_t)index;
        if (j+1 >= count) goto done;
        double frac = index - j;
        work[i] = samples[j] * (1. - frac) + samples[j+1] * frac;
        if (!isfinite(work[i]) || (fabsf(work[i]) >= .999f && ++clipped > 12)) {
            status = ClippedSignal;
            goto done;
        }
    }
    int marks[2][Rounds];
    for (int side = 0; side < 2; ++side) {
        memset(work+n, 0, n * sizeof(float));
        correlate(work, n, side, work+n);
        status = arrivals(work+n, n, side, marks[side]);
        if (status != Aligned) goto done;
    }
    int used = 0;
    double diff[Rounds] = {0};
    for (int r = 0; r < Rounds; ++r) {
        if (marks[0][r] < 0 || marks[1][r] < 0) continue;
        double d = (double)(marks[0][r] - marks[1][r]) / K;
        int j = used++;
        while (j > 0 && diff[j-1] > d) { diff[j] = diff[j-1]; --j; }
        diff[j] = d;
    }
    if (used < 3 || diff[used-1] - diff[0] > 3.) {
        status = InconsistentSignal;
        goto done;
    }
    double offset = (diff[(used-1)/2] + diff[used/2]) / 2.;
    if (fabs(offset) >= 200.5) { status = BeyondLimit; goto done; }
    *result = (Alignment){(int)lround(offset), diff[used-1] - diff[0], used};
    status = Aligned;
done:
    memset_s(work, 2*n*sizeof(float), 0, 2*n*sizeof(float));
    free(work);
    return status;
}
