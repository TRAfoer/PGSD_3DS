#include "round.h"

static const int recipes[][3] = {
    {-1,  1,  5}, {-1,  2,  4}, { 0,  1,  3}, { 0,  2,  5},
    { 0,  3,  4}, { 1,  2,  3}, { 1,  3,  5}, { 2,  4,  5}
};

enum { RECIPE_COUNT = sizeof recipes / sizeof recipes[0] };

/* Full-period 32-bit counter with a bijective mixer, including seed zero. */
static uint32_t draw(Round *r)
{
    r->rng += UINT32_C(0x9e3779b9);
    uint32_t n = r->rng;
    n = (n ^ (n >> 16)) * UINT32_C(0x7feb352d);
    n = (n ^ (n >> 15)) * UINT32_C(0x846ca68b);
    return n ^ (n >> 16);
}

/* Reject the incomplete residue cycle before taking the remainder. */
static int below(Round *r, uint32_t limit)
{
    uint32_t threshold = (uint32_t)(0u - limit) % limit;
    uint32_t n;
    do {
        n = draw(r);
    } while (n < threshold);
    return (int)(n % limit);
}

static void change_phase(Round *r, RoundPhase phase)
{
    r->phase = phase;
    r->touch_focus = -1;
    /* Keep touch_down until release so a held stylus cannot start a new tap. */
    r->touch_target = -1;
}

static void deal(Round *r, int group)
{
    r->group = group;
    r->focus = 0;
    for (int i = 0; i < 3; ++i)
        r->combo[i] = r->cups[i] = recipes[group][i];
    for (int i = 2; i > 0; --i) {
        int j = below(r, (uint32_t)(i + 1));
        int temp = r->cups[i];
        r->cups[i] = r->cups[j];
        r->cups[j] = temp;
    }
}

static void begin_round(Round *r, bool fresh)
{
    if (fresh) {
        r->player_heat = r->cpu_heat = 0;
        r->coins = 3;
        r->player_limit = r->cpu_limit = ROUND_LIMIT;
        r->number = 0;
    }
    ++r->number;
    r->reveal_ms = 0;
    r->known=r->player_mask=r->cpu_mask=0;
    r->committed=r->adjusted=false;
    r->player_delta=r->cpu_delta=0;
    r->pick = r->cpu_pick = r->peek = -1;
    change_phase(r, ROUND_GROUP);
    deal(r, below(r, RECIPE_COUNT));
}

void round_init(Round *r, uint32_t seed)
{
    *r = (Round){ .rng = seed };
    begin_round(r, true);
}

void round_upgrades(Round *r, unsigned coins, unsigned cooling)
{
    // Snapshot starting perks once when the application starts a new match.
    if (r->phase != ROUND_GROUP || r->number != 1 || coins > 3 || cooling > 3) return;
    r->coins = 3 + (int)coins;
    r->player_limit = ROUND_LIMIT + (int)cooling;
}

int round_visible(const Round *r, int cup)
{
    if (cup < 0 || cup >= 3 || r->phase == ROUND_GROUP)
        return ROUND_HIDDEN;
    if (r->phase == ROUND_PICK && r->peek != cup && !(r->known&(1u<<cup)))
        return ROUND_HIDDEN;
    return r->cups[cup];
}

static int add_heat(int heat, int amount)
{
    int total = heat + amount;
    return total < 0 ? 0 : total;
}

/* Both paths leave ROUND_REVEAL immediately, so the changes apply once. */
static RoundAction settle(Round *r)
{
    r->reveal_ms = ROUND_REVEAL_MS;
    r->player_heat = add_heat(r->player_heat, r->adjusted ? r->player_delta : r->cups[r->pick]);
    r->cpu_heat = add_heat(r->cpu_heat, r->adjusted ? r->cpu_delta : r->cups[r->cpu_pick]);
    bool over = r->player_heat >= r->player_limit || r->cpu_heat >= r->cpu_limit;
    change_phase(r, over ? ROUND_OVER : ROUND_RESULT);
    return ROUND_SETTLE;
}

RoundAction round_tick(Round *r, unsigned elapsed_ms)
{
    if (r->phase != ROUND_REVEAL)
        return ROUND_NONE;
    if (elapsed_ms >= (unsigned)(ROUND_REVEAL_MS - r->reveal_ms))
        return settle(r);
    r->reveal_ms += (int)elapsed_ms;
    return ROUND_NONE;
}

static int first_cup(unsigned mask)
{
    return (mask&1) ? 0 : (mask&2) ? 1 : 2;
}

RoundAction round_lock(Round *r,unsigned player_mask,unsigned broken_mask)
{
    unsigned occupied=player_mask|broken_mask;
    if (r->phase!=ROUND_PICK || !occupied || occupied>=7 || (player_mask && broken_mask))
        return ROUND_NONE;
    /* A smashed glass occupies the pickup slot, but contributes no drink. */
    r->pick=first_cup(occupied);
    r->player_mask=player_mask;
    unsigned left=7^occupied;
    r->cpu_pick=(left&(left-1)) ? (r->pick+1+below(r,2))%3 : first_cup(left);
    r->cpu_mask=1u<<r->cpu_pick;
    change_phase(r,ROUND_REVEAL);
    return ROUND_LOCK;
}

RoundAction round_key(Round *r, RoundKey key)
{
    /* A button press takes priority over any pending stylus release. */
    r->touch_target = -1;
    switch (r->phase) {
    case ROUND_GROUP:
        if (key == ROUND_X && r->coins > 0) {
            int group = below(r, RECIPE_COUNT - 1);
            if (group >= r->group)
                ++group;
            --r->coins;
            deal(r, group);
            return ROUND_REROLL;
        }
        if (key == ROUND_A) {
            change_phase(r, ROUND_PICK);
            return ROUND_ACCEPT;
        }
        break;
    case ROUND_PICK:
        if (key == ROUND_LEFT || key == ROUND_RIGHT) {
            r->focus = (r->focus + (key == ROUND_LEFT ? 2 : 1)) % 3;
            r->touch_focus = -1;
            return ROUND_MOVE;
        }
        if (key == ROUND_Y && r->peek < 0) {
            r->peek = r->focus;
            return ROUND_PEEK;
        }
        if (key == ROUND_B && r->peek < 0 && !r->committed) {
            change_phase(r, ROUND_GROUP);
            return ROUND_CANCEL;
        }
        if (key == ROUND_A) {
            return round_lock(r,1u<<r->focus,0);
        }
        break;
    case ROUND_REVEAL:
        if (key == ROUND_A && r->reveal_ms >= ROUND_SKIP_MS)
            return settle(r);
        break;
    case ROUND_RESULT:
    case ROUND_OVER:
        if (key == ROUND_A) {
            bool fresh = r->phase == ROUND_OVER;
            begin_round(r, fresh);
            return fresh ? ROUND_RESTART : ROUND_NEXT;
        }
        break;
    }
    return ROUND_NONE;
}

/* Targets 0..2 are cups, 3..5 are the B, X/Y and A buttons. */
static int hit(const Round *r, int x, int y)
{
    if (x < 8 || x > 311 || (x - 8) % 104 >= 96)
        return -1;
    int col = (x - 8) / 104;
    if (y >= 200 && y <= 239)
        return 3 + col;
    if (r->phase == ROUND_PICK && y >= 44 && y <= 139)
        return col;
    return -1;
}

RoundAction round_touch(Round *r, bool down, int x, int y)
{
    if (down) {
        int target = hit(r, x, y);
        if (!r->touch_down)
            r->touch_target = target;
        else if (target != r->touch_target)
            r->touch_target = -1;
        r->touch_down = true;
        return ROUND_NONE;
    }
    if (!r->touch_down)
        return ROUND_NONE;
    int target = r->touch_target;
    r->touch_down = false;
    r->touch_target = -1;
    if (target < 0)
        return ROUND_NONE;
    if (target < 3) {
        if (r->touch_focus == target)
            return round_key(r, ROUND_A);
        r->touch_focus = r->focus = target;
        return ROUND_MOVE;
    }
    if (target == 3)
        return round_key(r, ROUND_B);
    if (target == 4)
        return round_key(r, r->phase == ROUND_GROUP ? ROUND_X : ROUND_Y);
    return round_key(r, ROUND_A);
}
