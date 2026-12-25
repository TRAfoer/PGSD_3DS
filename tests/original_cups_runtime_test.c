#include "original_cups.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef fopen
extern FILE *fopen(const char *path,const char *mode);

static const char *names[]={"left","centre","right"};
static char playing[3][24];
static unsigned calls[3];
static bool shown[3];
static float colours[3][4];
FILE *cup_fopen(const char *path,const char *mode) { (void)path;return fopen(getenv("PGSD_CUP_TEST"),mode); }
static unsigned index_of(const char *id) { for (unsigned i=0;i<3;++i) if (!strcmp(names[i],id)) return i;assert(0);return 0; }
bool original_sprites_available(void) { return true; }
bool original_sprites_play(const char *id,const char *clip,bool loop,unsigned now)
{
    (void)now;assert(loop==(!strcmp(clip,"loop") || !strcmp(clip,"selected")));
    unsigned i=index_of(id);strcpy(playing[i],clip);++calls[i];return true;
}
bool original_sprites_set_visible(const char *id,bool visible) { shown[index_of(id)]=visible;return true; }
bool original_sprites_set_colour(const char *id,const float rgba[4]) { memcpy(colours[index_of(id)],rgba,16);return true; }
int round_visible(const Round *r,int i) { return i==r->peek || r->phase>=ROUND_REVEAL ? r->cups[i] : ROUND_HIDDEN; }

static void check_focus(int focus)
{
    for (int i=0;i<3;++i) {
        const float expected=i==focus ? 1.6f : .8f;
        for (int channel=0;channel<3;++channel)
            assert(fabsf(colours[i][channel]-expected)<.001f);
        assert(colours[i][3]==1.f);
    }
}
#ifdef PGSD_FULL
#include "story_flow.h"
static float offset[3][3];
bool original_sprites_set_offset(const char *id,float x,float y,float z)
{
    unsigned i=index_of(id);
    offset[i][0]=x;offset[i][1]=y;offset[i][2]=z;
    return true;
}
static void close_to(float a,float b) { assert(fabsf(a-b)<.00001f); }
static void at_rest(void)
{
    for (unsigned i=0;i<3;++i)
        for (unsigned j=0;j<3;++j) close_to(offset[i][j],0);
}
static void test_shuffle(void)
{
    Round r={.number=3,.phase=ROUND_PICK,.focus=2,.pick=-1,.cpu_pick=-1,.peek=-1};
    for (unsigned i=0;i<3;++i) shown[i]=true;
    original_cups_shuffle(100);
    original_cups_update(NULL,100);
    for (unsigned i=0;i<3;++i) assert(!shown[i]);
    original_cups_update(&r,100);
    close_to(offset[0][2],-.01f);close_to(offset[2][2],-.005f);
    check_focus(-1);
    original_cups_update(&r,500);
    for (unsigned i=0;i<3;++i) {
        float label[3];
        original_cups_displacement(i,label);
        for (unsigned j=0;j<3;++j) close_to(label[j],offset[i][j]);
        close_to(offset[i][1],.2f);
        close_to(colours[i][0],0.f);close_to(colours[i][3],1.f);
    }
    close_to(offset[0][0],.26888f);close_to(offset[2][0],-.26888f);
    original_cups_update(&r,500);
    close_to(offset[0][0],.26888f); /* paused clock */
    original_cups_update(&r,800);
    close_to(offset[0][1],0);close_to(offset[1][1],.1296f);close_to(offset[2][1],.2f);
    original_cups_update(&r,1266);
    close_to(offset[0][2],-.01f);
    original_cups_update(&r,1267);
    at_rest();check_focus(2);assert(!strcmp(playing[0],"loop"));
    original_cups_hide(5);
    assert(!shown[0] && shown[1] && !shown[2]);
    original_cups_shuffle(1400);
    original_cups_update(&r,1800);
    close_to(offset[1][1],.2f);
    original_cups_single(1850);
    at_rest();assert(!shown[0] && shown[1] && !shown[2]);
    original_cups_shuffle(2000);
    original_cups_update(&r,2400);
    close_to(offset[1][1],.2f);
    original_cups_update(NULL,2450);
    original_cups_update(&r,2460);
    at_rest();check_focus(2);
    r.player_mask=1;
    original_cups_update(&r,2600);
    assert(!strcmp(playing[0],"pick") && !strcmp(playing[1],"start"));
    original_cups_update(&r,2975);
    assert(!strcmp(playing[0],"selected") && !strcmp(playing[2],"start"));
    r.player_mask=5;r.phase=ROUND_REVEAL;r.focus=-1;r.pick=2;
    original_cups_update(&r,3000);
    assert(!strcmp(playing[0],"selected") && !strcmp(playing[2],"pick"));
    assert(!strcmp(playing[1],"start"));
    r.phase=ROUND_PICK;r.player_mask=0;r.pick=-1;r.focus=2;
    original_cups_update(NULL,3100);
    original_cups_update(&r,3200);
    at_rest();check_focus(2);
    original_cups_shuffle(0u-100);
    original_cups_update(&r,300);
    close_to(offset[1][1],.2f);
    original_cups_close();
    at_rest();
    puts("LS_GlassShuffle cubic paths, brightness, pause, reset and single-cup isolation passed");
}
#endif
int main(void)
{
    Round r={.number=1,.phase=ROUND_GROUP,.pick=-1,.cpu_pick=-1,.peek=-1,.focus=1,.cups={-2,3,4}};
    original_cups_update(&r,100);
    for(unsigned i=0;i<3;++i) assert(shown[i] && !strcmp(playing[i],"start") && calls[i]==1);
    check_focus(-1);
    original_cups_update(&r,200);assert(calls[0]==1);
    original_cups_update(&r,1267);assert(!strcmp(playing[0],"loop"));
    r.phase=ROUND_PICK;
    original_cups_update(&r,1500);
    check_focus(1);
    r.peek=0;
    original_cups_update(&r,1550);check_focus(1);
    r.focus=0;
    original_cups_update(&r,1600);check_focus(0); /* The negative sign belongs to the number plane. */
    r.focus=2;
    original_cups_update(&r,1650);check_focus(2);
    r.phase=ROUND_REVEAL;r.pick=1;r.cpu_pick=2;
    original_cups_update(&r,2000);assert(!strcmp(playing[1],"pick") && !strcmp(playing[2],"pick"));
    check_focus(-1);
    original_cups_update(&r,2374);assert(!strcmp(playing[1],"pick"));
    original_cups_update(&r,2375);assert(!strcmp(playing[1],"selected"));
    original_cups_update(NULL,2400);for(unsigned i=0;i<3;++i) assert(!shown[i]);
    original_cups_update(&r,3000);assert(shown[0] && !strcmp(playing[0],"start"));
    original_cups_close();for(unsigned i=0;i<3;++i) assert(!shown[i]);
#ifdef PGSD_FULL
    test_shuffle();
#endif
    puts("Original source cup timing, visibility and colours passed");
    return 0;
}
