#include "media.h"
#include "citro2d.h"
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <zlib.h>

enum { BYTES=128*64*2, FRAMES=3 };
static const char *asset_root;
static unsigned char expected[2][FRAMES][BYTES+BYTES/4];
static atomic_int opened,closed,sync_count;
static atomic_uintptr_t gpu_inflight;
static pthread_mutex_t gate_lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t gate_condition=PTHREAD_COND_INITIALIZER;
static bool gate_requested,gate_entered;
static FILE *gated_file;
static atomic_bool fast_done,replacements_done,close_done;
#ifdef __3DS__
enum { MOVIES=8 };
static unsigned large_created,large_deleted;
#else
enum { MOVIES=4 };
#endif

struct TestThread { pthread_t thread;void (*entry)(void *);void *argument; };
void LightLock_Init(LightLock *m) { assert(!pthread_mutex_init(m,NULL)); }
void LightLock_Lock(LightLock *m) { assert(!pthread_mutex_lock(m)); }
void LightLock_Unlock(LightLock *m) { assert(!pthread_mutex_unlock(m)); }
void LightEvent_Init(LightEvent *e,int type) {
    (void)type;assert(!pthread_mutex_init(&e->mutex,NULL));assert(!pthread_cond_init(&e->condition,NULL));e->signaled=false;
}
void LightEvent_Wait(LightEvent *e) {
    assert(!pthread_mutex_lock(&e->mutex));
    while (!e->signaled) assert(!pthread_cond_wait(&e->condition,&e->mutex));
    e->signaled=false;assert(!pthread_mutex_unlock(&e->mutex));
}
void LightEvent_Signal(LightEvent *e) {
    assert(!pthread_mutex_lock(&e->mutex));e->signaled=true;
    assert(!pthread_cond_signal(&e->condition));assert(!pthread_mutex_unlock(&e->mutex));
}
static void *thread_entry(void *argument) {
    Thread t=argument;t->entry(t->argument);return NULL;
}
Thread threadCreate(void (*entry)(void *),void *argument,unsigned stack,int priority,int core,bool detached) {
    (void)stack;(void)priority;(void)core;assert(!detached);
    Thread t=calloc(1,sizeof(*t));assert(t);t->entry=entry;t->argument=argument;
    assert(!pthread_create(&t->thread,NULL,thread_entry,t));return t;
}
void threadJoin(Thread t,u64 timeout) { (void)timeout;assert(!pthread_join(t->thread,NULL)); }
void threadFree(Thread t) { free(t); }

bool C3D_TexInit(C3D_Tex *t,unsigned width,unsigned height,int format) {
    (void)format;t->data=malloc(width*height*2);t->width=width;t->height=height;return t->data!=NULL;
}
bool C3D_TexInitWithParams(C3D_Tex *t,void *cube,C3D_TexInitParams p) {
    assert(!cube && !p.onVram && p.type==GPU_TEX_2D && p.maxLevel<=1);
#ifdef __3DS__
    if (p.height==512) {
        assert((p.width==1024 && !p.maxLevel) || (p.width==512 && p.maxLevel));
        assert(++large_created<=2); /* No large allocations once the game starts. */
    }
#endif
    unsigned size=p.width*p.height*2;
    t->data=malloc(size+(p.maxLevel ? size/4 : 0));t->width=p.width;t->height=p.height;
    return t->data!=NULL;
}
void C3D_TexSetFilterMipmap(C3D_Tex *t,int mode) { assert(t->data && mode==GPU_LINEAR); }
void C3D_TexSetLodBias(C3D_Tex *t,float bias) { assert(t->data && bias<0); }
void C3D_TexDelete(C3D_Tex *t) {
    assert(atomic_load(&gpu_inflight)!=(uintptr_t)t->data);
#ifdef __3DS__
    if (t->height==512) ++large_deleted;
#endif
    free(t->data);t->data=NULL;
}
void C3D_TexSetFilter(C3D_Tex *t,int a,int b) { (void)t;(void)a;(void)b; }
void C3D_TexSetWrap(C3D_Tex *t,int a,int b) { (void)t;(void)a;(void)b; }
void C3D_TexFlush(C3D_Tex *t) { assert(t->data); }
void C3D_FrameSync(void) { atomic_store(&gpu_inflight,0);atomic_fetch_add(&sync_count,1); }
void C2D_DrawImageAt(C2D_Image image,float x,float y,float z,const void *tint,float sx,float sy) {
    (void)x;(void)y;(void)z;(void)tint;
    assert(sx>0 && sy<0);
    assert(image.subtex->top==45.0f/64 && image.subtex->bottom==0);
    assert(image.subtex->left==0 && image.subtex->right==80.0f/128);
    assert(image.tex && image.tex->data);atomic_store(&gpu_inflight,(uintptr_t)image.tex->data);
}

FILE *media_test_fopen(const char *filename,const char *mode) {
    const char *tail=strrchr(filename,'/');assert(tail);
    char path[1024];assert(snprintf(path,sizeof(path),"%s/%s",asset_root,tail+1)>0);
    FILE *f=fopen(path,mode);if (f) atomic_fetch_add(&opened,1);return f;
}
size_t media_test_fread(void *data,size_t size,size_t count,FILE *file) {
    if (size==1 && count>128) {
        assert(!pthread_mutex_lock(&gate_lock));
        if (gate_requested) {
            gated_file=file;gate_entered=true;assert(!pthread_cond_broadcast(&gate_condition));
            while (gate_requested) assert(!pthread_cond_wait(&gate_condition,&gate_lock));
            gated_file=NULL;
        }
        assert(!pthread_mutex_unlock(&gate_lock));
    }
    return fread(data,size,count,file);
}
int media_test_fclose(FILE *file) {
    assert(!pthread_mutex_lock(&gate_lock));assert(gated_file!=file);
    assert(!pthread_mutex_unlock(&gate_lock));atomic_fetch_add(&closed,1);return fclose(file);
}

typedef struct { char magic[8];u32 width,height,tw,th,count,step,flags,offset; } Header;
typedef struct { u32 offset,size,bytes,crc; } Frame;
static void write_movie(unsigned id,bool corrupt,bool bad_bounds) {
    char path[1024];snprintf(path,sizeof(path),"%s/%016u.m3d",asset_root,id);
    Header h={{0},80,45,128,64,FRAMES,8,0,sizeof(Header)+FRAMES*sizeof(Frame)};
    memcpy(h.magic,"PGMOV001",8);
    if (id==2) {
        memcpy(h.magic,"PGMOV002",8);
        h.width=200;h.flags=3;h.offset+=2*sizeof(u32);
    }
    Frame records[FRAMES];unsigned char *packed[FRAMES];uLongf sizes[FRAMES];u32 offset=h.offset;
    for (unsigned frame=0;frame<FRAMES;++frame) {
        unsigned char pixels[BYTES+BYTES/4];u32 rng=id*999+frame*77+1;
        unsigned bytes=id==2 ? sizeof pixels : BYTES;
        for (unsigned i=0;i<bytes;++i) {rng=rng*1664525+1013904223;pixels[i]=(unsigned char)(rng>>24);}
        if (id<=2) memcpy(expected[id-1][frame],pixels,bytes);
        sizes[frame]=compressBound(bytes);packed[frame]=malloc(sizes[frame]);assert(packed[frame]);
        assert(compress2(packed[frame],&sizes[frame],pixels,bytes,1)==Z_OK);
        records[frame]=(Frame){offset,(u32)sizes[frame],bytes,(u32)crc32(0,pixels,bytes)};
        offset+=(u32)sizes[frame];
    }
    if (corrupt) records[0].crc^=1;
    if (bad_bounds) records[1].offset=UINT32_MAX;
    FILE *f=fopen(path,"wb");assert(f);assert(fwrite(&h,sizeof(h),1,f)==1);
    if (id==2) { u32 window[]={35,128};assert(fwrite(window,sizeof window,1,f)==1); }
    assert(fwrite(records,sizeof(records),1,f)==1);
    for (unsigned i=0;i<FRAMES;++i) {assert(fwrite(packed[i],1,sizes[i],f)==sizes[i]);free(packed[i]);}
    assert(!fclose(f));
}
static void write_catalog(void) {
    char path[1024];snprintf(path,sizeof(path),"%s/catalog.bin",asset_root);FILE *f=fopen(path,"wb");assert(f);
    u32 count=MOVIES;assert(fwrite("PGMED001",1,8,f)==8);assert(fwrite(&count,4,1,f)==1);
    for (unsigned i=0;i<count;++i) {
        char record[248]={0};snprintf(record,24,"%016u",i+1);snprintf(record+24,224,"Test/%c.mp4",'A'+i);
        assert(fwrite(record,sizeof(record),1,f)==1);
    }
    assert(!fclose(f));
}
static void wait_frame(unsigned movie,unsigned frame) {
    bool matched=false;
    for (unsigned i=0;i<2000;++i) {
        media_commit(MEDIA_FAM);C3D_Tex *t=media_texture(MEDIA_FAM);
        if (t && media_frame(MEDIA_FAM)==frame && !memcmp(t->data,expected[movie][frame],movie ? BYTES+BYTES/4 : BYTES)) {matched=true;break;}
        usleep(1000);
    }
    assert(matched);
}
static void set_gate(bool enabled) {
    assert(!pthread_mutex_lock(&gate_lock));gate_requested=enabled;if (enabled) gate_entered=false;
    assert(!pthread_cond_broadcast(&gate_condition));assert(!pthread_mutex_unlock(&gate_lock));
}
static void wait_gate(void) {
    bool entered=false;
    for (unsigned i=0;i<2000;++i) {
        assert(!pthread_mutex_lock(&gate_lock));entered=gate_entered;assert(!pthread_mutex_unlock(&gate_lock));
        if (entered) break;
        usleep(1000);
    }
    assert(entered);
}
#ifdef __3DS__
static void write_portrait(unsigned id) {
    bool mip=id>=7;
    Header h={{0},800,450,mip ? 512u : 1024u,512,1,8,mip ? 3u : 1u,
              sizeof(Header)+2*sizeof(u32)+sizeof(Frame)};
    memcpy(h.magic,"PGMOV002",8);
    u32 bytes=h.tw*h.th*2;
    if (mip) bytes+=bytes/4;
    uLongf size=compressBound(bytes);
    u8 *pixels=malloc(bytes),*packed=malloc(size);
    assert(pixels && packed);memset(pixels,id,bytes);
    assert(compress2(packed,&size,pixels,bytes,1)==Z_OK);
    Frame frame={h.offset,(u32)size,bytes,(u32)crc32(0,pixels,bytes)};
    u32 window[]={10*id,480};
    char path[1024];snprintf(path,sizeof(path),"%s/%016u.m3d",asset_root,id);
    FILE *f=fopen(path,"wb");assert(f);
    assert(fwrite(&h,sizeof h,1,f)==1 && fwrite(window,sizeof window,1,f)==1);
    assert(fwrite(&frame,sizeof frame,1,f)==1 && fwrite(packed,size,1,f)==1);
    assert(!fclose(f));free(packed);free(pixels);
}
static void check_portrait(unsigned id,void *expected_data) {
    C3D_Tex *tex=media_texture(MEDIA_FAM);
    assert(tex && tex->data==expected_data && tex->width==(id>=7 ? 512u : 1024u));
    const u8 *data=tex->data;
    assert(data[0]==id && data[(id>=7 ? 655360 : 1048576)-1]==id);
    float uv[4];media_uv(MEDIA_FAM,uv);
    assert(uv[0]==800.f/tex->width && uv[1]==450.f/512 && uv[2]==-10.f*id/tex->width);
}
static void test_portraits(void) {
    void *buffers[2]={0};
    unsigned old=0;
    const unsigned sequence[]={5,6,7,8,5,7};
    for (unsigned i=0;i<sizeof sequence/sizeof sequence[0];++i) {
        unsigned id=sequence[i];
        char name[]="E.mp4";name[0]='A'+id-1;
        set_gate(true);assert(media_play(MEDIA_FAM,name,false));wait_gate();
        if (old) {
            check_portrait(old,buffers[old>=7]);
            /* Replace again before the first decode can publish. */
            assert(media_play(MEDIA_FAM,id>=7 ? "E.mp4" : "H.mp4",false));
            assert(media_play(MEDIA_FAM,name,false));
            check_portrait(old,buffers[old>=7]);
        }
        set_gate(false);
        for (unsigned n=0;n<2000 && media_frame(MEDIA_FAM)!=0;++n) {
            usleep(1000);media_commit(MEDIA_FAM);
        }
        assert(media_frame(MEDIA_FAM)==0);
        if (!buffers[id>=7]) buffers[id>=7]=media_texture(MEDIA_FAM)->data;
        check_portrait(id,buffers[id>=7]);
        old=id;
    }
    assert(large_created==2 && large_deleted==0);
    puts("PASS: portrait texture reuse, queued replacements and retained atlas windows");
}
#endif
static void *probe(void *unused) {
    (void)unused;
    media_clock(MEDIA_FAM,150);media_commit(MEDIA_FAM);media_draw(MEDIA_FAM,0,0,128,64);
    atomic_store(&fast_done,true);
    for (unsigned i=0;i<12;++i) {
        assert(media_play(MEDIA_FAM,i%2 ? "B.mp4" : "A.mp4",false));
        /* While the reader is blocked, the last uploaded image AND its UVs
         * must survive even a second change to a different atlas window. */
        C3D_Tex *t=media_texture(MEDIA_FAM);
        assert(t && !memcmp(t->data,expected[0][0],BYTES));
        float uv[4];media_uv(MEDIA_FAM,uv);
        assert(uv[0]==80.0f/128 && uv[1]==45.0f/64 && uv[2]==0 && uv[3]==0);
    }
    media_clock(MEDIA_FAM,150);atomic_store(&replacements_done,true);return NULL;
}
static void *close_media(void *unused) { (void)unused;media_close();atomic_store(&close_done,true);return NULL; }

int main(int argc,char **argv) {
    assert(argc==2);asset_root=argv[1];write_catalog();
    write_movie(1,false,false);write_movie(2,false,false);write_movie(3,true,false);write_movie(4,false,true);
    assert(media_init() && media_count()==MOVIES);
#ifdef __3DS__
    assert(large_created==2);
    for (unsigned id=5;id<=8;++id) write_portrait(id);
#endif
    /* Leaving the title must not wait on a blocked video read. The worker
     * still owns the old FILE until that read finishes. */
    set_gate(true);
    assert(media_play(MEDIA_PLAYER,"A.mp4",true));
    wait_gate();
    media_stop_title();
    assert(!media_texture(MEDIA_PLAYER));
    set_gate(false);
    media_stop_title();
    assert(media_play(MEDIA_FAM,"B.mp4",false));
    assert(media_frame(MEDIA_FAM)==0);
    assert(!memcmp(media_texture(MEDIA_FAM)->data,expected[1][0],BYTES+BYTES/4));
    assert(media_play(MEDIA_FAM,"A.mp4",false));wait_frame(0,0);
    float uv[4];media_uv(MEDIA_FAM,uv);
    assert(uv[0]==80.0f/128 && uv[1]==45.0f/64 && uv[2]==0 && uv[3]==0);
    set_gate(true);media_clock(MEDIA_FAM,100);wait_gate();
    pthread_t p;assert(!pthread_create(&p,NULL,probe,NULL));
    for (unsigned i=0;i<200 && !atomic_load(&fast_done);++i) usleep(1000);
    bool responsive=atomic_load(&fast_done);
    for (unsigned i=0;i<1000 && !atomic_load(&replacements_done);++i) usleep(1000);
    bool replaced_without_read=atomic_load(&replacements_done);
    set_gate(false);assert(!pthread_join(p,NULL));assert(responsive && replaced_without_read);
    wait_frame(1,2);assert(atomic_load(&sync_count)>0);
    media_uv(MEDIA_FAM,uv);
    assert(uv[0]==200.0f/128 && uv[1]==45.0f/64 && uv[2]==-35.0f/128 && uv[3]==0);
    int syncs=atomic_load(&sync_count);assert(media_play(MEDIA_FAM,"B.mp4",true));
    assert(atomic_load(&sync_count)==syncs);media_clock(MEDIA_FAM,200);wait_frame(1,0);
    assert(media_play(MEDIA_FAM,"B.mp4",false));media_clock(MEDIA_FAM,999999);wait_frame(1,2);
    assert(!media_play(MEDIA_FAM,"D.mp4",false));wait_frame(1,2);
    assert(media_play(MEDIA_FAM,"C.mp4",false));
    for (unsigned i=0;i<2000 && media_texture(MEDIA_FAM);++i) usleep(1000);
    assert(!media_texture(MEDIA_FAM));assert(!media_play(MEDIA_FAM,"C.mp4",false));
#ifdef __3DS__
    test_portraits();
#endif
    assert(media_play(MEDIA_FAM,"A.mp4",false));wait_frame(0,0);
    set_gate(true);media_clock(MEDIA_FAM,100);wait_gate();C3D_FrameSync();
    assert(!pthread_create(&p,NULL,close_media,NULL));usleep(20000);assert(!atomic_load(&close_done));
    set_gate(false);assert(!pthread_join(p,NULL));assert(atomic_load(&close_done));
    assert(atomic_load(&opened)==atomic_load(&closed));
#ifdef __3DS__
    assert(large_deleted==2);
#endif
    puts("PASS: blocked-read responsiveness, source retirement, exact frames/loop/clamp, CRC/bounds, GPU sync and shutdown");
    return 0;
}
