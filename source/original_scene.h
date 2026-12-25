#pragma once
#include <stdbool.h>
#include "lounge.h"
#include "scene.h"
#include "original_board.h"
#include "scene_aa.h"
#include <citro3d.h>

bool original_scene_init(void);
void original_scene_close(void);
bool original_scene_available(void);
bool original_scene_lit(void);
float original_scene_bloom(bool match);
/* The wide shot after a key uses the room billboard even as HideSearchFam
 * releases the animated close-up. */
void original_scene_story_camera(bool opening,bool lose,bool seated,bool key_wide);
/* A null score hides the entire BP_Board, including glass and rule icons. */
void original_scene_items(unsigned mask);
void original_scene_prepare(const Walker *walker,const Round *round,const BoardFrame *score,unsigned time_ms,float slider,bool exploring,float dx,float dy);
void original_scene_draw(bool match,const BoardFrame *score,unsigned time_ms,bool right,SceneAA aa);
void original_scene_camera(float eye[3], float target[3]);
bool original_scene_blocked(const float from[3],const float dir[3],float limit,
                            const u32 *ignore,unsigned count);
unsigned original_scene_cabinet(unsigned *full,unsigned *sent);
void original_scene_report(void);
unsigned original_scene_instances(void);
const C3D_Mtx *original_scene_view_projection(void);
const C3D_Mtx *original_scene_board_projection(void);
