#pragma once
#include <stdbool.h>
#include <stdint.h>

enum {
    PRESENT_FADE=1,PRESENT_DARK,PRESENT_CAMERA_OFFSET,PRESENT_CAMERA_FOV,PRESENT_CAMERA_SHAKE,
    PRESENT_IMAGE,PRESENT_HIDE_IMAGE,PRESENT_IMAGE_MOVE,PRESENT_FULLSCREEN,PRESENT_HIDE_FULLSCREEN,
    PRESENT_PLAYER,PRESENT_HIDE_PLAYER,PRESENT_UI,PRESENT_BGM_VOLUME,PRESENT_WAIT_FADE,
    PRESENT_DIALOGUE_POSITION,PRESENT_WORLD,PRESENT_PRELOAD,PRESENT_VIGNETTE,PRESENT_DEPTH_OF_FIELD,
    PRESENT_SUBLEVEL,PRESENT_FAM_VISIBLE,PRESENT_PAUSE_MOVIE,PRESENT_WAIT_MOVIE_TIME,PRESENT_WAIT_MOVIE,
    PRESENT_COMIC,PRESENT_PLAYER_LOCATION,PRESENT_PLAYER_ROTATION,PRESENT_DRUNK_ENABLED,PRESENT_DRUNK_LEVEL
};
enum {
    PRESENT_UI_BOARD=1u<<0,PRESENT_UI_HUD=1u<<1,PRESENT_UI_COIN=1u<<2,
    PRESENT_UI_FRAME=1u<<3,PRESENT_UI_BLACK_BELT=1u<<4,PRESENT_UI_INPUT=1u<<5,
    PRESENT_UI_TUTORIAL=1u<<6,PRESENT_UI_ENDING=1u<<7,PRESENT_UI_GROWTH=1u<<8,
    PRESENT_UI_LEVEL_UP=1u<<9,PRESENT_UI_OVERKILL=1u<<10,PRESENT_UI_TIPS=1u<<11
};
typedef struct {
    bool puke,death_call,noise,backdrop,keys_hidden,fragment_hidden;
    unsigned ghost,glow_ms,noise_out;
    float ghost_x,ghost_y,ghost_size;
    unsigned puke_ms,death_ms,glow;
    float fade[4],screen_dark,camera_offset[3],camera_rotation[3],camera_fov,camera_shake_remaining;
    float camera_shake_duration;
    float image_offset[2],image_scale,dialogue_position[2],vignette,focus_fstop;
    float player_location[3],player_rotation[3];
    uint32_t ui_visible;
    char camera_shake_rig[192],image[192],widget[192],fullscreen_movie[192],player_array[192];
    unsigned player_frame,player_elapsed_ms;
    int player_max_frame;
    bool fullscreen_visible,player_visible,world_visible,fam_visible,player_loop,player_auto_remove,movie_paused;
    bool comic_mode,comic_allow_skip,drunk_enabled;
    unsigned player_transform_revision,drunk_level;
    struct { char name[160]; bool visible; } sublevels[32];
    unsigned sublevel_count;
} OriginalPresentationState;

void original_presentation_puke(bool playing);
void original_presentation_effect(const char *name,bool show);
void original_presentation_reset(void);
void original_presentation_tick(unsigned dt_ms);
float original_camera_return(void);
/* Return milliseconds to wait. Values come from typed original command properties. */
unsigned original_presentation_apply(unsigned operation,unsigned flags,const float values[8],const char *resource);
const OriginalPresentationState *original_presentation_state(void);
/* Source WB_PlayerAnimation timer consumer reports its counter/finish state. */
void original_presentation_player_frame(unsigned frame,bool finished);
/* Inside the intended C2D screen pass. Overlay after all other drawing. */
void original_presentation_draw_content(float width,float height);
void original_presentation_draw_dimming(float width,float height);
void original_presentation_draw_overlay(float width,float height);
