#include "original_glow.h"
#include <math.h>
#include <stdbool.h>

typedef struct {
    float period, rise, decay, low, peak;
    float near_px, far_px, core_white, line_bright;
    float band_opacity, band_bright, band_falloff;
    float halo_opacity, halo_bright, halo_falloff;
} GlowMaterial;

/* MI_OverlayOutline_Hint_SoulGlow_M2 and MI_OverlayOutline_Focus_Glow
 * override the base material defaults. Distances below are in scene metres. */
static const GlowMaterial hint = {
    2.8f, .12f, 5.f, .45f, 1.7f,
    10.f, 8.f, .35f, 1.4f,
    .3f, 1.f, 4.f,
    .28f, .9f, 1.8f
};
static const GlowMaterial focus = {
    .9f, .15f, 4.f, .75f, 1.6f,
    14.f, 10.f, .45f, 2.f,
    .45f, 1.3f, 4.5f,
    .5f, 1.2f, 2.6f
};

static float mix(float a, float b, float t) { return a + (b - a) * t; }
static float display(float radiance)
{
    float value=.13f*radiance;
    return sqrtf(value/(1.f+value));
}
static float saturate(float x) { return x < 0.f ? 0.f : x > 1.f ? 1.f : x; }
static float fract(float x) { return x - floorf(x); }

float original_glow_seed(float x, float y, float z)
{
    /* The compiled shader hashes ObjectPositionWS in UE centimetres. */
    float dot = (x * 100.f) * 12.9898f + (z * 100.f) * 78.233002f
              + (y * 100.f) * 37.719002f;
    return fract(sinf(dot) * 43758.546875f);
}

static float pulse_at(const GlowMaterial *m, float seconds, float seed)
{
    float p = fract(seconds / m->period + seed);
    float t = p / m->rise;
    float envelope = p < m->rise ? t * t * (3.f - 2.f * t)
                                 : exp2f(-m->decay * (p - m->rise));
    return mix(m->low, m->peak, envelope);
}

GlowStyle original_glow(GlowVariant variant, float seconds, float focus_age,
                        float exit_age, float distance_metres, float seed)
{
    bool focused = focus_age >= 0.f;
    const GlowMaterial *m = focused ? &focus : &hint;
    float pulse = pulse_at(m, seconds, seed);
    float burst = focused ? exp2f(-4.f * focus_age / .6f) : 0.f;
    float fade = focused ? saturate(exit_age / .3f) : 0.f;
    float depth = saturate((distance_metres - 1.5f) / 4.5f);
    float boost = 1.f + 1.5f * burst;
    float spread = (1.f + .9f * burst) * (1.f - .3f * fade);
    float radius = mix(m->near_px, m->far_px, depth) * spread;

    /* Focus ExitColor matches the hint, including the Gray override. */
    float to_hint = focused ? fade : 1.f;
    float r = mix(2.f, .45f, to_hint);
    float g = mix(.2f, .75f, to_hint);
    float b = mix(1.8f, 2.f, to_hint);
    if (variant == GLOW_GRAY) r = g = b = mix(2.f, .78f, to_hint);
    float peak = fmaxf(r, fmaxf(g, b));
    float intensity = variant == GLOW_MIRROR ? 50.f : 4.5f;
    /* The body has its own opacity and colour before the line's white mix.
     * Use neutral flicker. Do not apply the edge pool or burst brightness. */
    float coverage=pulse*(1.f-.45f*fade);
    GlowSurface surface={
        display(r*intensity),display(g*intensity),display(b*intensity),
        coverage*(focused ? .04f+.06f*burst : .02f),
        coverage*(focused ? .25f : .20f)
    };
    float energy = .13f * peak * intensity * pulse * (1.f - .45f * fade);
    r /= peak;
    g /= peak;
    b /= peak;

    /* Collapse the three edge taps and the band into one LCD pixel.
     * Use the material's PoolBase with neutral spatial noise. Per-pixel
     * Fresnel, depth sampling and flicker are absent from this uniform. */
    const float scale = 400.f / 1600.f, edge = 1.5f;
    float line = (1.f + .8f + .5f) / 3.f * m->line_bright * boost;
    float band = m->band_opacity * m->band_bright * exp2f(-edge / m->band_falloff);
    float white = m->core_white * line / (line + band);
    float core = energy * mix(.75f, .9f, depth) * (line + band);
    float falloff = m->halo_falloff * sqrtf(pulse) * spread;
    float halo = energy * m->halo_opacity * m->halo_bright * boost
               * exp2f(-.5f * (radius - edge) / falloff);

    /* RGBA8 display approximation. Map HDR intensity to coverage, leaving
     * headroom for the additive halo and the scene's bloom pass. */
    return (GlowStyle){
        .core = {sqrtf(mix(r, 1.f, white)), sqrtf(mix(g, 1.f, white)),
                 sqrtf(mix(b, 1.f, white)), core / (1.f + core), 3.f * edge * scale},
        .halo = {sqrtf(r), sqrtf(g), sqrtf(b), halo / (1.f + 3.f * halo), radius * scale},
        .surface = surface
    };
}
