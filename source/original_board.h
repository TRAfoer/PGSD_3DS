#pragma once
#include <citro3d.h>
#include "round.h"

typedef struct {
    int value,limit;
    float fill,from;
    unsigned changed,age;
} BoardColumn;
typedef struct {
    bool close;
    float tilt;
#ifdef PGSD_BATTLE_TOUCH
    unsigned bottle,bottle_started;
    float bottle_width;
#endif
    BoardColumn column[2]; /* FEMME, YOU */
} BoardFrame;

/* The tubes and upper-screen UMG pass share one read-only score sample. */
void original_board_update(BoardFrame *frame,const Round *score,unsigned now);
#ifdef PGSD_BATTLE_TOUCH
void original_board_bottle(BoardFrame *frame,unsigned id,unsigned now);
#endif
void original_board_draw(const BoardFrame *frame,const C3D_Mtx *vp);
bool original_board_prepare(void);
void original_board_close(void);
