/* One proposal per three glasses consumed by Fam. Keep proposed changes
 * separate from the deal, so accepting, rerolling wine and cancelling a card
 * cannot charge or apply the same one-shot effect twice. */
typedef struct {
    unsigned level,id,partner,weight,scale,price;
    const char *clip,*sound;
} FamOffer;
#include "fam_data.inc"

const FamDescription *story_fam_description(unsigned id)
{
    return &descriptions[id<sizeof descriptions/sizeof *descriptions ? id : 0];
}

static unsigned fam_multiplier(const StoryFlow *s)
{
    return story_has_rule(s,2) ? 3 : story_has_rule(s,1) ? 2 : 1;
}

static void fam_count(StoryFlow *s,unsigned glasses)
{
    if (glasses) s->fam.progress+=glasses*fam_multiplier(s);
}

static bool fam_eligible(const StoryFlow *s,unsigned id)
{
    unsigned mask=s->effects.drinks;
    if (id==6) return (s->save.flags&HAD_FRAGMENT) && s->round->cpu_heat*2>=s->round->cpu_limit;
    if (id==7) return (mask&(mask-1))!=0;
    return true;
}

static const FamOffer *fam_draw(StoryFlow *s)
{
    unsigned level=s->save.level;
    if (!level || level>5) return NULL;
    unsigned totals[2]={0},weights[sizeof offers/sizeof *offers]={0};
    for (unsigned i=0;i<sizeof offers/sizeof *offers;i++) {
        const FamOffer *o=offers+i;
        if (o->level!=level || (s->rule==o->id && s->fam.partner==o->partner) ||
            !fam_eligible(s,o->id) || !fam_eligible(s,o->partner)) continue;
        weights[i]=o->weight;
        if (o->scale && s->round->cpu_heat*2>=s->round->cpu_limit) weights[i]*=2;
        totals[!!o->partner]+=weights[i];
    }
    bool pair=totals[1] && (!totals[0] || card_roll(&s->cards,100)<combo_chance[level]);
    if (!totals[pair]) return NULL;
    unsigned pick=card_roll(&s->cards,totals[pair]);
    for (unsigned i=0;i<sizeof offers/sizeof *offers;i++) if (!!offers[i].partner==pair) {
        if (pick<weights[i]) return offers+i;
        pick-=weights[i];
    }
    return NULL;
}

static void fam_show(StoryFlow *s,const FamOffer *o)
{
    s->rule=o->id;
    s->fam.partner=o->partner;
    s->fam.price=o->price;
    s->fam.clip=o->clip;
    s->fam.sound=o->sound;
    s->fam.change=s->fam.help=false;
    s->glasses_hidden=true;
    s->hand=HAND_NONE;
    script(s,FLOW_RULE,"CS_Battle_FamRule_Suggest");
    OriginalEventContext c=story_context(s);
    original_events_play_animation(ANIM(Suggest),&c);
    debug_log("PGSD Fam offer %u+%u cost=%u turn=%d\n",s->rule,o->partner,o->price,s->round->number);
}

/* Single-screen builds have no proposal panel. Preserve their seeded
 * challenge progression and the three original automatic modifiers. */
static bool next_rule(StoryFlow *s)
{
    if (!s->challenge || (unsigned)s->round->number<s->next_rule) return false;
    unsigned weights[12]={0};
    for (unsigned i=0;i<sizeof offers/sizeof *offers;i++) {
        const FamOffer *o=offers+i;
        if (o->level==s->save.level && !o->partner && o->id<12) weights[o->id]=o->weight;
    }
    unsigned total=weights[2]+weights[8]+weights[11];
    if (!total) return false;
    uint32_t seed=s->round->rng;
    seed^=seed<<13;seed^=seed>>17;seed^=seed<<5;
    unsigned pick=seed%total;
    s->rule=pick<weights[2] ? 2 : pick<weights[2]+weights[8] ? 8 : 11;
    s->next_rule=s->round->number+(s->rule==2 ? 1 : 3);
    return true;
}

static bool fam_next(StoryFlow *s)
{
    s->rule=s->fam.partner=s->fam.allowed=0;
    if (!s->interactive_cards || s->fam.progress<3) return false;
    const FamOffer *o=fam_draw(s);
    if (!o) return false;
    fam_show(s,o);
    return true;
}

bool story_fam_choose(StoryFlow *s,bool change)
{
    if (s->state!=FLOW_RULE || s->fam.help) return false;
    if (change) {
        if (s->save.coins<s->fam.price) return false;
        const FamOffer *o=fam_draw(s);
        if (!o) return false;
        s->save.coins-=s->fam.price;
        s->fam.offered=true;
        fam_show(s,o);
    } else {
        s->fam.change=false;
        s->fam.started=s->now;
        s->state=FLOW_RULE_ACCEPT;
    }
    return true;
}

static void fam_apply(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    s->fam.progress=0;
    s->fam.offered=true;
    if (story_has_rule(s,6)) s->round->cpu_heat/=2;
    if (story_has_rule(s,7)) {
        unsigned pool[TRICK_RESET],n=0;
        for (unsigned i=1;i<=TRICK_RESET;i++) if (story_card_unlocked(s,i)) pool[n++]=i;
        for (unsigned i=0;i<h->count;i++) if (h->cards[i].id<=TRICK_RESET)
            h->cards[i].id=pool[card_roll(h,n)];
    }
    if (story_has_rule(s,12)) {
        unsigned seen=0,n=0;
        for (unsigned i=0;i<h->count;i++) {
            unsigned id=h->cards[i].id;
            if (id>TRICK_RESET || (seen&(1u<<id))) continue;
            seen|=1u<<id;
            if (!card_roll(h,++n)) s->fam.allowed=id;
        }
    }
    if (story_has_rule(s,15) && h->count)
        h->cards[card_roll(h,h->count)]=(TrickCard){TRICK_DRUNK,2};
}

static void fam_tick(StoryFlow *s)
{
    FamRules *f=&s->fam;
    unsigned age=s->now-f->started;
    OriginalEventContext c=story_context(s);
    if (s->state==FLOW_RULE_ACCEPT && age>=500) {
        s->state=FLOW_RULE_YES;
        original_events_play_animation(ANIM(Suggest.Yes),&c);
    } else if (s->state==FLOW_RULE_YES && original_events_animation_finished()) {
        bool special=c.game_level==4 || c.multiple_of_ten;
        char sound[96];
        snprintf(sound,sizeof sound,"/Game/Bacchus/Audio/SE/FemmeTrick_%s",
                 f->partner ? (special ? "Combo2" : "Combo1") : f->sound);
        audio_play_named(sound,AUDIO_EFFECT);
        /* The ordinary Yes pose holds its last frame. Only C_06 has a
         * separate looping glass toss behind the cut-in. */
        if (special) original_events_play_animation(
            "/Game/Bacchus/Gameplay/Character/Fam/Anim/Idle/DA_FamAnim_Idle_C_06_Loop",&c);
        s->state=FLOW_RULE_CUT;
        f->idle=false;
        f->started=s->now;
        debug_log("PGSD Fam cut %s special=%d\n",f->clip,special);
    } else if (s->state==FLOW_RULE_CUT) {
        if (age>=1125 && !f->idle) {
            if (!original_events_play_animation(ANIM(Idle),&c)) bottle_pose(s);
            f->idle=true;
        }
        if (age>=1417) { /* remaining eight keys are blank */
            fam_apply(s);
            next_offer(s,true);
        }
    }
}
