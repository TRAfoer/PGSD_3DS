#pragma once
#include "asset_root.h"
#include <lz4.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

typedef struct { char id[17]; unsigned first,count; } PortraitClip;
typedef struct { unsigned offset,packed,spans,crc,key; } PortraitPacket;
#include "portrait_packets.h"

/* Packets use byte offsets in the tiled image, including the mip tail.
 * Copy only changed 1 KiB blocks when publishing consecutive frames. */
enum { PORTRAIT_BLOCK=1024, PORTRAIT_CACHE=1024*1024 };
typedef struct { unsigned mask[32]; } PortraitDirty;
static PortraitDirty dirty;

static inline unsigned portrait_publish(void *texture,const unsigned char *src,unsigned bytes,
                                        const PortraitDirty *changes)
{
    unsigned copied=0;
    unsigned blocks=(bytes+PORTRAIT_BLOCK-1)/PORTRAIT_BLOCK;
    for (unsigned i=0;i<blocks;) {
        if (!changes->mask[i/32]) { i=(i/32+1)*32;continue; }
        if (!(changes->mask[i/32]&(1u<<(i%32)))) { ++i;continue; }
        unsigned start=i*PORTRAIT_BLOCK;
        do { ++i; } while (i<blocks && (changes->mask[i/32]&(1u<<(i%32))));
        unsigned end=i*PORTRAIT_BLOCK;
        if (end>bytes) end=bytes;
        memcpy((unsigned char *)texture+start,src+start,end-start);
        copied+=end-start;
    }
    return copied;
}

/* One reader for the Fam slot. The first ever frame is primed before
 * publication. All subsequent reads belong to the media worker. */
static struct {
    FILE *file;
    unsigned char *packed,*work;
    unsigned position;
    unsigned char *cache;
    unsigned begin,end;
    const PortraitPacket *current;
} portraits;

static void portraits_close(void)
{
    if (portraits.file) fclose(portraits.file);
    free(portraits.packed);
    free(portraits.work);
    free(portraits.cache);
    memset(&portraits,0,sizeof portraits);
}

static void portraits_open(void)
{
    portraits.file=fopen(PGSD_PAYLOAD "media/portrait.bin","rb");
    if (!portraits.file) return;
    portraits.packed=malloc(MAX_PACKET);
    portraits.work=malloc(MAX_SPANS);
    if (!portraits.packed || !portraits.work) { portraits_close(); return; }
    /* Optional: fill on the first traversal, never block on a bulk read. */
    portraits.cache=malloc(PORTRAIT_CACHE);
    setvbuf(portraits.file,NULL,_IOFBF,32768);
}

static const PortraitPacket *portrait_find(const char *id,unsigned count)
{
    if (!portraits.file) return NULL;
    for (unsigned i=0;i<sizeof portrait_clips/sizeof *portrait_clips;++i) {
        const PortraitClip *c=portrait_clips+i;
        if (c->count==count && !strcmp(c->id,id)) return portrait_packets+c->first;
    }
    return NULL;
}

static bool portrait_apply(const PortraitPacket *p,unsigned char *dst,unsigned bytes)
{
    if (bytes>1024*1024 || p->packed>MAX_PACKET || p->spans>MAX_SPANS) return false;
    const unsigned char *data=portraits.packed;
    if (portraits.cache && p->offset>=portraits.begin && p->offset<portraits.end &&
        p->packed<=portraits.end-p->offset) {
        data=portraits.cache+(p->offset-portraits.begin);
    } else {
        if (portraits.position!=p->offset && fseek(portraits.file,p->offset,SEEK_SET)) return false;
        portraits.position=~0u;
        if (fread(portraits.packed,1,p->packed,portraits.file)!=p->packed) return false;
        portraits.position=p->offset+p->packed;
        if (portraits.cache && p->offset==portraits.end &&
            portraits.position-portraits.begin<=PORTRAIT_CACHE) {
            memcpy(portraits.cache+(p->offset-portraits.begin),data,p->packed);
            portraits.end=portraits.position;
        }
    }
    if (crc32(0,data,p->packed)!=p->crc ||
        LZ4_decompress_safe((const char *)data,(char *)portraits.work,
                            p->packed,p->spans)!=(int)p->spans) return false;
    if (p->key) { memset(dst,0,bytes);memset(&dirty,255,sizeof dirty); }
    for (unsigned at=0;at<p->spans;) {
        unsigned pos,len;
        if (p->spans-at<8) return false;
        memcpy(&pos,portraits.work+at,4);
        memcpy(&len,portraits.work+at+4,4);
        at+=8;
        if (pos>bytes || len>bytes-pos || len>p->spans-at) return false;
        if (!p->key) for (unsigned i=pos/PORTRAIT_BLOCK;i*PORTRAIT_BLOCK<pos+len;++i)
            dirty.mask[i/32]|=1u<<(i%32);
        memcpy(dst+pos,portraits.work+at,len);
        at+=len;
    }
    return true;
}

/* Seek only as far back as the nearest key. On ordinary playback both
 * blocks are already in GPU texture order, including the mip level. */
static bool portrait_decode(const PortraitPacket *clip,unsigned index,unsigned char *dst,
                            unsigned bytes,const unsigned char *previous)
{
    memset(&dirty,0,sizeof dirty);
    if (portraits.current!=clip) {
        portraits.current=clip;
        portraits.begin=portraits.end=clip->offset;
    }
    unsigned start=index;
    if (!clip[index].key) {
        if (previous) memcpy(dst,previous,bytes);
        else {
            while (start && !clip[start].key) --start;
            if (!clip[start].key) return false;
        }
    }
    for (;start<=index;++start) {
        if (portrait_apply(clip+start,dst,bytes)) continue;
#ifdef PGSD_COMPACT
        /* The compact build has one lossless source. Retry an uncached
         * read on a short read or bad CRC instead of opening a second movie. */
        clearerr(portraits.file);
        portraits.position=~0u;
        portraits.begin=portraits.end=clip[start].offset;
        if (portrait_apply(clip+start,dst,bytes)) continue;
#endif
        return false;
    }
    return true;
}
