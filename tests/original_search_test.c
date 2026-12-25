#include "original_search.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

int main(void)
{
    SearchPoint points[]={
        {.id=7,.flags=SEARCH_PLANE},
        {.id=3},
        {.id=10,.flags=SEARCH_PLANE|SEARCH_EXPLICIT},
        {.id=5,.flags=SEARCH_FRONT|SEARCH_WIN},
        {.id=6,.flags=SEARCH_FIXED,.required_wins=3}
    };
    SearchState s;
    unsigned seen=0;
    for (unsigned seed=1;seed<1024;++seed) {
        original_search_begin(&s,points,5,seed,false,0);
        assert(s.assigned==1 || s.assigned==2);
        seen|=s.assigned;
    }
    assert(seen==3);
    original_search_begin(&s,points,5,3,true,2);
    assert((s.assigned&28)==8);
    original_search_begin(&s,points,5,3,true,3);
    assert((s.assigned&28)==24);
    assert(!original_search_focus(&s,2,10));
    assert(original_search_focus(&s,3,20));
    assert(!original_search_focus(&s,3,150));
    float focus,exit;
    original_search_ages(&s,3,150,&focus,&exit);
    assert(fabsf(focus-.13f)<1e-6f && exit<0);
    assert(original_search_focus(&s,4,180));
    original_search_ages(&s,3,479,&focus,&exit);
    assert(exit>0 && exit<.3f);
    original_search_ages(&s,3,480,&focus,&exit);
    assert(exit<0 && focus<0);
    assert(original_search_inspect(&s)==4 && original_search_inspect(&s)<0);
    assert(!original_search_focus(&s,4,600));
    assert(original_search_focus(&s,3,700));
    original_search_ages(&s,3,705,&focus,&exit);
    assert(exit<0 && focus<.006f);
    original_search_begin(&s,points,5,3,false,3);
    assert(s.focused<0 && !s.inspected && !(s.assigned&28));

    SearchTrace ray={1,.05f,{0,-.1f,0}};
    SearchPoint box={.center={0,1,1.25f},.extent={.2f,.3f,.4f},
                     .axes={{0,0,1},{0,1,0},{-1,0,0}},
                     .flags=SEARCH_FRONT,.front={0,0,-1}};
    float from[]={.44f,1,0},dir[]={0,0,1};
    assert(fabsf(original_search_hit(&box,from,dir,&ray)-1.f)<1e-6f);
    from[2]=-.01f;
    assert(original_search_hit(&box,from,dir,&ray)<0);
    from[0]=.46f;from[2]=0;
    assert(original_search_hit(&box,from,dir,&ray)<0);
    from[0]=0;from[2]=2;dir[2]=-1;
    assert(original_search_hit(&box,from,dir,&ray)<0);
    box.flags=0;
    assert(original_search_hit(&box,from,dir,&ray)>.49f);
    puts("Search assignments, oriented trace, focus, fade and inspect passed");
}
