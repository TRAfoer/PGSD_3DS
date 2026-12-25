/* The saved battle seed reproduces the opening hand. Card draws never
 * advance the bottle permutation or Fam's selection stream. */
static unsigned card_roll(TrickHand *h,unsigned bound)
{
    uint32_t threshold=(0u-bound)%bound,n;
    do {
        n=(h->rng+=UINT32_C(0x9e3779b9));
        n=(n^(n>>16))*UINT32_C(0x7feb352d);
        n=(n^(n>>15))*UINT32_C(0x846ca68b);
        n^=n>>16;
    } while (n<threshold);
    return n%bound;
}

static void add_card(TrickHand *h,unsigned id)
{
    if (h->count<TRICK_SLOTS)
        h->cards[h->count++]=(TrickCard){id,id>=TRICK_LIVER ? 2 : 0};
}

static void remove_card(TrickHand *h,unsigned slot)
{
    --h->count;
    memmove(h->cards+slot,h->cards+slot+1,(h->count-slot)*sizeof(*h->cards));
    h->cards[h->count]=(TrickCard){0};
}

_Static_assert(TRICK_SLOTS<32,"Discard selection must fit in a slot mask");

static bool discarding(const StoryFlow *s)
{
    const TrickHand *h=&s->cards;
    return h->count>h->capacity && h->count<=TRICK_SLOTS && !h->drawing &&
           s->state==FLOW_DISCARD && story_can_play(s);
}

bool story_toggle_discard(StoryFlow *s,unsigned slot)
{
    TrickHand *h=&s->cards;
    if (!discarding(s) || slot>=h->count) return false;
    uint32_t bit=1u<<slot;
    if (!(h->discard_mask&bit) && (unsigned)__builtin_popcount(h->discard_mask)>=h->count-h->capacity)
        return false;
    h->discard_mask^=bit;
    debug_log("PGSD cards mark mask=%u need=%u\n",(unsigned)h->discard_mask,h->count-h->capacity);
    return true;
}

bool story_confirm_discard(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    if (!discarding(s) || (h->discard_mask>>h->count) ||
        (unsigned)__builtin_popcount(h->discard_mask)!=h->count-h->capacity) return false;

    /* Validate the entire selection before moving any card. Equal IDs can
     * have different lifetimes, so keep the surviving slots in deal order. */
    unsigned kept=0;
    for (unsigned i=0;i<h->count;++i)
        if (!(h->discard_mask&(1u<<i))) h->cards[kept++]=h->cards[i];
    memset(h->cards+kept,0,(h->count-kept)*sizeof *h->cards);
    memset(h->draw_source,0,sizeof h->draw_source);
    debug_log("PGSD cards discard mask=%u left=%u\n",(unsigned)h->discard_mask,kept);
    h->count=h->draw_first=kept;
    h->discard_mask=0;
    return true;
}

static unsigned draw_basic(TrickHand *h,const DrawRule *source)
{
    unsigned weights[3],total=0;
    for (unsigned i=0;i<3;++i) {
        const TrickRule *rule=&trick_rules[i+1];
        unsigned w=(source ? source->weight[i] : rule->weight)*1000;
        for (unsigned j=0;j<h->count;++j)
            if (h->cards[j].id==i+1) w=w*rule->decay/100;
        total+=(weights[i]=w);
    }
    unsigned roll=card_roll(h,total);
    return roll<weights[0] ? TRICK_CHECK : roll<weights[0]+weights[1] ? TRICK_DOUBLE : TRICK_COOL;
}

#include "souls.inc"

static void initial_cards(StoryFlow *s)
{
    unsigned level=story_player_level(s,NULL,NULL,NULL)-1;
    unsigned keys=!!(s->save.flags&HAD_SILVER)+!!(s->save.flags&HAD_GOLD);
    TrickHand *h=&s->cards;
    *h=(TrickHand){.rng=s->save.seed^UINT32_C(0x50475344),.capacity=growth[level].capacity+keys};
    soul_effects(s);
    for (unsigned i=0;i<growth[level].initial;++i) add_card(h,draw_basic(h,NULL));
    for (unsigned i=0;i<s->effects.initial;++i) add_card(h,1+card_roll(h,3));
    debug_log("PGSD cards start count=%u cap=%u first=%u\n",h->count,h->capacity,h->cards[0].id);
}

static void draw_after_drink(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    const Round *r=s->round;
    for (unsigned j=h->count;j--;) {
        if (h->cards[j].turns && !--h->cards[j].turns) remove_card(h,j);
    }
    h->discard_mask=0;
    h->draw_first=h->count;
    memset(h->draw_source,0,sizeof h->draw_source);
    for (unsigned i=0;i<3;++i) if (r->player_mask&(1u<<i)) {
        unsigned id=r->drink_ids[i];
        const DrawRule *rule=(id && id<=120 && id%10==0) ? &draw_rules[id/10] : NULL;
        add_card(h,draw_basic(h,rule));
        if (rule && rule->special && h->count<TRICK_SLOTS) {
            h->draw_source[h->count]=id/10;
            add_card(h,rule->special);
        }
        if (h->liver) add_card(h,TRICK_LIVER+h->liver-1);
    }
    for (unsigned i=0;i<h->bonus_checks;++i) add_card(h,TRICK_CHECK);
    if (h->kiss) {
        h->count=h->draw_first=0;
        memset(h->draw_source,0,sizeof h->draw_source);
        for (unsigned i=1;i<h->kiss;++i) add_card(h,TRICK_CHECK);
    }
    h->taken=0;
    h->twice=h->forced=h->half=h->double_cpu=h->after_drink=false;
    h->played=h->targets=h->bonus_checks=h->liver=h->kiss=0;
    if (!s->interactive_cards && h->count>h->capacity) h->count=h->capacity;
    debug_log("PGSD cards draw count=%u cap=%u first=%u\n",h->count,h->capacity,h->cards[0].id);
}

int story_trick_requirement(const StoryFlow *s,unsigned id,unsigned rank)
{
    if (!id || id>TRICK_RESET || rank>3) return 0;
    int need=trick_rules[id].required[rank]+s->effects.offset+(story_has_rule(s,9) ? 20 : 0);
    if (id==TRICK_KISS) {
        int limit=s->round->player_limit;
        if (!s->table || !limit) story_player_level(s,NULL,NULL,&limit);
        need+=limit;
    }
    return need>0 ? need : 0;
}

unsigned story_trick_rank(const StoryFlow *s,unsigned id)
{
    unsigned rank=0;
    if (id && id<=TRICK_RESET)
        while (rank<3 && rank<s->cards.rank_cap[id] &&
               s->round->player_heat>=story_trick_requirement(s,id,rank+1)) ++rank;
    return rank;
}

unsigned story_trick_targets(unsigned id)
{
    return id==TRICK_CHECK || id==TRICK_BLESS || id==TRICK_BREAK || id==TRICK_COIN;
}

bool story_trick_available(const StoryFlow *s,unsigned id)
{
    const Round *r=s->round;
    return id && id<=TRICK_RESET && r->phase==ROUND_PICK && !s->cards.forced &&
           (!story_has_rule(s,19) || s->save.coins>=100) &&
           (!story_has_rule(s,12) || s->fam.allowed==id) &&
           r->player_heat>=story_trick_requirement(s,id,0) &&
           (id!=TRICK_CHECK || (r->known&7)!=7);
}

static bool any_tricks(const StoryFlow *s)
{
    for (unsigned i=0;i<s->cards.count;++i)
        if (story_trick_available(s,s->cards.cards[i].id)) return true;
    return false;
}

void story_open_tricks(StoryFlow *s)
{
    if (s->state==FLOW_PLAY && story_can_play(s) && any_tricks(s)) {
        original_events_select_glass();
        script(s,FLOW_TRICKS,"CS_Battle_Trick_Wait_Select");
    }
}

void story_pass_tricks(StoryFlow *s)
{
    if (s->state==FLOW_TRICKS && story_can_play(s)) {
        s->cards.played=0;
        script(s,FLOW_TRICK_END,"CS_Battle_Trick_Select_End");
    }
}

static unsigned bits3(unsigned m) { return (m&1)+((m>>1)&1)+((m>>2)&1); }

bool story_play_trick(StoryFlow *s,unsigned slot,unsigned targets)
{
    TrickHand *h=&s->cards;
    if (s->state!=FLOW_TRICKS || !story_can_play(s) || slot>=h->count || targets>7) return false;
    unsigned id=h->cards[slot].id;
    if (!story_trick_available(s,id) || bits3(targets)!=story_trick_targets(id) ||
        (id==TRICK_CHECK && (targets&s->round->known))) return false;
    h->pending_card=h->cards[slot];
    h->pending_slot=slot;
    h->was_committed=s->round->committed;
    h->played=id;
    h->targets=targets;
    h->rank=story_trick_rank(s,id);
    h->forced=trick_rules[id].forced;
    if (id==SELF_DESTRUCT_ID) ++h->overuse;
    s->round->committed=true;
    remove_card(h,slot);
    debug_log("PGSD cards play id=%u rank=%u mask=%u left=%u\n",id,h->rank,targets,h->count);
    script(s,FLOW_TRICK_END,"CS_Battle_Trick_Select_End");
    return true;
}

static void apply_trick(StoryFlow *s)
{
    /* Movie cancellation restores the card before this commit point. */
    if (story_has_rule(s,19) && s->save.coins>=100) s->save.coins-=100;
    TrickHand *h=&s->cards;
    Round *r=s->round;
    unsigned id=h->played,mask=h->targets,i=(mask&1) ? 0 : (mask&2) ? 1 : 2;
    int value=trick_rules[id].value[h->rank],extra=trick_rules[id].extra[h->rank];
    unsigned before=r->known;
    switch (id) {
    case TRICK_CHECK:
        r->known|=mask;
        r->peek=i;
        if (r->known!=7 && value && (int)card_roll(h,100)<value) {
            unsigned n=card_roll(h,3-bits3(r->known));
            for (unsigned j=0;j<3;++j) if (!(r->known&(1u<<j)) && !n--) { r->known|=1u<<j;break; }
        }
        break;
    case TRICK_DOUBLE:h->half=value && (int)card_roll(h,100)<value;break;
    case TRICK_COOL:
        r->player_heat+=value;
        if (r->player_heat<0) r->player_heat=0;
        r->player_limit+=extra;
        if (r->player_limit<1) r->player_limit=1;
        break;
    case TRICK_BLESS:
        r->cups[i]*=value;
        r->known|=mask; /* SelectGlass_MultiplyAlcohol calls OpenToPlayer. */
        break;
    case TRICK_BELL:h->double_cpu=(int)card_roll(h,100)<value;break;
    case TRICK_BREAK:
        if (value && (int)card_roll(h,100)<value) h->bonus_checks=extra;
        break;
    case TRICK_DOPING:h->liver=h->rank+1;break;
    case TRICK_COIN:
        r->drink_ids[i]=h->water ? 30 : 40;
        r->cups[i]=(r->drink_ids[i]==30 ? -3 : 9)*(story_has_rule(s,2) ? 3 : story_has_rule(s,1) ? 2 : 1);
        r->known|=mask;
        break;
    case TRICK_KISS:s->used_kiss=true;h->kiss=value+1;break;
    case TRICK_RESET:
        for (unsigned j=0;j<h->count;++j) if (h->cards[j].id<TRICK_LIVER) {
            h->cards[j].id=0;
            h->cards[j].id=draw_basic(h,NULL);
        }
        if (value && (int)card_roll(h,100)<value && h->count<h->capacity) add_card(h,TRICK_CHECK);
        break;
    }
    h->effect_started=s->now;
    h->effect_mask=mask|(r->known&~before);
    const char *cue=id==TRICK_CHECK ? "Trick_Check_Ignite" :
        id==TRICK_BLESS ? "Trick_DemonBlessing_Effect" :
        id==TRICK_BREAK ? "Trick_Breakthrough_Shatter" :
        id==TRICK_COIN ? (h->water ? "Trick_HeavenHell_Water" : "Trick_HeavenHell_Spirytus") : NULL;
    if (cue) {
        char path[96];
        snprintf(path,sizeof path,"/Game/Bacchus/Audio/SE/%s",cue);
        audio_play_named(path,AUDIO_EFFECT);
    }
    debug_log("PGSD cards resolved id=%u known=%u heat=%d limit=%d\n",id,r->known,r->player_heat,r->player_limit);
}

/* Freeze both totals at lock, before the animation and the last-round
 * victory prediction. The board and XP use this same settlement. */
static void trick_totals(StoryFlow *s)
{
    Round *r=s->round;
    TrickHand *h=&s->cards;
    int player=0,cpu=0;
    for (unsigned i=0;i<3;++i) {
        if (r->player_mask&(1u<<i)) player+=r->cups[i];
        if (r->cpu_mask&(1u<<i)) cpu+=r->cups[i];
    }
    if (story_has_rule(s,17) && player<=cpu)
        r->player_limit=r->player_limit>10 ? r->player_limit-10 : 1;
    if (story_has_rule(s,13)) cpu=-cpu;
    if (h->half && player>0) player/=2;
    if (player>0) {
        for (unsigned i=0;i<h->count;++i) {
            int id=h->cards[i].id;
            if (id>=TRICK_DRUNK) player+=id-TRICK_DRUNK+1;
            else if (id>=TRICK_LIVER) player-=id-TRICK_LIVER+1;
        }
        if (player<0) player=0;
    }
    if (h->kiss && player>0) { cpu+=player;player=0; }
    if (story_has_rule(s,14) && r->cpu_heat+cpu>=r->cpu_limit &&
        r->cpu_heat+cpu<r->cpu_limit+10) cpu=r->cpu_limit-6-r->cpu_heat;
    r->adjusted=true;
    r->player_delta=player;
    r->cpu_delta=cpu;
}

unsigned story_trick_time(const StoryFlow *s)
{
    return s->now-s->action_started;
}

/* WB_CoinFlip.IsCurrentFront? uses inclusive ranges on the displayed
 * flipbook counter. Only the loop changes speed, never the throw movie. */
unsigned story_coin_frame(unsigned rank,unsigned elapsed)
{
    static const unsigned fps[]={60,40,24,12};
    return (uint64_t)elapsed*fps[rank&3]/1000%18;
}

bool story_coin_water(unsigned frame)
{
    return frame<=5 || frame>=15;
}

unsigned story_trick_hide_numbers(const StoryFlow *s)
{
    const TrickHand *h=&s->cards;
    /* BP_Glass.Active Effect hides Scale for 0.625 s before Update Text. */
    return s->state==FLOW_TRICK_REACTION && s->now-h->effect_started<625 &&
        (h->played==TRICK_CHECK || h->played==TRICK_BLESS || h->played==TRICK_COIN) ?
        h->effect_mask : 0;
}

static void trick_react(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    const TrickRule *rule=&trick_rules[h->played];
    h->effect_started=s->now;
    if (!h->after_drink) apply_trick(s);
    /* Even a successful bell runs the swirl and the rank-specific line. */
    if (*rule->reaction) script(s,FLOW_TRICK_REACTION,rule->reaction);
    else s->state=FLOW_TRICK_REACTION;
}

static void trick_movie(StoryFlow *s)
{
    const TrickRule *rule=&trick_rules[s->cards.played];
    s->action_started=s->now;
    s->cards.movie=media_play(MEDIA_PLAYER,rule->movie,false);
    script(s,FLOW_TRICK_MOVIE,rule->script);
}

static void finish_trick_movie(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    h->movie=false;
    if (h->played==TRICK_COIN) {
        s->state=FLOW_COIN_SPIN;
        s->action_started=s->now;
        h->spin_frame=0;
        debug_log("PGSD coin spin rank=%u\n",h->rank);
    } else trick_react(s);
}

bool story_movie_action(StoryFlow *s,bool cancel)
{
    TrickHand *h=&s->cards;
    if (s->state!=FLOW_TRICK_MOVIE || !h->played) return false;
    /* Kiss is already applied to the locked glasses when its movie starts. */
    if (cancel && (h->after_drink || h->count>=TRICK_SLOTS || h->pending_slot>h->count ||
                   h->pending_card.id!=h->played)) return false;
    original_events_end_movie();
    audio_stop_bus(AUDIO_EFFECT);
    if (h->after_drink) audio_stop_bus(AUDIO_VOICE);
    if (h->movie) media_stop_title(); /* MEDIA_PLAYER, after the prior GPU frame drained */
    debug_log("PGSD movie %s id=%u slot=%u\n",cancel ? "cancel" : "skip",h->played,h->pending_slot);
    if (!cancel) {
        finish_trick_movie(s);
        return true;
    }
    unsigned slot=h->pending_slot;
    memmove(h->cards+slot+1,h->cards+slot,(h->count-slot)*sizeof(*h->cards));
    h->cards[slot]=h->pending_card;
    ++h->count;
    if (h->played==SELF_DESTRUCT_ID && h->overuse) --h->overuse;
    s->round->committed=h->was_committed;
    h->played=h->targets=h->rank=0;
    h->movie=h->forced=false;
    script(s,FLOW_TRICKS,"CS_Battle_Trick_Wait_Select");
    return true;
}

static void trick_continue(StoryFlow *s)
{
    TrickHand *h=&s->cards;
    unsigned id=h->played;
    h->played=0;
    if (h->after_drink) {
        story_action(s,round_tick(s->round,ROUND_REVEAL_MS));
    } else if (id==TRICK_DOUBLE) {
        h->twice=true;
        h->taken=0;
        script(s,FLOW_PLAY,"CS_Battle_Glass_Wait_Select");
    } else if (id==TRICK_BREAK) {
        story_action(s,round_lock(s->round,0,h->targets));
    } else if (h->overuse<SELF_DESTRUCT_COUNT && any_tricks(s)) script(s,FLOW_TRICKS,"CS_Battle_Trick_Wait_Select");
    else script(s,FLOW_PLAY,"CS_Battle_Glass_Wait_Select");
}
