#include "lounge.h"
#include <math.h>
#ifdef PGSD_FULL
#include "original_search.h"
#endif

typedef struct { float x, z, range, start_z, pitch; } Station;
static const Station stations[SPOT_COUNT] = {
    [SPOT_TABLE]   = { 0.00f, -0.2f, 3.25f, 2.70f, -0.13f},
    [SPOT_UPGRADE] = {-3.65f, -2.2f, 2.85f, 0.10f, -0.10f},
    [SPOT_GIFT]    = { 3.65f, -2.2f, 2.85f, 0.10f, -0.10f}
};

void lounge_warp(Walker *w, Spot spot)
{
    if ((unsigned)spot >= SPOT_COUNT) return;
    const Station *s = &stations[spot];
    *w = (Walker){s->x, s->start_z, 0, s->pitch};
}

Spot lounge_target(const Walker *w)
{
    float best = 0.80f;
    Spot id = SPOT_NONE;
    for (int i = 0; i < SPOT_COUNT; ++i) {
        const Station *s = &stations[i];
        float dx = s->x - w->x, dz = s->z - w->z;
        float d = sqrtf(dx*dx + dz*dz);
        if (d > s->range || d < 0.001f) continue;
        float alignment = (dx*sinf(w->yaw) - dz*cosf(w->yaw)) / d;
        if (alignment > best) {
            best = alignment;
            id = (Spot)i;
        }
    }
    return id;
}

static bool blocked(float x, float z)
{
    /* A 26 cm clearance keeps the eye and near plane out of the furniture. */
    float u = fabsf(x);
    if (u > 5.34f || z < -5.14f || z > 4.34f) return true;
    if (u >= 2.25f && z < -4.54f) return true;             // shelves
    if (u >= 4.47f && z > 0.11f) return true;              // benches
    if (u > 1.76f && u < 2.56f && z < -3.02f) return true; // alcove dividers
    if (u > 4.27f && z > -1.90f && z < -0.60f) return true;
    if (fabsf(u-1.68f) < 0.6f && z > 3.36f) return true;
    if (u < 1.75f && z < -4.82f) return true;              // window sill
    if (fabsf(x+3.65f) < 1.44f && fabsf(z+2.20f) < 0.76f) return true;
    float a = x-3.65f, b = z+2.20f;
    return x*x + (z+0.20f)*(z+0.20f) < 1.56f*1.56f || a*a+b*b < 1.0f;
}

void lounge_move(Walker *w, float forward, float right, float yaw_delta,
                 float pitch_delta, unsigned ms)
{
    const float tau = 6.28318530718f;
    w->yaw = remainderf(w->yaw + yaw_delta, tau);
    w->pitch = fmaxf(-0.88f, fminf(0.72f, w->pitch + pitch_delta));
    if ((!forward && !right) || !ms) return;

    /* Clamp stalled frames, normalize diagonals, slide along blocked axes. */
    float distance = 0.00265f * (ms < 100 ? ms : 100);
    float factor = distance / fmaxf(1, sqrtf(forward*forward + right*right));
    float s = sinf(w->yaw), c = cosf(w->yaw);
    float x = w->x + (forward*s + right*c) * factor;
    float z = w->z + (right*s - forward*c) * factor;
    if (!blocked(x, w->z)) w->x = x;
    if (!blocked(w->x, z)) w->z = z;
}

#ifdef PGSD_FULL
/* Match the OP_EnterBar pose in original_scene_story_camera. */
static const float entry_x=5.395514f, entry_z=.1766026f, entry_yaw=-1.2217304764f;
static const float entry_s=-.939692621f, entry_c=.342020143f;

/* Both walk cameras use the same exported world-space capsule clearance.
 * One bit per 2.5 cm cell. Advance at most half a cell per step. */
typedef struct { int x,z,w,h; const unsigned char *bits; } WalkMap;
#include "lounge_walkmap.inc"

static bool free_cell(const WalkMap *map,float x,float z)
{
    int u=(int)floorf((x-map->x)*40+.5f),v=(int)floorf((z-map->z)*40+.5f);
    return u>=0 && u<map->w && v>=0 && v<map->h &&
           (map->bits[(v*map->w+u)>>3]&(1u<<(u&7)));
}

static void slide(const WalkMap *map,float *x,float *z,float vx,float vz,unsigned ms)
{
    while (ms) {
        unsigned dt=ms>4 ? 4 : ms;
        float nx=*x+vx*dt,nz=*z+vz*dt;
        if (free_cell(map,nx,nz)) { *x=nx; *z=nz; }
        else if (free_cell(map,nx,*z) && (fabsf(vx)>=fabsf(vz) || !free_cell(map,*x,nz))) *x=nx;
        else if (free_cell(map,*x,nz)) *z=nz;
        ms-=dt;
    }
}

float lounge_look_axis(int stick,bool negative,bool positive)
{
    if (negative || positive) return (float)(positive-negative);
    /* Rescale outside a small neutral zone so fine adjustments start at zero. */
    const int dead=20,full=150;
    if (stick>=full) return 1.f;
    if (stick<=-full) return -1.f;
    if (stick>dead) return (float)(stick-dead)/(full-dead);
    if (stick< -dead) return (float)(stick+dead)/(full-dead);
    return 0.f;
}

void lounge_search_move(Walker *w,bool lower,float forward,float right,float yaw,float pitch,unsigned ms)
{
    w->yaw=remainderf(w->yaw+yaw,6.28318530718f);
    w->pitch=fmaxf(lower ? -.8f : -1.28f,fminf(lower ? 2.f : 1.35f,w->pitch+pitch));
    if ((!forward && !right) || !ms) return;
    float x=w->x,z=w->z-2.70f;
    if (lower) {
        float dx=x;
        x=-14.108485f+dx*.5f-z*.8660254f;
        z=-6.3331976f+dx*.8660254f+z*.5f;
    }
    float angle=w->yaw+(lower ? 1.04719755f : 0);
    float s=sinf(angle),c=cosf(angle);
    float speed=.00265f/fmaxf(1,sqrtf(forward*forward+right*right));
    slide(lower ? &lose_map : &bar_map,&x,&z,(forward*s+right*c)*speed,
          (right*s-forward*c)*speed,ms>100 ? 100 : ms);
    if (lower) {
        float dx=x+14.108485f,dz=z+6.3331976f;
        x=dx*.5f+dz*.8660254f;z=-dx*.8660254f+dz*.5f;
    }
    w->x=x;w->z=z+2.70f;
}

void lounge_room_move(Walker *w,float forward,float right,float yaw,float pitch,unsigned ms)
{
    lounge_search_move(w,false,forward,right,yaw,pitch,ms);
}

/* Inside the seat footprint, facing the bar must still allow sitting
 * even when the stool centre is already behind the camera. */
static bool over_stool(float x,float z)
{
    return x*x+(z+.8f)*(z+.8f)<.43f*.43f;
}

bool lounge_search_stool(const Walker *w)
{
    if (over_stool(w->x,w->z-2.7f)) return cosf(w->yaw)>.25f;
    float dx=-w->x,dz=-.8f-(w->z-2.7f);
    float distance=hypotf(dx,dz);
    return distance<1.47f && dx*sinf(w->yaw)-dz*cosf(w->yaw)>.65f*distance;
}

static void entry_position(const Walker *w, float *x, float *z)
{
    float forward = 2.70f - w->z;
    *x = entry_x + w->x*entry_c + forward*entry_s;
    *z = entry_z + w->x*entry_s - forward*entry_c;
}

void lounge_entry_move(Walker *w, float forward, float right, float yaw_delta,
                       float pitch_delta, unsigned ms)
{
    w->yaw = remainderf(w->yaw + yaw_delta, 6.28318530718f);
    w->pitch = fmaxf(-.88f, fminf(.72f, w->pitch + pitch_delta));
    if ((!forward && !right) || !ms) return;

    float x, z;
    entry_position(w, &x, &z);
    float s = sinf(entry_yaw + w->yaw), c = cosf(entry_yaw + w->yaw);
    float speed = .00265f / fmaxf(1.f, sqrtf(forward*forward + right*right));
    float vx = (forward*s + right*c)*speed, vz = (right*s - forward*c)*speed;
    if (ms>3000) ms=3000;
    while (ms) {
        unsigned dt=ms>4 ? 4 : ms;
        /* Initial forward walk follows the aisle past the corner pillar.
         * Turning or strafing immediately hands back both world axes. */
        bool approach=forward>0 && right==0 && fabsf(w->yaw)<.001f;
        slide(&bar_map,&x,&z,vx,approach && x>3.31f && z<.055f ? 0 : vz,dt);
        ms-=dt;
    }
    x -= entry_x;
    z -= entry_z;
    w->x = x*entry_c + z*entry_s;
    w->z = 2.70f + z*entry_c - x*entry_s;
}

static bool story_hit(const SearchPoint *point, float x, float y, float z, float yaw, float pitch)
{
    static const SearchTrace trace = {1.f,.05f,{0,-.10f,0}};
    float from[3] = {x, y + trace.offset[1], z};
    float dir[3] = {sinf(yaw)*cosf(pitch), sinf(pitch), -cosf(yaw)*cosf(pitch)};
    float hit = original_search_hit(point, from, dir, &trace);
    /* Starting inside the swept box returns zero even when facing away. */
    if (hit == 0)
        return (point->center[0]-x)*dir[0] + (point->center[2]-z)*dir[2] > 0;
    return hit > 0;
}

bool lounge_entry_stool(const Walker *w)
{
    /* LV_Sandbox_MainGame_InteractObject: Stool #90, root #165 (yaw 90),
     * InteractBox #58. UE local half extents 71/32/32 cm become XZY. */
    static const SearchPoint stool = {
        .center={.07f,1.53f,-1.89f}, .extent={.32f,.32f,.71f},
        .axes={{1,0,0},{0,1,0},{0,0,1}}
    };
    float x, z;
    entry_position(w, &x, &z);
    if (over_stool(x,z)) return fabsf(w->pitch+.13f)<.7f && cosf(entry_yaw+w->yaw)>.25f;
    return story_hit(&stool, x, 1.59001085f, z, entry_yaw + w->yaw, w->pitch + .13f);
}

static bool lose_hit(const Walker *w,const SearchPoint *point)
{
    float forward=2.70f-w->z;
    float x=-14.108485f+w->x*.5f+forward*.8660254f;
    float z=-6.3331976f+w->x*.8660254f-forward*.5f;
    float pitch=fmaxf(-1.55334303f,w->pitch+.13f-.872664626f);
    return story_hit(point,x,-4.10f,z,w->yaw+1.04719755f,pitch);
}

bool lounge_fam_door(const Walker *w)
{
    /* BackRoomDoor #97, Box #65 and root #179. Search camera has a
     * 184 cm boom and a -10 degree pitch relative to the warp pose. */
    static const SearchPoint door={
        .center={-2.228f,1.17f,-2.987f},.extent={.32f,.896f,.384f},
        .axes={{.8660254f,0,.5f},{0,1,0},{-.5f,0,.8660254f}}
    };
    return story_hit(&door,w->x,1.8400109f,w->z-2.70f,w->yaw,w->pitch+.13f-.17453293f);
}

bool lounge_lose_mirror(const Walker *w)
{
    /* ToiletMirror #95, rotated root plus the -8 cm local Box offset. */
    static const SearchPoint mirror={
        .center={-14.99824f,-4.25f,-6.225263f},.extent={.24f,.32f,.32f},
        .axes={{.8660254f,0,.5f},{0,1,0},{-.5f,0,.8660254f}}
    };
    return lose_hit(w,&mirror);
}

bool lounge_lose_door(const Walker *w)
{
    /* LV_Sandbox_MainGame_InteractObject: DoorToBar #96, root #177,
     * Box #64. The return door is absent from the eight soul overlays. */
    static const SearchPoint door = {
        .center={-13.603146f,-4.35f,-5.0484344f}, .extent={.32f,.736f,.384f},
        .axes={{-.8660254f,0,-.5f},{0,1,0},{.5f,0,-.8660254f}}
    };
    /* Lose uses a 60 degree heading and -50 degree initial pitch. */
    return lose_hit(w,&door);
}
#endif
