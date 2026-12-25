#pragma once
#include "story_save.h"
#include "original_events.h"
#include "round.h"

typedef enum {
    FLOW_NONE, FLOW_TITLE, FLOW_OPENING, FLOW_CONTINUE, FLOW_START,
    FLOW_PLAY, FLOW_CHEERS, FLOW_DRINK, FLOW_JUDGE, FLOW_WIN, FLOW_LOSE, FLOW_DRAW,
    FLOW_SEARCH_IN, FLOW_SEARCH, FLOW_TALK, FLOW_DEATH, FLOW_END, FLOW_DONE,
    FLOW_KEY, FLOW_SHUFFLE, FLOW_PICKED, FLOW_WAIT_CHEER, FLOW_TO_DRINK, FLOW_ERROR,
    FLOW_TRICKS, FLOW_TRICK_END, FLOW_TRICK_MOVIE, FLOW_TRICK_REACTION,
    FLOW_SOUL, FLOW_SOUL_GAIN, FLOW_SOUL_RESULT, FLOW_FAM_DOOR,
    FLOW_DOOR, FLOW_CHALLENGE_ENTRY, FLOW_GROWTH, FLOW_COIN_SPIN, FLOW_COIN_RESULT,
    FLOW_FIRST_PICK, FLOW_FAM_FIRST, FLOW_FAM_SECOND,
    FLOW_RULE, FLOW_RULE_ACCEPT, FLOW_RULE_YES, FLOW_RULE_CUT, FLOW_PAINTING, FLOW_DISCARD
} FlowState;

enum { TRICK_CHECK=1, TRICK_DOUBLE, TRICK_COOL, TRICK_BLESS, TRICK_BELL, TRICK_BREAK,
       TRICK_DOPING, TRICK_COIN, TRICK_KISS, TRICK_RESET, TRICK_LIVER, TRICK_DRUNK=15,
       TRICK_SLOTS=18, DRAW_FLIP_MS=500, DRAW_SLIDE_MS=1000, DRAW_END_MS=2500 };
typedef struct {
    uint8_t id, turns;
} TrickCard;
typedef struct {
    TrickCard cards[TRICK_SLOTS];
    uint8_t draw_source[TRICK_SLOTS]; /* 0 glass, 1..12 DA_Drink bottle */
    unsigned draw_first,draw_started;
    bool drawing;
    unsigned count,capacity,rank_cap[11],played,rank,targets,bonus_checks,liver,kiss;
    uint32_t rng,overuse;
    uint32_t discard_mask; /* Pending hand slots, including those on other pages. */
    unsigned effect_started,effect_mask,spin_frame;
    unsigned swirl_start,swirl_end;
    bool swirling,fading,water;
    TrickCard pending_card;
    unsigned pending_slot;
    bool was_committed;
    unsigned taken; /* First glass held on the left while choosing the right. */
    bool twice,forced,double_cpu,half,movie,after_drink;
} TrickHand;

enum { SOUL_COUNT=54, SOUL_OFFERS=4, SOUL_SILVER=52, SOUL_GOLD=53 };
typedef struct {
    unsigned drinks,boost,unlocked,free_changes,coin_multiplier,initial;
    int limit,offset;
} SoulEffects;

typedef struct {
    unsigned progress,partner,allowed,price,started;
    const char *clip,*sound;
    bool offered,change,help,idle;
} FamRules;
typedef struct { const char *title,*text; } FamDescription;

typedef struct {
    unsigned payout,bonus,paid_at,tilt_at,sparks_at,stop_at;
    bool paid,tilted,sparks,stopping,side;
} Victory;

typedef struct {
    unsigned ending,pickup,pickup_at,item_receipt,receipt_at,painting,credits_at,credits_duration,shatter_at;
    bool ending_voiced;
    bool fate,used_kiss,level_approved,retry_search,retry_previous;
    Victory victory;
    FamRules fam;
    StorySave save;
    StorySave pending_save;
    TrickHand cards;
    SoulEffects effects;
    unsigned soul_index,soul_spot,soul_slot,soul_cursor;
    int before_soul[4];
    bool interactive_cards,growth_help;
    Round board;
    FlowState state;
    Round *round;
    const char *directory;
    unsigned now,flags,deal_revision,search_revision,rule,next_rule;
    unsigned hand,hand_started,shuffle_started,action_started,rerolls,focus_started;
    bool reroll_pending,focus_left,board_face;
    unsigned coin_started,award;
    unsigned radial_started,pulse_started;
    float pulse_strength;
    bool radial_active;
    int coin_delta;
    unsigned bonus,multiplier10;
    int base,rare;
    bool fresh, challenge, table, opening, lower, control, single, glasses_hidden;
    bool start_requested,search_requested,save_failed,preview,door_started;
    int cue;
} StoryFlow;

enum { DISPLAY_SILVER=1, DISPLAY_GOLD=2, DISPLAY_FRAGMENT=4 };
typedef enum { KEY_VIEW_NONE, KEY_VIEW_BAR, KEY_VIEW_CLOSE } KeyView;
KeyView story_key_view(const StoryFlow *s);
unsigned story_visible_items(const StoryFlow *s);
static inline bool story_fam_active(const StoryFlow *s)
{
    return s->state>=FLOW_RULE && s->state<=FLOW_RULE_CUT;
}
static inline bool story_has_rule(const StoryFlow *s,unsigned id)
{
    return s->rule==id || s->fam.partner==id;
}
const FamDescription *story_fam_description(unsigned id);
bool story_fam_choose(StoryFlow *s,bool change);
void story_title(StoryFlow *s,Round *round,const char *directory,bool fresh,bool challenge);
unsigned story_display_level(const StoryFlow *s);
unsigned story_player_level(const StoryFlow *s,unsigned *xp,unsigned *next,int *limit);
void story_enter(StoryFlow *s);
void story_new_hard_challenge(StoryFlow *s);
Round story_board(const StoryFlow *s);
unsigned story_player_tally_start(const StoryFlow *s);
void story_tick(StoryFlow *s,unsigned ms,bool advance);
bool story_painting(StoryFlow *s,unsigned index);
void story_interact(StoryFlow *s);
bool story_discover(StoryFlow *s,unsigned note,bool rabbit);
void story_action(StoryFlow *s,RoundAction action);
void story_confirm_bottles(StoryFlow *s);
unsigned story_reroll_cost(const StoryFlow *s);
void story_dealt(StoryFlow *s,unsigned specials);
void story_inspect(StoryFlow *s,unsigned inspected,bool fixed);
void story_retry_save(StoryFlow *s);
OriginalEventContext story_context(const StoryFlow *s);
bool story_can_play(const StoryFlow *s);
unsigned story_soul_count(const StoryFlow *s);
unsigned story_soul_price(unsigned id);
bool story_soul_owned(const StoryFlow *s,unsigned id);
bool story_soul_offer(StoryFlow *s,unsigned slot,unsigned spot);
bool story_soul_buy(StoryFlow *s);
void story_player_stats(const StoryFlow *s,int stats[4]);
void story_skip_soul(StoryFlow *s);
void story_soul_close(StoryFlow *s);
bool story_card_unlocked(const StoryFlow *s,unsigned id);
int story_trick_requirement(const StoryFlow *s,unsigned id,unsigned rank);
unsigned story_trick_rank(const StoryFlow *s,unsigned id);
unsigned story_trick_time(const StoryFlow *s);
unsigned story_trick_targets(unsigned id);
unsigned story_coin_frame(unsigned rank,unsigned elapsed);
bool story_coin_water(unsigned frame);
unsigned story_trick_hide_numbers(const StoryFlow *s);
bool story_trick_available(const StoryFlow *s,unsigned id);
bool story_play_trick(StoryFlow *s,unsigned slot,unsigned targets);
bool story_toggle_discard(StoryFlow *s,unsigned slot);
bool story_confirm_discard(StoryFlow *s);
bool story_movie_action(StoryFlow *s,bool cancel);
bool story_pick_double(StoryFlow *s,unsigned cup);
void story_pass_tricks(StoryFlow *s);
void story_open_tricks(StoryFlow *s);
