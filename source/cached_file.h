#pragma once
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#ifdef __3DS__
#include <zlib.h>
#endif

/* Keep header validation and the destination allocation in the original
 * loader. Only replace the backing store for assets embedded by the build. */
typedef struct { char id[20]; unsigned offset,size; } CachedFile;
typedef struct { FILE *file; const unsigned char *data; unsigned size; } AssetInput;

#ifdef __3DS__
static inline AssetInput cached_input(const char *id,const CachedFile *files,unsigned count,
                                      const unsigned char *bytes)
{
    for (unsigned i=0;i<count;++i)
        if (!strcmp(id,files[i].id))
            return (AssetInput){NULL,bytes+files[i].offset,files[i].size};
    return (AssetInput){0};
}
#define CACHED_INPUT(id) cached_input(id,cached_files,sizeof cached_files/sizeof *cached_files,packed_pixels)
#else
#define CACHED_INPUT(id) ((AssetInput){0})
#endif

static inline bool asset_header(AssetInput *input,void *header,size_t size)
{
    if (input->file) return fread(header,size,1,input->file)==1;
    if (size>=input->size) return false;
    memcpy(header,input->data,size);
    input->data+=size;
    input->size-=size;
    return true;
}

static inline bool asset_payload(AssetInput *input,void *dst,size_t size)
{
    if (input->file) return fread(dst,size,1,input->file)==1 && fgetc(input->file)==EOF;
#ifdef __3DS__
    uLongf bytes=size;
    return uncompress(dst,&bytes,input->data,input->size)==Z_OK && bytes==size;
#else
    return false;
#endif
}
