#include "story_flow.h"
#include "drink_pulse.h"
typedef struct {
    int required[4],value[4],extra[4];
    unsigned weight,decay,forced;
    const char *movie;
    unsigned duration;
    const char *script,*reaction;
} TrickRule;
typedef struct { unsigned weight[3],special; } DrawRule;
typedef struct {
    int cost,weight,series,level,previous,min_drinks,lust,drinks,cards,rank;
    int limit,changes,initial,offset,coins,boost;
} SoulRule;
#include "story_rules.h"
#include "media.h"
#include "original_presentation.h"
#include "original_player.h"
#include "drink_board.h"
#include "audio.h"
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

extern void debug_log(const char *fmt,...);

/* Stable facts live in the checkpoint. Notifications describe this transition
 * only. The VM host never starts another script while its caller is executing. */
enum { HAD_FRAGMENT=1u<<19, SILVER=1u<<20, GOLD=1u<<21, HAD_SILVER=1u<<22, HAD_GOLD=1u<<23 };
enum { BGM_SHIFT=16, BGM_MASK=7u<<16, BEST_SHIFT=24, BEST_MASK=127u<<24 };
enum { HARD=1u<<15 };
#define COMMAND(id) (!strcmp(type,"BCS_ChobiCommand_" #id))
#define CONDITION(id) (!strcmp(type,"BCS_ChobiCondition_" #id))
#define PROP(value) (strstr(json,"\"" #value "\"")!=NULL)

static unsigned challenge_bgm(const StorySave *p) { return (p->flags&BGM_MASK)>>BGM_SHIFT; }

static void advance_challenge(StorySave *p,unsigned count)
{
    p->level_wins+=count;
    if (p->level_wins>((p->flags&BEST_MASK)>>BEST_SHIFT))
        p->flags=(p->flags&~BEST_MASK)|(p->level_wins<<BEST_SHIFT);
    if (p->level_wins<CHALLENGE_COUNT) p->table_level=challenge_rounds[p->level_wins].table;
}

unsigned story_display_level(const StoryFlow *s)
{
    return s->challenge && s->save.level_wins<CHALLENGE_COUNT ?
           (unsigned)challenge_rounds[s->save.level_wins].internal : s->save.level;
}

static int phase(unsigned level,int alcohol)
{
    /* CT_MovieSource_Fam_V3, ordinary MainGame.Idle selector intervals. */
    if (level==4) return 4;
    if (level==5) return (alcohol>=19)+(alcohol>=36)+(alcohol>=55);
    if (level==3) return (alcohol>=14)+(alcohol>=27)+(alcohol>=41);
    return (alcohol>=9)+(level==2 && alcohol>=27);
}

OriginalEventContext story_context(const StoryFlow *s)
{
    const StorySave *p=&s->save;
    const Round *r=s->round;
    bool tenth=s->challenge && (p->level_wins+1)%10==0;
    return (OriginalEventContext){.phase=phase(tenth ? 4 : p->level,r->cpu_heat),
        .game_level=p->level,.fam_table_level=tenth ? 4 : p->table_level,.remain_life=p->lives,
        .current_turn=r->number,.fam_alcohol=r->cpu_heat,
        .fam_alcohol_percent=r->cpu_limit ? 100*r->cpu_heat/r->cpu_limit : 0,
        .multiple_of_ten=tenth,.trick_overuse=s->cards.overuse>=SELF_DESTRUCT_COUNT,
        .rng=r->rng ^ s->now,.time_ms=s->now,.flags=p->flags|s->flags};
}

static void checkpoint(StoryFlow *s)
{
    s->save_failed=!(s->challenge ? story_challenge_write(&s->save,s->directory) :
                                    story_save_write(&s->save,s->directory));
    if (s->save_failed) s->pending_save=s->save;
    else s->pending_save=(StorySave){0};
    debug_log("PGSD checkpoint stage=%u level=%u lives=%u wins=%u saved=%d\n",
        (unsigned)s->save.stage,(unsigned)s->save.level,(unsigned)s->save.lives,
        (unsigned)s->save.level_wins,!s->save_failed);
}

void story_retry_save(StoryFlow *s)
{
    /* A game in progress may have spent cards or earned coins by the time
     * we exit. Only retry the original checkpoint, never the live deal. */
    if (!s->save_failed || !s->pending_save.stage) return;
    StorySave *p=&s->pending_save;
    if (s->challenge ? story_challenge_write(p,s->directory) : story_save_write(p,s->directory)) {
        s->save.serial=p->serial;
        s->save_failed=false;
        *p=(StorySave){0};
    }
}

static void script(StoryFlow *s,FlowState state,const char *name)
{
    OriginalEventContext context=story_context(s);
    s->state=state;
    if (!original_events_start(name,&context)) {
        debug_log("PGSD story missing=%s\n",name);
        s->state=FLOW_ERROR;
    }
}

static void music(StoryFlow *s)
{
    unsigned level=s->save.level-1;
    if (s->challenge) {
        if (challenge_bgm(&s->save)) level=challenge_bgm(&s->save)-1;
        if (story_context(s).multiple_of_ten) level=3;
    }
    int cue=0;
    while (cue<2 && s->round->cpu_heat>=levels[level].threshold[cue+1]) ++cue;
    if (cue!=s->cue) audio_play_named(levels[level].battle[cue],AUDIO_MUSIC);
    s->cue=cue;
}

void story_new_hard_challenge(StoryFlow *s)
{
    if (s->challenge && s->fresh && !s->save.stage) s->save.flags|=HARD;
}

unsigned story_player_level(const StoryFlow *s,unsigned *xp,unsigned *next,int *limit)
{
    unsigned n=sizeof(growth)/sizeof(*growth),i=0;
    while (i+1<n && growth[i+1].xp<=s->save.xp) ++i;
    if (limit) *limit=growth[i].limit+s->effects.limit;
    if (xp) *xp=s->save.xp-growth[i].xp;
    if (next) *next=i+1<n ? growth[i+1].xp-growth[i].xp : 0;
    return i+1;
}

static void limits(const StoryFlow *s,Round *r)
{
    const StorySave *p=&s->save;
    if (s->challenge && p->level_wins<CHALLENGE_COUNT) {
        r->cpu_limit=challenge_rounds[p->level_wins].limit;
        if (p->flags&HARD) r->cpu_limit=r->cpu_limit*HARD_PERCENT/100;
    } else r->cpu_limit=levels[p->level-1].limit[p->level_wins<2 ? p->level_wins : 2];
    story_player_level(s,NULL,NULL,&r->player_limit);
}

/* Display the two score columns in sequence. Settlement itself is atomic.
 * The one-glass search preview must never mutate a real battle. */
/* QQ recording 56.65–59.55: the first pip lands on entry, then a
 * five-point drink steps at ~240 ms. Keep both clocks in milliseconds. */
static unsigned tally_duration(int change)
{
    unsigned n=change<0 ? -change : change;
    return n<2 ? 500 : n>=7 ? 1500 : 500+(n-1)*175;
}

unsigned story_player_tally_start(const StoryFlow *s)
{
    return tally_duration(s->round->cpu_heat-s->board.cpu_heat)+200;
}

static int tally_heat(int from,int to,unsigned age)
{
    int diff=to-from;
    unsigned n=diff<0 ? -diff : diff;
    unsigned duration=tally_duration(diff);
    if (age>=duration || !diff) return to;
    int steps=1+age*n/duration;
    return from+(diff<0 ? -steps : steps);
}

static Round board_at(const StoryFlow *s,unsigned now)
{
    Round display=s->preview ? s->board : *s->round;
    if (s->state==FLOW_PLAY && s->cards.overuse>=SELF_DESTRUCT_COUNT && s->glasses_hidden) {
        /* END06 replaces just the player's readout. A real round must
         * still have a positive limit when it is replayed. */
        display.player_limit=display.player_heat=0;
    } else if (s->state==FLOW_JUDGE && !s->preview) {
        unsigned t=now-s->action_started, start=story_player_tally_start(s);
        display.cpu_heat=tally_heat(s->board.cpu_heat,display.cpu_heat,t);
        display.player_heat=t<start ? s->board.player_heat :
            tally_heat(s->board.player_heat,display.player_heat,t-start);
    } else if (s->preview && s->board_face) {
        unsigned t=now-s->action_started;
        int fam=0,you=0;
        if (t<650) display.cpu_heat=fam+(display.cpu_heat-fam)*(int)t/650;
        if (t<950) display.player_heat=you;
        else if (t<1850) display.player_heat=you+(display.player_heat-you)*(int)(t-950)/900;
    }
    return display;
}

KeyView story_key_view(const StoryFlow *s)
{
    /* EVENT_030/050 run inside FLOW_KEY. AfterInteractGlass and the player
     * transform arrive only after ShowItemGet has been dismissed. The first
     * line uses the search billboard. ShowSearchFam / HideSearchFam switch
     * the animated portrait in and out under the two later blackouts. */
    const OriginalPresentationState *p=original_presentation_state();
    if (s->state!=FLOW_KEY || !p->player_transform_revision) return KEY_VIEW_NONE;
    return p->fam_visible && original_events_animation_active() ? KEY_VIEW_CLOSE : KEY_VIEW_BAR;
}

unsigned story_visible_items(const StoryFlow *s)
{
    const OriginalPresentationState *p=original_presentation_state();
    unsigned flags=s->save.flags;
    if (s->challenge || p->keys_hidden || p->glow) return 0;
    /* Soul purchases are saved before their acquisition scene runs. */
    if ((s->state==FLOW_KEY && story_key_view(s)==KEY_VIEW_NONE) ||
        ((s->state==FLOW_SOUL_GAIN || s->state==FLOW_SOUL_RESULT) && s->soul_index>=SOUL_SILVER))
        flags&=~(s->save.level==1 ? SILVER : GOLD);
    unsigned items=((flags&SILVER) ? DISPLAY_SILVER : 0) | ((flags&GOLD) ? DISPLAY_GOLD : 0) |
                   ((flags&HAD_FRAGMENT) && !p->fragment_hidden ? DISPLAY_FRAGMENT : 0);
    unsigned pending=s->pickup==1 ? DISPLAY_FRAGMENT : s->pickup==2 ? DISPLAY_SILVER|DISPLAY_GOLD : 0;
    return items&~(pending|s->item_receipt);
}

Round story_board(const StoryFlow *s) { return board_at(s,s->now); }

void story_player_stats(const StoryFlow *s,int stats[4])
{
    unsigned i=story_player_level(s,NULL,NULL,&stats[0])-1;
    stats[1]=s->save.lives;
    stats[2]=growth[i].initial+s->effects.initial;
    stats[3]=growth[i].capacity+!!(s->save.flags&HAD_SILVER)+!!(s->save.flags&HAD_GOLD);
}

static void hide_player(void);
#include "tricks.inc"
static unsigned fam_multiplier(const StoryFlow *s);

static void battle(StoryFlow *s)
{
    StorySave *p=&s->save;
    bool resume=s->state==FLOW_CONTINUE && p->stage==STORY_BATTLE;
    bool retry=s->state==FLOW_DRAW;
    s->start_requested=s->search_requested=s->opening=s->lower=s->single=s->preview=false;
    s->table=s->glasses_hidden=true;
    s->control=false;
    s->flags=0;
    s->victory=(Victory){0};
    s->used_kiss=false;s->pickup=0;s->item_receipt=0;s->fate=false;
    if (s->level_approved && p->level==3 && p->level_wins>=3 && (p->flags&HAD_FRAGMENT)) {
        p->level=p->table_level=4;
        p->level_wins=0;
        s->flags|=EVENT_LEVEL_ADVANCED;
    }
    s->level_approved=false;
    s->rule=0;s->next_rule=4;s->fam=(FamRules){0};
    s->pulse_strength=0;
    s->rerolls=0;s->reroll_pending=false;s->board_face=false;s->coin_delta=0;
    if (s->challenge && !p->stage) s->flags|=EVENT_LEVEL_ADVANCED;
    if (!resume && !retry && ((p->level==1 && (p->flags&SILVER)) ||
                              (p->level==2 && (p->flags&GOLD)))) {
        ++p->level;
        p->table_level=p->level;
        p->level_wins=0;
        s->flags=EVENT_LEVEL_ADVANCED;
        if (p->level==3) p->flags&=~(SILVER|GOLD);
    }
    p->flags&=~EVENT_LOSE_SEARCH;
    if (!resume) p->seed=s->round->rng;
    p->stage=STORY_BATTLE;
    p->inspected=p->offers=0;
    original_events_leave_match();
    round_init(s->round,p->seed);
    initial_cards(s);
    limits(s,s->round);
    if (s->challenge) {
        if (p->level_wins>=CHALLENGE_COUNT) { s->state=FLOW_ERROR;return; }
        p->table_level=challenge_rounds[p->level_wins].table;
        debug_log("PGSD challenge round=%u internal=%u limit=%d\n",(unsigned)p->level_wins+1,
                  story_display_level(s),s->round->cpu_limit);
    }
    ++s->deal_revision;
    /* Save before applying the one-shot drink bonus. Continuing this battle
     * replays the same start, including the deal, without charging it twice. */
    if (!resume || s->save_failed) checkpoint(s);
    s->cue=-1;
    music(s);
    script(s,FLOW_START,"CS_Battle_Start");
}

static unsigned credit_coins(StorySave *save,uint64_t amount)
{
    unsigned room=save->coins<999 ? 999-save->coins : 0;
    unsigned credited=amount>room ? room : (unsigned)amount;
    save->coins+=credited;
    return credited;
}

/* CalcVictoryCoinReward uses the two final readings, then the full
 * excess above Fam's limit. The threshold is a gate, not a deduction. */
static void victory_coins(StoryFlow *s)
{
    Victory *v=&s->victory;
    Round *r=s->round;
    if (s->state!=FLOW_WIN || v->paid || r->player_heat>=r->player_limit ||
        r->cpu_heat<r->cpu_limit) return;
    uint64_t factor=(uint64_t)s->effects.coin_multiplier*fam_multiplier(s);
    uint64_t base=2ull*((unsigned)r->cpu_heat+(unsigned)r->player_heat);
    uint64_t bonus=(s->flags&EVENT_FAM_OVERKILL) ? 5ull*(r->cpu_heat-r->cpu_limit) : 0;
    uint64_t total=(base+bonus)*factor;
    v->paid=true;
    original_presentation_apply(PRESENT_UI,0,(float[8]){PRESENT_UI_COIN,1},"");
    v->paid_at=s->now;
    v->payout=credit_coins(&s->save,total);
    v->bonus=bonus*factor>UINT32_MAX ? UINT32_MAX : (unsigned)(bonus*factor);
    if (v->payout) audio_play_named("/Game/Bacchus/Audio/SE/GainCoins",AUDIO_EFFECT);
    debug_log("PGSD victory base=%u overkill=%u paid=%u coins=%u\n",
              (unsigned)(base*factor),v->bonus,v->payout,(unsigned)s->save.coins);
}

static unsigned ending_bit(const char *json)
{
    const char *v=strstr(json,"\"EndingID\":");
    unsigned id=v ? strtoul(v+11,NULL,10) : 0;
    return id>=1 && id<=11 ? 1u<<(id-1) : 0;
}

/* Decide once per loss, before saving the search. Both native chances
 * are defaults omitted by cooking. Use CS_Search_DoorToBar's 50/5 split. */
static bool fall_on_return(const StoryFlow *s)
{
    const Round *r=s->round;
    if (r->player_heat<r->player_limit+10) return false;
    uint32_t x=r->rng ^ (s->save.losses*0x9e3779b9u);
    x^=x<<13;x^=x>>17;x^=x<<5;
    return x%100<((s->save.endings&16) ? 5u : 50u);
}

static bool command(const char *type,const char *json,const char *name,unsigned index,void *user)
{
    StoryFlow *s=user;
    StorySave *p=&s->save;
    (void)name;
    Victory *v=&s->victory;
    if (!strcmp(type,"BP_ChobiCommand_AddCoinBattleWin_C")) {
        victory_coins(s);
    } else if (COMMAND(TiltBoard)) {
        bool tilt=!strstr(json,"\"Reset\":true");
        if (v->tilted!=tilt) {
            v->tilted=tilt;
            v->tilt_at=s->now;
            if (tilt) audio_play_named("/Game/Bacchus/Audio/SE/Bodyfall",AUDIO_EFFECT);
        }
    } else if (COMMAND(SpawnEffect) && strstr(json,"NS_Firefly_Fam")) {
        v->sparks=true;v->stopping=false;
        v->sparks_at=s->now;
        v->side=strstr(json,"\"X\":-80")!=NULL;
    } else if ((COMMAND(StopEffectImmediate) || COMMAND(StopEffect)) && PROP(Firefly)) {
        v->stopping=true;v->stop_at=s->now;
        if (COMMAND(StopEffectImmediate)) v->sparks=false;
    } else if (COMMAND(PlayFullscreenFlipbook) && strstr(json,"PF_TRICKEFFECT_CONFUSE_A")) {
        s->cards.swirl_start=s->now;
        s->cards.swirling=true;
        s->cards.fading=false;
    } else if (COMMAND(StopFullscreenFlipbook) && s->cards.swirling) {
        s->cards.swirl_end=s->now;
        s->cards.fading=true;
    } else if (COMMAND(StartMainGame) || COMMAND(RestartMainGame)) {
        if (strstr(json,"\"EventScene\":true")) {
            s->opening=false;s->table=true;s->glasses_hidden=true;
        } else s->start_requested=true;
    } else if (COMMAND(EndMainGame)) {
        s->table=s->single=false;
        s->glasses_hidden=true;
    } else if (COMMAND(StartSearchMode) || COMMAND(ResumeSearchMode)) {
        s->table=false;s->single=false;
        if (strstr(json,"\"EventScene\":true")) { s->opening=true;return true; }
        s->search_requested=true;
        if (!COMMAND(ResumeSearchMode) && p->stage!=STORY_SEARCH) {
            if (strstr(json,"\"Win\":false")) {
                if (p->lives) --p->lives;
                ++p->losses;
                p->flags|=EVENT_LOSE_SEARCH;
            } else {
                ++p->wins;
                if (s->challenge) advance_challenge(p,1);
                else if (p->level_wins<3) ++p->level_wins;
                p->flags&=~EVENT_LOSE_SEARCH;
            }
            p->stage=STORY_SEARCH;
            expire_souls(s);
            p->seed=s->round->rng;
            p->inspected=(p->flags&EVENT_LOSE_SEARCH) && fall_on_return(s) ? TRIP_PENDING : 0;
            checkpoint(s);
        }
        s->lower=(p->flags&EVENT_LOSE_SEARCH)!=0;
    } else if (COMMAND(WarpPlayer)) {
        s->opening=PROP(OP_EnterBar);
        s->lower=PROP(Lose);
        return s->opening || s->lower || PROP(AfterInteractGlass);
    } else if (COMMAND(EnablePlayerControl) || COMMAND(DisablePlayerControl)) {
        s->control=COMMAND(EnablePlayerControl);
    } else if (COMMAND(AddGlass) && strstr(name,"CS_EVENT_230_00")) {
        s->fate=true;
    } else if (COMMAND(ArrangeGlassesSymmetric) || (COMMAND(SetGlassLabel) && s->fate)) {
        /* The two labelled cups share the event choice input on the lower screen. */
    } else if (COMMAND(BreakAllGlasses)) {
        if (s->fate) s->shatter_at=s->now;
        s->fate=false;
    } else if (COMMAND(AddGlass) && strstr(json,"\"DrinkID\":10")) {
        s->single=true;s->glasses_hidden=false;
    } else if (COMMAND(RemoveAllGlasses)) {
        s->fate=s->single=false;s->glasses_hidden=true;
    } else if (COMMAND(UseBarDrink)) {
        p->flags|=EVENT_BAR_DRINK_USED;
    } else if (COMMAND(PrepareBoardDrinkPreview)) {
        s->table=s->preview=true;
        s->board=(Round){.phase=ROUND_PICK,.focus=1,.pick=-1,.cpu_pick=-1,.peek=1,.cups={0,1,0}};
        limits(s,&s->board);
    } else if (COMMAND(ShowBoardDrinkPreview) && s->preview) {
        s->board.cpu_heat=s->board.player_heat=1;
        s->action_started=s->now;
    } else if ((COMMAND(BoardFaceToCamera) || COMMAND(BoardEndFaceToCamera)) && s->preview) {
        s->board_face=COMMAND(BoardFaceToCamera);
        s->board.phase=s->board_face ? ROUND_RESULT : ROUND_PICK;
    } else if (COMMAND(SetGlassLabel) && s->preview && strstr(json,"\"LocalizedString\":\"1\"")) {
        s->board.peek=1;
    } else if (COMMAND(EndBoardDrinkPreview)) {
        s->preview=s->board_face=s->table=false;
    } else if (COMMAND(ApplyBattleStartBonus)) {
        if (p->flags&EVENT_BAR_DRINK_USED) {
            s->round->cpu_heat=s->round->player_heat=1;
            p->flags&=~EVENT_BAR_DRINK_USED;
        }
    } else if (COMMAND(AdvanceChallengeRounds) && s->challenge) {
        unsigned skip=strstr(json,"\"Count\":10") ? 10 : 5;
        if (p->coins<skip*80 || p->level_wins+skip>=CHALLENGE_COUNT) return false;
        p->coins-=skip*80;
        advance_challenge(p,skip);
    } else if (COMMAND(SetChallengeBGMLevel) && s->challenge) {
        const char *key=strstr(json,"\"Level\":");
        if (!key || key[8]<'1' || key[8]>'5') return false;
        p->flags=(p->flags&~BGM_MASK)|((uint32_t)(key[8]-'0')<<BGM_SHIFT);
    } else if (COMMAND(SetPresentationLevel) || COMMAND(ReleaseWinCamera)) {
        /* The final dialogue switches its selector back to the first level. */
    } else if (COMMAND(AchieveEnding)) {
        unsigned bit=ending_bit(json);
        if (!bit) return false;
        s->ending=__builtin_ctz(bit)+1;
        p->run_endings|=bit;
        p->endings|=bit;
        s->fate=false;
    } else if (COMMAND(RetryFromSearchOnRetry) || COMMAND(RetryFromPreviousSearchOnRetry)) {
        s->retry_search=true;
        s->retry_previous=COMMAND(RetryFromPreviousSearchOnRetry);
    } else if (COMMAND(ApproveLevelAdvance)) {
        s->level_approved=true;
    } else if (COMMAND(PlaySequence) && strstr(json,"LS_PukePlayer")) {
        original_presentation_puke(true);
        original_events_delay(10000);
    } else if (COMMAND(ShowDeathCall) || COMMAND(HideDeathCall)) {
        original_presentation_effect("death",COMMAND(ShowDeathCall));
        if (COMMAND(ShowDeathCall)) audio_play_named("/Game/Bacchus/Audio/SE/Blackout",AUDIO_EFFECT);
    } else if (COMMAND(ShowGlowImage) || COMMAND(HideGlowImages)) {
        original_presentation_effect("glow",COMMAND(ShowGlowImage));
    } else if (COMMAND(ShowNoise) || COMMAND(HideNoise)) {
        original_presentation_effect("noise",COMMAND(ShowNoise));
    } else if (COMMAND(ShowItemGet)) {
        /* Presentation only. WaitPickKeyItems / FLOW_KEY own the grant. */
        s->item_receipt=PROP(SYS_00KEY_01_00) ? DISPLAY_SILVER :
                        PROP(SYS_00KEY_02_00) ? DISPLAY_GOLD :
                        PROP(SYS_00KEY_03_00) ? DISPLAY_FRAGMENT : 0;
        if (!s->item_receipt) return false;
        s->receipt_at=s->now;
        debug_log("PGSD item receipt=%u\n",s->item_receipt);
    } else if (COMMAND(WaitPickKeyItems)) {
        s->pickup=PROP(KEY_GODDESS_FRAGMENT) ? 1 : 2;
        s->pickup_at=s->now;
        original_events_prompt(s->pickup==1 ? "拾取女神碎片" : "拾取金钥匙和银钥匙",NULL);
    } else if (COMMAND(MarkPaintingSeen)) {
        if (s->painting>=1 && s->painting<=3) {
            p->tips|=1u<<(9+3*(s->painting-1));
            checkpoint(s);
        }
    } else if (COMMAND(StopSE)) {
        audio_stop_bus(AUDIO_EFFECT);
    } else if (COMMAND(ShowBoardPlayerAlcoholMaxPreview)) {
        s->board.player_heat=s->board.player_limit;
    } else if (COMMAND(PlayStaffRoll)) {
        s->credits_at=s->now;
        s->credits_duration=strstr(json,"END020") ? 115900 : 135740;
        original_events_delay(1);
    } else if (COMMAND(ShowComicChromaKey)) {
        bool movie=strstr(json,"MT_Comic_Movie")!=NULL;
        original_presentation_apply(PRESENT_IMAGE,0,(float[8]){0},
            movie ? "/Game/Bacchus/Art/UI/Comic/MT_Comic_Movie" : "/Engine/EngineResources/Black");
        original_presentation_effect("backdrop",movie);
    } else if (COMMAND(ShowComicFlipbook)) {
        original_presentation_effect(strstr(json,"\"Height\":128") ? "ghost_close" : "ghost",
                                     strstr(json,"PassiveSpecial")!=NULL);
    } else if (COMMAND(SetKeyItemDisplayHidden) || COMMAND(SetGoddessFragmentDisplayHidden)) {
        original_presentation_effect(COMMAND(SetKeyItemDisplayHidden) ? "keys_hidden" : "fragment_hidden",
                                     strstr(json,"\"bHidden\":false")==NULL);
    } else if (COMMAND(SetVoiceEffect) || COMMAND(ClearVoiceEffect) ||
               COMMAND(VanishActor) ||
               COMMAND(SetActorTexture) || (COMMAND(MarkTipAcquired) && strstr(json,"PaintingMemo")) ||
               ((COMMAND(SpawnActor) || COMMAND(DestroyActor)) &&
                (strstr(json,"EVE110_Key") || strstr(json,"GoddessFragment")))) {
        debug_log("PGSD story effect=%s node=%u\n",type,index);
    } else if (COMMAND(PreloadMovie)) {
        original_presentation_apply(PRESENT_PRELOAD,0,(float[8]){0},json);
    } else if (COMMAND(SetFamInRoom)) {
        if (strstr(json,"\"bInRoom\":true")) p->flags|=EVENT_FAM_IN_ROOM;
        else p->flags&=~EVENT_FAM_IN_ROOM;
    } else if (COMMAND(MarkTipAcquired) && PROP(LustSoul)) {
        p->tips|=TIP_LUST;
    } else if (COMMAND(SetPlayerInFamRoom)) {
        if (strstr(json,"\"bInRoom\":true")) p->inspected|=IN_FAM_ROOM;
        else p->inspected&=~IN_FAM_ROOM;
    } else if (COMMAND(RecordOneNight)) {
        if (p->nights<UINT32_MAX) ++p->nights;
        p->flags&=~EVENT_FAM_IN_ROOM;
    } else if (s->state==FLOW_SOUL_GAIN && !strcmp(type,"CBS_Command_CallFunction") && PROP(HideSoul)) {
        original_presentation_apply(PRESENT_HIDE_FULLSCREEN,0,(float[8]){0},"");
    } else if (COMMAND(ChoiceDialogue) || COMMAND(ShowSoulResult) ||
               (!strcmp(type,"CBS_Command_CallFunction") &&
                (PROP(ShowDialogueForSearch) || PROP(ShowChoiseWidget)))) {
        /* Soul prompts and receipts are drawn on the touch screen. */
    } else if (s->state==FLOW_FAM_DOOR && COMMAND(ShowTutorial)) {
        /* The permanent discovery is recorded by MarkTipAcquired. */
    } else if (COMMAND(RadialBlur)) {
        s->radial_active=true;
        s->radial_started=s->now;
    } else if ((COMMAND(SpawnActor) && (strstr(json,"BP_Event000_FamWave") || PROP(EV000_DrunkEffect))) ||
               (COMMAND(DestroyActor) && PROP(EV000_DrunkEffect)) ||
               (COMMAND(Achievement) && PROP(TROPHY_01)) ||
               (!strcmp(type,"CBS_Command_CallFunction") && (PROP(HideDialogueForSearch) ||
                PROP(StopSoulLoopSE) || PROP(HideSoul))) ||
               COMMAND(CountUpFamAlcoholMax) ||
               COMMAND(PreloadClass) || COMMAND(PreloadFamAnim) || COMMAND(PreloadFamTrickCutIn) ||
               COMMAND(ShowLevelRoundBanner) ||
               COMMAND(PlayFullscreenFlipbook) || COMMAND(StopFullscreenFlipbook) ||
               COMMAND(SpawnEffect) || COMMAND(StopEffect) || COMMAND(StopEffectImmediate) ||
               COMMAND(BoardFaceToCamera) ||
               COMMAND(BoardEndFaceToCamera) || COMMAND(ShowBoardDrinkPreview) || COMMAND(SetGlassLabel)) {
        /* Native UE effects, tutorial actor, achievement and economy services
         * have no 3DS implementation. Keep their exact source locations visible. */
        debug_log("PGSD story pending=%s node=%u\n",type,index);
    } else return false;
    return true;
}

static bool condition(const char *type,const char *json,const OriginalEventContext *c,bool *result,void *user)
{
    const StoryFlow *s=user;
    if (!strcmp(type,"CBS_Condition_ArgBool") && PROP(IsFirst)) {
        *result=s->state==FLOW_RULE ? !s->fam.offered : s->round->number==4;
    } else if (!strcmp(type,"CBS_Condition_ArgInt") && PROP(PartnerFamSkillID)) {
        *result=s->fam.partner!=0;
    } else if (!strcmp(type,"CBS_Condition_ArgInt") && PROP(TrickRank)) {
        const char *v=strstr(json,"\"Value\":");
        *result=s->cards.rank==(v ? strtoul(v+8,NULL,10) : 0);
    } else if (!strcmp(type,"CBS_Condition_ArgInt") && PROP(FamSkillID)) {
        const char *v=strstr(json,"\"Value\":");
        *result=v && s->rule==strtoul(v+8,NULL,10);
    } else if (CONDITION(HasKey) || CONDITION(EverAcquiredKey)) {
        bool ever=CONDITION(EverAcquiredKey);
        uint32_t mask=PROP(KEY_SILVER) ? (ever ? HAD_SILVER : SILVER) :
                      PROP(KEY_GOLD) ? (ever ? HAD_GOLD : GOLD) :
                      PROP(KEY_GODDESS_FRAGMENT) ? HAD_FRAGMENT : 0;
        *result=(s->save.flags&mask)!=0;
    } else if (CONDITION(ChallengeBGMLevel)) {
        unsigned level=challenge_bgm(&s->save);
        *result=strstr(json,"GreaterOrEqual") ? level>=1 : strstr(json,"LessOrEqual") ? level<=3 : level==4;
    } else if (CONDITION(ChallengeCanAdvance5) || CONDITION(ChallengeCanAdvance10)) {
        unsigned skip=CONDITION(ChallengeCanAdvance5) ? 5 : 10;
        *result=s->challenge && s->save.coins>=skip*80 && s->save.level_wins+skip<CHALLENGE_COUNT;
    } else if (CONDITION(TipAcquired)) {
        /* Host-only conditions retain bNegate in the cooked JSON. */
        *result=(PROP(LustSoul) && (s->save.tips&TIP_LUST)) != (strstr(json,"\"bNegate\":true")!=NULL);
    } else if (CONDITION(SeenFirstPlayHelp)) {
        *result=false;
    } else if (CONDITION(TripDeath)) {
        *result=(s->save.inspected&TRIP_PENDING)!=0;
    } else if (CONDITION(OneNightEnding)) {
        *result=s->save.nights>=2;
    } else if (CONDITION(EndingReachedThisRun) || CONDITION(EndingAchieved)) {
        *result=((CONDITION(EndingAchieved) ? s->save.endings : s->save.run_endings)&ending_bit(json))!=0;
    } else if (CONDITION(HasEscapeSpecialSoul)) {
        *result=story_soul_owned(s,ICE_FIRST) && story_soul_owned(s,ICE_FIRST+1) && story_soul_owned(s,ICE_FIRST+2);
    } else if (CONDITION(SoulEnduresRecall)) {
        *result=(s->save.flags&HAD_FRAGMENT)!=0;
    } else if (CONDITION(FamAlcoholPercent)) {
        *result=c->fam_alcohol_percent>=50;
    } else return false;
    if (!CONDITION(TipAcquired) && strstr(json,"\"bNegate\":true")) *result=!*result;
    return true;
}

void story_title(StoryFlow *s,Round *round,const char *directory,bool fresh,bool challenge)
{
    *s=(StoryFlow){.fresh=fresh,.round=round,.directory=directory,.challenge=challenge};
    *round=(Round){.rng=round->rng,.pick=-1,.cpu_pick=-1,.peek=-1};
    StorySave stored;
    bool loaded=challenge ? story_challenge_load(&stored,directory) : story_save_load(&stored,directory);
    if (fresh || !loaded || stored.stage==STORY_OVER) {
        s->save=(StorySave){.level=challenge ? 5 : 1,.table_level=1,.lives=3,.seed=round->rng,
            .flags=challenge ? EVENT_CHALLENGE|(stored.flags&(BGM_MASK|BEST_MASK)) : 0,
            .endings=stored.endings,.xp=stored.xp,.coins=stored.coins,.tips=stored.tips};
    } else s->save=stored;
    soul_effects(s);
    original_events_set_host((OriginalEventHost){command,condition,s});
    /* Start the welcome script only once the door has a drawable frame. */
    if (fresh) s->state=FLOW_TITLE;
    else script(s,FLOW_TITLE,"CS_Title_Continue");
}

static void search_music(const StoryFlow *s)
{
    unsigned track=s->challenge && challenge_bgm(&s->save) ? challenge_bgm(&s->save) : s->save.level;
    audio_play_named(levels[track-1].search,AUDIO_MUSIC);
}

static void entered_bar(StoryFlow *s)
{
    if (!s->challenge) {
        script(s,FLOW_OPENING,"CS_EVENT_000_00");
        if (s->state==FLOW_OPENING) original_events_tick(0,false);
        return;
    }
    /* Walk from OP_EnterBar without rolling a search visit or committing
     * the first battle checkpoint until the player sits down. */
    s->state=FLOW_CHALLENGE_ENTRY;
    s->opening=s->control=s->glasses_hidden=true;
    s->table=false;
    search_music(s);
    debug_log("PGSD challenge entrance\n");
}

/* SYS_NEWGAME_000 has 124800 samples at 24 kHz. Keep the door sound on
 * its source frame (1.4 s into the 3 s movie) when matching the voice. */
enum { WELCOME_MS=5200, DOOR_CUE_MS=(1400*WELCOME_MS+1500)/3000 };

void story_enter(StoryFlow *s)
{
    original_events_leave_match();
    if (s->fresh || (s->challenge && !s->save.stage)) {
        s->state=FLOW_DOOR;
        s->action_started=s->now;
        original_presentation_apply(PRESENT_FULLSCREEN,0,(float[8]){[4]=WELCOME_MS},"Event/T_PRERENDER_DOOR_OPEN.mp4");
        if (original_presentation_state()->fullscreen_visible) {
            original_presentation_apply(PRESENT_WORLD,0,(float[8]){0},"");
            audio_stop_bus(AUDIO_MUSIC);
        } else {
            debug_log("PGSD door missing\n");
            entered_bar(s);
        }
    } else {
        if (s->save.stage==STORY_SEARCH) {
            s->flags=EVENT_CAN_RESUME_SEARCH|EVENT_SEARCH_RESUMED;
            s->round->rng=s->save.seed;
        }
        script(s,FLOW_CONTINUE,"CS_Search_Continue");
    }
}

bool story_painting(StoryFlow *s,unsigned index)
{
    static const char *const names[]={"CS_Search_Painting_FamRoom","CS_Search_Painting_Toilet","CS_Search_Painting_Bar"};
    if (s->state!=FLOW_SEARCH || index>=3 || s->challenge ||
        (index && !(s->save.tips&(1u<<(6+index*3))))) return false;
    s->control=false;s->painting=index+1;
    script(s,FLOW_PAINTING,names[index]);
    return s->state==FLOW_PAINTING;
}

void story_interact(StoryFlow *s)
{
    if (s->state==FLOW_CHALLENGE_ENTRY && s->control) {
        audio_play_named("/Game/Bacchus/Audio/SE/SitDown",AUDIO_EFFECT);
        battle(s);
    } else if (s->state==FLOW_OPENING && s->control) {
        if (original_events_signal("Bacchus.Event.Script.Event010.00")) s->control=false;
    } else if (s->state==FLOW_SEARCH) {
        s->control=false;
        if (!s->lower && (s->save.flags&EVENT_FAM_IN_ROOM)) {
            script(s,FLOW_FAM_DOOR,"CS_Search_FamRoomDoor");
            return;
        }
        script(s,FLOW_TALK,s->lower ? "CS_Search_DoorToBar" : "CS_Serach_ConfirmFinishSearch");
    }
}

bool story_discover(StoryFlow *s,unsigned note,bool rabbit)
{
    if (s->state!=FLOW_SEARCH || !s->control || note>NOTE_COUNT) return false;
    StorySave next=s->save;
    if (rabbit) {
        unsigned flag=next.inspected&IN_FAM_ROOM ? ROOM_RABBIT : FOUND_RABBIT;
        if (next.inspected&flag) return false;
        next.inspected|=flag;
        credit_coins(&next,50);
        if (s->challenge) note=0;
    } else if (!note || (next.tips&(1u<<note))) return false;
    if (note) next.tips|=1u<<note;
    if (!(s->challenge ? story_challenge_write(&next,s->directory) : story_save_write(&next,s->directory)))
        return false;
    s->save=next;
    s->save_failed=false;
    s->pending_save=(StorySave){0};
    debug_log("PGSD discovery rabbit=%u note=%u coins=%u\n",rabbit,note,(unsigned)next.coins);
    return true;
}

void story_inspect(StoryFlow *s,unsigned inspected,bool fixed)
{
    if (s->state!=FLOW_SEARCH) return;
    s->save.inspected|=inspected;
    if (fixed && s->save.level<=2 && s->save.level_wins==3) {
        s->control=false;
        script(s,FLOW_KEY,s->save.level==1 ? "CS_Search_GetKey_Silver" : "CS_Search_GetKey_Gold");
    } else checkpoint(s);
}

static void room(StoryFlow *s)
{
    if (s->state==FLOW_SEARCH_IN && s->search_requested && s->control && *original_events_text())
        original_events_search_greeting();
    else original_events_leave_match();
    s->table=s->preview=s->single=s->opening=false;
    s->control=true;
    s->state=FLOW_SEARCH;
    if (s->save.flags&EVENT_FAM_IN_ROOM)
        original_presentation_apply(PRESENT_FAM_VISIBLE,0,(float[8]){0},"");
    soul_visit(s);
    s->flags=0;
    if (s->search_requested) {
        ++s->search_revision;
        s->search_requested=false;
    }
    search_music(s);
    debug_log("PGSD story search level=%u lives=%u lower=%d\n",(unsigned)s->save.level,(unsigned)s->save.lives,s->lower);
}

static void bottle_pose(StoryFlow *s)
{
    /* The filmed challenge internal level 3 uses the leaning, hands-behind-back
     * C_03 loop throughout selection, including changes and returns. */
    OriginalEventContext c=story_context(s);
    const char *pose=s->challenge && story_display_level(s)==3 ?
        "/Game/Bacchus/Gameplay/Character/Fam/Anim/Idle/DA_FamAnim_Idle_C_03" :
        "Bacchus.Anim.Fam.MainGame.Idle";
    if (!original_events_play_animation(pose,&c))
        original_events_play_animation("Bacchus.Anim.Fam.MainGame.Idle.Default",&c);
}

static bool next_rule(StoryFlow *s);

static void bottle(StoryFlow *s,bool from_cut)
{
    s->glasses_hidden=false;
    s->hand=HAND_WAIT;
    s->hand_started=s->focus_started=s->now;
    s->focus_left=false;
    music(s);
    if (!from_cut) bottle_pose(s);
    if (!s->interactive_cards && next_rule(s)) {
        script(s,FLOW_PLAY,"CS_Battle_FamRule_Suggest");
        original_events_then("CS_Battle_Bottle_Wait_Select");
    } else script(s,FLOW_PLAY,"CS_Battle_Bottle_Wait_Select");
}

/* Resolve Fam's effects on the full hand before choosing discards.
 * Never start the rack, bottle script or deal while the hand is over capacity. */
static void next_offer(StoryFlow *s,bool from_cut)
{
    if (s->interactive_cards && s->cards.count>s->cards.capacity) {
        s->glasses_hidden=false;
        s->hand=HAND_NONE;
        s->state=FLOW_DISCARD;
        debug_log("PGSD cards overflow turn=%d need=%u\n",s->round->number,s->cards.count-s->cards.capacity);
        return;
    }
    if (from_cut) ++s->deal_revision;
    bottle(s,from_cut);
}

bool story_can_play(const StoryFlow *s)
{
    if (s->state==FLOW_DISCARD) return s->round->phase==ROUND_GROUP;
    if (s->state==FLOW_TRICKS) return !original_events_main_busy();
    if (s->state!=FLOW_PLAY) return false;
    if (s->hand==HAND_YES || s->hand==HAND_NO) return false;
    if (s->round->phase==ROUND_PICK) return original_events_waiting_glass() &&
                                          s->now-s->shuffle_started>=SHUFFLE_MS;
    return s->round->phase==ROUND_GROUP ||
           (s->round->phase==ROUND_RESULT && !original_events_main_busy());
}

static void play_drink_stage(StoryFlow *s,const char *weak,const char *strong,const char *final)
{
    OriginalEventContext c=story_context(s);
    const Round *r=s->round;
    bool result=strstr(strong,".Result.")!=NULL;
    int fam=r->adjusted ? r->cpu_delta : r->cpu_pick>=0 ? r->cups[r->cpu_pick] : 0;
    int player=r->adjusted ? r->player_delta : r->pick>=0 ? r->cups[r->pick] : 0;
    bool intense=fam>=4 || (result && player>=4);
    /* The captured challenge table 3 uses phase 4 for the strong reaction.
     * Keep this override local to Result, never alter the rules or odds. */
    if (result && intense && s->challenge && story_display_level(s)==3) {
        c.phase=4;c.multiple_of_ten=true;
    }
    const char *tag=s->flags&EVENT_FAM_DEFEAT_SEALED ? final : intense ? strong : weak;
    if (!original_events_play_animation(tag,&c)) {
        debug_log("PGSD story missing animation=%s\n",tag);
        s->state=FLOW_ERROR;
    }
}

#define ANIM(tag) "Bacchus.Anim.Fam.MainGame." #tag

#include "fam.inc"

static void player_clip(const char *id,int maximum,bool remove)
{
    original_presentation_apply(PRESENT_PLAYER,0,(float[8]){maximum,remove},id);
}

static void hide_player(void)
{
    original_presentation_apply(PRESENT_HIDE_PLAYER,0,(float[8]){0},"");
}

unsigned story_reroll_cost(const StoryFlow *s)
{
    unsigned win=s->save.level_wins,base;
    if (s->challenge) {
        if (win>=CHALLENGE_COUNT) return UINT32_MAX;
        base=challenge_rounds[win].reroll_cost;
    } else {
        if (s->save.level<1 || s->save.level>4) return UINT32_MAX;
        base=levels[s->save.level-1].reroll_cost[win<3 ? win : 2];
    }
    if (s->rerolls<=s->effects.free_changes) return 0;
    return base*(s->rerolls-s->effects.free_changes)*fam_multiplier(s);
}

/* Recorded challenge tray, 00:39, 00:42 and 01:44. The pair bonus
 * rounds down before the triple rule multiplies the coin award. */
void story_dealt(StoryFlow *s,unsigned specials)
{
    const int *v=s->round->combo;
    s->base=v[0]+v[1]+v[2];
    s->rare=5*(int)specials;
    s->multiplier10=v[0]==v[2] ? 20 : v[0]==v[1] || v[1]==v[2] ? 15 : 10;
    int subtotal=s->base+s->rare;
    s->bonus=subtotal>0 ? (unsigned)subtotal*s->multiplier10/10*fam_multiplier(s) : 0;
    if (s->effects.coin_multiplier>1) s->bonus*=s->effects.coin_multiplier;
}

void story_confirm_bottles(StoryFlow *s)
{
    if (s->state!=FLOW_PLAY || !story_can_play(s) || s->round->phase!=ROUND_GROUP) return;
    s->hand=HAND_YES;s->hand_started=s->now;
    audio_play_named("/Game/Bacchus/Audio/SE/ClickHand",AUDIO_EFFECT);
}

/* GA_MainGameState_SelectGlassPlayer is entered twice. The first
 * selection owns the left hand but does not run round_lock or roll Fam. */
bool story_pick_double(StoryFlow *s,unsigned cup)
{
    Round *r=s->round;
    TrickHand *h=&s->cards;
    if (!h->twice || r->phase!=ROUND_PICK || cup>=3 || !story_can_play(s) ||
        (h->taken&(1u<<cup))) return false;
    if (!h->taken) {
        h->taken=1u<<cup;
        r->focus=(cup+1)%3;
        audio_play_named("/Game/Bacchus/Audio/SE/SelectGlass",AUDIO_EFFECT);
        s->action_started=s->now;
        s->state=FLOW_FIRST_PICK;
        debug_log("PGSD double left=%u\n",cup);
    } else {
        RoundAction a=round_lock(r,h->taken|(1u<<cup),0);
        if (a!=ROUND_LOCK) return false;
        r->pick=cup;
        debug_log("PGSD double right=%u\n",cup);
        story_action(s,a);
    }
    return true;
}

static void freeze_drinks(StoryFlow *s)
{
    Round *r=s->round;
    trick_totals(s);
    s->board=*r;
    if (((s->save.level==4 && s->save.level_wins==2) || (s->challenge && s->save.level_wins==CHALLENGE_COUNT-1)) &&
        r->cpu_heat+r->cpu_delta>=r->cpu_limit &&
        r->player_heat+r->player_delta<r->player_limit) s->flags|=EVENT_FAM_DEFEAT_SEALED;
}

void story_action(StoryFlow *s,RoundAction a)
{
    Round *r=s->round;
    if (a==ROUND_LOCK) {
        audio_play_named("/Game/Bacchus/Audio/SE/SelectGlass",AUDIO_EFFECT);
        if (!s->cards.double_cpu) freeze_drinks(s);
        original_events_select_glass();
        s->action_started=s->now;
        s->state=FLOW_PICKED;
    } else if (a==ROUND_ACCEPT) {
        s->hand=HAND_NONE;
        s->award=credit_coins(&s->save,s->bonus);
        if (s->award) audio_play_named("/Game/Bacchus/Audio/SE/GainCoins",AUDIO_EFFECT);
        s->coin_started=s->now;s->coin_delta=(int)s->award;
        s->action_started=s->now;
        script(s,FLOW_SHUFFLE,"CS_Battle_Bottle_Confirm");
    } else if (a==ROUND_CANCEL) {
        hide_player();
        bottle_pose(s);
        if (s->save.coins>=s->award) s->save.coins-=s->award;
        s->coin_delta=0;s->award=0;
        s->hand=HAND_WAIT;s->hand_started=s->now;
        original_events_select_glass();
        script(s,FLOW_PLAY,"CS_Battle_Glass_Selected");
        original_events_then("CS_Battle_Bottle_Wait_Select");
    } else if (a==ROUND_REROLL) {
        unsigned cost=story_reroll_cost(s);
        if (s->save.coins>=cost) {
            s->save.coins-=cost;
            if (cost) audio_play_named("/Game/Bacchus/Audio/SE/LoseCoins",AUDIO_EFFECT);
            s->coin_started=s->now;s->coin_delta=-(int)cost;
        }
        ++s->rerolls;
        debug_log("PGSD reroll=%u cost=%u coins=%u\n",s->rerolls,cost,s->save.coins);
        s->reroll_pending=true;
        s->hand=HAND_NO;s->hand_started=s->now;
        audio_play_named("/Game/Bacchus/Audio/SE/ClickHand",AUDIO_EFFECT);
        script(s,FLOW_PLAY,"CS_Battle_Bottle_Cancel");
    } else if (a==ROUND_SETTLE) {
        fam_count(s,bits3(r->cpu_mask));
        s->action_started=s->now;
        hide_player();
        int delta=r->adjusted ? r->player_delta : r->cups[r->pick];
        if (delta>0 && s->save.xp<growth[sizeof(growth)/sizeof(*growth)-1].xp)
            s->save.xp+=delta;
        if (r->phase!=ROUND_OVER) draw_after_drink(s);
        if (r->player_heat<r->player_limit && r->cpu_heat>=r->cpu_limit+10) {
            s->flags|=EVENT_FAM_OVERKILL;
            /* FamRoomRetreatTrick is unset in DA_MainGameRule. The
             * original accepts any finishing card outside challenge. */
            if (!s->challenge && s->save.level>=3)
                s->flags|=EVENT_FAM_RETREAT;
        }
        script(s,FLOW_JUDGE,"CS_Battle_Judge_Start");
        audio_play_named("/Game/Bacchus/Audio/SE/JudgeBottleSlotin",AUDIO_EFFECT);
        int diff=r->cpu_heat-s->board.cpu_heat;
        if (diff) audio_play_named(diff<0 ? "/Game/Bacchus/Audio/SE/Baccuhs_NumberDown_1" :
                                         "/Game/Bacchus/Audio/SE/Baccuhs_NumberUp_1",AUDIO_EFFECT);
        debug_log("PGSD tally from=%d/%d to=%d/%d player_at=%u\n",s->board.cpu_heat,
                  s->board.player_heat,r->cpu_heat,r->player_heat,story_player_tally_start(s));
        play_drink_stage(s,ANIM(Result.Weak),ANIM(Result.Strong),ANIM(FinalResult));
        s->flags&=~EVENT_FAM_DEFEAT_SEALED;
    } else if (a==ROUND_NEXT) {
        s->cards.drawing=false;
        s->rerolls=0;
        if (!s->interactive_cards || !fam_next(s)) next_offer(s,false);
    }
}

/* Trigger on crossings, never on the number of LCD frames spent in a pose.
 * The visible board is authoritative, even on a slow frame or a capped drink. */
static void battle_sounds(StoryFlow *s,unsigned ms,unsigned age)
{
    if (s->state==FLOW_SHUFFLE) {
        if (age>=ms && age/200!=(age-ms)/200 && age<800 && age/200<s->award)
            audio_play_named("/Game/Bacchus/Audio/SE/GainCoins",AUDIO_EFFECT);
        static const unsigned contacts[]={500,500+SHUFFLE_MS*2/3,500+SHUFFLE_MS};
        for (unsigned i=0;i<3;i++) if (age>=contacts[i] && age-ms<contacts[i]) {
            audio_play_named("/Game/Bacchus/Audio/SE/PutGlass",AUDIO_EFFECT);
            break;
        }
    } else if (s->state==FLOW_DRINK && age>=PULSE_START && age-ms<PULSE_START && s->pulse_strength>0) {
        audio_play_named("/Game/Bacchus/Audio/SE/DrinkingReaction",AUDIO_EFFECT);
    } else if (s->state==FLOW_JUDGE && age>=ms) {
        unsigned start=story_player_tally_start(s);
        if (age>=start && age-ms<start)
            audio_play_named("/Game/Bacchus/Audio/SE/JudgeBottleSlotin",AUDIO_EFFECT);
        Round current=story_board(s);
        Round previous=board_at(s,s->now-ms);
        int diff=current.cpu_heat-previous.cpu_heat;
        int step=current.cpu_heat-s->board.cpu_heat;
        if (!diff) {
            diff=current.player_heat-previous.player_heat;
            step=current.player_heat-s->board.player_heat;
        }
        if (diff) {
            unsigned n=step<0 ? -step : step;
            char cue[72];
            snprintf(cue,sizeof cue,"/Game/Bacchus/Audio/SE/Baccuhs_Number%s_%u",
                     diff<0 ? "Down" : "Up",n>9 ? 9 : n);
            audio_play_named(cue,AUDIO_EFFECT);
        }
    }
}

void story_tick(StoryFlow *s,unsigned ms,bool advance)
{
    s->now+=ms;
    if (s->cards.drawing) {
        unsigned t=s->now-s->cards.draw_started;
        if (t>=DRAW_FLIP_MS && t-ms<DRAW_FLIP_MS)
            audio_play_named("/Game/Bacchus/Audio/SE/TrickCardServe",AUDIO_EFFECT);
        if (t>=DRAW_SLIDE_MS && t-ms<DRAW_SLIDE_MS)
            audio_play_named("/Game/Bacchus/Audio/SE/TakeTrickCard",AUDIO_EFFECT);
    }
    if (s->state==FLOW_DOOR && !s->door_started) {
        /* Loading the title and movie can take several frames on SD. Don't
         * spend any of the welcome line on the title or on a blank buffer. */
        if (media_frame(MEDIA_PLAYER)==~0u && !advance && s->now-s->action_started<2000) return;
        s->door_started=true;
        s->action_started=s->now;
        script(s,FLOW_DOOR,"CS_Title_NewGame");
        debug_log("PGSD door start\n");
        ms=0;
    }
    /* StartSearchMode commits the win before the receipt. Hold the VM at
     * its following wait so the authored greeting cannot run behind it. */
    if (s->state==FLOW_GROWTH) {
        if (advance) s->state=FLOW_SEARCH_IN;
        return;
    }
    if (s->credits_duration) {
        if (!advance && s->now-s->credits_at<s->credits_duration+3000) return;
        s->credits_duration=0;
        audio_stop_bus(AUDIO_MUSIC);
        advance=false;
    }
    const OriginalPresentationState *presentation=original_presentation_state();
    if (presentation->puke && presentation->puke_ms<2067 && presentation->puke_ms+ms>=2067)
        audio_play_named("/Game/Bacchus/Audio/SE/PlayerVomit_Toilet",AUDIO_EFFECT);
    if (s->pickup && !original_events_choice_count()) {
        if (s->pickup==1) {
            s->save.flags|=HAD_FRAGMENT;
            soul_effects(s);
        } else s->save.flags|=SILVER|GOLD|HAD_SILVER|HAD_GOLD;
        s->pickup=0;
        audio_play_named("/Game/Bacchus/Audio/SE/RewardKey",AUDIO_EFFECT);
    }
    if (advance) s->item_receipt=0;
    original_events_tick(ms,advance && (s->state==FLOW_TITLE || original_events_needs_advance()));
    if (!s->ending_voiced && s->ending && (presentation->ui_visible&PRESENT_UI_ENDING)) {
        char voice[72];
        snprintf(voice,sizeof voice,"/Game/Bacchus/Audio/Voice/END_%03u_VOICE",10*(s->ending-1));
        audio_play_named(voice,AUDIO_VOICE);
        s->ending_voiced=true;
    }
    if (s->radial_active && s->now-s->radial_started>=400) s->radial_active=false;
    if (s->state==FLOW_ERROR || s->state==FLOW_DONE) return;
    if (*original_events_error()) { s->state=FLOW_ERROR;return; }
    if ((s->state==FLOW_WIN || (s->state==FLOW_SEARCH_IN && s->lower)) &&
        s->interactive_cards && s->search_requested &&
        (original_presentation_state()->ui_visible&PRESENT_UI_LEVEL_UP) &&
        !(s->challenge && (s->flags&EVENT_ADVANCE_WIN) && (s->save.endings&(1u<<10)))) {
        original_presentation_apply(PRESENT_UI,0,(float[8]){PRESENT_UI_LEVEL_UP,0},"");
        s->state=FLOW_GROWTH;
        s->growth_help=false;
        debug_log("PGSD growth level=%u xp=%u\n",story_player_level(s,NULL,NULL,NULL),(unsigned)s->save.xp);
        return;
    }
    if (s->state==FLOW_SEARCH_IN && s->search_requested && s->control && *original_events_text()) {
        debug_log("PGSD growth greeting=%s\n",original_events_text());
        room(s);
        return;
    }
    if (s->state==FLOW_DISCARD) {
        if (s->cards.count<=s->cards.capacity) {
            // Start after input dispatch so X cannot also change the bottles.
            ++s->deal_revision;
            bottle(s,true);
        }
        return;
    }
    if (story_fam_active(s)) { fam_tick(s);return; }
    if (s->state==FLOW_DOOR) {
        unsigned age=s->now-s->action_started;
        if (!advance && original_presentation_apply(PRESENT_WAIT_MOVIE,0,(float[8]){0},"")) {
            if (age>=DOOR_CUE_MS && age-ms<DOOR_CUE_MS)
                audio_play_named("/Game/Bacchus/Audio/SE/OpenBarDoor_Entrance",AUDIO_EFFECT);
            return;
        }
        if (advance) audio_stop_bus(AUDIO_VOICE);
        original_events_leave_match();
        entered_bar(s);
        return;
    }
    /* WB_Choise fires OnPressedLeftFast at once. OnPressedRight waits
     * for frames 0..15 at 24 fps, then another 150 ms. */
    unsigned elapsed=s->now-s->hand_started;
    if (s->hand==HAND_YES && elapsed>=300 && elapsed-ms<300)
        audio_play_named("/Game/Bacchus/Audio/SE/ClickRightHand2",AUDIO_EFFECT);
    if (s->hand==HAND_NO && elapsed>=250 && elapsed-ms<250)
        audio_play_named("/Game/Bacchus/Audio/SE/ClickLeftHand2",AUDIO_EFFECT);
    if (s->hand==HAND_YES && elapsed>=817) {
        story_action(s,round_key(s->round,ROUND_A));
        return;
    } else if (s->hand==HAND_NO) {
        if (elapsed>=500 && s->reroll_pending) {
            audio_play_named("/Game/Bacchus/Audio/SE/BottleChange",AUDIO_EFFECT);
            s->reroll_pending=false;
        }
        if (elapsed>=1376) { s->hand=HAND_WAIT;s->hand_started=s->now-500; }
    }
    unsigned age=s->now-s->action_started;
    if (s->state==FLOW_JUDGE) {
        /* A page read can take longer than a pip. Slow only the visible
         * counter, leaving the script, audio and portrait clocks alone. */
        bool player=age>=story_player_tally_start(s);
        int diff=player ? s->round->player_heat-s->board.player_heat :
                          s->round->cpu_heat-s->board.cpu_heat;
        unsigned n=diff<0 ? -diff : diff;
        unsigned cap=n ? tally_duration(diff)/n : 83;
        if (!cap) cap=1;
        if (cap>83 || (player && age-ms>=story_player_tally_start(s)+tally_duration(diff))) cap=83;
        if (ms>cap) {
            s->action_started+=ms-cap;
            age-=ms-cap;
            ms=cap;
        }
    }
    battle_sounds(s,ms,age);
    /* Only move the glasses. The unused Fam Shuffle clip ends with her
     * palm out and would freeze there for the entire glass selection. */
    if (s->state==FLOW_SHUFFLE && age>=500 && s->shuffle_started!=s->action_started) {
        s->shuffle_started=s->action_started;
    }
    if (s->state==FLOW_DRINK && age>=220 && age-ms<220)
        audio_play_named("/Game/Bacchus/Audio/SE/Drinking",AUDIO_EFFECT);
    if (s->state==FLOW_DRINK && age>=1500 && s->round->cpu_delta>=4)
        hide_player();
    unsigned clip_time=age;
    if (s->state==FLOW_TRICK_MOVIE && s->cards.movie) {
        clip_time=story_trick_time(s);
        media_clock(MEDIA_PLAYER,clip_time);
    }
    if (s->state!=FLOW_FIRST_PICK && original_events_main_busy()) return;
    if (s->retry_search && s->ending) {
        StorySave *p=&s->save;
        p->stage=STORY_SEARCH;
        p->inspected&=~TRIP_PENDING;
        if (s->ending==5) p->lives=3;
        if (s->ending==2) { p->flags&=~EVENT_FAM_IN_ROOM;p->inspected&=~IN_FAM_ROOM; }
        if (s->retry_previous) {
            p->flags&=~(EVENT_LOSE_SEARCH|EVENT_FAM_IN_ROOM);
            p->inspected=p->offers=0;
        }
        checkpoint(s);
        s->state=FLOW_DONE;
        return;
    }
    if (s->state==FLOW_PLAY && s->cards.overuse>=SELF_DESTRUCT_COUNT &&
        (s->save.endings&(1u<<5))) {
        /* Continue replays the saved battle, not the self-destructive deal. */
        StorySave start;
        if (s->challenge ? story_challenge_load(&start,s->directory) : story_save_load(&start,s->directory)) {
            start.endings|=s->save.endings;
            start.run_endings|=s->save.run_endings;
            s->save=start;
            checkpoint(s);
        }
        s->state=FLOW_DONE;
        return;
    }
    if (s->start_requested) { battle(s);return; }
    switch (s->state) {
    case FLOW_START:
        s->flags=0;
        bottle(s,false);
        break;
    case FLOW_SHUFFLE:
        if (age>=500+SHUFFLE_MS) {
            if (s->interactive_cards && any_tricks(s)) script(s,FLOW_TRICKS,"CS_Battle_Trick_Wait_Select");
            else script(s,FLOW_PLAY,"CS_Battle_Glass_Wait_Select");
        }
        break;
    case FLOW_TRICK_END:
        if (!s->cards.played) script(s,FLOW_PLAY,"CS_Battle_Glass_Wait_Select");
        else if (s->cards.played==TRICK_KISS) {
            apply_trick(s);
            trick_continue(s);
        } else trick_movie(s);
        break;
    case FLOW_TRICK_MOVIE: {
        const TrickRule *rule=&trick_rules[s->cards.played];
        if (s->cards.movie && clip_time<rule->duration) break;
        finish_trick_movie(s);
        break;
    }
    case FLOW_COIN_SPIN:
        /* Sample the last presented face before advancing. Slow frames
         * must not change the result between seeing and pressing. */
        if (advance) {
            s->cards.water=story_coin_water(s->cards.spin_frame);
            audio_play_named("/Game/Bacchus/Audio/SE/Cointoss_Decided",AUDIO_EFFECT);
            debug_log("PGSD coin stop frame=%u drink=%u\n",s->cards.spin_frame,s->cards.water ? 30 : 40);
            s->state=FLOW_COIN_RESULT;
            s->action_started=s->now;
        } else s->cards.spin_frame=story_coin_frame(s->cards.rank,age);
        break;
    case FLOW_COIN_RESULT:
        if (age>=2000) trick_react(s);
        break;
    case FLOW_TRICK_REACTION: {
        TrickHand *h=&s->cards;
        unsigned duration=h->played==TRICK_CHECK ? 1459 : h->played==TRICK_BLESS ? 1667 :
                          h->played==TRICK_COIN ? 1534 : h->played==TRICK_BREAK ? 1000 : 0;
        if (s->now-h->effect_started<duration) break;
        if (h->swirling) {
            if (!h->fading) { h->fading=true;h->swirl_end=s->now; }
            if (s->now-h->swirl_end<500) break;
            h->swirling=h->fading=false;
        }
        trick_continue(s);
        break;
    }
    case FLOW_FIRST_PICK:
        if (age<375) break;
        original_presentation_apply(PRESENT_PLAYER,0,(float[8]){1,0,1},"40283d058ebd4b7b");
        s->state=FLOW_PLAY;
        break;
    case FLOW_PICKED:
        if (age<375) break;
        if (s->round->player_mask)
            original_presentation_apply(PRESENT_PLAYER,0,(float[8]){1,0,1},"40283d058ebd4b7b");
        script(s,FLOW_WAIT_CHEER,"CS_Battle_Glass_Selected");
        break;
    case FLOW_WAIT_CHEER:
        if (age<875) break;
        if (s->cards.double_cpu) {
            s->state=FLOW_FAM_FIRST;
            s->action_started=s->now;
            audio_play_named("/Game/Bacchus/Audio/SE/SelectGlass",AUDIO_EFFECT);
            debug_log("PGSD bell first=%d\n",s->round->cpu_pick);
            break;
        }
        goto cheers;
    case FLOW_FAM_FIRST: {
        if (age<500) break;
        Round *r=s->round;
        unsigned second=7u&~(r->player_mask|r->cpu_mask);
        r->cpu_mask|=second;
        freeze_drinks(s);
        s->state=FLOW_FAM_SECOND;
        s->action_started=s->now;
        audio_play_named("/Game/Bacchus/Audio/SE/SelectGlass",AUDIO_EFFECT);
        debug_log("PGSD bell second_mask=%u\n",second);
        break;
    }
    case FLOW_FAM_SECOND:
        if (age<375) break;
    cheers:
        audio_play_named("/Game/Bacchus/Audio/SE/CheersReaction",AUDIO_EFFECT);
        if (s->round->player_mask) player_clip("62e511ff226b3e99",24,false);
        script(s,FLOW_CHEERS,"CS_Battle_Cheers");
        play_drink_stage(s,ANIM(Cheers),ANIM(Cheers),ANIM(FinalCheers));
        s->action_started=s->now;
        break;
    case FLOW_CHEERS:
        if (age<1042 || !original_events_animation_finished()) break;
        s->state=FLOW_TO_DRINK;s->action_started=s->now;
        break;
    case FLOW_TO_DRINK:
        if (age<917) break;
        s->state=FLOW_DRINK;
        s->pulse_strength=drink_strength(s->round);
        s->pulse_started=s->action_started=s->now;
        if (s->round->player_mask) player_clip("8c95f779b5469a14",35,false);
        play_drink_stage(s,ANIM(Drink.Weak),ANIM(Drink.Strong),ANIM(FinalDrink));
        break;
    case FLOW_DRINK:
        if (!original_events_animation_finished()) break;
        if (s->cards.kiss) {
            hide_player();
            s->cards.after_drink=true;
            s->cards.played=TRICK_KISS;
            trick_movie(s);
            break;
        }
        story_action(s,round_tick(s->round,ROUND_REVEAL_MS));
        break;
    case FLOW_JUDGE:
        if (age<story_player_tally_start(s)+tally_duration(s->round->player_heat-s->board.player_heat)+1000 ||
            !original_events_animation_finished()) break;
        if (s->round->phase!=ROUND_OVER) {
            music(s);
            s->state=FLOW_PLAY;
            TrickHand *h=&s->cards;
            if (s->interactive_cards && h->count>h->draw_first) {
                /* The reveal owns the lower LCD. Release the result pose
                 * now, without starting the next bottle selection early. */
                bottle_pose(s);
                h->drawing=true;
                h->draw_started=s->now;
                debug_log("PGSD cards reveal kept=%u gained=%u source=%u\n",
                          h->draw_first,h->count-h->draw_first,h->draw_source[h->count-1]);
            }
        } else if (s->round->player_heat<s->round->player_limit) {
            if (!s->challenge && (s->used_kiss || s->cards.kiss) && !(s->save.flags&HAD_FRAGMENT))
                s->flags|=EVENT_KEY_ITEM_SPIT;
            /* Old checkpoints can be at the win cap without the return event. */
            if (s->save.level==3 && s->save.level_wins>=2 &&
                (s->save.flags&(SILVER|GOLD))!=(SILVER|GOLD)) s->flags|=EVENT_KEY_ITEMS_RETURN;
            if ((s->challenge && s->save.level_wins==CHALLENGE_COUNT-1) ||
                (s->save.level==4 && s->save.level_wins==2)) s->flags|=EVENT_ADVANCE_WIN;
            script(s,FLOW_WIN,s->challenge || s->save.wins ? "CS_Battle_Win" : "CS_EVENT_010_00");
        } else if (s->round->cpu_heat>=s->round->cpu_limit) {
            ++s->save.draws;
            script(s,FLOW_DRAW,"CS_Battle_Draw");
        } else if (s->save.lives) script(s,FLOW_LOSE,"CS_Battle_Lose");
        else { ++s->save.losses;script(s,FLOW_DEATH,"CS_EVENT_020_00"); }
        break;
    case FLOW_WIN:case FLOW_LOSE:
        if (s->challenge && (s->flags&EVENT_ADVANCE_WIN) && (s->save.endings&(1u<<10))) {
            ++s->save.wins;
            advance_challenge(&s->save,1);
            s->save.stage=STORY_OVER;
            checkpoint(s);
            s->state=FLOW_DONE;
            break;
        }
        if (!s->search_requested) { s->state=FLOW_ERROR;break; }
        original_events_leave_match();
        script(s,FLOW_SEARCH_IN,s->lower ? "CS_Search_StartFromLose" : "CS_Search_StartFromWin");
        break;
    case FLOW_CONTINUE:case FLOW_SEARCH_IN:
        if (s->search_requested) room(s);
        else s->state=FLOW_ERROR;
        break;
    case FLOW_KEY:
        s->save.flags|=s->save.level==1 ? SILVER|HAD_SILVER : GOLD|HAD_GOLD;
        checkpoint(s);
        room(s);
        break;
    case FLOW_FAM_DOOR:
        if (!(s->save.flags&EVENT_FAM_IN_ROOM)) s->search_requested=true;
        checkpoint(s);
        room(s);
        break;
    case FLOW_SOUL_GAIN:
        hide_player();
        original_presentation_apply(PRESENT_HIDE_FULLSCREEN,0,(float[8]){0},"");
        s->state=FLOW_SOUL_RESULT;
        break;
    case FLOW_PAINTING:
        s->painting=0;
        room(s);
        break;
    case FLOW_TALK:
        if (s->challenge || (s->save.flags&EVENT_BAR_DRINK_USED)) checkpoint(s);
        room(s);
        break;
    case FLOW_DEATH:
        script(s,FLOW_END,"CS_Battle_GameOver");
        break;
    case FLOW_END:
        s->save.stage=STORY_OVER;
        checkpoint(s);
        s->state=FLOW_DONE;
        break;
    default:break;
    }
}
