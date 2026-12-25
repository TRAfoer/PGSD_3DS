#include "round.h"
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

static RoundAction tap(Round *r, int x, int y)
{
    CHECK(round_touch(r, true, x, y) == ROUND_NONE);
    CHECK(round_touch(r, true, x, y) == ROUND_NONE);
    return round_touch(r, false, 0, 0);
}

static void hidden(const Round *r)
{
    for (int i = -1; i <= 3; ++i)
        CHECK(round_visible(r, i) == ROUND_HIDDEN);
}

static void group_and_peek(void)
{
    Round r;
    round_init(&r, 0);
    CHECK(r.number == 1 && r.coins == 3 && r.phase == ROUND_GROUP);
    CHECK(r.player_heat == 0 && r.cpu_heat == 0);
    CHECK(r.peek == -1 && r.pick == -1 && r.cpu_pick == -1);
    CHECK(tap(&r, 130, 60) == ROUND_NONE);
    CHECK(tap(&r, 130, 60) == ROUND_NONE);
    CHECK(round_key(&r, ROUND_Y) == ROUND_NONE);
    hidden(&r);
    for (int i = 2; i >= 0; --i) {
        Round prev = r;
        CHECK(round_key(&r, ROUND_X) == ROUND_REROLL);
        CHECK(r.coins == i && memcmp(prev.combo, r.combo, sizeof r.combo) != 0);
        Round deal = r;
        CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
        CHECK(round_key(&r, ROUND_X) == ROUND_NONE);
        CHECK(round_key(&r, ROUND_B) == ROUND_CANCEL);
        CHECK(r.phase == ROUND_GROUP && r.coins == i);
        CHECK(r.rng == deal.rng && memcmp(r.cups, deal.cups, sizeof r.cups) == 0);
        hidden(&r);
    }
    uint32_t rng = r.rng;
    CHECK(tap(&r, 120, 215) == ROUND_NONE && r.coins == 0 && r.rng == rng);
    CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
    hidden(&r);
    CHECK(round_key(&r, ROUND_LEFT) == ROUND_MOVE && r.focus == 2);
    CHECK(round_key(&r, ROUND_Y) == ROUND_PEEK && r.peek == 2 && r.coins == 0);
    CHECK(round_key(&r, ROUND_RIGHT) == ROUND_MOVE && r.focus == 0);
    CHECK(round_key(&r, ROUND_Y) == ROUND_NONE && r.peek == 2);
    CHECK(round_key(&r, ROUND_B) == ROUND_NONE && r.phase == ROUND_PICK);
    CHECK(round_visible(&r, 2) == r.cups[2]);
    CHECK(round_visible(&r, 1) == ROUND_HIDDEN && round_visible(&r, 0) == ROUND_HIDDEN);
}

static void touch_boundaries(void)
{
    Round r;
    round_init(&r, UINT32_MAX);
    CHECK(tap(&r, 311, 239) == ROUND_ACCEPT);
    for (int x = -1; x <= 320; ++x) {
        int cup = x >= 8 && x <= 103 ? 0 : x >= 112 && x <= 207 ? 1 :
                  x >= 216 && x <= 311 ? 2 : -1;
        Round copy = r;
        CHECK(tap(&copy, x, 43) == ROUND_NONE);
        CHECK(tap(&copy, x, 140) == ROUND_NONE);
        CHECK(tap(&copy, x, 199) == ROUND_NONE);
        CHECK(tap(&copy, x, 240) == ROUND_NONE);
        CHECK(tap(&copy, x, 44) == (cup < 0 ? ROUND_NONE : ROUND_MOVE));
        CHECK(copy.touch_focus == cup);
        CHECK(tap(&copy, x, 139) == (cup < 0 ? ROUND_NONE : ROUND_LOCK));
        CHECK(copy.pick == cup);
        copy = r;
        RoundAction bar = cup < 0 ? ROUND_NONE : cup == 0 ? ROUND_CANCEL :
                          cup == 1 ? ROUND_PEEK : ROUND_LOCK;
        CHECK(tap(&copy, x, 200) == bar);
        copy = r;
        CHECK(tap(&copy, x, 239) == bar);
    }
    CHECK(round_touch(&r, true, 8, 44) == ROUND_NONE);
    CHECK(round_touch(&r, true, 104, 44) == ROUND_NONE);
    CHECK(round_touch(&r, true, 8, 44) == ROUND_NONE);
    CHECK(round_touch(&r, false, 8, 44) == ROUND_NONE);
    CHECK(r.touch_focus == -1);
    CHECK(round_touch(&r, true, 8, 200) == ROUND_NONE);
    CHECK(round_touch(&r, true, 216, 200) == ROUND_NONE);
    CHECK(round_touch(&r, false, 0, 0) == ROUND_NONE);
    CHECK(round_touch(&r, true, 216, 200) == ROUND_NONE);
    CHECK(round_key(&r, ROUND_B) == ROUND_CANCEL);
    CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
    CHECK(round_touch(&r, true, 216, 200) == ROUND_NONE);
    CHECK(round_touch(&r, false, 0, 0) == ROUND_NONE);
    CHECK(tap(&r, 8, 44) == ROUND_MOVE);
    CHECK(tap(&r, 216, 139) == ROUND_MOVE);
    CHECK(tap(&r, 311, 44) == ROUND_LOCK && r.pick == 2);
    CHECK(round_touch(&r, true, 311, 239) == ROUND_NONE);
    CHECK(round_tick(&r, UINT_MAX) == ROUND_SETTLE);
    CHECK(round_touch(&r, false, 0, 0) == ROUND_NONE);
    CHECK(r.phase == ROUND_RESULT && r.number == 1);
}

static void input_equivalence(void)
{
    Round keys, pen;
    round_init(&keys, 111);
    round_init(&pen, 111);
    CHECK(round_key(&keys, ROUND_X) == ROUND_REROLL);
    CHECK(tap(&pen, 120, 200) == ROUND_REROLL);
    CHECK(round_key(&keys, ROUND_A) == ROUND_ACCEPT);
    CHECK(tap(&pen, 220, 200) == ROUND_ACCEPT);
    CHECK(round_key(&keys, ROUND_RIGHT) == ROUND_MOVE);
    CHECK(tap(&pen, 120, 100) == ROUND_MOVE);
    CHECK(round_key(&keys, ROUND_Y) == ROUND_PEEK);
    CHECK(tap(&pen, 120, 210) == ROUND_PEEK);
    CHECK(tap(&pen, 8, 200) == ROUND_NONE);
    CHECK(round_key(&keys, ROUND_A) == ROUND_LOCK);
    CHECK(tap(&pen, 120, 100) == ROUND_LOCK);
    CHECK(keys.cpu_pick == pen.cpu_pick && keys.pick == pen.pick);
    CHECK(keys.rng == pen.rng && keys.coins == pen.coins);
    for (int i = 0; i < 3; ++i)
        CHECK(round_visible(&pen, i) == round_visible(&keys, i));
    CHECK(round_tick(&pen, 249) == ROUND_NONE);
    CHECK(tap(&pen, 220, 210) == ROUND_NONE && pen.reveal_ms == 249);
    CHECK(round_tick(&pen, 1) == ROUND_NONE);
    CHECK(tap(&pen, 220, 210) == ROUND_SETTLE);
    CHECK(round_tick(&keys, 1199) == ROUND_NONE);
    CHECK(keys.player_heat == 0 && keys.cpu_heat == 0);
    CHECK(round_tick(&keys, 1) == ROUND_SETTLE);
    CHECK(round_tick(&keys, 1200) == ROUND_NONE);
    CHECK(keys.player_heat == pen.player_heat && keys.cpu_heat == pen.cpu_heat);
    CHECK(round_key(&keys, ROUND_A) == ROUND_NEXT);
    CHECK(tap(&pen, 220, 210) == ROUND_NEXT);
    CHECK(keys.number == 2 && pen.number == 2 && keys.coins == 2 && pen.coins == 2);
    CHECK(keys.rng == pen.rng && memcmp(keys.cups, pen.cups, sizeof pen.cups) == 0);
    CHECK(pen.peek == -1 && pen.pick == -1 && pen.cpu_pick == -1 && pen.reveal_ms == 0);
    hidden(&keys);
    hidden(&pen);
}

static void deals_and_outcomes(void)
{
    unsigned orientations[3][3] = {{0}};
    unsigned outcomes = 0, values = 0;
    for (uint32_t seed = 0; seed < 8192; ++seed) {
        Round r;
        round_init(&r, seed);
        CHECK(r.combo[0] < r.combo[1] && r.combo[1] < r.combo[2]);
        CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
        for (unsigned j = 0; j < seed % 3; ++j)
            CHECK(round_key(&r, ROUND_RIGHT) == ROUND_MOVE);
        CHECK(round_key(&r, ROUND_A) == ROUND_LOCK);
        CHECK(r.pick != r.cpu_pick && r.cpu_pick >= 0 && r.cpu_pick < 3);
        ++orientations[r.pick][r.cpu_pick];
        unsigned seen = 0;
        for (int i = 0; i < 3; ++i) {
            int v = round_visible(&r, i);
            CHECK(v >= -1 && v <= 5);
            values |= 1u << (v + 1);
            for (int j = 0; j < 3; ++j)
                if (v == r.combo[j])
                    seen |= 1u << j;
        }
        CHECK(seen == 7);
        r.player_heat = seed & 1 ? 9 : 0;
        r.cpu_heat = seed & 2 ? 9 : 0;
        int p = r.player_heat + r.cups[r.pick];
        int c = r.cpu_heat + r.cups[r.cpu_pick];
        int result = (p >= 10) + 2 * (c >= 10);
        outcomes |= 1u << result;
        CHECK(round_tick(&r, 250) == ROUND_NONE);
        CHECK(round_key(&r, ROUND_A) == ROUND_SETTLE);
        CHECK(round_tick(&r, UINT_MAX) == ROUND_NONE);
        CHECK(r.player_heat == (p < 0 ? 0 : p) && r.cpu_heat == (c < 0 ? 0 : c));
        CHECK(r.phase == (result ? ROUND_OVER : ROUND_RESULT));
        if (result) {
            CHECK(round_key(&r, ROUND_A) == ROUND_RESTART);
            CHECK(r.phase == ROUND_GROUP && r.number == 1 && r.coins == 3);
            CHECK(r.player_heat == 0 && r.cpu_heat == 0);
            hidden(&r);
        }
    }
    CHECK(outcomes == 15 && values == 127);
    for (int i = 0; i < 3; ++i) {
        unsigned a = orientations[i][(i + 1) % 3], b = orientations[i][(i + 2) % 3];
        CHECK(a * 10 > (a + b) * 4 && a * 10 < (a + b) * 6);
    }
}

static void upgraded_match(void)
{
    Round r;
    round_init(&r, 28);
    round_upgrades(&r, 3, 2);
    CHECK(r.coins == 6 && r.player_limit == 12);
    CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
    CHECK(round_key(&r, ROUND_A) == ROUND_LOCK);
    r.player_heat = 10 - r.cups[r.pick];
    CHECK(round_tick(&r, 1200) == ROUND_SETTLE && r.phase == ROUND_RESULT);
    CHECK(r.player_heat == 10);
    CHECK(round_key(&r, ROUND_A) == ROUND_NEXT);
    round_upgrades(&r, 0, 0);
    CHECK(r.coins == 6 && r.player_limit == 12);
    CHECK(round_key(&r, ROUND_A) == ROUND_ACCEPT);
    CHECK(round_key(&r, ROUND_A) == ROUND_LOCK);
    r.player_heat = 12 - r.cups[r.pick];
    r.cpu_heat = 0;
    CHECK(round_tick(&r, 1200) == ROUND_SETTLE && r.phase == ROUND_OVER);
    CHECK(r.player_heat == 12);
}

int main(void)
{
    group_and_peek();
    touch_boundaries();
    input_equivalence();
    deals_and_outcomes();
    upgraded_match();
    puts("round tests passed (8192 seeds, touch bounds, timing, outcomes)");
    return 0;
}
