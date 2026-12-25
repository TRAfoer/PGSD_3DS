#pragma once
#include <stdint.h>
#include <stddef.h>

typedef struct { int x,z,w,h,start; float low,high; } OcclusionGrid;
typedef struct { uint16_t prop,wall; } OcclusionPair;
#include "scene_occlusion.inc"

static inline const OcclusionPair *occlusion_lookup(const float eye[3])
{
    for (unsigned i=0;i<sizeof occlusion_grids/sizeof *occlusion_grids;++i) {
        const OcclusionGrid *g=&occlusion_grids[i];
        if (!(eye[1]>=g->low && eye[1]<=g->high)) continue;
        float u=(eye[0]-g->x)*4,v=(eye[2]-g->z)*4;
        if (!(u>=0 && u<g->w && v>=0 && v<g->h)) continue;
        return occlusion_pairs+occlusion_offsets[g->start+(int)v*g->w+(int)u];
    }
    return NULL;
}
