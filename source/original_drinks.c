#include "original_drinks.h"
#include <stdint.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef ORIGINAL_DRINKS_TEST
#include "original_drinks_shader.h"
#include "original_cups.h"
#include "story_flow.h"
#include "original_sprites.h"
#include "original_ui.h"
#include "packed_image.h"
#include <citro2d.h>
#endif

typedef struct { char magic[8]; uint32_t drinks,geometries,vertices,planes,templates; } Header;
typedef struct { int32_t id,alcohol,tp; uint32_t flags; char texture[24]; } Drink;
typedef struct { uint32_t first,count; } Geometry;
typedef struct { uint32_t rate,strong,weak; } DeckTemplate;
typedef struct { float position[3],uv[2]; } Vertex;
static Header header;
static Drink drinks[32];
static Geometry geometry[2];
static DeckTemplate templates[8];
static float planes[54][16],label_style[7];
static char numbers[24],aura[24],labels[3][128];
static unsigned cup_ids[3],deck_ids[6],deck_count;
static int deck_alcohol[6];
static DrinkBoard board;
DrinkBoard *original_drinks_board(void) { return &board; }
static Vertex *vertices;
static bool loaded,attempted;
#ifndef ORIGINAL_DRINKS_TEST
static bool gpu_ready;
static DVLB_s *binary;
static shaderProgram_s shader;
static C3D_BufInfo buffer;
static C3D_AttrInfo attributes;
static int camera_id,colour_id,uv_id;
#endif

static const Drink *drink(unsigned id)
{
    for (unsigned i=0;i<header.drinks;++i) if ((unsigned)drinks[i].id==id) return &drinks[i];
    return NULL;
}

bool original_drinks_init(void)
{
    if (attempted) return loaded;
    attempted=true;
    FILE *file=fopen("romfs:/drinks/drinks.bin","rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) file=fopen("sdmc:/3ds/PGSD_3DS/assets/drinks/drinks.bin","rb");
#endif
    if (!file) return false;
    bool ok=fread(&header,sizeof(header),1,file)==1 && !memcmp(header.magic,"PGDRK001",8) &&
        header.drinks && header.drinks<=32 && header.geometries==2 && header.vertices<=2048 &&
        header.planes==54 && header.templates && header.templates<=8;
    if (ok) ok=fread(drinks,sizeof(Drink),header.drinks,file)==header.drinks &&
        fread(geometry,sizeof(Geometry),2,file)==2 && fread(planes,sizeof(planes),1,file)==1 &&
        fread(templates,sizeof(DeckTemplate),header.templates,file)==header.templates &&
        fread(numbers,sizeof(numbers),1,file)==1 && fread(aura,sizeof(aura),1,file)==1 &&
        fread(label_style,sizeof(label_style),1,file)==1;
    if (ok) {
#ifdef ORIGINAL_DRINKS_TEST
        vertices=malloc(header.vertices*sizeof(Vertex));
#else
        vertices=linearAlloc(header.vertices*sizeof(Vertex));
#endif
        ok=vertices && fread(vertices,sizeof(Vertex),header.vertices,file)==header.vertices && fgetc(file)==EOF;
    }
    fclose(file);
    for (unsigned i=0;ok && i<2;++i) ok=geometry[i].first<=header.vertices && geometry[i].count%3==0 &&
        geometry[i].count<=header.vertices-geometry[i].first;
    for (unsigned i=0;ok && i<header.drinks;++i) ok=drinks[i].id>0 && drinks[i].texture[23]==0;
    for (unsigned i=0;ok && i<header.templates;++i) ok=templates[i].strong<=6 &&
        templates[i].weak==6-templates[i].strong && templates[i].rate<=10000;
    ok=ok && numbers[23]==0 && aura[23]==0;
    if (!ok) { original_drinks_close();attempted=true;return false; }
    loaded=true;
    return true;
}

void original_drinks_close(void)
{
#ifndef ORIGINAL_DRINKS_TEST
    if (gpu_ready) shaderProgramFree(&shader);
    if (binary) DVLB_Free(binary);
    binary=NULL;gpu_ready=false;
    if (vertices) linearFree(vertices);
#else
    free(vertices);
#endif
    vertices=NULL;loaded=attempted=false;deck_count=0;
    memset(labels,0,sizeof(labels));
}

static uint32_t random_draw(Round *r)
{
    r->rng+=UINT32_C(0x9e3779b9);
    uint32_t n=r->rng;
    n=(n^(n>>16))*UINT32_C(0x7feb352d);
    n=(n^(n>>15))*UINT32_C(0x846ca68b);
    return n^(n>>16);
}

static unsigned below(Round *r,uint32_t limit)
{
    uint32_t threshold=(uint32_t)(0u-limit)%limit,value;
    do value=random_draw(r); while(value<threshold);
    return value%limit;
}

bool original_drinks_set_group_ids(const unsigned ids[3],Round *r)
{
    if (!ids || !r || !original_drinks_init()) return false;
    const Drink *source[3];
    for (unsigned i=0;i<3;++i) if (!(source[i]=drink(ids[i]))) return false;
    for (unsigned i=0;i<3;++i) {
        r->drink_ids[i]=cup_ids[i]=ids[i];r->cups[i]=source[i]->alcohol;r->combo[i]=source[i]->alcohol;
        labels[i][0]=0;
    }
    for (unsigned i=1;i<3;++i) for (unsigned j=i;j>0 && r->combo[j]<r->combo[j-1];--j) {
        int value=r->combo[j];r->combo[j]=r->combo[j-1];r->combo[j-1]=value;
    }
    return true;
}

bool original_drinks_set_deck_ids(const unsigned *ids,unsigned count)
{
    if (!ids || !count || count>6 || !original_drinks_init()) return false;
    const Drink *source[6];
    for (unsigned i=0;i<count;++i) if (!(source[i]=drink(ids[i]))) return false;
    for (unsigned i=0;i<count;++i) deck_alcohol[i]=source[i]->alcohol;
    memcpy(deck_ids,ids,count*sizeof(unsigned));deck_count=count;
    return true;
}

/* Mix within an alcohol class only. The native per-bottle rates are absent,
 * so give each unlocked identity one ticket and a boosted identity two. */
static unsigned bottle_id(Round *r,unsigned base,unsigned unlocked,unsigned boost)
{
    if (!unlocked || (base!=10 && base!=20)) return base;
    unsigned choices[15]={base},count=1;
    for (unsigned j=0;j<7;++j) if (unlocked&(1u<<j)) {
        unsigned id=50+j*10;
        const Drink *d=drink(id);
        if (!d || d->alcohol!=drink(base)->alcohol) continue;
        choices[count++]=id;
        if (boost&(1u<<j)) choices[count++]=id;
    }
    return count==1 ? base : choices[below(r,count)];
}

static bool deal_pool(Round *r,const DeckTemplate *patterns,unsigned size,unsigned weak,unsigned strong,
                      unsigned unlocked,unsigned boost,unsigned transform)
{
    const Drink *low=drink(weak),*high=drink(strong);
    if (!low || !high) return false;
    unsigned total=0;
    for (unsigned i=0;i<size;++i) total+=patterns[i].rate;
    if (!total) return false;
    unsigned roll=below(r,total),chosen=0;
    for (;chosen+1<size && roll>=patterns[chosen].rate;++chosen) roll-=patterns[chosen].rate;
    unsigned ids[6],count=0;
    for (unsigned i=0;i<patterns[chosen].weak;++i) ids[count++]=weak;
    for (unsigned i=0;i<patterns[chosen].strong;++i) ids[count++]=strong;
    for (unsigned i=0;i<count;++i) {
        unsigned id=bottle_id(r,ids[i],unlocked,boost);
        if (transform==3 && below(r,100)<30) id=30;
        if (transform==4 && (id==10 || (drink(id)->alcohol==5 && below(r,100)<20))) id=40;
        if (transform==6 && id==20) id=120;
        ids[i]=id;
    }
    /* The three-bottle preview shows the mixture without exposing cup order. */
    if (count==3) {
        /* A transform can make a weak slot stronger than a strong one. */
        unsigned preview[3]={ids[0],ids[1],ids[2]};
        if (transform) {
            for (int i=1;i<3;i++) for (int j=i;j>0;j--) {
                unsigned a=preview[j-1],b=preview[j];
                if ((a==120 ? r->cpu_heat : drink(a)->alcohol)<=(b==120 ? r->cpu_heat : drink(b)->alcohol)) break;
                preview[j-1]=b;preview[j]=a;
            }
        } else if (low->alcohol>high->alcohol) { preview[0]=ids[2];preview[2]=ids[0]; }
        if (!original_drinks_set_deck_ids(preview,3)) return false;
    }
    for (unsigned i=count-1;i>0;--i) { unsigned j=below(r,i+1),value=ids[i];ids[i]=ids[j];ids[j]=value; }
    if (count==6 && !original_drinks_set_deck_ids(ids,6)) return false;
    return original_drinks_set_group_ids(ids,r);
}

static bool deal(Round *r,const DeckTemplate *patterns,unsigned size,unsigned weak,unsigned strong)
{
    return deal_pool(r,patterns,size,weak,strong,0,0,0);
}

bool original_drinks_deal(Round *r)
{
    return r && original_drinks_init() && deal(r,templates,header.templates,10,20);
}

#if !defined(ORIGINAL_DRINKS_TEST) || defined(STORY_DRINK_RULES)
#define STORY_DRINK_RULES 1
#include "story_rules.h"
bool original_drinks_story_deal(Round *r)
{
    return original_drinks_rule_deal(r,0);
}

bool original_drinks_rule_deal(Round *r,unsigned rule_id)
{
    return original_drinks_soul_deal(r,rule_id,0,0);
}

bool original_drinks_soul_deal(Round *r,unsigned rule_id,unsigned unlocked,unsigned boost)
{
    return original_drinks_fam_deal(r,rule_id,0,unlocked,boost);
}

bool original_drinks_fam_deal(Round *r,unsigned rule,unsigned partner,unsigned unlocked,unsigned boost)
{
    unsigned weak=STORY_WEAK_ID,strong=STORY_STRONG_ID;
    int multiplier=1;
    unsigned transform=0;
    for (int i=0;i<2;i++) switch (i ? partner : rule) {
        case 1:multiplier=2;break;
        case 2:multiplier=3;break;
        case 3:case 4:case 6:transform=i ? partner : rule;break;
        case 8:weak=40;break;
        case 11:weak=30;strong=40;break;
        case 0:case 7:case 9:case 12:case 13:case 14:case 15:case 17:case 19:break;
        default:return false;
    }
    if (!r || !original_drinks_init() ||
        !deal_pool(r,story_patterns,sizeof(story_patterns)/sizeof(*story_patterns),weak,strong,unlocked,boost,transform)) return false;
    if (transform==6) {
        for (unsigned i=0;i<3;i++) {
            if (deck_ids[i]==120) deck_alcohol[i]=r->cpu_heat;
            if (r->drink_ids[i]==120) r->cups[i]=r->cpu_heat;
            r->combo[i]=deck_alcohol[i];
        }
    }
    if (multiplier==1) return true;
    for (unsigned i=0;i<3;++i) {
        r->cups[i]*=multiplier;
        r->combo[i]*=multiplier;
        deck_alcohol[i]*=multiplier;
    }
    return true;
}
#endif

unsigned original_drinks_cup_id(unsigned cup) { return cup<3 ? cup_ids[cup] : 0; }
unsigned original_drinks_special_count(void)
{
    unsigned total=0;
    for (unsigned i=0;i<deck_count;++i) {
        const Drink *d=drink(deck_ids[i]);
        if (d && (d->flags&1)) ++total;
    }
    return total;
}
void original_drinks_set_glass_label(unsigned cup,const char *label)
{
    if (cup<3) snprintf(labels[cup],sizeof(labels[cup]),"%s",label ? label : "");
}

#ifndef ORIGINAL_DRINKS_TEST
static bool gpu_init(void)
{
    if (gpu_ready) return true;
    binary=DVLB_ParseFile((uint32_t*)original_drinks_shader,sizeof(original_drinks_shader));
    if (!binary || R_FAILED(shaderProgramInit(&shader)) || R_FAILED(shaderProgramSetVsh(&shader,&binary->DVLE[0]))) return false;
    camera_id=shaderInstanceGetUniformLocation(shader.vertexShader,"camera");
    colour_id=shaderInstanceGetUniformLocation(shader.vertexShader,"colour");
    uv_id=shaderInstanceGetUniformLocation(shader.vertexShader,"uv_transform");
    AttrInfo_Init(&attributes);AttrInfo_AddLoader(&attributes,0,GPU_FLOAT,3);AttrInfo_AddLoader(&attributes,1,GPU_FLOAT,2);
    BufInfo_Init(&buffer);
    gpu_ready=BufInfo_Add(&buffer,vertices,sizeof(Vertex),2,0x10)>=0 && camera_id>=0 && colour_id>=0 && uv_id>=0;
    return gpu_ready;
}

static void model(unsigned index,C3D_Mtx *matrix)
{
    for (unsigned r=0;r<4;++r) { const float *v=planes[index]+4*r;matrix->r[r]=FVec4_New(v[0],v[1],v[2],v[3]); }
    /* Parent only bottle planes, their auras and their three number planes to
     * Point00/01/02. Keep each child's original local transform. */
    if (deck_count==3 && (index<12 || (index>=30 && index<39))) {
        unsigned slot=index<12 ? index%6 : (index-30)/3;
        float position[3];
        drink_board_point(&board,slot,position);
        for (unsigned r=0;r<3;++r)
            matrix->r[r].w+=position[r]-planes[slot][4*r+3];
    } else if ((index>=12 && index<30) || (index>=48 && index<54)) {
        float offset[3];
        original_cups_displacement(index<30 ? (index-12)/6 : (index-48)/2,offset);
        for (unsigned r=0;r<3;++r) matrix->r[r].w+=offset[r];
    }
}

static void draw_plane(const C3D_Mtx *vp,unsigned plane,unsigned mesh,const char *texture,unsigned frame)
{
    C3D_Tex *tex=NULL;float uv[4];
    if (!original_sprites_array_frame(texture,frame,&tex,uv)) return;
    C3D_Mtx transform,mvp;model(plane,&transform);Mtx_Multiply(&mvp,vp,&transform);
    unsigned first=geometry[mesh].first,count=geometry[mesh].count;
    C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,camera_id,&mvp);
    C3D_FVUnifSet(GPU_VERTEX_SHADER,uv_id,uv[0],uv[1],uv[2],uv[3]);
    C3D_TexBind(0,tex);
    C3D_DrawArrays(GPU_TRIANGLES,first,count);
}

static void draw_number(const C3D_Mtx *vp,unsigned base,int value,bool focused,bool known)
{
    unsigned shift=focused ? 11 : 0;
    unsigned absolute=(unsigned)(value<0 ? -value : value);
    if (!known || (value>=0 && value<10)) draw_plane(vp,base,1,numbers,(known ? absolute : 10)+shift);
    else {
        draw_plane(vp,base+1,1,numbers,value<0 ? (focused ? 23 : 22) : absolute/10%10+shift);
        draw_plane(vp,base+2,1,numbers,absolute%10+shift);
    }
}

void original_drinks_draw(const Round *r,const C3D_Mtx *vp,unsigned time_ms,unsigned hidden,bool preview)
{
    (void)time_ms;
    if (!r || !vp || !original_drinks_init() || !original_sprites_available()) return;
    if (!gpu_init()) return;
    C3D_BindProgram(&shader);C3D_SetAttrInfo(&attributes);C3D_SetBufInfo(&buffer);
    C3D_FVUnifSet(GPU_VERTEX_SHADER,colour_id,1,1,1,1);
    C3D_CullFace(GPU_CULL_NONE);C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_COLOR);
    C3D_AlphaTest(true,GPU_GREATER,8);
    C3D_AlphaBlend(GPU_BLEND_ADD,GPU_BLEND_ADD,GPU_SRC_ALPHA,GPU_ONE_MINUS_SRC_ALPHA,GPU_ONE,GPU_ONE_MINUS_SRC_ALPHA);
    for (unsigned i=0;i<6;++i) C3D_TexEnvInit(C3D_GetTexEnv(i));
    C3D_TexEnv *env=C3D_GetTexEnv(0);C3D_TexEnvSrc(env,C3D_Both,GPU_TEXTURE0,GPU_PRIMARY_COLOR,0);C3D_TexEnvFunc(env,C3D_Both,GPU_MODULATE);
    bool rack=board.active ? board.elapsed>0 : r->phase==ROUND_GROUP;
    if (rack) {
        for (unsigned i=0;i<deck_count;++i) {
            unsigned n=deck_count==3 ? 2-i : i;
            const Drink *d=drink(deck_ids[n]);if (!d) continue;
            if (d->flags&1) draw_plane(vp,6+i,0,aura,0);
            /* Rack spotlight on bottle glass only. Keep labels and
             * transparent texels out of the exposure adjustment. */
            if (drink_board_light(&board)) {
                C3D_TexEnv *lamp=C3D_GetTexEnv(1);
                C3D_TexEnvSrc(lamp,C3D_RGB,GPU_PREVIOUS,GPU_CONSTANT,0);
                C3D_TexEnvFunc(lamp,C3D_RGB,GPU_MODULATE);
                C3D_TexEnvColor(lamp,C2D_Color32(192,163,173,255));
                C3D_TexEnvScale(lamp,C3D_RGB,GPU_TEVSCALE_2);
            }
            draw_plane(vp,i,0,d->texture,0);
            C3D_TexEnvInit(C3D_GetTexEnv(1));
            draw_number(vp,30+i*3,deck_alcohol[n],false,true);
        }
    }
    /* The status view shows the unshuffled assortment on the left and
     * only publicly known strengths above the actual shuffled glasses. */
    if ((!rack || (board.status && board.show)) && r->phase!=ROUND_GROUP) {
        for (unsigned i=0;i<3;++i) {
            if (labels[i][0] || (hidden&(1u<<i))) continue;
            bool focused=r->phase==ROUND_PICK && r->focus==(int)i;
            int value=preview && deck_count==3 ? deck_alcohol[(i+1)%3] : round_visible(r,(int)i);
            draw_number(vp,12+i*6+(focused ? 3 : 0),value,focused,value!=ROUND_HIDDEN);
        }
    }
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_ALL);C3D_AlphaTest(false,GPU_ALWAYS,0);
}

static bool project(const C3D_Mtx *vp,C3D_FVec point,float *x,float *y)
{
    C3D_FVec clip=Mtx_MultiplyFVec4(vp,point);
    if (clip.w<=0) return false;
    /* Mtx_PerspTilt rotates the GPU target ninety degrees. */
    *x=200*(1-clip.y/clip.w);*y=7+112.5f*(1-clip.x/clip.w);
    return *x>=-100 && *x<=500 && *y>=-100 && *y<=340;
}

/* Retain each frame's pivot. Fitting the cropped rectangles independently
 * would turn tiny sparks into full-size flashes and flatten the coin. */
static bool flipbook(const char *id,unsigned frame,float x,float y,float scale,float alpha)
{
    C3D_Tex *tex;
    float uv[4],box[4];
    if (!original_sprites_flipbook(id,frame,&tex,uv,box)) return false;
    unsigned w=(unsigned)(uv[0]*tex->width),h=(unsigned)(uv[1]*tex->height);
    if (!w || !h) return false;
    Tex3DS_SubTexture sub={w,h,uv[2],uv[3]+uv[1],uv[2]+uv[0],uv[3]};
    C2D_ImageTint tint;
    /* Approximate the bright masked flame seen through the PC post pass. */
    float white=!strcmp(id,"bb6fc4f3bc580b8f") ? .49f : 0;
    C2D_PlainImageTint(&tint,C2D_Color32(255,255,255,(u8)(255*alpha)),white);
    return C2D_DrawImageAt((C2D_Image){tex,&sub},x+box[0]*scale,y+box[1]*scale,0,&tint,
                           (box[2]-box[0])*scale/w,-(box[3]-box[1])*scale/h);
}

void original_drinks_fam_cut(const char *clip,unsigned age)
{
    if (!clip || age>=1417) return;
    int dim=age<1125 ? 184 : age<1265 ? (1265-age)*184/140 : 0;
    if (dim) C2D_DrawRectSolid(0,7,0,400,225,C2D_Color32(8,0,9,dim));
    flipbook(clip,age*24/1000,200,119.5f,225.f/14.4f,1);
}

bool original_drinks_coin(unsigned rank,unsigned frame,float x,float y,float diameter)
{
    static const char *const clips[]={"97fd68411e6da90f","13a74b806d32dcba","fab00841f4894121","7353caec644c38b8"};
    return flipbook(clips[rank&3],frame,x,y,diameter/10.f,1);
}

void original_drinks_swirl(unsigned elapsed,float opacity)
{
    /* CS_Trick_MadnessBell_Reaction: loop at 15 fps, height 220%. */
    if (opacity>0) flipbook("17b92063f7d45155",(elapsed*15/1000)%35,200,119.5f,225*2.2f/20,opacity);
}

void original_drinks_fate_break(unsigned elapsed)
{
    /* CS_EVENT_230_00 uses PF_TRICKEFFECT_HAMMER_A on both choices. */
    for (unsigned i=0;i<2;i++)
        flipbook("d644b4932e4ec63e",elapsed*24/1000,i ? 250 : 150,136,8.f,1);
}

void original_drinks_effect(const C3D_Mtx *vp,unsigned id,unsigned mask,unsigned elapsed)
{
    const char *clip;
    unsigned fps;
    switch (id) {
    case TRICK_CHECK:clip="bb6fc4f3bc580b8f";fps=24;break;
    case TRICK_BLESS:clip="a37940f8f4865bd1";fps=15;break;
    case TRICK_BREAK:clip="d644b4932e4ec63e";fps=24;break;
    case TRICK_COIN:clip="a3a75ea319ecd587";fps=15;break;
    default:return;
    }
    /* BP_Glass.PaperFlipbook_OpenToPlayer is 16 cm above the pivot,
     * with uniform scale .06. Project afresh for each stereo eye. */
    for (unsigned i=0;i<3;++i) if (mask&(1u<<i)) {
        float centre=((float)i-1)*.26f,x,y,edge,unused;
        /* RemoveGlass spawns a separate actor 20 cm above the cup. */
        float height=id==TRICK_BREAK ? 1.51f : 1.47f;
        if (project(vp,FVec4_New(centre,height,-1.4f,1),&x,&y) &&
            project(vp,FVec4_New(centre+.06f,height,-1.4f,1),&edge,&unused))
            flipbook(clip,elapsed*fps/1000,x,y,fabsf(edge-x),1);
    }
}

void original_drinks_labels(const Round *r,const C3D_Mtx *vp)
{
    if (!r || !vp || !loaded || r->phase==ROUND_GROUP) return;
    for (unsigned i=0;i<3;++i) {
#ifdef PGSD_BATTLE_TOUCH
        bool mark=board.status && board.show && r->phase==ROUND_PICK && round_visible(r,(int)i)!=ROUND_HIDDEN;
        if (mark) {
            /* NS_Glass is 10 cm below the glass flipbook origin. Project
             * the mat mark with this eye, not the centre camera. */
            float x,y,edge,unused;
            float centre=((float)i-1.f)*.26f;
            if (project(vp,FVec4_New(centre,1.21f,-1.4f,1),&x,&y) &&
                project(vp,FVec4_New(centre+.13f,1.21f,-1.4f,1),&edge,&unused)) {
                float span=2*fabsf(edge-x);
                original_ui_known_ring(x,y,span,span*.34f);
            }
        }
#endif
        if (!labels[i][0]) continue;
        bool focused=r->phase==ROUND_PICK && r->focus==(int)i;
        C3D_Mtx transform;model(48+i*2+(focused ? 1 : 0),&transform);
        C3D_FVec origin=Mtx_MultiplyFVec4(&transform,FVec4_New(0,0,0,1));
        C3D_FVec top=Mtx_MultiplyFVec4(&transform,FVec4_New(0,label_style[2],0,1));
        C3D_FVec edge=Mtx_MultiplyFVec4(&transform,FVec4_New(0,0,label_style[0]*.5f,1));
        float x,y,tx,ty,ex,ey;
        if (!project(vp,origin,&x,&y) || !project(vp,top,&tx,&ty) || !project(vp,edge,&ex,&ey)) continue;
        float height=fmaxf(5,hypotf(tx-x,ty-y)),width=fmaxf(20,2*hypotf(ex-x,ey-y));
        uint32_t colour=C2D_Color32((uint8_t)(label_style[3]*255),(uint8_t)(label_style[4]*255),(uint8_t)(label_style[5]*255),(uint8_t)(label_style[6]*255));
        float advance=original_ui_text_width(labels[i],height);
        if (advance>width) { height*=width/advance;advance=width; }
        float left=x-advance/2,top_y=y-height/2;
        /* WB_GlassLabel source: shadow(3,3), opacity.6, outline6 at fontsize80. */
        float shadow=height*3/80,outline=height*6/80;
        original_ui_text(labels[i],left+shadow,top_y+shadow,width,height,C2D_Color32(0,0,0,153));
        for (int ox=-1;ox<=1;++ox) for (int oy=-1;oy<=1;++oy)
            if (ox || oy) original_ui_text(labels[i],left+ox*outline,top_y+oy*outline,width,height,C2D_Color32(13,5,5,255));
        original_ui_text(labels[i],left,top_y,width,height,colour);
    }
}
#endif
