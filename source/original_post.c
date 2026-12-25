#include "original_post.h"
#include "water_normal.h"
#include "original_post_shader.h"
#include <citro2d.h>
#include <math.h>
#include <string.h>

/* The GPU sees the top LCD as 240x400. Centre the tiled copy in a POT
 * texture, with whole 8x8 tiles on all sides. The four equally oriented
 * passes then cancel any framebuffer/texture V-axis reversal. */
enum { W=240,H=400,TW=256,TH=512,X=(TW-W)/2,Y=(TH-H)/2 };
enum { SOURCE,BRIGHT,BLUR_X,BLUR_Y };
enum { QUAD_FULL,QUAD_LEFT,QUAD_RIGHT,QUAD_DOWN,QUAD_UP,QUAD_CROP,QUAD_ZOOM,QUAD_FRINGE,QUAD_2X,QUADS };
typedef struct { float x,y,u,v,u2,v2; } Vertex;
typedef struct { C3D_Tex texture; C3D_RenderTarget *target; } Layer;
static Layer layers[4];
static shaderProgram_s shader;
static DVLB_s *binary;
static C3D_AttrInfo attrs;
static C3D_BufInfo buffers;
static Vertex *vertices;
enum { NX=12,NY=20,WAVE_FIRST=4*QUADS,WAVE_COUNT=(NX+1)*2*NY+2*(NY-1) };
static unsigned wave_clock;
static int wave_level=-1;
static bool ready,program;
static C3D_RenderTarget *active;
static C3D_RenderTarget *search_target;
static C3D_Tex search_image;
static SceneAA supersampling;
static bool focused;
static C3D_Tex edge_mask,plate,static_tile;

/* Store the filtered opaque room together with its Z surface. Keeping the
 * same tiled layout avoids a shader pass or a CPU readback on either eye. */
typedef struct { void *color,*depth; float fstop; } Room;
static Room rooms[2];
enum { COLOR_BYTES=W*H*4, DEPTH_BYTES=W*H*2 };

void original_post_invalidate(void)
{
    rooms[0].fstop=rooms[1].fstop=0;
}

static bool cacheable(void)
{
    return active && active->frameBuf.depthBuf && active->frameBuf.depthFmt==GPU_RB_DEPTH16;
}

#define COPY_SURFACE(src,dst,bytes) do { \
    enum { row=GX_BUFFER_DIM((bytes)/H*8/16,0) }; \
    C3D_SyncTextureCopy(src,row,dst,row,bytes,GX_TRANSFER_RAW_COPY(1)|BIT(2)); \
} while (0)

bool original_post_reuse(bool right,float fstop)
{
    Room *r=&rooms[right];
    if (!cacheable() || !(fstop>0) || r->fstop!=fstop) return false;
    COPY_SURFACE(r->color,active->frameBuf.colorBuf,COLOR_BYTES);
    COPY_SURFACE(r->depth,active->frameBuf.depthBuf,DEPTH_BYTES);
    focused=true;
    return true;
}

void original_post_capture(bool right,float fstop)
{
    Room *r=&rooms[right];
    if (!cacheable() || !focused || !r->color) return;
    COPY_SURFACE(active->frameBuf.colorBuf,r->color,COLOR_BYTES);
    COPY_SURFACE(active->frameBuf.depthBuf,r->depth,DEPTH_BYTES);
    r->fstop=fstop;
}
#undef COPY_SURFACE

/* Alpha-only radial falloff in native 8x8 tiled order, shared by all views. */
static void build_edges(void)
{
    if (!C3D_TexInit(&edge_mask,64,32,GPU_A8)) return;
    u8 *alpha=edge_mask.data;
    for (unsigned y=0;y<32;y++) for (unsigned x=0;x<64;x++) {
        unsigned offset=(y/8*8+x/8)*64;
        for (unsigned i=0;i<3;i++) offset+=(((x>>i)&1)+2*((y>>i)&1))<<(2*i);
        float u=(x-31.5f)/31.5f,v=(y-15.5f)/15.5f;
        float r=u*u+.75f*v*v;
        alpha[offset]=(u8)(255*fminf(1.f,.55f*r*r));
    }
    C3D_TexSetFilter(&edge_mask,GPU_LINEAR,GPU_LINEAR);
    C3D_TexSetWrap(&edge_mask,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
    C3D_TexFlush(&edge_mask);
}

/* ShowNoise is a short television cut, including one cut over white.
 * One repeating luminance tile avoids a draw per grain or per scanline. */
void original_post_noise(unsigned ms,float opacity)
{
    if (!static_tile.data) {
        if (!C3D_TexInit(&static_tile,128,128,GPU_L8)) return;
        unsigned seed=7719;
        u8 *d=static_tile.data;
        for (unsigned i=0;i<128*128;i++) {
            seed=1664525u*seed+1013904223u;
            d[i]=32+(seed>>25)+((seed>>17)&63);
        }
        C3D_TexSetWrap(&static_tile,GPU_REPEAT,GPU_REPEAT);
        C3D_TexSetFilter(&static_tile,GPU_NEAREST,GPU_NEAREST);
        C3D_TexFlush(&static_tile);
    }
    float u=((ms/33*47)%128)/128.f,v=((ms/33*83)%128)/128.f;
    Tex3DS_SubTexture rect={400,225,u,v+225.f/128,u+400.f/128,v};
    C2D_ImageTint tint;
    C2D_AlphaImageTint(&tint,opacity);
    C2D_DrawImageAt((C2D_Image){&static_tile,&rect},0,7,.5f,&tint,1,1);
    original_post_edges(.92f*opacity,0);
}

void original_post_edges(float vignette,float drink)
{
    if (edge_mask.data && vignette>0) {
        static const Tex3DS_SubTexture region={64,32,0,1,1,0};
        C2D_ImageTint tint;
        C2D_PlainImageTint(&tint,C2D_Color32(6,0,10,(u8)(255*fminf(.92f,vignette))),1);
        C2D_DrawImageAt((C2D_Image){&edge_mask,&region},0,7,.4f,&tint,400.f/64,225.f/32);
    }
    if (drink>0) C2D_DrawRectSolid(0,7,.4f,400,225,C2D_Color32(255,165,212,(u8)(65*fminf(1,drink))));
}

static void quad(unsigned id,float u,float v,float width,float height)
{
    for (unsigned i=0;i<4;++i) {
        bool right=i&1,up=i&2;
        vertices[id*4+i]=(Vertex){right ? 1 : -1,up ? 1 : -1,
            u+(right ? width : 0),v+(up ? height : 0),
            u+(right ? width : 0),v+(up ? height : 0)};
        if (id==QUAD_FRINGE) {
            Vertex *p=&vertices[id*4+i];
            p->u2=.5f+(p->u-.5f)*.982f;
            p->v2=.5f+(p->v-.5f)*.982f;
        }
    }
}

void original_post_close(void)
{
    for (unsigned i=0;i<2;++i) {
        if (!search_target && rooms[i].color) vramFree(rooms[i].color);
        rooms[i]=(Room){0};
    }
    if (search_target) {
        C3D_RenderTargetDelete(search_target);
        C3D_TexDelete(&search_image);
        plate=(C3D_Tex){0}; /* Non-owning view of search_image. */
    }
    search_target=NULL;
    supersampling=AA_OFF;
    ready=false;
    active=NULL;
    if (plate.data) C3D_TexDelete(&plate);
    memset(&plate,0,sizeof plate);
    if (static_tile.data) C3D_TexDelete(&static_tile);
    memset(&static_tile,0,sizeof static_tile);
    if (edge_mask.data) C3D_TexDelete(&edge_mask);
    memset(&edge_mask,0,sizeof edge_mask);
    for (unsigned i=0;i<4;++i) {
        if (layers[i].target) C3D_RenderTargetDelete(layers[i].target);
        if (layers[i].texture.data) C3D_TexDelete(&layers[i].texture);
    }
    memset(layers,0,sizeof layers);
    if (vertices) linearFree(vertices);
    vertices=NULL;
    if (program) shaderProgramFree(&shader);
    program=false;
    if (binary) DVLB_Free(binary);
    binary=NULL;
}

bool original_post_init(void)
{
    if (ready) return true;
    binary=DVLB_ParseFile((u32*)original_post_shader,sizeof original_post_shader);
    if (!binary || R_FAILED(shaderProgramInit(&shader))) goto fail;
    program=true;
    if (R_FAILED(shaderProgramSetVsh(&shader,&binary->DVLE[0]))) goto fail;
    for (unsigned i=0;i<4;++i) {
        Layer *l=&layers[i];
        unsigned scale=i==SOURCE ? 1 : i==BRIGHT ? 2 : 4;
        if (!C3D_TexInitVRAM(&l->texture,TW/scale,TH/scale,GPU_RGBA8)) goto fail;
        C3D_TexSetFilter(&l->texture,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(&l->texture,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        if (i==SOURCE) continue;
        l->target=C3D_RenderTargetCreateFromTex(&l->texture,GPU_TEXFACE_2D,0,-1);
        if (!l->target) goto fail;
    }
    wave_level=-1;
    vertices=linearAlloc((WAVE_FIRST+WAVE_COUNT)*sizeof(*vertices));
    if (!vertices) goto fail;
    quad(QUAD_FULL,0,0,1,1);
    quad(QUAD_LEFT, -1.f/(TW/2),0,1,1);
    quad(QUAD_RIGHT, 1.f/(TW/2),0,1,1);
    quad(QUAD_DOWN,0,-.65f/(TH/4),1,1);
    quad(QUAD_UP,  0, .65f/(TH/4),1,1);
    quad(QUAD_CROP,(float)X/TW,(float)Y/TH,(float)W/TW,(float)H/TH);
    /* 2x doubles LCD height only. PICA stores the 400 columns on Y. */
    quad(QUAD_2X,(float)X/TW,(TH-H/2)/(2.f*TH),(float)W/TW,H/(2.f*TH));
    quad(QUAD_FRINGE,(float)X/TW,(float)Y/TH,(float)W/TW,(float)H/TH);
    quad(QUAD_ZOOM,(X+.027f*W)/TW,(Y+.027f*H)/TH,.946f*W/TW,.946f*H/TH);
    AttrInfo_Init(&attrs);
    AttrInfo_AddLoader(&attrs,0,GPU_FLOAT,4);
    AttrInfo_AddLoader(&attrs,1,GPU_FLOAT,2);
    BufInfo_Init(&buffers);
    if (BufInfo_Add(&buffers,vertices,sizeof(*vertices),2,0x10)<0) goto fail;
    build_edges();
    /* Search and focused scenes are mutually exclusive. In battle the
     * colour allocation holds two room caches and a 256x512 backdrop. */
    enum { CACHES=2*(COLOR_BYTES+DEPTH_BYTES) };
    _Static_assert(CACHES+TW*TH*4<=2*TW*2*TH*4,"room cache capacity");
    if (C3D_TexInitVRAM(&search_image,2*TW,2*TH,GPU_RGBA8)) {
        C3D_TexSetFilter(&search_image,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(&search_image,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        search_target=C3D_RenderTargetCreateFromTex(&search_image,GPU_TEXFACE_2D,0,GPU_RB_DEPTH16);
        if (search_target) {
            plate=layers[SOURCE].texture;
            plate.data=(u8*)search_image.data+CACHES;
        } else C3D_TexDelete(&search_image);
    }
    for (unsigned i=0;i<2;++i) {
        u8 *base=search_target ?
            (u8*)search_target->frameBuf.colorBuf+i*(COLOR_BYTES+DEPTH_BYTES) :
            vramAlloc(COLOR_BYTES+DEPTH_BYTES);
        if (!base) break;
        rooms[i].color=base;
        rooms[i].depth=base+COLOR_BYTES;
    }
    ready=true;
    return true;
fail:
    original_post_close();
    return false;
}

C3D_RenderTarget *original_post_begin(C3D_RenderTarget *top,SceneAA aa)
{
    active=NULL;
    focused=false;
    if (ready && top && top->frameBuf.width==W && top->frameBuf.height==H &&
        top->frameBuf.colorFmt==GPU_RB_RGBA8 && !top->frameBuf.block32) active=top;
    supersampling=active && search_target ? aa : AA_OFF;
    if (supersampling) {
        original_post_invalidate();
        return search_target;
    }
    return top;
}

static void reset_tev(void)
{
    for (unsigned i=0;i<6;++i) C3D_TexEnvInit(C3D_GetTexEnv(i));
}

static void bright_pass(void)
{
    /* A soft threshold in the already tone-mapped RGB8 buffer. Use
     * (R+2G+B)/4 so a saturated red channel alone cannot light up skin.
     * The ramp from 220 to 236 isolates the pale cabinet backlights. */
    reset_tev();
    C3D_TexEnv *env=C3D_GetTexEnv(0);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE0,GPU_TEXTURE0,GPU_CONSTANT);
    C3D_TexEnvOpRgb(env,GPU_TEVOP_RGB_SRC_R,GPU_TEVOP_RGB_SRC_B,GPU_TEVOP_RGB_SRC_COLOR);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_INTERPOLATE);
    C3D_TexEnvColor(env,0xff808080);
    C3D_TexEnvSrc(env,C3D_Alpha,GPU_CONSTANT,0,0);
    env=C3D_GetTexEnv(1);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_TEXTURE0,GPU_CONSTANT);
    C3D_TexEnvOpRgb(env,GPU_TEVOP_RGB_SRC_COLOR,GPU_TEVOP_RGB_SRC_G,GPU_TEVOP_RGB_SRC_COLOR);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_INTERPOLATE);
    C3D_TexEnvColor(env,0xff808080);
    env=C3D_GetTexEnv(2);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_SUBTRACT);
    C3D_TexEnvColor(env,0xffdcdcdc);
    C3D_TexEnvScale(env,C3D_RGB,GPU_TEVSCALE_4);
    env=C3D_GetTexEnv(3);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_TEXTURE0,0);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_MODULATE);
    C3D_TexEnvScale(env,C3D_RGB,GPU_TEVSCALE_4);
    C3D_TexBind(0,&layers[SOURCE].texture);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
    C3D_DrawArrays(GPU_TRIANGLE_STRIP,QUAD_FULL*4,4);
}

static void blur(unsigned dest,unsigned src,unsigned first)
{
    C3D_FrameDrawOn(layers[dest].target);
    C3D_TexBind(0,&layers[src].texture);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
    C3D_DrawArrays(GPU_TRIANGLE_STRIP,first*4,4);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_CONSTANT_COLOR,GPU_ONE_MINUS_CONSTANT_COLOR,GPU_ZERO,GPU_ONE);
    C3D_DrawArrays(GPU_TRIANGLE_STRIP,(first+1)*4,4);
}

static void composite(C3D_RenderTarget *top,float bloom,float fstop,float radial)
{
    /* A raw copy preserves the top target and its original depth for
     * subsequent world-space text/board draws. GX widths and gaps count
     * 16-byte units, and one tiled row spans 8 scanlines. TextureCopy
     * also requires bit 2 when skipping the destination row padding. */
    enum { ROW=W*8*4/16,GAP=(TW-W)*8*4/16 };
    u32 *image=(u32*)layers[SOURCE].texture.data+Y*TW+X*8;
    C3D_SyncTextureCopy(top->frameBuf.colorBuf,GX_BUFFER_DIM(ROW,0),image,
                        GX_BUFFER_DIM(ROW,GAP),W*H*4,GX_TRANSFER_RAW_COPY(1)|BIT(2));
    C3D_RenderTarget *bright=layers[BRIGHT].target;
    C3D_RenderTargetClear(bright,C3D_CLEAR_COLOR,0,0);
    C3D_FrameDrawOn(bright);
    C3D_BindProgram(&shader);
    C3D_SetAttrInfo(&attrs);
    C3D_SetBufInfo(&buffers);
    C3D_FogGasMode(GPU_NO_FOG,GPU_PLAIN_DENSITY,false);
    C3D_CullFace(GPU_CULL_NONE);
    C3D_DepthTest(false,GPU_ALWAYS,GPU_WRITE_COLOR);
    C3D_AlphaTest(false,GPU_ALWAYS,0);
    C3D_SetScissor(GPU_SCISSOR_NORMAL,X/2,Y/2,(X+W)/2,(Y+H)/2);
    if (fstop>0 || radial>0) {
        /* Preserve coloured midtones here. The window highlights have
         * already been tone-mapped before reaching the LCD buffer. */
        reset_tev();
        C3D_TexEnvSrc(C3D_GetTexEnv(0),C3D_Both,GPU_TEXTURE0,0,0);
        C3D_TexBind(0,&layers[SOURCE].texture);
        C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
        C3D_DrawArrays(GPU_TRIANGLE_STRIP,QUAD_FULL*4,4);
    } else bright_pass();
    reset_tev();
    C3D_TexEnvSrc(C3D_GetTexEnv(0),C3D_Both,GPU_TEXTURE0,0,0);
    C3D_SetScissor(GPU_SCISSOR_DISABLE,0,0,TW/4,TH/4);
    C3D_BlendingColor(0xff808080);
    blur(BLUR_X,BRIGHT,QUAD_LEFT);
    blur(BLUR_Y,BLUR_X,QUAD_DOWN);
    C3D_FrameDrawOn(top);
    C3D_TexBind(0,&layers[BLUR_Y].texture);
    C3D_SetScissor(GPU_SCISSOR_NORMAL,8,0,233,H);
    bool soften=fstop>0 || radial>0;
    if (fstop>0) {
        /* Backlit cabinet. Use the search-independent battle rig gain
         * only on the defocused layer, before any foreground alpha. */
        /* Mix half and quarter resolution samples so the shelf dividers
         * remain legible. Both surfaces have the same tiled orientation. */
        C3D_TexBind(1,&layers[BRIGHT].texture);
        C3D_TexEnv *env=C3D_GetTexEnv(0);
        C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE1,GPU_TEXTURE0,GPU_CONSTANT);
        C3D_TexEnvFunc(env,C3D_RGB,GPU_INTERPOLATE);
        C3D_TexEnvColor(env,0xff686868);
        env=C3D_GetTexEnv(1);
        C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
        C3D_TexEnvFunc(env,C3D_RGB,GPU_SUBTRACT);
        C3D_TexEnvColor(env,0xff090509);
        env=C3D_GetTexEnv(2);
        C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
        C3D_TexEnvFunc(env,C3D_RGB,GPU_MODULATE);
        unsigned boost=128+(unsigned)(fminf(bloom,.30f)*410);
        C3D_TexEnvColor(env,C2D_Color32(boost,102,boost,255));
        C3D_TexEnvScale(env,C3D_RGB,GPU_TEVSCALE_2);
    }
    float amount=fstop>0 ? fminf(.95f,.422f/fstop) : radial>0 ? radial*.5f : bloom;
    const u32 gain=amount>=1 ? 255 : (u32)(amount*255+.5f);
    C3D_BlendingColor(0xff000000|gain*0x010101);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_CONSTANT_COLOR,
                   soften ? GPU_ONE_MINUS_CONSTANT_COLOR : GPU_ONE,GPU_ZERO,GPU_ONE);
    C3D_DrawArrays(GPU_TRIANGLE_STRIP,(radial>0 ? QUAD_ZOOM : QUAD_CROP)*4,4);
    C3D_SetScissor(GPU_SCISSOR_DISABLE,0,0,W,H);
    C3D_BlendingColor(0);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
}

/* Optional, once per battle lighting setup. The capture remains tiled on
 * the GPU. Leave space for the right eye and normal rendering targets. */
bool original_post_plate_ready(void)
{
    if (!ready) return false;
    if (!plate.data && vramSpaceFree()>TW*TH*4+1048576 &&
        C3D_TexInitVRAM(&plate,TW,TH,GPU_RGBA8)) {
        C3D_TexSetFilter(&plate,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(&plate,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
    }
    return plate.data!=NULL;
}

C3D_Tex *original_post_plate(bool capture)
{
    if (capture) {
        enum { ROW=W*8*4/16,GAP=(TW-W)*8*4/16 };
        u32 *dst=(u32*)plate.data+Y*TW+X*8;
        C3D_SyncTextureCopy(active->frameBuf.colorBuf,GX_BUFFER_DIM(ROW,0),dst,
                            GX_BUFFER_DIM(ROW,GAP),W*H*4,GX_TRANSFER_RAW_COPY(1)|BIT(2));
    }
    focused=true;
    return &plate;
}

bool original_post_focus_available(void) { return active && !supersampling; }

void original_post_background(float bloom,float fstop)
{
    if (!active || !(fstop>0)) return;
    composite(active,bloom,fstop,0);
    focused=true;
}

/* M_PP_NegaPulse approximation. Two reads of the same tiled colour
 * surface in one PICA pass. No extra blur chain or allocations. */
static Vertex wave_vertex(int x,int y,float phase,float intensity,float radius)
{
    float u=x/(float)NX,v=y/(float)NY;
    float dx=2*u-1,dy=2*v-1;
    float mask=radius<0 ? 1 : fminf(1,fmaxf(0,(dx*dx+dy*dy-radius*.55f)*1.45f));
    float s=32*u+phase,t=32*v+phase;
    int i=(int)s,j=(int)t;
    float a=s-i,b=t-j,off[2];
    for (int k=0;k<2;k++) {
        float lo=(1-a)*water[j&31][i&31][k]+a*water[j&31][(i+1)&31][k];
        float hi=(1-a)*water[(j+1)&31][i&31][k]+a*water[(j+1)&31][(i+1)&31][k];
        off[k]=(lo+b*(hi-lo))*intensity*mask/128;
    }
    float tu=(X+fminf(W-1,fmaxf(1,u*W+off[1]*W)))/TW;
    float tv=(Y+fminf(H-1,fmaxf(1,v*H+off[0]*W)))/TH;
    return (Vertex){dx,dy,tu,tv,.5f+(tu-.5f)*.982f,.5f+(tv-.5f)*.982f};
}

/* Use a single strip with degenerate row joins. Both eyes use the same
 * positions and clock. Never rewrite a vertex between eye submissions. */
static void warp_grid(int level,unsigned clock)
{
    if (wave_level==level && wave_clock==clock) return;
    wave_clock=clock;wave_level=level;
    static const float strength[]={.03f,.08f,.12f,.01f,.12f},speed[]={.1f,.13f,.16f,.2f,.2f};
    float t=clock*.001f;
    float phase=32*(1-fmodf(speed[level]*t,1));
    float radius=level>=3 ? -1 : .8f+.1f*sinf(t*2.513274f);
    Vertex *v=vertices+WAVE_FIRST;
    for (int y=0;y<NY;y++) {
        if (y) { *v=v[-1];++v;*v++=wave_vertex(0,y,phase,strength[level],radius); }
        for (int x=0;x<=NX;x++) {
            *v++=wave_vertex(x,y,phase,strength[level],radius);
            *v++=wave_vertex(x,y+1,phase,strength[level],radius);
        }
    }
    GSPGPU_FlushDataCache(vertices+WAVE_FIRST,WAVE_COUNT*sizeof(*vertices));
}

/* A simultaneous colour pulse shares the warp's texture copy. */
static void drink_pass(C3D_RenderTarget *top,float pulse,float shift,int wave,unsigned clock)
{
    enum { ROW=W*8*4/16,GAP=(TW-W)*8*4/16 };
    u32 *dst=(u32*)layers[SOURCE].texture.data+Y*TW+X*8;
    C3D_SyncTextureCopy(top->frameBuf.colorBuf,GX_BUFFER_DIM(ROW,0),dst,
                        GX_BUFFER_DIM(ROW,GAP),W*H*4,GX_TRANSFER_RAW_COPY(1)|BIT(2));
    C3D_BindProgram(&shader);
    C3D_SetAttrInfo(&attrs);
    C3D_SetBufInfo(&buffers);
    C3D_DepthTest(false,GPU_ALWAYS,GPU_WRITE_COLOR);
    C3D_CullFace(GPU_CULL_NONE);
    C3D_AlphaTest(false,GPU_ALWAYS,0);
    C3D_SetViewport(0,0,W,H);
    C3D_SetScissor(GPU_SCISSOR_NORMAL,8,0,233,H);
    reset_tev();
    C3D_TexBind(0,&layers[SOURCE].texture);
    C3D_TexBind(1,&layers[SOURCE].texture);
    C3D_TexEnv *env=C3D_GetTexEnv(0);
    if (wave>=0) {
        warp_grid(wave,clock);
        C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,0,0);
        C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ZERO,GPU_ONE);
        C3D_DrawArrays(GPU_TRIANGLE_STRIP,WAVE_FIRST,WAVE_COUNT);
        if (pulse<=.002f) goto restore;
    }
    C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE1,GPU_TEXTURE0,GPU_CONSTANT);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_INTERPOLATE);
    C3D_TexEnvColor(env,C2D_Color32((u8)(255*shift),0,0,255));
    env=C3D_GetTexEnv(1);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_CONSTANT,GPU_PREVIOUS,0);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_SUBTRACT);
    C3D_TexEnvColor(env,C2D_Color32(215,207,210,255));
    env=C3D_GetTexEnv(2);
    C3D_TexEnvSrc(env,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
    C3D_TexEnvFunc(env,C3D_RGB,GPU_MODULATE);
    C3D_TexEnvColor(env,0xffadadadu);
    C3D_BlendingColor(0xff000000u|((u32)(255*pulse+.5f))*0x010101u);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_CONSTANT_COLOR,GPU_ONE_MINUS_CONSTANT_COLOR,GPU_ZERO,GPU_ONE);
    C3D_DrawArrays(GPU_TRIANGLE_STRIP,wave>=0 ? WAVE_FIRST : QUAD_FRINGE*4,wave>=0 ? WAVE_COUNT : 4);
restore:
    C3D_SetScissor(GPU_SCISSOR_DISABLE,0,0,W,H);
    C3D_BlendingColor(0);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
}

void original_post_end(C3D_RenderTarget *top,float bloom,float radial,float pulse,float shift,int wave,unsigned clock)
{
    if (supersampling) {
        /* Sample the centre of a 2x1 or 2x2 group of scene texels. */
        C3D_FrameDrawOn(top);
        C3D_BindProgram(&shader);
        C3D_SetAttrInfo(&attrs);
        C3D_SetBufInfo(&buffers);
        C3D_FogGasMode(GPU_NO_FOG,GPU_PLAIN_DENSITY,false);
        C3D_CullFace(GPU_CULL_NONE);
        C3D_DepthTest(false,GPU_ALWAYS,GPU_WRITE_COLOR);
        C3D_AlphaTest(false,GPU_ALWAYS,0);
        C3D_SetScissor(GPU_SCISSOR_DISABLE,0,0,W,H);
        reset_tev();
        C3D_TexEnvSrc(C3D_GetTexEnv(0),C3D_Both,GPU_TEXTURE0,0,0);
        C3D_TexBind(0,&search_image);
        C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
        C3D_DrawArrays(GPU_TRIANGLE_STRIP,(supersampling==AA_2X ? QUAD_2X : QUAD_CROP)*4,4);
        C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
        supersampling=AA_OFF;
    }
    if (active && active==top && ((!focused && bloom>0) || radial>0))
        composite(top,bloom,0,radial);
    if (active && active==top && (pulse>.002f || wave>=0)) drink_pass(top,pulse,shift,wave>4 ? 4 : wave,clock);
    active=NULL;
}
