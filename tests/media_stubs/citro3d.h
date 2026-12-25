#pragma once
#include "3ds.h"
typedef struct { void *data;unsigned width,height; } C3D_Tex;
enum { GPU_RGBA4,GPU_LINEAR,GPU_CLAMP_TO_EDGE,GPU_TEX_2D };
typedef struct { unsigned width,height,maxLevel,format,type;bool onVram; } C3D_TexInitParams;
bool C3D_TexInitWithParams(C3D_Tex *,void *,C3D_TexInitParams);
void C3D_TexSetFilterMipmap(C3D_Tex *,int);
void C3D_TexSetLodBias(C3D_Tex *,float);
bool C3D_TexInit(C3D_Tex *,unsigned,unsigned,int);
void C3D_TexDelete(C3D_Tex *);
void C3D_TexSetFilter(C3D_Tex *,int,int);
void C3D_TexSetWrap(C3D_Tex *,int,int);
void C3D_TexFlush(C3D_Tex *);
void C3D_FrameSync(void);
