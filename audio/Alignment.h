#pragma once
#include <stddef.h>

// The private measuring route always probes tablet first, Mac second.
// Positive delays the Mac, independent of the user's stereo assignment.
enum { ProbeRate = 48000, ProbeLengthMS = 3950, ProbeFrames = ProbeLengthMS * 48 };
typedef struct {
    int offsetMS;
    double spreadMS;
    int pairs;
} Alignment;

typedef enum { Aligned, NoSignal, ClippedSignal, InconsistentSignal, BeyondLimit } AlignmentResult;
void makeProbes(float *left, float *right, float levelDB);
AlignmentResult compareProbes(const float *samples, size_t count, double rate, Alignment *result);
