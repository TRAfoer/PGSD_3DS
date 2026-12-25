#pragma once
#include <math.h>
#include <stdbool.h>

typedef struct {
    float x,y;
} ViewMotion;

/* Temporary LCD offsets only. Do not integrate a gyro into the walker's aim. */
static inline float view_axis(float pos,float dps,float limit,unsigned ms)
{
    float strength=fminf(1.f,fmaxf(0.f,(fabsf(dps)-3.f)/65.f));
    float target=copysignf(limit*strength,dps);
    float dt=ms>66 ? 66 : ms;
    float next=pos+(target-pos)*dt/((strength>0 ? 62.f : 125.f)+dt);
    return !strength && fabsf(next)<.125f ? 0.f : next;
}

static inline void view_motion_step(ViewMotion *m,float yaw,float pitch,bool battle,unsigned ms)
{
    m->x=view_axis(m->x,yaw,battle ? 3.f : 5.f,ms);
    m->y=view_axis(m->y,pitch,battle ? 2.f : 3.f,ms);
}
