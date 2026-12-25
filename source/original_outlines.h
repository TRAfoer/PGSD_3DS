#pragma once
#include <citro3d.h>
#include <stdio.h>
#include "original_glow.h"

/* The caller owns the stream. Older scene packs may have no overlays. */
unsigned original_outlines_init(FILE *file,unsigned instances,u32 placement_crc);
void original_outlines_close(void);
void original_outlines_begin(u32 seed,bool won,unsigned wins);
void original_outlines_offers(u32 seed,unsigned count,bool lose);
int original_outlines_offer(unsigned *spot);
void original_outlines_suspend(void);
bool original_outlines_inspect(void);
bool original_outlines_focused(void);
bool original_outlines_book(void);
bool original_outlines_fixed(void);
unsigned original_outlines_inspected(void);
void original_outlines_restore(unsigned inspected);
void original_outlines_prepare(const float eye[3],const float target[3],const bool submitted[],unsigned now);
const GlowSurface *original_outlines_surface(unsigned slot,unsigned vertices,const void **normals);
void original_outlines_draw(const C3D_Mtx *vp,float vertical_fov);
void original_outlines_stats(unsigned *draws,unsigned *triangles);
