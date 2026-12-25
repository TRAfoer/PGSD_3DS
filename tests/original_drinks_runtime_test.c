#include "original_drinks.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef fopen
extern FILE *fopen(const char *,const char *);
FILE *drink_fopen(const char *path,const char *mode) { (void)path;return fopen(getenv("PGSD_DRINK_TEST"),mode); }
int main(void)
{
    assert(original_drinks_init());
    unsigned all_weak=0,all_strong=0;
    for (unsigned seed=0;seed<10000;++seed) {
        Round a={.rng=seed},b={.rng=seed};
        assert(original_drinks_deal(&a));
        unsigned ids[3];
        for (unsigned i=0;i<3;++i) {
            ids[i]=original_drinks_cup_id(i);
            assert((ids[i]==10 && a.cups[i]==1) || (ids[i]==20 && a.cups[i]==5));
            assert(a.combo[i]==1 || a.combo[i]==5);
            if (i) assert(a.combo[i-1]<=a.combo[i]);
        }
        assert(original_drinks_deal(&b));
        assert(a.rng==b.rng && !memcmp(a.cups,b.cups,sizeof(a.cups)) && !memcmp(a.combo,b.combo,sizeof(a.combo)));
        for (unsigned i=0;i<3;++i) assert(original_drinks_cup_id(i)==ids[i]);
        all_weak+=a.combo[2]==1;all_strong+=a.combo[0]==5;
    }
    /* Source60/40 mixture gives P(WWW)=.03, P(SSS)=.11. */
    assert(all_weak>=250 && all_weak<=350 && all_strong>=1000 && all_strong<=1200);
    Round r={0};unsigned transformed[]={30,20,10},invalid[]={30,99,10};
    assert(original_drinks_set_group_ids(transformed,&r));
    assert(r.cups[0]==-3 && r.combo[0]==-3 && r.combo[1]==1 && r.combo[2]==5);
    assert(!original_drinks_set_group_ids(invalid,&r));assert(original_drinks_cup_id(1)==20 && r.cups[1]==5);
    assert(original_drinks_set_deck_ids(transformed,3));assert(!original_drinks_set_deck_ids(transformed,7));
    original_drinks_set_glass_label(0,"source label");original_drinks_close();
    puts("Source deck weights, drink identity, deterministic dealer and transformed IDs passed");
    return 0;
}
