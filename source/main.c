#include <citro2d.h>
#include <stdio.h>
#include <stdarg.h>
#include <math.h>
#include <string.h>
#include "audio.h"
#include "hud.h"
#ifdef PGSD_FULL
#include <sys/stat.h>
#include "story_flow.h"
#include "entry_trace.h"
#include "original_scene.h"
#include "original_outlines.h"
#include "original_ui.h"
#include "media.h"
#include "original_sprites.h"
#include "original_events.h"
#include "localization.h"
#include "caption.h"
static Caption menu_caption;
#include "original_hud.h"
#include "original_presentation.h"
#include "original_cups.h"
#include "original_drinks.h"
#include "original_board.h"
#include "original_environment.h"
#include "original_post.h"
#include "drink_pulse.h"
#include "view_motion.h"
#include "original_player.h"
#ifdef PGSD_BATTLE_TOUCH
#include "original_touch.h"
#include "original_menu_touch.h"
typedef struct {
    int target,press;
    unsigned rabbit,mode,row,started,stage;
    bool visible,cached;
    float eye[3],look[3];
} Notebook;
#endif
#define SAVE_DIR "sdmc:/3ds/PGSD_3DS"
#endif

typedef struct {
    Round round;
    Hub hub;
    unsigned time_ms, phase_ms;
    bool paused, muted, quit;
#ifdef PGSD_FULL
    unsigned frontend_ms;
    int frontend;
    bool art_advance,status_check;
    unsigned art_choice,title_focus;
    GameMenu menu;
    MenuLine line;
    unsigned line_ms,exit_ms;
    bool exiting;
    unsigned challenge_menu,challenge_choice,challenge_round;
    bool challenge_hard;
    StoryFlow story;
    BoardFrame board;
    unsigned handled_deal,handled_search;
    bool near_stool;
    float step_distance;
    bool right_foot;
    ViewMotion motion;
#ifdef PGSD_BATTLE_TOUCH
    BattleTouch touch;
    MenuTouch menu_touch;
    Notebook book;
    bool dragging_view,gyro_on,gyro_failed;
    int pen_x,pen_y,drag_x,drag_y;
    float gyro_scale;
#endif
#endif
} App;

#ifdef PGSD_DUAL_MENU
static C3D_RenderTarget *lower;
#endif

#ifdef PGSD_FULL
static C3D_RenderTarget *right_eye;

static float stereo_slider(bool world)
{
    const OriginalPresentationState *state=original_presentation_state();
    if (!world || !right_eye || state->fullscreen_visible || state->comic_mode ||
        entry_pending()) return 0;
    float slider=osGet3DSliderState();
    if (!(slider>0)) return 0;
    return fminf(1,slider);
}

static OriginalEventContext art_context(const App *s)
{
    return (OriginalEventContext){.phase=0,.game_level=1,.fam_table_level=1,
        .current_turn=s->round.number,.remain_life=1,.fam_alcohol=s->round.cpu_heat,
        .fam_alcohol_percent=s->round.cpu_heat*10,.rng=s->round.rng,.time_ms=s->time_ms,
        .multiple_of_ten=s->round.number && s->round.number%10==0};
}

static void art_action(App *s,RoundAction action)
{
    OriginalEventContext context=art_context(s);
    const char *tag="Bacchus.Anim.Fam.MainGame.Idle";
    const char *script=NULL;
    switch (action) {
    case ROUND_LOCK:
        tag="Bacchus.Anim.Fam.MainGame.Cheers";
        script="/Game/Bacchus/EventScript/Battle/CS_Battle_Cheers";
        break;
    case ROUND_ACCEPT:
        script="/Game/Bacchus/EventScript/Battle/CS_Battle_Bottle_Confirm";
        break;
    case ROUND_CANCEL:
        script="/Game/Bacchus/EventScript/Battle/CS_Battle_Bottle_Cancel";
        break;
    case ROUND_SETTLE:
        tag=s->round.phase==ROUND_OVER && s->round.cpu_heat<s->round.cpu_limit ?
            "Bacchus.Anim.Fam.MainGame.Win.A" : "Bacchus.Anim.Fam.MainGame.Result.Weak";
        break;
    default: break;
    }
    original_events_play_animation(tag,&context);
    if (action==ROUND_LOCK || action==ROUND_CANCEL) {
        original_events_start("/Game/Bacchus/EventScript/Battle/CS_Battle_Glass_Selected",&context);
        original_events_then(script);
    } else if (script) {
        original_events_start(script,&context);
        if (action==ROUND_ACCEPT)
            original_events_then("/Game/Bacchus/EventScript/Battle/CS_Battle_Glass_Wait_Select");
    }
}
#endif

void debug_log(const char *fmt, ...)
{
    char text[180];
    va_list args;
    va_start(args,fmt);
    int n=vsnprintf(text,sizeof text,fmt,args);
    va_end(args);
    if (n>0 && n<(int)sizeof text) svcOutputDebugString(text,n);
}

#ifdef PGSD_BATTLE_TOUCH
#include "gallery.inc"
#endif

static void report(const Round *r, RoundAction a)
{
    static const char *const phase[] = {"group","pick","reveal","result","over"};
    static const char *const action[] = {"init","move","accept","reroll","peek","cancel",
                                         "lock","settle","next","restart"};
    debug_log("PGSD phase=%s round=%d action=%s heat=%d,%d coins=%d focus=%d peek=%d pick=%d cpu=%d\n",
             phase[r->phase],r->number,action[a],r->player_heat,r->cpu_heat,
             r->coins,r->focus,r->peek,r->pick,r->cpu_pick);
}

static void apply_perks(App *s)
{
    const Progress *p = &s->hub.profile;
    round_upgrades(&s->round,p->level[UP_COINS],p->level[UP_COOL]);
    debug_log("PGSD match limit=%d coins=%d\n",s->round.player_limit,s->round.coins);
}

#ifdef PGSD_FULL
static void deal_story(StoryFlow *s)
{
    if (!original_drinks_fam_deal(s->round,s->rule,s->fam.partner,s->effects.drinks,s->effects.boost)) {
        s->state=FLOW_ERROR;
        return;
    }
    story_dealt(s,original_drinks_special_count());
}
#endif

static void effect(App *s, RoundAction a)
{
    if (a == ROUND_NONE) return;
    Round *r = &s->round;
    if (a != ROUND_MOVE && a != ROUND_PEEK) s->phase_ms = 0;
    switch (a) {
    case ROUND_RESTART:
        apply_perks(s);
        audio_play(SFX_DEAL);
        break;
    case ROUND_MOVE:
#ifdef PGSD_FULL
        if (s->story.state!=FLOW_NONE && r->phase==ROUND_PICK) {
            audio_play_named("/Game/Bacchus/Audio/SE/FocusGlass",AUDIO_EFFECT);
            break;
        }
#endif
        audio_play(SFX_MOVE);break;
    case ROUND_PEEK: audio_play(SFX_PEEK); break;
    case ROUND_CANCEL: audio_play(SFX_CANCEL); break;
    case ROUND_LOCK:
#ifdef PGSD_FULL
        if (s->story.state!=FLOW_NONE) break; /* FLOW_PICKED owns this cue. */
#endif
        audio_play(SFX_REVEAL);break;
#ifdef PGSD_FULL
    case ROUND_REROLL:
        if (s->story.state==FLOW_NONE) audio_play(SFX_DEAL);
        break;
#endif
    case ROUND_SETTLE:
        if (r->phase == ROUND_OVER) {
            Outcome outcome = r->player_heat < r->player_limit ? MATCH_WIN :
                              r->cpu_heat < r->cpu_limit ? MATCH_LOSS : MATCH_TIE;
#ifdef PGSD_FULL
            if (s->story.state==FLOW_NONE) {
                original_outlines_begin(r->rng ^ s->hub.profile.games,outcome==MATCH_WIN,s->hub.profile.wins);
                hub_reward(&s->hub,outcome);
            }
#else
            hub_reward(&s->hub,outcome);
#endif
            audio_play(outcome==MATCH_WIN ? SFX_WIN : outcome==MATCH_LOSS ? SFX_LOSS : SFX_CONFIRM);
        } else audio_play(SFX_CONFIRM);
        break;
    default: audio_play(SFX_DEAL); break;
    }
#ifdef PGSD_FULL
    if (a==ROUND_REROLL || a==ROUND_NEXT || a==ROUND_RESTART) {
        if (s->story.state==FLOW_NONE) original_drinks_deal(r);
    }
#endif
    report(r,a);
#ifdef PGSD_FULL
    if (s->story.state!=FLOW_NONE) {
        story_action(&s->story,a);
        if (a==ROUND_NEXT && s->story.state==FLOW_PLAY) deal_story(&s->story);
    }
    else if (a!=ROUND_MOVE && a!=ROUND_PEEK) art_action(s,a);
#endif
}

#ifdef PGSD_FULL
static void menu_silence(App *s)
{
    s->line_ms=0;
    audio_menu_voice(NULL);
}

static void menu_line(App *s,const char *script)
{
    static char previous[3][128];
    unsigned group=!strcmp(script,"CS_Battle_Pose") ? 0 : !strcmp(script,"CS_Title_Settings") ? 1 : 2;
    menu_silence(s);
    s->line=(MenuLine){0};
    if (!original_events_menu_line(script,(unsigned)svcGetSystemTick(),previous[group],&s->line)) return;
    snprintf(previous[group],sizeof previous[group],"%s",s->line.voice);
    s->line_ms=s->line.ms+(group==1 ? 500 : 0);
    caption_layout(&menu_caption,s->line.text);
    audio_menu_voice(s->line.voice);
    debug_log("PGSD menu voice=%s\n",s->line.voice);
    debug_log("PGSD menu caption=%s ms=%u\n",s->line.text,s->line_ms);
}

static void begin_exit(App *s)
{
    s->exiting=true;
    s->exit_ms=0;
    menu_line(s,s->frontend ? "CS_Title_Exit" : "CS_Menu_Exit");
    audio_play_named("/Game/Bacchus/Audio/ME/me007",AUDIO_EFFECT);
}

static void menu_overlay(const App *s)
{
    if (s->exiting) {
        unsigned a=s->exit_ms>=3000 ? 255 : s->exit_ms*255/3000;
        C2D_DrawRectSolid(0,0,.99f,400,240,C2D_Color32(0,0,0,a));
    }
    if (!s->line_ms) return;
    float width=0;
    for (unsigned i=0;i<menu_caption.count;i++) width=fmaxf(width,menu_caption.row[i].width);
    float height=CAPTION_STEP*menu_caption.count;
    float y=s->exiting ? 120-height/2 : 17;
    C2D_DrawRectSolid(193-width/2,y-4,.99f,width+14,height+5,C2D_Color32(17,6,18,220));
    for (unsigned i=0;i<menu_caption.count;i++,y+=CAPTION_STEP) {
        const char *text=menu_caption.text+menu_caption.row[i].start;
        float x=floorf(200-menu_caption.row[i].width/2);
        original_ui_text(text,x,y+1,width+1,13,0xff000000);
        original_ui_text(text,x,y,width+1,13,0xffe5f6ff);
    }
}
#endif

#ifdef PGSD_BATTLE_TOUCH
#include "notebook.inc"
#endif

static void toggle_pause(App *s)
{
    s->paused = !s->paused;
#ifdef PGSD_BATTLE_TOUCH
    battle_touch_reset(&s->touch);
#endif
#ifdef PGSD_FULL
    s->art_advance=false;
    s->menu.page=MENU_ROOT;
    s->menu.row=s->menu.focus=0;
    audio_pause_bus(AUDIO_VOICE,s->paused);
    if (s->paused) {
        audio_play_named("/Game/Bacchus/Audio/SE/OpenMenu",AUDIO_EFFECT);
        menu_line(s,"CS_Battle_Pose");
    } else menu_silence(s);
#endif
#ifdef PGSD_FULL
    if (!s->paused) audio_play(SFX_CONFIRM);
#else
    audio_play(s->paused ? SFX_CANCEL : SFX_CONFIRM);
#endif
    debug_log("PGSD pause=%d\n",s->paused);
}

static void toggle_audio(App *s)
{
    s->muted = !s->muted;
    audio_set_muted(s->muted);
    if (!s->muted) audio_play(SFX_CONFIRM);
    debug_log("PGSD mute=%d\n",s->muted);
}

#ifndef PGSD_FULL
static void handle_menu(App *s,u32 keys)
{
    if (keys & (KEY_B | KEY_A)) toggle_pause(s);
    else if (keys & KEY_X) s->quit = true;
    else if (keys & KEY_Y) toggle_audio(s);
}

#else
/* One HID press belongs to one page. KEY_UP etc. include both the D-pad
 * and circle pad. Collapse diagonals so one press cannot skip a row. */
static void navigate(unsigned *index,unsigned count,u32 keys)
{
    unsigned before=*index;
    if (keys&(KEY_UP|KEY_LEFT)) *index=(*index+count-1)%count;
    else if (keys&(KEY_DOWN|KEY_RIGHT)) *index=(*index+1)%count;
    if (*index!=before) audio_play(SFX_MOVE);
}

static void return_to_title(App *s)
{
    menu_silence(s);
    story_retry_save(&s->story);
    original_events_leave_match();
    original_events_set_host((OriginalEventHost){0});
    audio_stop_bus(AUDIO_VOICE);
    audio_pause_bus(AUDIO_VOICE,false);
    audio_set_bus_volume(AUDIO_MUSIC,1.f);
    entry_end();
    s->story=(StoryFlow){0};
    s->paused=s->art_advance=false;
    s->menu.page=MENU_ROOT;
    s->frontend=2;s->frontend_ms=0;
    s->handled_deal=s->handled_search=s->art_choice=0;
#ifdef PGSD_BATTLE_TOUCH
    s->book=(Notebook){.target=TARGET_NONE};
#endif
    s->status_check=s->near_stool=false;
    s->hub.mode=HALL;
    debug_log("PGSD return title\n");
}

static void open_sound(App *s)
{
    GameMenu *m=&s->menu;
    m->page=MENU_VOLUME;m->focus=0;
#ifdef PGSD_LOCALE
    m->tab=1;m->pending=m->prefs;m->settings_error=false;
#endif
    menu_line(s,"CS_Title_Settings");
    memcpy(m->saved,m->volume,sizeof m->saved);
    m->saved_mute=s->muted;
    audio_play(SFX_CONFIRM);
}

static void apply_volume(App *s)
{
    const unsigned *v=s->menu.volume;
    audio_user_volume(v[0],v[2],v[1],v[3]);
    audio_set_muted(s->muted);
    debug_log("PGSD volume master=%u se=%u music=%u voice=%u\n",v[0],v[1],v[2],v[3]);
}

#ifdef PGSD_LOCALE
#include "settings.inc"
static void sound_controls(App *s,u32 keys)
#else
static void sound_input(App *s,u32 keys)
#endif
{
    GameMenu *m=&s->menu;
    if (keys&(KEY_B|KEY_X|KEY_START) || ((keys&KEY_A) && m->focus==5)) {
        memcpy(m->volume,m->saved,sizeof m->volume);
        s->muted=m->saved_mute;
        apply_volume(s);
        m->page=MENU_ROOT;
        audio_play(SFX_CANCEL);
    } else if (keys&KEY_A) {
        if (m->focus==6) {
            for (unsigned i=0;i<4;++i) m->volume[i]=100;
            s->muted=false;
            apply_volume(s);
        } else m->page=MENU_ROOT;
        audio_play(SFX_CONFIRM);
    } else if (keys&KEY_Y) toggle_audio(s);
    else if (keys&(KEY_UP|KEY_DOWN)) navigate(&m->focus,7,keys&(KEY_UP|KEY_DOWN));
    else if (m->focus<4 && (keys&(KEY_LEFT|KEY_RIGHT))) {
        unsigned *value=&m->volume[m->focus];
        if (!m->focus && s->muted) { *value=0;s->muted=false; }
        if (keys&KEY_LEFT) *value=*value>5 ? *value-5 : 0;
        else *value=*value<95 ? *value+5 : 100;
        apply_volume(s);
        audio_play_named("/Game/Bacchus/Audio/SE/MoveSlider",AUDIO_EFFECT);
    } else if (keys&(KEY_LEFT|KEY_RIGHT)) {
        unsigned button=m->focus-4;
        navigate(&button,3,keys);
        m->focus=button+4;
    }
}

static void open_confirmation(GameMenu *m,MenuPage page)
{
    m->page=page;m->focus=1;
    audio_play_named("/Game/Bacchus/Audio/SE/Opendialog",AUDIO_EFFECT);
}

static void confirm_input(App *s,u32 keys)
{
    GameMenu *m=&s->menu;
    if (keys&KEY_B || ((keys&KEY_A) && m->focus)) {
        menu_silence(s);
        m->page=MENU_ROOT;
        audio_play(SFX_CANCEL);
    } else if (keys&KEY_A) {
        if (m->page==MENU_TO_TITLE) return_to_title(s);
        else begin_exit(s);
    } else navigate(&m->focus,2,keys);
}

static void trick_input(App *s,u32 keys)
{
    GameMenu *m=&s->menu;
#ifdef PGSD_BATTLE_TOUCH
    if (m->card_detail) {
        if (keys&(KEY_B|KEY_A)) { m->card_detail=false;audio_play(SFX_CANCEL); }
        else if (keys&(KEY_LEFT|KEY_RIGHT)) {
            do m->focus=(m->focus+(keys&KEY_LEFT ? 9 : 1))%10;
            while (!story_card_unlocked(&s->story,m->focus+1));
            audio_play(SFX_MOVE);
        }
        return;
    }
    if ((keys&KEY_A) && story_card_unlocked(&s->story,m->focus+1) && lower) {
        m->card_detail=true;
        audio_play(SFX_CONFIRM);
        return;
    }
#endif
    if ((keys&KEY_B) || ((keys&KEY_A) && m->focus==10)) {
        m->page=MENU_ROOT;
        audio_play(SFX_CANCEL);
        return;
    }
    unsigned old=m->focus;
    if (keys&KEY_UP) m->focus=old==10 ? 7 : old<5 ? 10 : old-5;
    else if (keys&KEY_DOWN) m->focus=old==10 ? 2 : old<5 ? old+5 : 10;
    else if (old<10 && (keys&(KEY_LEFT|KEY_RIGHT)))
        m->focus=old/5*5+(old+(keys&KEY_LEFT ? 4 : 1))%5;
    else if (keys&KEY_A) audio_play(SFX_DENY);
    if (m->focus!=old) audio_play(SFX_MOVE);
}

static void handle_menu(App *s,u32 keys)
{
    GameMenu *m=&s->menu;
    if (m->page==MENU_VOLUME) sound_input(s,keys);
    else if (m->page==MENU_TRICKS) trick_input(s,keys);
    else if (m->page!=MENU_ROOT) confirm_input(s,keys);
    else if (keys&KEY_B) toggle_pause(s);
    else if (keys&KEY_X) begin_exit(s);
    else if (keys&KEY_Y) toggle_audio(s);
    else if (keys&KEY_A) {
        switch (m->row) {
        case 0:m->page=MENU_TRICKS;m->focus=0;m->card_detail=false;audio_play(SFX_CONFIRM);break;
        case 1:open_sound(s);break;
        case 2:open_confirmation(m,MENU_TO_TITLE);break;
        case 3:open_confirmation(m,MENU_QUIT);break;
        case 4:toggle_pause(s);break;
        }
    } else navigate(&m->row,5,keys);
}

static void launch_challenge(App *s,bool fresh)
{
    s->challenge_menu=0;
    s->art_advance=false;
    menu_silence(s);
    story_title(&s->story,&s->round,SAVE_DIR,fresh,true);
    if (s->challenge_hard || (hidKeysHeld()&KEY_L)) story_new_hard_challenge(&s->story);
}

static void challenge_menu(App *s,u32 keys)
{
    s->art_advance=false;
    if (keys&KEY_B) {
        --s->challenge_menu;
        return;
    }
    navigate(&s->challenge_choice,2,keys);
    if (!(keys&KEY_A)) return;
    if (!s->challenge_choice) launch_challenge(s,s->challenge_menu==2);
    else if (s->challenge_menu==1) {
        s->challenge_menu=2;
        audio_play_named("/Game/Bacchus/Audio/SE/Opendialog",AUDIO_EFFECT);
    } else s->challenge_menu=1;
}

/* Only the state currently holding the input may consume a press. */
static int soul_target(const App *s,unsigned *spot)
{
    const StoryFlow *flow=&s->story;
    if (!flow->interactive_cards || flow->state!=FLOW_SEARCH) return -1;
#ifdef PGSD_BATTLE_TOUCH
    if (s->book.target>=0 || (flow->save.inspected&IN_FAM_ROOM)) return -1;
#endif
    if (!flow->lower) return original_outlines_offer(spot);
    *spot=1u<<16;
    return story_soul_count(flow) && !(flow->save.inspected&*spot) &&
           lounge_lose_mirror(&s->hub.player) ? 0 : -1;
}

static bool search_stool(const App *s)
{
    return !(s->story.save.inspected&IN_FAM_ROOM) && !s->story.lower && !(s->story.interactive_cards && (s->story.save.flags&EVENT_FAM_IN_ROOM)) &&
           lounge_search_stool(&s->hub.player);
}

static void footsteps(App *s,Walker before)
{
    float dx=s->hub.player.x-before.x,dz=s->hub.player.z-before.z;
    float d2=dx*dx+dz*dz;
    if (d2<.000001f || d2>.16f) return;
    s->step_distance+=sqrtf(d2);
    if (s->step_distance<.86f) return;
    s->step_distance-=.86f;
    const char *cue=s->story.lower ?
        (s->right_foot ? "/Game/Bacchus/Audio/SE/Footstep_Toilet_R" : "/Game/Bacchus/Audio/SE/Footstep_Toilet_L") :
        (s->right_foot ? "/Game/Bacchus/Audio/SE/Footstep_Bar_R" : "/Game/Bacchus/Audio/SE/Footstep_Bar_L");
    audio_play_named(cue,AUDIO_EFFECT);
    s->right_foot=!s->right_foot;
}

static bool story_input(App *s,unsigned dt,u32 keys)
{
    StoryFlow *flow=&s->story;
    Walker before=s->hub.player;
    if (flow->state==FLOW_DOOR) {
        s->art_advance=(keys&(KEY_A|KEY_B))!=0;
        return true;
    }
    if ((flow->opening && flow->control) || (flow->state==FLOW_SEARCH && !(keys&(KEY_A|KEY_Y)))) {
        unsigned held=hidKeysHeld(), step=dt>100 ? 100 : dt;
        if (!(held&KEY_R) || (keys&KEY_R)) s->hub.wait_for_r_release=false;
        if (s->hub.wait_for_r_release) held&=~KEY_R;
        circlePosition pad;
        hidCircleRead(&pad);
        float forward=(pad.dy>20 || pad.dy< -20) ? pad.dy/150.f : 0;
        float right=(pad.dx>20 || pad.dx< -20) ? pad.dx/150.f : 0;
        /* hidScanInput already updates IRRST on New 3DS. Leave other
         * systems and unavailable services on the original D-pad controls. */
        circlePosition look={0};
        if (irrstSharedMem) hidCstickRead(&look);
        float yaw=lounge_look_axis(look.dx,held&KEY_DLEFT,held&KEY_DRIGHT)*.002f*step;
        float pitch=lounge_look_axis(look.dy,held&KEY_DDOWN,held&KEY_DUP)*.0015f*step;
#ifdef PGSD_BATTLE_TOUCH
        yaw+=s->drag_x*.009f;
        pitch-=s->drag_y*.007f;
#endif
#ifdef PGSD_LOCALE
        static const float factor[]={.7f,1.f,1.3f};
        const Preferences *prefs=&s->menu.prefs;
        forward*=factor[prefs->speed]; right*=factor[prefs->speed];
        yaw*=factor[prefs->sensitivity];
        pitch*=factor[prefs->sensitivity]*(prefs->invert ? -1 : 1);
#endif
        if (!flow->opening) {
            if (flow->save.inspected&IN_FAM_ROOM)
                lounge_room_move(&s->hub.player,forward,right,yaw,pitch,step);
            else lounge_search_move(&s->hub.player,flow->lower,forward,right,yaw,pitch,step);
            footsteps(s,before);
            s->art_advance=false;
            return true;
        }
        lounge_entry_move(&s->hub.player,forward,right,yaw,pitch,step);
        footsteps(s,before);
        bool near=lounge_entry_stool(&s->hub.player);
        if (near!=s->near_stool) debug_log("PGSD story stool=%d\n",near);
        s->near_stool=near;
        if (near && (keys&KEY_A)) story_interact(flow);
        s->art_advance=false;
        return true;
    }
    if (flow->single && original_events_waiting_glass()) {
        if ((keys&KEY_A) && original_events_select_glass())
            original_presentation_apply(PRESENT_PLAYER,0,(float[8]){1,0,1},"40283d058ebd4b7b");
        s->art_advance=false;
        return true;
    }
    if (flow->state==FLOW_SEARCH) {
        s->art_advance=false;
        if (keys&KEY_A) {
#ifdef PGSD_BATTLE_TOUCH
            if (s->book.target>=0 && can_find(s)) { book_open(s);return true; }
#endif
            if (flow->save.inspected&IN_FAM_ROOM) return true;
            bool fixed=original_outlines_fixed();
            unsigned spot;
            int slot=soul_target(s,&spot);
            if (slot>=0) {
                if (story_soul_offer(flow,slot,spot))
                    audio_play_named("/Game/Bacchus/Audio/SE/Soul_Interact",AUDIO_EFFECT);
            } else if (original_outlines_inspect())
                story_inspect(flow,original_outlines_inspected(),fixed);
            else if (flow->lower ? lounge_lose_door(&s->hub.player) :
                     flow->interactive_cards && (flow->save.flags&EVENT_FAM_IN_ROOM) ?
                                   lounge_fam_door(&s->hub.player) :
                                   search_stool(s))
                story_interact(flow);
        } else if (keys&KEY_Y) {
            if (flow->save.inspected&IN_FAM_ROOM) s->hub.player=(Walker){-3.2f,-.85f,-1.57079633f,-.2173f};
            else lounge_warp(&s->hub.player,SPOT_TABLE);
        }
        return true;
    }
    if (!story_can_play(flow)) {
        if (s->round.phase==ROUND_REVEAL) s->phase_ms+=dt;
        return true;
    }
    s->art_advance=false;
    if (flow->state==FLOW_DISCARD) return true;
    if (flow->cards.drawing) {
        if ((keys&KEY_A) || flow->now-flow->cards.draw_started>=DRAW_END_MS)
            effect(s,round_key(&s->round,ROUND_A));
        return true;
    }
    if (s->round.phase==ROUND_PICK && (s->status_check || (keys&(KEY_L|KEY_X))))
        return false; // Let the status modal handle these before committing a trick or cup.
    if (flow->state==FLOW_TRICKS) return true;
    if (s->round.phase==ROUND_PICK && (keys&KEY_Y)) {
        audio_play(SFX_DENY);
        return true;
    }
    if (s->round.phase==ROUND_PICK && flow->cards.twice) {
        Round *r=&s->round;
        if (keys&(KEY_LEFT|KEY_RIGHT)) {
            RoundKey key=keys&KEY_LEFT ? ROUND_LEFT : ROUND_RIGHT;
            RoundAction move=round_key(r,key);
            if (flow->cards.taken&(1u<<r->focus)) move=round_key(r,key);
            effect(s,move);
        } else if ((keys&KEY_A) && story_pick_double(flow,r->focus) && flow->state==FLOW_PICKED) {
            report(r,ROUND_LOCK);
            s->phase_ms=0;
        }
        return true;
    }
    if (s->round.phase==ROUND_GROUP) {
        if (keys&(KEY_LEFT|KEY_RIGHT|KEY_X)) {
            if (!(keys&KEY_X)) audio_play_named("/Game/Bacchus/Audio/SE/FocusHand",AUDIO_EFFECT);
            flow->focus_left=(keys&(KEY_LEFT|KEY_X))!=0;
            flow->focus_started=flow->now;
        }
        if ((keys&KEY_X) || ((keys&KEY_A) && flow->focus_left)) {
            if (flow->save.coins<story_reroll_cost(flow)) {
                audio_play(SFX_DENY);
                return true;
            }
            /* Keep the prototype's counter out of the story wallet. */
            s->round.coins=1;
            RoundAction action=round_key(&s->round,ROUND_X);
            if (action==ROUND_NONE) audio_play(SFX_DENY);
            else effect(s,action);
        } else if (keys&KEY_A) story_confirm_bottles(flow);
        return true;
    }
    return false;
}

static void update_story(App *s,unsigned ms)
{
    StoryFlow *flow=&s->story;
    FlowState before=flow->state;
    unsigned hand=flow->hand;
    bool reroll=flow->reroll_pending;
    unsigned shuffle=flow->shuffle_started;
    KeyView previous_key_view=story_key_view(flow);
    story_tick(flow,ms,s->art_advance);
    if (previous_key_view==KEY_VIEW_NONE && story_key_view(flow)!=KEY_VIEW_NONE) {
        /* AfterInteractGlass restores the bar without rerolling this visit. */
        lounge_warp(&s->hub.player,SPOT_TABLE);
        s->hub.last=SPOT_TABLE;
    }
    if (reroll && !flow->reroll_pending) deal_story(flow);
    if (shuffle!=flow->shuffle_started) original_cups_shuffle(flow->now);
    if (hand==HAND_YES && flow->hand==HAND_NONE && s->round.phase==ROUND_PICK) {
        report(&s->round,ROUND_ACCEPT);
        s->phase_ms=0;
    }
    if (before!=FLOW_PICKED && flow->state==FLOW_PICKED) {
        report(&s->round,ROUND_LOCK);
        s->phase_ms=0;
    }
    if (before!=FLOW_JUDGE && flow->state==FLOW_JUDGE) {
        const Round *r=&s->round;
        report(r,ROUND_SETTLE);
        s->phase_ms=0;
        if (r->phase==ROUND_OVER && r->player_heat<r->player_limit) audio_play(SFX_WIN);
        else if (r->phase==ROUND_OVER && r->cpu_heat<r->cpu_limit) audio_play(SFX_LOSS);
    }
    if (flow->state==FLOW_DONE || flow->state==FLOW_ERROR) {
        if (flow->state==FLOW_ERROR)
            debug_log("PGSD story interrupted %.120s\n",original_events_error());
        return_to_title(s);
        return;
    }
    if (flow->deal_revision!=s->handled_deal) {
        s->handled_deal=flow->deal_revision;
        deal_story(flow);
        s->phase_ms=0;
        report(&s->round,ROUND_NONE);
    }
    if (flow->search_revision!=s->handled_search) {
        s->handled_search=flow->search_revision;
        lounge_warp(&s->hub.player,SPOT_TABLE);
        s->hub.last=SPOT_TABLE;
        unsigned wins=flow->save.level<=2 ? flow->save.level_wins : 0;
        original_outlines_begin(flow->save.seed,!flow->lower,wins);
        if (flow->interactive_cards)
            original_outlines_offers(flow->save.seed,story_soul_count(flow),flow->lower);
        original_outlines_restore(flow->save.inspected);
#ifdef PGSD_BATTLE_TOUCH
        visit_notebook(s);
#endif
    }
    s->time_ms=flow->now;
    s->hub.mode=flow->table ? MATCH : HALL;
}
#endif

#ifdef PGSD_BATTLE_TOUCH
/* Ownership stays with the same LCD through Wait, Yes, No and the
 * challenge payout. Only the VM decides when a press can be accepted. */
static bool lower_battle(const App *s)
{
    if (!lower || s->frontend || s->hub.mode!=MATCH || s->story.state==FLOW_NONE ||
        s->story.single || s->story.preview || s->story.glasses_hidden ||
        (s->round.phase!=ROUND_PICK && s->round.phase!=ROUND_GROUP)) return false;
    const OriginalPresentationState *p=original_presentation_state();
    return p->world_visible && !p->fullscreen_visible && !p->comic_mode && !*p->image;
}

static bool soul_panel(const App *s)
{
    unsigned spot;
    FlowState state=s->story.state;
    return lower && !s->paused && !s->frontend && !entry_pending() &&
           (state==FLOW_GROWTH || state==FLOW_SOUL || state==FLOW_SOUL_GAIN || state==FLOW_SOUL_RESULT ||
            soul_target(s,&spot)>=0 || (state==FLOW_SEARCH && !s->story.lower &&
            (s->story.save.flags&EVENT_FAM_IN_ROOM) && lounge_fam_door(&s->hub.player)));
}

static bool stool_panel(const App *s)
{
    const StoryFlow *flow=&s->story;
    if (!lower || s->paused || s->frontend || entry_pending() || !flow->control ||
        flow->table || original_events_choice_count() || original_events_needs_advance()) return false;
    if (flow->opening) return s->near_stool;
    /* A focused search object has priority over the stool on physical A. */
    return flow->state==FLOW_SEARCH && !original_outlines_focused() && search_stool(s);
}

static bool can_touch_battle(const App *s)
{
    return lower_battle(s) && !entry_pending() && !s->paused && story_can_play(&s->story) &&
           !original_events_choice_count() && !original_events_needs_advance();
}

/* Input and drawing use the same owner. A dialog always masks its parent,
 * including while the stylus is held across a script transition. */
static MenuPanel menu_panel(const App *s)
{
    if (!lower) return PANEL_NONE;
    if (s->frontend==1) return PANEL_INTRO;
    if (s->frontend && s->story.state==FLOW_TITLE) return PANEL_TITLE_SCRIPT;
    if (s->frontend || s->paused) {
        if (s->menu.page==MENU_VOLUME) return PANEL_SOUND;
        if (s->menu.page==MENU_TRICKS) return PANEL_NONE;
        if (s->menu.page!=MENU_ROOT) return PANEL_CONFIRM;
        if (s->challenge_menu) return s->challenge_menu==1 ? PANEL_CHALLENGE : PANEL_OVERWRITE;
        return s->frontend ? PANEL_TITLE : PANEL_PAUSE;
    }
    if (s->story.item_receipt) return PANEL_ITEM;
    if (original_events_choice_count()) return PANEL_OPTIONS;
    if (original_presentation_state()->comic_allow_skip && !s->story.credits_duration)
        return PANEL_COMIC;
    if (s->story.state==FLOW_DOOR || s->story.credits_duration) return PANEL_DOOR;
    if (original_events_needs_advance() && s->story.state!=FLOW_SOUL_GAIN)
        return PANEL_DIALOGUE;
    if (s->story.single && original_events_waiting_glass()) return PANEL_GLASS;
    if (entry_pending() || !s->story.control || s->story.table) return PANEL_NONE;
    if (!s->story.opening && s->story.state!=FLOW_SEARCH) return PANEL_NONE;
    if (s->book.mode) return PANEL_NONE;
    if (s->book.target>=0) return PANEL_INSPECT;
    if (s->story.save.inspected&IN_FAM_ROOM) return PANEL_WALK;
    if (soul_panel(s)) return PANEL_NONE;
    if (stool_panel(s)) return PANEL_TALK;
    if (s->story.state==FLOW_SEARCH && (original_outlines_focused() ||
        (s->story.lower && lounge_lose_door(&s->hub.player)))) return PANEL_INSPECT;
    return PANEL_WALK;
}

/* A live match can be waiting for a script, a drink, or the next deal.
 * Only pick and rule inputs own a separate upper-screen status view. */
static bool can_wait_hand(const App *s)
{
    const StoryFlow *f=&s->story;
    if (!lower || s->frontend || s->paused || s->hub.mode!=MATCH || !f->table ||
        f->single || f->preview || entry_pending() || menu_panel(s)!=PANEL_NONE) return false;
    switch (f->state) {
    case FLOW_START: case FLOW_PLAY: case FLOW_DISCARD: case FLOW_SHUFFLE:
    case FLOW_TRICKS: case FLOW_TRICK_END: case FLOW_TRICK_MOVIE: case FLOW_TRICK_REACTION:
    case FLOW_COIN_SPIN: case FLOW_COIN_RESULT: case FLOW_FIRST_PICK: case FLOW_PICKED:
    case FLOW_WAIT_CHEER: case FLOW_FAM_FIRST: case FLOW_FAM_SECOND: case FLOW_CHEERS:
    case FLOW_TO_DRINK: case FLOW_DRINK: case FLOW_JUDGE:
    case FLOW_RULE_ACCEPT: case FLOW_RULE_YES: case FLOW_RULE_CUT:
        return true;
    default:
        return false;
    }
}

static void stop_gyro(App *s)
{
    /* Keep ownership on failure so cleanup can retry without a second enable. */
    if (s->gyro_on && R_SUCCEEDED(HIDUSER_DisableGyroscope())) s->gyro_on=false;
    s->motion=(ViewMotion){0};
}

static void view_input(App *s,unsigned keys,unsigned ms)
{
    const StoryFlow *f=&s->story;
    bool free_view=lower && !s->frontend && !s->paused && !s->book.mode && !entry_pending() &&
                   f->control && !f->table && (f->opening || f->state==FLOW_SEARCH);
    MenuPanel panel=free_view ? menu_panel(s) : PANEL_NONE;
    bool walk=free_view && (panel==PANEL_WALK || panel==PANEL_INSPECT || panel==PANEL_TALK ||
                            (panel==PANEL_NONE && soul_panel(s)));
    s->drag_x=s->drag_y=0;
    if (!walk || !(hidKeysHeld()&KEY_TOUCH)) s->dragging_view=false;
    else {
        touchPosition p;
        hidTouchRead(&p);
        if (keys&KEY_TOUCH) {
            // Reserve the menu and the interaction strip on contact only.
            s->dragging_view=!(p.px<48 && p.py<35) &&
                (panel==PANEL_WALK || p.py<170 || p.py>=220 || p.px<40 || p.px>=280);
        } else if (s->dragging_view) {
            s->drag_x=(int)p.px-s->pen_x;
            s->drag_y=(int)p.py-s->pen_y;
        }
        s->pen_x=p.px;s->pen_y=p.py;
    }

    bool battle=!s->status_check && !f->cards.drawing && can_touch_battle(s);
    bool active=walk || battle;
#ifdef PGSD_LOCALE
    active=active && s->menu.prefs.effects;
#endif
    if (!active || s->gyro_failed) {
        stop_gyro(s);
        return;
    }
    if (!s->gyro_on) {
        s->gyro_on=R_SUCCEEDED(HIDUSER_EnableGyroscope());
        s->gyro_failed=!s->gyro_on;
        float coeff=0;
        if (s->gyro_on && R_SUCCEEDED(HIDUSER_GetGyroscopeRawToDpsCoefficient(&coeff)) && coeff>0)
            s->gyro_scale=coeff>1.f ? 1.f/coeff : coeff;
        else s->gyro_scale=1.f/14.375f;
        return;
    }
    angularRate rate={0};
    hidGyroRead(&rate);
    view_motion_step(&s->motion,rate.z*s->gyro_scale,rate.y*s->gyro_scale,battle,ms);
}

static unsigned touch_input(App *s,unsigned keys)
{
    bool held=(hidKeysHeld()&KEY_L)!=0;
    if (!(keys&KEY_START) && (held || s->touch.wait_status)) {
        bool wait=held && can_wait_hand(s) && (s->round.phase!=ROUND_PICK || !can_touch_battle(s));
        if (battle_wait_input(&s->touch,&s->story,keys,wait)) {
            if (wait || !held) return 0;
            keys=KEY_L; // Carry the hold into the picker or proposal without a pending action.
        }
    }
    if (!s->paused && story_fam_active(&s->story))
        return battle_fam_input(&s->touch,&s->story,keys);
    if (!s->paused && s->story.state==FLOW_TRICK_MOVIE)
        return battle_movie_input(&s->touch,&s->story,keys);
    if (!s->paused && s->story.state==FLOW_COIN_SPIN) {
        if (keys&KEY_TOUCH) {
            touchPosition p;
            hidTouchRead(&p);
            if (p.px>=78 && p.px<=242 && p.py>=30 && p.py<=226) keys|=KEY_A;
        }
        return keys&~KEY_TOUCH;
    }
    MenuPanel panel=menu_panel(s);
#ifdef PGSD_LOCALE
    bool handled;
    unsigned input=settings_touch(s,panel,keys,&handled);
    if (handled) return input;
#endif
    if (panel!=PANEL_NONE) {
        battle_touch_reset(&s->touch);
        unsigned *focus=NULL;
        switch (panel) {
        case PANEL_TITLE:focus=&s->title_focus;break;
        case PANEL_PAUSE:focus=&s->menu.row;break;
        case PANEL_SOUND:case PANEL_CONFIRM:focus=&s->menu.focus;break;
        case PANEL_OVERWRITE:case PANEL_CHALLENGE:focus=&s->challenge_choice;break;
        case PANEL_OPTIONS:focus=&s->art_choice;break;
        default:break;
        }
        int level;
        unsigned result=menu_touch_input(&s->menu_touch,panel,original_events_choice_count(),
                                         focus,keys,&level);
        if (level>=0 && panel==PANEL_SOUND && s->menu.focus<4) {
            unsigned row=s->menu.focus;
            if (s->menu.volume[row]!=(unsigned)level || (!row && s->muted)) {
                s->menu.volume[row]=level;
                if (!row) s->muted=false;
                apply_volume(s);
                if (keys&KEY_TOUCH)
                    audio_play_named("/Game/Bacchus/Audio/SE/MoveSlider",AUDIO_EFFECT);
            }
        }
        return result;
    }
    s->menu_touch=(MenuTouch){0};
    if (soul_panel(s)) {
        unsigned before=s->story.save.inspected;
        keys=battle_soul_input(&s->touch,&s->story,keys);
        if (before!=s->story.save.inspected) original_outlines_restore(s->story.save.inspected);
        return keys;
    }
    if (!s->paused && s->story.cards.drawing && (keys&KEY_TOUCH))
        return (keys&~KEY_TOUCH)|KEY_A;
    if (can_touch_battle(s))
        return battle_touch_input(&s->touch,&s->story,s->status_check,keys);
    if (lower && s->paused && !s->frontend && s->menu.page==MENU_TRICKS)
        return battle_album_input(&s->touch,&s->menu,keys);
    battle_touch_reset(&s->touch);
    return keys&~KEY_TOUCH;
}
#endif

static void update(App *s, unsigned dt)
{
    Round *r = &s->round;
    hidScanInput();
    u32 keys = hidKeysDown();
#ifdef PGSD_FULL
    s->line_ms=s->line_ms>dt ? s->line_ms-dt : 0;
    if (s->exiting) {
        s->exit_ms+=dt;
        audio_set_bus_volume(AUDIO_MUSIC,s->exit_ms>=300 ? 0.f : 1.f-s->exit_ms/300.f);
        if (s->exit_ms>=s->line.ms+1250) s->quit=true;
        return;
    }
#endif
#ifdef PGSD_BATTLE_TOUCH
    view_input(s,keys,dt);
    s->story.interactive_cards=lower!=NULL;
    if (s->book.mode && !s->paused && !s->frontend) {
        s->art_advance=false;
        book_input(s,keys);
        return;
    }
    if (gallery.active) {
        if (keys&KEY_Y) toggle_audio(s);
        gallery_update(keys,dt);
        return;
    }
    keys=touch_input(s,keys);
    if (s->status_check && ((keys&KEY_START) || !can_touch_battle(s))) {
        s->status_check=false;
        s->touch.holding=false;
        debug_log("PGSD status_check=0\n");
    }
#endif
#ifdef PGSD_FULL
    s->art_advance=(keys&KEY_A)!=0;
    if (s->frontend) {
        s->frontend_ms+=dt;
        if ((keys&KEY_Y) && s->menu.page!=MENU_VOLUME) toggle_audio(s);
        if (s->frontend==1) {
            if (s->frontend_ms>=40542 || (keys&(KEY_A|KEY_B))) {
                s->frontend=2; s->frontend_ms=0;
            }
        } else if (s->story.state==FLOW_TITLE) {
            if (!original_events_main_busy()) {
                entry_start(s->story.challenge ? 2 : s->story.fresh ? 0 : 1);
                s->hub.wait_for_r_release=(hidKeysHeld()&KEY_R)!=0;
                lounge_warp(&s->hub.player,SPOT_TABLE);
                s->frontend=0;s->frontend_ms=0;
                s->art_advance=false;
            }
#ifdef PGSD_LOCALE
        } else if (s->menu.about) {
            if (keys&(KEY_A|KEY_B|KEY_SELECT|KEY_START)) {
                s->menu.about=false;
                audio_play(SFX_CANCEL);
            }
        } else if (s->menu.page==MENU_ROOT && !s->challenge_menu && (keys&KEY_SELECT)) {
            s->menu.about=true;
            s->line_ms=0;
            audio_play(SFX_CONFIRM);
#endif
        } else if (s->menu.page==MENU_VOLUME) {
            sound_input(s,keys);
        } else if (s->menu.page==MENU_TITLE_QUIT) {
            confirm_input(s,keys);
        } else if (s->challenge_menu) {
            challenge_menu(s,keys);
        } else {
            unsigned count=5;
#ifdef PGSD_BATTLE_TOUCH
            if (lower) count=6;
#endif
            navigate(&s->title_focus,count,keys);
            if (keys&(KEY_A|KEY_B)) {
                if (keys&KEY_B) return;
                menu_silence(s);
                if (s->title_focus<2) {
                    story_title(&s->story,&s->round,SAVE_DIR,s->title_focus==0,false);
                    s->art_advance=false;
                } else if (s->title_focus==2) {
                    StorySave record;
                    s->challenge_hard=(hidKeysHeld()&KEY_L)!=0;
                    if (story_challenge_load(&record,SAVE_DIR) && record.stage!=STORY_OVER) {
                        s->challenge_menu=1;
                        s->challenge_choice=0;
                        s->challenge_round=record.level_wins+1;
                    } else launch_challenge(s,true);
                } else if (s->title_focus==3) open_sound(s);
#ifdef PGSD_BATTLE_TOUCH
                else if (lower && s->title_focus==4) gallery_open();
#endif
                else open_confirmation(&s->menu,MENU_TITLE_QUIT);
            } else if (keys&KEY_X) open_sound(s);
            else if (keys&KEY_START) begin_exit(s);
        }
        return;
    }
    if (!s->paused && s->story.state==FLOW_TRICK_MOVIE && !(keys&KEY_START) &&
        (keys&(KEY_A|KEY_B))) {
        bool cancel=(keys&KEY_B)!=0;
        s->art_advance=false;
        if (!story_movie_action(&s->story,cancel)) audio_play(SFX_DENY);
        else audio_play(cancel ? SFX_CANCEL : SFX_CONFIRM);
#ifdef PGSD_BATTLE_TOUCH
        battle_touch_reset(&s->touch);
#endif
        return;
    }
    if (!s->paused && (keys&KEY_B) && original_events_skip_comic()) {
        s->art_advance=false;
        return;
    }
    unsigned choices=original_events_choice_count();
    if (!s->paused && choices && !(keys&KEY_START)) {
        s->art_advance=false;
        s->art_choice%=choices;
        navigate(&s->art_choice,choices,keys);
        if ((keys&KEY_A) && original_events_choose(s->art_choice)) s->art_choice=0;
        s->time_ms+=dt;
        return;
    }
    if (!s->paused && original_events_needs_advance() && s->art_advance) {
        s->time_ms+=dt;
        return;
    }
#endif
    if (keys & KEY_START) {
#ifdef PGSD_FULL
        if (s->paused && s->menu.page==MENU_VOLUME) sound_input(s,KEY_START);
#endif
        toggle_pause(s);
        return;
    }
    if (s->paused) {
#ifdef PGSD_FULL
        s->art_advance=false;
#endif
        handle_menu(s,keys); return;
    }
    if (keys & KEY_SELECT) toggle_audio(s);

    s->time_ms += dt;
#ifdef PGSD_FULL
    if (s->story.state!=FLOW_NONE && story_input(s,dt,keys)) return;
    if (s->hub.mode==MATCH && r->phase==ROUND_PICK) {
        const u32 status_keys=KEY_X | (s->story.state==FLOW_NONE ? 0 : KEY_L);
        if (s->status_check || (keys&status_keys)) {
            if (keys&(status_keys|KEY_B|KEY_A)) {
                s->status_check=!s->status_check;
                debug_log("PGSD status_check=%d\n",s->status_check);
            }
            s->art_advance=false;
            return;
        }
    }
#endif
    if (s->hub.mode != MATCH) {
#ifdef PGSD_FULL
        if (s->hub.mode==HALL && (keys&KEY_A) && !original_events_busy() &&
            original_outlines_inspect()) {
            s->art_advance=false;
            return;
        }
#endif
        hub_update(&s->hub,dt,keys,false,0,0);
#ifdef PGSD_FULL
        /* No matching original shop widget. Never accept purchases in a
         * hidden prototype menu. Its shortcut opens WB_GameMenu here. */
        if (s->hub.mode==WORKSHOP) { s->hub.mode=HALL;toggle_pause(s);return; }
#endif
        if (s->hub.mode == MATCH) {
            if (!s->hub.suspended) {
                round_init(r,r->rng);
                apply_perks(s);
#ifdef PGSD_FULL
                original_drinks_deal(r);
#endif
                report(r,ROUND_NONE);
                s->phase_ms = 0;
#ifdef PGSD_FULL
                art_action(s,ROUND_NONE);
#endif
            }
            s->hub.suspended = false;
        }
        return;
    }
    bool back = (r->phase == ROUND_GROUP && (keys & KEY_B)) ||
                (r->phase == ROUND_OVER && (keys & KEY_X));
    bool leave=(keys & KEY_L) || back;
#ifdef PGSD_FULL
    if (s->story.state!=FLOW_NONE) leave=false;
#endif
    if (leave) {
#ifdef PGSD_FULL
        original_events_leave_match();
        s->hub.wait_for_l_release=(keys & KEY_L)!=0;
#endif
        hub_return(&s->hub,r->phase == ROUND_OVER);
        return;
    }
    s->phase_ms += dt;
    // A timeout owns this update. A late skip cannot advance the next deal.
    RoundAction a = round_tick(r,dt);
    if (a != ROUND_NONE) {
        effect(s,a);
        return;
    }
    const u32 buttons[] = {KEY_LEFT, KEY_RIGHT, KEY_A, KEY_B, KEY_X, KEY_Y};
    for (unsigned i=0; i<sizeof buttons/sizeof *buttons; i++) {
        if (!(keys & buttons[i])) continue;
        a = round_key(r, (RoundKey)i);
        if (a == ROUND_NONE && (buttons[i] & (KEY_B | KEY_Y | KEY_X))) audio_play(SFX_DENY);
        effect(s,a);
        return;
    }
}

static bool resumed;
static void lifecycle(APT_HookType event,void *data)
{
#ifdef PGSD_BATTLE_TOUCH
    /* HOME may close us without a restore. Release before APT hands over. */
    if (event == APTHOOK_ONSUSPEND || event == APTHOOK_ONSLEEP) stop_gyro(data);
#else
    (void)data;
#endif
    if (event == APTHOOK_ONRESTORE || event == APTHOOK_ONWAKEUP) resumed = true;
}

/* Single-screen fallback for builds or hardware without a lower target. */
static void blank_lower_lcd(void)
{
    gfxSetDoubleBuffering(GFX_BOTTOM,false);
    u16 w,h;
    u8 *pixels=gfxGetFramebuffer(GFX_BOTTOM,GFX_LEFT,&w,&h);
    memset(pixels,0,(size_t)w*h*3); /* gfxInitDefault uses BGR8. */
    gfxFlushBuffers();
    gfxScreenSwapBuffers(GFX_BOTTOM,false);
}

#ifdef PGSD_FULL
static void title_menu(const App *s)
{
    original_hud_title(s->title_focus,&s->menu,s->muted);
    if (s->challenge_menu)
        original_hud_challenge(s->challenge_menu,s->challenge_choice,s->challenge_round);
#ifdef PGSD_BATTLE_TOUCH
    if (lower && s->challenge_menu==1) battle_challenge_back();
#endif
}
#endif

#ifdef PGSD_DUAL_MENU
static bool lower_dirty;
#ifdef PGSD_BATTLE_TOUCH
static unsigned walk_cache;
#endif

static void lower_init(C3D_RenderTarget *top)
{
    /* Same LCD format as the upper target. A flat menu needs no depth surface. */
    lower=C3D_RenderTargetCreate(240,320,GPU_RB_RGBA8,-1);
    if (!lower) {
        debug_log("PGSD lower=0 fallback=upper\n");
        return;
    }
    gfxSetDoubleBuffering(GFX_BOTTOM,true);
    C3D_RenderTargetSetOutput(lower,GFX_BOTTOM,GFX_LEFT,top->transferFlags);
    original_hud_use_lower_menu();
    lower_dirty=true;
    debug_log("PGSD lower=1 dim=140 vram=%lu\n",(unsigned long)vramSpaceFree());
}

static void lower_draw(App *s)
{
    /* Once a title action starts, the script owns the upper picture and
     * the lower screen is cleared before the first 3D frame. */
    bool title=s->frontend==2 && s->story.state!=FLOW_TITLE;
    bool active=title || (!s->frontend && s->paused);
    bool play=false,soul=false,walk=false,choices=false,book=false;
#ifdef PGSD_BATTLE_TOUCH
    MenuPanel panel=menu_panel(s);
    choices=panel==PANEL_OPTIONS;
    walk=panel==PANEL_WALK || panel==PANEL_TALK || panel==PANEL_INSPECT;
    book=s->book.mode && !active;
    soul=!book && panel==PANEL_NONE && soul_panel(s);
    bool down=s->menu_touch.active && s->menu_touch.owner==panel;
    /* Static exploration controls only need a new LCD transfer on change. */
    unsigned stamp=walk ? panel*3u+(down ? (s->menu_touch.down ? 2u : 1u) : 0u) : 0;
    if (stamp && stamp==walk_cache) return;
    walk_cache=stamp;
    bool input=can_touch_battle(s);
    bool payout=s->story.state==FLOW_SHUFFLE && s->story.challenge && s->story.coin_delta &&
                s->story.now-s->story.coin_started<900;
    bool coin=s->story.state==FLOW_COIN_SPIN || s->story.state==FLOW_COIN_RESULT;
    bool movie=s->story.state==FLOW_TRICK_MOVIE;
    bool fam=story_fam_active(&s->story);
    bool wait_hand=s->touch.wait_status && can_wait_hand(s);
    play=wait_hand || panel==PANEL_COMIC || panel==PANEL_ITEM || input || (!active && (fam || movie || coin || s->story.cards.drawing || s->story.state==FLOW_FIRST_PICK ||
               (lower_battle(s) && !entry_pending() && (s->story.hand || payout))));
    if (!wait_hand && !input && !soul && !fam && !movie && !s->paused) battle_touch_reset(&s->touch);
#endif
    if (!active && !play && !soul && !walk && !choices && !book && !lower_dirty) return;
    C2D_Flush();
    C3D_RenderTargetClear(lower,C3D_CLEAR_COLOR,0x000000ff,0);
    C2D_SceneBegin(lower);
    C3D_DepthTest(false,GPU_ALWAYS,GPU_WRITE_COLOR);
    if (title) {
        /* The lower LCD owns title navigation. */
        media_draw(MEDIA_PLAYER,(320-240*16.f/9)*.5f,0,240*16.f/9,240);
        C2D_DrawRectSolid(0,0,0,320,240,C2D_Color32(10,2,10,144));
#ifdef PGSD_BATTLE_TOUCH
        if (gallery.active) gallery_lower();
        else
#endif
        title_menu(s);
    } else if (active) {
#ifdef PGSD_BATTLE_TOUCH
        if (s->menu.page==MENU_TRICKS) battle_album_draw(&s->menu,&s->story);
        else
#endif
        original_hud_pause(&s->menu,&s->story,s->muted);
    }
#ifdef PGSD_BATTLE_TOUCH
    else if (panel==PANEL_ITEM) original_hud_item(&s->story,down);
    else if (panel==PANEL_COMIC) {
        original_ui_draw(down && s->menu_touch.down ? "button.focus" : "button.normal",207,190,105,36,false);
        ui_fit("B  跳过",273,207,76,14,down && s->menu_touch.down ? 0xffffffff : 0xff281b21);
    }
    else if (book) book_lower(s);
    else if (soul) {
        unsigned spot;
        bool door=s->story.state==FLOW_SEARCH && soul_target(s,&spot)<0;
        battle_soul_draw(&s->touch,&s->story,door);
    }
    else if (choices || walk) {
        bool menu_down=down && s->menu_touch.down==TOUCH_OPEN_MENU;
        original_ui_draw("pause",9,menu_down ? 11 : 9,30,18,true);
        if (choices) menu_draw_choices(s->art_choice,original_events_choice_count());
        else if (panel!=PANEL_WALK)
            battle_interact_draw(panel==PANEL_INSPECT,down && s->menu_touch.down==0);
    }
    else if (wait_hand) battle_status_hand(&s->touch,&s->story);
    else if (fam) battle_fam_draw(&s->touch,&s->story);
    else if (movie) battle_movie_draw(&s->touch,&s->story);
    else if (coin) battle_coin_draw(&s->story);
    else if (s->story.cards.drawing) battle_draw_cards(&s->story);
    else if (play) battle_touch_draw(&s->touch,&s->story,s->status_check,input);
#endif
    lower_dirty=active || play || soul || walk || choices || book;
}
#endif

#ifdef PGSD_FULL
/* Completed frames, separated by mode and eye count. Keep only counters
 * while playing. The existing entry log gets one append on menu exit. */
typedef struct {
    u64 total,window,worst;
    unsigned frames,in_window,min_fps,slow,wait,work,phase;
    unsigned cabinet_frames,cabinet_full,cabinet_sent,cabinet_tris;
    u64 cabinet_ticks;
} FrameTotals;
static FrameTotals timings[2][2];

static void record_pacing(bool battle,bool stereo,unsigned phase,u64 wait,u64 work)
{
    FrameTotals *p=&timings[battle][stereo];
    u64 ticks=wait+work;
    unsigned full,sent;
    unsigned cabinet=original_scene_cabinet(&full,&sent);
    if (cabinet) {
        ++p->cabinet_frames;
        p->cabinet_ticks+=ticks;
        if (sent>p->cabinet_sent) {
            p->cabinet_full=full;p->cabinet_sent=sent;p->cabinet_tris=cabinet;
        }
    }
    ++p->frames;
    p->total+=ticks;
    if (ticks*20>=SYSCLOCK_ARM11) ++p->slow;
    if (ticks>p->worst) {
        p->worst=ticks;
        p->wait=(unsigned)(wait*1000/SYSCLOCK_ARM11);
        p->work=(unsigned)(work*1000/SYSCLOCK_ARM11);
        p->phase=phase;
    }
    ++p->in_window;
    p->window+=ticks;
    if (p->window>=SYSCLOCK_ARM11) {
        unsigned fps=(p->in_window*(u64)SYSCLOCK_ARM11+p->window/2)/p->window;
        if (!p->min_fps || fps<p->min_fps) p->min_fps=fps;
        p->window=0;
        p->in_window=0;
    }
}

static void report_pacing(void)
{
    FILE *log=NULL;
    for (unsigned b=0;b<2;++b) for (unsigned e=0;e<2;++e) {
        FrameTotals *p=&timings[b][e];
        if (!p->total) continue;
        if (!log) log=fopen("sdmc:/3ds/PGSD_3DS/entry.log","ab");
        if (!log) return;
        fprintf(log,"perf %s eyes=%u frames=%u fps=%u min_1s=%u over50ms=%u worst_ms=%u wait_ms=%u work_ms=%u state=%u\n",
            b ? "battle" : "room",e+1,p->frames,
            (unsigned)((p->frames*(u64)SYSCLOCK_ARM11+p->total/2)/p->total),
            p->min_fps,p->slow,(unsigned)((u64)p->worst*1000/SYSCLOCK_ARM11),p->wait,p->work,p->phase);
        if (p->cabinet_ticks)
            fprintf(log,"cabinet %s eyes=%u frames=%u fps=%u peak_drawn=%u full=%u shelf=%u\n",
                b ? "battle" : "room",e+1,p->cabinet_frames,
                (unsigned)(p->cabinet_frames*(u64)SYSCLOCK_ARM11/p->cabinet_ticks),
                p->cabinet_sent,p->cabinet_full,p->cabinet_tris);
    }
    if (log) fclose(log);
}
#endif

#if defined(PGSD_FRAME_PROFILE) && defined(PGSD_FULL)
/* Guest wall time in microseconds. The worker may run during any stage.
 * Debug output only, never write to the card in the frame loop. */
static unsigned frame_us(u64 ticks)
{
    return (unsigned)(ticks*1000000/SYSCLOCK_ARM11);
}
#define STAMP(name) const u64 name=svcGetSystemTick()
#else
#define STAMP(name) ((void)0)
#endif

static void begin_overlay(C3D_RenderTarget *top)
{
    C2D_Prepare();
    C2D_SceneBegin(top);
    C3D_DepthTest(false,GPU_ALWAYS,GPU_WRITE_COLOR);
}

static void play(C3D_RenderTarget *left_eye)
{
    App s = {0};
#ifdef PGSD_FULL
    int previous_frontend=-1;
    bool was_stereo=false;
    for (unsigned i=0;i<4;++i) s.menu.volume[i]=100;
#ifndef PGSD_TEST
    s.frontend=1;
#endif
#endif
#ifdef PGSD_TEST
    const uint32_t seed = 0x50534744;
    unsigned frames = 0, slow = 0, sample_at = 1000;
#else
    const uint32_t seed = (uint32_t)(svcGetSystemTick() ^ osGetTime());
#endif
    s.round.rng = seed;
#if defined(PGSD_FULL) && !defined(PGSD_TEST)
    mkdir("sdmc:/3ds",0777);
    mkdir("sdmc:/3ds/PGSD_3DS",0777);
#ifdef PGSD_LOCALE
    settings_load(&s);
#endif
    s.hub.touch=-1;
    lounge_warp(&s.hub.player,SPOT_TABLE);
#else
    hub_init(&s.hub);
#endif
#ifdef PGSD_FULL
    original_outlines_begin(seed,false,s.hub.profile.wins);
#ifdef PGSD_TEST
    float cpu_ms=0,gpu_ms=0;
    unsigned samples=0;
#endif
#endif
    debug_log("PGSD begin seed=%lu linear=%lu vram=%lu\n",(unsigned long)seed,
             (unsigned long)linearSpaceFree(),(unsigned long)vramSpaceFree());
    aptHookCookie hook;
    aptHook(&hook,lifecycle,&s);
    u64 prev = svcGetSystemTick(), fraction = 0;
    while (aptMainLoop()) {
        u64 now = svcGetSystemTick();
        u64 ticks = now-prev;
        prev = now;
        if (resumed) {
            resumed = false;
#ifdef PGSD_FULL
            original_post_invalidate();
            now=svcGetSystemTick();
#endif
#ifdef PGSD_BATTLE_TOUCH
            battle_touch_reset(&s.touch);
            s.menu_touch=(MenuTouch){0};
            s.dragging_view=false;
            stop_gyro(&s);
            s.gyro_failed=false;
            walk_cache=0;
            s.book.press=0;
            gallery.press=0;
#endif
#ifdef PGSD_DUAL_MENU
            if (lower) lower_dirty=true;
            else
#endif
            blank_lower_lcd();
#ifdef PGSD_FULL
            if (!s.frontend && !s.paused) toggle_pause(&s);
#else
            if (!s.paused) toggle_pause(&s);
#endif
            ticks = 0;
        }
        fraction += ticks*1000;
        unsigned ms = (unsigned)(fraction/SYSCLOCK_ARM11);
        fraction %= SYSCLOCK_ARM11;
#ifdef PGSD_FULL
        /* A keypress can replace a movie texture. Drain the previous GPU
         * queue before update, not just before drawing the replacement. */
        if (!entry_frame_begin()) continue;
        const u64 start_update=svcGetSystemTick();
#endif
        update(&s,ms);
#ifdef PGSD_FULL
        if (!s.frontend && previous_frontend>0) {
            memset(timings,0,sizeof timings);
            media_stop_title();
            original_ui_release_widgets();
            entry_checkpoint("title released");
            story_enter(&s.story);
        }
        bool priming_door=s.story.state==FLOW_DOOR && !s.story.door_started;
        if (priming_door) media_commit(MEDIA_PLAYER);
        if (!s.paused && s.story.state!=FLOW_NONE) update_story(&s,ms);
        else if (!s.frontend && !s.paused) original_events_tick(ms,s.art_advance);
        if (previous_frontend!=s.frontend) {
            if (s.frontend==1) { audio_stop_bus(AUDIO_MUSIC); audio_play_movie("Logo/T_PRERENDER_OP_SC.mp4"); }
            else if (s.frontend==2) {
                audio_stop_bus(AUDIO_VOICE);
                audio_play_named("/Game/Bacchus/Audio/BGM/bgm010",AUDIO_MUSIC);
            }
            previous_frontend=s.frontend;
        }
#endif
        if (s.quit) {
#ifdef PGSD_FULL
            C3D_FrameEnd(0);
#endif
            break;
        }

#ifdef PGSD_FULL
        original_ui_begin_frame();
        original_sprites_begin_frame();
#ifdef PGSD_BATTLE_TOUCH
        /* Load the lower table before the timed idle loop starts, so its
         * initial atlas read cannot eat the first poses of the animation. */
        if (lower && !s.paused && s.story.state==FLOW_START && !s.story.single) {
            original_board_prepare();
            original_player_prepare_choice(s.story.challenge);
        }
#endif
        STAMP(start_media);
        if (s.frontend) {
            entry_movie(s.frontend,false);
            media_play(MEDIA_PLAYER,s.frontend==1 ? "Logo/T_PRERENDER_OP_SC.mp4" : "Event/T_PRERENDER_TITLE.mp4",s.frontend!=1);
            media_clock(MEDIA_PLAYER,s.frontend_ms);
            media_commit(MEDIA_PLAYER);
            entry_movie(s.frontend,media_frame(MEDIA_PLAYER)!=~0u);
        } else if (s.hub.mode==MATCH && original_presentation_state()->world_visible &&
                   media_available() && !original_events_animation_active()) {
            const Round *r=&s.round;
            const char *idle="Fam/STANDBY_A_TYPEA_20261014/T_FAM_STANDBY_A_TYPEA_01/T_FAM_STANDBY_A_TYPEA_01.mp4";
            const char *movie=r->phase==ROUND_REVEAL ? "Fam/T_FAM_CHEERS_A_TYPEA.mp4" :
                r->phase==ROUND_OVER ? (r->cpu_heat>=r->cpu_limit ? "Fam/T_FAM_RESULT_A_TYPEA_02.mp4" :
                                      "Fam/T_FAM_WIN_A_TYPEB.mp4") :
                idle;
            media_play(MEDIA_FAM,movie,r->phase!=ROUND_REVEAL && r->phase!=ROUND_OVER);
            media_clock(MEDIA_FAM,r->phase==ROUND_REVEAL || r->phase==ROUND_OVER ? s.phase_ms :
                        s.story.state==FLOW_START ? 0 : s.time_ms);
        }
        if (!s.frontend && !priming_door) media_commit(MEDIA_PLAYER);
        media_commit(MEDIA_FAM);
        STAMP(start_scene);
        entry_checkpoint("media ready");
        bool draw_world=!s.frontend && original_presentation_state()->world_visible;
        bool menu_below=false;
#ifdef PGSD_DUAL_MENU
        menu_below=lower!=NULL;
#endif
#else
        C3D_RenderTarget *top=left_eye;
        if (!C3D_FrameBegin(C3D_FRAME_SYNCDRAW)) continue;
        C2D_TargetClear(top,C2D_Color32(0x22,0x2c,0x48,255));
        C3D_FrameDrawOn(top);
        CupAnchor anchors[3];
#endif
        bool match = s.hub.mode == MATCH;
#ifdef PGSD_FULL
        bool exploring=!match && s.story.state==FLOW_SEARCH && !s.story.preview;
        const Walker *original_eye=s.hub.mode==WORKSHOP ? &s.hub.workbench : &s.hub.player;
        bool deal=match && !s.story.single && !s.story.glasses_hidden;
        bool game_deal=deal && s.story.state!=FLOW_NONE && draw_world;
        bool shuffle=game_deal && s.story.state==FLOW_SHUFFLE;
        bool offer=game_deal && s.round.phase==ROUND_GROUP && !s.story.reroll_pending && s.story.hand;
        bool split=false,lower_pause=false,lower_choices=false,lower_icon=false;
#ifdef PGSD_BATTLE_TOUCH
        MenuPanel owner=menu_panel(&s);
        lower_icon=owner==PANEL_OPTIONS || owner==PANEL_WALK || owner==PANEL_TALK || owner==PANEL_INSPECT ||
                   (owner==PANEL_NONE && s.story.state==FLOW_SEARCH && soul_panel(&s));
        lower_choices=menu_below && original_events_choice_count();
        split=lower_battle(&s) || s.story.cards.drawing;
        lower_pause=menu_below && s.paused;
#endif
        DrinkBoard *shelf=original_drinks_board();
        if (drink_board_update(shelf,game_deal,offer,s.status_check,s.paused ? 0 : ms)) {
            audio_play_named("/Game/Bacchus/Audio/SE/RackDown",AUDIO_EFFECT);
            if (offer && s.story.challenge && s.story.bonus)
                audio_play_named("/Game/Bacchus/Audio/SE/ChallengeBonus",AUDIO_EFFECT);
        }
        /* CS_Battle_Win clears glasses before tilting the board. Its
         * lifetime is independent of the glasses until search starts. */
        bool winning=match && s.story.state==FLOW_WIN && !s.story.fate && !s.story.ending;
        bool overuse=match && s.story.state==FLOW_PLAY && s.story.glasses_hidden &&
                     original_presentation_state()->drunk_enabled;
        // Fam proposes the rule before dealing. Expose only the settled
        // score, leaving the bottle rack, cups and deal timing untouched.
        bool rule_status=false;
#ifdef PGSD_BATTLE_TOUCH
        rule_status=s.story.state==FLOW_RULE && s.touch.rule_status && !s.paused;
#endif
        bool show_score=draw_world && (deal || s.story.preview || winning || overuse || rule_status) &&
                        (!s.paused || menu_below);
        if (show_score) {
            Round score=s.story.state==FLOW_NONE ? s.round : story_board(&s.story);
            /* Keep the same close-up when this drink ends the match. */
            if (s.story.state==FLOW_JUDGE) score.phase=ROUND_RESULT;
            // The lower LCD owns the deal. Release the board camera after the tally.
            if (s.story.cards.drawing) score.phase=ROUND_PICK;
            original_board_update(&s.board,&score,s.time_ms);
            const Victory *win=&s.story.victory;
            s.board.tilt=0;
            if (s.story.state==FLOW_WIN && win->tilted) {
                unsigned age=s.story.now-win->tilt_at;
                float u=age<180 ? 1.f-age/180.f : 0.f;
                s.board.tilt=-15.f*(1.f+u*u*(4.f*u-3.f));
            }
#ifdef PGSD_BATTLE_TOUCH
            unsigned bottle=split && !s.paused && can_touch_battle(&s) ?
                            battle_board_drink(&s.touch,&s.story,s.status_check) : 0;
            original_board_bottle(&s.board,bottle,s.time_ms);
#endif
        } else s.board.close=false;
#ifdef PGSD_FRAME_PROFILE
        u64 start_sprites=start_scene,start_post=start_scene,start_overlay=start_scene;
#endif
        float slider=stereo_slider(draw_world);
        Round visual={0};
        unsigned hidden=0;
        if (draw_world) {
            if (s.story.lower) {
                const OriginalPresentationState *seq=original_presentation_state();
                original_sprites_candles(s.story.save.lives,seq->puke ? seq->puke_ms : ~0u,s.time_ms);
            }
            KeyView key_view=story_key_view(&s.story);
            bool staged_talk=s.story.state==FLOW_TALK || s.story.state==FLOW_PAINTING || key_view==KEY_VIEW_CLOSE;
            original_scene_items(story_visible_items(&s.story));
            original_scene_story_camera(s.story.opening,s.story.lower,staged_talk,key_view==KEY_VIEW_BAR);
            const Round *table=s.story.preview ? &s.story.board : &s.round;
            original_scene_prepare(match ? NULL : original_eye,match ? table : NULL,
                                   show_score ? &s.board : NULL,s.time_ms,slider,exploring,
                                   roundf(s.motion.x*2)*.5f,roundf(s.motion.y*2)*.5f);
#ifdef PGSD_BATTLE_TOUCH
            if (lower) locate_notebook(&s);
#endif
            visual=*table;
            bool picking=game_deal && s.round.phase>=ROUND_REVEAL && s.round.pick>=0 && s.round.cpu_pick>=0;
            if (game_deal && s.story.cards.taken) {
                if (visual.phase==ROUND_PICK) visual.player_mask=s.story.cards.taken;
                if (s.story.state!=FLOW_FIRST_PICK) hidden|=s.story.cards.taken;
            }
            if (picking) {
                unsigned elapsed=s.story.now-s.story.action_started;
                if ((s.story.state==FLOW_FAM_FIRST && elapsed>=375) || s.story.state==FLOW_FAM_SECOND)
                    hidden|=1u<<s.round.cpu_pick;
                if (s.story.state==FLOW_PICKED || s.story.state==FLOW_WAIT_CHEER) visual.cpu_pick=-1;
                if (s.story.state!=FLOW_PICKED || !s.round.player_mask)
                    hidden|=s.round.player_mask ? s.round.player_mask : 1u<<s.round.pick;
                if (s.round.phase!=ROUND_REVEAL || s.story.state==FLOW_DRINK || s.story.state==FLOW_TO_DRINK ||
                    (s.story.state==FLOW_CHEERS && (s.story.cards.double_cpu || elapsed>=375)))
                    hidden|=s.round.cpu_mask;
            }
            if (picking && s.round.phase>=ROUND_RESULT) hidden=7;
#ifdef PGSD_BATTLE_TOUCH
            if (split && visual.phase==ROUND_PICK)
                visual.focus=battle_cup_focus(&s.touch,&visual);
#endif
            if (shuffle || s.status_check || (game_deal && !story_can_play(&s.story))) visual.focus=-1;
            if (match && s.story.single) original_cups_single(s.time_ms);
            else original_cups_update(deal && !(game_deal && s.round.phase==ROUND_GROUP) ?
                                      &visual : NULL,s.time_ms);
            if (game_deal && s.story.state==FLOW_TRICK_REACTION && s.story.cards.played==TRICK_BREAK)
                hidden|=s.story.cards.targets;
            if (hidden) original_cups_hide(hidden);
            original_sprites_fam_visible((match || staged_talk) && original_presentation_state()->fam_visible);
            if (picking) {
                visual.phase=ROUND_PICK;
                visual.focus=-1;
            }
        }
        /* Commit clocks, audio, media, cup motion and focus once. Each eye
         * reuses those results and finishes its post passes before the next. */
        int views=slider>0 ? 2 : 1;
        SceneAA selected=AA_4X;
#ifdef PGSD_LOCALE
        selected=s.menu.prefs.aa;
#endif
        SceneAA aa=exploring ? scene_aa_level(selected,views==2) : AA_OFF;
        for (int eye=0;eye<views;++eye) {
            C3D_RenderTarget *top=eye ? right_eye : left_eye;
            C3D_RenderTarget *scene_target=draw_world ? original_post_begin(top,aa) : top;
            C2D_TargetClear(scene_target,C2D_Color32(0,0,0,255));
            C3D_FrameDrawOn(scene_target);
            if (draw_world) {
                original_scene_draw(match,show_score ? &s.board : NULL,s.time_ms,eye!=0,scene_target!=top ? aa : AA_OFF);
                entry_split("scene");
                entry_checkpoint("scene ready");
#ifdef PGSD_FRAME_PROFILE
                if (!eye) start_sprites=svcGetSystemTick();
#endif
                original_sprites_draw(original_scene_view_projection(),match,s.time_ms);
                if (s.story.preview && s.story.single) {
                    original_drinks_draw(&visual,original_scene_view_projection(),s.time_ms,5,false);
                } else if (deal) {
                    bool preview=shuffle && s.story.now-s.story.action_started<700;
                    unsigned cover=hidden|story_trick_hide_numbers(&s.story);
                    original_drinks_draw(&visual,original_scene_view_projection(),s.time_ms,cover,preview);
                }
                entry_split("sprites");
                entry_checkpoint("sprites ready");
            }
            original_environment_disable();
#ifdef PGSD_FRAME_PROFILE
            if (!eye) start_post=svcGetSystemTick();
#endif
            float pulse=0,fringe=0;
            if (draw_world) {
                float radial=0;
                if (s.story.radial_active) {
                    float t=s.story.now-s.story.radial_started;
                    radial=.8f*fmaxf(0,fminf(t/50.f,(400-t)/350.f));
                }
                if (game_deal && s.story.pulse_strength>0) {
                    unsigned age=s.story.now-s.story.pulse_started;
                    pulse=s.story.pulse_strength*drink_envelope(age,PULSE_IN);
                    fringe=drink_envelope(age,SHIFT_IN);
                }
                int wave=-1;
                const OriginalPresentationState *fx=original_presentation_state();
                if (!s.paused && !fx->fullscreen_visible && !fx->comic_mode) {
                    if (fx->drunk_enabled) wave=(int)fx->drunk_level;
                    else if (game_deal && s.round.player_heat>0)
                        wave=(int)drink_level(s.round.player_heat,s.round.player_limit);
                }
                float bloom=original_scene_bloom(match);
#ifdef PGSD_LOCALE
                if (!s.menu.prefs.effects) { bloom=radial=pulse=fringe=0;wave=-1; }
#endif
                original_post_end(top,bloom,radial,pulse,fringe,wave,s.time_ms);
                entry_split("bloom");
            }
            C3D_SetScissor(GPU_SCISSOR_DISABLE,0,0,240,400);
            C3D_SetViewport(0,0,240,400);
#ifdef PGSD_FRAME_PROFILE
            if (!eye) start_overlay=svcGetSystemTick();
#endif
            begin_overlay(top);
            if (s.frontend) {
                media_draw(MEDIA_PLAYER,0,7,400,225);
                if (!menu_below && s.frontend!=1) title_menu(&s);
                if (s.story.state==FLOW_TITLE) {
                    original_events_draw_image();
                    original_events_draw(0,false,false,false,false);
                }
            }
            else {
                const OriginalPresentationState *state=original_presentation_state();
                /* Keep the two score columns visible in the status wide shot. */
                if (draw_world && !state->fullscreen_visible && !state->comic_mode) {
                    float vignette=state->vignette>0 ? state->vignette : match ? .48f : 0;
                    unsigned level=state->drunk_enabled ? state->drunk_level :
                        game_deal ? drink_level(s.round.player_heat,s.round.player_limit) : 0;
#ifdef PGSD_LOCALE
                    if (!s.menu.prefs.effects) level=0;
#endif
                    original_post_edges(vignette+.07f*level,level>2 ? .07f*level : 0);
                }
                bool show_hud=!s.paused || menu_below;
                if (show_score) original_board_draw(&s.board,original_scene_board_projection());
#ifdef PGSD_BATTLE_TOUCH
                if (draw_world && !s.paused) {
                    battle_soul_draw_upper(&s.story,state->fullscreen_visible);
                    if (s.story.state==FLOW_SEARCH && lower) book_upper(&s);
                }
#endif
                if (deal && draw_world && !shuffle) {
                    original_drinks_labels(&visual,original_scene_view_projection());
                    if (s.story.state==FLOW_TRICK_REACTION) {
                        const TrickHand *h=&s.story.cards;
                        original_drinks_effect(original_scene_view_projection(),h->played,h->effect_mask,
                                               s.story.now-h->effect_started);
                        if (h->swirling) {
                            unsigned age=s.story.now-h->swirl_start;
                            float alpha=fminf(1,age/500.f);
                            if (h->fading) alpha*=1-(s.story.now-h->swirl_end)/500.f;
                            original_drinks_swirl(age,.8f*alpha);
                        }
                    }
                }
                bool drinking=s.story.state==FLOW_DRINK ||
                    (s.story.preview && !strcmp(state->player_array,"8c95f779b5469a14"));
                bool pair=game_deal && s.story.cards.twice && s.story.cards.taken;
                bool left_only=pair && (s.round.phase==ROUND_PICK || s.story.state==FLOW_PICKED);
                if (drinking || pair)
                    original_player_style(pair,left_only,drinking ? 350 : 0,0,drinking ? -350 : 0,0);
                if (game_deal && s.story.hand) {
                    if (!split && !lower_pause)
                        original_player_choice(s.story.hand,s.story.now-s.story.hand_started,
                            s.story.focus_left,s.story.now-s.story.focus_started,story_reroll_cost(&s.story),false);
                } else if (s.story.state==FLOW_TRICK_MOVIE && s.story.cards.movie)
                    media_draw(MEDIA_PLAYER,0,7,400,225);
                else if (!state->comic_mode) original_player_draw(400,240);
                if (drinking || pair) original_player_style(false,false,0,0,0,0);
                original_presentation_draw_content(400,240);
#ifdef PGSD_BATTLE_TOUCH
                if (s.book.mode && !s.paused) show_hud=false;
#endif
                if (show_hud) {
                    original_hud_level_round(match || s.story.state==FLOW_SEARCH ? s.story.save.level : 0,
                                             s.story.save.level_wins+1);
                    if (state->ui_visible&PRESENT_UI_ENDING)
                        original_hud_ending(&s.story);
                    else if (draw_world && s.story.single && original_events_waiting_glass())
                        original_ui_page("select_glass",0,7,400,225);
                    else if (!split && !lower_pause && !s.board.close &&
                             !state->fullscreen_visible && !state->comic_mode && (!match || deal) &&
                             !shuffle && !(game_deal && s.round.phase==ROUND_REVEAL))
                        original_hud_play(&s.round,&s.hub,s.phase_ms,s.status_check,lower_icon);
#ifdef PGSD_BATTLE_TOUCH
                    if (split && !lower_pause && can_touch_battle(&s))
                        battle_table_upper(&s.touch,&s.story,s.status_check || s.touch.wait_status);
                    if (split && !lower_pause && offer && s.story.challenge && drink_board_light(shelf))
                        battle_draw_bonus(&s.story);
#endif
                    unsigned coin_age=s.story.now-s.story.coin_started;
                    if (!split && !lower_pause && game_deal && s.story.challenge && (s.round.phase==ROUND_GROUP ||
                        (shuffle && s.story.coin_delta && coin_age<900)))
                        original_hud_challenge_bonus(s.story.save.coins,s.story.coin_delta,coin_age,s.story.base,s.story.rare,
                                                     s.story.multiplier10,s.story.bonus,offer && drink_board_light(shelf));
                    if (s.story.state!=FLOW_RULE_CUT && !s.paused) original_events_draw_image();
                }
                if (s.story.state==FLOW_WIN && !s.story.ending && !s.story.fate && !s.paused &&
                    !state->fullscreen_visible && !state->comic_mode)
                    original_hud_victory(&s.story);
                if (draw_world && s.story.shatter_at && s.story.now-s.story.shatter_at<1000)
                    original_drinks_fate_break(s.story.now-s.story.shatter_at);
                original_presentation_draw_dimming(400,240);
                original_hud_story_effects(&s.story,s.art_choice);
                original_presentation_draw_overlay(400,240);
                if (state->comic_mode) {
                    /* The frame is part of WB_ComicEvent, above its blackout.
                     * Mask overscan from zoomed pictures and tall flipbooks. */
                    C2D_DrawRectSolid(0,0,.9f,400,7,0xff000000);
                    C2D_DrawRectSolid(0,232,.9f,400,8,0xff000000);
                    original_ui_draw("frame",0,7,400,225,false);
                }
                if (state->noise || state->noise_out)
                    original_post_noise(s.story.now,state->noise ? 1.f : state->noise_out/200.f);
                /* END05 and other voice-only scenes wait for input on a fully
                 * faded background. Keep dialogue and choices above that fade. */
                bool bottom_caption=story_fam_active(&s.story);
#ifdef PGSD_BATTLE_TOUCH
                if (lower && !s.paused && !rule_status && s.story.state==FLOW_RULE && battle_hand_detail(&s.touch,&s.story))
                    bottom_caption=false;
#endif
                if (show_hud && s.story.state!=FLOW_RULE_CUT && !s.paused)
                    original_events_draw(s.art_choice,!match && s.story.state!=FLOW_DOOR,lower_choices,
                                         bottom_caption,split && !s.status_check);
                if (state->death_call || s.story.credits_duration)
                    original_hud_interlude(&s.story);
#ifdef PGSD_BATTLE_TOUCH
                if (lower && !s.paused) {
                    if (s.story.state==FLOW_RULE_CUT)
                        original_drinks_fam_cut(s.story.fam.clip,s.story.now-s.story.fam.started);
                    if (game_deal && s.story.state==FLOW_JUDGE)
                        battle_drink_corners(&s.story);
                    if (s.story.state==FLOW_GROWTH || s.story.state==FLOW_SOUL_RESULT || s.story.state==FLOW_SOUL_GAIN)
                        battle_receipt_upper(&s.story);
                }
#endif
                if (!menu_below && s.paused) original_hud_pause(&s.menu,&s.story,s.muted);
                if (match && s.story.state!=FLOW_NONE) {
                    /* WB_Choise hands extend past the bottom of the 16:9 canvas. */
                    C2D_DrawRectSolid(0,0,.99f,400,7,0xff000000u);
                    C2D_DrawRectSolid(0,232,.99f,400,8,0xff000000u);
                }
            }
            if (menu_below && (s.paused || (s.frontend==2 && s.story.state!=FLOW_TITLE)))
                C2D_DrawRectSolid(0,0,.99f,400,240,C2D_Color32(0,0,0,140));
            if (menu_below && s.frontend==2 && s.story.state!=FLOW_TITLE) {
#ifdef PGSD_BATTLE_TOUCH
                if (gallery.active) gallery_upper(s.muted);
#ifdef PGSD_LOCALE
                else if (s.menu.about) original_hud_about();
#endif
                else
#endif
                original_ui_draw("logo.zh",22,19,356,201,true);
            }
            menu_overlay(&s);
            if (slider>0) {
                C2D_Flush();
                /* Both eyes use the same draw list. Leave room for the lower
                 * LCD and GX finalization on unusually dense views. Citro3D
                 * presents just the left image when GFX_RIGHT is unused. */
                if (!eye && C3D_GetCmdBufUsage()>.42f) {
                    slider=0;
                    break;
                }
            }
        } /* upper LCD */
        if (was_stereo!=(slider>0)) {
            was_stereo=slider>0;
            debug_log("PGSD stereo=%d slider=%u cmd_pct=%u linear=%lu\n",was_stereo,
                      (unsigned)(slider*100),(unsigned)(100*C3D_GetCmdBufUsage()),(unsigned long)linearSpaceFree());
        }
        STAMP(start_lower);
#ifdef PGSD_DUAL_MENU
        if (menu_below) lower_draw(&s);
#endif
        entry_checkpoint("draw ready");
#else
        if (match) scene_draw(&s.round,s.phase_ms,s.time_ms,anchors);
        else {
            const Walker *eye = s.hub.mode == WORKSHOP ? &s.hub.workbench : &s.hub.player;
            scene_lounge(eye,lounge_target(eye),s.hub.profile.gift_taken,s.time_ms);
        }
        begin_overlay(top);
        hud_single(&s.round,&s.hub,anchors,s.paused,s.muted,s.phase_ms,s.time_ms);
#endif
        C3D_FrameEnd(0);
#ifdef PGSD_FULL
        if (draw_world && !s.paused && !entry_pending() && ticks)
            record_pacing(match,slider>0,s.story.state,start_update-now,svcGetSystemTick()-start_update);
        else if (s.paused || !draw_world) {
            for (unsigned b=0;b<2;++b) for (unsigned e=0;e<2;++e) {
                timings[b][e].window=0;
                timings[b][e].in_window=0;
            }
        }
        entry_submitted();
#ifdef PGSD_FRAME_PROFILE
        STAMP(submit);
        debug_log("PGSD frame %u %d %u %u %u %u %u %u %u %u %u %u %u %u\n",
            s.time_ms,s.frontend ? -s.frontend : (int)s.story.state,frame_us(ticks),
            frame_us(start_update-now),frame_us(start_media-start_update),
            frame_us(start_scene-start_media),frame_us(start_sprites-start_scene),
            frame_us(start_post-start_sprites),frame_us(start_overlay-start_post),
            frame_us(start_lower-start_overlay),frame_us(submit-start_lower),
            media_frame(s.frontend ? MEDIA_PLAYER : MEDIA_FAM),original_sprites_cache_misses(),
            (unsigned)(1000*C3D_GetDrawingTime()));
#endif
#endif
#ifdef PGSD_TEST
        ++frames;
#ifdef PGSD_FULL
        if (draw_world && !match && !s.paused) {
            cpu_ms+=C3D_GetProcessingTime();
            gpu_ms+=C3D_GetDrawingTime();
            if (++samples==30) {
                unsigned calls,tris;
                original_outlines_stats(&calls,&tris);
                debug_log("PGSD perf samples=%u draws=%u triangles=%u cpu_ms=%.3f gpu_ms=%.3f\n",
                          samples,calls,tris,cpu_ms/samples,gpu_ms/samples);
                samples=0; cpu_ms=gpu_ms=0;
            }
        } else { samples=0; cpu_ms=gpu_ms=0; }
#endif
        if (ticks * 30 > SYSCLOCK_ARM11) ++slow;
        if (s.time_ms >= sample_at) {
            debug_log("PGSD stats ms=%u frames=%u slow=%u linear=%lu vram=%lu\n",
                     s.time_ms,frames,slow,(unsigned long)linearSpaceFree(),(unsigned long)vramSpaceFree());
#ifdef PGSD_FULL
            original_scene_report();
#endif
            sample_at += 1000;
        }
#endif
    }
    aptUnhook(&hook);
#ifdef PGSD_BATTLE_TOUCH
    stop_gyro(&s);
#endif
#ifdef PGSD_FULL
    entry_end();
#endif
#ifdef PGSD_FULL
    story_retry_save(&s.story);
    if (s.quit) report_pacing();
#endif
    hub_retry(&s.hub);
    debug_log("PGSD exit\n");
}

#if defined(PGSD_BATTLE_TOUCH) && !defined(PGSD_EMBEDDED_ASSETS)
static bool matching_runtime(void)
{
    char expected[73],installed[73];
    FILE *id=fopen("romfs:/runtime.id","rb");
    if (!id) return false;
    bool ok=fread(expected,1,sizeof expected,id)==sizeof expected;
    fclose(id);
    id=fopen("sdmc:/3ds/PGSD_3DS/assets/runtime/runtime.id","rb");
    if (!id) return false;
    ok=ok && fread(installed,1,sizeof installed,id)==sizeof installed &&
       !memcmp(expected,installed,sizeof installed);
    fclose(id);
    return ok;
}
#endif

int main(void)
{
#ifdef PGSD_FULL
    u64 started=svcGetSystemTick();
#endif
    gfxInitDefault();
    blank_lower_lcd();
    bool rom = R_SUCCEEDED(romfsInit());
    bool installed=rom;
#if defined(PGSD_BATTLE_TOUCH) && !defined(PGSD_EMBEDDED_ASSETS)
    installed=rom && matching_runtime();
#endif
#ifdef PGSD_FULL
    /* Commands and C2D vertices for both eyes live until FrameEnd. */
    bool gpu = installed && C3D_Init(5*C3D_DEFAULT_CMDBUF_SIZE/2);
    bool draw = gpu && C2D_Init(1024);
#else
    bool gpu = installed && C3D_Init(C3D_DEFAULT_CMDBUF_SIZE);
    bool draw = gpu && C2D_Init(512);
#endif
    bool ready = false;
    if (draw) {
        C3D_RenderTarget *top = C2D_CreateScreenTarget(GFX_TOP,GFX_LEFT);
#ifdef PGSD_FULL
        u64 scene_start=svcGetSystemTick();
        bool world=top && original_scene_init();
        u64 scene_done=svcGetSystemTick();
        bool post=world && original_scene_lit() && original_post_init();
        debug_log("PGSD baked=%d bloom=%d vram=%lu\n",original_scene_lit(),post,(unsigned long)vramSpaceFree());
        debug_log("PGSD original scene=%d instances=%u linear=%lu\n",world,original_scene_instances(),(unsigned long)linearSpaceFree());
        bool art=world && original_ui_init();
        debug_log("PGSD original ui=%d linear=%lu\n",art,(unsigned long)linearSpaceFree());
        ready=art && media_init() && original_sprites_init() && original_events_init() &&
              original_drinks_init() && original_environment_init() && original_player_init();
#ifdef PGSD_BATTLE_TOUCH
        if (ready) for (unsigned i=0;i<sizeof dormant_rabbits/sizeof *dormant_rabbits;++i)
            original_sprites_set_visible(dormant_rabbits[i],false);
#endif
        debug_log("PGSD original media=%d count=%u linear=%lu\n",ready,media_count(),(unsigned long)linearSpaceFree());
#else
        ready = top && scene_init() && hud_init();
#endif
        if (ready) {
#ifdef PGSD_DUAL_MENU
            lower_init(top);
#endif
#ifdef PGSD_FULL
            right_eye=C2D_CreateScreenTarget(GFX_TOP,GFX_RIGHT);
            gfxSet3D(right_eye!=NULL);
            debug_log("PGSD right=%d vram=%lu\n",right_eye!=NULL,(unsigned long)vramSpaceFree());
            original_presentation_reset();
#endif
            audio_init();
#ifdef PGSD_FULL
            entry_startup(started,scene_start,scene_done);
#endif
            play(top);
#ifdef PGSD_COMPACT
            AudioStreamStats stats=audio_stream_stats();
            debug_log("PGSD compact audio errors=%lu underruns=%lu loops=%lu blocks=%lu\n",
                      (unsigned long)stats.read_errors,(unsigned long)stats.underruns,
                      (unsigned long)stats.loops,(unsigned long)stats.blocks);
#endif
            audio_close();
        }
        /* HOME can cancel while Citro3D's VBlank callbacks are suspended.
         * Detaching outside a frame drains the GX queue without waiting
         * for another refresh. Retire the target before its draw resources. */
#ifdef PGSD_FULL
        if (right_eye) C3D_RenderTargetDelete(right_eye);
        gfxSet3D(false);
#endif
        if (top) C3D_RenderTargetDelete(top);
#ifdef PGSD_DUAL_MENU
        if (lower) C3D_RenderTargetDelete(lower);
#endif
        hud_close();
#ifdef PGSD_FULL
        original_post_close();
        media_close();
        original_events_close();
        original_cups_close();
        original_board_close();
        original_drinks_close();
        original_player_close();
        original_environment_close();
        original_sprites_close();
        original_ui_close();
        original_scene_close();
#else
        scene_close();
#endif
        C2D_Fini();
    }
    if (gpu) C3D_Fini();
    if (rom) romfsExit();
    if (!ready) {
        consoleInit(GFX_TOP, NULL);
        if (rom && !installed)
            printf("PGSD: missing or mismatched SD pack.\nCopy the full 3ds folder from the ZIP.\nPress START to exit.\n");
        else printf("PGSD: graphics or RomFS error.\nPress START to exit.\n");
        while (aptMainLoop()) {
            hidScanInput();
            if (hidKeysDown() & KEY_START) break;
            gspWaitForVBlank();
        }
    }
    gfxExit();
    return ready ? 0 : 1;
}
