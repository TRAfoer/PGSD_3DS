#include "original_player.h"
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef ORIGINAL_PLAYER_TEST
#include "original_presentation.h"
#include "original_ui.h"
#include "packed_image.h"
#include "hand_motion.h"
#include "hand_cache.h"
#include <zlib.h>
#include <citro2d.h>
#endif

typedef struct { char magic[8]; uint32_t clips,maps,interval_us,flags; float offsets[4]; } Header;
typedef struct { char id[24]; uint32_t first,count,slices; } Clip;
static Header header;
static Clip *clips;
static uint16_t *maps;
static bool loaded;
#ifndef ORIGINAL_PLAYER_TEST
typedef struct {
    C3D_Tex texture;
    Tex3DS_SubTexture subtexture;
    char id[24];
    unsigned slice;
} FrameTexture;
/* Both waiting hands use one keyed slice. During a response the other
 * hand can keep playing Wait, so its queued texture must not be rewritten. */
static FrameTexture frames[2];
#endif

static FILE *asset(const char *name)
{
    char path[192];
    snprintf(path,sizeof(path),"romfs:/original/player/%s",name);
    FILE *file=fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) {
        snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/player/%s",name);
        file=fopen(path,"rb");
    }
#endif
    return file;
}

bool original_player_init(void)
{
    if (loaded) return true;
    FILE *file=asset("player.bin");
    if (!file) return false;
    bool ok=fread(&header,sizeof(header),1,file)==1 && !memcmp(header.magic,"PGPLY001",8) &&
        header.clips && header.clips<=16 && header.maps && header.maps<=4096 && header.interval_us;
    if (ok) {
        clips=calloc(header.clips,sizeof(*clips));maps=calloc(header.maps,sizeof(*maps));
        ok=clips && maps && fread(clips,sizeof(*clips),header.clips,file)==header.clips &&
            fread(maps,sizeof(*maps),header.maps,file)==header.maps && fgetc(file)==EOF;
    }
    fclose(file);
    for (unsigned i=0;ok && i<header.clips;++i) {
        Clip *c=&clips[i];
        ok=c->id[23]==0 && c->count && c->slices && c->first<header.maps && c->count<=header.maps-c->first;
        for (unsigned j=0;ok && j<c->count;++j) ok=maps[c->first+j]<c->slices;
    }
    if (!ok) { original_player_close();return false; }
    loaded=true;return true;
}

void original_player_close(void)
{
    free(clips);free(maps);clips=NULL;maps=NULL;loaded=false;
#ifndef ORIGINAL_PLAYER_TEST
    for (unsigned i=0;i<2;++i) if (frames[i].texture.data) C3D_TexDelete(&frames[i].texture);
    memset(frames,0,sizeof(frames));
#endif
}

void original_player_style(bool reverse,bool reverse_only,float x,float y,float rx,float ry)
{
    header.flags=(reverse ? 1u : 0u)|(reverse_only ? 2u : 0u);
    header.offsets[0]=x;header.offsets[1]=y;header.offsets[2]=rx;header.offsets[3]=ry;
}

unsigned original_player_counter(unsigned elapsed_ms,unsigned max_frame,bool loop,unsigned interval_us,bool *finished)
{
    uint64_t tick=(uint64_t)elapsed_ms*1000/interval_us;
    *finished=!loop && tick>=max_frame;
    if (loop) return (unsigned)(tick%((uint64_t)max_frame+1));
    return tick>=max_frame ? max_frame : (unsigned)tick;
}

#ifndef ORIGINAL_PLAYER_TEST
static const Clip *find_clip(const char *id)
{
    for (unsigned i=0;i<header.clips;++i) if (!strcmp(clips[i].id,id)) return &clips[i];
    return NULL;
}

static bool frame_texture(FrameTexture *cache,const Clip *clip,unsigned slice)
{
    C3D_Tex *texture=&cache->texture;
    if (texture->data && cache->slice==slice && !strcmp(cache->id,clip->id)) return true;
    unsigned i=0;
    const unsigned count=sizeof hand_frames/sizeof *hand_frames;
    while (i<count && (hand_frames[i].slice!=slice || strcmp(hand_frames[i].id,clip->id))) ++i;
    if (i==count) return false;
    if (!texture->data && !C3D_TexInit(texture,512,256,GPU_RGBA4)) return false;
    cache->slice=UINT_MAX;
    uLongf bytes=hand_frames[i].bytes;
    u8 *pixels=texture->data;
    unsigned start=hand_frames[i].start;
    memset(pixels,0,start);
    memset(pixels+start+bytes,0,512*256*2-start-bytes);
    if (uncompress(pixels+start,&bytes,packed_pixels+hand_frames[i].offset,hand_frames[i].size)!=Z_OK ||
        bytes!=hand_frames[i].bytes) return false;
    C3D_TexSetFilter(texture,GPU_LINEAR,GPU_LINEAR);
    C3D_TexSetWrap(texture,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
    C3D_TexFlush(texture);
    cache->subtexture=packed_region(400,225,512,256);
    snprintf(cache->id,sizeof(cache->id),"%s",clip->id);cache->slice=slice;
    return true;
}

#define HAND_UI "/Game/Bacchus/Art/UI/Daialogue/Bacchus_GUI_06_HandUI_OK-Cancel-"
#define NORMAL HAND_UI "01_normal_psd/Bacchus_GUI_06_HandUI_OK-Cancel-01_normal_Hand_"
#define FOCUS HAND_UI "02_Focus_psd/Bacchus_GUI_06_HandUI_OK-Cancel-02_Focus_Hand_focus_obi_"

void original_player_prepare_choice(bool challenge)
{
    original_ui_prepare_table(challenge,NORMAL "normal_obi_2W_Dup_0");
}

static void caption_text(const char *text,float x,float y,float size,uint32_t colour)
{
    ui_fit(text,x,y,88,size,colour);
}

static void choice_caption(unsigned side,bool focused,unsigned cost,float dx,float dy,float alpha,bool lower)
{
    if (alpha<=0) return;
    const float fit=400.f/1920;
    const bool price=!side && cost!=UINT_MAX;
    /* Normal ribbons and the coin share atlas 3. Only the focused ribbon
     * comes from the standalone cache, so atlas 4 never evicts that page. */
    static const char *const art[][2]={
        {NORMAL "normal_obi_1W_Dup_1",FOCUS "1W_Dup_1"},
        {NORMAL "normal_obi_1W_Dup_0",FOCUS "1W_Dup_0"},
        {NORMAL "normal_obi_2W_Dup_0",FOCUS "2W_Dup_0"}
    };
    original_ui_overlay(art[price ? 2 : side][focused],
        ((side ? 1535.422f : -40.f)+dx)*fit,
        7+((side ? 808.75f : price ? 787.75f : 818.5f)+dy)*fit,
        (side ? 504.578f : price ? 504.f : 496.5f)*fit,(price ? 174.5f : 113.f)*fit,
        alpha,focused);

    /* WB_Choise's Overlay_165 rotates the left text and coin together. The
     * ribbon artwork already includes its own angle. Screen Y points down. */
    float cx=((side ? 1747.711f : 222.5f)+dx)*fit;
    float cy=7+((side ? 865.25f : 875.f)+dy)*fit;
    const float c=.99756405f,s=side ? -.06975647f : .06975647f; /* +/-4 degrees */
    C3D_Mtx saved,rotation,view;
    C2D_ViewSave(&saved);
    Mtx_Identity(&rotation);
    rotation.r[0]=FVec4_New(c,-s,0,cx);
    rotation.r[1]=FVec4_New(s,c,0,cy);
    Mtx_Multiply(&view,&saved,&rotation);
    C2D_ViewRestore(&view);
    uint8_t a=(uint8_t)(alpha*255);
    caption_text(side ? "就是它了" : "更改",0,price ? -32*fit : 0,
                 lower ? 10.f : price ? 8.75f : 7.5f,C2D_Color32(255,255,255,a));
    if (price) {
        original_ui_overlay(NORMAL "money_coin",-90*fit,-4*fit,57*fit,64*fit,alpha,false);
        char amount[12];
        snprintf(amount,sizeof amount,"%u",cost);
        caption_text(amount,33.5f*fit,28*fit,lower ? 10.f : 8.75f,focused ?
            C2D_Color32(35,31,32,a) : C2D_Color32(255,0,90,a));
    }
    C2D_ViewRestore(&saved);
}

void original_player_choice(unsigned hand,unsigned ms,bool left,unsigned focus_ms,unsigned cost,bool lower)
{
    if (!hand || !original_player_init()) return;
    const float fit=400.f/1920;
    unsigned mode=hand==HAND_NO ? 6 : hand-1;
    /* WB_Choise.CanvasPanelSlot_5 / _4, Hand_L and Hand_R. */
    for (unsigned side=0;side<2;++side) {
        /* Keep the original pixel scale, rotation and track offsets. Anchor
         * each side separately so a narrower screen cannot squeeze the hands. */
        float anchor_x=lower ? (side ? -100.f : 9.f) : 0.f;
        float anchor_y=lower ? 6.f : 0.f;
        bool yes=side && hand==HAND_YES, no=!side && hand==HAND_NO;
        bool focused=side ? !left : left;
        const Clip *clip=find_clip(yes ? "432b6f9e42366e89" : no ? "6420d9a8c2fb3540" : "a42c005984a0efea");
        if (!clip) continue;
        bool done;
        unsigned frame=original_player_counter(ms,yes ? 15 : no ? 32 : 24,
                                               !yes && !no,header.interval_us,&done);
        if (frame>=clip->count) frame=clip->count-1;
        FrameTexture *cache=&frames[yes || no];
        if (!frame_texture(cache,clip,maps[clip->first+frame])) continue;
        float dx,dy,alpha,fx,fy,fa;
        /* Root focus and the action are separate WB_Choise tracks. */
        unsigned focus_time=focused ? focus_ms :
            (focus_ms<250 && (left || focus_ms<ms) ? 250-focus_ms : 0);
        hand_motion(4+side,focus_time,side,&fx,&fy,&fa);
        hand_motion(mode,ms,side,&dx,&dy,&alpha);
        float x=((side ? 800 : -810)+dx+fx)*fit,y=7+(500+dy+fy)*fit;
        float w=(side ? 1884 : 1974)*fit,h=(side ? 1056 : 1060)*fit;
        C2D_Image image={&cache->texture,&cache->subtexture};
        C2D_ImageTint tint;
        C2D_AlphaImageTint(&tint,alpha*fa);
        C2D_DrawImageAt(image,x+anchor_x,y+anchor_y,.4f,&tint,(!side && !no ? -w : w)/400,-h/225);
        hand_text_motion(4+side,focus_time,side,&fx,&fy,&fa);
        hand_text_motion(mode,ms,side,&dx,&dy,&alpha);
        if (side && hand==HAND_NO) alpha*=.5f;
        choice_caption(side,focused,cost,dx+fx+anchor_x/fit,dy+fy+anchor_y/fit,alpha*fa,lower);
    }
}

bool original_player_draw(float width,float height)
{
    const OriginalPresentationState *state=original_presentation_state();
    if (!state->player_visible || state->fullscreen_visible || width<=0 || height<=0 || !original_player_init()) return false;
    const Clip *clip=find_clip(state->player_array);
    if (!clip) return false;
    unsigned maximum=state->player_max_frame<0 ? clip->count : (unsigned)state->player_max_frame;
    bool finished=false;
    unsigned counter=original_player_counter(state->player_elapsed_ms,maximum,state->player_loop,header.interval_us,&finished);
    original_presentation_player_frame(counter,finished);
    if (finished && state->player_auto_remove) return false;
    unsigned map_index=counter<clip->count ? counter : clip->count-1;
    if (!frame_texture(&frames[0],clip,maps[clip->first+map_index])) return false;
    float canvas_width=width,canvas_height=width*9/16;
    if (canvas_height>height) { canvas_height=height;canvas_width=height*16/9; }
    float origin_x=(width-canvas_width)/2,origin_y=(height-canvas_height)/2;
    if (!strcmp(clip->id,"40283d058ebd4b7b") && state->player_elapsed_ms<250) {
        float t=state->player_elapsed_ms/250.f;
        origin_y+=(1-t*t*(3-2*t))*200*canvas_height/1080;
    }
    C2D_Image image={&frames[0].texture,&frames[0].subtexture};
    if ((header.flags&3u)!=3u) packed_draw(image,origin_x+header.offsets[0]*canvas_width/1920,
        origin_y+header.offsets[1]*canvas_height/1080,.4f,canvas_width/400,canvas_height/225);
    if (header.flags&1u) {
        packed_draw(image,origin_x+header.offsets[2]*canvas_width/1920,
            ((header.flags&2u) ? origin_y : (height-canvas_height)/2)+header.offsets[3]*canvas_height/1080,.4f,-canvas_width/400,canvas_height/225);
    }
    return true;
}
#endif
