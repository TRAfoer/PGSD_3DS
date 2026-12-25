#include "original_environment.h"
#include "original_scene.h"
#include "original_presentation.h"
#include <citro3d.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    char level[80];
    uint32_t default_mask;
    float height,half_height,distance_scale,colour[4],origin[3],primary[3],secondary[3];
    float basis[3][3],enabled,weight,only_custom_depth,corrected_depth,feather;
} FogRecord;
_Static_assert(sizeof(FogRecord)==204,"Original fog disk layout");

static FogRecord *records;
static unsigned count;
static C3D_FogLut fog_lut;
static const FogRecord *active;
static C3D_Tex height_lut;
static const FogRecord *cached_fog;
static float cached_eye;

bool original_environment_init(void)
{
    original_environment_close();
    FILE *stream=fopen("romfs:/original/environment/environment.bin","rb");
    if (!stream) return false;
    char magic[8]; uint32_t size=0;
    bool valid=fread(magic,1,8,stream)==8 && !memcmp(magic,"PGSEV001",8) &&
        fread(&size,4,1,stream)==1 && size>0 && size<=32;
    if (valid) {
        records=calloc(size,sizeof(*records));
        valid=records && fread(records,sizeof(*records),size,stream)==size;
    }
    fclose(stream);
    if (valid) for (unsigned i=0;i<size;++i) {
        records[i].level[79]=0;
        if (!(records[i].half_height>0) || !(records[i].distance_scale>0)) valid=false;
    }
    if (!valid) { free(records);records=NULL;return false; }
    count=size;
    if (original_scene_lit() && C3D_TexInit(&height_lut,128,64,GPU_L8)) {
        C3D_TexSetWrap(&height_lut,GPU_CLAMP_TO_EDGE,GPU_CLAMP_TO_EDGE);
        C3D_TexSetFilter(&height_lut,GPU_LINEAR,GPU_LINEAR);
    }
    return true;
}

void original_environment_close(void)
{
    if (height_lut.data) C3D_TexDelete(&height_lut);
    memset(&height_lut,0,sizeof height_lut);
    cached_fog=NULL;
    free(records);records=NULL;count=0;active=NULL;
}

void original_environment_disable(void)
{
    C3D_FogGasMode(GPU_NO_FOG,GPU_PLAIN_DENSITY,false);
}

static bool level_matches(const char *source,const char *level)
{
    if (!strcmp(source,level)) return true;
    const char *found=strstr(source,level);
    return found && (found==source || found[-1]=='/' || found[-1]=='\'') &&
        (!found[strlen(level)] || found[strlen(level)]=='.' || found[strlen(level)]=='\'');
}

static float transmission(const FogRecord *r,float depth,float eye_height,float slope)
{
    float end=eye_height+slope*depth;
    float a=exp2f(fmaxf(-80,fminf(80,-(eye_height-r->height)/r->half_height)));
    float b=exp2f(fmaxf(-80,fminf(80,-(end-r->height)/r->half_height)));
    float delta=(end-eye_height)/r->half_height;
    float average=fabsf(end-eye_height)>=.05f ? fabsf(a-b)/fabsf(delta) : .69314718056f*b;
    return powf(fmaxf(0,1-fminf(average,1)),depth/r->distance_scale);
}

static unsigned colour_byte(float linear)
{
    float value=linear<=.0031308f ? linear*12.92f : 1.055f*powf(linear,1/2.4f)-.055f;
    return (unsigned)lroundf(fmaxf(0,fminf(1,value))*255);
}

/* Interpolate the original density integral at each fragment. X is view
 * depth over 16 metres. Y spans -3 to +5 metres about the fog layer. */
static void bake_height_lut(const FogRecord *r,float eye)
{
    if (cached_fog==r && fabsf(eye-cached_eye)<1.f) return;
    u8 *data=height_lut.data;
    for (unsigned y=0;y<64;++y) {
        /* PICA stores the highest texture V in the first tiled row. */
        const float end=r->height-300+(63.5f-y)*12.5f;
        for (unsigned x=0;x<128;++x) {
            const float depth=(x+.5f)*12.5f;
            const float amount=1-transmission(r,depth,eye,(end-eye)/depth);
            const unsigned morton=(x&1)|((y&1)<<1)|((x&2)<<1)|((y&2)<<2)|((x&4)<<2)|((y&4)<<3);
            data[((y>>3)*16+(x>>3))*64+morton]=(u8)lroundf(amount*255);
        }
    }
    cached_fog=r;cached_eye=eye;
    C3D_TexFlush(&height_lut);
}

bool original_environment_height_fog(C3D_TexEnv *stage,float *origin)
{
    if (!active || !height_lut.data) return false;
    *origin=.375f-active->height/800.f;
    float peak=fmaxf(1,fmaxf(active->colour[0],fmaxf(active->colour[1],active->colour[2])));
    unsigned red=colour_byte(active->colour[0]/peak);
    unsigned green=colour_byte(active->colour[1]/peak);
    unsigned blue=colour_byte(active->colour[2]/peak);
    C3D_TexBind(2,&height_lut);
    C3D_TexEnvColor(stage,red|(green<<8)|(blue<<16)|0xff000000);
    C3D_TexEnvSrc(stage,C3D_RGB,GPU_CONSTANT,GPU_PREVIOUS,GPU_TEXTURE2);
    C3D_TexEnvFunc(stage,C3D_RGB,GPU_INTERPOLATE);
    return true;
}

void original_environment_apply(bool match,unsigned time_ms)
{
    (void)time_ms;
    original_environment_disable();
    active=NULL;
    if (!records) return;
    const OriginalPresentationState *state=original_presentation_state();
    if (!state->world_visible) return;
    unsigned mask=match ? 2u : 4u;
    float eye[3],target[3];
    original_scene_camera(eye,target);
    const FogRecord *selected=NULL;
    unsigned selected_priority=0;
    for (unsigned i=0;i<count;++i) {
        bool visible=(records[i].default_mask&mask)!=0;
        /* The reference room has low fog above the checkerboard. The Lose
         * layer sits by the lower floor. Explicit event choices take priority. */
        if (height_lut.data && !match && !state->sublevel_count)
            visible=strstr(records[i].level,eye[1]<0 ? "_Fog_Seach_Lose" : "_Fog_Seach_Win")!=NULL;
        unsigned priority=1;
        for (unsigned j=0;j<state->sublevel_count;++j)
            if (level_matches(state->sublevels[j].name,records[i].level)) {
                visible=state->sublevels[j].visible;
                priority=2+j;
            }
        if (visible && records[i].enabled>0 && priority>=selected_priority) {
            selected=&records[i];selected_priority=priority;
        }
    }
    if (!selected) return;
    if (height_lut.data) {
        active=selected;
        bake_height_lut(selected,eye[1]*100);
        return;
    }
    float dx=target[0]-eye[0],dy=target[1]-eye[1],dz=target[2]-eye[2];
    float length=sqrtf(dx*dx+dy*dy+dz*dz);
    if (length<.00001f) return;
    float slope=dy/length;
    float data[256],previous=0;
    for (unsigned i=0;i<=128;++i) {
        float depth=FogLut_CalcZ(i/128.0f,.03f,100.0f)*100;
        float value=transmission(selected,depth,eye[1]*100,slope);
        if (i<128) data[i]=value;
        if (i>0) data[i+127]=value-previous;
        previous=value;
    }
    FogLut_FromArray(&fog_lut,data);
    float peak=fmaxf(1,fmaxf(selected->colour[0],fmaxf(selected->colour[1],selected->colour[2])));
    unsigned red=colour_byte(selected->colour[0]/peak);
    unsigned green=colour_byte(selected->colour[1]/peak);
    unsigned blue=colour_byte(selected->colour[2]/peak);
    C3D_FogColor(red|(green<<8)|(blue<<16));
    C3D_FogLutBind(&fog_lut);
    C3D_FogGasMode(GPU_FOG,GPU_PLAIN_DENSITY,false);
    active=selected;
}

const char *original_environment_fog_source(void)
{
    return active ? active->level : NULL;
}
