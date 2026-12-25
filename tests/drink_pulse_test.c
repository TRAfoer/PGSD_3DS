#include "drink_pulse.h"
#include <assert.h>
#include <stdio.h>

int main(void)
{
    Round r={.player_limit=20,.player_heat=4,.player_mask=1,.cups={4,1,9}};
    assert(!drink_strength(&r));
    r.player_mask=3;
    assert(drink_strength(&r)==.3f);
    r.player_heat=15;
    assert(drink_strength(&r)==1);
    r.adjusted=true;r.player_delta=2;
    assert(drink_strength(&r)==.3f);
    r.player_mask=0;
    assert(!drink_strength(&r));
    assert(!drink_envelope(710,PULSE_IN));
    assert(drink_envelope(971,SHIFT_IN)==1 && drink_envelope(971,PULSE_IN)<1);
    assert(drink_envelope(1146,PULSE_IN)==1 && drink_envelope(1216,PULSE_IN)==1);
    assert(!drink_envelope(2051,PULSE_IN));
    assert(drink_level(4,20)==0 && drink_level(5,20)==1);
    assert(drink_level(12,20)==1 && drink_level(13,20)==2);
    puts("PASS: NegaPulse thresholds, duration, multi-glass, modifiers, skip, alcohol levels");
}
