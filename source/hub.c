#include "hub.h"
#include "audio.h"
#include <3ds.h>
#include <stdlib.h>
#include <sys/stat.h>

#define SAVE_DIR "sdmc:/3ds/PGSD_3DS"

static void profile_log(const Hub *h)
{
    const Progress *p = &h->profile;
    debug_log("PGSD profile stars=%u upgrades=%u,%u,%u gift=%d games=%u wins=%u saved=%d\n",
              p->stars,p->level[UP_COINS],p->level[UP_COOL],p->level[UP_BONUS],
              p->gift_taken,p->games,p->wins,h->save == SAVED);
}

static void save(Hub *h)
{
    mkdir("sdmc:/3ds",0777);
    mkdir(SAVE_DIR,0777);
    h->save = progress_save(&h->profile,SAVE_DIR) ? SAVED : SAVE_FAILED;
    profile_log(h);
}

void hub_retry(Hub *h)
{
    if (h->save == SAVE_FAILED) save(h);
}

void hub_init(Hub *h)
{
    *h = (Hub){.touch=-1,.last=SPOT_TABLE};
    h->save = progress_load(&h->profile,SAVE_DIR) ? SAVED : FIRST_VISIT;
    profile_log(h);
    lounge_warp(&h->player,SPOT_TABLE);
    lounge_warp(&h->workbench,SPOT_UPGRADE);
}

static void notify(Hub *h, Notice note)
{
    h->note = note;
    h->note_ms = 2200;
}

void hub_return(Hub *h, bool finished)
{
    h->mode = HALL;
    h->touch = -1;
    h->suspended = !finished;
    h->note = NOTE_NONE;
    lounge_warp(&h->player,SPOT_TABLE);
    h->last = SPOT_TABLE;
    if (finished) notify(h,NOTE_RESULT);
    audio_play(SFX_CANCEL);
}

void hub_reward(Hub *h, Outcome outcome)
{
    h->reward = progress_reward(&h->profile,outcome);
    save(h);
}

static void workshop(Hub *h)
{
    h->mode = WORKSHOP;
    h->choice = UP_COINS;
    h->note = NOTE_NONE;
    audio_play(SFX_CONFIRM);
}

static void warp(Hub *h, Spot spot)
{
    h->last = spot;
    lounge_warp(&h->player,spot);
    h->note = NOTE_NONE;
    audio_play(SFX_MOVE);
}

static void interact(Hub *h)
{
    switch (lounge_target(&h->player)) {
    case SPOT_TABLE:
        h->mode = MATCH;
        h->note = NOTE_NONE;
        audio_play(SFX_DEAL);
        break;
    case SPOT_UPGRADE: workshop(h); break;
    case SPOT_GIFT:
        if (h->profile.gift_taken) {
            profile_log(h);
            notify(h,NOTE_EMPTY);
            audio_play(SFX_DENY);
        } else {
            h->reward = progress_gift(&h->profile);
            save(h);
            notify(h,NOTE_GIFT);
            audio_play(SFX_WIN);
        }
        break;
    default:
        notify(h,NOTE_FAR);
        audio_play(SFX_DENY);
        break;
    }
}

static void buy(Hub *h)
{
    if (progress_buy(&h->profile,h->choice)) {
        save(h);
        notify(h,NOTE_PAID);
        audio_play(SFX_WIN);
    } else {
        profile_log(h);
        notify(h,progress_cost(&h->profile,h->choice) ? NOTE_POOR : NOTE_MAX);
        audio_play(SFX_DENY);
    }
}

int hub_button(int x, int y)
{
    if (y < 200 || y >= 240 || x < 8 || x > 311 || (x-8)%104 >= 96) return -1;
    return (x-8)/104;
}

void hub_marker(Spot spot, int *x, int *y)
{
    static const int px[] = {80,36,124}, py[] = {104,78,78};
    *x = px[spot];
    *y = py[spot];
}

enum { CHOICE = 3, DRAG = 6 };

static int hit(const Hub *h, int x, int y)
{
    if (y >= 200) return hub_button(x,y);
    if (h->mode == WORKSHOP) {
        if (x < 8 || x > 311 || y < 37 || y >= 175 || (y-37)%46 >= 42) return -1;
        return CHOICE + (y-37)/46;
    }
    for (int i=0; i<SPOT_COUNT; ++i) {
        int px,py;
        hub_marker((Spot)i,&px,&py);
        if (abs(x-px) <= 21 && abs(y-py) <= 17) return CHOICE + i;
    }
    return y>=35 && y<170 ? DRAG : -1;
}

static void choose(Hub *h, int index)
{
    h->choice = (Upgrade)((index + UP_COUNT) % UP_COUNT);
    h->note = NOTE_NONE;
    audio_play(SFX_MOVE);
}

void hub_update(Hub *h, unsigned dt, unsigned keys, bool pen, int x, int y)
{
    unsigned held=hidKeysHeld();
    /* Consume L on match exit and R held across title confirmation until the next press. */
    if (!(held&KEY_L) || (keys&KEY_L)) h->wait_for_l_release=false;
    if (h->wait_for_l_release) held&=~KEY_L;
    if (!(held&KEY_R) || (keys&KEY_R)) h->wait_for_r_release=false;
    if (h->wait_for_r_release) held&=~KEY_R;
    if (dt >= h->note_ms) h->note = NOTE_NONE;
    else h->note_ms -= dt;
    int tap = -1;
    float yaw = 0, pitch = 0;
    if (keys & (KEY_A|KEY_B|KEY_Y|KEY_X|KEY_DUP|KEY_DDOWN|KEY_DLEFT|KEY_DRIGHT)) {
        h->touch = -1;
    } else if (pen) {
        int target = hit(h,x,y);
        if (keys & KEY_TOUCH) h->touch = target;
        else if (h->touch == DRAG) {
            yaw = (x-h->x)*0.012f;
            pitch = (h->y-y)*0.009f;
        } else if (h->touch != target) h->touch = -1;
        h->x=x;
        h->y=y;
    } else {
        tap = h->touch;
        h->touch = -1;
    }

    if (h->mode == WORKSHOP) {
        if ((keys & KEY_B) || tap==0) {
            h->mode=HALL;
            h->note=NOTE_NONE;
            audio_play(SFX_CANCEL);
        } else if (keys & KEY_UP) choose(h,(int)h->choice-1);
        else if ((keys & (KEY_DOWN|KEY_Y)) || tap==1) choose(h,h->choice+1);
        else if (tap>=CHOICE && tap<DRAG) choose(h,tap-CHOICE);
        else if ((keys & KEY_A) || tap==2) buy(h);
        return;
    }
    if ((keys & KEY_Y) || tap==0) warp(h,(Spot)((h->last+1)%SPOT_COUNT));
    else if (tap>=CHOICE && tap<DRAG) warp(h,(Spot)(tap-CHOICE));
    else if ((keys & KEY_X) || tap==1) workshop(h);
    else if ((keys & KEY_A) || tap==2) interact(h);
    else {
        circlePosition pad;
        hidCircleRead(&pad);
        float forward = abs(pad.dy)>20 ? pad.dy/150.0f : 0;
        float right = abs(pad.dx)>20 ? pad.dx/150.0f : 0;
        forward += !!(held & KEY_DUP) - !!(held & KEY_DDOWN);
        yaw += (!!(held & KEY_DRIGHT) - !!(held & KEY_DLEFT)) * 0.002f * (dt>100 ? 100 : dt);
        pitch += (!!(held & KEY_R) - !!(held & KEY_L)) * 0.0015f * (dt>100 ? 100 : dt);
        lounge_move(&h->player,forward,right,yaw,pitch,dt);
    }
}
