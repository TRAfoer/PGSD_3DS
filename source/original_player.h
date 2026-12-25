#pragma once
#include <stdbool.h>

bool original_player_init(void);
void original_player_close(void);
void original_player_prepare_choice(bool challenge);
/* Source WB_PlayerAnimation full-canvas UMG image. Call in top C2D pass. */
bool original_player_draw(float width,float height);
enum { HAND_NONE,HAND_WAIT,HAND_YES,HAND_NO };
/* UINT_MAX selects the one-line left caption with no price. */
void original_player_choice(unsigned hand,unsigned elapsed_ms,bool left,unsigned focus_ms,unsigned cost,bool lower);
/* Optional source exposed-widget properties; offsets use native1920x1080 units. */
void original_player_style(bool reverse,bool reverse_only,float x,float y,float reverse_x,float reverse_y);
#ifdef ORIGINAL_PLAYER_TEST
unsigned original_player_counter(unsigned elapsed_ms,unsigned max_frame,bool loop,unsigned interval_us,bool *finished);
#endif
