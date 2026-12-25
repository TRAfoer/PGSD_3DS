#include "original_outlines.h"
#include "original_outline_shader.h"
#include "original_glow.h"
#include "original_search.h"
#include "original_scene.h"
#include "audio.h"
#include <citro2d.h>
#include <math.h>
#include <string.h>
#include <zlib.h>

typedef struct {
    char magic[8];
    u32 count,placement_crc,data_crc;
    SearchTrace trace;
} Header;

typedef struct {
    u32 slots[16],sizes[16],*normals;
    float *verts;
    u16 *indices;
    C3D_BufInfo buffer;
    C3D_Tex mask;
    float seed;
    GlowStyle glow;
} Overlay;

static Header header;
static SearchPoint points[SEARCH_LIMIT];
static Overlay geometry[SEARCH_LIMIT];
static SearchState search={.focused=-1};
static int offers[SEARCH_LIMIT];
static shaderProgram_s shader;
static DVLB_s *binary;
static C3D_AttrInfo attrs;
static bool program;
static int view_id,colour_id,spread_id;
static unsigned draws,triangles,visible;
static bool probe_valid;
static u32 probe_candidates,probe_visible;
static float probe_eye[3],probe_target[3];
extern void debug_log(const char *fmt,...);

void original_outlines_close(void)
{
    for (unsigned i=0;i<SEARCH_LIMIT;++i) {
        Overlay *g=&geometry[i];
        if (g->mask.data) C3D_TexDelete(&g->mask);
        if (g->verts) linearFree(g->verts);
        if (g->indices) linearFree(g->indices);
        if (g->normals) linearFree(g->normals);
    }
    if (program) shaderProgramFree(&shader);
    if (binary) DVLB_Free(binary);
    binary=NULL;
    program=false;
    memset(geometry,0,sizeof geometry);
    header=(Header){0};
    search=(SearchState){.focused=-1};
}

static bool read_part(FILE *file,void *to,unsigned bytes,u32 *crc)
{
    if (fread(to,1,bytes,file)!=bytes) return false;
    *crc=crc32(*crc,to,bytes);
    return true;
}

static bool load(FILE *file,unsigned instances,u32 placement_crc)
{
    u32 crc=0;
    if (!file || fread(&header,sizeof header,1,file)!=1 || memcmp(header.magic,"PGOUT002",8) ||
        !header.count || header.count>SEARCH_LIMIT || header.placement_crc!=placement_crc ||
        !(header.trace.length>0 && header.trace.length<=2 && header.trace.radius>=0 && header.trace.radius<1))
        return false;
    unsigned total=0;
    for (unsigned i=0;i<header.count;++i) {
        SearchPoint *p=&points[i];
        Overlay *g=&geometry[i];
        if (!read_part(file,p,sizeof *p,&crc) || !p->vertices || p->vertices>65535 ||
            !p->indices || p->indices>196605 || p->indices%3 || p->variant>GLOW_MIRROR ||
            !p->slots || p->slots>16 || p->name[23] || p->flags>31 ||
            !p->normals || p->normals>65535 ||
            !read_part(file,g->slots,p->slots*4,&crc) ||
            !read_part(file,g->sizes,p->slots*4,&crc)) return false;
        unsigned count=0;
        for (unsigned j=0;j<p->slots;++j) {
            if (g->slots[j]>=instances || !g->sizes[j] || g->sizes[j]>p->normals) return false;
            count+=g->sizes[j];
        }
        if (count!=p->normals) return false;
        unsigned vb=p->vertices*6*sizeof(float),ib=p->indices*sizeof(u16);
        total+=vb+ib+count*4;
        if (total>1024*1024) return false;
        g->normals=linearAlloc(count*4);
        if (!g->normals || !read_part(file,g->normals,count*4,&crc)) return false;
        GSPGPU_FlushDataCache(g->normals,count*4);
        g->verts=linearAlloc(vb);
        g->indices=linearAlloc(ib);
        if (!g->verts || !g->indices || !read_part(file,g->verts,vb,&crc) ||
            !read_part(file,g->indices,ib,&crc)) return false;
        for (unsigned j=0;j<p->indices;++j) if (g->indices[j]>=p->vertices) return false;
        BufInfo_Init(&g->buffer);
        if (BufInfo_Add(&g->buffer,g->verts,6*sizeof(float),2,0x10)<0) return false;
        GSPGPU_FlushDataCache(g->verts,vb);
        GSPGPU_FlushDataCache(g->indices,ib);
        if (p->flags&SEARCH_PLANE) {
            if (!C3D_TexInit(&g->mask,128,128,GPU_A8) ||
                !read_part(file,g->mask.data,g->mask.size,&crc)) return false;
            C3D_TexSetFilter(&g->mask,GPU_LINEAR,GPU_LINEAR);
            C3D_TexSetWrap(&g->mask,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
            C3D_TexFlush(&g->mask);
        }
        g->seed=original_glow_seed(p->origin[0],p->origin[1],p->origin[2]);
    }
    if (crc!=header.data_crc || fgetc(file)!=EOF) return false;
    binary=DVLB_ParseFile((u32*)original_outline_shader,sizeof original_outline_shader);
    if (!binary || R_FAILED(shaderProgramInit(&shader))) return false;
    program=true;
    if (R_FAILED(shaderProgramSetVsh(&shader,&binary->DVLE[0]))) return false;
    view_id=shaderInstanceGetUniformLocation(shader.vertexShader,"camera");
    colour_id=shaderInstanceGetUniformLocation(shader.vertexShader,"colour");
    spread_id=shaderInstanceGetUniformLocation(shader.vertexShader,"spread");
    AttrInfo_Init(&attrs);
    AttrInfo_AddLoader(&attrs,0,GPU_FLOAT,3);
    AttrInfo_AddLoader(&attrs,1,GPU_FLOAT,3);
    return view_id>=0 && colour_id>=0 && spread_id>=0;
}

unsigned original_outlines_init(FILE *file,unsigned instances,u32 placement_crc)
{
    if (!load(file,instances,placement_crc)) original_outlines_close();
    return header.count;
}

void original_outlines_begin(u32 seed,bool won,unsigned wins)
{
    for (unsigned i=0;i<SEARCH_LIMIT;++i) offers[i]=-1;
    probe_valid=false;
    original_search_begin(&search,points,header.count,seed,won,wins);
    for (unsigned i=0;i<header.count;++i)
        if (search.assigned&(1u<<i)) debug_log("PGSD hint %s\n",points[i].name);
}

void original_outlines_offers(u32 seed,unsigned count,bool lose)
{
    unsigned candidates[SEARCH_LIMIT],n=0;
    if (lose) { search.assigned=0;return; }
    for (unsigned i=0;i<header.count;++i) {
        unsigned flags=points[i].flags;
        if (flags&SEARCH_FIXED) { offers[i]=4;continue; }
        if (flags&(SEARCH_WIN|SEARCH_EXPLICIT)) continue;
        search.assigned&=~(1u<<i);
        candidates[n++]=i;
    }
    for (unsigned slot=0;slot<count && n;++slot) {
        seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;
        unsigned pick=seed%n,i=candidates[pick];
        candidates[pick]=candidates[--n];
        search.assigned|=1u<<i;
        offers[i]=slot;
        debug_log("PGSD soul spot=%s slot=%u bit=%u\n",points[i].name,slot,1u<<i);
    }
}

int original_outlines_offer(unsigned *spot)
{
    int i=search.focused;
    if (i<0 || (search.inspected&(1u<<i))) return -1;
    *spot=1u<<i;
    return offers[i];
}

void original_outlines_suspend(void)
{
    visible=draws=triangles=0;
    probe_valid=false;
    search.focused=-1;
    memset(search.timing,0,sizeof search.timing);
}

bool original_outlines_focused(void) { return search.focused>=0; }

bool original_outlines_book(void)
{
    return search.focused>=0 && !strcmp(points[search.focused].name,"BookPile");
}

bool original_outlines_fixed(void)
{
    return search.focused>=0 && (points[search.focused].flags&SEARCH_FIXED);
}

unsigned original_outlines_inspected(void) { return search.inspected; }
void original_outlines_restore(unsigned inspected) { search.inspected=inspected&search.assigned; }

bool original_outlines_inspect(void)
{
    int i=original_search_inspect(&search);
    if (i<0) return false;
    debug_log("PGSD inspect %s\n",points[i].name);
    /* Search interactions stay local to this visit. Never award prototype
     * stars or consume the old gift just because the player pressed A. */
    audio_play_named(points[i].flags&SEARCH_WIN ? "/Game/Bacchus/Audio/SE/Book_Open" :
                                                "/Game/Bacchus/Audio/SE/Soul_Interact",AUDIO_EFFECT);
    return true;
}

static void layer(const SearchPoint *p,const Overlay *g,GlowLayer style,float scale,
                  bool halo)
{
    C3D_FVUnifSet(GPU_VERTEX_SHADER,colour_id,style.r,style.g,style.b,style.a);
    C3D_FVUnifSet(GPU_VERTEX_SHADER,spread_id,style.pixels*scale,0,0,0);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,
                   halo ? GPU_ONE : GPU_ONE_MINUS_SRC_ALPHA,GPU_ZERO,GPU_ONE);
    C3D_DrawElements(GPU_TRIANGLES,p->indices,C3D_UNSIGNED_SHORT,g->indices);
    ++draws;
    triangles+=p->indices/3;
}

void original_outlines_prepare(const float eye[3],const float target[3],
                               const bool submitted[],unsigned now)
{
    visible=draws=triangles=0;
    u32 candidates=search.assigned&~search.inspected;
    if (!candidates) { probe_valid=false;return; }
    if (probe_valid && probe_candidates==candidates &&
        !memcmp(eye,probe_eye,sizeof probe_eye) && !memcmp(target,probe_target,sizeof probe_target)) {
        visible=probe_visible;
        goto animate;
    }
    float dir[3],from[3],length=0;
    for (int k=0;k<3;++k) {
        dir[k]=target[k]-eye[k];
        length+=dir[k]*dir[k];
        from[k]=eye[k]+header.trace.offset[k];
    }
    if (length<1e-8f) return;
    length=sqrtf(length);
    for (int k=0;k<3;++k) dir[k]/=length;
    float nearest=header.trace.length+.001f;
    int focus=-1;
    for (unsigned i=0;i<header.count;++i) {
        if (!(candidates&(1u<<i))) continue;
        const SearchPoint *p=&points[i];
        const Overlay *g=&geometry[i];
        for (unsigned j=0;j<p->slots;++j)
            if (submitted[g->slots[j]]) { visible|=1u<<i; break; }
        if (!(visible&(1u<<i))) continue;
        float t=original_search_hit(p,from,dir,&header.trace);
        if (t>=0 && t<nearest && !original_scene_blocked(from,dir,t,g->slots,p->slots)) {
            nearest=t;
            focus=(int)i;
        }
    }
    probe_valid=true;
    probe_visible=visible;
    probe_candidates=candidates;
    memcpy(probe_eye,eye,sizeof probe_eye);
    memcpy(probe_target,target,sizeof probe_target);
    if (original_search_focus(&search,focus,now)) {
        debug_log("PGSD focus %s\n",points[focus].name);
        audio_play_named("/Game/Bacchus/Audio/SE/SearchFocus",AUDIO_EFFECT);
    }
animate:
    for (unsigned i=0;i<header.count;++i) {
        if (!(visible&(1u<<i))) continue;
        const SearchPoint *p=&points[i];
        Overlay *g=&geometry[i];
        float distance=0,age,exit;
        for (int k=0;k<3;++k) {
            float d=p->origin[k]-eye[k];
            distance+=d*d;
        }
        original_search_ages(&search,i,now,&age,&exit);
        g->glow=original_glow(p->variant,now*.001f,age,exit,sqrtf(distance),g->seed);
    }
}

const GlowSurface *original_outlines_surface(unsigned slot,unsigned vertices,const void **normals)
{
    for (unsigned mask=visible;mask;mask&=mask-1) {
        unsigned i=__builtin_ctz(mask);
        const Overlay *g=&geometry[i];
        unsigned offset=0;
        for (unsigned j=0;j<points[i].slots;++j) {
            if (slot==g->slots[j] && vertices==g->sizes[j]) {
                *normals=g->normals+offset;
                return &g->glow.surface;
            }
            offset+=g->sizes[j];
        }
    }
    return NULL;
}

void original_outlines_draw(const C3D_Mtx *vp,float vertical_fov)
{
    if (!visible) return;
    /* The main scene already wrote depth. Neither shell touches it or UI. */
    float scale=2*tanf(.5f*C3D_AngleFromDegrees(vertical_fov))/225.f;
    C3D_BindProgram(&shader);
    C3D_SetAttrInfo(&attrs);
    C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,view_id,vp);
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_COLOR);
    C3D_AlphaTest(false,GPU_ALWAYS,0);
    for (unsigned stage=0;stage<6;++stage) C3D_TexEnvInit(C3D_GetTexEnv(stage));
    C3D_TexEnv *env=C3D_GetTexEnv(0);
    C3D_TexEnvSrc(env,C3D_Both,GPU_PRIMARY_COLOR,GPU_TEXTURE0,0);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_REPLACE);
    for (unsigned i=0;i<header.count;++i) {
        if (!(visible&(1u<<i))) continue;
        SearchPoint *p=&points[i];
        Overlay *g=&geometry[i];
        GlowStyle glow=g->glow;
        C3D_SetBufInfo(&g->buffer);
        if (p->flags&SEARCH_PLANE) {
            C3D_CullFace(GPU_CULL_NONE);
            C3D_TexBind(0,&g->mask);
            C3D_TexEnvFunc(env,C3D_Alpha,GPU_MODULATE);
            C3D_DirtyTexEnv(env);
            layer(p,g,glow.core,0,false);
        } else {
            C3D_CullFace(GPU_CULL_FRONT_CCW);
            C3D_TexEnvFunc(env,C3D_Alpha,GPU_REPLACE);
            C3D_DirtyTexEnv(env);
            if (glow.halo.a>=1.f/255.f) layer(p,g,glow.halo,scale,true);
            layer(p,g,glow.core,scale,false);
        }
    }
    C3D_CullFace(GPU_CULL_NONE);
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_ALL);
}

void original_outlines_stats(unsigned *calls,unsigned *tris)
{
    *calls=draws;
    *tris=triangles;
}
