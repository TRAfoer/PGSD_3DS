#include "lounge.h"
#include "view_motion.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

/* Evaluate the rendered OP_EnterBar camera independently of the collision code. */
static void check_clear(const Walker *w)
{
    const float yaw = -70.f * 3.14159265f / 180.f;
    float x = 5.395514f + w->x*cosf(yaw) + (2.70f-w->z)*sinf(yaw);
    float z = .1766026f + w->x*sinf(yaw) - (2.70f-w->z)*cosf(yaw);
    assert(z > -.90f);                   /* actual edge of the counter */
    assert(x < 3.47f || z > -.20f);       /* pillar */
}

static void walk(Walker *w, float forward, float right, unsigned ms, unsigned tick)
{
    while (ms) {
        unsigned dt = ms < tick ? ms : tick;
        Walker prev = *w;
        lounge_entry_move(w, forward, right, 0, 0, dt);
        assert(hypotf(w->x-prev.x, w->z-prev.z) <= .00265f*dt + .0001f);
        check_clear(w);
        ms -= dt;
    }
}

static void check_door(unsigned tick)
{
    Walker w;
    lounge_warp(&w, SPOT_TABLE);
    assert(!lounge_lose_door(&w));
    /* From Lose, turn right and raise the view from its -50 degree start. */
    for (unsigned ms=0; ms<830;) {
        unsigned dt = tick < 830-ms ? tick : 830-ms;
        unsigned up = ms >= 500 ? 0 : dt < 500-ms ? dt : 500-ms;
        lounge_move(&w, 0, 0, .002f*dt, .0015f*up, dt);
        ms += dt;
    }
    assert(lounge_lose_door(&w));
    Walker facing = w;
    lounge_move(&w, 0, 0, 3.14159265f, 0, 0);
    assert(!lounge_lose_door(&w));
    w = facing;
    for (int i=0; i<4; ++i) lounge_move(&w, -1, 0, 0, 0, 50);
    assert(!lounge_lose_door(&w));
    for (int i=0; i<4; ++i) lounge_move(&w, 1, 0, 0, 0, 50);
    assert(lounge_lose_door(&w));
    /* Looking away must cancel even when inside the expanded trigger. */
    for (int i=0; i<8; ++i) lounge_move(&w, 1, 0, 0, 0, 50);
    assert(lounge_lose_door(&w));
    lounge_move(&w, 0, 0, 3.14159265f, 0, 0);
    assert(!lounge_lose_door(&w));
}

int main(void)
{
    for (int battle=0;battle<2;++battle) {
        ViewMotion m={0};
        view_motion_step(&m,-2,3,battle,50);
        assert(!m.x && !m.y);
        for (int i=0;i<80;i++) view_motion_step(&m,300,-300,battle,33);
        float x=battle ? 3 : 5,y=battle ? 2 : 3;
        assert(m.x<=x && m.x>x-.01f && m.y>=-y && m.y<.01f-y);
        for (int i=0;i<40;i++) view_motion_step(&m,0,0,battle,16);
        assert(!m.x && !m.y);
    }
    for (int v=-20; v<=20; ++v) assert(lounge_look_axis(v,false,false)==0);
    for (int v=21; v<=150; ++v) {
        float turn=lounge_look_axis(v,false,false);
        assert(turn>lounge_look_axis(v-1,false,false) && turn<=1);
        assert(lounge_look_axis(-v,false,false)==-turn);
    }
    assert(lounge_look_axis(85,false,false)==.5f);
    assert(lounge_look_axis(180,false,false)==1);
    assert(lounge_look_axis(-180,false,false)==-1);
    assert(lounge_look_axis(100,true,false)==-1);
    assert(lounge_look_axis(150,false,true)==1);
    assert(lounge_look_axis(-90,true,true)==0);
    const unsigned ticks[] = {16, 33, 50, 100, 2200};
    for (unsigned i=0; i<sizeof ticks/sizeof ticks[0]; ++i) {
        check_door(ticks[i]);
        Walker search;
        lounge_warp(&search,SPOT_TABLE);
        for (unsigned t=0;t<1100;t+=ticks[i]<100?ticks[i]:100)
            lounge_search_move(&search,false,1,0,0,0,ticks[i]);
        assert(search.z-2.70f<-.80f && search.z-2.70f>-.90f);
        assert(lounge_search_stool(&search));
        lounge_search_move(&search,false,0,0,3.14159265f,0,0);
        assert(!lounge_search_stool(&search));
        for (int j=0;j<10;j++) lounge_search_move(&search,false,0,1,0,0,50);
        assert(search.x < -1.3f && search.z-2.70f>-.90f);
        Walker w;
        lounge_warp(&w, SPOT_TABLE);
        assert(!lounge_entry_stool(&w));
        walk(&w, 1, 0, 2200, ticks[i]);
        lounge_entry_move(&w, 0, 0, 0, 0, 16);
        assert(lounge_entry_stool(&w));
        Walker near = w;
        walk(&w, 1, 0, 400, ticks[i]);
        assert(hypotf(w.x-near.x, w.z-near.z) > .95f);
        assert(!lounge_entry_stool(&w));
        w = near;
        lounge_entry_move(&w, 0, 0, 3.14159265f, 0, 0);
        assert(!lounge_entry_stool(&w));
        lounge_entry_move(&w, 0, 0, 3.14159265f, 0, 0);
        assert(lounge_entry_stool(&w));
        lounge_entry_move(&w, 0, 0, 0, 2, 0);
        assert(!lounge_entry_stool(&w));
        w = near;
        walk(&w, -1, 0, 800, ticks[i]);
        assert(!lounge_entry_stool(&w));
        Walker back = w;
        walk(&w, 0, -1, 100, ticks[i]);
        assert(hypotf(w.x-back.x, w.z-back.z) > .25f);

        /* Return towards the pillar along the counter. A round trip
         * through local space must never snap us to its far side. */
        w = near;
        lounge_entry_move(&w, 0, 0, 2.7925268f, 0, 0);
        walk(&w, 1, 0, 1800, ticks[i]);
        walk(&w, 0, -1, 500, ticks[i]);
    }
    puts("Entry movement, collision, stool and return-door traces passed");
    return 0;
}
