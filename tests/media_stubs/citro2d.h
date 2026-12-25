#pragma once
#include "citro3d.h"
typedef struct { unsigned width,height;float left,top,right,bottom; } Tex3DS_SubTexture;
typedef struct { C3D_Tex *tex;Tex3DS_SubTexture *subtex; } C2D_Image;
void C2D_DrawImageAt(C2D_Image,float,float,float,const void *,float,float);
