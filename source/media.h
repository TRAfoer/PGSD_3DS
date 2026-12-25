#pragma once
#include <stdbool.h>
#include <citro3d.h>

enum { MEDIA_FAM, MEDIA_PLAYER, MEDIA_SLOTS };
bool media_init(void);
void media_close(void);
bool media_available(void);
/* Original relative Movie path, or a unique suffix such as T_FAM_CHEERS_A_TYPEA.mp4. */
/* Prime the first HD portrait when first needed in battle. Later frames and clip
 * changes use the worker, retaining the previous 3D portrait until upload. */
bool media_play(unsigned slot, const char *source, bool loop);
/* Call only after the last frame using the title has drained. */
void media_stop_title(void);
void media_stop_portrait(void);
void media_clock(unsigned slot, unsigned elapsed_ms);
void media_draw(unsigned slot, float x, float y, float width, float height);
void media_commit(unsigned slot);
C3D_Tex *media_texture(unsigned slot);
void media_uv(unsigned slot, float bounds[4]);
/* ~0u while waiting for the requested clip's first frame. */
unsigned media_frame(unsigned slot);
unsigned media_count(void);
const char *media_source(unsigned index);
