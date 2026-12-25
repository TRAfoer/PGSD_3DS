/* Save IDs are zero based, packed offers use id+1 to reserve zero for empty. */
enum { ICE_FIRST=38, COMMON_FIRST=41, TIP_LUST=1 };
_Static_assert(sizeof souls/sizeof *souls==SOUL_COUNT,"Update the V3 soul binding");

bool story_soul_owned(const StoryFlow *s,unsigned id)
{
    return id<SOUL_COUNT && (s->save.souls[id/32]&(1u<<(id%32)));
}

unsigned story_soul_price(unsigned id)
{
    return id<SOUL_COUNT ? (unsigned)souls[id].cost : UINT32_MAX;
}

bool story_card_unlocked(const StoryFlow *s,unsigned id)
{
    return id && id<=TRICK_RESET && (id<=3 || (s->effects.unlocked&(1u<<id)));
}

/* Rebuild derived values from the ledger instead of adding bonuses at load. */
static void soul_effects(StoryFlow *s)
{
    SoulEffects *e=&s->effects;
    *e=(SoulEffects){.coin_multiplier=1};
    memset(s->cards.rank_cap,0,sizeof s->cards.rank_cap);
    for (unsigned i=0;i<SOUL_COUNT;++i) if (story_soul_owned(s,i)) {
        const SoulRule *r=&souls[i];
        e->drinks|=r->drinks;
        e->boost|=r->boost;
        e->limit+=r->limit;
        e->free_changes+=r->changes;
        e->initial+=r->initial;
        e->offset+=r->offset;
        e->coin_multiplier*=r->coins;
        for (unsigned j=1;j<=TRICK_RESET;++j)
            if ((r->cards&(1<<j)) && (unsigned)r->rank>s->cards.rank_cap[j])
                s->cards.rank_cap[j]=r->rank;
    }
    if (s->save.flags&HAD_FRAGMENT) e->drinks|=1u<<7;
    for (unsigned j=0;j<7;++j) if (e->drinks&(1u<<j))
        e->unlocked|=1u<<draw_rules[5+j].special;
}

static void expire_souls(StoryFlow *s)
{
    for (unsigned i=COMMON_FIRST;i<SOUL_SILVER;++i)
        s->save.souls[i/32]&=~(1u<<(i%32));
    s->save.offers=0;
    soul_effects(s);
}

static bool eligible(const StoryFlow *s,unsigned id)
{
    if (id>=SOUL_COUNT || story_soul_owned(s,id)) return false;
    if (id>=SOUL_SILVER)
        return !s->lower && s->save.level_wins==3 && s->save.level==id-SOUL_SILVER+1 &&
               !(s->save.flags&(id==SOUL_SILVER ? HAD_SILVER : HAD_GOLD));
    const SoulRule *r=&souls[id];
    if (s->lower!=(id>=ICE_FIRST && id<COMMON_FIRST) || s->save.level<(unsigned)r->level ||
        (r->lust && !(s->save.tips&TIP_LUST)) || (r->previous && !story_soul_owned(s,r->previous-1)))
        return false;
    int n=0;
    for (unsigned mask=s->effects.drinks;mask;mask&=mask-1) ++n;
    return n>=r->min_drinks;
}

unsigned story_soul_count(const StoryFlow *s)
{
    unsigned count=0;
    for (unsigned v=s->save.offers;v;v>>=8) ++count;
    return count;
}

static void soul_visit(StoryFlow *s)
{
    soul_effects(s);
    if (s->save.offers) return;
    if (s->lower) {
        for (unsigned i=ICE_FIRST;i<COMMON_FIRST;++i)
            if (eligible(s,i)) { s->save.offers=i+1;break; }
        return;
    }
    /* Native slot count and common/unique split are absent from the cooked
     * levels. Use up to four distinct offers, reserving one common draw. */
    unsigned count=growth[story_player_level(s,NULL,NULL,NULL)-1].soul_capacity;
    if (count>SOUL_OFFERS) count=SOUL_OFFERS;
    TrickHand random={.rng=s->save.seed^UINT32_C(0x534f554c)};
    bool used[SOUL_COUNT]={0};
    unsigned series=0;
    for (unsigned slot=0;slot<count;++slot) {
        unsigned weights[SOUL_SILVER]={0},total=0;
        for (unsigned pass=0;pass<2 && !total;++pass) {
            bool common=(slot+1==count) != (pass!=0);
            for (unsigned i=0;i<SOUL_SILVER;++i) {
                if ((i>=COMMON_FIRST)!=common || used[i] || !eligible(s,i)) continue;
                if (!common && (series&(1u<<souls[i].series))) continue;
                total+=(weights[i]=souls[i].weight);
            }
        }
        if (!total) break;
        unsigned roll=card_roll(&random,total);
        for (unsigned i=0;i<SOUL_SILVER;++i) {
            if (roll>=weights[i]) { roll-=weights[i];continue; }
            s->save.offers|=(i+1)<<(8*slot);
            used[i]=true;
            series|=1u<<souls[i].series;
            debug_log("PGSD soul offer slot=%u id=%u cost=%d\n",slot,i,souls[i].cost);
            break;
        }
    }
}

bool story_soul_offer(StoryFlow *s,unsigned slot,unsigned spot)
{
    if (s->state!=FLOW_SEARCH || !spot || (spot&(spot-1)) || (s->save.inspected&spot) ||
        slot>SOUL_OFFERS) return false;
    unsigned id=slot==SOUL_OFFERS ? SOUL_SILVER+s->save.level-1 : ((s->save.offers>>(slot*8))&255)-1;
    if (!eligible(s,id)) return false;
    s->soul_index=id;
    s->soul_slot=slot;
    s->soul_spot=spot;
    s->soul_cursor=0;
    s->control=false;
    script(s,FLOW_SOUL,"CS_Search_InteractSoul");
    return s->state==FLOW_SOUL;
}

bool story_soul_buy(StoryFlow *s)
{
    unsigned id=s->soul_index;
    if (s->state!=FLOW_SOUL || original_events_main_busy() || !eligible(s,id) ||
        !s->soul_spot || (s->save.inspected&s->soul_spot) || s->save.coins<story_soul_price(id)) return false;
    /* Debit, grant and retire the point in one rotating checkpoint. A failed
     * write leaves both the wallet and the offer available to the player. */
    StorySave next=s->save;
    next.coins-=souls[id].cost;
    next.souls[id/32]|=1u<<(id%32);
    next.inspected|=s->soul_spot;
    if (id==SOUL_SILVER) next.flags|=SILVER|HAD_SILVER;
    if (id==SOUL_GOLD) next.flags|=GOLD|HAD_GOLD;
    if (!(s->challenge ? story_challenge_write(&next,s->directory) : story_save_write(&next,s->directory))) {
        s->save_failed=true;
        return false;
    }
    story_player_stats(s,s->before_soul);
    s->save=next;
    s->save_failed=false;
    s->pending_save=(StorySave){0};
    soul_effects(s);
    debug_log("PGSD soul bought id=%u coins=%u drinks=%u cards=%u\n",id,(unsigned)next.coins,
              s->effects.drinks,s->effects.unlocked);
    script(s,FLOW_SOUL_GAIN,"CS_Search_AcquireSoul");
    return true;
}

void story_skip_soul(StoryFlow *s)
{
    if (s->state!=FLOW_SOUL_GAIN) return;
    original_events_end_movie();
    hide_player();
    original_presentation_apply(PRESENT_HIDE_FULLSCREEN,0,(float[8]){0},"");
    audio_play_named("/Game/Bacchus/Audio/SE/Soul_Gain",AUDIO_EFFECT);
    s->state=FLOW_SOUL_RESULT;
}

void story_soul_close(StoryFlow *s)
{
    if (s->state!=FLOW_SOUL && s->state!=FLOW_SOUL_RESULT) return;
    if (s->state==FLOW_SOUL_RESULT && s->soul_index>=SOUL_SILVER) {
        script(s,FLOW_KEY,s->soul_index==SOUL_SILVER ? "CS_Search_GetKey_Silver" : "CS_Search_GetKey_Gold");
        return;
    }
    s->state=FLOW_SEARCH;
    s->control=true;
    s->soul_spot=0;
}
