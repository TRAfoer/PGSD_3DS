#pragma once
#include <3ds.h>

/* Collect boot times in memory. No SD writes before a title selection. */
void entry_startup(u64 started,u64 scene_start,u64 scene_done);
void entry_movie(int frontend,bool available);
void entry_start(unsigned slot);
bool entry_pending(void);
bool entry_frame_begin(void);
void entry_checkpoint(const char *stage);
/* Flush the first frame in stages for entry diagnostics. */
void entry_split(const char *stage);
void entry_submitted(void);
void entry_end(void);
