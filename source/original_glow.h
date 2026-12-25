#pragma once

/* Variant numbers are shared with the interact point export. */
typedef enum { GLOW_NORMAL = 0, GLOW_GRAY = 1, GLOW_MIRROR = 2 } GlowVariant;

/* Straight RGBA in [0,1], outer radius in 400-wide top-screen pixels.
 * Use SRC_ALPHA for both layers, ONE_MINUS_SRC_ALPHA for the core's
 * destination and ONE for the additive halo's destination. */
typedef struct { float r, g, b, a, pixels; } GlowLayer;
/* Body coverage = base + rim * (1 - abs(N dot V))^3. */
typedef struct { float r,g,b,base,rim; } GlowSurface;
typedef struct { GlowLayer core, halo; GlowSurface surface; } GlowStyle;

/* Object centre in scene metres (Y up). Cache once per object. */
float original_glow_seed(float x, float y, float z);

/* Use the scene clock in seconds. A negative focus_age selects the soul hint.
 * Pass a negative exit_age while focused. Continue advancing focus_age during
 * the 0.3 s exit, then switch to the hint or stop drawing at the call site. */
GlowStyle original_glow(GlowVariant variant, float seconds, float focus_age,
                        float exit_age, float distance_metres, float seed);
