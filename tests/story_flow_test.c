#include "story_flow.h"
#include "story_test_labels.h"
#include "audio.h"
#include "media.h"
#include "original_ui.h"
#include "original_drinks.h"
#include "drink_board.h"
#include "original_player.h"
#include "original_presentation.h"
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

void debug_log(const char *fmt,...) {
    va_list args;va_start(args,fmt);vfprintf(stderr,fmt,args);va_end(args);
}
static unsigned voice_calls;
bool audio_play_resource(unsigned id,AudioBus bus)
{
    (void)id;
    if (bus==AUDIO_VOICE) ++voice_calls;
    return true;
}
bool audio_play_named(const char *name,AudioBus bus) { (void)name;(void)bus;return true; }
void audio_stop_bus(AudioBus bus) { (void)bus; }
void audio_pause_bus(AudioBus bus,bool paused) { (void)bus;(void)paused; }
void audio_set_bus_volume(AudioBus bus,float volume) { (void)bus;(void)volume; }
bool audio_play_movie(const char *source) { (void)source;return false; }
static bool missing_door,waiting_frame;
static unsigned door_clock,unused_poses,key_motion,key_idle;
unsigned media_frame(unsigned slot) { (void)slot;return waiting_frame ? ~0u : 0; }
bool media_play(unsigned slot,const char *source,bool loop)
{
    if (slot==MEDIA_FAM && loop && strstr(source,"T_FAM_STANDBY_A_TYPEA_04.mp4")) ++key_idle;
    if (slot==MEDIA_FAM && (strstr(source,"T_FAM_SHUFFLE_") || strstr(source,"T_FAM_SUGGEST_"))) ++unused_poses;
    return *source && !(missing_door && strstr(source,"T_PRERENDER_DOOR_OPEN"));
}
void media_clock(unsigned slot,unsigned elapsed) { if (slot==MEDIA_PLAYER) door_clock=elapsed; }
void media_stop_title(void) {}
void media_draw(unsigned slot,float x,float y,float width,float height)
{ (void)slot;(void)x;(void)y;(void)width;(void)height; }
bool original_sprites_play_fam(const char *a,const char *b,bool loop,unsigned now)
{
    (void)now;
    if (a && !strcmp(a,"9c42a7327ae09843")) {
        assert(b && !strcmp(b,"47c742e6247f02cf") && !loop);
        ++key_motion;
    }
    return true;
}
void original_sprites_stop_fam(void) {}
bool original_ui_key(const char *id,float x,float y,float h,float a)
{ (void)id;(void)x;(void)y;(void)h;(void)a;return true; }
bool original_ui_draw(const char *id,float x,float y,float w,float h,bool contain)
{ (void)id;(void)x;(void)y;(void)w;(void)h;(void)contain;return true; }
bool original_ui_page(const char *id,float x,float y,float w,float h)
{ (void)id;(void)x;(void)y;(void)w;(void)h;return true; }
bool original_ui_text(const char *t,float x,float y,float w,float px,uint32_t c)
{ (void)t;(void)x;(void)y;(void)w;(void)px;(void)c;return true; }
float original_ui_text_width(const char *text,float px) { return strlen(text)*px; }

static StoryFlow s;
static Round r;
static void step(void)
{
    story_tick(&s,250,true);
    if (*original_events_error()) fprintf(stderr,"BLOCK %s\n",original_events_error());
    assert(!*original_events_error() && s.state!=FLOW_ERROR);
}

static void check_key_dialogue(unsigned item)
{
    const KeyView expected[]={KEY_VIEW_NONE,KEY_VIEW_BAR,KEY_VIEW_CLOSE,KEY_VIEW_BAR};
    unsigned shot=0,receipts=0;
    assert(s.state==FLOW_KEY);
    for (int i=0;i<800 && s.state==FLOW_KEY;++i) {
        KeyView view=story_key_view(&s);
        if (view!=expected[shot]) {
            ++shot;
            assert(receipts==1 && shot<4 && view==expected[shot]);
            assert(original_presentation_state()->fade[3]>.99f);
        }
        if (s.item_receipt) {
            assert(!shot && s.item_receipt==item && original_events_needs_advance());
            receipts++;
        }
        if (!shot) assert(!(story_visible_items(&s)&item));
        if (original_events_choice_count()) {
            assert(view==KEY_VIEW_CLOSE);
            assert(original_events_choose(0));
        }
        step();
    }
    assert(s.state==FLOW_SEARCH && receipts==1 && shot==3 && (story_visible_items(&s)&item));
    assert(story_key_view(&s)==KEY_VIEW_NONE && !original_events_animation_active());
}

static void until(FlowState wanted)
{
    for (int i=0;i<1200 && s.state!=wanted;i++) step();
    if (s.state!=wanted) fprintf(stderr,"stuck in %u expected %u: %s\n",s.state,wanted,original_events_script());
    assert(s.state==wanted);
}

static void begin(bool fresh,bool challenge)
{
    original_events_leave_match();
    r=(Round){.rng=7331};
    story_title(&s,&r,".",fresh,challenge);
    if (fresh) assert(s.state==FLOW_TITLE && !original_events_main_busy());
    else assert(strstr(original_events_script(),"CS_Title_Continue"));
    for (int i=0;i<60 && original_events_main_busy();i++) step();
    assert(!original_events_main_busy());
    story_enter(&s);
    if (!fresh) assert(s.state==FLOW_CONTINUE && !original_presentation_state()->fullscreen_visible);
}

static void start(bool fresh) { begin(fresh,false); }

static void talk(unsigned choice)
{
    story_interact(&s);
    for (int i=0;i<1200 && !original_events_choice_count();i++) step();
    assert(original_events_choice_count()>=2);
    assert(original_events_choose(choice));
}

static void settle(int player,int fam)
{
    assert(s.state==FLOW_PLAY);
    r.phase=ROUND_REVEAL;r.pick=0;r.cpu_pick=1;
    r.cups[0]=player;r.cups[1]=fam;
    RoundAction a=round_tick(&r,ROUND_REVEAL_MS);
    assert(a==ROUND_SETTLE);
    story_action(&s,a);
}

static void wait_play(void)
{
    for (int i=0;i<300 && !story_can_play(&s);i++) step();
    assert(story_can_play(&s));
}

static void double_pick(void)
{
    assert(!story_pick_double(&s,0));
    wait_play();
    assert(s.cards.twice && !s.cards.taken && story_pick_double(&s,1));
    assert(s.state==FLOW_FIRST_PICK && s.cards.taken==2 && r.phase==ROUND_PICK && !r.cpu_mask);
    assert(!story_pick_double(&s,0));
    wait_play();
    assert(!story_pick_double(&s,1) && story_pick_double(&s,0));
    assert(r.player_mask==3 && r.pick==0 && r.cpu_mask==4);
}

/* QQ20261216-221318-HD, 00:37..45 and 01:44. Replay the arithmetic,
 * independent of which spirits a particular save has unlocked. */
static void recorded_offers(void)
{
    Round hand={.combo={5,5,5}};
    StoryFlow f={.round=&hand,.challenge=true,.save={.level=5,.level_wins=17,.coins=849}};
    story_dealt(&f,2);
    assert(f.bonus==50 && !story_reroll_cost(&f));
    f.rerolls=1;
    assert(story_reroll_cost(&f)==60);
    hand.combo[0]=1;
    story_dealt(&f,2);
    assert(f.bonus==31);
    ++f.rerolls;
    assert(story_reroll_cost(&f)==120);
    hand.combo[1]=1;
    story_dealt(&f,3);
    assert(f.base==7 && f.rare==15 && f.multiplier10==15 && f.bonus==33);
    f.rule=2;
    hand=(Round){.combo={3,15,15}};
    story_dealt(&f,2);
    assert(f.base==33 && f.bonus==192 && story_reroll_cost(&f)==360);
    for (unsigned level=1;level<=4;level++) {
        f=(StoryFlow){.save.level=level};
        assert(!story_reroll_cost(&f));
        f.rerolls=1;
        assert(story_reroll_cost(&f)==10*level);
        f.rerolls=2;
        assert(story_reroll_cost(&f)==20*level);
        f.effects.free_changes=2;
        assert(!story_reroll_cost(&f));
        f.rerolls=3;
        f.rule=2;
        assert(story_reroll_cost(&f)==30*level);
    }
}

/* Known winning deal. No hand-edited cup values, heat or script skips. */
static void last_challenge(void)
{
    StorySave point={.level=5,.table_level=3,.lives=3,.level_wins=98,.wins=98,
        .stage=STORY_BATTLE,.flags=EVENT_CHALLENGE,.seed=72,.xp=1500};
    assert(story_challenge_write(&point,"."));
    begin(false,true);
    until(FLOW_START);
    assert(r.cpu_limit==258 && r.player_limit==34);
    for (int i=1;i<=39;i++) {
        assert(r.number==i && original_drinks_rule_deal(&r,s.rule));
        wait_play();
        assert(r.phase==ROUND_GROUP);
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        assert(round_key(&r,ROUND_Y)==ROUND_PEEK);
        if (round_visible(&r,r.focus)>r.combo[0])
            assert(round_key(&r,ROUND_RIGHT)==ROUND_MOVE);
        story_action(&s,round_key(&r,ROUND_A));
        until(FLOW_DRINK);
        until(FLOW_JUDGE);
        if (r.phase==ROUND_OVER) break;
        wait_play();
        story_action(&s,round_key(&r,ROUND_A));
    }
    assert(r.number==39 && r.player_heat==19 && r.cpu_heat==259);
    until(FLOW_DONE);
    assert(s.save.level_wins==99 && s.save.stage==STORY_OVER);
    original_drinks_close();
    puts("PASS: seeded round 99 via 39 actual deals, peeks, cheers, Fam skills, ending and final checkpoint");
}

static void test_victory(void)
{
    for (unsigned i=0;i<5;i++) {
        unsigned wins=i==2 ? 19 : 17;
        StorySave point={.level=5,.table_level=1,.wins=wins,.level_wins=wins,
            .lives=3,.stage=STORY_BATTLE,.flags=EVENT_CHALLENGE,.seed=1235,
            .coins=i==3 ? 995 : 100};
        assert(story_challenge_write(&point,"."));
        begin(false,true);
        wait_play();
        if (i==2) s.rule=2;
        unsigned before=s.save.coins;
        settle(i==4 ? r.player_limit : 1,r.cpu_limit+(i==0 ? 9 : i==2 ? 13 : 10));
        bool over=i>0 && i!=4;
        assert(!!(s.flags&EVENT_FAM_OVERKILL)==over && !(s.flags&EVENT_FAM_RETREAT));
        if (i==4) {
            until(FLOW_DRAW);
            assert(!s.victory.paid && s.save.coins==before);
            continue;
        }
        until(FLOW_WIN);
        for (int j=0;j<180 && !s.victory.paid;j++) step();
        unsigned extra=over ? 5*(r.cpu_heat-r.cpu_limit) : 0;
        unsigned factor=i==2 ? 3 : 1;
        unsigned reward=(2*(r.cpu_heat+r.player_heat)+extra)*factor;
        if (reward>999-before) reward=999-before;
        assert(s.victory.paid && s.victory.bonus==extra*factor);
        assert(s.victory.payout==reward && s.save.coins==before+reward);
        assert(s.victory.tilted==over);
        assert(!!(original_presentation_state()->ui_visible&PRESENT_UI_OVERKILL)==over);
        until(FLOW_SEARCH);
        assert(s.save.coins==before+reward);
    }
    puts("PASS: victory, overkill threshold, multiplier, wallet cap and draw");
}

static void test_fam_offer(void)
{
    for (unsigned scenario=0;scenario<4;scenario++) {
        bool special=scenario&1,overflow=scenario&2;
        StorySave point={.level=5,.table_level=1,.level_wins=special ? 19 : 17,
            .wins=special ? 19 : 17,.lives=3,.stage=STORY_BATTLE,
            .flags=EVENT_CHALLENGE,.seed=1235,.coins=800};
        assert(story_challenge_write(&point,"."));
        begin(false,true);
        wait_play();
        s.interactive_cards=true;
        r.phase=ROUND_RESULT;r.number=3;
        if (overflow) {
            s.cards.count=s.cards.capacity+2;
            for (unsigned i=0;i<s.cards.count;i++)
                s.cards.cards[i]=(TrickCard){TRICK_CHECK,0};
        }
        s.fam.progress=3;
        unsigned revision=s.deal_revision;
        story_action(&s,round_key(&r,ROUND_A));
        assert(s.state==FLOW_RULE && s.rule && !story_can_play(&s) && !s.hand);
        story_tick(&s,20,false);
        unsigned previous=s.rule,price=s.fam.price;
        s.save.coins=price-1;
        assert(!story_fam_choose(&s,true) && s.rule==previous && s.save.coins==price-1);
        s.save.coins=800;
        assert(story_fam_choose(&s,true) && s.rule!=previous && s.save.coins==800-price);
        assert(s.state==FLOW_RULE && s.deal_revision==revision);
        s.fam.help=true;
        assert(!story_fam_choose(&s,false));
        s.fam.help=false;
        assert(story_fam_choose(&s,false) && !story_fam_choose(&s,true));
        story_tick(&s,499,false);
        assert(s.state==FLOW_RULE_ACCEPT);
        story_tick(&s,1,false);
        assert(s.state==FLOW_RULE_YES);
        story_tick(&s,special ? 791 : 332,false);
        assert(s.state==FLOW_RULE_YES);
        for (unsigned i=0;i<15 && s.state==FLOW_RULE_YES;i++) story_tick(&s,16,false);
        assert(s.state==FLOW_RULE_CUT && !s.fam.idle && !story_fam_choose(&s,false));
        story_tick(&s,1124,false);
        assert(!s.fam.idle);
        story_tick(&s,1,false);
        assert(s.fam.idle && s.state==FLOW_RULE_CUT && s.deal_revision==revision);
        story_tick(&s,292,false);
        if (overflow) {
            assert(s.state==FLOW_DISCARD && story_can_play(&s) && !s.hand && !s.glasses_hidden);
            assert(story_toggle_discard(&s,0) && !story_confirm_discard(&s));
            story_tick(&s,3000,false);
            assert(s.state==FLOW_DISCARD && s.deal_revision==revision && !s.hand);
            assert(story_toggle_discard(&s,2) && story_confirm_discard(&s));
            story_tick(&s,16,false);
        }
        assert(s.state==FLOW_PLAY && story_can_play(&s) && s.hand==HAND_WAIT && s.deal_revision==revision+1);
        assert(s.fam.progress==0 && s.save.coins==800-price);
        story_tick(&s,500,false);
        assert(s.deal_revision==revision+1);
    }
    puts("PASS: Fam proposal, payment, one-shot acceptance, special loop, closing and one deal");
}

static void test_selection_voice(void)
{
    StorySave point={.level=5,.table_level=1,.level_wins=4,.wins=4,.lives=3,
        .stage=STORY_BATTLE,.flags=EVENT_CHALLENGE,.seed=1224,.coins=100};
    assert(story_challenge_write(&point,"."));
    begin(false,true);
    wait_play();
    unsigned voices=voice_calls;
    story_tick(&s,16,false);
    assert(voice_calls>voices && *original_events_text() && story_can_play(&s));
    story_confirm_bottles(&s);
    story_tick(&s,817,false);
    assert(s.state==FLOW_SHUFFLE && !story_can_play(&s));
    story_tick(&s,500,false);
    story_tick(&s,SHUFFLE_MS-1,false);
    assert(!story_can_play(&s));
    story_tick(&s,1,false);
    voices=voice_calls;
    story_tick(&s,16,false);
    assert(voice_calls>voices && *original_events_text());
    assert(original_events_waiting_glass() && story_can_play(&s));
    story_tick(&s,16,false);
    assert(*original_events_text() && story_can_play(&s));
    story_action(&s,round_key(&r,ROUND_B));
    assert(r.phase==ROUND_GROUP);
    r.number=3;
    r.phase=ROUND_RESULT;
    story_action(&s,round_key(&r,ROUND_A));
    voices=voice_calls;
    story_tick(&s,16,false);
    assert(r.number==4 && s.rule && voice_calls>voices && *original_events_text());
    assert(s.hand==HAND_WAIT && story_can_play(&s));
    story_action(&s,round_key(&r,ROUND_X));
    assert(s.hand==HAND_NO && !story_can_play(&s));
    story_tick(&s,1376,false);
    assert(story_can_play(&s) && s.rerolls==1);
    s.interactive_cards=true;
    r.player_heat=1;
    s.cards.count=1;
    s.cards.cards[0]=(TrickCard){TRICK_CHECK,0};
    story_action(&s,round_key(&r,ROUND_A));
    story_tick(&s,500,false);
    story_tick(&s,SHUFFLE_MS,false);
    assert(s.state==FLOW_TRICKS);
    story_tick(&s,16,false);
    story_tick(&s,499,false);
    assert(!story_can_play(&s));
    voices=voice_calls;
    story_tick(&s,1,false);
    assert(voice_calls>voices && *original_events_text() && story_can_play(&s));
    story_pass_tricks(&s);
    wait_play();
    story_tick(&s,10000,false);
    assert(!*original_events_text() && original_events_waiting_glass() && story_can_play(&s));
    puts("PASS: live bottle, cup, card and rule voice prompts, animation guards and caption expiry");
}

static void test_tricks(void)
{
    StorySave story={.stage=STORY_BATTLE,.level=1,.lives=3,.table_level=1,.seed=1235};
    assert(story_save_write(&story,"."));
    start(false);
    s.interactive_cards=true;
    wait_play();
    assert(!s.cards.count && s.cards.capacity==2);
    assert(original_drinks_set_group_ids((unsigned[]){10,10,10},&r));
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(s.state==FLOW_PLAY && !story_trick_available(&s,TRICK_CHECK));
    story_action(&s,round_key(&r,ROUND_A));
    until(FLOW_JUDGE);
    assert(s.cards.count==1 && s.cards.cards[0].id==TRICK_CHECK);
    wait_play();
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(original_drinks_set_group_ids((unsigned[]){10,10,10},&r));
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(s.state==FLOW_TRICKS && !story_trick_available(&s,TRICK_DOUBLE));
    story_pass_tricks(&s);
    wait_play();
    assert(s.state==FLOW_PLAY && s.cards.count==1);
    story_open_tricks(&s);
    wait_play();
    assert(story_play_trick(&s,0,4));
    wait_play();
    assert(round_visible(&r,2)==1 && round_visible(&r,0)==ROUND_HIDDEN);
    assert(round_key(&r,ROUND_B)==ROUND_NONE && s.cards.count==0);
    start(false);
    s.interactive_cards=true;
    wait_play();
    assert(!s.cards.count && !s.save.xp && r.player_heat==0);
    assert(original_drinks_set_group_ids((unsigned[]){10,10,10},&r));
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(s.cards.drawing && r.phase==ROUND_RESULT);
    s.cards.count=3;
    unsigned revision=s.deal_revision;
    story_action(&s,round_key(&r,ROUND_A));
    assert(s.state==FLOW_DISCARD && !s.cards.drawing);
    unsigned rng=r.rng;
    story_confirm_bottles(&s);
    story_tick(&s,3000,false);
    assert(!s.hand && r.phase==ROUND_GROUP && rng==r.rng && s.deal_revision==revision);
    s.cards.cards[0]=(TrickCard){TRICK_CHECK,0};
    s.cards.cards[1]=(TrickCard){TRICK_DOUBLE,0};
    s.cards.cards[2]=(TrickCard){TRICK_COOL,0};
    assert(!story_toggle_discard(&s,3) && story_toggle_discard(&s,1));
    assert(s.cards.count==3 && !story_toggle_discard(&s,0));
    assert(story_confirm_discard(&s) && !story_confirm_discard(&s));
    assert(s.cards.count==2 && s.cards.cards[1].id==TRICK_COOL);
    puts("PASS: empty opening, drink draw, pass, reopen, real Check, checkpoint and overflow");

    s.cards.count=TRICK_SLOTS;
    s.cards.cards[7]=(TrickCard){TRICK_LIVER,1};
    s.cards.cards[8]=(TrickCard){TRICK_LIVER,2};
    s.cards.cards[16]=(TrickCard){TRICK_CHECK,0};
    TrickHand before=s.cards;
    assert(!story_confirm_discard(&s));
    assert(story_toggle_discard(&s,7) && story_toggle_discard(&s,7));
    assert(!s.cards.discard_mask && story_toggle_discard(&s,8));
    assert(!story_confirm_discard(&s) && !memcmp(before.cards,s.cards.cards,sizeof before.cards));
    for (unsigned i=0;i<TRICK_SLOTS;i++)
        if (i!=7 && i!=8 && i!=16) assert(story_toggle_discard(&s,i));
    assert(!story_toggle_discard(&s,7));
    s.cards.drawing=true;
    assert(!story_confirm_discard(&s));
    s.cards.drawing=false;
    r.phase=ROUND_PICK;
    assert(!story_confirm_discard(&s));
    r.phase=ROUND_GROUP;
    s.cards.discard_mask^=(1u<<17)|(1u<<18);
    assert(!story_confirm_discard(&s) && !memcmp(before.cards,s.cards.cards,sizeof before.cards));
    s.cards.discard_mask^=(1u<<17)|(1u<<18);
    assert(story_confirm_discard(&s) && !s.cards.discard_mask && s.cards.count==2);
    assert(s.cards.cards[0].id==TRICK_LIVER && s.cards.cards[0].turns==1);
    assert(s.cards.cards[1].id==TRICK_CHECK && !s.cards.cards[2].id);
    story_tick(&s,16,false);
    assert(s.state==FLOW_PLAY && s.hand==HAND_WAIT && s.deal_revision==revision+1);
    story_tick(&s,16,false);
    assert(s.deal_revision==revision+1);
    puts("PASS: atomic discard, duplicate lifetimes, multi-page masks and deferred bottle selection");

    assert(story_coin_water(0) && story_coin_water(5) && !story_coin_water(6));
    assert(!story_coin_water(14) && story_coin_water(15) && story_coin_water(17));
    for (unsigned i=0;i<4;i++) {
        unsigned period=(unsigned[]){300,450,750,1500}[i];
        assert(story_coin_frame(i,period/2)==9 && story_coin_frame(i,period)==0);
    }
    for (unsigned id=1;id<=10;++id) {
        StorySave run={.stage=STORY_BATTLE,.flags=EVENT_CHALLENGE,.level=5,.lives=3,
                       .table_level=3,.level_wins=98,.xp=1500,.seed=1234};
        assert(story_challenge_write(&run,"."));
        begin(false,true);
        s.interactive_cards=true;
        wait_play();
        assert(s.cards.count==2 && s.cards.capacity==7);
        assert(original_drinks_set_group_ids((unsigned[]){10,20,10},&r));
        s.cards.count=1;
        s.cards.cards[0]=(TrickCard){id,0};
        r.player_heat=id==TRICK_KISS ? 30 : 10;
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        assert(s.state==FLOW_TRICKS);
        unsigned mask=story_trick_targets(id);
        assert(!story_play_trick(&s,0,mask^1) && !story_play_trick(&s,1,mask));
        assert(s.cards.count==1 && story_play_trick(&s,0,mask));
        assert(!story_play_trick(&s,0,mask) && !s.cards.count);
        if (id!=TRICK_KISS) {
            until(FLOW_TRICK_MOVIE);
            unsigned seed=s.cards.rng;
            assert(story_movie_action(&s,true));
            assert(!story_movie_action(&s,true) && !story_movie_action(&s,false));
            assert(!s.cards.forced && !s.cards.overuse && !r.committed && !r.known);
            assert(s.cards.count==1 && s.cards.cards[0].id==id && s.cards.rng==seed);
            wait_play();
            assert(s.state==FLOW_TRICKS && story_play_trick(&s,0,mask));
            until(FLOW_TRICK_MOVIE);
            assert(story_movie_action(&s,false) && !story_movie_action(&s,false));
            assert(!s.cards.count && r.committed);
        }
        if (id==TRICK_COIN) {
            until(FLOW_COIN_SPIN);
            uint32_t rng=s.cards.rng;
            int orig=r.cups[0];
            for (unsigned n=0;n<9;n++) story_tick(&s,300,false);
            assert(s.state==FLOW_COIN_SPIN && !r.known && s.cards.rng==rng);
            story_tick(&s,150,false);
            assert(s.cards.spin_frame==9);
            story_tick(&s,150,true); /* use displayed face, not the next one */
            assert(s.state==FLOW_COIN_RESULT && !s.cards.water);
            story_tick(&s,1999,true);
            assert(s.state==FLOW_COIN_RESULT && r.cups[0]==orig && !r.known);
            story_tick(&s,1,false);
            assert(r.cups[0]==9 && r.drink_ids[0]==40 && r.known==1 && s.cards.rng==rng);
        }
        if (id==TRICK_CHECK || id==TRICK_BLESS || id==TRICK_COIN) {
            until(FLOW_TRICK_REACTION);
            assert(story_trick_hide_numbers(&s)==1 && r.known==1);
            story_tick(&s,624,false);
            assert(story_trick_hide_numbers(&s)==1);
            story_tick(&s,1,false);
            assert(!story_trick_hide_numbers(&s));
        }
        if (id==TRICK_BELL) {
            until(FLOW_TRICK_REACTION);
            step();
            assert(s.cards.swirling);
        }
        if (id!=TRICK_DOUBLE && id!=TRICK_BREAK) {
            wait_play();
            assert(r.phase==ROUND_PICK && round_key(&r,ROUND_B)==ROUND_NONE);
            if (id==TRICK_CHECK) assert(round_visible(&r,0)==1 && round_visible(&r,1)==ROUND_HIDDEN);
            if (id==TRICK_COOL) assert(r.player_heat==2 && r.player_limit==31);
            if (id==TRICK_BLESS) assert(r.cups[0]==2);
            if (id==TRICK_COIN) assert(round_visible(&r,0)==9);
            story_action(&s,round_lock(&r,1,0));
        } else if (id==TRICK_DOUBLE) double_pick();
        else until(FLOW_PICKED);
        assert(!(r.player_mask&r.cpu_mask));
        if (id==TRICK_KISS) {
            until(FLOW_TRICK_MOVIE);
            assert(s.cards.after_drink && !story_movie_action(&s,true));
            assert(story_movie_action(&s,false));
        }
        until(FLOW_JUDGE);
        if (id==TRICK_DOUBLE) {
            assert(r.player_heat==16 && r.cpu_heat==1 && s.cards.count==2);
            assert(story_board(&s).cpu_heat==1 && story_board(&s).player_heat==10);
            for (int j=0;j<10;j++) story_tick(&s,69,false);
            story_tick(&s,9,false);
            assert(story_board(&s).player_heat==10);
            story_tick(&s,1,false);
            assert(story_board(&s).player_heat==11);
            for (int j=0;j<16;j++) {
                int previous=story_board(&s).player_heat;
                story_tick(&s,500,false); /* A slow read must not skip a point. */
                int current=story_board(&s).player_heat;
                assert(current>=previous && current<=previous+1);
            }
            assert(s.state==FLOW_JUDGE && story_board(&s).player_heat==16);
        }
        if (id==TRICK_BREAK) assert(r.player_heat==10 && !s.cards.count);
        if (id==TRICK_DOPING) assert(s.cards.count==2 && s.cards.cards[1].id==TRICK_LIVER);
        if (id==TRICK_KISS) assert(r.player_heat==30 && r.cpu_heat>=2 && !s.cards.count);
    }
    puts("PASS: ten trick scripts, live masks, no replay, drink effects and next draw");
    for (unsigned i=0;i<7;++i) {
        static const unsigned special[]={8,5,9,6,4,10,7};
        begin(false,true);
        s.interactive_cards=true;
        wait_play();
        s.cards.count=0;
        assert(original_drinks_set_group_ids((unsigned[]){50+i*10,10,20},&r));
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        story_action(&s,round_key(&r,ROUND_A));
        until(FLOW_JUDGE);
        assert(s.cards.count==2 && s.cards.cards[1].id==special[i]);
    }
    puts("PASS: seven drink-to-special-card mappings");
    for (unsigned id=1;id<=10;++id) for (unsigned rank=1;rank<4;++rank) {
        begin(false,true);
        s.interactive_cards=true;
        wait_play();
        assert(original_drinks_set_group_ids((unsigned[]){20,20,10},&r));
        s.cards.count=1;
        s.cards.cards[0]=(TrickCard){id,0};
        s.cards.rank_cap[id]=rank;
        r.player_limit=60;
        r.player_heat=story_trick_requirement(&s,id,rank);
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        unsigned targets=story_trick_targets(id);
        assert(story_trick_rank(&s,id)==rank && story_play_trick(&s,0,targets));
        if (id==TRICK_DOUBLE) double_pick();
        else if (id==TRICK_BREAK) until(FLOW_PICKED);
        else {
            wait_play();
            if (id==TRICK_BLESS) assert(round_visible(&r,0)==5*(int)(rank+2));
            if (id==TRICK_COIN) assert(r.drink_ids[0]==30 && round_visible(&r,0)==-3);
            if (id==TRICK_BELL && rank==3)
                assert(s.cards.double_cpu && s.cards.swirl_start && !s.cards.swirling);
            if (id==TRICK_RESET && rank==3) assert(s.cards.count==1 && s.cards.cards[0].id==TRICK_CHECK);
            if (s.state==FLOW_TRICKS) { story_pass_tricks(&s);wait_play(); }
            story_action(&s,round_lock(&r,1,0));
        }
        if (id==TRICK_BELL && rank==3) {
            until(FLOW_FAM_FIRST);
            unsigned first=1u<<r.cpu_pick;
            assert(r.cpu_mask==first && !r.adjusted);
            story_tick(&s,499,false);
            assert(r.cpu_mask==first);
            story_tick(&s,1,false);
            assert(s.state==FLOW_FAM_SECOND && r.cpu_mask==6 && r.adjusted);
        }
        until(FLOW_JUDGE);
        if (id==TRICK_KISS) assert(r.player_delta==0 && s.cards.count==rank);
        if (id==TRICK_BREAK && rank>=2) assert(s.cards.count==rank-1);
        if (id==TRICK_DOPING) assert(s.cards.cards[1].id==TRICK_LIVER+rank);
        if (id==TRICK_BELL && rank==3) assert(r.cpu_mask==6 && r.cpu_delta==6);
    }
    puts("PASS: higher ranks of all ten tricks through actual script VM");
    begin(false,true);
    s.interactive_cards=true;
    wait_play();
    s.cards.cards[0]=(TrickCard){TRICK_COOL,0};
    s.cards.cards[1]=(TrickCard){TRICK_CHECK,0};
    s.cards.rank_cap[TRICK_COOL]=3;
    s.cards.rank_cap[TRICK_CHECK]=3;
    r.player_limit=50;
    r.player_heat=38;
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(story_play_trick(&s,1,1));
    until(FLOW_TRICK_MOVIE);
    assert(story_movie_action(&s,true) && s.cards.cards[1].id==TRICK_CHECK &&
           s.cards.cards[0].id==TRICK_COOL && !r.committed);
    wait_play();
    assert(story_trick_rank(&s,TRICK_CHECK)==3 && story_play_trick(&s,0,0));
    wait_play();
    assert(r.player_heat==28 && r.player_limit==49 && s.cards.count==1);
    assert(story_trick_rank(&s,TRICK_CHECK)==2 && story_play_trick(&s,0,1));
    until(FLOW_TRICK_MOVIE);
    assert(story_movie_action(&s,true) && r.committed && !r.known && s.cards.overuse==1);
    wait_play();
    assert(story_play_trick(&s,0,1));
    wait_play();
    assert((r.known&1) && !s.cards.count);
    puts("PASS: rank threshold recalculated after cooling, multi-card selection");
    begin(false,true);
    s.interactive_cards=true;
    wait_play();
    s.cards.count=1;
    s.cards.cards[0]=(TrickCard){TRICK_COOL,0};
    s.cards.overuse=2;
    r.player_heat=10;
    story_action(&s,round_key(&r,ROUND_A));
    wait_play();
    assert(story_play_trick(&s,0,0));
    until(FLOW_PLAY);
    for (unsigned i=0;i<100 && !s.glasses_hidden;i++) story_tick(&s,50,false);
    Round preview=story_board(&s);
    assert(s.glasses_hidden && !preview.player_limit && !preview.player_heat && r.player_limit>0);
    assert(preview.cpu_limit==r.cpu_limit && preview.cpu_heat==r.cpu_heat);
    until(FLOW_DONE);
    assert(s.save.endings&(1u<<5));
    assert(s.save.stage==STORY_BATTLE && s.save.seed==1234);
    puts("PASS: third ice pick triggers ending 6 and retains the battle checkpoint");
}

static void soul_session(bool challenge,unsigned seed,unsigned coins,unsigned flags)
{
    StorySave save={.stage=STORY_SEARCH,.level=challenge ? 5 : 3,.table_level=3,.lives=3,
        .flags=flags|(challenge ? EVENT_CHALLENGE : 0),.seed=seed,.coins=coins,.xp=1500,.wins=5};
    assert(challenge ? story_challenge_write(&save,".") : story_save_write(&save,"."));
    begin(false,challenge);
    until(FLOW_SEARCH);
}

static void see_offer(unsigned slot,unsigned spot)
{
    assert(story_soul_offer(&s,slot,spot));
    for (int i=0;i<80 && original_events_main_busy();++i) step();
    assert(s.state==FLOW_SOUL && !original_events_main_busy());
}

static void test_souls(void)
{
    soul_session(false,1224,49,0);
    assert(story_soul_count(&s)==4);
    see_offer(0,2);
    unsigned id=s.soul_index;
    assert(!story_soul_buy(&s) && s.save.coins==49 && !s.save.inspected);
    story_soul_close(&s);
    assert(s.state==FLOW_SEARCH);
    see_offer(0,2);
    assert(id==s.soul_index);
    s.save.coins=50;
    s.directory="missing-folder";
    assert(!story_soul_buy(&s) && s.save.coins==50 && !s.save.inspected && !story_soul_owned(&s,id));
    s.directory=".";
    assert(story_soul_buy(&s) && s.save.coins==0 && s.save.inspected==2 && story_soul_owned(&s,id));
    assert(!story_soul_buy(&s));
    until(FLOW_SOUL_RESULT);
    story_soul_close(&s);
    unsigned offers=s.save.offers;
    start(false);
    until(FLOW_SEARCH);
    assert(story_soul_owned(&s,id) && s.save.offers==offers && !story_soul_offer(&s,0,2));
    puts("PASS: soul decline, insufficient funds, write failure, purchase and reload");
    soul_session(false,42,100,0);
    talk(0);until(FLOW_PLAY);settle(1,r.cpu_limit+10);until(FLOW_SEARCH);
    assert(s.save.flags&EVENT_FAM_IN_ROOM);
    talk(2);
    until(FLOW_SEARCH);
    assert(s.save.tips==1 && !(s.save.flags&EVENT_FAM_IN_ROOM));
    puts("PASS: Fam room door grants the Lust prerequisite");
    soul_session(false,1224,100,EVENT_LOSE_SEARCH);
    assert(story_soul_count(&s)==1);
    see_offer(0,1u<<16);
    assert(s.soul_index==38 && story_soul_buy(&s));
    story_skip_soul(&s);
    story_skip_soul(&s);
    int now[4];
    story_player_stats(&s,now);
    assert(now[0]-s.before_soul[0]==5 && s.state==FLOW_SOUL_RESULT);
    assert(!original_events_main_busy() && !story_soul_buy(&s));
    story_soul_close(&s);
    assert(s.save.coins==90 && s.effects.limit==5 && s.effects.free_changes==1);
    StorySave mirror={.stage=STORY_SEARCH,.level=1,.table_level=1,.level_wins=3,
                      .wins=3,.lives=3,.seed=33};
    assert(story_save_write(&mirror,"."));
    start(false);until(FLOW_SEARCH);
    see_offer(SOUL_OFFERS,16);
    assert(s.soul_index==SOUL_SILVER && story_soul_buy(&s));
    assert(!story_visible_items(&s));
    until(FLOW_SOUL_RESULT);
    assert(!story_visible_items(&s));
    story_soul_close(&s);
    check_key_dialogue(DISPLAY_SILVER);
    talk(0);until(FLOW_PLAY);
    assert(s.save.level==2 && s.cards.capacity==3);
    puts("PASS: soul loss mirror, silver key, hand capacity and next level");
    soul_session(false,1224,100,0);
    see_offer(3,32);
    assert(s.soul_index==41 && story_soul_buy(&s));
    until(FLOW_SOUL_RESULT);story_soul_close(&s);
    talk(0);until(FLOW_PLAY);
    assert(s.effects.initial==1 && s.effects.offset==-3);
    unsigned count=s.cards.count;
    start(false);until(FLOW_PLAY);
    assert(s.cards.count==count && s.effects.initial==1);
    settle(1,r.cpu_limit);until(FLOW_SEARCH);
    assert(!s.effects.initial && !s.effects.offset && !story_soul_owned(&s,41));
    puts("PASS: soul temporary bonus retained on resume and expires after battle");
    for (int mode=0;mode<2;++mode) {
        soul_session(mode,832,5000,0);
        s.save.tips=1;
        for (unsigned n=1;n<30;++n) {
            for (unsigned slot=0;slot<story_soul_count(&s);++slot) {
                see_offer(slot,1u<<(slot+1));
                assert(story_soul_buy(&s));
                until(FLOW_SOUL_RESULT);
                story_soul_close(&s);
            }
            bool done=true;
            for (unsigned i=1;i<=10;++i)
                if (!story_card_unlocked(&s,i) || s.cards.rank_cap[i]!=3) done=false;
            if (done) break;
            /* Simulate another eligible visit without forcing any offer IDs. */
            StorySave next=s.save;
            next.offers=next.inspected=0;
            next.souls[1]&=(1u<<9)-1;
            next.seed=9999*n;
            assert(mode ? story_challenge_write(&next,".") : story_save_write(&next,"."));
            begin(false,mode);until(FLOW_SEARCH);
        }
        begin(false,mode);until(FLOW_SEARCH);
        assert(s.effects.drinks==127);
        for (unsigned i=1;i<=10;++i)
            assert(story_card_unlocked(&s,i) && s.cards.rank_cap[i]==3);
        puts("PASS: soul unlock and upgrade all ten cards through Lv.4");
    }
}

static void path_to(FlowState goal,const char *pick)
{
    for (int i=0;i<2000 && s.state!=goal;++i) {
        unsigned count=original_events_choice_count();
        if (count) {
            unsigned which=0;
            for (unsigned j=0;j<count;++j)
                if (pick && !strcmp(original_events_choice_text(j),pick)) { which=j;pick=NULL;break; }
            fprintf(stderr,"path picks %s\n",original_events_choice_text(which));
            assert(original_events_choose(which));
        }
        step();
    }
    if (s.state!=goal || pick) fprintf(stderr,"goal=%d state=%d ending=%u script=%s need=%s\n",goal,s.state,s.ending,original_events_script(),pick ? pick : "-");
    assert(s.state==goal && !pick);
}

static void verify_ending(unsigned id)
{
    StorySave disk;
    assert(s.state==FLOW_DONE && s.ending==id);
    assert(story_save_load(&disk,".") && disk.stage==STORY_SEARCH);
    assert((disk.endings&disk.run_endings)&(1u<<(id-1)));
    printf("PASS: ending %u via original event graph and resume checkpoint\n",id);
}
static void endings(void)
{
    soul_session(false,42,100,EVENT_FAM_IN_ROOM);
    s.save.nights=2;
    talk(2);path_to(FLOW_DONE,NULL);verify_ending(2);
    soul_session(false,42,100,EVENT_FAM_IN_ROOM);
    s.save.nights=2;
    talk(2);
    assert(!original_events_skip_comic());
    for (unsigned j=0;j<150 && !original_presentation_state()->comic_allow_skip;j++)
        story_tick(&s,50,false);
    assert(original_events_skip_comic());
    for (unsigned j=0;j<80 && !s.ending;j++) story_tick(&s,50,false);
    assert(s.ending==2 && s.save.nights==3 && !original_events_skip_comic());
    path_to(FLOW_DONE,NULL);verify_ending(2);
    soul_session(false,42,100,EVENT_LOSE_SEARCH);
    s.save.inspected|=TRIP_PENDING;
    story_interact(&s);path_to(FLOW_DONE,NULL);verify_ending(5);
    start(false);until(FLOW_SEARCH);
    assert(!(s.save.inspected&TRIP_PENDING) && s.lower);
    story_interact(&s);
    for(int i=0;i<135;++i) {
        story_tick(&s,50,false);
        if (i==30) assert(original_presentation_state()->fullscreen_visible);
    }
    assert(!original_presentation_state()->fullscreen_visible && *original_events_text());
    soul_session(false,42,100,0);
    assert(!story_painting(&s,1));
    for(unsigned i=0;i<3;++i) {
        assert(story_painting(&s,i));path_to(i==2 ? FLOW_DONE : FLOW_SEARCH,NULL);
    }
    verify_ending(7);
    soul_session(false,42,100,0);
    talk(0);until(FLOW_PLAY);s.interactive_cards=true;settle(r.player_limit,1);
    until(FLOW_SEARCH_IN);
    until(FLOW_GROWTH);
    assert(s.lower && s.save.lives==2 && original_presentation_state()->puke_ms>=10000);
    until(FLOW_SEARCH);
    start(false);until(FLOW_SEARCH);assert(s.save.lives==2 && !original_presentation_state()->puke_ms);
    for(unsigned route=0;route<6;++route) {
        soul_session(false,42,100,0);
        /* A pre-key-return save can already be capped at three wins. */
        s.save.level_wins=route==1 ? 3 : 2;
        talk(0);until(FLOW_PLAY);
        s.used_kiss=route>=3;
        settle(1,r.cpu_limit);path_to(FLOW_SEARCH,NULL);
        assert((s.save.flags&(3u<<20))==(3u<<20));
        assert((story_visible_items(&s)&3)==3);
        original_presentation_effect("keys_hidden",true);
        assert(!story_visible_items(&s));
        original_presentation_effect("keys_hidden",false);
        if (route==1) s.save.souls[1]|=7u<<6;
        if (route==2) s.save.endings|=4;
        if (route<2) {
            story_interact(&s);path_to(FLOW_DONE,EVE_120_CHOICE_DOOR);verify_ending(3+route);
            continue;
        }
        if (route>=3) assert(s.save.flags&(1u<<19));
        talk(2);
        if (route<4) {
            path_to(FLOW_DONE,route==3 ? EVE_220_CHOICE_END08 : NULL);verify_ending(8);
            continue;
        }
        path_to(FLOW_PLAY,EVE_220_CHOICE_CONTINUE);
        assert(s.save.level==4 && !s.save.level_wins);
        for (unsigned i=0;i<2;++i) {
            settle(1,r.cpu_limit);path_to(FLOW_SEARCH,NULL);
            talk(0);path_to(FLOW_PLAY,NULL);
        }
        settle(1,r.cpu_limit);path_to(FLOW_DONE,route==4 ? EVE_240_CHOICE_CLOSE : EVE_240_CHOICE_CONTINUE);
        verify_ending(route+5);
    }
}

#include <stdlib.h>
#include "ending_routes.inc"

/* A real Kiss on an earlier turn, then a plain win. Exercise both the
 * standalone pickup and the level-three double-key sequence. */
static void test_fragment(void)
{
    enum { FRAGMENT=1u<<19, BOTH_KEYS=3u<<20, PREVIOUS_KEYS=3u<<22 };
    for (unsigned mode=0;mode<4;++mode) {
        bool simultaneous=mode==1,owned=mode==2,use=mode!=3;
        StorySave point={.stage=STORY_BATTLE,.level=3,.table_level=3,.lives=3,.seed=23,
            .wins=simultaneous?8:9,.level_wins=simultaneous?2:3,
            .flags=PREVIOUS_KEYS|(simultaneous?0:BOTH_KEYS)|(owned?FRAGMENT:0),
            .souls={1u<<8,0},.tips=1,.nights=1};
        assert(story_save_write(&point,"."));
        start(false);
        s.interactive_cards=true;
        wait_play();
        assert(story_card_unlocked(&s,TRICK_KISS));
        r.player_heat=story_trick_requirement(&s,TRICK_KISS,0)-1;
        assert(original_drinks_set_group_ids((unsigned[]){70,10,10},&r));
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        assert(s.cards.count==2 && s.cards.cards[1].id==TRICK_KISS);
        story_action(&s,round_key(&r,ROUND_A));
        assert(original_drinks_set_group_ids((unsigned[]){10,10,10},&r));
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        assert(s.state==FLOW_TRICKS);
        if (use) assert(story_play_trick(&s,1,0));
        else story_pass_tricks(&s);
        wait_play();
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        assert(s.used_kiss==use && !s.cards.kiss && r.phase==ROUND_RESULT);
        story_action(&s,round_key(&r,ROUND_A));
        assert(original_drinks_set_group_ids((unsigned[]){10,10,10},&r));
        r.cpu_heat=r.cpu_limit-1;
        story_action(&s,round_key(&r,ROUND_A));
        wait_play();
        if (s.state==FLOW_TRICKS) {story_pass_tricks(&s);wait_play();}
        story_action(&s,round_key(&r,ROUND_A));
        unsigned prompts=0,receipts=0;
        bool return_close=false;
        for (unsigned t=0;t<2000 && s.state!=FLOW_SEARCH;++t) {
            /* EVENT_110_01 uses the win camera, never the mirror warp. */
            assert(story_key_view(&s)==KEY_VIEW_NONE);
            const OriginalPresentationState *view=original_presentation_state();
            if (simultaneous && prompts && view->camera_offset[0]==100 &&
                view->camera_offset[1]==-55 && view->camera_offset[2]==25 && view->fade[3]==0) {
                assert(s.table && view->fam_visible && original_events_animation_active());
                return_close=true;
            }
            if (original_events_choice_count()) {
                assert(s.pickup && original_events_choice_count()==1);
                unsigned pending=s.pickup==1 ? DISPLAY_FRAGMENT : DISPLAY_GOLD|DISPLAY_SILVER;
                assert(!(story_visible_items(&s)&pending));
                if (!simultaneous && s.pickup==1) {
                    assert(key_motion);
                    unsigned idle=key_idle, motion=key_motion;
                    story_tick(&s,1200,false);
                    assert(key_idle==idle && original_events_choice_count()==1);
                    story_tick(&s,3000,false);
                    assert(key_idle==idle && key_motion==motion && original_events_animation_finished());
                }
                prompts=10*prompts+s.pickup;
                assert(original_events_choose(0));
            }
            if (s.item_receipt) {
                assert(s.item_receipt==DISPLAY_FRAGMENT && (s.save.flags&FRAGMENT));
                unsigned idle=key_idle, motion=key_motion;
                story_tick(&s,2000,false);
                assert(key_idle==idle && key_motion==motion);
                assert(s.item_receipt && original_events_needs_advance() && !(story_visible_items(&s)&s.item_receipt));
                ++receipts;
            }
            step();
        }
        assert(return_close==simultaneous);
        assert(receipts==(use&&!owned) && !s.item_receipt);
        assert(s.state==FLOW_SEARCH && !s.save_failed && r.cpu_heat==r.cpu_limit);
        assert(prompts==(simultaneous?21:use&&!owned?1:0));
        assert((s.save.flags&BOTH_KEYS)==BOTH_KEYS && !!(s.save.flags&FRAGMENT)==use);
        start(false);
        until(FLOW_SEARCH);
        assert(!!(s.save.flags&FRAGMENT)==use && !!(story_visible_items(&s)&DISPLAY_FRAGMENT)==use);
    }
    puts("PASS: earlier Kiss, simultaneous keys, no duplicates, no unused-card reward and resume");
}


int main(int argc,char **argv)
{
    if (argc==2) return ending_route(atoi(argv[1]));
    assert(original_events_init());
    const char *menus[]={"CS_Battle_Pose","CS_Title_Settings","CS_Menu_Exit","CS_Title_Exit"};
    const unsigned sizes[]={5,4,3,3};
    for (unsigned m=0;m<4;++m) {
        MenuLine lines[5];
        for (unsigned i=0;i<sizes[m];++i) {
            assert(original_events_menu_line(menus[m],i,"",&lines[i]));
            assert(*lines[i].text && lines[i].ms>1000 && strstr(lines[i].voice,"/Voice/SYS_"));
            for (unsigned j=0;j<i;++j) assert(strcmp(lines[i].voice,lines[j].voice));
            MenuLine again;
            assert(original_events_menu_line(menus[m],i,lines[i].voice,&again));
            assert(strcmp(again.voice,lines[i].voice));
        }
    }
    puts("PASS: menu scripts pair distinct voices with localized captions and durations");
    original_presentation_apply(PRESENT_CAMERA_OFFSET,32,(float[8]){20,0,-20,0,500},"");
    original_presentation_tick(240);
    assert(original_camera_return()==0);
    original_presentation_apply(PRESENT_CAMERA_OFFSET,32,(float[8]){0,0,0,0,200},"");
    for (unsigned j=0;j<=10;++j) {
        assert(original_camera_return()==j/10.f);
        original_presentation_tick(20);
    }
    original_presentation_reset();
    recorded_offers();
    /* Recreate the PC score clock independently of which recipe was dealt. */
    {
        Round result={.player_heat=6,.cpu_heat=2};
        StoryFlow f={.state=FLOW_JUDGE,.round=&result,.board={.player_heat=1,.cpu_heat=1}};
        for (unsigned t=0;t<=2000;t++) {
            f.now=t;
            Round shown=story_board(&f);
            int wanted=t<700 ? 1 : t<1900 ? 2+(int)(t-700)/240 : 6;
            assert(shown.cpu_heat==2 && shown.player_heat==wanted);
        }
        f.board.player_heat=3;result.player_heat=0;
        f.now=699;assert(story_board(&f).player_heat==3);
        f.now=700;assert(story_board(&f).player_heat==2);
        f.now=1800;assert(story_board(&f).player_heat==0 && result.player_heat==0);
    }
    puts("PASS: staggered 1/1 to 2/6 score, signed steps and final hold");
    start(false);until(FLOW_PLAY);
    assert(s.save.stage==STORY_BATTLE && r.cpu_limit==6 && s.save.lives==3);
    wait_play();
    story_confirm_bottles(&s);
    story_tick(&s,816,false);
    assert(r.phase==ROUND_GROUP && !story_can_play(&s));
    story_tick(&s,1,false);
    assert(s.state==FLOW_SHUFFLE && r.phase==ROUND_PICK);
    assert(!story_can_play(&s));
    for (int i=0;i<120 && !story_can_play(&s);i++) step();
    assert(story_can_play(&s) && original_events_waiting_glass());
    assert(round_key(&r,ROUND_B)==ROUND_CANCEL);
    story_action(&s,ROUND_CANCEL);
    for (int i=0;i<120 && original_events_main_busy();i++) step();
    assert(story_can_play(&s) && !original_events_waiting_glass());
    story_action(&s,round_key(&r,ROUND_A));
    for (int i=0;i<120 && !story_can_play(&s);i++) step();
    story_action(&s,round_key(&r,ROUND_A));
    assert(s.state==FLOW_PICKED);
    until(FLOW_WAIT_CHEER);
    until(FLOW_CHEERS);
    until(FLOW_DRINK);
    assert(!story_can_play(&s) && r.phase==ROUND_REVEAL);
    until(FLOW_JUDGE);
    assert(r.phase==ROUND_RESULT);
    until(FLOW_PLAY);
    for (int i=0;i<120 && original_events_main_busy();i++) step();
    assert(r.phase==ROUND_RESULT);
    story_action(&s,round_key(&r,ROUND_A));
    assert(r.number==2);
    start(true);
    const OriginalPresentationState *door=original_presentation_state();
    assert(s.state==FLOW_DOOR && door->fullscreen_visible && !door->world_visible);
    assert(!strcmp(door->fullscreen_movie,"Event/T_PRERENDER_DOOR_OPEN.mp4"));
    unsigned welcome=voice_calls;
    waiting_frame=true;
    story_tick(&s,475,false);
    assert(voice_calls==welcome && !s.door_started);
    waiting_frame=false;
    story_tick(&s,16,false);
    assert(voice_calls==welcome+1 && s.door_started && *original_events_text());
    story_tick(&s,2600,false);
    assert(door_clock==1500 && *original_events_text());
    story_tick(&s,2599,false);
    assert(door_clock==2999 && voice_calls==welcome+1 && *original_events_text());
    assert(s.state==FLOW_DOOR && !s.control);
    story_tick(&s,1,false);
    assert(s.state==FLOW_OPENING);
    for (int i=0;i<120 && !s.control;i++) step();
    assert(s.control && s.opening && !s.table);
    story_interact(&s);
    for (int i=0;i<120 && !original_events_waiting_glass();i++) step();
    assert(s.table && s.single && original_events_select_glass());
    for (int i=0;i<250 && !original_events_choice_count();i++) step();
    assert(original_events_choice_count()==2 && original_events_choose(0));
    until(FLOW_PLAY);
    assert(!s.single && r.player_limit==15 && r.cpu_limit==6 && s.save.lives==3);
    s.interactive_cards=true;
    settle(1,6);
    until(FLOW_GROWTH);
    unsigned saved_voices=voice_calls;
    story_tick(&s,12000,false);
    assert(s.state==FLOW_GROWTH && voice_calls==saved_voices && s.save.wins==1);
    step();
    until(FLOW_SEARCH);
    assert(!strcmp(original_events_text(),EVE_010_070));
    assert(voice_calls==saved_voices+1);
    story_tick(&s,12000,false);
    assert(!*original_events_text());
    assert(s.save.level_wins==1 && s.save.wins==1 && s.save.stage==STORY_SEARCH);
    start(false);until(FLOW_SEARCH);
    assert(s.save.wins==1 && s.save.lives==3);
    talk(1);until(FLOW_SEARCH);
    talk(2);
    for (int i=0;i<120 && !original_events_waiting_glass();i++) step();
    assert(s.preview && s.single && original_events_select_glass());
    assert(s.board.cpu_limit==12 && s.board.player_limit==15 && !s.board.cpu_heat);
    for (int i=0;i<150 && !s.board_face;i++) step();
    assert(s.board_face && s.board.cpu_heat==1 && s.board.player_heat==1);
    until(FLOW_SEARCH);
    assert(!s.preview && !s.single && (s.save.flags&EVENT_BAR_DRINK_USED));
    start(false);until(FLOW_SEARCH);
    talk(0);until(FLOW_PLAY);
    assert(r.cpu_limit==12);
    assert(r.cpu_heat==1 && r.player_heat==1);
    unsigned deal=r.rng;
    start(false);until(FLOW_PLAY);
    assert(r.cpu_heat==1 && r.player_heat==1 && r.rng==deal);
    assert(!(s.save.flags&EVENT_BAR_DRINK_USED));
    settle(15,12);until(FLOW_PLAY);
    assert(s.save.draws==1 && s.save.wins==1 && r.number==1);
    settle(15,0);until(FLOW_SEARCH);
    assert(s.lower && s.save.lives==2 && s.save.losses==1);
    start(false);until(FLOW_SEARCH);
    assert(s.lower && s.save.lives==2 && s.save.losses==1);
    story_interact(&s);until(FLOW_PLAY);
    s.interactive_cards=true;
    settle(1,12);until(FLOW_GROWTH);
    step();until(FLOW_SEARCH);
    assert(*original_events_text());
    talk(0);until(FLOW_PLAY);
    assert(r.cpu_limit==18);
    settle(1,18);until(FLOW_SEARCH);
    assert(s.save.level==1 && s.save.level_wins==3);
    story_inspect(&s,1,true);
    check_key_dialogue(DISPLAY_SILVER);
    start(false);until(FLOW_SEARCH);
    talk(0);until(FLOW_PLAY);
    assert(s.save.level==2 && r.cpu_limit==36 && !s.save.level_wins);
    for (int win=0;win<3;win++) {
        settle(1,r.cpu_limit);until(FLOW_SEARCH);
        assert(s.save.level_wins==(unsigned)win+1);
        if (win<2) { talk(0);until(FLOW_PLAY); }
    }
    story_inspect(&s,1,true);
    check_key_dialogue(DISPLAY_GOLD);
    start(false);until(FLOW_SEARCH);
    talk(0);until(FLOW_PLAY);
    assert(s.save.level==3 && r.cpu_limit==66 && !s.save.level_wins);
    assert(!story_visible_items(&s));
    s.save.lives=0;
    settle(r.player_limit,0);until(FLOW_DONE);
    assert(s.save.stage==STORY_OVER && s.save.endings);
    StorySave previous=s.save;
    missing_door=true;
    begin(true,true);
    assert(s.state==FLOW_CHALLENGE_ENTRY && s.control && original_presentation_state()->world_visible);
    missing_door=false;
    begin(true,true);
    assert(s.state==FLOW_DOOR && !s.table);
    story_tick(&s,0,false);
    story_tick(&s,5200,false);
    assert(!original_presentation_state()->fullscreen_visible && original_presentation_state()->world_visible);
    for (int i=0;i<24;i++) step();
    assert(s.state==FLOW_CHALLENGE_ENTRY && s.opening && s.control && !s.table);
    assert(!s.save.stage && !s.search_revision && !s.deal_revision);
    story_interact(&s);
    assert(s.state==FLOW_START && (s.flags&EVENT_LEVEL_ADVANCED));
    assert(!s.opening && !s.control && s.table && s.save.stage==STORY_BATTLE);
    puts("PASS: door, manual challenge seat and first checkpoint");
    until(FLOW_PLAY);
    assert(r.cpu_limit==6 && (story_context(&s).flags&EVENT_CHALLENGE));
    settle(1,6);until(FLOW_SEARCH);
    assert(s.save.level_wins==1 && s.save.level==5);
    begin(false,true);until(FLOW_SEARCH);
    assert(s.save.level_wins==1 && s.save.xp==1);
    talk(0);until(FLOW_PLAY);
    assert(r.cpu_limit==7);
    begin(false,true);until(FLOW_PLAY);
    assert(r.cpu_limit==7 && r.player_limit==15);
    for (int round=2;round<=99;round++) {
        OriginalEventContext c=story_context(&s);
        assert(c.game_level==5 && c.multiple_of_ten==(round%10==0));
        if (round==99) {
            begin(false,true);until(FLOW_PLAY);
            assert(s.save.level_wins==98 && r.cpu_limit==258);
            settle(1,258);until(FLOW_DONE);
            break;
        }
        settle(1,r.cpu_limit);until(FLOW_SEARCH);
        assert(s.save.level_wins==(unsigned)round && s.save.wins==(unsigned)round);
        talk(0);until(FLOW_PLAY);
    }
    StorySave cleared,other;
    assert(story_challenge_load(&cleared,".") && cleared.stage==STORY_OVER &&
           cleared.level_wins==99 && (cleared.endings&(1u<<10)));
    assert(story_save_load(&other,".") && !memcmp(&previous,&other,sizeof other));
    puts("PASS: all 99 challenge transitions, search/battle resume, final ending and separate saves");
    last_challenge();
    story_title(&s,&r,".",true,true);
    story_new_hard_challenge(&s);
    for (int i=0;i<60 && original_events_main_busy();i++) step();
    story_enter(&s);
    assert(s.state==FLOW_DOOR);
    story_tick(&s,30,true);
    assert(s.state==FLOW_CHALLENGE_ENTRY && !s.table);
    story_interact(&s);
    assert(r.cpu_limit==9);
    begin(false,true);until(FLOW_PLAY);
    assert(r.cpu_limit==9);
    StorySave visit={.level=5,.table_level=1,.lives=3,.level_wins=17,.wins=17,.coins=849,
        .stage=STORY_SEARCH,.flags=EVENT_CHALLENGE,.seed=1234};
    for (unsigned choice=1;choice<=2;++choice) {
        assert(story_challenge_write(&visit,"."));
        begin(false,true);until(FLOW_SEARCH);
        talk(choice);
        until(FLOW_PLAY);
        assert(s.save.level_wins==17+5*choice && s.save.coins==849-400*choice);
        begin(false,true);until(FLOW_PLAY);
        assert(s.save.level_wins==17+5*choice && s.save.coins==849-400*choice);
    }
    puts("PASS: challenge conversation, skip five/ten and resume without double charge");
    puts("PASS: recorded offers, free first reroll, triple rule, hard challenge resume");
    test_selection_voice();
    assert(!unused_poses);
    test_victory();
    test_fam_offer();
    test_tricks();
    test_souls();
    for (unsigned challenge=0;challenge<2;++challenge) {
        soul_session(challenge,1224,100,0);
        assert(story_discover(&s,2,true));
        assert(!story_discover(&s,3,true));
        begin(false,challenge);until(FLOW_SEARCH);
        assert((s.save.inspected&FOUND_RABBIT) && s.save.coins==150);
        assert(s.save.tips==(challenge ? 0u : 4u));
        assert(!story_discover(&s,2,true));
    }
    puts("PASS: rabbit checkpoint, duplicate guard and challenge note isolation");
    for (unsigned challenge=0;challenge<2;++challenge) {
        soul_session(challenge,1224,100,0);
        talk(0);
        s.directory="./missing-card-root";
        until(FLOW_PLAY);
        assert(s.save_failed && s.pending_save.stage==STORY_BATTLE);
        StorySave initial=s.pending_save;
        s.directory=".";
        s.save.coins+=25;
        s.save.xp+=2;
        story_retry_save(&s);
        assert(!s.save_failed && !s.pending_save.stage);
        StorySave disk;
        assert(challenge ? story_challenge_load(&disk,".") : story_save_load(&disk,"."));
        initial.serial=disk.serial;
        assert(!memcmp(&initial,&disk,sizeof disk));
        story_retry_save(&s);
        assert(s.save.coins==initial.coins+25);
    }
    puts("PASS: an interrupted checkpoint never saves a partial deal on exit");
    endings();
    test_fragment();
    original_events_close();
    puts("PASS: opening, stool, one glass, choice, drink bonus, animations, win, resume, talk, draw, loss, door, keys, levels 2/3 and ending");
}
