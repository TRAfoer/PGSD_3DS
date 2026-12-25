#ifndef PGSD_ROUND_H
#define PGSD_ROUND_H

#include <stdbool.h>
#include <stdint.h>

enum {
    ROUND_LIMIT = 10,
    ROUND_REVEAL_MS = 1200,
    ROUND_SKIP_MS = 250,
    ROUND_HIDDEN = -99
};

typedef enum {
    ROUND_GROUP, ROUND_PICK, ROUND_REVEAL, ROUND_RESULT, ROUND_OVER
} RoundPhase;

typedef enum {
    ROUND_LEFT, ROUND_RIGHT, ROUND_A, ROUND_B, ROUND_X, ROUND_Y
} RoundKey;

typedef enum {
    ROUND_NONE, ROUND_MOVE, ROUND_ACCEPT, ROUND_REROLL, ROUND_PEEK,
    ROUND_CANCEL, ROUND_LOCK, ROUND_SETTLE, ROUND_NEXT, ROUND_RESTART
} RoundAction;

typedef struct {
    RoundPhase phase;
    int number, coins, player_heat, cpu_heat, player_limit, cpu_limit;
    int combo[3];                /* Sorted hint, independent of cup positions. */
    int focus, touch_focus;      /* touch_focus is -1 until the first cup tap. */
    int peek, pick, cpu_pick;    /* Zero-based indices, -1 until used. */
    int reveal_ms;

    /* Internal state. Views should query round_visible for cup contents. */
    uint32_t rng;
    unsigned drink_ids[3], known, player_mask, cpu_mask;
    bool committed, adjusted;
    int player_delta, cpu_delta;
    int group, cups[3];
    bool touch_down;
    int touch_target;
} Round;

void round_init(Round *r, uint32_t seed);
void round_upgrades(Round *r, unsigned coins, unsigned cooling);
RoundAction round_key(Round *r, RoundKey key); /* One call per key press. */
RoundAction round_lock(Round *r,unsigned player_mask,unsigned broken_mask);
/* Feed every frame. Actions fire on release, ignoring release coordinates. */
RoundAction round_touch(Round *r, bool down, int x, int y);
RoundAction round_tick(Round *r, unsigned elapsed_ms);
int round_visible(const Round *r, int cup); /* ROUND_HIDDEN if unknown or invalid. */

#endif
