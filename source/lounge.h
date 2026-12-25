#ifndef PGSD_LOUNGE_H
#define PGSD_LOUNGE_H

#include <stdbool.h>

typedef enum {
    SPOT_NONE = -1, SPOT_TABLE, SPOT_UPGRADE, SPOT_GIFT, SPOT_COUNT
} Spot;

/* Distances are in metres. Zero yaw faces -Z, positive yaw turns right. */
typedef struct { float x, z, yaw, pitch; } Walker;

void lounge_warp(Walker *w, Spot spot);
void lounge_move(Walker *w, float forward, float right, float yaw_delta,
                 float pitch_delta, unsigned ms);
Spot lounge_target(const Walker *w);

#ifdef PGSD_FULL
/* A pressed D-pad axis overrides the C-stick on that axis only. */
float lounge_look_axis(int stick,bool negative,bool positive);
void lounge_search_move(Walker *w,bool lower,float forward,float right,float yaw,float pitch,unsigned ms);
bool lounge_search_stool(const Walker *w);
void lounge_room_move(Walker *w,float forward,float right,float yaw,float pitch,unsigned ms);
/* OP_EnterBar uses the table warp as its local origin. */
void lounge_entry_move(Walker *w, float forward, float right, float yaw_delta,
                       float pitch_delta, unsigned ms);
bool lounge_entry_stool(const Walker *w);
bool lounge_lose_door(const Walker *w);
bool lounge_lose_mirror(const Walker *w);
bool lounge_fam_door(const Walker *w);
#endif

#endif
