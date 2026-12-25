#pragma once
#include "asset_root.h"
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Optional read-only RomFS bundle. Members keep their SD lookup keys.
 * The gallery wall can carry a higher precision RGB8 payload in RomFS. */
typedef struct { char name[32]; uint32_t offset, size; } SceneStreamEntry;
_Static_assert(sizeof(SceneStreamEntry)==40,"Scene stream ABI");

static struct {
    FILE *file;
    SceneStreamEntry *entries;
    uint32_t count, position, end;
} scene_stream;

static void scene_stream_close(void)
{
    if (scene_stream.file) fclose(scene_stream.file);
    free(scene_stream.entries);
    memset(&scene_stream,0,sizeof scene_stream);
}

static bool scene_stream_open(void)
{
    scene_stream_close();
    FILE *f=fopen(PGSD_PAYLOAD "scene-stream.bin","rb");
    if (!f) return false;
    scene_stream.file=f;
    setvbuf(f,NULL,_IOFBF,32768);
    char magic[8];
    uint32_t count;
    if (fread(magic,1,8,f)!=8 || memcmp(magic,"PGSTR001",8) ||
        fread(&count,4,1,f)!=1 || !count || count>1024) goto fail;
    SceneStreamEntry *items=malloc(count*sizeof(*items));
    scene_stream.entries=items;
    if (!items || fread(items,sizeof(*items),count,f)!=count) goto fail;
    uint32_t offset=12+count*sizeof(*items);
    scene_stream.position=offset;
    for (unsigned i=0;i<count;++i) {
        const SceneStreamEntry *e=&items[i];
        if (e->name[31] || e->offset!=offset || e->size<8 ||
            e->size>0x7fffffffu-offset) goto fail;
        offset+=e->size;
    }
    scene_stream.count=count;
    return true;
fail:
    scene_stream_close();
    return false;
}

/* NULL lets the caller fall back to an individual file. Never seek for
 * consecutive entries, so stdio can reuse its buffered data across files. */
static FILE *scene_stream_find(const char *kind,const char *name)
{
    if (!scene_stream.file || scene_stream.end) return NULL;
    char key[32];
    int n=snprintf(key,sizeof key,"%s%s",kind,name);
    if (n<0 || (size_t)n>=sizeof key) return NULL;
    for (unsigned i=0;i<scene_stream.count;++i) {
        const SceneStreamEntry *e=&scene_stream.entries[i];
        if (strcmp(e->name,key)) continue;
        if (scene_stream.position!=e->offset && fseek(scene_stream.file,e->offset,SEEK_SET)) {
            scene_stream_close();
            return NULL;
        }
        scene_stream.end=e->offset+e->size;
        return scene_stream.file;
    }
    return NULL;
}

/* Call even when parsing failed. For bundle members the indexed boundary
 * replaces the loose-file EOF check. The shared FILE stays open on success. */
static bool scene_stream_finish(FILE *file)
{
    if (!file) return false;
    if (file!=scene_stream.file) {
        bool ok=fgetc(file)==EOF && !ferror(file);
        return fclose(file)==0 && ok;
    }
    if (!scene_stream.end || ferror(file) || ftell(file)!=(long)scene_stream.end) {
        scene_stream_close();
        return false;
    }
    scene_stream.position=scene_stream.end;
    scene_stream.end=0;
    return true;
}
