#pragma once
#include "round.h"
#include <math.h>

/* GA_MainGameState_Cheer arms DA_NegaPulse with Drink Alcohol Sum Player,
 * independently of WouldBustOnDrink. Skip.Player supplies zero. */
enum { PULSE_START=711, PULSE_IN=435, PULSE_HOLD=70, PULSE_OUT=835, SHIFT_IN=260 };
static inline float drink_strength(const Round *r)
{
    int sum=0;
    for (int i=0;i<3;i++) if (r->player_mask&(1u<<i)) sum+=r->cups[i];
    if (sum<5) return 0;
    return r->player_heat+(r->adjusted ? r->player_delta : sum)>=r->player_limit ? 1.f : .3f;
}

static inline float drink_envelope(unsigned age,unsigned rise)
{
    if (age<PULSE_START || age>=PULSE_START+PULSE_IN+PULSE_HOLD+PULSE_OUT) return 0;
    unsigned t=age-PULSE_START;
    if (t<rise) return 1-cosf(1.57079633f*t/rise);
    if (t<PULSE_IN+PULSE_HOLD) return 1;
    return cosf(1.57079633f*(t-PULSE_IN-PULSE_HOLD)/PULSE_OUT);
}

/* GA_MainGame_UpdateDrunkEffect uses strict comparisons with 0.2 and 0.6. */
static inline unsigned drink_level(int heat,int limit)
{
    return limit<=0 ? 0 : heat*5>limit*3 ? 2 : heat*5>limit ? 1 : 0;
}
