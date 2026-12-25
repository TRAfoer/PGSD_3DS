#include "original_presentation.h"
#include "audio.h"
#include "original_ui.h"
#include "media.h"
#include <citro2d.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

typedef struct { float from[4],to[4]; unsigned elapsed,duration; } Transition;
static OriginalPresentationState state;
static Transition fade,camera,rotation,fov,bgm,pan,dim;
static bool palm_key,hide_key,hide_key_movie;
static unsigned key_age;
static unsigned movie_clock,player_clock;
static unsigned movie_duration;
static float bgm_volume=1;
static bool movie_audio;

/* PlayMovie references DA_ComicMovie assets. The existing event files use
 * the asset stem as a movie filename. Resolve FamAnimationData.MediaSource
 * and MediaPlayerOptions.Loop from Art/UI/Comic/Movie; only EV010_090 is
 * placed in WB_ComicEvent's 1600 x 600 panel rather than FullMode. */
typedef struct {
    const char *asset,*file;
    unsigned duration;
    bool loop,panel;
} ComicMovie;
static const ComicMovie comics[]={
    {"EV010_090","Event/T_EVENT_010_090.mp4",1083,false,true},
    {"EV030_030","Event/T_EVENT_030_030.mp4",2333,false,false},
    {"Corrido","Event/T_PRERENDER_CORRIDO.mp4",3967,true,false},
    {"Painful","Event/T_PRERENDER_PAINFUL.mp4",10033,true,false},
    {"PlayerBloodVomit","Player/T_PLAYER_BLOODVOMIT_A.mp4",2875,false,false},
    {"PukeyCorrido","Event/T_PRERENDER_PUKEY_CORRIDO.mp4",2333,false,false},
    {"SpecialArt000","Event/T_SPECIALART_000.mp4",6000,true,false},
    {"SpecialArt010","Event/T_SPECIALART_010.mp4",10042,true,false},
    {"SpecialArt020","Event/T_SPECIALART_020.mp4",10042,true,false},
    {"SpecialArt030","Event/T_SPECIALART_030.mp4",6000,true,false},
    {"Title","Event/T_PRERENDER_TITLE.mp4",3767,false,false}
};
static const ComicMovie *comic_movie;
static bool preloaded;

static const ComicMovie *comic_clip(const char *resource)
{
    const char *name=strrchr(resource,'/');
    name=name ? name+1 : resource;
    const char prefix[]="DA_ComicMovie_";
    if (strncmp(name,prefix,sizeof(prefix)-1)) return NULL;
    name+=sizeof(prefix)-1;
    size_t length=strcspn(name,".");
    for (unsigned i=0;i<sizeof(comics)/sizeof(comics[0]);++i)
        if (strlen(comics[i].asset)==length && !strncmp(name,comics[i].asset,length))
            return &comics[i];
    return NULL;
}

static bool movie_material(const char *resource)
{
    return !strcmp(resource,"/Game/Bacchus/Art/UI/Comic/MT_Comic_Movie");
}

static void stop_movie(void)
{
    if (movie_audio) {
        audio_stop_bus(AUDIO_VOICE);
        if (state.movie_paused) audio_pause_bus(AUDIO_VOICE,false);
    }
    /* MEDIA_PLAYER is shared with the title; leave it alone until a script
     * has acquired the slot. This runs after the previous frame drained. */
    if (state.fullscreen_visible || comic_movie) media_stop_title();
    state.fullscreen_visible=state.movie_paused=movie_audio=preloaded=false;
    comic_movie=NULL;
    *state.fullscreen_movie=0;
    if (movie_material(state.image)) *state.image=0;
    movie_clock=movie_duration=0;
}

static void reset_pan(void)
{
    memset(&pan,0,sizeof pan);
    state.image_offset[0]=state.image_offset[1]=0;
    state.image_scale=1;
}

/* WB_ComicEvent export 7 anchors an auto-sized dialogue at the bottom
 * centre of the text, 250 design units from the top. Explicit script
 * positions use percentages of the 1920 x 1080 canvas. */
static void dialogue_position(float x,float y)
{
    bool reset=x==0 && y==0;
    state.dialogue_position[0]=reset ? 960 : x*19.2f;
    state.dialogue_position[1]=reset ? 250 : y*10.8f;
}

static void transition(Transition *value,const float from[4],const float to[4],unsigned duration)
{
    memcpy(value->from,from,4*sizeof(float));memcpy(value->to,to,4*sizeof(float));
    value->elapsed=0;value->duration=duration;
}

static void advance(Transition *value,float output[4],unsigned dt)
{
    value->elapsed=dt<value->duration-value->elapsed ? value->elapsed+dt : value->duration;
    float t=value->duration ? (float)value->elapsed/value->duration : 1;
    for (unsigned i=0;i<4;++i) output[i]=value->from[i]+(value->to[i]-value->from[i])*t;
}

/* Only the return to zero belongs to Glass_Selected. A player can
 * confirm a cup before the preceding half-second move has finished. */
float original_camera_return(void)
{
    if (camera.to[0] || camera.to[1] || camera.to[2]) return 0;
    if (!camera.duration || camera.elapsed>=camera.duration) return 1;
    return (float)camera.elapsed/camera.duration;
}

void original_presentation_reset(void)
{
    stop_movie();
    reset_pan();
    memset(&state,0,sizeof(state));memset(&fade,0,sizeof(fade));memset(&camera,0,sizeof(camera));memset(&bgm,0,sizeof(bgm));
    memset(&fov,0,sizeof(fov));
    memset(&dim,0,sizeof dim);
    palm_key=hide_key=hide_key_movie=false;
    key_age=0;
    memset(&rotation,0,sizeof(rotation));
    state.world_visible=state.fam_visible=true;
    state.ui_visible=PRESENT_UI_BOARD|PRESENT_UI_HUD|PRESENT_UI_COIN|PRESENT_UI_FRAME|PRESENT_UI_INPUT;
    bgm_volume=1;movie_clock=player_clock=movie_duration=0;movie_audio=false;
    bgm.from[0]=bgm.to[0]=1;
}

static bool stairs(void)
{
    return state.fullscreen_visible && !strncmp(state.fullscreen_movie,
        "Event/T_PRERENDER_TOILET_STAIRS",sizeof("Event/T_PRERENDER_TOILET_STAIRS")-1);
}

void original_presentation_puke(bool playing)
{
    state.puke=playing;
    state.puke_ms=0;
    if (playing) state.fam_visible=false;
}

void original_presentation_effect(const char *name,bool show)
{
    if (!strcmp(name,"death")) { state.death_call=show;state.death_ms=0; }
    else if (!strcmp(name,"backdrop")) state.backdrop=show;
    else if (!strcmp(name,"keys_hidden")) state.keys_hidden=show;
    else if (!strcmp(name,"fragment_hidden")) state.fragment_hidden=show;
    else if (!strcmp(name,"ghost") || !strcmp(name,"ghost_close")) {
        bool close=!strcmp(name,"ghost_close");
        state.ghost=show ? 9 : 2;
        state.ghost_x=close ? 220 : show ? 208 : 204;
        state.ghost_y=show ? 128.5f : 148.75f;
        state.ghost_size=close ? 288 : show ? 184.5f : 182.25f;
    } else if (!strcmp(name,"noise")) {
        state.noise_out=!show && state.noise ? 200 : 0;
        state.noise=show;
    } else if (!strcmp(name,"glow")) {
        if (!state.glow || !show) state.glow_ms=0;
        state.glow=show ? state.glow+1 : 0;
    }
}

void original_presentation_tick(unsigned dt)
{
    advance(&fade,state.fade,dt);
    if (palm_key) key_age+=dt;
    /* HideScreenImage and HideFullscreenMovie follow a nonblocking
     * blackout in the two mirror scripts. Retain both until it is opaque. */
    if (hide_key && fade.elapsed==fade.duration) {
        *state.image=0;
        palm_key=hide_key=false;
        if (hide_key_movie) stop_movie();
        hide_key_movie=false;
    }
    float darkness[4];
    advance(&dim,darkness,dt);
    state.screen_dark=darkness[0];
    if (state.death_call) state.death_ms+=dt;
    if (state.glow) state.glow_ms+=dt;
    state.noise_out=state.noise_out>dt ? state.noise_out-dt : 0;
    if (state.puke) {
        state.puke_ms+=dt;
        unsigned t=state.puke_ms;
        if (t>=10000) state.puke=false;
        state.fade[3]=t<500 ? 1-t/500.f : t<2067 ? 0 : t<2333 ? (t-2067)/266.f :
                      t<5033 ? 1 : t<6033 ? (6033-t)/1000.f : t<9000 ? 0 : fminf(1,(t-9000)/1000.f);
        fade.from[3]=fade.to[3]=state.fade[3];
    }
    float values[4];
    /* The hand movie has alpha. Keep its background on the same camera
     * until the blackout also covers ResetCameraOffset. */
    if (!hide_key) {
        advance(&camera,values,dt);
        memcpy(state.camera_offset,values,3*sizeof(float));
        advance(&rotation,values,dt);
        memcpy(state.camera_rotation,values,3*sizeof(float));
    }
    advance(&fov,values,dt);state.camera_fov=values[0];
    advance(&bgm,values,dt);bgm_volume=values[0];audio_set_bus_volume(AUDIO_MUSIC,bgm_volume);
    state.camera_shake_remaining=fmaxf(0,state.camera_shake_remaining-dt/1000.0f);
    if (state.comic_mode) {
        advance(&pan,values,dt);
        memcpy(state.image_offset,values,sizeof state.image_offset);
    }
    if ((state.fullscreen_visible || comic_movie) && !preloaded && !state.movie_paused) {
        movie_clock+=dt;
        if (stairs() && movie_clock>=movie_duration) { stop_movie();return; }
        /* The 90-frame door clip has no audio track. Map its native 3 s
         * to the welcome line without changing any other movie clock. */
        bool door=movie_duration && !strcmp(state.fullscreen_movie,"Event/T_PRERENDER_DOOR_OPEN.mp4");
        if (stairs()) {
            /* UE starts both the first moving frame and the authored SE
             * 200 ms after the request. Hold frame zero through pre-roll. */
            media_clock(MEDIA_PLAYER,movie_clock>200 ? movie_clock-200 : 0);
            return;
        }
        media_clock(MEDIA_PLAYER,door ? (unsigned)((uint64_t)movie_clock*3000/movie_duration) : movie_clock);
    }
    if (state.player_visible) { player_clock+=dt;state.player_elapsed_ms=player_clock; }
}

unsigned original_presentation_apply(unsigned operation,unsigned flags,const float v[8],const char *resource)
{
    unsigned duration=v[4]>0 ? (unsigned)lroundf(v[4]) : 0;
    switch (operation) {
    case PRESENT_FADE: {
        float target[4]={v[0],v[1],v[2],v[3]};
        /* A transparent endpoint carries no colour. Interpolating its
         * default white RGB against opaque black produces a grey flash. */
        if (!target[3]) memcpy(target,state.fade,3*sizeof(float));
        if (!state.fade[3]) memcpy(state.fade,target,3*sizeof(float));
        transition(&fade,state.fade,target,duration);
        if (!duration) advance(&fade,state.fade,0);
        break;
    }
    case PRESENT_DARK:
        transition(&dim,(float[4]){state.screen_dark},(float[4]){v[0]},duration);
        if (!duration) state.screen_dark=v[0];
        break;
    case PRESENT_CAMERA_OFFSET: {
        float current[4]={state.camera_offset[0],state.camera_offset[1],state.camera_offset[2],state.camera_fov};
        float target[4]={v[0],v[1],v[2],0};
        if (flags&32u || !flags) transition(&camera,current,target,duration);
        if (flags&16u) {
            float from[4]={state.camera_rotation[0],state.camera_rotation[1],state.camera_rotation[2],0};
            float to[4]={v[5],v[6],v[7],0};transition(&rotation,from,to,duration);
        }
        break;
    }
    case PRESENT_CAMERA_FOV: {
        float current[4]={state.camera_fov,0,0,0},target[4]={v[3],0,0,0};
        transition(&fov,current,target,duration);break;
    }
    case PRESENT_CAMERA_SHAKE:
        snprintf(state.camera_shake_rig,sizeof(state.camera_shake_rig),"%s",resource);
        state.camera_shake_duration=state.camera_shake_remaining=v[4]/1000.0f;break;
    case PRESENT_IMAGE:
    case PRESENT_HIDE_IMAGE:
        state.backdrop=false;state.ghost=0;
        if (operation==PRESENT_HIDE_IMAGE && palm_key && fade.to[3]>=1 && fade.elapsed<fade.duration) {
            hide_key=true;
            break;
        }
        if (operation==PRESENT_HIDE_IMAGE) resource="";
        palm_key=strstr(resource,"/Prop/Key/T_KEY_I_")!=NULL;
        hide_key=hide_key_movie=false;
        key_age=0;
        if (comic_movie && !preloaded && !movie_material(resource)) stop_movie();
        reset_pan();
        snprintf(state.image,sizeof(state.image),"%s",resource);
        break;
    case PRESENT_IMAGE_MOVE: {
        /* Legacy event packs omitted Scale. These are the two authored zooms
         * in CS_EVENT_100_00 and CS_EVENT_END02_00. */
        state.image_scale=v[2]>0 ? v[2] : strstr(state.image,"/T_EVENT_040_050") ? 1.277f :
            strstr(state.image,"/T_EVENT_030_0") && v[1]<0 ? .9f : 1.f;
        float from[4]={state.image_offset[0],state.image_offset[1],0,0};
        float to[4]={v[0],v[1],0,0};
        transition(&pan,from,to,duration);
        if (!duration) memcpy(state.image_offset,to,sizeof state.image_offset);
        break;
    }
    case PRESENT_FULLSCREEN: {
        const ComicMovie *clip=comic_clip(resource);
        if (!preloaded || !clip || comic_movie!=clip) {
            stop_movie();
            if (!media_play(MEDIA_PLAYER,clip ? clip->file : resource,clip ? clip->loop : !!(flags&8u))) return 0;
        }
        preloaded=false;
        comic_movie=clip;
        if (clip) {
            /* The next ChangeComicImage exposes MT_Comic_Movie. Waiting
             * here would consume the clip before that command can run. */
            movie_duration=clip->duration;
            return 0;
        }
        snprintf(state.fullscreen_movie,sizeof(state.fullscreen_movie),"%s",resource);
        state.fullscreen_visible=true;
        movie_duration=stairs() ? (strstr(resource,"_DEATH") ? 9200 : 4834) : duration;
        movie_audio=audio_play_movie(resource);
        break;
    }
    case PRESENT_HIDE_FULLSCREEN:
        if (hide_key) hide_key_movie=true;
        else stop_movie();
        break;
    case PRESENT_PLAYER:
        snprintf(state.player_array,sizeof(state.player_array),"%s",resource);
        state.player_visible=true;state.player_frame=0;state.player_max_frame=(int)v[0];
        state.player_auto_remove=!!v[1];state.player_loop=!!v[2];player_clock=0;state.player_elapsed_ms=0;break;
    case PRESENT_HIDE_PLAYER:state.player_visible=false;break;
    case PRESENT_UI:
        if (v[1]) state.ui_visible|=(uint32_t)v[0];else state.ui_visible&=~(uint32_t)v[0];
        snprintf(state.widget,sizeof(state.widget),"%s",resource);break;
    case PRESENT_BGM_VOLUME: {
        float current[4]={bgm_volume,0,0,0},target[4]={v[0],0,0,0};transition(&bgm,current,target,duration);break;
    }
    case PRESENT_WAIT_FADE:return fade.duration-fade.elapsed;
    case PRESENT_DIALOGUE_POSITION:dialogue_position(v[0],v[1]);break;
    case PRESENT_WORLD:state.world_visible=!!v[0];break;
    case PRESENT_PRELOAD: {
        const ComicMovie *clip=comic_clip(resource);
        if (clip && !state.fullscreen_visible && !comic_movie && media_play(MEDIA_PLAYER,clip->file,clip->loop)) {
            comic_movie=clip;preloaded=true;
        }
        return 0;
    }
    case PRESENT_VIGNETTE:state.vignette=v[0];break;
    case PRESENT_DEPTH_OF_FIELD:state.focus_fstop=v[0];break;
    case PRESENT_SUBLEVEL: {
        unsigned index=0;
        for (;index<state.sublevel_count;++index) if (!strcmp(state.sublevels[index].name,resource)) break;
        if (index<32) {
            snprintf(state.sublevels[index].name,sizeof(state.sublevels[index].name),"%s",resource);
            state.sublevels[index].visible=!!v[0];
            if (index==state.sublevel_count) ++state.sublevel_count;
        }
        break;
    }
    case PRESENT_FAM_VISIBLE:state.fam_visible=!!v[0];break;
    case PRESENT_PAUSE_MOVIE:state.movie_paused=!!v[0];if (movie_audio) audio_pause_bus(AUDIO_VOICE,state.movie_paused);break;
    case PRESENT_WAIT_MOVIE_TIME:return v[0]>movie_clock ? (unsigned)v[0]-movie_clock : 0;
    case PRESENT_WAIT_MOVIE:return movie_duration>movie_clock ? movie_duration-movie_clock : 0;
    case PRESENT_COMIC:
        state.backdrop=false;state.ghost=0;
        state.comic_mode=!!v[0];state.comic_allow_skip=state.comic_mode && !!v[1];
        state.world_visible=!state.comic_mode;
        *state.image=0;
        reset_pan();
        if (state.comic_mode) {
            dialogue_position(0,0);
            /* A scene FadeOut under the new widget must not hide the first
             * three vomit frames. ComicBlackOut owns its own initial value. */
            memset(&fade,0,sizeof fade);
            memset(state.fade,0,sizeof state.fade);
        }
        else {
            if (comic_movie) stop_movie();
#ifdef __3DS__
            original_ui_release_stills();
#endif
            state.dialogue_position[0]=state.dialogue_position[1]=0;
        }
        break;
    case PRESENT_PLAYER_LOCATION:memcpy(state.player_location,v,3*sizeof(float));++state.player_transform_revision;break;
    case PRESENT_PLAYER_ROTATION:memcpy(state.player_rotation,v,3*sizeof(float));++state.player_transform_revision;break;
    case PRESENT_DRUNK_ENABLED:state.drunk_enabled=!!v[0];break;
    case PRESENT_DRUNK_LEVEL:state.drunk_level=(unsigned)v[0];break;
    default:return 0;
    }
    return flags&4u ? duration : 0;
}

const OriginalPresentationState *original_presentation_state(void) { return &state; }

void original_presentation_player_frame(unsigned frame,bool finished)
{
    state.player_frame=frame;
    if (finished && state.player_auto_remove) state.player_visible=false;
}

void original_presentation_draw_content(float width,float height)
{
    float movie_width=width,movie_height=width*9.0f/16.0f;
    if (movie_height>height) { movie_height=height;movie_width=height*16.0f/9.0f; }
    float movie_x=floorf((width-movie_width)*.5f),movie_y=floorf((height-movie_height)*.5f);
    if (state.fullscreen_visible) media_draw(MEDIA_PLAYER,movie_x,movie_y,movie_width,movie_height);
    if (!*state.image) return;
    float scale=movie_width/1920.f;
    float w=movie_width,h=movie_height,cy=movie_y+movie_height*.5f;
    bool movie=movie_material(state.image);
    if (state.comic_mode) {
        if ((movie && comic_movie && comic_movie->panel) || strstr(state.image,"/T_EVENT_020_00")) {
            /* ScaleBox_34, centred at (960,590), 1600 x 600, fit by height. */
            h=600*scale;
            w=h*(movie ? 1320.f/600 : 16.f/9);
            cy+=50*scale;
        } else {
            /* ImageFull under ScaleBox_0 has a 150-unit inset either side. */
            w=1620*scale;h=w*(9.f/16);
        }
    }
    /* MoveComicImage offsets are percentages of the unstretched canvas. */
    if (state.comic_mode) { w*=state.image_scale; h*=state.image_scale; }
    float x=width*.5f-w*.5f+state.image_offset[0]*movie_width*.01f;
    float y=cy-h*.5f+state.image_offset[1]*movie_height*.01f;
    if (movie) {
        if (state.backdrop) original_ui_draw("/Game/Bacchus/EventScript/Event/EVENT_END02/T_EVENT_030_025",x,y,w,h,true);
        if (comic_movie && !preloaded) media_draw(MEDIA_PLAYER,x,y,w,h);
    } else if (palm_key) {
        float t=fminf(1,key_age/280.f);
        float a=t*t*(3-2*t);
        original_ui_key(state.image,width*.5f,cy+8*(1-a),204*(movie_height/225.f)*(.9f+.1f*a),a);
    } else original_ui_draw(state.image,x,y,w,h,true);
}

void original_presentation_draw_dimming(float width,float height)
{
    if (stairs()) return;
    float alpha=fminf(1,fmaxf(0,state.screen_dark));
    if (alpha>0) C2D_DrawRectSolid(0,0,.94f,width,height,C2D_Color32(0,0,0,(uint8_t)(255*alpha)));
}

void original_presentation_draw_overlay(float width,float height)
{
    float alpha=fminf(1,fmaxf(0,state.fade[3]));
    /* The stair clips run above the faded world. The black scene is
     * still needed underneath them until the bar has been positioned. */
    if (stairs()) return;
    if (alpha>0) C2D_DrawRectSolid(0,0,0.95f,width,height,C2D_Color32(
        (uint8_t)(255*state.fade[0]),(uint8_t)(255*state.fade[1]),(uint8_t)(255*state.fade[2]),(uint8_t)(255*alpha)));
    if (state.ui_visible&PRESENT_UI_BLACK_BELT) {
        float belt=height*0.1f;
        C2D_DrawRectSolid(0,0,0.94f,width,belt,C2D_Color32(0,0,0,255));
        C2D_DrawRectSolid(0,height-belt,0.94f,width,belt,C2D_Color32(0,0,0,255));
    }
}
