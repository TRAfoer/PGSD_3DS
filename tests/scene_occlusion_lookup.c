/* Native smoke test for the same lookup used by the ARM renderer. */
#include "scene_occlusion.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

static int contains(const float eye[3], unsigned prop)
{
    const OcclusionPair *p=occlusion_lookup(eye);
    for (;p && p->prop;++p) if (p->prop==prop) return 1;
    return 0;
}

int main(void)
{
    assert(!occlusion_lookup((float[]){0,1.59f,0}));
    assert(!occlusion_lookup((float[]){8,1.84f,0}));
    assert(!occlusion_lookup((float[]){-16,-4.1f,-3}));
    assert(!occlusion_lookup((float[]){NAN,1.84f,0}));
    assert(!contains((float[]){0,1.84f,0},160));
    assert(contains((float[]){4.175f,1.84f,-1.175f},160));
    assert(contains((float[]){-13.375f,-4.10f,-6.125f},310));
    unsigned total=0;
    for (unsigned i=0;i<sizeof occlusion_grids/sizeof *occlusion_grids;i++) {
        const OcclusionGrid *g=&occlusion_grids[i];
        for (int z=0;z<g->h;z++) for (int x=0;x<g->w;x++) {
            float eye[]={g->x+x*.25f,g->low,g->z+z*.25f};
            const OcclusionPair *p=occlusion_lookup(eye);
            assert(p==occlusion_pairs+occlusion_offsets[g->start+z*g->w+x]);
            eye[0]+=.249f; eye[1]=g->high; eye[2]+=.249f;
            assert(p==occlusion_lookup(eye));
            for (;;p++) {
                assert(p<occlusion_pairs+sizeof occlusion_pairs/sizeof *occlusion_pairs);
                if (!p->prop) break;
                assert(p->prop<OCCLUSION_INSTANCES && p->wall<OCCLUSION_INSTANCES);
                ++total;
            }
        }
    }
    printf("%u occlusion records checked\n",total);
    return 0;
}
