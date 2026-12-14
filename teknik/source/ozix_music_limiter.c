/* Experimental Music renderer. The reference limiter remains a separate build.
 * Peak interpolation and the 129-frame maximum precede two 64-frame means.
 * 143 frames of guard lookahead plus 79 frames in the reference detector.
 * No allocations, locks or operating-system calls occur in music_run(). */
#define ladspa_descriptor ozix_reference_descriptor
#define ozix_debug ozix_reference_debug
#define ozix_clip_count ozix_reference_clip_count
#include "ozix_limiter.c"
#undef ladspa_descriptor
#undef ozix_debug
#undef ozix_clip_count
#include <stdint.h>
#include <math.h>

#define MUSIC_DELAY 143
#define MUSIC_RING 256
#define MUSIC_LIMIT 0.92
#define MUSIC_FAULT_LIMIT 64.0f

typedef struct {
    float *ports[4];
    Limiter *reference;
    float original[2][MUSIC_RING];
    double coefficient[3][32];
    double deque_value[MUSIC_RING];
    uint64_t deque_index[MUSIC_RING];
    unsigned head, size;
    double mean_a[64], mean_b[64], sum_a, sum_b;
    uint64_t frame;
} Music;

static double i0(double x) {
    double term = 1.0, sum = 1.0;
    for (unsigned k = 1; k < 64; ++k) {
        term *= x*x/(4.0*k*k);
        sum += term;
        if (term < sum*1e-16) break;
    }
    return sum;
}

static void music_activate(Handle handle) {
    Music *s = handle;
    activate(s->reference);
    memset(s->original, 0, sizeof(s->original));
    memset(s->mean_a, 0, sizeof(s->mean_a));
    memset(s->mean_b, 0, sizeof(s->mean_b));
    s->sum_a = s->sum_b = 0;
    s->frame = 0; s->head = s->size = 0;
}

static Handle music_instantiate(const Descriptor *d, unsigned long rate) {
    (void)d;
    /* FIR model, interpolation and all time constants target 48 kHz. */
    if (rate != 48000) return NULL;
    Music *s = calloc(1, sizeof(*s));
    if (!s) return NULL;
    s->reference = instantiate(NULL, rate);
    if (!s->reference) { free(s); return NULL; }
    const double pi = 3.14159265358979323846;
    for (unsigned phase=0; phase<3; ++phase) {
        double sum=0, t=(phase+1)*0.25;
        for (unsigned j=0; j<32; ++j) {
            double u=(double)j-15-t;
            double r=2.0*j/31.0-1.0;
            double c=(fabs(u)<1e-14 ? 1.0 : sin(pi*u)/(pi*u));
            c *= i0(8.0*sqrt(fmax(0.0,1.0-r*r)))/i0(8.0);
            s->coefficient[phase][j]=c; sum+=c;
        }
        for (unsigned j=0; j<32; ++j) s->coefficient[phase][j]/=sum;
    }
    music_activate(s);
    return s;
}

static void music_connect(Handle handle, unsigned long port, float *data) {
    if (port<4) ((Music *)handle)->ports[port]=data;
}

static float music_clean(float value) {
    if (!isfinite(value)) return 0;
    /* Bound corrupted finite samples before the shared detector stores them.
     * This is a fault bound, not a listening gain or output threshold. */
    return fmaxf(-MUSIC_FAULT_LIMIT, fminf(MUSIC_FAULT_LIMIT,value));
}

static void music_run(Handle handle, unsigned long count) {
    Music *s=handle;
    for (unsigned long i=0; i<count; ++i,++s->frame) {
        uint64_t n=s->frame;
        float input[2]={music_clean(s->ports[0] ? s->ports[0][i] : 0),
                        music_clean(s->ports[1] ? s->ports[1][i] : 0)};
        connect_port(s->reference,0,input); connect_port(s->reference,1,input+1);
        unsigned at=s->reference->read;
        run(s->reference,1);
        for (unsigned ear=0; ear<2; ++ear) {
            float sample=s->reference->ring[ear][at]*s->reference->detector[3]*OZIX_CEILING;
            s->original[ear][n%MUSIC_RING]=music_clean(sample);
        }
        double peak=0;
        if (n>=16) {
            for (unsigned ear=0; ear<2; ++ear) {
                peak=fmax(peak,fabs(s->original[ear][(n-16)%MUSIC_RING]));
                for (unsigned phase=0; phase<3; ++phase) {
                    double v=0;
                    for (unsigned j=0; j<32; ++j) {
                        if (n>=j) v+=s->coefficient[phase][31-j]*s->original[ear][(n-j)%MUSIC_RING];
                    }
                    peak=fmax(peak,fabs(v));
                }
            }
        }
        double reduction=1.0-MUSIC_LIMIT/fmax(peak,MUSIC_LIMIT);
        /* Maximum of the current and previous 128 reductions. */
        while (s->size && s->deque_index[s->head]+129<=n) {
            s->head=(s->head+1)%MUSIC_RING; --s->size;
        }
        while (s->size) {
            unsigned tail=(s->head+s->size-1)%MUSIC_RING;
            if (s->deque_value[tail]>reduction) break;
            --s->size;
        }
        unsigned tail=(s->head+s->size)%MUSIC_RING;
        s->deque_value[tail]=reduction; s->deque_index[tail]=n; ++s->size;
        double held=n>=80 ? s->deque_value[s->head] : 0;
        unsigned pos=(unsigned)(n%64);
        s->sum_a+=held-s->mean_a[pos]; s->mean_a[pos]=held;
        double average=s->sum_a/64.0;
        s->sum_b+=average-s->mean_b[pos]; s->mean_b[pos]=average;
        double gain=fmax(0.0,fmin(1.0,1.0-s->sum_b/64.0));
        for (unsigned ear=0; ear<2; ++ear) {
            double value=n>=MUSIC_DELAY ? s->original[ear][(n-MUSIC_DELAY)%MUSIC_RING]*gain : 0;
            /* Final sample ceiling covers numerical error and invalid state. */
            if (!isfinite(value)) value=0;
            value=fmax(-MUSIC_LIMIT,fmin(MUSIC_LIMIT,value));
            if (s->ports[ear+2]) s->ports[ear+2][i]=(float)value;
        }
    }
}

static void music_cleanup(Handle handle) {
    Music *s=handle;
    cleanup(s->reference); free(s);
}

static const Descriptor music_descriptor={
    410002,"ozix_music_limiter",4,"Ozix Music Limiter","Ozix Spatial Audio",
    "2026 Ozix Spatial Audio",4,ports,names,hints,NULL,
    music_instantiate,music_connect,music_activate,music_run,NULL,NULL,NULL,music_cleanup
};
EXPORT const Descriptor *ladspa_descriptor(unsigned long index) {
    return index==0 ? &music_descriptor : NULL;
}
