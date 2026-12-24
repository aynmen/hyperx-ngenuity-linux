/* Stereo look-ahead peak limiter as a LADSPA plugin.
 * Build: gcc -O2 -shared -fPIC -o limiter.so limiter.c -lm
 *
 * Quiet and normal sound passes unchanged. Peaks above the ceiling are turned
 * down smoothly just before they arrive, on both channels together. */
#include <math.h>
#include <stdlib.h>

#define CEILING 0.98f
#define MAX_WINDOW 1024

/* The parts of ladspa.h (API 1.1) that a host reads. */
typedef struct { int hints; float lower, upper; } RangeHint;
typedef struct Descriptor {
    unsigned long id;
    const char *label;
    int properties;
    const char *name, *maker, *copyright;
    unsigned long port_count;
    const int *port_descriptors;
    const char *const *port_names;
    const RangeHint *port_hints;
    void *data;
    void *(*instantiate)(const struct Descriptor *, unsigned long rate);
    void (*connect_port)(void *, unsigned long port, float *);
    void (*activate)(void *);
    void (*run)(void *, unsigned long count);
    void (*run_adding)(void *, unsigned long);
    void (*set_run_adding_gain)(void *, float);
    void (*deactivate)(void *);
    void (*cleanup)(void *);
} Descriptor;

typedef struct {
    float *port[4];                /* in L, in R, out L, out R */
    float delay[2][MAX_WINDOW];
    float need[MAX_WINDOW];        /* gain each recent sample needs */
    float env[MAX_WINDOW];         /* gain after hold and release */
    double sum;                    /* sum of env, for the moving average */
    float hold, level, release;
    int window, pos;
} Limiter;

static void activate(void *handle)
{
    Limiter *l = handle;
    for (int i = 0; i < MAX_WINDOW; i++) {
        l->delay[0][i] = l->delay[1][i] = 0;
        l->need[i] = l->env[i] = 1;
    }
    l->sum = l->window;
    l->hold = l->level = 1;
    l->pos = 0;
}

static void *instantiate(const Descriptor *d, unsigned long rate)
{
    (void)d;
    Limiter *l = calloc(1, sizeof *l);
    if (!l)
        return NULL;
    l->window = (int)(rate * 0.003);                 /* 3 ms look-ahead */
    if (l->window < 8)
        l->window = 8;
    if (l->window > MAX_WINDOW)
        l->window = MAX_WINDOW;
    l->release = 1 - expf(-1 / (0.12f * rate));      /* 120 ms recovery */
    activate(l);
    return l;
}

static void connect_port(void *handle, unsigned long port, float *data)
{
    if (port < 4)
        ((Limiter *)handle)->port[port] = data;
}

static void run(void *handle, unsigned long count)
{
    Limiter *l = handle;
    int n = l->window;
    for (unsigned long i = 0; i < count; i++) {
        float x[2] = {l->port[0][i], l->port[1][i]};
        for (int c = 0; c < 2; c++)
            if (!isfinite(x[c]))
                x[c] = 0;
        float peak = fmaxf(fabsf(x[0]), fabsf(x[1]));
        float need = peak > CEILING ? CEILING / peak : 1, old = l->need[l->pos];
        l->need[l->pos] = need;

        /* Lowest gain in the window; rescan only when the lowest one leaves. */
        if (need <= l->hold) {
            l->hold = need;
        } else if (old == l->hold) {
            l->hold = need;
            for (int k = 0; k < n; k++)
                if (l->need[k] < l->hold)
                    l->hold = l->need[k];
        }
        float hold = l->hold;
        if (hold < l->level)
            l->level = hold;
        else
            l->level += (hold - l->level) * l->release;

        l->sum += l->level - l->env[l->pos];
        l->env[l->pos] = l->level;
        float gain = (float)(l->sum / n);

        l->delay[0][l->pos] = x[0];
        l->delay[1][l->pos] = x[1];
        l->pos = (l->pos + 1) % n;                   /* now the oldest sample */
        l->port[2][i] = l->delay[0][l->pos] * gain;
        l->port[3][i] = l->delay[1][l->pos] * gain;
    }
}

static const int ports[] = {1 | 8, 1 | 8, 2 | 8, 2 | 8};   /* audio in/out */
static const char *const names[] = {"In L", "In R", "Out L", "Out R"};
static const RangeHint hints[4];
static const Descriptor descriptor = {
    .id = 4801, .label = "limiter", .name = "Look-ahead limiter",
    .maker = "hyperx-linux", .copyright = "None", .port_count = 4,
    .port_descriptors = ports, .port_names = names, .port_hints = hints,
    .instantiate = instantiate, .connect_port = connect_port,
    .activate = activate, .run = run, .cleanup = free,
};

const Descriptor *ladspa_descriptor(unsigned long index)
{
    return index ? NULL : &descriptor;
}
