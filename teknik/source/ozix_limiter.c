/* Stereo LADSPA adapter for the independently validated Limiter32 arithmetic. */
#ifdef OZIX_MINIMAL_HEADERS
typedef __SIZE_TYPE__ size_t;
extern void *calloc(size_t, size_t);
extern void free(void *);
extern void *memset(void *, int, size_t);
extern void *memcpy(void *, const void *, size_t);
extern double exp(double);
#define NULL ((void *)0)
#define FLT_MAX __FLT_MAX__
#define isfinite(x) __builtin_isfinite(x)
#define fabsf(x) __builtin_fabsf(x)
#define copysignf(x,y) __builtin_copysignf(x,y)
#else
#include <float.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#endif

#ifndef OZIX_CEILING
#define OZIX_CEILING 0.95f
#endif
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#ifdef OZIX_MINIMAL_HEADERS
int _fltused = 0;
#endif
#else
#define EXPORT __attribute__((visibility("default")))
#endif

typedef void *Handle;
typedef struct { int hint; float lower; float upper; } RangeHint;
typedef struct Descriptor Descriptor;
struct Descriptor {
    unsigned long id;
    const char *label;
    int properties;
    const char *name;
    const char *maker;
    const char *copyright;
    unsigned long port_count;
    const int *port_descriptors;
    const char * const *port_names;
    const RangeHint *port_hints;
    void *implementation;
    Handle (*instantiate)(const Descriptor *, unsigned long);
    void (*connect)(Handle, unsigned long, float *);
    void (*activate)(Handle);
    void (*run)(Handle, unsigned long);
    void (*run_adding)(Handle, unsigned long);
    void (*set_adding_gain)(Handle, float);
    void (*deactivate)(Handle);
    void (*cleanup)(Handle);
};

typedef struct {
    float *ports[4];
    float ring[2][80];
    unsigned long read;
    unsigned long write;
    float attack;
    float release;
    float detector[4];
    float minimum_gain;
    unsigned long long clips;
} Limiter;

static void activate(Handle handle) {
    Limiter *s = handle;
    memset(s->ring, 0, sizeof(s->ring));
    memset(s->detector, 0, sizeof(s->detector));
    s->detector[3] = 1.0f;
    s->minimum_gain = 1.0f;
    s->clips = 0;
    s->read = 1;
    s->write = 0;
}

static Handle instantiate(const Descriptor *descriptor, unsigned long rate) {
    (void)descriptor;
    if (rate == 0 || rate > 768000) return NULL;
    Limiter *s = calloc(1, sizeof(*s));
    if (s == NULL) return NULL;
    float fs = (float)rate;
    float denominator = (40.0f / fs) * fs;
    s->attack = (float)exp((double)(-1.0f / denominator));
    s->release = (float)exp((double)(-1.0f / (fs * 0.5f)));
    activate(s);
    return s;
}

static void connect_port(Handle handle, unsigned long port, float *data) {
    Limiter *s = handle;
    if (port < 4) s->ports[port] = data;
}

static float normalize(float value) {
    if (!isfinite(value)) return 0.0f;
    float normalized = value / OZIX_CEILING;
    if (!isfinite(normalized)) normalized = copysignf(FLT_MAX, value);
    return normalized;
}

static void run(Handle handle, unsigned long count) {
    Limiter *s = handle;
    for (unsigned long i = 0; i < count; ++i) {
        /* Read both inputs first to permit in-place processing. */
        float left = s->ports[0] ? s->ports[0][i] : 0.0f;
        float right = s->ports[1] ? s->ports[1][i] : 0.0f;
        s->ring[0][s->write] = normalize(left);
        s->ring[1][s->write] = normalize(right);
        float peak = 0.0f;
        float last_peak = 0.0f;
        for (int ear = 0; ear < 2; ++ear) {
            last_peak = 0.0f;
            for (int j = 0; j < 80; ++j) {
                float magnitude = fabsf(s->ring[ear][j]);
                if (magnitude > last_peak) last_peak = magnitude;
            }
            if (last_peak > peak) peak = last_peak;
        }
        float previous = s->detector[2];
        float coefficient = peak > previous ? s->attack : s->release;
        float change = (1.0f - coefficient) * (peak - previous);
        float envelope = change + previous;
        float gain = envelope > 1.0f ? 1.0f / envelope : 1.0f;
        s->detector[0] = last_peak;
        s->detector[1] = envelope;
        s->detector[2] = envelope;
        s->detector[3] = gain;
        if (gain < s->minimum_gain) s->minimum_gain = gain;
        for (int ear = 0; ear < 2; ++ear) {
            float value = s->ring[ear][s->read] * gain;
            if (fabsf(value) > 1.0f) {
                value = copysignf(1.0f, value);
                ++s->clips;
            }
            if (s->ports[ear + 2]) s->ports[ear + 2][i] = value * OZIX_CEILING;
        }
        s->read = (s->read + 1) % 80;
        s->write = (s->write + 1) % 80;
    }
}

static void cleanup(Handle handle) { free(handle); }
static const int ports[] = {9, 9, 10, 10};
static const char * const names[] = {"Left Input", "Right Input", "Left Output", "Right Output"};
static const RangeHint hints[4] = {{0,0,0},{0,0,0},{0,0,0},{0,0,0}};
static const Descriptor descriptor = {
    410001, "ozix_stereo_limiter", 4, "Ozix Stereo Limiter", "Ozix Spatial Audio",
    "2026 Ozix Spatial Audio", 4, ports, names, hints, NULL,
    instantiate, connect_port, activate, run, NULL, NULL, NULL, cleanup
};

EXPORT const Descriptor *ladspa_descriptor(unsigned long index) {
    return index == 0 ? &descriptor : NULL;
}

/* Read-only verification entry point, unused by PipeWire. */
EXPORT void ozix_debug(Handle handle, float *state, unsigned long *indices, float *ring) {
    Limiter *s = handle;
    state[0] = s->attack; state[1] = s->release;
    memcpy(state + 2, s->detector, sizeof(s->detector));
    state[6] = s->minimum_gain;
    indices[0] = s->read; indices[1] = s->write;
    memcpy(ring, s->ring, sizeof(s->ring));
}
EXPORT unsigned long long ozix_clip_count(Handle handle) {
    return ((Limiter *)handle)->clips;
}
