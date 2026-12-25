#ifndef PGSD_SCENE_H
#define PGSD_SCENE_H

#include "round.h"
#include "lounge.h"

/* Native top LCD coordinates, measured from the upper left corner. */
typedef struct { float x, y; } CupAnchor;

bool scene_init(void);
void scene_close(void);

/* Call between C3D_FrameDrawOn(top) and C2D_Prepare(). Clear depth to zero. */
void scene_draw(const Round *r, unsigned phase_ms, unsigned time_ms, CupAnchor anchors[3]);
void scene_lounge(const Walker *w, Spot target, bool gift_taken, unsigned time_ms);

#endif
