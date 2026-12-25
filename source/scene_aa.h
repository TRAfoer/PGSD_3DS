#pragma once
#include <stdbool.h>

typedef enum { AA_OFF, AA_2X, AA_4X, AA_COUNT } SceneAA;

static inline SceneAA scene_aa_level(SceneAA selected,bool stereo)
{
    return stereo && selected!=AA_OFF ? (SceneAA)(selected-1) : selected;
}
