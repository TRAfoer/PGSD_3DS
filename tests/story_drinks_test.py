"""Check story mixtures and challenge bottle rules against the packaged assets."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / '.local/original-full'
sys.path.insert(0, str(ROOT / 'tools'))
import story_rules

coverage = json.loads((ASSETS / 'sprites/sprite-catalog.json').read_bytes())['coverage']
numbers = coverage['arrays']['/Game/Bacchus/Art/UI/Common/Number/T2DA_Number']
assert numbers['slices'] == 24  # Two sets of digits and unknowns, then two minus signs.
bottles = '/Game/Bacchus/Art/Prop/Drink/Texture/T_BOTTLE_I_01_'
water = coverage['images'][bottles + 'Water_030']
spirit = coverage['images'][bottles + 'Hellspiritus_040']

HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
static FILE *asset_open(const char *path,const char *mode)
{
    assert(!strcmp(path,"romfs:/drinks/drinks.bin"));
    return fopen("drinks.bin",mode);
}
#define fopen asset_open
#define ORIGINAL_DRINKS_TEST 1
#define STORY_DRINK_RULES 1
#include "original_drinks.c"
#undef fopen
#undef STORY_DRINK_RULES
/* Exercise the exact static next_rule selector, including its generated weights. */
#include "story_flow.c"
void debug_log(const char *fmt,...) { (void)fmt; }

static void check_rule(unsigned seed, const Round *plain, unsigned rule,
                       unsigned weak, unsigned strong, int multiplier)
{
    Round r={.rng=seed,.phase=ROUND_GROUP,.peek=-1,.player_heat=1,
             .player_limit=15,.cpu_heat=1,.cpu_limit=258};
    assert(original_drinks_rule_deal(&r,rule));
    assert(deck_count==3 && r.rng==plain->rng);
    for (unsigned i=0;i<3;++i) {
        unsigned id=plain->cups[i]==1 ? weak : strong;
        assert(original_drinks_cup_id(i)==id);
        assert(r.cups[i]==drink(id)->alcohol*multiplier);
        assert(r.combo[i]==deck_alcohol[i]);
        assert(deck_alcohol[i]==drink(deck_ids[i])->alcohol*multiplier);
        if (i) assert(r.combo[i-1]<=r.combo[i]);
    }
    assert(round_key(&r,ROUND_A)==ROUND_ACCEPT);
    assert(round_visible(&r,0)==ROUND_HIDDEN);
    assert(round_key(&r,ROUND_Y)==ROUND_PEEK);
    assert(round_visible(&r,0)==r.cups[0] && round_visible(&r,1)==ROUND_HIDDEN);
    assert(round_key(&r,ROUND_A)==ROUND_LOCK);
    int player=1+r.cups[r.pick],fam=1+r.cups[r.cpu_pick];
    assert(round_tick(&r,ROUND_REVEAL_MS)==ROUND_SETTLE);
    assert(r.player_heat==(player>0 ? player : 0));
    assert(r.cpu_heat==(fam>0 ? fam : 0));
    assert(round_tick(&r,ROUND_REVEAL_MS)==ROUND_NONE);
}

/* Only use the visible preview and one peek. Move right if the first cup
 * is stronger than the weakest bottle in the preview. */
static void play_turn(Round *r,unsigned rule)
{
    assert(original_drinks_rule_deal(r,rule));
    assert(round_key(r,ROUND_A)==ROUND_ACCEPT);
    assert(round_key(r,ROUND_Y)==ROUND_PEEK);
    if (round_visible(r,r->focus)>r->combo[0])
        assert(round_key(r,ROUND_RIGHT)==ROUND_MOVE);
    assert(round_key(r,ROUND_A)==ROUND_LOCK);
    assert(round_tick(r,ROUND_REVEAL_MS)==ROUND_SETTLE);
}

static void check_challenge_99(void)
{
    Round r;
    round_init(&r,72);
    StoryFlow s={.save={.level=5,.level_wins=98},.challenge=true,.round=&r,.next_rule=4};
    r.player_limit=growth[sizeof(growth)/sizeof(*growth)-1].limit;
    r.cpu_limit=challenge_rounds[s.save.level_wins].limit;
    assert(r.player_limit==34 && r.cpu_limit==258);
    const char picks[]="001001101100110110011100001100101000000";
    const unsigned expected[]={8,2,11,11,11,11,8,11,11,8,11,11,2,8};
    unsigned draws=0,next=4;
    for (unsigned turn=1;turn<sizeof(picks);++turn) {
        assert((unsigned)r.number==turn);
        if (next_rule(&s)) {
            assert(turn==next && draws<sizeof(expected)/sizeof(*expected));
            assert(s.rule==expected[draws++]);
            next+=s.rule==2 ? 1 : 3;
        } else assert(turn<next);
        play_turn(&r,s.rule);
        assert(r.pick==picks[turn-1]-'0');
        if (turn+1<sizeof(picks)) {
            assert(r.phase==ROUND_RESULT);
            assert(round_key(&r,ROUND_A)==ROUND_NEXT);
        }
    }
    assert(draws==sizeof(expected)/sizeof(*expected));
    assert(r.phase==ROUND_OVER && r.number==39 && r.player_heat==19 && r.cpu_heat==259);
    puts("Challenge 99 seed 72 passed 14 rule draws and 39 cups, finishing at 19/34 vs 259/258");
}

/* Isolate rule 11 after three ordinary cups, without testing AI draws. */
static bool beat_last_round(unsigned seed,int limit)
{
    Round r;
    round_init(&r,seed);
    r.player_limit=limit;
    r.cpu_limit=258;
    for (unsigned turn=1;turn<=256;++turn) {
        play_turn(&r,turn<=3 ? 0 : 11);
        if (r.phase==ROUND_OVER) return r.cpu_heat>=r.cpu_limit && r.player_heat<limit;
        assert(round_key(&r,ROUND_A)==ROUND_NEXT);
    }
    return false;
}

static void check_fam(void)
{
    Round r={.cpu_heat=20,.cpu_limit=40,.player_limit=30};
    StoryFlow s={.round=&r,.cards={.rng=5}};
    fam_count(&s,1);fam_count(&s,2);
    assert(s.fam.progress==3);
    s.fam.progress=0;s.rule=1;fam_count(&s,1);
    assert(s.fam.progress==2);
    s.fam.progress=0;s.rule=2;fam_count(&s,1);
    assert(s.fam.progress==3);
    s.rule=0;
    assert(!fam_eligible(&s,6) && !fam_eligible(&s,7));
    s.save.flags=HAD_FRAGMENT;s.effects.drinks=3;
    assert(fam_eligible(&s,6) && fam_eligible(&s,7));
    r.cpu_heat=19;assert(!fam_eligible(&s,6));r.cpu_heat=20;
    unsigned seen=0;
    for (unsigned level=1;level<=5;level++) {
        s.save.level=level;
        for (unsigned i=0;i<512;i++) {
            const FamOffer *o=fam_draw(&s);
            assert(o && o->level==level && *o->clip && *o->sound && o->price);
            if (level==4) assert(o->partner);
            seen|=(1u<<o->id)|(1u<<o->partner);
        }
    }
    assert(bits3(seen)==3 && __builtin_popcount(seen)==16 && !(seen&((1u<<5)|(1u<<16))));
    int water=0,hell=0,tequila=0;
    for (unsigned i=0;i<256;i++) {
        assert(original_drinks_fam_deal(&r,3,19,0,0));
        for (int j=0;j<3;j++) water+=r.cups[j]==-3;
        assert(original_drinks_rule_deal(&r,4));
        for (int j=0;j<3;j++) hell+=r.cups[j]==9;
        assert(original_drinks_fam_deal(&r,17,6,0,0));
        for (int j=0;j<3;j++) {
            assert(r.cups[j]==1 || r.cups[j]==20);
            tequila+=r.cups[j]==20;
        }
        assert(original_drinks_fam_deal(&r,8,1,0,0));
        for (int j=0;j<3;j++) assert(r.cups[j]==10 || r.cups[j]==18);
    }
    assert(water>150 && water<315 && hell && hell<768 && tequila);
    r=(Round){.phase=ROUND_PICK,.player_heat=15,.cpu_heat=39,.cpu_limit=40,
        .player_limit=30,.cups={1,5,9},.cpu_mask=2,.player_mask=1};
    s.rule=14;s.fam.partner=19;
    trick_totals(&s);
    assert(r.cpu_delta==-5 && !story_trick_available(&s,TRICK_CHECK));
    s.save.coins=100;assert(story_trick_available(&s,TRICK_CHECK));
    s.rule=17;s.fam.partner=2;
    trick_totals(&s);assert(r.player_limit==20);
    s.rule=13;s.fam.partner=0;
    trick_totals(&s);assert(r.cpu_delta==-5);
    puts("PASS: Fam cup progress, pools, unlocks, transforms, paired effects and thresholds");
}

int main(void)
{
    assert(!original_drinks_story_deal(NULL));
    assert(!original_drinks_rule_deal(NULL,11));
    Round legacy={0};
    assert(original_drinks_deal(&legacy) && deck_count==6);
    assert(drink(30)->alcohol==-3 && drink(40)->alcohol==9);
    assert(!strcmp(drink(30)->texture,"@WATER@"));
    assert(!strcmp(drink(40)->texture,"@SPIRIT@"));
    assert(!strcmp(numbers,"@NUMBERS@"));
    unsigned saved_rng=legacy.rng;
    assert(!original_drinks_rule_deal(&legacy,999));
    assert(legacy.rng==saved_rng && deck_count==6);
    const unsigned special[]={8,5,9,6,4,10,7};
    for (unsigned j=0;j<7;++j) {
        unsigned normal=0,boosted=0;
        for (unsigned i=1;i<=512;++i) for (unsigned b=0;b<2;++b) {
            Round hand={.rng=i,.phase=ROUND_GROUP};
            StoryFlow game={.round=&hand,.interactive_cards=true};
            assert(original_drinks_soul_deal(&hand,0,1u<<j,b<<j));
            for (unsigned k=0;k<3;++k) {
                unsigned id=hand.drink_ids[k];
                assert(id==original_drinks_cup_id(k));
                assert(drink(id)->alcohol==hand.cups[k]);
                if (id==10 || id==20) continue;
                assert(id==50+j*10);
                if (b) ++boosted; else ++normal;
                hand.player_mask=1u<<k;
                game.cards.count=0;
                draw_after_drink(&game);
                assert(game.cards.count==2 && game.cards.cards[1].id==special[j]);
            }
        }
        assert(normal && boosted>normal);
    }
    puts("PASS: each unlocked drink, matching special card, boosted deal and locked exclusions");
    unsigned seen[100]={0},permutations[8]={0};
    for (unsigned seed=0;seed<10000;++seed) {
        Round a={.rng=seed,.phase=ROUND_GROUP,.peek=-1},b=a,probe=a;
        unsigned roll=below(&probe,100);
        ++seen[roll];
        unsigned strong=roll<45 ? 1 : roll<90 ? 2 : roll<95 ? 0 : 3;
        assert(original_drinks_story_deal(&a) && deck_count==3);
        unsigned mask=0,actual=0;
        for (unsigned i=0;i<3;++i) {
            assert(deck_ids[i]==(i<3-strong ? 10u : 20u));
            assert(a.combo[i]==(i<3-strong ? 1 : 5));
            unsigned id=original_drinks_cup_id(i);
            assert((id==10 && a.cups[i]==1) || (id==20 && a.cups[i]==5));
            mask|=(id==20)<<i;
            actual+=id==20;
        }
        assert(actual==strong);
        ++permutations[mask];
        assert(original_drinks_rule_deal(&b,0) && a.rng==b.rng);
        assert(!memcmp(a.cups,b.cups,sizeof(a.cups)));
        check_rule(seed,&a,11,30,40,1);
        check_rule(seed,&a,8,40,20,1);
        check_rule(seed,&a,2,10,20,3);
        check_rule(seed,&a,0,10,20,1);
        assert(round_key(&a,ROUND_A)==ROUND_ACCEPT);
        for (int i=0;i<3;++i) assert(round_visible(&a,i)==ROUND_HIDDEN);
        assert(round_key(&a,ROUND_A)==ROUND_LOCK && a.pick!=a.cpu_pick);
        for (int i=0;i<3;++i) assert(round_visible(&a,i)==b.cups[i]);
    }
    for (unsigned i=0;i<100;++i) assert(seen[i]);
    for (unsigned i=0;i<8;++i) assert(permutations[i]);
    check_challenge_99();
    check_fam();
    unsigned wins=0,max_wins=0;
    for (unsigned seed=0;seed<1000;++seed) {
        wins+=beat_last_round(seed,15);
        max_wins+=beat_last_round(seed,34);
    }
    assert(wins && max_wins);
    printf("Rule 11 vs 258 over 1000 seeds, victories at cap 15: %u, cap 34: %u\n",wins,max_wins);
    assert(original_drinks_deal(&legacy) && deck_count==6);
    original_drinks_close();
    puts("Story and challenge drinks passed all 100 weight slots and 8 cup arrangements");
    return 0;
}
'''

with TemporaryDirectory(dir=ROOT / 'build/tmp') as tmp:
    folder = Path(tmp)
    (folder / 'story_rules.h').write_text(story_rules.generate(ASSETS), encoding='ascii')
    (folder / 'citro3d.h').write_text('typedef struct C3D_Mtx C3D_Mtx;\ntypedef struct C3D_Tex C3D_Tex;\n')
    (folder / 'test.c').write_text(HARNESS.replace('@WATER@', water['id'])
                                  .replace('@SPIRIT@', spirit['id']).replace('@NUMBERS@', numbers['id']))
    exe = folder / 'test.exe'
    # Eliminate unrelated story code that requires the 3DS rendering and VM backends.
    subprocess.run(['gcc', '-std=c11', '-O2', '-flto', '-Wall', '-Wextra', '-Werror',
                    '-I'+tmp, '-Isource', str(folder / 'test.c'), 'source/round.c',
                    '-lm', '-o', str(exe)], cwd=ROOT, check=True)
    subprocess.run([str(exe)], cwd=ASSETS / 'drinks', check=True)
