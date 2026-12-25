#include "texture_blocks.h"
#ifdef PGSD_TEXTURE_LZ4
#include <stdint.h>
#include <string.h>
#include <lz4.h>

/* One shared input buffer for the two render-thread loaders. Decode straight
 * into the texture, preserving its original tiled order. */
enum { BLOCK=32768, MAX_BLOCKS=16 };
static unsigned char packed[BLOCK];

bool texture_blocks_read(FILE *file,void *pixels,unsigned bytes)
{
    char magic[4];
    uint16_t lengths[MAX_BLOCKS];
    if (!bytes || bytes>MAX_BLOCKS*BLOCK) return false;
    unsigned count=(bytes+BLOCK-1)/BLOCK;
    if (fread(magic,1,4,file)!=4 || memcmp(magic,"TXB1",4) ||
        fread(lengths,sizeof(*lengths),count,file)!=count) return false;
    unsigned char *dst=pixels;
    for (unsigned i=0;i<count;++i) {
        unsigned size=bytes<BLOCK ? bytes : BLOCK, n=lengths[i];
        if (n>size) return false;
        if (!n) memset(dst,0,size);
        else if (n==size) {
            if (fread(dst,1,n,file)!=n) return false;
        } else if (fread(packed,1,n,file)!=n ||
                   LZ4_decompress_safe((const char *)packed,(char *)dst,n,size)!=(int)size)
            return false;
        dst+=size;
        bytes-=size;
    }
    return fgetc(file)==EOF && !ferror(file);
}
#endif
