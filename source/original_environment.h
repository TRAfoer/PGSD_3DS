#pragma once
#include <stdbool.h>
#include <citro3d.h>

bool original_environment_init(void);
void original_environment_close(void);
/* After the current scene camera is calculated, before any world geometry.
 * Uses original_scene_camera and exact source sublevel visibility commands. */
void original_environment_apply(bool match,unsigned time_ms);
/* Before Citro2D/HUD passes: distance fog belongs to the 3D scene. */
void original_environment_disable(void);
bool original_environment_height_fog(C3D_TexEnv *stage,float *origin);
const char *original_environment_fog_source(void);
