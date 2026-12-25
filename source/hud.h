#pragma once
#include "round.h"
#include "scene.h"
#include "hub.h"

bool hud_init(void);
void hud_close(void);
void hud_single(const Round *r,const Hub *h,const CupAnchor anchors[3],
                bool paused,bool muted,unsigned phase_ms,unsigned time_ms);
