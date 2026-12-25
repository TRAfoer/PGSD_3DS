/* No padding in either PICA loader. The normal shader uses v2 for RGBA
 * or UV1 and v3 for optional normals. */
#include <citro3d.h>
#include <stddef.h>
#define BufInfo_Add(buf,data,stride,n,p) ({ \
    _Static_assert(((n)==2 && (p)==0x10 && (stride)==20) || \
                   ((n)==1 && ((p)==0x2 || (p)==0x3) && (stride)==4), \
                   "Unexpected PICA vertex stride or attribute order"); \
    (BufInfo_Add)((buf),(data),(stride),(n),(p)); \
})
#include "../source/original_scene.c"
_Static_assert(sizeof(RoomVertex)==20 && offsetof(RoomVertex,u)==12 &&
               offsetof(RoomVertex,v)==16,"Shared XYZUV layout mismatch");
_Static_assert(sizeof(ArtVertex)==24 && offsetof(ArtVertex,u)==12 && offsetof(ArtVertex,colour)==20,
               "PICA scene vertex layout mismatch");
