/* Validate the real GX command operands using the target's SDK definitions.
 * GAP and ROW use 16-byte units. A gap needs the TextureCopy gap enable
 * bit independently of the flag selecting raw copies. */
#include <citro3d.h>
#define C3D_SyncTextureCopy(src,sd,dst,dd,bytes,flags) do { \
    _Static_assert(((flags)&8)!=0, "Expected raw TextureCopy"); \
    _Static_assert(!(((sd)|(dd))>>16) || ((flags)&4), "Missing GX gap mode"); \
    _Static_assert(((sd)&65535)>0 && ((dd)&65535)>0 && (bytes)>=192, "Invalid GX dimensions"); \
    _Static_assert((bytes)%(16*((dd)&65535))==0, "Partial texture row"); \
    (C3D_SyncTextureCopy)(src,sd,dst,dd,bytes,flags); \
} while (0)
#include "../source/original_post.c"
