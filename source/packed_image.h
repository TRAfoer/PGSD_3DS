#pragma once
#include <stddef.h>
#include <citro2d.h>

/* tile_rgba4 puts the first source row at storage row th-1. PICA V=0
 * samples that row. Tex3DS requires top >= bottom for an unrotated
 * rectangle, so use negative draw scale to start at V=0 in Citro2D.
 * Only for raw .m3d/.pgi/.pgp payloads, never tex3ds sprite sheets. */
static inline Tex3DS_SubTexture packed_region(unsigned w,unsigned h,unsigned tw,unsigned th)
{
    return (Tex3DS_SubTexture){w,h,0,(float)h/th,(float)w/tw,0};
}

static inline void packed_draw(C2D_Image image,float x,float y,float depth,float sx,float sy)
{
    C2D_DrawImageAt(image,x,y,depth,NULL,sx,-sy);
}
