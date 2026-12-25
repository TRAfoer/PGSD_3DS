#include "original_scene.h"
#include "media.h"
#include "original_sprites.h"
#include "original_presentation.h"
#include "original_environment.h"
#include "original_post.h"
#include "original_outlines.h"
#include "original_events.h"
#include "story_flow.h"
#include "original_drinks.h"
#include <citro3d.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#include "original_scene_shader.h"
#include "board_liquid.h"
#include "original_surface_shader.h"
#include <citro2d.h>
#include <stddef.h>
#include "entry_trace.h"
#include "scene_stream.h"
#include "scene_occlusion.h"

/* Packed SD records include the colour/UV1 lane. PICA shares XYZUV
 * between instances and reads that last lane from a separate buffer. */
typedef struct { float x,y,z,u,v; u32 colour; } ArtVertex;
typedef struct { float x,y,z,u,v; } RoomVertex;
_Static_assert(sizeof(ArtVertex)==24 && offsetof(ArtVertex,colour)==20 &&
               sizeof(RoomVertex)==20,"Unexpected room vertex format");
typedef struct { char id[24]; u32 vertices, indices, material; float centre[3],radius; } MeshInfo;
typedef struct { u32 mesh, flags, world; float transform[16]; } Instance;
typedef struct { char id[24]; u32 width,height; } TextureInfo;
typedef struct { char name[160]; u32 mask; } WorldInfo;
typedef struct { char magic[8]; u32 meshes,instances,textures,worlds; float eye[3],target[3],fov,search_eye[3],search_target[3],search_fov,bounds[6]; } SceneHeader;
typedef struct {
    RoomVertex *vertices;
    u32 *base; /* Original RGBA or UV1, only when at least one alias uses it. */
    u16 *indices,*far_indices;
    u32 far_count;
    float far_error;
    bool cabinet;
    MeshInfo info;
    C3D_BufInfo buffer;
    float centre[3],extent[3];
    bool owns;
} ArtMesh;

static SceneHeader header;
static struct { float eye[3],target[3],fov; } near_profile;
static ArtMesh *meshes;
static u32 *portrait_lane;
static C3D_BufInfo portrait_buffer;
static u32 cabinet_triangles,drawn_triangles;
static Instance *instances;
static RoomVertex *plate_quad;
static C3D_BufInfo plate_buffer;
static C3D_Mtx plate_vp;
static bool plate_live,plate_valid,plate_worlds[64];
static float plate_aperture;
static int shelf=-1,shelf_light=-1;
static int board_root=-1;
typedef struct {
    C3D_Tex texture;
    unsigned tick,level;
    bool failed;
} TubeMaterial;
static TubeMaterial tubes[2];
static C3D_Tex *textures;
static bool texture_alias[512];
static TextureInfo *texture_info;
static WorldInfo *worlds;
static DVLB_s *binary;
static shaderProgram_s shader;
static C3D_AttrInfo attributes,atlas_attributes;
static C3D_Mtx *eye_matrices;
static DVLB_s *surface_binary;
static shaderProgram_s surface_program;
static int relative_id,rim_id;
enum { LIGHT_ATLAS=1, LIGHT_VERTEX=2, LIGHT_SIZE=512 };
enum { SCORE_BOARD=8, SEARCH_BILLBOARD=16, MIRROR_FINISH=32,
       LIQUID_FAM=64, LIQUID_PLAYER=128, RULE_STICKER=256, TABLE_SURFACE=512, BATTLE_DISTANCE=1024, ITEM_SHIFT=11,
       ITEM_BITS=(DISPLAY_SILVER|DISPLAY_GOLD|DISPLAY_FRAGMENT)<<ITEM_SHIFT };
typedef struct { char magic[8]; u32 count,side,vertices,crc; float bloom[2]; } LightHeader;
typedef struct {
    u32 kind,first,mode;
    u32 *colours;
    C3D_BufInfo buffer;
} LightDraw;
static LightDraw *lights;
static C3D_Tex lightmap[2];
static u32 *lit_colour[2]; /* CPU copies of the search and match colours. */
static LightHeader lighting;
static int camera_id,uv_id,fog_id;
static bool ready;
static float camera_eye[3],camera_target[3];
typedef struct { float x,y,z,yaw,pitch; } StoryPose;
static const StoryPose *story_camera;
static bool loss_room,close_dialogue,seated_talk,key_wide_shot,view_cached,stationary;
static C3D_Mtx cached_view;
static bool cached_worlds[64],cached_movie,cached_fam,cached_match;
static float cached_slider;
static u16 visible_ids[4096];
static unsigned visible_count;
static C3D_Mtx current_vp,board_vp,eyes[2];
static float scene_fov;
static u32 input_triangles;
static u32 submitted_triangles[512],submitted_draws;
static bool submitted[4096];
static bool occlusion_ready,occlusion_active,occluded[OCCLUSION_INSTANCES];
extern void debug_log(const char *fmt,...);

unsigned original_scene_cabinet(unsigned *full,unsigned *sent)
{
    *full=input_triangles;
    *sent=drawn_triangles;
    return cabinet_triangles;
}

void original_scene_report(void)
{
    unsigned triangles=0;
    for (unsigned i=0;i<header.meshes;++i) triangles+=submitted_triangles[i];
    debug_log("PGSD geometry draws=%u triangles=%u full=%lu gpu_ms=%.2f cpu_ms=%.2f\n",submitted_draws,triangles,(unsigned long)input_triangles,C3D_GetDrawingTime(),C3D_GetProcessingTime());
    u32 remaining[512];memcpy(remaining,submitted_triangles,sizeof remaining);
    for (unsigned rank=0;rank<10;++rank) {
        unsigned largest=0;
        for (unsigned i=1;i<header.meshes;++i) if (remaining[i]>remaining[largest]) largest=i;
        if (!remaining[largest]) break;
        debug_log("PGSD geometry top=%u mesh=%.16s triangles=%lu\n",rank+1,meshes[largest].info.id,(unsigned long)remaining[largest]);
        remaining[largest]=0;
    }
}

static bool in_view(const C3D_Mtx *m,const ArtMesh *mesh)
{
    /* Extract the four side planes in object space, including instance scale. */
    for (unsigned axis=0;axis<2;++axis) for (int sign=-1;sign<=1;sign+=2) {
        const C3D_FVec a=m->r[3],b=m->r[axis];
        float x=a.x+sign*b.x,y=a.y+sign*b.y,z=a.z+sign*b.z,w=a.w+sign*b.w;
        float distance=x*mesh->centre[0]+y*mesh->centre[1]+z*mesh->centre[2]+w;
        float radius=fabsf(x)*mesh->extent[0]+fabsf(y)*mesh->extent[1]+fabsf(z)*mesh->extent[2];
        if (distance < -radius) return false;
    }
    return true;
}

static FILE *asset(const char *kind,const char *name)
{
    FILE *member=scene_stream_find(kind,name);
    if (member) return member;
    char path[160];
    snprintf(path,sizeof(path),"romfs:/scene/%s%s",kind,name);
    FILE *f=fopen(path,"rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!f) {
        snprintf(path,sizeof(path),"sdmc:/3ds/PGSD_3DS/assets/scene/%s%s",kind,name);
        f=fopen(path,"rb");
    }
#endif
    return f;
}

static bool room_buffer(C3D_BufInfo *buf,const RoomVertex *vertices,const u32 *lane)
{
    BufInfo_Init(buf);
    return BufInfo_Add(buf,vertices,sizeof(*vertices),2,0x10)>=0 &&
           BufInfo_Add(buf,lane,sizeof(*lane),1,0x2)>=0;
}

static bool needs_original_lane(const ArtMesh *m)
{
    if (!lights) return true;
    /* Placement indices refer to material batches. Several of them can
     * have the same geometry ID, including the movie and billboard quads. */
    for (unsigned i=0;i<header.instances;++i) {
        if (lights[i].kind==LIGHT_VERTEX) continue;
        const MeshInfo *info=&meshes[instances[i].mesh].info;
        if (!memcmp(info->id,m->info.id,sizeof info->id)) return true;
    }
    return false;
}

static bool load_room_vertices(FILE *file,ArtMesh *m)
{
    /* Read the existing 24-byte SD/RomFS format in bounded chunks. PICA
     * requires the actual packed 20-byte stride, without a skipped word. */
    const u32 count=m->info.vertices;
    m->vertices=linearAlloc(count*sizeof(*m->vertices));
    if (!m->vertices) return false;
    if (needs_original_lane(m)) {
        m->base=linearAlloc(count*sizeof(*m->base));
        if (!m->base || !room_buffer(&m->buffer,m->vertices,m->base)) return false;
    }
    enum { CHUNK=128 };
    ArtVertex raw[CHUNK];
    for (u32 first=0;first<count;first+=CHUNK) {
        u32 n=count-first<CHUNK ? count-first : CHUNK;
        if (fread(raw,sizeof(*raw),n,file)!=n) return false;
        for (u32 j=0;j<n;++j) {
            const ArtVertex *v=&raw[j];
            m->vertices[first+j]=(RoomVertex){v->x,v->y,v->z,v->u,v->v};
            if (m->base) m->base[first+j]=v->colour;
        }
    }
    return true;
}

static bool load_mesh(ArtMesh *m)
{
    for (ArtMesh *previous=meshes;previous<m;++previous) {
        if (previous->vertices && !memcmp(previous->info.id,m->info.id,sizeof(m->info.id))) {
            if (previous->info.vertices!=m->info.vertices || previous->info.indices!=m->info.indices) return false;
            m->vertices=previous->vertices; m->base=previous->base;
            m->indices=previous->indices; m->buffer=previous->buffer;
            m->far_indices=previous->far_indices;
            m->far_count=previous->far_count;m->far_error=previous->far_error;
            memcpy(m->centre,previous->centre,sizeof m->centre);memcpy(m->extent,previous->extent,sizeof m->extent);
            return true;
        }
    }
    char name[40];
    snprintf(name,sizeof(name),"%.16s.p3m",m->info.id);
    FILE *f=asset("mesh/",name);
    if (!f) return false;
    u32 dimensions[2];
    bool ok=fread(dimensions,sizeof(dimensions),1,f)==1;
    if (ok && (dimensions[0]&0x80000000u)) {
        dimensions[0]&=0x7fffffffu;
        u32 reserved;
        ok=fread(&m->far_count,4,1,f)==1 && fread(&reserved,4,1,f)==1 && !reserved &&
           fread(&m->far_error,4,1,f)==1 && m->far_error>=0 && m->far_error<=.01f &&
           m->far_count && m->far_count<dimensions[1] && !(m->far_count%3);
    }
    ok=ok && dimensions[0]==m->info.vertices && dimensions[1]==m->info.indices &&
            dimensions[0] && dimensions[0]<=65535 && dimensions[1] && dimensions[1]%3==0;
    if (ok) {
        m->owns=true;
        u32 start=dimensions[1]+(m->far_count && (dimensions[1]&1));
        u32 count=start+m->far_count;
        m->indices=linearAlloc(count*sizeof(u16));
        ok=m->indices && load_room_vertices(f,m) &&
           fread(m->indices,sizeof(u16),count,f)==count;
        for (unsigned i=0;ok && i<count;++i) ok=m->indices[i]<dimensions[0];
        if (ok && m->far_count) m->far_indices=m->indices+start;
    }
    if (!scene_stream_finish(f) || !ok) return false;
    float low[3]={m->vertices[0].x,m->vertices[0].y,m->vertices[0].z},high[3];
    memcpy(high,low,sizeof high);
    for (unsigned i=1;i<m->info.vertices;++i) {
        const float p[3]={m->vertices[i].x,m->vertices[i].y,m->vertices[i].z};
        for (unsigned axis=0;axis<3;++axis) { low[axis]=fminf(low[axis],p[axis]);high[axis]=fmaxf(high[axis],p[axis]); }
    }
    for (unsigned axis=0;axis<3;++axis) { m->centre[axis]=(low[axis]+high[axis])*.5f;m->extent[axis]=(high[axis]-low[axis])*.5f; }
    return true;
}

static bool load_texture(unsigned index)
{
    char name[40];
    const TextureInfo *t=&texture_info[index];
    for (unsigned j=0;j<index;++j) {
        if (textures[j].data && !memcmp(t,&texture_info[j],sizeof *t)) {
            textures[index]=textures[j];
            texture_alias[index]=true;
            return true;
        }
    }
    snprintf(name,sizeof(name),"%.16s.pgt",t->id);
    FILE *f=asset("texture/",name);
    if (!f) return false;
    u32 size[2];
    bool ok=fread(size,sizeof(size),1,f)==1;
    bool rgb8=ok && header.magic[7]=='6' && f==scene_stream.file && (size[0]&0x40000000u);
    bool opaque=ok && header.magic[7]=='6' && (size[0]&0x80000000u);
    if (rgb8) size[0]&=~0x40000000u;
    else if (opaque) size[0]&=~0x80000000u;
    ok=ok && size[0]==t->width && size[1]==t->height &&
            size[0]>=8 && size[0]<=512 && size[1]>=8 &&
            (size[1]<=512 || (size[1]==1024 && size[0]==512 && !opaque && !rgb8 && header.magic[7]=='6')) &&
            !(size[0]&(size[0]-1)) && !(size[1]&(size[1]-1));
    C3D_Tex *tex=&textures[index];
    bool mip=ok && header.magic[7]>='5' && size[0]>8 && size[1]>8;
    GPU_TEXCOLOR format=rgb8 ? GPU_RGB8 : opaque ? GPU_RGB565 : GPU_RGBA4;
    if (ok) ok=mip ? C3D_TexInitMipmap(tex,size[0],size[1],format)
                   : C3D_TexInit(tex,size[0],size[1],format);
    if (ok) {
        u32 bytes=C3D_TexCalcTotalSize(tex->size,tex->maxLevel);
        ok=fread(tex->data,1,bytes,f)==bytes;
    }
    ok=scene_stream_finish(f) && ok;
    if (!ok && tex->data) { C3D_TexDelete(tex); *tex=(C3D_Tex){0}; }
    if (ok) {
        C3D_TexSetFilter(&textures[index],GPU_LINEAR,GPU_LINEAR);
        if (mip) C3D_TexSetFilterMipmap(tex,GPU_LINEAR);
        if (mip && size[1]==1024) C3D_TexSetLodBias(tex,-.55f);
        C3D_TexSetWrap(&textures[index],GPU_REPEAT,GPU_REPEAT);
        C3D_TexFlush(&textures[index]);
    }
    return ok;
}

static bool read_light_data(FILE *f,void *data,u32 bytes,u32 *crc)
{
    if (fread(data,1,bytes,f)!=bytes) return false;
    *crc=crc32(*crc,data,bytes);
    return true;
}

static bool load_lighting(FILE *f)
{
    u32 crc=0,vertices=0;
    if (fread(&lighting,sizeof lighting,1,f)!=1 || memcmp(lighting.magic,"PGLIT001",8) ||
        lighting.count!=header.instances || lighting.side!=LIGHT_SIZE ||
        lighting.vertices>524288) return false;
    lights=calloc(header.instances,sizeof(LightDraw));
    if (!lights) return false;
    for (unsigned i=0;i<header.instances;++i) {
        LightDraw *d=&lights[i];
        if (!read_light_data(f,&d->kind,sizeof d->kind,&crc) || d->kind>LIGHT_VERTEX ||
            instances[i].mesh>=header.meshes) return false;
        d->first=vertices;
        if (d->kind==LIGHT_VERTEX) vertices+=meshes[instances[i].mesh].info.vertices;
        if (vertices>lighting.vertices) return false;
    }
    if (vertices!=lighting.vertices) return false;
    for (unsigned j=0;j<2;++j) {
        C3D_Tex *t=&lightmap[j];
        if (!C3D_TexInit(t,LIGHT_SIZE,LIGHT_SIZE,GPU_RGB8) ||
            !read_light_data(f,t->data,t->size,&crc)) return false;
        C3D_TexSetFilter(t,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(t,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        C3D_TexFlush(t);
    }
    for (unsigned j=0;vertices && j<2;++j) {
        lit_colour[j]=malloc(vertices*sizeof(u32));
        if (!lit_colour[j] || !read_light_data(f,lit_colour[j],vertices*sizeof(u32),&crc)) return false;
    }
    return crc==lighting.crc;
}

/* Local calibration of SM_Board01 against the recorded far and tally
 * shots. Flat ambient lighting otherwise turns chalk, wood and the crest
 * the same grey. Edit only this instance's match lighting, never the UVs
 * or the shared vertices. */
static void board_lighting(const ArtMesh *m,u32 *colour)
{
    for (unsigned i=0;i<m->info.vertices;++i) {
        const RoomVertex *p=m->vertices+i;
        u32 c=colour[i];
        unsigned r=c&255,g=(c>>8)&255,b=(c>>16)&255;
        if (p->v<.4f && p->u<.67f)
            colour[i]=C2D_Color32(r/5,g/7,b/4,255);
        else if (p->y>.17f && fabsf(p->x)<.135f && p->u>.46f && p->v<.667f)
            colour[i]=C2D_Color32(r/5,g/4,b,255);
        else
            colour[i]=C2D_Color32(r,g/4,b/3,255);
    }
}

static bool prepare_light_colours(void)
{
    unsigned streams=0;
    u32 before=linearSpaceFree();
    for (unsigned i=0;i<header.instances;++i) {
        LightDraw *d=&lights[i];
        if (d->kind!=LIGHT_VERTEX) continue;
        const ArtMesh *m=&meshes[instances[i].mesh];
        if ((int)i==board_root) board_lighting(m,lit_colour[1]+d->first);
        if ((instances[i].flags&SCORE_BOARD) && (m->info.material&0x20000000u)) {
            /* Keep the glass visible over the wood even at zero fill.
             * Its 0.2 opacity is already packed into the texture. */
            for (unsigned v=0;v<m->info.vertices;++v) {
                /* The tube radius is 1.3 cm. Keep a narrow reflection on
                 * the rounded edge so the empty part is still visible. */
                const RoomVertex *p=m->vertices+v;
                float u=fabsf(p->x+.0065f)/.0065f;
                unsigned shine=(unsigned)(105*fmaxf(0,1-u));
                lit_colour[1][d->first+v]=C2D_Color32(62+shine,7+shine/2,120+shine,255);
            }
        }
        d->mode=~0u;
        d->colours=linearAlloc(m->info.vertices*sizeof(*d->colours));
        if (!d->colours || !room_buffer(&d->buffer,m->vertices,d->colours)) return false;
        ++streams;
    }
    debug_log("PGSD vertex light streams=%u linear_bytes=%lu\n",streams,
              (unsigned long)(before-linearSpaceFree()));
    return true;
}

/* Check the original layout before item flags and transforms are changed. */
static bool same_occlusion_layout(void)
{
    if (!lights || header.instances!=OCCLUSION_INSTANCES) return false;
    u32 crc=0;
    for (unsigned i=0;i<header.meshes;++i)
        crc=crc32(crc,(const Bytef*)&meshes[i].info,sizeof(MeshInfo));
    return crc32(crc,(const Bytef*)instances,header.instances*sizeof(Instance))==OCCLUSION_LAYOUT;
}

static bool opaque_occluders(void)
{
    for (unsigned j=0;j<sizeof occlusion_solids/sizeof *occlusion_solids;++j) {
        unsigned i=occlusion_solids[j];
        const ArtMesh *m=&meshes[instances[i].mesh];
        unsigned t=m->info.material&0x07ffffffu;
        if (m->far_indices || t>=header.textures || !textures[t].data ||
            (textures[t].fmt!=GPU_RGB565 && textures[t].fmt!=GPU_RGB8)) return false;
        if (lights[i].kind==LIGHT_ATLAS) continue;
        if (lights[i].kind!=LIGHT_VERTEX) return false;
        for (unsigned v=0;v<m->info.vertices;++v)
            if ((lit_colour[0][lights[i].first+v]>>24)!=255) return false;
    }
    return true;
}

bool original_scene_init(void)
{
    FILE *f=asset("","scene.bin");
    if (!f) return false;
    bool ok=fread(&header,sizeof(header),1,f)==1 &&
            (!memcmp(header.magic,"PGSCN004",8) || !memcmp(header.magic,"PGSCN005",8) || !memcmp(header.magic,"PGSCN006",8)) &&
            header.meshes && header.meshes<=512 && header.instances && header.instances<=4096 &&
            header.textures && header.textures<=512 && header.worlds && header.worlds<=64;
    if (ok) {
        meshes=calloc(header.meshes,sizeof(*meshes));
        instances=calloc(header.instances,sizeof(*instances));
        textures=calloc(header.textures,sizeof(*textures));
        texture_info=calloc(header.textures,sizeof(*texture_info));
        worlds=calloc(header.worlds,sizeof(*worlds));
        eye_matrices=malloc(2*header.instances*sizeof *eye_matrices);
        ok=meshes && instances && textures && texture_info && worlds && eye_matrices;
        for (unsigned i=0;ok && i<header.meshes;++i) ok=fread(&meshes[i].info,sizeof(MeshInfo),1,f)==1;
        if (ok) ok=fread(instances,sizeof(Instance),header.instances,f)==header.instances &&
                   fread(texture_info,sizeof(TextureInfo),header.textures,f)==header.textures &&
                   fread(worlds,sizeof(WorldInfo),header.worlds,f)==header.worlds;
        if (ok && header.magic[7]>='5')
            ok=fread(&near_profile,sizeof near_profile,1,f)==1 && near_profile.fov>0 && near_profile.fov<180;
        if (ok && header.magic[7]=='6') ok=load_lighting(f);
        if (ok) ok=fgetc(f)==EOF;
    }
    fclose(f);
    u32 placement_crc=ok ? crc32(0,(const Bytef*)instances,header.instances*sizeof(Instance)) : 0;
    occlusion_ready=ok && same_occlusion_layout();
    occlusion_active=false;
    shelf=shelf_light=board_root=-1;
    for (unsigned i=0;ok && i<header.instances;++i) {
        Instance *inst=&instances[i];
        ok=inst->mesh<header.meshes && inst->world<header.worlds;
        if (ok) {
            const char *id=meshes[inst->mesh].info.id;
            /* Three MI_KEY planes share the engine plane mesh. Identify
             * them by texture, independent of batch packing order. */
            unsigned tex=meshes[inst->mesh].info.material&0x07ffffffu;
            if (tex<header.textures && !strncmp(id,"9e06e3d4757b21db",17)) {
                const char *key=texture_info[tex].id;
                if (!strncmp(key,"f97b666863133b41",17)) inst->flags|=DISPLAY_SILVER<<ITEM_SHIFT;
                if (!strncmp(key,"6b353e06ed221bdd",17)) inst->flags|=DISPLAY_GOLD<<ITEM_SHIFT;
                if (!strncmp(key,"b57960a35e2d563d",17)) inst->flags|=DISPLAY_FRAGMENT<<ITEM_SHIFT;
            }
            /* SM_Table01 and SM_TableMat share the cups' focal plane. */
            if (!strncmp(id,"e57a3bbbfb555f43",17) || !strncmp(id,"470545ad0445037d",17))
                inst->flags|=TABLE_SURFACE;
        }
        if (ok && (inst->flags&SCORE_BOARD)) {
            const MeshInfo *m=&meshes[inst->mesh].info;
            unsigned texture=m->material&0x07ffffffu;
            if (!strncmp(m->id,"fbb6ea41d19b3889",17)) board_root=(int)i;
            if (!strncmp(m->id,"1fff3626539cfda7",17) && texture<header.textures) {
                const char *id=texture_info[texture].id;
                if (!strncmp(id,"238d886ee10bb63f",17)) inst->flags|=LIQUID_FAM;
                if (!strncmp(id,"9b433e3b4faa2061",17)) inst->flags|=LIQUID_PLAYER;
            }
            if (!strncmp(m->id,"9e06e3d4757b21db",17) && (m->material&0x10000000u))
                inst->flags|=RULE_STICKER;
        }
        if (ok && !strncmp(meshes[inst->mesh].info.id,"fbb47dd13db84e95",17)) shelf=(int)i;
        /* BP_DrinkBoard has two god-ray components. Only the first one
         * renders in the main pass. The second is a depth-only mask. */
        if (ok && shelf>=0 && (int)i==shelf+1 &&
            !strncmp(meshes[inst->mesh].info.id,"dcb6d9a75cfbd89c",17)) shelf_light=(int)i;
        /* Legacy packs have just this plane in the search sublevel. */
        if (ok && !strncmp(worlds[inst->world].name,
            "/Game/Bacchus/Maps/Sandbox/MainGame/LV_Sandbox_SearchMode_Fam",sizeof worlds[0].name) &&
            (meshes[inst->mesh].info.material&0x10000000u))
            inst->flags|=SEARCH_BILLBOARD;
    }
    if (ok) scene_stream_open();
    for (unsigned i=0;ok && i<header.meshes;++i)
        ok=((meshes[i].info.material&0x07ffffffu)<header.textures || meshes[i].info.material==0x80000000u) && load_mesh(&meshes[i]);
    for (unsigned i=0;ok && i<header.textures;++i) {
        bool used=false;
        for (unsigned j=0;j<header.instances && !used;++j)
            used=(worlds[instances[j].world].mask&6u) &&
                 (meshes[instances[j].mesh].info.material&0x07ffffffu)==i;
        if (used) ok=load_texture(i);
    }
    scene_stream_close();
    if (!ok) { original_scene_close(); return false; }
    occlusion_ready=occlusion_ready && opaque_occluders();
    for (unsigned i=0;i<header.meshes;i++) {
        ArtMesh *m=&meshes[i];
        m->cabinet=!strncmp(m->info.id,"a74c837d59117cde",17);
        /* Dedicated four-colour lane. The plane is shared with ordinary
         * props, so never modify its base colours for the dialogue pass. */
        if (m->info.material!=0x80000000u || m->info.vertices!=4 || portrait_lane) continue;
        portrait_lane=linearAlloc(4*sizeof(u32));
        if (!portrait_lane) continue;
        for (unsigned j=0;j<4;j++)
            portrait_lane[j]=m->vertices[j].v>.5f ? 0xff301c52u : 0xff000000u;
        GSPGPU_FlushDataCache(portrait_lane,4*sizeof(u32));
        if (!room_buffer(&portrait_buffer,m->vertices,portrait_lane)) {
            linearFree(portrait_lane);portrait_lane=NULL;
        }
    }
    for (unsigned i=0;i<header.instances;i++) {
        Instance *inst=&instances[i];
        ArtMesh *m=&meshes[inst->mesh];
        if ((inst->flags&(SCORE_BOARD|SEARCH_BILLBOARD|TABLE_SURFACE|ITEM_BITS|1)) ||
            (m->info.material&0xe0000000u) || (int)i==shelf || (int)i==shelf_light) continue;
        const float *z=inst->transform+8;
        float centre=z[3],half=0;
        for (int j=0;j<3;j++) { centre+=z[j]*m->centre[j];half+=fabsf(z[j])*m->extent[j]; }
        if (centre+half< -2.55f || centre-half< -3.4f) inst->flags|=BATTLE_DISTANCE;
    }
    if (lights && !prepare_light_colours()) { original_scene_close(); return false; }
    binary=DVLB_ParseFile((u32*)original_scene_shader,sizeof(original_scene_shader));
    if (!binary || R_FAILED(shaderProgramInit(&shader)) ||
        R_FAILED(shaderProgramSetVsh(&shader,&binary->DVLE[0]))) { original_scene_close(); return false; }
    camera_id=shaderInstanceGetUniformLocation(shader.vertexShader,"camera");
    uv_id=shaderInstanceGetUniformLocation(shader.vertexShader,"uv_bounds");
    fog_id=shaderInstanceGetUniformLocation(shader.vertexShader,"fog_y");
    AttrInfo_Init(&attributes);
    AttrInfo_AddLoader(&attributes,0,GPU_FLOAT,3);
    AttrInfo_AddLoader(&attributes,1,GPU_FLOAT,2);
    atlas_attributes=attributes;
    AttrInfo_AddLoader(&atlas_attributes,2,GPU_SHORT,2);
    AttrInfo_AddLoader(&attributes,2,GPU_UNSIGNED_BYTE,4);
    ready=camera_id>=0 && uv_id>=0 && fog_id>=0;
    if (ready && lights) {
        FILE *overlays=asset("","outlines.bin");
        unsigned count=original_outlines_init(overlays,header.instances,placement_crc);
        if (overlays) fclose(overlays);
        if (count) {
            surface_binary=DVLB_ParseFile((u32*)original_surface_shader,sizeof original_surface_shader);
            if (!surface_binary || R_FAILED(shaderProgramInit(&surface_program)) ||
                R_FAILED(shaderProgramSetVsh(&surface_program,&surface_binary->DVLE[0]))) {
                original_scene_close();
                return false;
            }
            shaderInstance_s *vsh=surface_program.vertexShader;
            relative_id=shaderInstanceGetUniformLocation(vsh,"relative");
            rim_id=shaderInstanceGetUniformLocation(vsh,"rim");
            if (relative_id<0 || rim_id<0 ||
                shaderInstanceGetUniformLocation(vsh,"camera")!=camera_id ||
                shaderInstanceGetUniformLocation(vsh,"uv_bounds")!=uv_id ||
                shaderInstanceGetUniformLocation(vsh,"fog_y")!=fog_id) {
                original_scene_close();
                return false;
            }
        }
        debug_log("PGSD outlines count=%u\n",count);
    }
    return ready;
}

bool original_scene_available(void) { return ready; }
bool original_scene_lit(void) { return ready && lights; }
float original_scene_bloom(bool match) { return lights ? lighting.bloom[match ? 1 : 0] : 0; }
unsigned original_scene_instances(void) { return ready ? header.instances : 0; }
const C3D_Mtx *original_scene_view_projection(void) { return &current_vp; }
const C3D_Mtx *original_scene_board_projection(void) { return &board_vp; }
void original_scene_camera(float eye[3],float target[3])
{
    memcpy(eye,camera_eye,3*sizeof(float));
    memcpy(target,camera_target,3*sizeof(float));
}

/* BP_LookPlayerCamera projects camera and actor onto the horizontal plane
 * before FindLookAtRotation + 90 degrees. In XZY the plane faces +Z at
 * rest. Rotate its basis about world Y, retaining the component pivot. */
static void face_camera(C3D_Mtx *model)
{
    float x=camera_eye[0]-model->r[0].w,z=camera_eye[2]-model->r[2].w;
    float distance=sqrtf(x*x+z*z);
    if (distance<.00001f) return;
    const float c=z/distance,s=x/distance;
    const C3D_FVec a=model->r[0],b=model->r[2];
    model->r[0]=FVec4_New(c*a.x+s*b.x,c*a.y+s*b.y,c*a.z+s*b.z,a.w);
    model->r[2]=FVec4_New(c*b.x-s*a.x,c*b.y-s*a.y,c*b.z-s*a.z,b.w);
}

/* The frame and glass share a pivot. Attenuate the baked reflection as
 * it moves away from the optical axis, without darkening unlit actors.
 * clip.w at the pivot is its forward distance in the final camera. */
static void mirror_falloff(const Instance *instance,float depth)
{
    const float *t=instance->transform;
    float x=t[3]-camera_eye[0],y=t[7]-camera_eye[1],z=t[11]-camera_eye[2];
    float cosine=depth/sqrtf(fmaxf(.000001f,x*x+y*y+z*z));
    cosine=fmaxf(.6f,fminf(cosine,1));
    unsigned scale=(unsigned)lroundf(155.f*cosine*sqrtf(cosine));
    C3D_TexEnv *stage=C3D_GetTexEnv(2);
    C3D_TexEnvSrc(stage,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
    C3D_TexEnvFunc(stage,C3D_RGB,GPU_MODULATE);
    C3D_TexEnvColor(stage,0xff000000u|scale*0x010101u);
    C3D_TexEnvScale(stage,C3D_RGB,GPU_TEVSCALE_2);
}

static C3D_FVec position(const RoomVertex *v)
{
    return FVec3_New(v->x,v->y,v->z);
}

/* The focus probe is a short, single ray. Transform it to the same local
 * space as the original mesh and reject the whole batch by its bounds first. */
static bool crosses_mesh(const Instance *inst,const float from[3],const float dir[3],float limit)
{
    const ArtMesh *mesh=&meshes[inst->mesh];
    const float *m=inst->transform;
    float pos[3],vec[3],lo=0,hi=limit;
    for (int j=0;j<3;++j) {
        float x=m[j],y=m[4+j],z=m[8+j],norm=x*x+y*y+z*z;
        if (norm<1e-12f) return false;
        pos[j]=(x*(from[0]-m[3])+y*(from[1]-m[7])+z*(from[2]-m[11]))/norm;
        vec[j]=(x*dir[0]+y*dir[1]+z*dir[2])/norm;
        float delta=mesh->centre[j]-pos[j],half=mesh->extent[j];
        if (fabsf(vec[j])<1e-7f) {
            if (fabsf(delta)>half) return false;
        } else {
            float a=(delta-half)/vec[j],b=(delta+half)/vec[j];
            lo=fmaxf(lo,fminf(a,b)); hi=fminf(hi,fmaxf(a,b));
            if (hi<lo) return false;
        }
    }
    C3D_FVec origin=FVec3_New(pos[0],pos[1],pos[2]),ray=FVec3_New(vec[0],vec[1],vec[2]);
    const RoomVertex *v=mesh->vertices;
    for (unsigned j=0;j<mesh->info.indices;j+=3) {
        const u16 *idx=mesh->indices+j;
        C3D_FVec a=position(v+idx[0]);
        C3D_FVec e=FVec3_Subtract(position(v+idx[1]),a),f=FVec3_Subtract(position(v+idx[2]),a);
        C3D_FVec h=FVec3_Cross(ray,f),d=FVec3_Subtract(origin,a);
        float det=FVec3_Dot(e,h);
        if (fabsf(det)<1e-9f) continue;
        float u=FVec3_Dot(d,h)/det;
        if (u<0 || u>1) continue;
        C3D_FVec q=FVec3_Cross(d,e);
        float b=FVec3_Dot(ray,q)/det;
        if (b<0 || u+b>1) continue;
        float t=FVec3_Dot(f,q)/det;
        if (t>.01f && t<limit) return true;
    }
    return false;
}

bool original_scene_blocked(const float from[3],const float dir[3],float limit,
                            const u32 *ignore,unsigned count)
{
    if (limit<=.01f) return false;
    for (unsigned n=0;n<visible_count;++n) {
        unsigned i=visible_ids[n];
        if (meshes[instances[i].mesh].info.material&0xf0000000u) continue;
        unsigned j=0;
        while (j<count && ignore[j]!=i) ++j;
        if (j==count && crosses_mesh(&instances[i],from,dir,limit)) return true;
    }
    return false;
}

/* The original texture and lightmap still provide RGB. Primary alpha now
 * carries the rim weight, so take cutout alpha straight from the texture.
 * Interpolate after height fog and mirror falloff. No extra surface draw. */
static void surface_begin(const GlowSurface *s,const Instance *inst,const void *normals,
                          bool atlas,C3D_TexEnv *env)
{
    C3D_BufInfo buffer=*C3D_GetBufInfo();
    C3D_AttrInfo attr=atlas ? atlas_attributes : attributes;
    if (BufInfo_Add(&buffer,normals,4,1,0x3)<0) return;
    AttrInfo_AddLoader(&attr,3,GPU_BYTE,4);
    C3D_SetAttrInfo(&attr);
    C3D_SetBufInfo(&buffer);
    C3D_BindProgram(&surface_program);
    for (int row=0;row<3;++row) {
        const float *m=inst->transform+4*row;
        C3D_FVUnifSet(GPU_VERTEX_SHADER,relative_id+row,m[0],m[1],m[2],m[3]-camera_eye[row]);
    }
    C3D_FVUnifSet(GPU_VERTEX_SHADER,rim_id,s->base,s->rim,1.f/127.f,0);
    C3D_TexEnvFunc(env,C3D_Alpha,GPU_REPLACE);
    C3D_DirtyTexEnv(env);
    C3D_TexEnv *tint=C3D_GetTexEnv(3);
    C3D_TexEnvSrc(tint,C3D_RGB,GPU_CONSTANT,GPU_PREVIOUS,GPU_PRIMARY_COLOR);
    C3D_TexEnvOpRgb(tint,GPU_TEVOP_RGB_SRC_COLOR,GPU_TEVOP_RGB_SRC_COLOR,GPU_TEVOP_RGB_SRC_ALPHA);
    C3D_TexEnvFunc(tint,C3D_RGB,GPU_INTERPOLATE);
    C3D_TexEnvColor(tint,0xff000000u|(u32)(s->r*255+.5f)|
                    ((u32)(s->g*255+.5f)<<8)|((u32)(s->b*255+.5f)<<16));
}

static void surface_end(bool atlas,C3D_TexEnv *env)
{
    C3D_TexEnvInit(C3D_GetTexEnv(3));
    C3D_TexEnvFunc(env,C3D_Alpha,atlas ? GPU_REPLACE : GPU_MODULATE);
    C3D_DirtyTexEnv(env);
    C3D_SetAttrInfo(atlas ? &atlas_attributes : &attributes);
    C3D_BindProgram(&shader);
}

static const StoryPose enter_bar={5.395514f,1.59001085f,.1766026f,-70,0};

void original_scene_story_camera(bool opening,bool lose,bool seated,bool key_wide)
{
    key_wide_shot=key_wide;
    seated_talk=seated;
    loss_room=lose;
    /* LV_Sandbox_MainGame_GamePlay: OP_EnterBar (65 + 32, inherited
     * 155 cm camera boom), Lose (54 + 28, explicit 90 cm boom).
     * Convert UE XYZ cm to XZY metres and yaw to forward -Z. */
    static const StoryPose after_loss={-14.108485f,-4.10f,-6.3331976f,60,-50};
    story_camera=opening ? &enter_bar : lose ? &after_loss : NULL;
}

/* Animate the two original cylinders without another pass. Texture V=0
 * is the top of SM_BoardLiquid_Wave. Storage row zero is the bottom.
 * The frame barrier has retired the previous reads before these writes. */
static C3D_Tex *liquid_texture(unsigned side,float fill,unsigned time_ms)
{
    TubeMaterial *tube=tubes+side;
    C3D_Tex *tex=&tube->texture;
    if (tube->failed) return NULL;
    unsigned tick=time_ms/50,level=(unsigned)(fill*127+.5f);
    if (!tex->data) {
        if (!C3D_TexInit(tex,16,128,GPU_RGBA4)) {
            tube->failed=true;
            return NULL;
        }
        C3D_TexSetFilter(tex,GPU_LINEAR,GPU_LINEAR);
        C3D_TexSetWrap(tex,GPU_REPEAT,GPU_CLAMP_TO_EDGE);
    } else if (tube->tick==tick && tube->level==level) return tex;
    tube->tick=tick;tube->level=level;
    const u16 *palette=flow_colours+128*side;
    const unsigned rise=tick+side*47;
    const unsigned spin=tick/6+side*7;
    static const unsigned dx[16]={0,1,4,5,16,17,20,21,64,65,68,69,80,81,84,85};
    for (unsigned y=0;y<128;++y) {
        unsigned h=(y*level+64)>>7;
        /* Blend absolute and relative heights to keep a legible gradient
         * even when only a few LCD pixels of the tube are occupied. */
        int light=(flow_glow[h]+2*flow_glow[y])/3;
        const int8_t *row=flow_noise+16*((h-rise)&127u);
        unsigned base=(y/8)*128+2*dx[y&7];
        u16 *pixels=(u16*)tex->data+base;
        for (unsigned x=0;x<16;++x) {
            int v=light+row[(x+spin)&15];
            if (y>=119) {
                unsigned crest=flow_wave[(x+tick)&15];
                if (y+crest>=127) v=106;
                else if (y+crest>=124) v+=24;
            }
            pixels[dx[x]]=palette[v<0 ? 0 : v>127 ? 127 : v];
        }
    }
    C3D_TexFlush(tex);
    return tex;
}

/* Share a single projection between all BP_Board children and the UMG
 * lettering. Leave the real camera and the depth of other objects alone. */
static void project_score_board(const C3D_Mtx *vp,bool close)
{
    board_vp=*vp;
    if (board_root<0) return;
    const float *root=instances[board_root].transform;
    if (close) {
        /* BoardFaceToCamera rotates the plaque around its own pivot. Keep
         * a small perspective angle like the filmed tally at 00:58. */
        float a=C3D_AngleFromDegrees(22.f),c=cosf(a),s=sinf(a);
        C3D_Mtx turn;
        Mtx_Identity(&turn);
        turn.r[0]=FVec4_New(c,0,s,root[3]*(1-c)-root[11]*s);
        turn.r[2]=FVec4_New(-s,0,c,root[11]*(1-c)+root[3]*s);
        Mtx_Multiply(&board_vp,vp,&turn);
        /* The reaction occupies x=0..203 in the close-up. Clear the
         * moving sleeve without recropping the actor or changing the FOV. */
        board_vp.r[1]=FVec4_Subtract(board_vp.r[1],FVec4_Scale(board_vp.r[3],36.f/200));
        board_vp.r[2]=FVec4_Scale(board_vp.r[2],1.45f);
        return;
    }
    C3D_FVec pivot=Mtx_MultiplyFVec4(vp,FVec4_New(root[3],root[7],root[11],1));
    if (pivot.w<=0) return;
    /* Fit the entire board into the right margin of the 400x225 viewport.
     * Its original projected width is about 139 / distance LCD pixels.
     * Keep the same scale on both axes and keep the figure centred. */
    float scale=.70f*pivot.w;
    const float target=344.f; /* Off-centre pivot leaves ~5 px at the right edge. */
    board_vp.r[1]=FVec4_Add(FVec4_Scale(vp->r[1],scale),
        FVec4_Scale(vp->r[3],1-target/200-scale*pivot.y/pivot.w));
    board_vp.r[0]=FVec4_Add(FVec4_Scale(vp->r[0],scale),
        FVec4_Scale(vp->r[3],-scale*pivot.x/pivot.w-.08f));
    /* Bring the displaced plaque into the foreground together, preserving
     * depth order between frame, lettering, gauges and glass. */
    board_vp.r[2]=FVec4_Scale(vp->r[2],2.f);
}

/* Project parallel cameras off axis. LCD x = 200*(1-clip.y/clip.w).
 * The two views coincide at screen_depth. At infinity the total disparity
 * is bounded in LCD pixels even during FOV changes. Row 3 and both vertical
 * frusta stay identical. Billboards and interaction rays use the central eye. */
static void stereo_projection(C3D_Mtx *vp,float pixels,float screen_depth)
{
    float offset=pixels/200.f;
    vp->r[1]=FVec4_Subtract(vp->r[1],FVec4_Scale(vp->r[3],offset));
    vp->r[1].w+=offset*screen_depth;
}

/* The shelf front is 4.5 m from the far camera. Bake the static wall
 * with extra coverage. The projection below maps the same world plane
 * through each current eye, including during lateral moves and lens changes. */
static bool prepare_plate(float slider)
{
    if (!original_post_plate_ready()) return false;
    if (!plate_quad) {
        C3D_Mtx view,proj;
        Mtx_LookAt(&view,FVec3_New(0,1.70f,.40f),FVec3_New(0,1.70f,-4.10f),FVec3_New(0,1,0),false);
        Mtx_PerspTilt(&proj,2*atanf(2.475f/4.50f),16.f/9.f,.03f,100.f,false);
        Mtx_Multiply(&plate_vp,&proj,&view);
        plate_quad=linearAlloc(4*(sizeof(RoomVertex)+sizeof(u32)));
        if (!plate_quad) return false;
        u32 *white=(u32*)(plate_quad+4);
        for (int i=0;i<4;i++) {
            float x=i&1 ? 4.4f : -4.4f,y=1.70f+(i&2 ? 2.475f : -2.475f);
            C3D_FVec p=Mtx_MultiplyFVec4(&plate_vp,FVec4_New(x,y,-4.10f,1));
            plate_quad[i]=(RoomVertex){x,y,-4.10f,(128.5f+112.5f*p.x/p.w)/256,
                                                   (256.f+200.f*p.y/p.w)/512};
            white[i]=0xffffffffu;
        }
        if (!room_buffer(&plate_buffer,plate_quad,white)) {
            linearFree(plate_quad);plate_quad=NULL;
            return false;
        }
        GSPGPU_FlushDataCache(plate_quad,4*(sizeof(RoomVertex)+sizeof(u32)));
    }
    /* Conservative coverage for both eyes. Extreme story cameras fall
     * back to the mesh path before a single edge could enter the LCD. */
    for (unsigned eye=0;eye<=(unsigned)(slider>0);eye++) for (int i=0;i<4;i++) {
        RoomVertex v=plate_quad[i];
        C3D_FVec p=Mtx_MultiplyFVec4(&eyes[eye],FVec4_New(v.x,v.y,v.z,1));
        if (p.w<=0 || (i&1 ? -p.y : p.y)<1.035f*p.w || (i&2 ? p.x : -p.x)<1.035f*p.w)
            return false;
    }
    return true;
}

static unsigned visible_items;
void original_scene_items(unsigned mask)
{
    if (mask==visible_items) return;
    visible_items=mask;
    view_cached=false;
    original_post_invalidate();
}

/* Only suppress drawing. The cached frustum set and interaction ray tests
 * must still see every instance, including objects behind other props. */
static void prepare_occlusion(void)
{
    const OcclusionPair *pair=occlusion_lookup(camera_eye);
    if (!pair || !pair->prop) return;
    memset(occluded,0,sizeof occluded);
    for (;pair->prop;++pair) {
        unsigned i=pair->prop;
        if (!submitted[i] || !submitted[pair->wall]) continue;
        const void *normals=NULL;
        if (original_outlines_surface(i,meshes[instances[i].mesh].info.vertices,&normals)) continue;
        occluded[i]=true;
        occlusion_active=true;
    }
}

void original_scene_prepare(const Walker *walker,const Round *round,const BoardFrame *score,unsigned time_ms,float slider,bool exploring,float dx,float dy)
{
    if (!ready) return;
    bool match=round!=NULL;
    memset(submitted_triangles,0,sizeof submitted_triangles);submitted_draws=input_triangles=cabinet_triangles=drawn_triangles=0;

    memcpy(camera_eye,header.eye,sizeof(camera_eye));
    memcpy(camera_target,header.target,sizeof(camera_target));
    if (!match && walker) {
        float angle,pitch;
        if (story_camera) {
            const StoryPose *p=story_camera;
            /* Move forward along the warp's heading, not world -Z. */
            float yaw=C3D_AngleFromDegrees(p->yaw),s=sinf(yaw),c=cosf(yaw);
            float forward=2.70f-walker->z;
            camera_eye[0]=p->x+walker->x*c+forward*s;
            camera_eye[1]=p->y;
            camera_eye[2]=p->z+walker->x*s-forward*c;
            angle=yaw+walker->yaw;
            pitch=C3D_AngleFromDegrees(p->pitch)+walker->pitch+.13f;
            /* Keep the down-facing Lose camera clear of the LookAt pole. */
            float limit=C3D_AngleFromDegrees(89.f);
            pitch=fmaxf(-limit,fminf(limit,pitch));
        } else {
            memcpy(camera_eye,header.search_eye,sizeof(camera_eye));
            memcpy(camera_target,header.search_target,sizeof(camera_target));
            float dx=camera_target[0]-camera_eye[0], dz=camera_target[2]-camera_eye[2];
            pitch=atan2f(camera_target[1]-camera_eye[1],sqrtf(dx*dx+dz*dz))+walker->pitch+0.13f;
            angle=atan2f(dx,-dz)+walker->yaw;
            camera_eye[0]+=walker->x;
            camera_eye[2]+=walker->z-2.7f;
        }
        camera_target[0]=camera_eye[0]+sinf(angle)*cosf(pitch);
        camera_target[1]=camera_eye[1]+sinf(pitch);
        camera_target[2]=camera_eye[2]-cosf(angle)*cosf(pitch);
    }
    const OriginalPresentationState *presentation=original_presentation_state();
    /* The conversation script warps the player before applying local
     * camera offsets. Keep the walking transform intact for the return. */
    if (presentation->puke) {
        /* LS_PukePlayer, 24,000 ticks/s. Unreal XYZ cm -> XZY metres. */
        float t=presentation->puke_ms*.001f;
        float a=fmaxf(0,fminf(1,(t-2.f)/.366667f)),b=fmaxf(0,fminf(1,(t-4.5f)/1.5f));
        a=a*a*(3-2*a);b=b*b*(3-2*b);
        float shake=t<2 || t>5.567f ? .2f : 0;
        float yaw=C3D_AngleFromDegrees(61-2.6f*b+shake*sinf(14*t));
        float pitch=C3D_AngleFromDegrees(-46.375f-20*a+86.375f*b+shake*sinf(19*t));
        camera_eye[0]=-14.14269f+.59348f*a;
        camera_eye[1]=-4.05253f-.87476f*a+.22222f*b;
        camera_eye[2]=-6.31346f-.32897f*a;
        camera_target[0]=camera_eye[0]+sinf(yaw)*cosf(pitch);
        camera_target[1]=camera_eye[1]+sinf(pitch);
        camera_target[2]=camera_eye[2]-cosf(yaw)*cosf(pitch);
    }
    bool seated=seated_talk && presentation->player_transform_revision;
    close_dialogue=seated && !match;
    if (seated) {
        const float *pos=presentation->player_location;
        float yaw=C3D_AngleFromDegrees(90.f+presentation->player_rotation[1]);
        float pitch=C3D_AngleFromDegrees(presentation->player_rotation[0]);
        camera_eye[0]=pos[0]*.01f-(close_dialogue ? .024f : 0);
        camera_eye[1]=pos[2]*.01f+(close_dialogue ? .91f : .89f);
        /* Keep the dialogue close-up inside the 400-pixel safe area.
         * The drink preview already has its own FOV and seat offset. */
        camera_eye[2]=pos[1]*.01f+(match ? 0.f : .26f);
        camera_target[0]=camera_eye[0]+sinf(yaw)*cosf(pitch);
        camera_target[1]=camera_eye[1]+sinf(pitch);
        camera_target[2]=camera_eye[2]-cosf(yaw)*cosf(pitch);
    }
    const float *offset=presentation->camera_offset;
    const float *rotation=presentation->camera_rotation;
    /* Blend the rig on the same clock as the offset. Waiting until
     * offset==0 used to pop to the near camera on the very last frame. */
    float pickup=match && round->phase==ROUND_REVEAL && header.magic[7]>='5' ?
                 original_camera_return() : 0.f;
    if (pickup>0) {
        for (unsigned i=0;i<3;++i) {
            camera_eye[i]+=(near_profile.eye[i]-camera_eye[i])*pickup;
            camera_target[i]+=(near_profile.target[i]-camera_target[i])*pickup;
        }
    }
    bool board_view=match && score && score->close;
    /* Status returns to the far rig from both skill selection and glass
     * selection. Leave the script offsets intact for the return trip. */
    const DrinkBoard *rack=original_drinks_board();
    /* The reversible shelf clock also drives the view. A quick second L
     * reverses from the current pose. Script motion continues underneath,
     * and both eyes see exactly the same mix. */
    float wide=match && round->phase==ROUND_PICK && rack->status ?
               (float)rack->elapsed/SHELF_MS : 0.f;
    wide=wide*wide*(3.f-2.f*wide);
    if (board_view) {
        /* BoardFaceToCamera uses its own eye. In particular, the preceding
         * CS_Search_BarDrink player offset would crop the top of the board
         * and make its four-corner widget visibility test fail. */
        const float board[3]={.60f,1.75f,-.63f};
        for (unsigned i=0;i<3;++i) {
            camera_target[i]+=board[i]-camera_eye[i];
            camera_eye[i]=board[i];
        }
    }
    if (!board_view && wide<1.f && (offset[0] || offset[1] || offset[2] || rotation[0] || rotation[1])) {
        float dx=camera_target[0]-camera_eye[0],dy=camera_target[1]-camera_eye[1],dz=camera_target[2]-camera_eye[2];
        float pitch=atan2f(dy,sqrtf(dx*dx+dz*dz)),yaw=atan2f(dx,-dz);
        /* CS_Search_BarDrink records SetCameraOffset in camera-local cm
           (forward, right, up). The rig's world offsets are baked into eye. */
        if (offset[0] || offset[1] || offset[2]) {
            /* DoorToBar compensates a 40 cm loss rig. Seated already restored its height. */
            float up_offset=offset[2]-(close_dialogue && offset[0]==90 && offset[1]==-60 && offset[2]==50 ? 40 : 0);
            float horizontal=offset[0]*cosf(pitch)-up_offset*sinf(pitch);
            float delta[3]={horizontal*sinf(yaw)+offset[1]*cosf(yaw),
                            offset[0]*sinf(pitch)+up_offset*cosf(pitch),
                            -horizontal*cosf(yaw)+offset[1]*sinf(yaw)};
            for (unsigned i=0;i<3;++i) {
                camera_eye[i]+=delta[i]*.01f;
                camera_target[i]+=delta[i]*.01f;
            }
        }
        if (rotation[0] || rotation[1]) {
            pitch+=C3D_AngleFromDegrees(rotation[0]);
            yaw+=C3D_AngleFromDegrees(rotation[1]);
            camera_target[0]=camera_eye[0]+sinf(yaw)*cosf(pitch);
            camera_target[1]=camera_eye[1]+sinf(pitch);
            camera_target[2]=camera_eye[2]-cosf(yaw)*cosf(pitch);
        }
    }
    if (wide>0 && wide<1) {
        for (unsigned i=0;i<3;i++) {
            camera_eye[i]+=(header.eye[i]-camera_eye[i])*wide;
            camera_target[i]+=(header.target[i]-camera_target[i])*wide;
        }
    }
    if (!board_view && presentation->camera_shake_remaining>0) {
        /* CameraShake_Common and CommonSlow use Y-only location noise.
         * Use a small 1D gradient table with a smooth end envelope. */
        static const float gradients[]={1,-1,.6f,-.8f,-1,.7f,1,-.7f};
        bool slow=strstr(presentation->camera_shake_rig,"Slow")!=NULL;
        float left=presentation->camera_shake_remaining;
        float t=(presentation->camera_shake_duration-left)*(slow ? 1.f : 10.f);
        unsigned k=(unsigned)t;
        t-=k;
        float mix=t*t*t*(t*(6*t-15)+10);
        float delta=(gradients[k&7]*t*(1-mix)+gradients[(k+1)&7]*(t-1)*mix)*
                    (slow ? .01f : .1f)*fminf(1,left*20);
        camera_eye[0]+=delta;
        camera_target[0]+=delta;
    }
    C3D_FVec eye=FVec3_New(camera_eye[0],camera_eye[1],camera_eye[2]);
    C3D_FVec target=FVec3_New(camera_target[0],camera_target[1],camera_target[2]);
    C3D_FVec up=FVec3_New(0,1,0);
    C3D_Mtx view,projection,vp;
    Mtx_LookAt(&view,eye,target,up,false);
    float fov=match || seated ? header.fov : header.search_fov;
    if (pickup>0) fov+=(near_profile.fov-fov)*pickup;
    if (!board_view && wide<1.f && presentation->camera_fov>1 && presentation->camera_fov<175) {
        float script_fov=2*atanf(tanf(C3D_AngleFromDegrees(presentation->camera_fov)*.5f)/(16.0f/9.0f))*180/(float)M_PI;
        fov=script_fov+(fov-script_fov)*wide;
    }
    /* The companion result leaves the wide search lens on the rig.
     * The two CS_Search close-ups use the same 90,-60,10 cm anchor. */
    if (close_dialogue && fabsf(offset[0]-90)<.1f && fabsf(offset[1]+60)<.1f)
        fov=header.fov;
    /* Original filmback is 24x13.5 with constrained aspect. The physical GPU
     * target is rotated: x spans LCD height and y spans LCD width. */
    Mtx_PerspTilt(&projection,C3D_AngleFromDegrees(fov),16.0f/9.0f,0.03f,100.0f,false);
    Mtx_Multiply(&vp,&projection,&view);
    scene_fov=fov;
    if (score) {
        project_score_board(&vp,board_view);
        if (score->tilt && board_root>=0) {
            /* Rotate the shared projection, so gauges, lettering and both
             * eyes follow the frame. Clip axes are swapped on the LCD. */
            const float *root=instances[board_root].transform;
            C3D_FVec p=Mtx_MultiplyFVec4(&board_vp,FVec4_New(root[3],root[7],root[11],1));
            if (p.w>0) {
                float a=C3D_AngleFromDegrees(score->tilt),c=cosf(a)-1,s=sinf(a);
                C3D_FVec w=board_vp.r[3];
                C3D_FVec up=FVec4_Subtract(board_vp.r[0],FVec4_Scale(w,p.x/p.w));
                C3D_FVec left=FVec4_Subtract(board_vp.r[1],FVec4_Scale(w,p.y/p.w));
                board_vp.r[0]=FVec4_Add(board_vp.r[0],FVec4_Add(FVec4_Scale(up,c),FVec4_Scale(left,s*200/112.5f)));
                board_vp.r[1]=FVec4_Add(board_vp.r[1],FVec4_Add(FVec4_Scale(left,c),FVec4_Scale(up,-s*112.5f/200)));
                board_vp.r[1]=FVec4_Add(board_vp.r[1],FVec4_Scale(w,-s*80/200));
            }
        }
    }
    // Same screen-space motion for both eyes. Keep the score and input rays stable.
    if (dx || dy) {
        vp.r[1]=FVec4_Subtract(vp.r[1],FVec4_Scale(vp.r[3],dx/200.f));
        vp.r[0]=FVec4_Subtract(vp.r[0],FVec4_Scale(vp.r[3],dy/112.5f));
    }
    eyes[0]=vp;
    float depth=board_view ? .55f : match ? 1.35f-.5f*pickup : .90f;
    float shift=(match ? 4.f : 3.5f)*slider;
    if (slider>0) {
        eyes[1]=vp;
        stereo_projection(&eyes[0],-shift,depth);
        stereo_projection(&eyes[1],shift,depth);
    }
    /* Resolve visibility once, before selecting a focus. Both the body
     * and the contour use this frame's camera and the same pulse sample. */
    if (shelf>=0) {
        instances[shelf].transform[3]=drink_board_x(rack);
        instances[shelf].transform[7]=drink_board_y(rack);
    }
    bool movie=match || (seated && original_events_animation_active() && media_texture(MEDIA_FAM));
    bool active_worlds[64]={0};
    int search_light=-1,search_backup=-1;
    for (unsigned i=0;i<header.worlds;++i) {
        const WorldInfo *world=&worlds[i];
        bool active=(world->mask&(match ? 2u : 4u))!=0;
        const char *short_name=strrchr(world->name,'/');
        short_name=short_name ? short_name+1 : world->name;
        for (unsigned j=0;j<presentation->sublevel_count;++j)
            if (!strcmp(presentation->sublevels[j].name,world->name) || !strcmp(presentation->sublevels[j].name,short_name))
                active=presentation->sublevels[j].visible;
        if (!strcmp(short_name,"LV_Sandbox_MainGame_Light_Search")) search_light=(int)i;
        if (!strcmp(short_name,"LV_Sandbox_MainGame_Light_Search_Backup")) search_backup=(int)i;
        active_worlds[i]=active;
    }
    /* These variants contain the same three Bone_1 instances at different
     * heights. The loss script chooses Backup, including on a resumed visit
     * where the sequence and its ShowSubLevel command are skipped. */
    if (!match && search_backup>=0 && search_light>=0) {
        if (loss_room) active_worlds[search_backup]=true;
        if (active_worlds[search_backup]) active_worlds[search_light]=false;
    }
    /* Same eye, sublevels and rig: only the board, rack and dynamic
     * character can change. Reuse the other model projections and culls. */
    bool previous_plate=plate_live;
    plate_live=match && !seated && presentation->focus_fstop>0 && prepare_plate(slider);
    if (plate_live && (memcmp(plate_worlds,active_worlds,sizeof active_worlds) ||
                       plate_aperture!=presentation->focus_fstop)) {
        memcpy(plate_worlds,active_worlds,sizeof active_worlds);
        plate_aperture=presentation->focus_fstop;
        plate_valid=false;
    }
    bool search_fam=key_wide_shot || presentation->fam_visible;
    bool reuse=view_cached && plate_live==previous_plate && slider==cached_slider && match==cached_match &&
               movie==cached_movie && cached_fam==search_fam &&
               !memcmp(&cached_view,&vp,sizeof vp) && !memcmp(cached_worlds,active_worlds,sizeof cached_worlds);
    stationary=(match || close_dialogue) && reuse;
    if (!stationary) original_post_invalidate();
    cached_slider=slider;cached_view=vp;cached_match=match;cached_movie=movie;
    cached_fam=search_fam;view_cached=true;
    memcpy(cached_worlds,active_worlds,sizeof cached_worlds);
    visible_count=0;
    for (unsigned i=0;i<header.instances;++i) {
        const Instance *instance=&instances[i];
        ArtMesh *m=&meshes[instance->mesh];
        bool baked=plate_live && (instance->flags&BATTLE_DISTANCE);
        if (baked && plate_valid) { submitted[i]=false;continue; }
        if (!baked && reuse && !(instance->flags&SCORE_BOARD) && (int)i!=shelf && (int)i!=shelf_light &&
            m->info.material!=0x80000000u) {
            if (submitted[i]) visible_ids[visible_count++]=i;
            continue;
        }
        submitted[i]=false;
        if (!active_worlds[instance->world]) continue;
        unsigned item=(instance->flags&ITEM_BITS)>>ITEM_SHIFT;
        if (item && !(item&visible_items)) continue;
        if ((int)i==shelf && !rack->elapsed) continue;
        if ((instance->flags&1u) && ((int)i!=shelf_light || !drink_board_light(rack))) continue;
        if ((instance->flags&SCORE_BOARD) && (!score || !(presentation->ui_visible & PRESENT_UI_BOARD))) continue;
        /* BP_BT0000 hides its movie and both sprite layers during search. */
        bool billboard=(instance->flags&SEARCH_BILLBOARD)!=0;
        if (billboard && (movie || !search_fam)) continue;
        if (m->info.material==0x80000000u && (!movie || original_sprites_fam_active() || !presentation->fam_visible)) continue;
        C3D_Mtx model;
        for (unsigned row=0;row<4;++row) {
            const float *t=&instance->transform[row*4];
            model.r[row]=FVec4_New(t[0],t[1],t[2],t[3]);
        }
        if (billboard) face_camera(&model);
        if (instance->flags&(LIQUID_FAM|LIQUID_PLAYER)) {
            float fill=score->column[(instance->flags&LIQUID_FAM) ? 0 : 1].fill;
            if (fill<=0) continue;
            /* Both SM_BoardLiquid_Wave cylinders start at Y=0, with
             * 39.47 cm of liquid at maximum. Do not scale the tube. */
            model.r[1].y*=fill;
        }
        /* Keep the entire re-positioned score plaque on the LCD plane.
         * A shared visible set keeps edge objects and focus consistent. */
        C3D_Mtx *left=eye_matrices+i;
        bool plaque=(instance->flags&SCORE_BOARD)!=0;
        Mtx_Multiply(left,baked ? &plate_vp : plaque ? &board_vp : &eyes[0],&model);
        submitted[i]=in_view(left,m);
        if (slider>0) {
            C3D_Mtx *right=left+header.instances;
            /* All model matrices are affine. The second MVP differs only
             * in LCD X, so no second full matrix product is necessary. */
            *right=*left;
            if (!plaque && !baked) stereo_projection(right,2*shift,depth);
            if (!submitted[i]) submitted[i]=in_view(right,m);
        }
        if (submitted[i]) visible_ids[visible_count++]=i;
    }
    occlusion_active=false;
    if (!match && walker && story_camera!=&enter_bar && !presentation->fullscreen_visible && !presentation->comic_mode &&
        !original_events_busy()) {
        original_outlines_prepare(camera_eye,camera_target,submitted,time_ms);
        if (exploring && occlusion_ready && !seated && slider>=0 && slider<=1 && fov>0 && fov<=51)
            prepare_occlusion();
    } else original_outlines_suspend();
}

void original_scene_draw(bool match,const BoardFrame *score,unsigned time_ms,bool right,SceneAA aa)
{
    if (!ready) return;
    current_vp=eyes[right];
    C3D_Mtx *projections=eye_matrices+(right ? header.instances : 0);
    const OriginalPresentationState *presentation=original_presentation_state();
    /* LCD y is reversed along PICA X. Bottom 8, top 7, like 2D movies. */
    if (aa!=AA_OFF) {
        plate_valid=false;
        unsigned columns=aa==AA_2X ? 400 : 800;
        unsigned start=(1024-columns)/2;
        C3D_SetViewport(32,start,450,columns);
        C3D_SetScissor(GPU_SCISSOR_NORMAL,32,start,482,start+columns);
    } else {
        C3D_SetViewport(8,0,225,400);
        C3D_SetScissor(GPU_SCISSOR_NORMAL,8,0,233,400);
    }
    /* Citro2D can leave its procedural texture on coordinate 1. */
    C3D_ProcTexBind(0,NULL);
    original_environment_apply(match,time_ms);
    C3D_BindProgram(&shader);
    C3D_SetAttrInfo(&attributes);
    C3D_CullFace(GPU_CULL_NONE);
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_ALL);
    C3D_AlphaTest(true,GPU_GREATER,8);
    for (unsigned i=0;i<6;++i) C3D_TexEnvInit(C3D_GetTexEnv(i));
    C3D_TexEnv *env=C3D_GetTexEnv(0);
    C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,GPU_PRIMARY_COLOR,0);
    C3D_TexEnvFunc(env,C3D_Both,GPU_MODULATE);
    unsigned mode=match ? 1 : 0,last_kind=0;
    if (lights) C3D_TexBind(1,&lightmap[mode]);
    float fog_origin=0;
    bool height_fog=original_environment_height_fog(C3D_GetTexEnv(1),&fog_origin);
    C3D_FVUnifSet(GPU_VERTEX_SHADER,fog_id,0,0,0,0);
    /* CS_Battle_Start focuses MainGameFam. Draw the room first and keep
     * its depth surface, then draw the movie, rack, board and sprites once. */
    float aperture=close_dialogue ? .48f : presentation->focus_fstop;
    bool focus=(match || close_dialogue) && aperture>0 && original_post_focus_available();
    bool use_plate=plate_live && focus;
    bool restored=focus && !use_plate && stationary && original_post_reuse(right,aperture);
    for (int layer=focus && !restored ? -1 : 0;layer<2;++layer) {
      if (layer<0 && use_plate && plate_valid) continue;
      unsigned pass=layer>0;
      if (focus && !restored && !layer) {
          original_environment_disable();
          if (!use_plate || !plate_valid) original_post_background(original_scene_bloom(match),aperture);
          if (!use_plate && stationary) original_post_capture(right,aperture);
          C3D_SetViewport(8,0,225,400);
          C3D_SetScissor(GPU_SCISSOR_NORMAL,8,0,233,400);
          C3D_BindProgram(&shader);
          C3D_SetAttrInfo(&attributes);
          for (unsigned j=0;j<6;j++) C3D_TexEnvInit(C3D_GetTexEnv(j));
          if (use_plate) {
              C3D_TexBind(0,original_post_plate(!plate_valid));
              if (!plate_valid) debug_log("PGSD battle backdrop captured triangles=%lu\n",(unsigned long)drawn_triangles);
              plate_valid=true;
              C3D_AlphaTest(false,GPU_ALWAYS,0);
              C3D_CullFace(GPU_CULL_NONE);
              C3D_DepthTest(true,GPU_ALWAYS,GPU_WRITE_ALL);
              C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
              C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,0,0);
              C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,camera_id,&current_vp);
              C3D_FVUnifSet(GPU_VERTEX_SHADER,uv_id,1,1,0,0);
              C3D_SetBufInfo(&plate_buffer);
              C3D_DrawArrays(GPU_TRIANGLE_STRIP,0,4);
              ++submitted_draws;drawn_triangles+=2;input_triangles+=2;
          }
          original_environment_apply(match,time_ms);
          C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,GPU_PRIMARY_COLOR,0);
          C3D_TexEnvFunc(env,C3D_Both,GPU_MODULATE);
          if (lights) C3D_TexBind(1,&lightmap[mode]);
          if (height_fog) original_environment_height_fog(C3D_GetTexEnv(1),&fog_origin);
          last_kind=0;
      }
      if (pass) {
          entry_split("opaque");
          original_environment_disable();
          if (height_fog) C3D_TexEnvInit(C3D_GetTexEnv(1));
      }
      for (unsigned n=0;n<visible_count;++n) {
        unsigned i=visible_ids[n];
        if (occlusion_active && occluded[i]) continue;
        const Instance *instance=&instances[i];
        ArtMesh *m=&meshes[instance->mesh];
        const bool billboard=(instance->flags&SEARCH_BILLBOARD)!=0;
        /* Keep solid pixels in the depth buffer. Blend only the remaining
         * coverage against the finished room in the transparent pass. */
        const bool blended=billboard ? pass!=0 : (m->info.material&0x60000000u)!=0;
        if (blended!=(pass!=0)) continue;
        if (focus && !pass) {
            bool foreground=(instance->flags&(SCORE_BOARD|TABLE_SURFACE|ITEM_BITS)) || m->info.material==0x80000000u ||
                            (int)i==shelf || (int)i==shelf_light;
            if (use_plate) foreground=!(instance->flags&BATTLE_DISTANCE);
            if (foreground!=(layer==0)) continue;
        }
        C3D_DepthTest(true,GPU_GEQUAL,blended ? GPU_WRITE_COLOR : GPU_WRITE_ALL);
        if (m->info.material&0x40000000u)
            C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE,GPU_ONE,GPU_ONE);
        else if (blended || m->info.material==0x80000000u)
            C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
        else C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_ONE,GPU_ZERO,GPU_ONE,GPU_ZERO);
        if (billboard) C3D_AlphaTest(true,pass ? GPU_LESS : GPU_EQUAL,255);
        else C3D_AlphaTest(true,GPU_GREATER,(m->info.material&0x10000000u) ? 84 : 8);
        if ((m->info.material&0x08000000u) || m->info.material==0x80000000u) C3D_CullFace(GPU_CULL_NONE);
        else {
            const float *t=instance->transform;
            float determinant=t[0]*(t[5]*t[10]-t[6]*t[9])-t[1]*(t[4]*t[10]-t[6]*t[8])+t[2]*(t[4]*t[9]-t[5]*t[8]);
            C3D_CullFace(determinant<0 ? GPU_CULL_FRONT_CCW : GPU_CULL_BACK_CCW);
        }
        C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,camera_id,&projections[i]);
        if (height_fog && !pass) {
            const float *y=&instance->transform[4];
            C3D_FVUnifSet(GPU_VERTEX_SHADER,fog_id,y[0]/8,y[1]/8,y[2]/8,y[3]/8+fog_origin);
        }
        const unsigned kind=lights ? lights[i].kind : 0;
        if (kind!=last_kind) {
            bool mapped=kind==LIGHT_ATLAS;
            C3D_SetAttrInfo(mapped ? &atlas_attributes : &attributes);
            C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE0,mapped ? GPU_TEXTURE1 : GPU_PRIMARY_COLOR,0);
            C3D_TexEnvFunc(env,C3D_Alpha,mapped ? GPU_REPLACE : GPU_MODULATE);
            C3D_TexEnvScale(env,C3D_RGB,kind ? GPU_TEVSCALE_2 : GPU_TEVSCALE_1);
            C3D_DirtyTexEnv(env);
            last_kind=kind;
        }
        if (kind==LIGHT_VERTEX) {
            LightDraw *d=&lights[i];
            if (d->mode!=mode) {
                size_t bytes=m->info.vertices*sizeof(*d->colours);
                memcpy(d->colours,lit_colour[mode]+d->first,bytes);
                GSPGPU_FlushDataCache(d->colours,bytes);
                d->mode=mode;
            }
            C3D_SetBufInfo(&d->buffer);
        } else C3D_SetBufInfo(&m->buffer);
        float uv[4]={1,1,0,0};
        bool gauge=instance->flags&(LIQUID_FAM|LIQUID_PLAYER);
        unsigned side=(instance->flags&LIQUID_PLAYER)!=0;
        C3D_Tex *liquid=gauge ? liquid_texture(side,score->column[side].fill,time_ms) : NULL;
        if (liquid) C3D_TexBind(0,liquid);
        else if (m->info.material==0x80000000u) {
            C3D_Tex *texture=media_texture(MEDIA_FAM);
            if (!texture) continue;
            C3D_TexBind(0,texture);
            media_uv(MEDIA_FAM,uv);
        } else {
            unsigned texture=m->info.material&0x07ffffffu;
            if (!textures[texture].data && !load_texture(texture)) continue;
            C3D_TexBind(0,&textures[texture]);
        }
        C3D_FVUnifSet(GPU_VERTEX_SHADER,uv_id,uv[0],uv[1],uv[2],uv[3]);
        /* BaseM_UnLitMasked_RemovePostProcess bypasses the room fog. */
        bool unlit_texture=(instance->flags&(RULE_STICKER|ITEM_BITS))!=0;
        bool portrait=close_dialogue && portrait_lane && m->info.material==0x80000000u && !kind;
        bool unlit=(portrait || billboard || gauge || unlit_texture) && height_fog && !pass;
        if (unlit) C3D_TexEnvInit(C3D_GetTexEnv(1));
        if (portrait) {
            C3D_SetBufInfo(&portrait_buffer);
            C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE0,GPU_CONSTANT,0);
            C3D_TexEnvColor(env,0xffded8deu);
            C3D_DirtyTexEnv(env);
            C3D_TexEnv *ink=C3D_GetTexEnv(2);
            C3D_TexEnvSrc(ink,C3D_RGB,GPU_PREVIOUS,GPU_PRIMARY_COLOR,0);
            C3D_TexEnvFunc(ink,C3D_RGB,GPU_ADD);
        }
        if (gauge || unlit_texture) {
            /* Keep the plain glow as a fallback if linear memory is low. */
            C3D_TexEnv *ink=C3D_GetTexEnv(2);
            C3D_TexEnvSrc(ink,C3D_RGB,unlit_texture || liquid ? GPU_TEXTURE0 : GPU_CONSTANT,0,0);
            C3D_TexEnvFunc(ink,C3D_RGB,GPU_REPLACE);
            if (gauge && !liquid) C3D_TexEnvColor(ink,side ? 0xffecfab8u : 0xffd7b8f6u);
        }
        if (instance->flags&MIRROR_FINISH) mirror_falloff(instance,projections[i].r[3].w);
        const void *normals=NULL;
        const GlowSurface *tint=original_outlines_surface(i,m->info.vertices,&normals);
        if (tint) surface_begin(tint,instance,normals,kind==LIGHT_ATLAS,env);
        // Both eyes use the same depth and index list. Retain full detail
        // near the eye and on interactables with a separate outline pass.
        bool far=false;
        if (m->far_indices && !tint) {
            const float *a=instance->transform;
            float scale2=fmaxf(a[0]*a[0]+a[4]*a[4]+a[8]*a[8],
                fmaxf(a[1]*a[1]+a[5]*a[5]+a[9]*a[9],a[2]*a[2]+a[6]*a[6]+a[10]*a[10]));
            C3D_FVec row=eye_matrices[i].r[3];
            float depth=row.w+row.x*m->centre[0]+row.y*m->centre[1]+row.z*m->centre[2];
            float limit=fmaxf(.85f,200.f*m->far_error*sqrtf(scale2));
            far=depth>limit;
        }
        u32 count=far ? m->far_count : m->info.indices;
        C3D_DrawElements(GPU_TRIANGLES,count,C3D_UNSIGNED_SHORT,far ? m->far_indices : m->indices);
        if (!submitted_draws) entry_split("first");
        if (tint) surface_end(kind==LIGHT_ATLAS,env);
        if (portrait) {
            C3D_TexEnvSrc(env,C3D_RGB,GPU_TEXTURE0,GPU_PRIMARY_COLOR,0);
            C3D_DirtyTexEnv(env);
        }
        if ((instance->flags&MIRROR_FINISH) || gauge || unlit_texture || portrait) C3D_TexEnvInit(C3D_GetTexEnv(2));
        if (unlit) original_environment_height_fog(C3D_GetTexEnv(1),&fog_origin);
        input_triangles+=m->info.indices/3;
        drawn_triangles+=count/3;
        if (m->cabinet) cabinet_triangles+=count/3;
        submitted_triangles[instance->mesh]+=count/3;++submitted_draws;
      }
    }
    original_outlines_draw(&current_vp,scene_fov);
    C3D_AlphaTest(false,GPU_ALWAYS,0);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
}

void original_scene_close(void)
{
    if (plate_quad) linearFree(plate_quad);
    plate_quad=NULL;plate_live=plate_valid=false;
    if (portrait_lane) linearFree(portrait_lane);
    portrait_lane=NULL;
    ready=false;
    view_cached=false;
    story_camera=NULL;
    original_outlines_close();
    if (surface_program.vertexShader) shaderProgramFree(&surface_program);
    if (surface_binary) DVLB_Free(surface_binary);
    surface_binary=NULL;
    surface_program=(shaderProgram_s){0};
    free(eye_matrices); eye_matrices=NULL;
    for (unsigned j=0;j<2;++j) {
        if (tubes[j].texture.data) C3D_TexDelete(&tubes[j].texture);
        tubes[j]=(TubeMaterial){0};
        if (lightmap[j].data) C3D_TexDelete(&lightmap[j]);
        free(lit_colour[j]);
        lit_colour[j]=NULL;
    }
    memset(lightmap,0,sizeof lightmap);
    if (lights) for (unsigned i=0;i<header.instances;++i)
        if (lights[i].colours) linearFree(lights[i].colours);
    free(lights);lights=NULL;
    if (meshes) for (unsigned i=0;i<header.meshes;++i) {
        if (meshes[i].owns && meshes[i].vertices) linearFree(meshes[i].vertices);
        if (meshes[i].owns && meshes[i].base) linearFree(meshes[i].base);
        if (meshes[i].owns && meshes[i].indices) linearFree(meshes[i].indices);
    }
    if (textures) for (unsigned i=0;i<header.textures;++i)
        if (textures[i].data && !texture_alias[i]) C3D_TexDelete(&textures[i]);
    memset(texture_alias,0,sizeof texture_alias);
    if (shader.vertexShader) shaderProgramFree(&shader);
    if (binary) DVLB_Free(binary);
    free(meshes); free(instances); free(textures); free(texture_info); free(worlds);
    meshes=NULL; instances=NULL; textures=NULL; texture_info=NULL; binary=NULL;
    worlds=NULL;
    shader=(shaderProgram_s){0};
    memset(&header,0,sizeof(header));
}
