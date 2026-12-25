#include "media.h"
#include "packed_image.h"
#include <3ds.h>
#include <citro2d.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#ifdef PGSD_PORTRAIT_STREAM
#include "portrait_stream.h"
#endif

enum { MAX_MOVIES = 128, MAX_FRAMES = 4096 };
typedef struct { char id[24], source[224]; } MovieRecord;
typedef struct { char magic[8]; u32 width, height, tw, th, count, step, flags, offset; } MovieHeader;
typedef struct { u32 offset, size, bytes, crc; } FrameRecord;
typedef struct {
    FILE *file;
    char filename[24];
    MovieHeader header;
    struct { u32 left,width; } window;
    FrameRecord *frames;
    unsigned target, decoded, front;
#ifdef PGSD_PORTRAIT_STREAM
    const PortraitPacket *clip;
    unsigned queued,bytes;
    PortraitDirty changes[2];
#endif
    bool ready, failed, busy, retired;
    u8 *pixels[2], *packed;
} MovieSource;
typedef struct {
    MovieSource *source;
    unsigned displayed, record;
    bool loop, uploaded;
    C3D_Tex texture;
    Tex3DS_SubTexture subtexture;
    /* The last visible portrait can have a different atlas window. */
    C3D_Tex previous;
    float previous_uv[4];
} Movie;

static MovieRecord *records;
static unsigned record_count;
static Movie movies[MEDIA_SLOTS];
static LightLock guard;
static LightEvent wake;
static Thread reader;
static FILE *pending_close;
static bool running;

/* The two shipped portrait layouts need contiguous linear memory. Reserve
 * them before the sprite cache can fragment it. Movie descriptors borrow
 * these textures, including the last visible portrait during a handoff. */
#ifdef __3DS__
static C3D_Tex fam_wide,fam_mip;
#endif

static bool init_texture(C3D_Tex *tex,unsigned width,unsigned height,bool mip)
{
    if (!C3D_TexInitWithParams(tex,NULL,(C3D_TexInitParams){
            .width=width,.height=height,.maxLevel=mip,.format=GPU_RGBA4,
            .type=GPU_TEX_2D,.onVram=false})) return false;
    C3D_TexSetFilter(tex,GPU_LINEAR,GPU_LINEAR);
    if (mip) {
        C3D_TexSetFilterMipmap(tex,GPU_LINEAR);
        C3D_TexSetLodBias(tex,-.25f);
    }
    C3D_TexSetWrap(tex,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
    return true;
}

static void release_texture(C3D_Tex *tex)
{
    if (!tex->data) return;
#ifdef __3DS__
    if (tex->data==fam_wide.data || tex->data==fam_mip.data) return;
#endif
    C3D_TexDelete(tex);
}

static FILE *open_asset(const char *tail)
{
    char path[320];
    snprintf(path,sizeof(path),"romfs:/media/%s",tail);
    FILE *f = fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!f) {
        snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/media/%s",tail);
        f = fopen(path,"rb");
    }
#endif
    return f;
}

#ifdef PGSD_FULL
#include "movie_checks.h"
#endif

static bool frame_integrity(const FrameRecord *r,const MovieSource *m,unsigned buffer)
{
#ifdef PGSD_FULL
    /* For packets verified at build time, check the much smaller compressed
     * buffer. uncompress() has already checked the output Adler-32. */
    unsigned lo=0,hi=sizeof movie_checks/sizeof *movie_checks;
    while (lo<hi) {
        unsigned mid=(lo+hi)/2;
        if (movie_checks[mid].raw<r->crc) lo=mid+1;
        else hi=mid;
    }
    if (lo<sizeof movie_checks/sizeof *movie_checks && movie_checks[lo].raw==r->crc &&
        crc32(0,m->packed,r->size)==movie_checks[lo].packed) return true;
#endif
    /* Other exports and alternate zlib encodings retain the raw CRC path. */
    return crc32(0,m->pixels[buffer],r->bytes)==r->crc;
}

/* The worker may open a replacement portrait after the main thread has
 * selected it. Validate the actual SD header before using any offsets. */
static bool read_index(MovieSource *m,size_t bytes)
{
    const MovieHeader *h=&m->header;
    if (!m->file) {
        m->file=open_asset(m->filename);
        MovieHeader header;
        unsigned char window[sizeof m->window];
        if (!m->file || fread(&header,sizeof header,1,m->file)!=1 ||
            memcmp(&header,h,sizeof header) || fread(window,sizeof window,1,m->file)!=1 ||
            memcmp(window,&m->window,sizeof window)) return false;
    }
    m->frames=malloc(h->count*sizeof(FrameRecord));
    if (!m->frames || fread(m->frames,sizeof(FrameRecord),h->count,m->file)!=h->count ||
        fseek(m->file,0,SEEK_END)!=0) return false;
    long length=ftell(m->file);
    if (length<0) return false;
    u32 largest=0;
    for (unsigned i=0;i<h->count;++i) {
        const FrameRecord *r=&m->frames[i];
        if (r->bytes!=bytes || !r->size || r->size>compressBound(bytes) ||
            r->offset<h->offset || r->offset>(u32)length || r->size>(u32)length-r->offset)
            return false;
        if (r->size>largest) largest=r->size;
    }
    m->packed=malloc(largest);
    return m->packed!=NULL;
}

static bool decode(MovieSource *m, unsigned frame, unsigned buffer)
{
    if (!m->file) {
        size_t bytes=m->header.tw*m->header.th*2;
        if (m->header.flags==3) bytes+=bytes/4;
        if (!read_index(m,bytes)) return false;
    }
    const FrameRecord *r = &m->frames[frame];
    uLongf size = r->bytes;
#ifdef PGSD_FRAME_PROFILE
    u64 a=svcGetSystemTick();
#endif
    bool ok = fseek(m->file,r->offset,SEEK_SET) == 0 &&
              fread(m->packed,1,r->size,m->file) == r->size;
#ifdef PGSD_FRAME_PROFILE
    u64 b=svcGetSystemTick();
#endif
    if (ok) ok=uncompress(m->pixels[buffer],&size,m->packed,r->size) == Z_OK && size == r->bytes;
#ifdef PGSD_FRAME_PROFILE
    u64 c=svcGetSystemTick();
#endif
    if (ok) ok=frame_integrity(r,m,buffer);
#ifdef PGSD_FRAME_PROFILE
    extern void debug_log(const char *,...);
    debug_log("PGSD decode %u %u %u %u %u\n",(unsigned)size,(unsigned)r->size,
        (unsigned)((b-a)*1000/SYSCLOCK_ARM11),(unsigned)((c-b)*1000/SYSCLOCK_ARM11),
        (unsigned)((svcGetSystemTick()-c)*1000/SYSCLOCK_ARM11));
#endif
    return ok;
}

static void free_source(MovieSource *m)
{
    if (!m) return;
    if (m->file) fclose(m->file);
    free(m->frames);
    free(m->pixels[0]);
    free(m->pixels[1]);
    free(m->packed);
    free(m);
}

#ifdef PGSD_PORTRAIT_STREAM
/* With guard held, reserve the unused buffer. Ordinals stay monotonic over
 * loop boundaries so a predecoded frame zero cannot replace the last pose
 * early. Only the worker writes decoded/front. The consumer drains queued. */
static void read_portrait(MovieSource *m,bool loop)
{
    if (m->failed) { LightLock_Unlock(&guard);return; }
    if (m->decoded!=~0u && m->decoded>m->target+2) {
        m->decoded=~0u;
        m->queued=0;
    }
    if (m->queued==2 || (m->decoded!=~0u &&
        (m->decoded>=m->target+2 || (!loop && m->decoded+1>=m->header.count)))) {
        LightLock_Unlock(&guard);
        return;
    }
    /* Catch up a brief delay in sequence. A real seek starts at a key. */
    unsigned ordinal=m->decoded==~0u ? 0 : m->decoded+1;
    if (ordinal+3<m->target) ordinal=m->target;
    const unsigned buffer=m->front^1u,frame=ordinal%m->header.count;
    const u8 *base=m->decoded!=~0u && m->decoded+1==ordinal ? m->pixels[m->front] : NULL;
    m->busy=true;
    LightLock_Unlock(&guard);
    bool ok=portrait_decode(m->clip,frame,m->pixels[buffer],m->bytes,base);
    LightLock_Lock(&guard);
    m->busy=false;
    bool retired=m->retired;
    if (!retired) {
        if (ok) {
            if (ordinal!=m->decoded+1) m->queued=0;
            m->changes[buffer]=dirty;
            m->decoded=ordinal;
            m->front=buffer;
            ++m->queued;
        } else {
#ifdef PGSD_COMPACT
            m->failed=true;
            const char note[]="PGSD portrait packet failed\n";
            svcOutputDebugString(note,sizeof(note)-1);
#else
            /* The original per-frame stream remains available as a fallback. */
            m->clip=NULL;
            m->decoded=~0u;
            m->queued=0;
            m->target%=m->header.count;
#endif
        }
    }
    LightLock_Unlock(&guard);
    if (retired) free_source(m);
    else LightEvent_Signal(&wake);
}
#endif

static void read_frames(void *unused)
{
    (void)unused;
    while (__atomic_load_n(&running,__ATOMIC_ACQUIRE)) {
        LightEvent_Wait(&wake);
        if (!__atomic_load_n(&running,__ATOMIC_ACQUIRE)) break;
        for (unsigned i=0;i<MEDIA_SLOTS;++i) {
            LightLock_Lock(&guard);
            MovieSource *m=movies[i].source;
#ifdef PGSD_PORTRAIT_STREAM
            if (m && m->clip) {
                read_portrait(m,movies[i].loop);
                continue;
            }
#endif
            if (!m || m->failed || m->target==m->decoded) {
                LightLock_Unlock(&guard);
                continue;
            }
            const unsigned frame=m->target,buffer=m->front^1u;
            m->busy=true;
            LightLock_Unlock(&guard);

            /* Only the worker touches the file/packed buffer. The published
             * front buffer remains immutable while read/inflate/CRC runs. */
            const bool ok=decode(m,frame,buffer);

            LightLock_Lock(&guard);
            m->busy=false;
            const bool retired=m->retired;
            if (!retired) {
                if (ok) { m->decoded=frame;m->front=buffer;m->ready=true; }
                else { m->failed=true;m->ready=false; }
            }
            LightLock_Unlock(&guard);
            /* A replaced source stays alive until its in-flight decode ends. */
            if (retired) free_source(m);
        }
        LightLock_Lock(&guard);
        FILE *old=pending_close;
        pending_close=NULL;
        LightLock_Unlock(&guard);
        if (old) fclose(old);
    }
}

static void clear_movie(Movie *m)
{
    /* Used after the reader has joined; live replacements retire separately. */
    free_source(m->source);
    release_texture(&m->texture);
    release_texture(&m->previous);
    memset(m,0,sizeof(*m));
}

static void source_uv(const MovieSource *s,float bounds[4])
{
    bounds[0]=(float)s->header.width/s->header.tw;
    bounds[1]=(float)s->header.height/s->header.th;
    bounds[2]=-(float)s->window.left/s->header.tw;
    bounds[3]=0;
}

bool media_init(void)
{
    FILE *f = open_asset("catalog.bin");
    if (!f) return false;
    char magic[8];
    u32 count;
    bool ok = fread(magic,1,8,f) == 8 && !memcmp(magic,"PGMED001",8) &&
              fread(&count,4,1,f) == 1 && count && count <= MAX_MOVIES;
    if (ok) {
        records = calloc(count,sizeof(*records));
        ok = records && fread(records,sizeof(*records),count,f) == count;
    }
    fclose(f);
    for (unsigned i=0;ok && i<count;++i)
        ok = memchr(records[i].id,0,sizeof(records[i].id)) &&
             memchr(records[i].source,0,sizeof(records[i].source));
    if (!ok) { free(records); records=NULL; return false; }
    record_count = count;
#ifdef __3DS__
    if (!init_texture(&fam_wide,1024,512,false) || !init_texture(&fam_mip,512,512,true)) {
        media_close();
        return false;
    }
#endif
    LightLock_Init(&guard);
#ifdef PGSD_PORTRAIT_STREAM
    portraits_open();
#ifdef PGSD_COMPACT
    if (!portraits.file) {
        media_close();
        return false;
    }
#endif
#endif
    LightEvent_Init(&wake,RESET_ONESHOT);
    __atomic_store_n(&running,true,__ATOMIC_RELEASE);
    reader = threadCreate(read_frames,NULL,32768,0x32,-2,false);
    if (!reader) { media_close(); return false; }
    return true;
}

bool media_available(void) { return reader && record_count; }
unsigned media_count(void) { return record_count; }
const char *media_source(unsigned index) { return index<record_count ? records[index].source : NULL; }

bool media_play(unsigned slot,const char *source,bool loop)
{
    if (!reader || slot>=MEDIA_SLOTS || !source) return false;
    unsigned index=record_count, found=0;
    size_t length = strlen(source);
    for (unsigned i=0;i<record_count;++i) {
        size_t full = strlen(records[i].source);
        if (full>=length && !strcmp(records[i].source+full-length,source)) {index=i; ++found;}
    }
    if (found != 1) return false;
    LightLock_Lock(&guard);
    Movie *m = &movies[slot];
    if (m->source && m->record==index) {
        m->loop=loop;
        const bool ok=!m->source->failed;
        LightLock_Unlock(&guard);
        return ok;
    }
    LightLock_Unlock(&guard);

    /* Preparation never holds the worker lock. The first battle portrait
     * has no previous frame to keep on screen while the worker catches up. */
    Movie next={.record=index,.loop=loop};
    MovieSource *source_data=calloc(1,sizeof(*source_data));
    if (!source_data) return false;
    next.source=source_data;
    snprintf(source_data->filename,sizeof source_data->filename,"%.16s.m3d",records[index].id);
#ifdef PGSD_FRAME_PROFILE
    u64 opened=svcGetSystemTick();
#endif
    bool deferred=false;
#ifdef PGSD_FULL
    bool known_layout=m->source!=NULL;
#ifdef PGSD_PORTRAIT_STREAM
    known_layout=known_layout || portraits.file!=NULL;
#endif
    if (slot==MEDIA_FAM && known_layout) {
        for (unsigned i=0;i<sizeof portrait_headers/sizeof *portrait_headers;++i) {
            if (strcmp(records[index].id,portrait_headers[i].id)) continue;
            const u8 *p=portrait_headers[i].header;
            memcpy(&source_data->header,p,sizeof(MovieHeader));
            memcpy(&source_data->window,p+sizeof(MovieHeader),sizeof source_data->window);
            deferred=true;
            break;
        }
    }
#endif
    if (!deferred) source_data->file=open_asset(source_data->filename);
    bool ok=deferred || (source_data->file && fread(&source_data->header,sizeof(MovieHeader),1,source_data->file)==1);
    const MovieHeader *h = &source_data->header;
    bool portrait=ok && !memcmp(h->magic,"PGMOV002",8);
    if (!portrait) source_data->window.width=h->width;
    bool mip=portrait && h->flags==3;
    if (portrait) ok=(deferred || fread(&source_data->window,sizeof source_data->window,1,source_data->file)==1) &&
                     (h->flags==1 || (mip && h->tw<=512 && h->tw>=16 && h->th>=16));
    if (ok) ok = (portrait || !memcmp(h->magic,"PGMOV001",8)) && h->width && h->height &&
                 h->width<=(portrait ? 800u : 512u) && source_data->window.width &&
                 source_data->window.width<=h->tw && source_data->window.width<=h->width &&
                 source_data->window.left<=h->width-source_data->window.width &&
                 h->height<=h->th && h->tw<=(portrait ? 1024u : 512u) && h->th<=(portrait ? 512u : 256u) &&
                 h->tw>=8 && h->th>=8 && !(h->tw&(h->tw-1)) && !(h->th&(h->th-1)) &&
                 h->count && h->count<=MAX_FRAMES && h->step && h->step<=120 &&
                 h->offset==sizeof(*h)+(portrait ? sizeof source_data->window : 0)+h->count*sizeof(FrameRecord);
    size_t bytes = ok ? h->tw*h->th*2 : 0;
    if (mip) bytes+=bytes/4;
#ifdef PGSD_PORTRAIT_STREAM
    if (ok && deferred && portrait) {
        source_data->clip=portrait_find(records[index].id,h->count);
#ifdef PGSD_COMPACT
        if (!source_data->clip) ok=false;
#endif
        source_data->bytes=bytes;
    }
#endif
    if (ok && !deferred) ok=read_index(source_data,bytes);
    if (ok) {
        source_data->pixels[0]=malloc(bytes);
        source_data->pixels[1]=malloc(bytes);
        ok=source_data->pixels[0] && source_data->pixels[1];
    }
#ifdef __3DS__
    if (ok && slot==MEDIA_FAM && portrait && h->th==512) {
        if (h->tw==512 && mip) next.texture=fam_mip;
        if (h->tw==1024 && !mip) next.texture=fam_wide;
    }
#endif
    bool borrowed=next.texture.data!=NULL;
#ifdef PGSD_FRAME_PROFILE
    u64 indexed=svcGetSystemTick();
#endif
    if (ok && !borrowed) ok=init_texture(&next.texture,h->tw,h->th,mip);
    if (ok) {
        if (slot==MEDIA_FAM && portrait && !m->source) {
            bool primed=false;
#ifdef PGSD_PORTRAIT_STREAM
            if (source_data->clip) {
                primed=portrait_decode(source_data->clip,0,source_data->pixels[0],bytes,NULL);
#ifdef PGSD_COMPACT
                if (!primed) { clear_movie(&next);return false; }
#else
                if (!primed) source_data->clip=NULL;
#endif
            }
#endif
            if (!primed && !decode(source_data,0,0)) { clear_movie(&next);return false; }
            memcpy(next.texture.data,source_data->pixels[0],bytes);
            C3D_TexFlush(&next.texture);
            next.uploaded=true;
        } else {
            /* A borrowed buffer may still hold the visible frame. Only
             * commit_locked publishes its replacement after decode/CRC. */
            if (!borrowed) {
                memset(next.texture.data,0,bytes);
                C3D_TexFlush(&next.texture);
            }
            source_data->decoded=~0u;
        }
        next.subtexture=packed_region(source_data->window.width,h->height,h->tw,h->th);
    }
    if (!ok) { clear_movie(&next);return false; }

    /* The caller drains the GPU queue before events. FrameSync alone
     * provides VBlank pacing, not a guarantee of texture retirement. */
    if (m->texture.data) C3D_FrameSync();
    LightLock_Lock(&guard);
    Movie previous=*m;
    if (slot==MEDIA_FAM && previous.uploaded) {
        next.previous=previous.texture;
        previous.texture=(C3D_Tex){0};
        source_uv(previous.source,next.previous_uv);
    } else if (previous.previous.data) {
        /* Multiple event changes can occur before a single decode finishes. */
        next.previous=previous.previous;
        previous.previous=(C3D_Tex){0};
        memcpy(next.previous_uv,previous.previous_uv,sizeof next.previous_uv);
    }
    *m=next;
    const bool release=previous.source && !previous.source->busy;
    /* Closing an idle file can block behind other SD requests. Queue one
     * handle only, and reclaim the two large pixel buffers immediately. */
    if (deferred && release && !pending_close) {
        pending_close=previous.source->file;
        previous.source->file=NULL;
    }
    if (previous.source) previous.source->retired=true;
    LightLock_Unlock(&guard);
    if (release) free_source(previous.source);
    release_texture(&previous.texture);
    release_texture(&previous.previous);
#ifdef PGSD_FRAME_PROFILE
    extern void debug_log(const char *,...);
    debug_log("PGSD clip %u %u %u\n",index,(unsigned)((indexed-opened)*1000/SYSCLOCK_ARM11),
              (unsigned)((svcGetSystemTick()-indexed)*1000/SYSCLOCK_ARM11));
#endif
    LightEvent_Signal(&wake);
    return true;
}

static void stop_slot(unsigned slot)
{
    if (!reader) return;
    LightLock_Lock(&guard);
    Movie title=movies[slot];
    movies[slot]=(Movie){0};
    if (title.source && title.source->busy) {
        /* The worker owns the pending read, including its FILE and buffers.
         * It will free them without publishing a frame to the cleared slot. */
        title.source->retired=true;
        title.source=NULL;
    }
    LightLock_Unlock(&guard);
    clear_movie(&title);
}

void media_stop_title(void) { stop_slot(MEDIA_PLAYER); }
void media_stop_portrait(void) { stop_slot(MEDIA_FAM); }

void media_clock(unsigned slot,unsigned elapsed_ms)
{
    if (!reader || slot>=MEDIA_SLOTS) return;
    LightLock_Lock(&guard);
    Movie *m=&movies[slot];
    MovieSource *s=m->source;
    bool changed=false;
    if (s && !s->failed) {
        unsigned frame=(u64)elapsed_ms*120/(1000*s->header.step);
        if (m->loop) {
#ifdef PGSD_PORTRAIT_STREAM
            if (!s->clip)
#endif
            frame%=s->header.count;
        }
        else if (frame>=s->header.count) frame=s->header.count-1;
        changed=s->target!=frame;
        s->target=frame;
    }
    LightLock_Unlock(&guard);
    if (changed) LightEvent_Signal(&wake);
}

unsigned media_frame(unsigned slot)
{
    if (!reader || slot>=MEDIA_SLOTS) return 0;
    LightLock_Lock(&guard);
    unsigned frame=movies[slot].uploaded ? movies[slot].displayed : ~0u;
    LightLock_Unlock(&guard);
    return frame;
}

static void commit_locked(Movie *m)
{
    MovieSource *s=m->source;
#ifdef PGSD_PORTRAIT_STREAM
    if (s && s->clip) {
        if (s->queued && s->target>=s->decoded+1-s->queued) {
            /* If two frames came due in adjacent refreshes, present them
             * in order. Never discard a pose just because IO finished late. */
            unsigned show=s->decoded+1-s->queued;
            unsigned ahead=s->decoded-show;
            unsigned slot=s->front^ahead;
            unsigned frame=show%s->header.count;
            bool sequential=m->uploaded && frame && m->displayed+1==frame && !s->clip[frame].key;
            if (!sequential) memcpy(m->texture.data,s->pixels[slot],s->bytes);
            if (!sequential || portrait_publish(m->texture.data,s->pixels[slot],s->bytes,&s->changes[slot]))
                C3D_TexFlush(&m->texture);
            m->displayed=show%s->header.count;
            m->uploaded=true;
            s->queued=ahead;
            LightEvent_Signal(&wake);
        }
#ifdef PGSD_FRAME_PROFILE
        extern void debug_log(const char *,...);
        debug_log("PGSD pose %u %u %u %u %u\n",m->record,s->target,
                  m->uploaded ? m->displayed : ~0u,s->queued,s->header.count);
#endif
        return;
    }
#endif
    if (s && !s->failed && s->ready) {
        memcpy(m->texture.data,s->pixels[s->front],s->frames[s->decoded].bytes);
        C3D_TexFlush(&m->texture);
        m->displayed=s->decoded;
        m->uploaded=true;
        s->ready=false;
    }
}

void media_draw(unsigned slot,float x,float y,float width,float height)
{
    if (!reader || slot>=MEDIA_SLOTS) return;
    LightLock_Lock(&guard);
    Movie *m=&movies[slot];
    MovieSource *s=m->source;
    const bool draw=s && !s->failed;
    commit_locked(m);
    float sx=draw ? width/s->header.width : 0,sy=draw ? height/s->header.height : 0;
    if (draw) x+=sx*s->window.left;
    C2D_Image image={&m->texture,&m->subtexture};
    LightLock_Unlock(&guard);
    if (draw) packed_draw(image,x,y,0.4f,sx,sy);
}

void media_commit(unsigned slot)
{
    if (!reader || slot>=MEDIA_SLOTS) return;
    LightLock_Lock(&guard);
    Movie *m=&movies[slot];
    commit_locked(m);
    LightLock_Unlock(&guard);
}

C3D_Tex *media_texture(unsigned slot)
{
    if (!reader || slot>=MEDIA_SLOTS) return NULL;
    LightLock_Lock(&guard);
    Movie *m=&movies[slot];
    C3D_Tex *texture=NULL;
    if (m->source && !m->source->failed)
        texture=!m->uploaded && m->previous.data ? &m->previous : &m->texture;
    LightLock_Unlock(&guard);
    return texture;
}

void media_uv(unsigned slot,float bounds[4])
{
    bounds[0]=bounds[1]=1; bounds[2]=bounds[3]=0;
    if (!reader || slot>=MEDIA_SLOTS) return;
    LightLock_Lock(&guard);
    Movie *m=&movies[slot];
    if (!m->uploaded && m->previous.data) memcpy(bounds,m->previous_uv,sizeof m->previous_uv);
    else if (m->source) source_uv(m->source,bounds);
    LightLock_Unlock(&guard);
}

void media_close(void)
{
    __atomic_store_n(&running,false,__ATOMIC_RELEASE);
    if (reader) {
        LightEvent_Signal(&wake);
        threadJoin(reader,U64_MAX);
        threadFree(reader);
        reader=NULL;
    }
    if (pending_close) { fclose(pending_close);pending_close=NULL; }
#ifdef PGSD_PORTRAIT_STREAM
    portraits_close();
#endif
    for (unsigned i=0;i<MEDIA_SLOTS;++i) clear_movie(&movies[i]);
#ifdef __3DS__
    if (fam_wide.data) C3D_TexDelete(&fam_wide);
    if (fam_mip.data) C3D_TexDelete(&fam_mip);
    fam_wide=fam_mip=(C3D_Tex){0};
#endif
    free(records); records=NULL; record_count=0;
}
