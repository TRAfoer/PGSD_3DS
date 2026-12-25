#include "original_search.h"
#include <math.h>

_Static_assert(sizeof(SearchPoint)==140,"Search point disk layout");
_Static_assert(sizeof(SearchTrace)==20,"Search trace disk layout");

void original_search_begin(SearchState *s,const SearchPoint *points,unsigned count,
                           uint32_t seed,bool won,unsigned wins)
{
    *s=(SearchState){.focused=-1};
    unsigned ordinary[SEARCH_LIMIT],n=0;
    for (unsigned i=0;i<count && i<SEARCH_LIMIT;++i) {
        const SearchPoint *p=&points[i];
        if (p->flags&SEARCH_EXPLICIT) continue;
        if (p->flags&SEARCH_WIN) {
            if (won) s->assigned|=1u<<i;
        } else if (p->flags&SEARCH_FIXED) {
            if (won && wins==p->required_wins) s->assigned|=1u<<i;
        } else ordinary[n++]=i;
    }
    /* The cooked levels omit the native SoulDropCount and draw weights.
     * One local search slot until the original assignment host is available.
     * Never mark the entire list of possible hiding places as occupied. */
    if (n) {
        seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;
        s->assigned|=1u<<ordinary[seed%n];
    }
}

static float dot(const float a[3],const float b[3])
{
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
}

float original_search_hit(const SearchPoint *p,const float from[3],const float dir[3],
                         const SearchTrace *trace)
{
    float delta[3];
    for (int i=0;i<3;++i) delta[i]=from[i]-p->center[i];
    if ((p->flags&SEARCH_FRONT) && dot(delta,p->front)<0) return -1;
    /* Sweep through the oriented box expanded by the source trace radius.
     * This conservatively includes the tiny square corners of the sweep. */
    float first=0,last=trace->length;
    for (int i=0;i<3;++i) {
        float x=dot(delta,p->axes[i]),v=dot(dir,p->axes[i]);
        float half=p->extent[i]+trace->radius;
        if (fabsf(v)<1e-6f) {
            if (fabsf(x)>half) return -1;
            continue;
        }
        float a=(-half-x)/v,b=(half-x)/v;
        first=fmaxf(first,fminf(a,b));
        last=fminf(last,fmaxf(a,b));
        if (last<first) return -1;
    }
    return first;
}

bool original_search_focus(SearchState *s,int target,unsigned now)
{
    if (target>=SEARCH_LIMIT || target<0 || !(s->assigned&~s->inspected&(1u<<target))) target=-1;
    int old=s->focused;
    if (target==old) return false;
    if (old>=0) {
        s->timing[old].left=now;
        s->timing[old].fading=true;
    }
    s->focused=target;
    if (target<0) return false;
    s->timing[target].entered=now;
    s->timing[target].fading=false;
    return true;
}

int original_search_inspect(SearchState *s)
{
    int target=s->focused;
    if (target<0) return -1;
    s->inspected|=1u<<target;
    s->focused=-1;
    s->timing[target].fading=false;
    return target;
}

void original_search_ages(const SearchState *s,int i,unsigned now,float *focus,float *exit)
{
    *focus=*exit=-1;
    if (s->focused!=i) {
        unsigned elapsed=now-s->timing[i].left;
        if (!s->timing[i].fading || elapsed>=300) return;
        *exit=elapsed*.001f;
    }
    *focus=(now-s->timing[i].entered)*.001f;
}
