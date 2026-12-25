#pragma once
#include <stdbool.h>
#include <citro3d.h>

bool original_sprites_init(void);
void original_sprites_close(void);
bool original_sprites_available(void);
/* Call once after C3D_FrameBegin, before any sprite/array texture lookup. */
void original_sprites_begin_frame(void);
void original_sprites_candles(unsigned lives,unsigned sequence_ms,unsigned now);
/* Only between frames, before retrying a video texture allocation. */
void original_sprites_trim_characters(void);
void original_sprites_draw(const C3D_Mtx *view_projection,bool match,unsigned time_ms);
/* IDs are the source package/export SHA1 prefixes in sprite-catalog.json. */
bool original_sprites_play(const char *component_id,const char *clip_id,bool loop,unsigned now_ms);
bool original_sprites_set_visible(const char *component_id,bool visible);
bool original_sprites_set_colour(const char *component_id,const float rgba[4]);
/* Renderer-space translation from the exported component transform, in metres. */
bool original_sprites_set_offset(const char *component_id,float x,float y,float z);
void original_sprites_stop(const char *component_id);
bool original_sprites_play_fam(const char *front_id,const char *back_id,bool loop,unsigned now_ms);
void original_sprites_stop_fam(void);
bool original_sprites_fam_active(void);
/* Presentation visibility overlays source defaults without mutating components. */
void original_sprites_fam_visible(bool visible);
/* Original package SHA1 prefix (16 hex digits). Arrays have no intrinsic FPS. */
bool original_sprites_array_frame(const char *id,unsigned frame,C3D_Tex **texture,float uv[4]);
/* Flipbook units are the source frame counter, including held keyframes.
 * Bounds are measured relative to the uncropped Paper2D pivot. */
bool original_sprites_flipbook(const char *id,unsigned unit,C3D_Tex **texture,float uv[4],float bounds[4]);
unsigned original_sprites_array_frames(const char *id);
unsigned original_sprites_components(void);
unsigned original_sprites_cache_misses(void);
