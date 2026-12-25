#include "original_glow.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static void close_to(float actual, float expected)
{
    assert(fabsf(actual - expected) < .00001f);
}

static void check_layer(GlowLayer l)
{
    assert(l.r >= 0 && l.r <= 1 && l.g >= 0 && l.g <= 1 && l.b >= 0 && l.b <= 1);
    assert(l.a > 0 && l.a <= 1 && l.pixels >= 1);
}

static void check_phase(void)
{
    close_to(original_glow_seed(0, 0, 0), 0);
    float hash = sinf(100.f * 37.719002f) * 43758.546875f;
    close_to(original_glow_seed(0, 1, 0), hash - floorf(hash));
    float seed = original_glow_seed(-.54f, .22f, 2.36f);
    assert(seed >= 0 && seed < 1);
    for (int i = 0; i < 2; ++i) {
        float age = i ? 5.f : -1.f;
        float period = i ? .9f : 2.8f;
        float rise = i ? .15f : .12f;
        float decay = i ? 4.f : 5.f;
        float low = i ? .75f : .45f, peak = i ? 1.6f : 1.7f;
        GlowStyle start = original_glow(GLOW_NORMAL, 0, age, -1, 2, 0);
        GlowStyle top = original_glow(GLOW_NORMAL, rise * period, age, -1, 2, 0);
        GlowStyle repeat = original_glow(GLOW_NORMAL, period, age, -1, 2, rise);
        GlowStyle half = original_glow(GLOW_NORMAL, 0, age, -1, 2, rise + 1.f / decay);
        assert(start.core.a < top.core.a && start.halo.a < top.halo.a);
        close_to(top.core.a, repeat.core.a);
        close_to(top.halo.a, repeat.halo.a);
        close_to(start.surface.base, low * (i ? .04f : .02f));
        close_to(top.surface.base, peak * (i ? .04f : .02f));
        close_to(top.surface.rim, peak * (i ? .25f : .20f));
        close_to(top.surface.base, repeat.surface.base);
        /* Invert the coverage curve to check the falloff and pulse range. */
        float min_power = start.core.a / (1 - start.core.a);
        float max_power = top.core.a / (1 - top.core.a);
        close_to(max_power / min_power, peak / low);
        close_to(half.core.a / (1 - half.core.a), .5f * (min_power + max_power));
    }
}

static void check_transition(void)
{
    GlowStyle hint = original_glow(GLOW_NORMAL, 0, -1, -1, 1, 0);
    GlowStyle enter = original_glow(GLOW_NORMAL, 0, 0, -1, 1, 0);
    GlowStyle steady = original_glow(GLOW_NORMAL, 0, 6, -1, 1, 0);
    GlowStyle exit = original_glow(GLOW_NORMAL, 0, 6, .3f, 1, 0);
    GlowStyle mirror = original_glow(GLOW_MIRROR, 0, 6, -1, 1, 0);
    assert(hint.core.b > hint.core.g && hint.core.g > hint.core.r);
    assert(steady.core.r > steady.core.b && steady.core.b > steady.core.g);
    assert(mirror.core.a > steady.core.a && mirror.halo.a > steady.halo.a);
    assert(enter.core.a > steady.core.a && steady.core.a > exit.core.a);
    close_to(enter.surface.base, .075f);
    close_to(exit.surface.base, steady.surface.base * .55f);
    assert(hint.surface.b>hint.surface.r && steady.surface.r>steady.surface.g);
    assert(mirror.surface.r>steady.surface.r && mirror.surface.base==steady.surface.base);
    close_to(hint.halo.r, exit.halo.r);
    close_to(hint.halo.g, exit.halo.g);
    close_to(hint.halo.b, exit.halo.b);
    close_to(hint.core.pixels, 1.125f);
    close_to(hint.halo.pixels, 2.5f);
    close_to(enter.halo.pixels, 3.5f * 1.9f);
    close_to(original_glow(GLOW_NORMAL, 0, .6f, -1, 1, 0).halo.pixels, 3.5f * (1 + .9f / 16));
    close_to(steady.halo.pixels, 3.5f);
    close_to(exit.halo.pixels, 3.5f * .7f);
    close_to(original_glow(GLOW_NORMAL, 0, -1, -1, 3.75f, 0).halo.pixels, 2.25f);
    close_to(original_glow(GLOW_NORMAL, 0, -1, -1, 7, 0).halo.pixels, 2.f);
    close_to(original_glow(GLOW_NORMAL, 0, 6, -1, 7, 0).halo.pixels, 2.5f);
}

int main(void)
{
    check_phase();
    check_transition();
    for (int variant = GLOW_NORMAL; variant <= GLOW_MIRROR; ++variant) {
        for (int i = 0; i < 480; ++i) {
            float t = i / 60.f;
            GlowStyle s = original_glow((GlowVariant)variant, t, t - 3, t - 7.7f, t, .75f);
            check_layer(s.core);
            check_layer(s.halo);
            assert(s.halo.a < s.core.a && s.halo.a < 1.f / 3);
            assert(s.halo.pixels > s.core.pixels);
            if (variant == GLOW_GRAY) {
                assert(s.core.r == s.core.g && s.core.g == s.core.b);
                assert(s.halo.r == s.halo.g && s.halo.g == s.halo.b);
            }
        }
    }
    puts("Original glow phase, transitions, variant colours and screen widths passed.");
    return 0;
}
