#include "original_sprites.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "original_sprites_shader.h"
#include "sprite_cache.h"
#include "texture_blocks.h"
#include <zlib.h>

enum {
    NONE=0xffffffffu,CACHE=32,PAGE=128,FAM_FRONT=64,FAM_BACK=128,
    MEDIUM=16,WIDE=2,LARGE=3,BORROW=3,SLOTS=CACHE+MEDIUM+WIDE+LARGE+BORROW,
    CHARACTER_BYTES=2*(MEDIUM*256*256+WIDE*512*256+LARGE*512*512)
};
_Static_assert(BORROW*4<MEDIUM,"reserve 256-square slots");
_Static_assert(CHARACTER_BYTES<=4*1024*1024,"Paper2D character cache budget");
typedef struct { char magic[8]; u32 sprites,clips,frames,components,pages,vertices,cache; } Header;
typedef struct { float position[3],uv[2]; } Vertex;
typedef struct { u32 first,count,page,flags; float uv[4]; } SpriteInfo;
typedef struct { char id[24]; u32 type,first,count,units,fps; } Clip;
typedef struct { u32 sprite,run; } Frame;
typedef struct { char id[24]; u32 clip,flags,initial_ms,cached_frame; float matrix[16],colour[4]; } Component;
typedef struct { u32 clip,started; bool override,loop; s8 visible; float offset[3]; } State;
typedef struct { C3D_Tex texture; u32 page,age; bool pinned; } CacheEntry;
typedef struct { unsigned component,sprite; float depth; C3D_Mtx mvp; } Draw;

static Header header;
static SpriteInfo *sprites;
static Clip *clips;
static Frame *frames;
static Component *components;
static State *states;
static Vertex *vertices;
static CacheEntry cache[SLOTS];
static unsigned serial,misses;
static bool ready;
static bool fam_visibility=true;
static C3D_BufInfo buffer;
static C3D_AttrInfo attributes;
static DVLB_s *binary;
static shaderProgram_s shader;
static int camera_id,colour_id;

static FILE *asset(const char *name)
{
    char path[160];
    snprintf(path,sizeof(path),"romfs:/sprites/%s",name);
    FILE *file=fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) {
        snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/sprites/%s",name);
        file=fopen(path,"rb");
    }
#endif
    return file;
}

static unsigned clip_id(const char *id)
{
    if (!id || !*id) return NONE;
    for (unsigned i=0;i<header.clips;++i) if (!strncmp(clips[i].id,id,24)) return i;
    return NONE;
}

static unsigned component_id(const char *id)
{
    if (!id || !*id) return NONE;
    for (unsigned i=0;i<header.components;++i) if (!strncmp(components[i].id,id,24)) return i;
    return NONE;
}

/* One size per pool keeps allocations stable when front/back frames alternate.
 * Pin every bound page until the following frame, including array lookups. */
static CacheEntry *replacement(unsigned width,unsigned height)
{
    unsigned first,count;
    if (width==PAGE && height==PAGE) { first=0;count=CACHE; }
    else if (width==256 && height==256) {
        first=CACHE;count=MEDIUM;
        for (unsigned i=SLOTS-BORROW;i<SLOTS;++i)
            if (cache[i].texture.data) count-=4;
    }
    else if (width==512 && height==256) { first=CACHE+MEDIUM;count=WIDE; }
    else if (width==512 && height==512) {
        first=CACHE+MEDIUM+WIDE;count=LARGE;
        /* Result_B_01 loops three front/back pairs. Each extra large page
         * borrows four unallocated 256-square slots from the high end.
         * Both pools fill from the bottom and shrink only on a full trim.
         * Never discard a live texture or raise the 4 MiB allocation cap. */
        for (unsigned i=0;i<BORROW;++i) {
            if (cache[CACHE+MEDIUM-4*(i+1)].texture.data) break;
            if (!cache[first+count].texture.data && linearSpaceFree()<1536*1024) break;
            ++count;
        }
    }
    else return NULL;
    CacheEntry *oldest=NULL;
    for (unsigned i=first;i<first+count;++i) {
        CacheEntry *e=&cache[i];
        if (e->pinned) continue;
        if (!e->texture.data || e->page==NONE) return e;
        if (!oldest || serial-e->age>serial-oldest->age) oldest=e;
    }
    return oldest;
}

static C3D_Tex *texture_page(unsigned page)
{
    CacheEntry *slot=NULL;
    for (unsigned i=0;i<SLOTS;++i) {
        if (cache[i].page==page && cache[i].texture.data) { slot=&cache[i]; break; }
    }
    if (!slot && page<sizeof small_pages/sizeof *small_pages && small_pages[page].size) {
        slot=replacement(PAGE,PAGE);
        if (!slot || (!slot->texture.data && !C3D_TexInit(&slot->texture,PAGE,PAGE,GPU_RGBA4))) {
            ++misses; return NULL;
        }
        uLongf bytes=PAGE*PAGE*2;
        if (uncompress(slot->texture.data,&bytes,packed_pixels+small_pages[page].offset,
                       small_pages[page].size)!=Z_OK || bytes!=PAGE*PAGE*2) {
            slot->page=NONE; ++misses; return NULL;
        }
    } else if (!slot) {
        char name[48];
        snprintf(name,sizeof(name),"pages/%08u.pgt",page);
        FILE *file=asset(name);
        if (!file) { ++misses; return NULL; }
        u32 dimensions[2];
        if (fread(dimensions,sizeof(dimensions),1,file)==1) slot=replacement(dimensions[0],dimensions[1]);
        if (!slot) { fclose(file);++misses;return NULL; }
        unsigned pixels=dimensions[0]*dimensions[1];
        bool ok=slot->texture.data || C3D_TexInit(&slot->texture,dimensions[0],dimensions[1],GPU_RGBA4);
#ifdef PGSD_TEXTURE_LZ4
        if (ok) ok=texture_blocks_read(file,slot->texture.data,2*pixels);
#else
        if (ok) ok=fread(slot->texture.data,2,pixels,file)==pixels && fgetc(file)==EOF;
#endif
        fclose(file);
        if (!ok) { slot->page=NONE; ++misses; return NULL; }
    }
    if (slot->page!=page) {
        C3D_TexSetFilter(&slot->texture,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(&slot->texture,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        C3D_TexFlush(&slot->texture);
        slot->page=page;
    }
    slot->pinned=true;
    slot->age=serial;
    return &slot->texture;
}

bool original_sprites_init(void)
{
    if (ready) return true;
    FILE *file=asset("sprites.bin");
    if (!file) return false;
    bool ok=fread(&header,sizeof(header),1,file)==1 && !memcmp(header.magic,"PGSPR001",8) &&
        header.sprites && header.sprites<=2048 && header.clips && header.clips<=2048 &&
        header.frames<=16384 && header.components<=128 && header.pages<=2048 &&
        header.vertices<=16384 && header.cache==CACHE;
    if (ok) {
        u64 bytes=(u64)header.sprites*sizeof(SpriteInfo)+(u64)header.clips*sizeof(Clip)+
            (u64)header.frames*sizeof(Frame)+(u64)header.components*(sizeof(Component)+sizeof(State))+
            (u64)header.vertices*sizeof(Vertex)+CACHE*PAGE*PAGE*2u+CHARACTER_BYTES+16384u;
        ok=bytes<=1500000u+4u*1024u*1024u;
    }
    if (ok) {
        sprites=calloc(header.sprites,sizeof(*sprites)); clips=calloc(header.clips,sizeof(*clips));
        frames=calloc(header.frames,sizeof(*frames)); components=calloc(header.components,sizeof(*components));
        states=calloc(header.components,sizeof(*states)); vertices=linearAlloc(header.vertices*sizeof(*vertices));
        ok=sprites && clips && frames && components && states && vertices &&
            fread(sprites,sizeof(*sprites),header.sprites,file)==header.sprites &&
            fread(clips,sizeof(*clips),header.clips,file)==header.clips &&
            fread(frames,sizeof(*frames),header.frames,file)==header.frames &&
            fread(components,sizeof(*components),header.components,file)==header.components &&
            fread(vertices,sizeof(*vertices),header.vertices,file)==header.vertices && fgetc(file)==EOF;
    }
    fclose(file);
    for (unsigned i=0;ok && i<header.sprites;++i)
        ok=sprites[i].first<=header.vertices && sprites[i].count<=header.vertices-sprites[i].first &&
            sprites[i].count%3==0 && sprites[i].page<header.pages;
    for (unsigned i=0;ok && i<header.clips;++i)
        ok=clips[i].id[23]==0 && clips[i].type<=2 && clips[i].first<=header.frames &&
            clips[i].count<=header.frames-clips[i].first && clips[i].fps<=120;
    for (unsigned i=0;ok && i<header.frames;++i) ok=frames[i].sprite<header.sprites && frames[i].run;
    for (unsigned i=0;ok && i<header.components;++i) {
        ok=components[i].clip==NONE || components[i].clip<header.clips;
        states[i].clip=components[i].clip;
    }
    if (!ok) { original_sprites_close(); return false; }
    binary=DVLB_ParseFile((u32*)original_sprites_shader,sizeof(original_sprites_shader));
    if (!binary || R_FAILED(shaderProgramInit(&shader)) ||
        R_FAILED(shaderProgramSetVsh(&shader,&binary->DVLE[0]))) { original_sprites_close(); return false; }
    camera_id=shaderInstanceGetUniformLocation(shader.vertexShader,"camera");
    colour_id=shaderInstanceGetUniformLocation(shader.vertexShader,"colour");
    AttrInfo_Init(&attributes); AttrInfo_AddLoader(&attributes,0,GPU_FLOAT,3); AttrInfo_AddLoader(&attributes,1,GPU_FLOAT,2);
    BufInfo_Init(&buffer);
    ok=BufInfo_Add(&buffer,vertices,sizeof(*vertices),2,0x10)>=0 && camera_id>=0 && colour_id>=0;
    for (unsigned i=0;i<SLOTS;++i) cache[i].page=NONE;
    if (!ok) { original_sprites_close(); return false; }
    /* The visible search loops fit together in the small page cache.
     * Load their pages before the first input tick so SD reads during
     * the first cycle cannot stall the camera or swallow a short press. */
    const unsigned search_loop=1u|4u|8u|16u;
    for (unsigned i=0;i<header.components;++i) {
        const Component *c=&components[i];
        if ((c->flags&search_loop)!=search_loop || (c->flags&(FAM_FRONT|FAM_BACK)) || c->clip>=header.clips) continue;
        const Clip *clip=&clips[c->clip];
        for (unsigned j=0;j<clip->count;++j) {
            const SpriteInfo *sprite=&sprites[frames[clip->first+j].sprite];
            if (sprite->count && !texture_page(sprite->page)) break;
        }
    }
    ready=true;
    return true;
}

bool original_sprites_available(void) { return ready; }
unsigned original_sprites_components(void) { return ready ? header.components : 0; }
unsigned original_sprites_cache_misses(void) { return misses; }
void original_sprites_trim_characters(void)
{
    for (unsigned i=CACHE;i<SLOTS;++i) {
        if (cache[i].texture.data) C3D_TexDelete(&cache[i].texture);
        cache[i]=(CacheEntry){.page=NONE};
    }
}

void original_sprites_begin_frame(void)
{
    ++serial;
    for (unsigned i=0;i<SLOTS;++i) cache[i].pinned=false;
}

/* BP_LPCandle LPLine 1..3. Keep the surviving loops running, and
 * sample PF_FIRE_A_TYPEB_OUT against the sequence clock on the lost life. */
void original_sprites_candles(unsigned lives,unsigned sequence_ms,unsigned now)
{
    if (!ready) return;
    static const char *const ids[]={"0ef674ae21bfc900","3871ff30e781ec3c","f8527f647f1ba57e"};
    const unsigned event=6350, duration=27*1000/24;
    for (unsigned i=0;i<3;++i) {
        unsigned index=component_id(ids[i]);
        if (index>=header.components) continue;
        State *s=&states[index];
        bool lost=i==lives;
        bool out=lost && sequence_ms>=event && sequence_ms<event+duration;
        unsigned clip=out ? clip_id("d66da29b9d72d473") : components[index].clip;
        bool lit=i<lives || (lost && sequence_ms<event);
        *s=(State){.clip=clip,.started=out ? now-(sequence_ms-event) : 0,
                   .override=out,.visible=lit || out ? 1 : -1};
        /* Baked Paper2D Y runs below its pivot. The base of the flame
         * is 6.4 cm below the component and the wick is 5.5 cm high. */
        s->offset[1]=.057f;
    }
}

static unsigned current_sprite(unsigned index,unsigned time_ms)
{
    const State *state=&states[index];
    const Component *component=&components[index];
    if (state->clip>=header.clips) return NONE;
    const Clip *clip=&clips[state->clip];
    if (!clip->count || !clip->units) return NONE;
    if (!state->override && !(component->flags&16))
        return frames[clip->first+(component->cached_frame<clip->count ? component->cached_frame : clip->count-1)].sprite;
    if (!clip->fps) return frames[clip->first].sprite;
    const unsigned ms=state->override ? time_ms-state->started : time_ms+component->initial_ms;
    u64 units=(u64)ms*clip->fps/1000;
    bool loop=state->override ? state->loop : (component->flags&8)!=0;
    if (loop) units%=clip->units;
    else if (units>=clip->units) units=clip->units-1;
    if (!state->override && component->flags&32) units=clip->units-1-units;
    for (unsigned i=0;i<clip->count;++i) {
        const Frame *frame=&frames[clip->first+i];
        if (units<frame->run) return frame->sprite;
        units-=frame->run;
    }
    return NONE;
}

static int far_first(const void *left,const void *right)
{
    const Draw *a=left,*b=right;
    if (a->depth!=b->depth) return a->depth>b->depth ? -1 : 1;
    bool front_a=(components[a->component].flags&FAM_FRONT)!=0;
    bool front_b=(components[b->component].flags&FAM_FRONT)!=0;
    if (front_a!=front_b) return front_a ? 1 : -1;
    return a->component>b->component ? 1 : a->component<b->component ? -1 : 0;
}

void original_sprites_draw(const C3D_Mtx *view_projection,bool match,unsigned time_ms)
{
    if (!ready || !view_projection) return;
    Draw draw[128]; unsigned count=0;
    for (unsigned i=0;i<header.components;++i) {
        const Component *component=&components[i];
        if (!fam_visibility && (component->flags&(FAM_FRONT|FAM_BACK))) continue;
        if (!(component->flags&(match ? 2u : 4u)) || states[i].visible<0 ||
            (!states[i].visible && !states[i].override && !(component->flags&1))) continue;
        unsigned sprite=current_sprite(i,time_ms);
        if (sprite>=header.sprites || !sprites[sprite].count) continue;
        C3D_Mtx model;
        for (unsigned r=0;r<4;++r) {
            const float *v=&component->matrix[r*4];
            model.r[r]=FVec4_New(v[0],v[1],v[2],v[3]);
        }
        for (unsigned r=0;r<3;++r) model.r[r].w+=states[i].offset[r];
        draw[count]=(Draw){.component=i,.sprite=sprite};
        Mtx_Multiply(&draw[count].mvp,view_projection,&model);
        draw[count].depth=draw[count].mvp.r[3].w;
        ++count;
    }
    qsort(draw,count,sizeof(*draw),far_first);
    C3D_BindProgram(&shader); C3D_SetAttrInfo(&attributes); C3D_SetBufInfo(&buffer);
    C3D_CullFace(GPU_CULL_NONE);
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_COLOR);
    C3D_AlphaTest(true,GPU_GREATER,8);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
    for (unsigned i=0;i<6;++i) C3D_TexEnvInit(C3D_GetTexEnv(i));
    C3D_TexEnv *env=C3D_GetTexEnv(0);
    C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,GPU_PRIMARY_COLOR,0);
    C3D_TexEnvFunc(env,C3D_Both,GPU_MODULATE);
    bool doubled=false;
    for (unsigned i=0;i<count;++i) {
        const Draw *item=&draw[i];
        const SpriteInfo *sprite=&sprites[item->sprite];
        C3D_Tex *texture=texture_page(sprite->page);
        if (!texture) continue;
        const float *c=components[item->component].colour;
        /* PICA clamps primary colour before modulation. For the focused glass,
         * keep its tint in range and double the textured RGB in the combiner.
         * Alpha and subsequent sprites must retain their own source values. */
        bool boost=c[0]>1.f || c[1]>1.f || c[2]>1.f;
        if (boost!=doubled) {
            C3D_TexEnvScale(env,C3D_RGB,boost ? GPU_TEVSCALE_2 : GPU_TEVSCALE_1);
            C3D_DirtyTexEnv(env);
            doubled=boost;
        }
        const float scale=boost ? .5f : 1.f;
        /* The original Fam Front material disables depth; Back and ordinary
         * scene sprites retain depth testing. */
        bool front=(components[item->component].flags&FAM_FRONT)!=0;
        C3D_DepthTest(!front,front ? GPU_ALWAYS : GPU_GEQUAL,GPU_WRITE_COLOR);
        C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,camera_id,&item->mvp);
        C3D_FVUnifSet(GPU_VERTEX_SHADER,colour_id,c[0]*scale,c[1]*scale,c[2]*scale,c[3]);
        C3D_TexBind(0,texture);
        C3D_DrawArrays(GPU_TRIANGLES,sprite->first,sprite->count);
    }
    if (doubled) {
        C3D_TexEnvScale(env,C3D_RGB,GPU_TEVSCALE_1);
        C3D_DirtyTexEnv(env);
    }
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_ALL);
    C3D_AlphaTest(false,GPU_ALWAYS,0);
}

bool original_sprites_play(const char *component,const char *clip,bool loop,unsigned now_ms)
{
    if (!ready) return false;
    unsigned target=component_id(component),animation=clip_id(clip);
    if (target>=header.components || animation>=header.clips || clips[animation].type==2) return false;
    states[target]=(State){.clip=animation,.started=now_ms,.override=true,.loop=loop};
    return true;
}

bool original_sprites_set_visible(const char *component,bool visible)
{
    if (!ready) return false;
    unsigned target=component_id(component);
    if (target>=header.components) return false;
    states[target].visible=visible ? 1 : -1;
    return true;
}

bool original_sprites_set_offset(const char *component,float x,float y,float z)
{
    if (!ready || !isfinite(x) || !isfinite(y) || !isfinite(z)) return false;
    unsigned target=component_id(component);
    if (target>=header.components) return false;
    states[target].offset[0]=x;
    states[target].offset[1]=y;
    states[target].offset[2]=z;
    return true;
}

bool original_sprites_set_colour(const char *component,const float rgba[4])
{
    if (!ready || !rgba) return false;
    unsigned target=component_id(component);
    if (target>=header.components) return false;
    for (unsigned i=0;i<4;++i)
        if (!isfinite(rgba[i]) || rgba[i]<0 || rgba[i]>(i==3 ? 1.f : 2.f)) return false;
    memcpy(components[target].colour,rgba,4*sizeof(float));
    return true;
}

void original_sprites_stop(const char *component)
{
    if (!ready) return;
    unsigned target=component_id(component);
    if (target<header.components) states[target]=(State){.clip=components[target].clip};
}

bool original_sprites_play_fam(const char *front_id,const char *back_id,bool loop,unsigned now_ms)
{
    if (!ready) return false;
    unsigned front=clip_id(front_id),back=clip_id(back_id);
    if ((front_id && *front_id && front==NONE) || (back_id && *back_id && back==NONE)) return false;
    for (unsigned i=0;i<header.components;++i) {
        unsigned role=components[i].flags&(FAM_FRONT|FAM_BACK);
        if (!role) continue;
        states[i]=(State){.clip=role&FAM_FRONT ? front : back,.started=now_ms,.override=true,.loop=loop};
    }
    return front!=NONE || back!=NONE;
}

void original_sprites_stop_fam(void)
{
    if (!ready) return;
    for (unsigned i=0;i<header.components;++i)
        if (components[i].flags&(FAM_FRONT|FAM_BACK)) states[i]=(State){.clip=components[i].clip};
}

bool original_sprites_fam_active(void)
{
    if (!ready) return false;
    for (unsigned i=0;i<header.components;++i)
        if (components[i].flags&(FAM_FRONT|FAM_BACK) && states[i].override && states[i].clip<header.clips) return true;
    return false;
}

void original_sprites_fam_visible(bool visible) { fam_visibility=visible; }

bool original_sprites_flipbook(const char *id,unsigned unit,C3D_Tex **texture,float uv[4],float bounds[4])
{
    if (!ready) return false;
    unsigned index=clip_id(id);
    if (index>=header.clips || clips[index].type!=1) return false;
    const Clip *clip=&clips[index];
    for (unsigned i=0;i<clip->count;++i) {
        const Frame *f=&frames[clip->first+i];
        if (unit>=f->run) { unit-=f->run;continue; }
        const SpriteInfo *sprite=&sprites[f->sprite];
        if (!sprite->count) return false;
        const Vertex *v=vertices+sprite->first;
        bounds[0]=bounds[2]=v->position[0];
        bounds[1]=bounds[3]=-v->position[1];
        for (unsigned n=1;n<sprite->count;++n) {
            float x=v[n].position[0],y=-v[n].position[1];
            if (x<bounds[0]) bounds[0]=x;
            if (y<bounds[1]) bounds[1]=y;
            if (x>bounds[2]) bounds[2]=x;
            if (y>bounds[3]) bounds[3]=y;
        }
        memcpy(uv,sprite->uv,sizeof sprite->uv);
        *texture=texture_page(sprite->page);
        return *texture!=NULL;
    }
    return false;
}

unsigned original_sprites_array_frames(const char *id)
{
    if (!ready) return 0;
    unsigned index=clip_id(id);
    return index<header.clips && clips[index].type==2 ? clips[index].count : 0;
}

bool original_sprites_array_frame(const char *id,unsigned frame,C3D_Tex **texture,float uv[4])
{
    if (!ready || !texture || !uv) return false;
    unsigned index=clip_id(id);
    if (index>=header.clips || clips[index].type!=2 || frame>=clips[index].count) return false;
    const SpriteInfo *sprite=&sprites[frames[clips[index].first+frame].sprite];
    *texture=texture_page(sprite->page);
    memcpy(uv,sprite->uv,4*sizeof(float));
    return *texture!=NULL;
}

void original_sprites_close(void)
{
    ready=false;
    fam_visibility=true;
    for (unsigned i=0;i<SLOTS;++i) if (cache[i].texture.data) C3D_TexDelete(&cache[i].texture);
    if (vertices) linearFree(vertices);
    if (shader.vertexShader) shaderProgramFree(&shader);
    if (binary) DVLB_Free(binary);
    free(sprites); free(clips); free(frames); free(components); free(states);
    sprites=NULL; clips=NULL; frames=NULL; components=NULL; states=NULL; vertices=NULL; binary=NULL;
    shader=(shaderProgram_s){0}; header=(Header){0};
    memset(cache,0,sizeof(cache)); serial=misses=0;
}
