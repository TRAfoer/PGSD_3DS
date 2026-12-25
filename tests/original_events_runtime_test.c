#include "original_events.h"
#include "original_ui.h"
#include "media.h"
#include "audio.h"
#include "original_presentation.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static unsigned voice_id,voice_calls,media_calls;
static float music_volume;
bool audio_play_resource(unsigned id,AudioBus bus) { assert(bus==AUDIO_VOICE); voice_id=id; ++voice_calls;return true; }
void audio_stop_bus(AudioBus bus) { (void)bus; }
void audio_pause_bus(AudioBus bus,bool paused) { (void)bus;(void)paused; }
void audio_set_bus_volume(AudioBus bus,float volume) { assert(bus==AUDIO_MUSIC);music_volume=volume; }
bool audio_play_movie(const char *source) { (void)source;return false; }
bool media_play(unsigned slot,const char *source,bool loop) {
    (void)loop;assert(slot==MEDIA_FAM);assert(!strcmp(source,"Fam/test.mp4"));++media_calls;return true;
}
void media_clock(unsigned slot,unsigned elapsed) { (void)slot;(void)elapsed; }
void media_stop_title(void) {}
void media_draw(unsigned slot,float x,float y,float width,float height) {
    (void)slot;(void)x;(void)y;(void)width;(void)height;
}
bool original_sprites_play_fam(const char *front,const char *back,bool loop,unsigned time_ms) {
    (void)front;(void)back;(void)loop;(void)time_ms;return true;
}
void original_sprites_stop_fam(void) {}
bool original_ui_key(const char *id,float x,float y,float h,float a)
{ (void)id;(void)x;(void)y;(void)h;(void)a;return true; }
bool original_ui_draw(const char *id,float x,float y,float w,float h,bool contain) {
    (void)id;(void)x;(void)y;(void)w;(void)h;(void)contain;return true;
}
bool original_ui_page(const char *id,float x,float y,float w,float h) {
    (void)id;(void)x;(void)y;(void)w;(void)h;return true;
}
bool original_ui_button(unsigned state,float x,float y,float w,float h) {
    (void)state;(void)x;(void)y;(void)w;(void)h;return true;
}
bool original_ui_dialogue(bool second,float x,float y,float w,float h) {
    (void)second;(void)x;(void)y;(void)w;(void)h;return true;
}
bool original_ui_text(const char *text,float x,float y,float w,float px,uint32_t colour) {
    (void)text;(void)x;(void)y;(void)w;(void)px;(void)colour;return true;
}
float original_ui_text_width(const char *text,float px) { return strlen(text)*px; }

int main(void)
{
    assert(original_events_init());
    OriginalEventContext context={.phase=1,.game_level=1,.rng=1234};
    assert(original_events_play_animation("Bacchus.Anim.Test",&context));
    assert(media_calls==1);
    assert(original_events_start("Order",&context));
    original_events_tick(0,false);
    original_events_tick(2199,false);
    assert(voice_calls==0 && !*original_events_text());
    original_events_tick(1,false);
    assert(voice_calls==1 && voice_id==182 && !strcmp(original_events_text(),"source line"));
    original_events_tick(4301,false);
    assert(!original_events_busy() && !*original_events_error() && !*original_events_text());
    assert(original_events_start("Branch",&context));
    original_events_tick(0,false);
    assert(!strcmp(original_events_text(),"first branch"));
    context.phase=3;
    assert(original_events_start("Branch",&context));
    original_events_tick(0,false);
    assert(!strcmp(original_events_text(),"other branch"));
    assert(original_events_start("Manual",&context));
    original_events_tick(0,false);
    original_events_tick(6000,false);
    assert(original_events_busy());
    original_events_tick(0,true);
    assert(!original_events_busy());
    assert(original_events_start("Unknown",&context));
    original_events_tick(0,false);
    assert(!original_events_busy());
    assert(strstr(original_events_error(),"Unsupported command") && strstr(original_events_error(),"UnknownLogic"));
    assert(original_events_start("Fade",&context));
    original_events_tick(0,false);
    original_events_tick(1000,false);
    assert(original_presentation_state()->fade[3]>0.49f && original_presentation_state()->fade[3]<0.51f);
    original_events_tick(1000,false);
    assert(!strcmp(original_events_text(),"after fade"));
    float values[8]={100,0,0,0,1000,0,0,0};
    original_presentation_apply(PRESENT_CAMERA_OFFSET,0,values,"");
    values[3]=70;values[4]=0;
    original_presentation_apply(PRESENT_CAMERA_FOV,0,values,"");
    original_events_tick(500,false);
    assert(original_presentation_state()->camera_offset[0]==50 && original_presentation_state()->camera_fov==70);
    memset(values,0,sizeof(values));values[4]=500;
    original_presentation_apply(PRESENT_BGM_VOLUME,0,values,"");
    original_events_tick(250,false);
    assert(music_volume>0.49f && music_volume<0.51f);
    original_events_tick(250,false);
    assert(music_volume==0);
    assert(original_events_start("Choice",&context));
    original_events_tick(0,false);
    assert(original_events_choice_count()==2 && !strcmp(original_events_choice_text(1),"second option"));
    original_events_tick(5000,true);
    assert(original_events_choice_count()==2);
    assert(original_events_choose(1));
    original_events_tick(0,false);
    assert(!strcmp(original_events_text(),"selected second"));
    assert(original_events_start("OneBased",&context));
    original_events_tick(0,false);
    assert(original_events_choose(0));
    original_events_tick(0,false);
    assert(!strcmp(original_events_text(),"selected first"));
    assert(original_events_start("Signals",&context));
    original_events_tick(0,false);
    assert(original_events_needs_advance());
    original_events_tick(0,true);
    assert(!original_events_signal("other"));
    original_events_tick(5000,true);
    assert(!original_events_waiting_glass() && original_events_signal("test.open"));
    original_events_tick(0,false);
    assert(original_events_waiting_glass() && original_events_main_busy());
    assert(original_events_select_glass() && !original_events_select_glass());
    original_events_tick(0,false);
    assert(!strcmp(original_events_text(),"finished"));
    unsigned calls=voice_calls;
    assert(original_events_start("Sync",&context));
    original_events_tick(0,false);
    assert(voice_calls==calls+1);
    original_events_tick(1000,false);
    assert(voice_calls==calls+1);
    original_events_tick(3301,false);
    assert(!original_events_busy() && voice_calls==calls+1);
    original_events_close();
    puts("PASS: event VM ordering, wait/voice/branches/manual/animation/unknown stop, visual transitions and source choices");
    return 0;
}
