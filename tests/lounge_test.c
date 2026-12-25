#include "lounge.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

int main(void)
{
    Walker w = {0};
    for (int id = 0; id < SPOT_COUNT; ++id) {
        lounge_warp(&w, (Spot)id);
        assert(lounge_target(&w) == (Spot)id);
        lounge_move(&w, 0, 0, 3.14159265f, 0, 0);
        assert(lounge_target(&w) == SPOT_NONE);
        lounge_move(&w, 0, 0, 3.14159265f, 0, 0);
        for (int t=0; t<100; ++t) lounge_move(&w, 1, 0, 0, 0, 50);
        assert(w.z >= (id == SPOT_TABLE ? 1.35f : -1.45f));
        assert(lounge_target(&w) == (Spot)id);
    }

    /* Both side rooms must be reachable on foot from the starting position. */
    for (int side=-1; side<=1; side+=2) {
        lounge_warp(&w, SPOT_TABLE);
        for (int t=0; t<27; ++t) lounge_move(&w, 0, (float)side, 0, 0, 50);
        for (int t=0; t<20; ++t) lounge_move(&w, 1, 0, 0, 0, 50);
        assert(lounge_target(&w) == (side < 0 ? SPOT_UPGRADE : SPOT_GIFT));
    }

    lounge_warp(&w, SPOT_TABLE);
    Walker start = w;
    lounge_move(&w, 1, 1, 0, 0, 10000);
    assert(hypotf(w.x-start.x, w.z-start.z) <= 0.2651f);
    for (int t=0; t<5000; ++t) {
        lounge_move(&w, 1, 1, 0.043f, t%2 ? 10 : -10, 50);
        assert(fabsf(w.x) <= 5.34f && w.z >= -5.14f && w.z <= 4.34f);
        assert(fabsf(w.yaw) < 3.142f && fabsf(w.pitch) < 0.9f);
        assert(hypotf(w.x, w.z+0.20f) >= 1.559f);
    }
    puts("Lounge movement, collision and all three stations passed");
    return 0;
}
