#pragma once
#include <citro3d.h>
#include "scene_aa.h"

/* Exploration can use a 2x larger viewport on each axis. End resolves it
 * before native post processing and overlays. Focus scenes keep native Z. */
bool original_post_init(void);
void original_post_close(void);
C3D_RenderTarget *original_post_begin(C3D_RenderTarget *top,SceneAA aa);
bool original_post_focus_available(void);
void original_post_invalidate(void);
bool original_post_reuse(bool right,float fstop);
void original_post_capture(bool right,float fstop);
bool original_post_plate_ready(void);
C3D_Tex *original_post_plate(bool capture);
void original_post_background(float bloom,float fstop);
void original_post_end(C3D_RenderTarget *top,float bloom,float radial,float pulse,float shift,int wave,unsigned clock);
void original_post_noise(unsigned ms,float opacity);
void original_post_edges(float vignette,float drink);
