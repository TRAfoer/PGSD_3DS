#pragma once
#include <stdbool.h>
#include <stdio.h>

#ifdef PGSD_TEXTURE_LZ4
/* Render thread only. The caller already validated the texture dimensions. */
bool texture_blocks_read(FILE *file,void *pixels,unsigned bytes);
#endif
