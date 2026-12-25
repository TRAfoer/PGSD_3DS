#include "original_cups.h"
#include "original_sprites.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    char magic[8],component[3][24],clip[4][24];
    uint32_t duration[3]; /* Start, Selected, Pick, from frame units / source FPS. */
    float colour[4][4]; /* PGCUP001 class defaults, before the BeginPlay script. */
} CupConfig;
_Static_assert(sizeof(CupConfig)==252,"Cup asset ABI");

static CupConfig config;
static bool loaded,attempted,active;
static int number,phase,last_clip[3];
static unsigned started,picked_at[3];
static bool picked[3];
static float displacement[3][3];

void original_cups_displacement(unsigned slot,float out[3])
{
    if (slot<3) memcpy(out,displacement[slot],sizeof(displacement[0]));
    else memset(out,0,sizeof(displacement[0]));
}

#ifdef PGSD_FULL
typedef struct { unsigned tick; float value,arrive,leave; } ShuffleKey;
#include "glass_shuffle.h"
#include "story_flow.h"
#include <math.h>
static enum { SHUFFLE_IDLE,SHUFFLE_QUEUED,SHUFFLE_PLAYING } shuffle;
static unsigned shuffle_start;

/* MovieScene cubic tangents are changes per sequence tick. */
static float sample(unsigned track,unsigned tick)
{
    const ShuffleKey *a=shuffle_keys+shuffle_tracks[track].first;
    const ShuffleKey *last=a+shuffle_tracks[track].count-1;
    if (tick<=a->tick) return a->value;
    if (tick>=last->tick) return last->value;
    while (tick>a[1].tick) ++a;
    const ShuffleKey *b=a+1;
    float span=b->tick-a->tick,t=(tick-a->tick)/span,u=1.f-t;
    return a->value+(b->value-a->value)*t*t*(3.f-2.f*t)
        +span*t*u*(u*a->leave-t*b->arrive);
}

static void reset_shuffle(void)
{
    if (shuffle!=SHUFFLE_IDLE) memset(displacement,0,sizeof(displacement));
    if (loaded && shuffle!=SHUFFLE_IDLE)
        for (unsigned i=0;i<3;++i) original_sprites_set_offset(config.component[i],0,0,0);
    shuffle=SHUFFLE_IDLE;
}
#endif

void original_cups_shuffle(unsigned now_ms)
{
#ifdef PGSD_FULL
    shuffle_start=now_ms;
    shuffle=SHUFFLE_QUEUED;
#else
    (void)now_ms;
#endif
}

static bool load(void)
{
    if (attempted) return loaded;
    attempted=true;
    FILE *file=fopen("romfs:/sprites/cups.bin","rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) file=fopen("sdmc:/3ds/PGSD_3DS/assets/sprites/cups.bin","rb");
#endif
    if (!file) return false;
    loaded=fread(&config,sizeof(config),1,file)==1 && fgetc(file)==EOF && !memcmp(config.magic,"PGCUP001",8);
    fclose(file);
    for (unsigned i=0;loaded && i<3;++i) loaded=config.component[i][23]==0 && config.duration[i]<=60000;
    for (unsigned i=0;loaded && i<4;++i) loaded=config.clip[i][23]==0;
    return loaded;
}

void original_cups_close(void)
{
#ifdef PGSD_FULL
    reset_shuffle();
#endif
    if (loaded) for (unsigned i=0;i<3;++i) original_sprites_set_visible(config.component[i],false);
    loaded=attempted=active=false;
}

void original_cups_update(const Round *r,unsigned time_ms)
{
    bool first=!loaded;
    if (!original_sprites_available() || !load()) return;
    bool new_round=r && active && (number!=r->number || (phase!=ROUND_GROUP && r->phase==ROUND_GROUP));
#ifdef PGSD_FULL
    unsigned elapsed=time_ms-shuffle_start;
    /* A queued sequence may precede the first visible frame. Hiding an
     * already moving set of glasses, however, cancels its offsets. */
    if (elapsed>=(SHUFFLE_TICKS+SHUFFLE_PER_MS-1)/SHUFFLE_PER_MS ||
        (shuffle==SHUFFLE_PLAYING && (!r || new_round)) || (r && r->phase>=ROUND_REVEAL))
        reset_shuffle();
#endif
    if (!r) {
        /* Spawned sprite templates are initially visible, even before a deal. */
        if (first || active)
            for (unsigned i=0;i<3;++i) original_sprites_set_visible(config.component[i],false);
        active=false;
        return;
    }
#ifdef PGSD_FULL
    if (shuffle==SHUFFLE_QUEUED) {
        shuffle=SHUFFLE_PLAYING;
        active=false; /* Restart the 1167 ms Start flipbook with the sequence. */
    }
    const bool moving=shuffle==SHUFFLE_PLAYING;
    const unsigned tick=elapsed*SHUFFLE_PER_MS;
    /* BP_Glass 4380..4489 lerps opaque black to Default Color. */
    const float brightness=moving ? sample(9,tick) : 1.f;
#else
    const bool moving=false;
    const float brightness=1.f;
#endif
    if (!active || new_round) {
        number=r->number;
        started=time_ms;
#ifdef PGSD_FULL
        if (moving) started=shuffle_start;
#endif
        for (unsigned i=0;i<3;++i) { last_clip[i]=-1; picked[i]=false; }
    }
    active=true;
    for (unsigned i=0;i<3;++i) {
        bool held=r->phase==ROUND_PICK && (r->player_mask&(1u<<i));
        bool selected=held || ((r->phase>=ROUND_REVEAL) &&
            ((r->player_mask&(1u<<i)) || (r->cpu_pick>=0 && (r->cpu_mask&(1u<<i))) ||
             (int)i==r->pick || (int)i==r->cpu_pick));
        if (selected && !picked[i]) { picked[i]=true; picked_at[i]=time_ms; }
        /* Select calls Flipbook Pick nonlooping; FinishedPickAnimation changes
         * to Flipbook Selected looping in the original BP_Glass bytecode. */
        int clip=picked[i] ? (time_ms-picked_at[i]<config.duration[2] ? 3 : 2) :
            time_ms-started<config.duration[0] ? 0 : 1;
        if (clip!=last_clip[i]) {
            if (original_sprites_play(config.component[i],config.clip[clip],clip==1 || clip==2,
                                      moving && clip==0 ? started : time_ms))
                last_clip[i]=clip;
        }
#ifdef PGSD_FULL
        if (moving) {
            float *offset=displacement[i];
            for (unsigned k=0;k<3;++k) offset[k]=sample(i*3+k,tick);
            original_sprites_set_offset(config.component[i],offset[0],offset[1],offset[2]);
        }
#endif
        original_sprites_set_visible(config.component[i],true);
        bool focused=!moving && r->phase==ROUND_PICK && r->focus==(int)i;
        /* BP_Glass BeginPlay/Restart (2245–2308) sets Default Color to grey
         * for a valid drink. Both colour switches use a literal false. Cursor
         * enter (1345–1439) doubles Default RGB, leave (1268) restores it. */
        const float tint=.8f*brightness*(focused ? 2.f : 1.f);
        original_sprites_set_colour(config.component[i],(float[4]){tint,tint,tint,1.f});
    }
    phase=r->phase;
}

void original_cups_hide(unsigned mask)
{
    if (!loaded) return;
    for (unsigned i=0;i<3;++i) if (mask&(1u<<i))
        original_sprites_set_visible(config.component[i],false);
}

void original_cups_single(unsigned time_ms)
{
#ifdef PGSD_FULL
    reset_shuffle();
#endif
    const Round single={.phase=ROUND_PICK,.focus=1,.pick=-1,.cpu_pick=-1,.peek=-1};
    original_cups_update(&single,time_ms);
    if (!loaded) return;
    original_sprites_set_visible(config.component[0],false);
    original_sprites_set_visible(config.component[2],false);
}
