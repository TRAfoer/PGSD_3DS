#include "original_presentation.h"
#include "original_ui.h"
#include "media.h"
#include "audio.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned plays,stops,images,draws,elapsed;
static bool looping;
static char movie[192],still[192];
static float box[4];
static const char video[]="DA_ComicMovie_EV010_090.mp4";
static const char material[]="/Game/Bacchus/Art/UI/Comic/MT_Comic_Movie";
static const char picture[]="/Game/Bacchus/EventScript/Event/EVENT_000/T_EVENT_000_020";

bool media_play(unsigned slot,const char *path,bool loop)
{
    assert(slot==MEDIA_PLAYER);
    snprintf(movie,sizeof movie,"%s",path);
    ++plays;looping=loop;
    return true;
}
void media_stop_title(void) { ++stops; }
void media_clock(unsigned slot,unsigned ms) { assert(slot==MEDIA_PLAYER);elapsed=ms; }
void media_draw(unsigned slot,float x,float y,float w,float h)
{
    assert(slot==MEDIA_PLAYER);
    ++draws;box[0]=x;box[1]=y;box[2]=w;box[3]=h;
}
bool audio_play_movie(const char *source) { (void)source;return false; }
void audio_pause_bus(AudioBus bus,bool pause) { (void)bus;(void)pause; }
void audio_stop_bus(AudioBus bus) { (void)bus; }
void audio_set_bus_volume(AudioBus bus,float volume) { (void)bus;(void)volume; }
static float key_alpha,key_height;
bool original_ui_key(const char *id,float x,float y,float h,float a)
{
    assert(strstr(id,"T_KEY_I_") && x==200 && y>110 && y<135);
    key_alpha=a;key_height=h;return true;
}
bool original_ui_draw(const char *path,float x,float y,float w,float h,bool contain)
{
    ++images;snprintf(still,sizeof still,"%s",path);
    assert(contain);
    box[0]=x;box[1]=y;box[2]=w;box[3]=h;
    return true;
}

int main(int argc,char *argv[])
{
    const float start[8]={1,1},zero[8]={0};
    const OriginalPresentationState *s=original_presentation_state();
    original_presentation_reset();
    if (argc==5) {
        original_presentation_apply(PRESENT_FULLSCREEN,4,zero,argv[1]);
        assert(plays==1 && !strcmp(movie,argv[2]) && looping==!!atoi(argv[3]));
        assert(original_presentation_apply(PRESENT_WAIT_MOVIE,0,zero,"")==strtoul(argv[4],NULL,10));
        return 0;
    }
    original_presentation_apply(PRESENT_COMIC,0,start,"");
    assert(s->comic_mode && !s->world_visible);
    assert(s->dialogue_position[0]==960 && s->dialogue_position[1]==250);
    original_presentation_apply(PRESENT_IMAGE,0,zero,picture);
    original_presentation_draw_content(400,240);
    assert(images==1 && !strcmp(still,picture) && !draws);
    assert(fabsf(box[2]/box[3]-16.f/9)<.001f);
    original_presentation_apply(PRESENT_FADE,4,(float[8]){0,0,0,1},"");
    assert(s->fade[3]==1);
    original_presentation_apply(PRESENT_COMIC,0,zero,"");
    original_presentation_draw_content(400,240);
    assert(s->world_visible && !s->comic_mode && !*s->image && images==1);
    original_presentation_apply(PRESENT_PRELOAD,0,zero,
        "/Game/Bacchus/Art/UI/Comic/Movie/DA_ComicMovie_EV010_090.DA_ComicMovie_EV010_090");
    assert(plays==1 && !strcmp(movie,"Event/T_EVENT_010_090.mp4") && !looping);
    original_presentation_tick(2000);
    assert(!elapsed);
    original_presentation_apply(PRESENT_COMIC,0,start,"");
    original_presentation_apply(PRESENT_IMAGE,0,zero,picture);
    original_presentation_apply(PRESENT_FULLSCREEN,4,zero,video);
    assert(!s->fullscreen_visible && plays==1);
    original_presentation_apply(PRESENT_IMAGE,0,zero,material);
    original_presentation_tick(25);
    original_presentation_draw_content(400,240);
    assert(draws==1 && elapsed==25 && images==1 && !stops);
    assert(fabsf(box[2]/box[3]-1320.f/600)<.001f && fabsf(box[2]-275)<.001f);
    original_presentation_apply(PRESENT_IMAGE,0,zero,picture);
    original_presentation_draw_content(400,240);
    assert(images==2 && draws==1 && stops==1);
    original_presentation_apply(PRESENT_IMAGE_MOVE,0,(float[8]){0,-10},"");
    original_presentation_apply(PRESENT_IMAGE_MOVE,0,(float[8]){0,10,0,0,10000},"");
    original_presentation_tick(5000);
    assert(fabsf(s->image_offset[1])<.001f);
    original_presentation_apply(PRESENT_COMIC,0,zero,"");
    /* Painting scripts start the movie BEFORE StartComic. */
    original_presentation_apply(PRESENT_FULLSCREEN,4,zero,"DA_ComicMovie_SpecialArt020.mp4");
    original_presentation_apply(PRESENT_COMIC,0,start,"");
    original_presentation_apply(PRESENT_IMAGE,0,zero,material);
    original_presentation_apply(PRESENT_DIALOGUE_POSITION,0,(float[8]){50,47.7f},"");
    assert(fabsf(s->dialogue_position[0]-960)<.001f && fabsf(s->dialogue_position[1]-515.16f)<.01f);
    original_presentation_draw_content(400,240);
    assert(draws==2 && looping && !strcmp(movie,"Event/T_SPECIALART_020.mp4"));
    original_presentation_apply(PRESENT_COMIC,0,zero,"");
    original_presentation_draw_content(400,240);
    assert(draws==2 && stops==2 && !s->movie_paused && !*s->image && !*s->fullscreen_movie);
    assert(!s->image_offset[1] && !s->dialogue_position[1]);
    assert(original_presentation_apply(PRESENT_FULLSCREEN,4,(float[8]){0,0,0,0,400},"Event/test.mp4")==400);
    original_presentation_draw_content(400,240);
    assert(s->fullscreen_visible && draws==3 && box[2]==400 && box[3]==225);
    original_presentation_reset();
    original_presentation_draw_content(400,240);
    assert(draws==3 && stops==3 && !s->fullscreen_visible);
    original_presentation_apply(PRESENT_FADE,4,(float[8]){0,0,0,1},"");
    original_presentation_apply(PRESENT_COMIC,0,start,"");
    original_presentation_tick(33);
    assert(s->comic_allow_skip && !s->fade[3]);
    original_presentation_apply(PRESENT_IMAGE,0,zero,"/T_EVENT_040_050");
    original_presentation_apply(PRESENT_IMAGE_MOVE,0,(float[8]){6.2f,10.7f},"");
    original_presentation_draw_content(400,240);
    assert(fabsf(box[2]-337.5f*1.277f)<.01f);
    assert(fabsf(box[0]+box[2]/2-224.8f)<.01f);
    assert(fabsf(box[1]+box[3]/2-143.575f)<.01f);
    original_presentation_apply(PRESENT_IMAGE,0,zero,picture);
    assert(s->image_scale==1 && !s->image_offset[0]);
    original_presentation_effect("noise",true);
    original_presentation_effect("noise",false);
    original_presentation_tick(50);
    assert(s->noise_out==150);
    original_presentation_tick(200);
    assert(!s->noise && !s->noise_out);
    original_presentation_apply(PRESENT_COMIC,0,(float[8]){1,0},"");
    assert(!s->comic_allow_skip);
    original_presentation_reset();
    original_presentation_apply(PRESENT_FULLSCREEN,0,(float[8]){0,0,0,0,2875},"Player/T_PLAYER_BLOODVOMIT_A.mp4");
    original_presentation_apply(PRESENT_CAMERA_OFFSET,16,(float[8]){0,0,0,0,0,-45},"");
    original_presentation_apply(PRESENT_IMAGE,0,zero,"/Game/Bacchus/Art/Prop/Key/T_KEY_I_00_SilverKey");
    original_presentation_draw_content(400,240);
    assert(key_alpha==0 && key_height<204);
    original_presentation_tick(140);
    original_presentation_draw_content(400,240);
    assert(fabsf(key_alpha-.5f)<.001f);
    original_presentation_tick(140);
    original_presentation_draw_content(400,240);
    assert(key_alpha==1 && key_height==204);
    original_presentation_apply(PRESENT_FADE,0,(float[8]){0,0,0,1,350},"");
    original_presentation_apply(PRESENT_HIDE_IMAGE,0,zero,"");
    original_presentation_apply(PRESENT_HIDE_FULLSCREEN,0,zero,"");
    original_presentation_apply(PRESENT_CAMERA_OFFSET,48,zero,"");
    original_presentation_tick(175);
    assert(s->camera_rotation[0]==-45);
    assert(s->fullscreen_visible && *s->image && s->fade[3]==.5f);
    original_presentation_tick(175);
    assert(!s->camera_rotation[0] && !s->fullscreen_visible && !*s->image && s->fade[3]==1);
    original_presentation_apply(PRESENT_FADE,0,(float[8]){1,1,1,0,300},"");
    original_presentation_tick(150);
    assert(s->fade[3]==.5f && !s->fade[0] && !s->fade[1] && !s->fade[2]);
    original_presentation_apply(PRESENT_DARK,0,(float[8]){1,0,0,0,1000},"");
    original_presentation_tick(250);
    assert(s->screen_dark==.25f);
    puts("PASS: palm reveal, deferred layer removal, black fade and timed dimming");
    puts("PASS: stills, comic media, slots, dialogue, movement, end and fullscreen cleanup");
    return 0;
}
