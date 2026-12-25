#include "original_touch.h"
#include "original_ui.h"
#include "original_player.h"
#include "original_drinks.h"
#include "audio.h"
#include <citro2d.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { const char *name,*effect[4]; } CardText;
#include "battle_cards.h"
typedef struct { unsigned icon; const char *name,*prompt,*effect,*accept; } SoulText;
#include "soul_text.h"
_Static_assert(sizeof soul_text/sizeof *soul_text==SOUL_COUNT,"Soul text mismatch");

enum { FAN=20, MORE=30, PASS, HOLD, MOVIE=256, RULE, RULE_HELP };
enum { TABLE, CARDS, DETAIL, TARGET, STATUS, ALBUM, SOUL };
enum { LEFT=3, MIDDLE, RIGHT, BACK, MENU };
enum { X0=70, STEP=90, ROW=190 };
enum { STOOL_X=160, STOOL_Y=196, STOOL_W=240, STOOL_H=44 };

void battle_touch_reset(BattleTouch *t)
{
    *t=(BattleTouch){.pressed=-1,.last_panel=~0u,.inspect=-1,.hover=-1};
}

static void page(BattleTouch *t,unsigned view)
{
    t->page=view;
    t->pressed=-1;
}

static bool box(int x,int y,int cx,int cy,int w,int h)
{
    return x>=cx-w/2 && x<cx+w/2 && y>=cy-h/2 && y<cy+h/2;
}


static int hit(const BattleTouch *t,unsigned view,bool offer,bool compact,int x,int y,unsigned count)
{
    if (view==RULE || view==RULE_HELP) {
        if (box(x,y,294,20,40,38)) return BACK;
        if (view==RULE_HELP) return box(x,y,160,212,132,40) ? MIDDLE : -1;
        if (box(x,y,231,19,82,36)) return MIDDLE;
        if (box(x,y,160,212,92,40)) return HOLD;
        if (box(x,y,59,212,104,40)) return LEFT;
        return box(x,y,261,212,104,40) ? RIGHT : -1;
    }
    if (view==MOVIE) {
        if (!compact && box(x,y,86,200,124,48)) return LEFT;
        return box(x,y,compact ? 160 : 234,200,124,48) ? RIGHT : -1;
    }
    if (view==SOUL+2*FLOW_SEARCH && box(x,y,24,18,48,34)) return MENU;
    if (view==SOUL+2*FLOW_GROWTH && box(x,y,267,48,38,34)) return BACK;
    if ((view==SOUL+2*FLOW_GROWTH || view==SOUL+2*FLOW_SOUL_RESULT) &&
        box(x,y,160,190,120,38)) return MIDDLE;
    if ((view==SOUL+2*FLOW_SOUL_GAIN || view==SOUL+2*FLOW_SOUL_GAIN+1) &&
        box(x,y,247,190,92,38)) return RIGHT;
    if (view==ALBUM) {
        for (int i=0;i<10;++i)
            if (box(x,y,72+44*(i%5),76+71*(i/5),40,66)) return i;
        return box(x,y,255,194,76,26) ? 10 : -1;
    }
    if (view==CARDS && count) {
        if (box(x,y,160,211,78,40)) return MENU;
        if (box(x,y,267,211,104,43)) return PASS;
        if (box(x,y,53,211,106,40)) return offer ? LEFT : HOLD;
        if (count>FAN_SIZE && box(x,y,269,17,98,30)) return MORE;
        // Inverse of original_ui_card. The last painted card owns the overlap.
        for (int j=(int)t->fan_count-1;j>=0;j--) {
            FanPose p=t->poses[j];
            float c=cosf(p.angle),s=sinf(p.angle),dx=x-p.x,dy=y-p.y;
            if (fabsf(c*dx+s*dy)<=p.w*.5f && fabsf(c*dy-s*dx)<=p.w*56/63)
                return FAN+j;
        }
        return -1;
    }
    if (view==TABLE && !offer) {
        if (box(x,y,269,17,98,30)) return BACK;
        if (box(x,y,53,211,106,40)) return HOLD;
        if (box(x,y,160,211,78,40)) return MENU;
        if (box(x,y,267,211,104,43)) return RIGHT;
        if (box(x,y,160,109,300,112)) return x<115 ? 0 : x<205 ? 1 : 2;
        return -1;
    }
    if (view==TABLE) {
        if (box(x,y,24,18,48,34)) return MENU;
        if (offer) {
            /* The challenge plate takes the top half of the card fan's
             * normal footprint. Tapping its text must never open the hand. */
            if (box(x,y,160,168,100,104) ||
                (!compact && box(x,y,160,95,126,62))) return MIDDLE;
            if (box(x,y,54,184,108,112)) return LEFT;
            if (box(x,y,266,184,108,112)) return RIGHT;
            return -1;
        }
    }
    for (int i=0;i<3;++i) {
        int cx=X0+i*STEP;
        if ((view==TARGET || (view==TABLE && !offer)) && box(x,y,cx,112,80,106)) return i;
        if (view==TABLE ? box(x,y,cx,204,86,54) : box(x,y,cx,ROW,84,38)) return LEFT+i;
    }
    return -1;
}

/* 3DS has no meaningful pen position on release. Latch a fresh HID edge
 * and permanently cancel this stroke on the first out-of-bounds sample. */
static int release(BattleTouch *t,unsigned view,bool offer,bool compact,unsigned keys)
{
    const unsigned buttons=keys & ~KEY_TOUCH;
    if (t->owner!=view || buttons) {
        t->pressed=-1;
        t->dragging=false;
        t->owner=view;
    }
    if (buttons) return -1;
    if (hidKeysHeld()&KEY_TOUCH) {
        touchPosition p;
        hidTouchRead(&p);
        int target=hit(t,view,offer,compact,p.px,p.py,t->visible_cards);
        if (keys&KEY_TOUCH) t->pressed=target;
        if (view==TABLE && !offer && t->pressed>=0 && t->pressed<3) {
            if (keys&KEY_TOUCH) {
                t->start_x=t->last_x=p.px;
                t->dragging=false;
            }
            if (p.py<40 || p.py>178) { t->pressed=-1;t->dragging=false; }
            else if (t->dragging || abs((int)p.px-t->start_x)>=7) {
                t->dragging=true;
                t->slider=fminf(2,fmaxf(0,t->slider+((int)p.px-t->last_x)/58.f));
                t->last_x=p.px;
            }
            return -1;
        }
        if (target!=t->pressed || target<0) t->pressed=-1;
        return -1;
    }
    int target=t->dragging ? -1 : t->pressed;
    t->dragging=false;
    t->pressed=-1;
    return (hidKeysUp()&KEY_TOUCH) ? target : -1;
}

unsigned battle_album_input(BattleTouch *t,GameMenu *menu,unsigned keys)
{
    if (menu->card_detail) {
        int choice=release(t,DETAIL,false,false,keys);
        return choice==LEFT ? KEY_B : choice==RIGHT ? KEY_RIGHT : keys&~KEY_TOUCH;
    }
    int target=release(t,ALBUM,false,false,keys);
    if (target<0) return keys&~KEY_TOUCH;
    if (target==10) return KEY_B;
    if (menu->focus==(unsigned)target) return KEY_A;
    menu->focus=target;
    audio_play(SFX_MOVE);
    return 0;
}

static void discard_input(BattleTouch *t,StoryFlow *s,int target,unsigned keys)
{
    TrickHand *h=&s->cards;
    if ((keys&KEY_B) || target==LEFT) {
        h->discard_mask=0;
        audio_play(SFX_CANCEL);
    } else if ((keys&KEY_X) || target==PASS) {
        if (!story_confirm_discard(s)) { audio_play(SFX_DENY);return; }
        t->card=0;
        t->selected=t->fan_ready=false;
        page(t,TABLE);
        if (!audio_play_named("/Game/Bacchus/Audio/SE/TrickCard_Lost",AUDIO_EFFECT))
            audio_play(SFX_CONFIRM);
    } else if ((keys&(KEY_LEFT|KEY_RIGHT)) || target==MORE) {
        if (target==MORE) {
            unsigned next=t->fan_first+FAN_SIZE;
            t->card=next<h->count ? next : 0;
        } else t->card=(t->card+((keys&KEY_LEFT) ? h->count-1 : 1))%h->count;
        audio_play(SFX_MOVE);
    } else {
        if (target>=FAN && target<FAN+FAN_SIZE) {
            unsigned slot=t->fan_first+target-FAN;
            if (slot>=h->count) return;
            t->card=slot;
        } else if (!(keys&KEY_A)) return;
        if (!story_toggle_discard(s,t->card)) { audio_play(SFX_DENY);return; }
        audio_play(h->discard_mask&(1u<<t->card) ? SFX_MOVE : SFX_CANCEL);
    }
}

static void hand_input(BattleTouch *t,StoryFlow *s,int target,unsigned keys)
{
    TrickHand *h=&s->cards;
    bool choose=s->state==FLOW_TRICKS;
    bool confirm=(keys&KEY_A) || target==RIGHT;
    if (t->page==CARDS && target>=FAN && target<FAN+FAN_SIZE) {
        unsigned slot=t->fan_first+target-FAN;
        if (slot>=h->count) return;
        bool detail=t->selected && slot==t->card;
        t->selected=true;t->card=slot;
        if (!choose && (!detail || s->state==FLOW_RULE)) { audio_play(SFX_MOVE);return; }
        confirm=true;
    }
    if (t->page==CARDS && target==MORE && h->count>FAN_SIZE) {
        t->card=t->fan_first+FAN_SIZE<h->count ? t->fan_first+FAN_SIZE : 0;
        t->selected=true;
        audio_play(SFX_MOVE);
        return;
    }
    if ((keys&KEY_B) || target==LEFT || target==PASS) {
        if (t->page==CARDS) {
            if (choose) story_pass_tricks(s);
            page(t,TABLE);
        } else page(t,CARDS);
        audio_play(SFX_CANCEL);
        return;
    }
    if (!h->count) {
        if (confirm) page(t,TABLE);
        return;
    }
    unsigned id=h->cards[t->card].id;
    unsigned need=story_trick_targets(id),targets=0;
    if (t->page==TARGET) {
        if (keys&(KEY_LEFT|KEY_RIGHT)) {
            t->cursor=(t->cursor+((keys&KEY_LEFT) ? 2 : 1))%3;
            audio_play(SFX_MOVE);
            return;
        }
        if (confirm) target=t->cursor;
        if (target>=0 && target<3) {
            t->cursor=target;
            unsigned bit=1u<<target;
            if (id==TRICK_CHECK && (s->round->known&bit)) { audio_play(SFX_DENY);return; }
            targets=bit;
            confirm=true;
        }
        if (!confirm) return;
    } else if ((keys&(KEY_LEFT|KEY_RIGHT)) || target==MIDDLE) {
        t->card=(t->card+((keys&KEY_LEFT) ? h->count-1 : 1))%h->count;
        t->selected=true;
        audio_play(SFX_MOVE);
        return;
    } else if (confirm) {
        if (t->page==CARDS && !t->selected) {
            t->selected=true;
            audio_play(SFX_MOVE);
            return;
        }
        if (!choose) { page(t,TABLE);audio_play(SFX_CANCEL);return; }
        if (!story_trick_available(s,id)) { audio_play(SFX_DENY);return; }
        t->cursor=s->round->focus;
        if (need) {
            page(t,TARGET);
            audio_play(SFX_CONFIRM);
            return;
        }
    } else return;
    if (!story_play_trick(s,t->card,targets)) { audio_play(SFX_DENY);return; }
    audio_play(SFX_CONFIRM);
    battle_touch_reset(t);
}

// Settlement appends rewards before the draw animation flips them over.
static unsigned status_count(const StoryFlow *s)
{
    const TrickHand *h=&s->cards;
    if ((s->state==FLOW_JUDGE && s->round->phase!=ROUND_OVER) ||
        (h->drawing && s->now-h->draw_started<DRAW_FLIP_MS))
        return h->draw_first<h->count ? h->draw_first : h->count;
    return h->count;
}

// A temporary cursor shares the fan geometry, never the pending play or cup.
static void status_input(BattleTouch *t,const StoryFlow *s,unsigned keys,bool opening,bool preview)
{
    unsigned count=status_count(s);
    t->pressed=-1;
    t->dragging=false;
    if (opening || !preview) {
        t->status_card=t->card<count ? t->card : 0;
        t->fan_ready=false;
        return;
    }
    if (!count) return;
    // During cup selection left/right still inspect the glasses upstairs.
    unsigned prev=KEY_UP,next=KEY_DOWN;
    if (s->state==FLOW_RULE || t->wait_status) { prev|=KEY_LEFT;next|=KEY_RIGHT; }
    if (keys&(prev|next)) {
        t->status_card=(t->status_card+((keys&prev) ? count-1 : 1))%count;
    } else if (!t->holding && (keys&KEY_TOUCH)) {
        touchPosition p;
        hidTouchRead(&p);
        int slot=hit(t,CARDS,false,false,p.px,p.py,count);
        if (slot==MORE)
            t->status_card=t->fan_first+FAN_SIZE<count ? t->fan_first+FAN_SIZE : 0;
        else if (slot>=FAN && slot<FAN+FAN_SIZE && t->fan_first+slot-FAN<count)
            t->status_card=t->fan_first+slot-FAN;
    }
}

// The event script keeps running while the bottom LCD borrows the hand.
// Cancel both edges of the gesture, even across a change of input owner.
bool battle_wait_input(BattleTouch *t,const StoryFlow *s,unsigned keys,bool held)
{
    if (!held && !t->wait_status) return false;
    bool opening=!t->wait_status;
    t->holding=false;
    status_input(t,s,keys,opening,held);
    if (held!=t->wait_status)
        debug_log("PGSD wait hand=%d flow=%u count=%u\n",held,(unsigned)s->state,status_count(s));
    t->wait_status=held;
    return true;
}

unsigned battle_touch_input(BattleTouch *t,StoryFlow *s,bool status,unsigned keys)
{
    const Round *r=s->round;
    unsigned button=keys&~KEY_TOUCH;
    if (!t->displayed || t->revision!=s->deal_revision || t->turn!=r->number ||
        t->phase!=(int)r->phase || (keys&KEY_START)) {
        battle_touch_reset(t);
        if (r->phase==ROUND_PICK && !(keys&KEY_START) && (hidKeysHeld()&KEY_L))
            return status ? 0 : KEY_L;
        return button;
    }
    bool offer=r->phase==ROUND_GROUP;
    if (keys&KEY_TOUCH) t->slider=r->focus;
    if (s->state==FLOW_DISCARD) {
        // The hand owns both the pen and buttons until the batch is committed.
        // Use the cancellable left button, never the hold-for-status gesture.
        int choice=release(t,CARDS,true,false,keys);
        if (choice==MENU) return KEY_START;
        discard_input(t,s,choice,button);
        return button&KEY_SELECT;
    }
    int target=release(t,status ? STATUS : t->page,offer,s->challenge,keys);
    // Show the description on contact. Sliding away cancels before play.
    if (!offer && t->page==CARDS && (keys&KEY_TOUCH) && t->pressed>=FAN && t->pressed<FAN+FAN_SIZE) {
        unsigned slot=t->fan_first+t->pressed-FAN;
        if (slot<s->cards.count) { t->selected=true;t->card=slot; }
    }
    if (!offer) {
        const unsigned held=hidKeysHeld();
        if ((keys&KEY_TOUCH) && t->pressed==HOLD) t->holding=true;
        if (!(held&KEY_TOUCH)) t->holding=false;
        bool preview=t->holding || (held&(KEY_L|KEY_X));
        if (preview || status) {
            // A pen-up or L-up must never count as a cup or card press.
            status_input(t,s,keys,!status,preview);
            if (!status) t->inspect=-1;
            else if (button&(KEY_LEFT|KEY_RIGHT))
                t->inspect=((t->inspect<0?r->focus:t->inspect)+(button&KEY_LEFT?2:1))%3;
            if (status && !s->cards.count && !t->holding && (held&KEY_TOUCH)) {
                touchPosition p;hidTouchRead(&p);
                if (box(p.px,p.py,160,108,276,110)) t->inspect=(p.px-22)/92;
            }
            return preview!=status ? KEY_L : 0;
        }
        button&=~(KEY_L|KEY_X);
        if (t->dragging && t->page==TABLE && fabsf(t->slider-r->focus)>.56f) {
            target=(int)(t->slider+.5f);
            if (s->cards.taken&(1u<<target)) {
                int next=target+(t->slider>r->focus ? 1 : -1);
                if (next<0 || next>2) return 0;
                target=next;
            }
        }
    }
    if (target==MENU) return KEY_START;
    if (!offer && s->cards.twice) {
        button&=~(KEY_UP|KEY_B|KEY_DOWN);
        if (target==BACK || (target>=0 && target<3 && (s->cards.taken&(1u<<target)))) return 0;
    }
    if (!offer && t->page==TABLE && (button&KEY_DOWN) && !r->committed && r->peek<0)
        return KEY_B;
    if (t->page!=TABLE) {
        hand_input(t,s,target,button);
        return button&KEY_SELECT;
    }
    if (target==(offer ? MIDDLE : BACK) || (button&KEY_UP) || (!offer && (button&KEY_B))) {
        if (!offer) story_open_tricks(s);
        if (offer) { t->card=0;t->selected=false; }
        page(t,CARDS);
        audio_play(SFX_CONFIRM);
        return 0;
    }
    if (target<0) return button;
    if (offer) {
        if (target!=LEFT && target!=RIGHT) return 0;
        return (target==LEFT ? KEY_LEFT : KEY_RIGHT)|KEY_A;
    }
    if (target==RIGHT) return KEY_A;
    if (target<3) {
        if (!t->dragging) {
            s->round->focus=target;
            return KEY_A;
        }
        if (r->focus==target) { audio_play_named("/Game/Bacchus/Audio/SE/FocusGlass",AUDIO_EFFECT);return 0; }
        /* Three positions wrap, so any target takes exactly one key. */
        return (r->focus+1)%3==target ? KEY_RIGHT : KEY_LEFT;
    }
    return 0;
}

#define PAPER C2D_Color32(255,250,248,255)
#define MINT C2D_Color32(0,244,179,255)
#define ROSE C2D_Color32(255,147,184,255)

static void label(const char *text,int x,int y,int size,u32 colour)
{
    ui_fit(text,x,y,x==160 ? 268 : x==200 ? 348 : 96,size,colour);
}

static void action(const BattleTouch *t,int id,const char *title,bool focus)
{
    int x=X0+STEP*(id-LEFT);
    bool down=t->pressed==id;
    original_ui_button(down ? 2 : focus, x-40,ROW-14,80,28);
    ui_fit(title,x,ROW-(down ? 0 : 2),73,13,focus || down ? PAPER : C2D_Color32(35,25,35,255));
}

void battle_challenge_back(void)
{
    original_ui_button(0,121,183,78,26);
    label("返回",160,195,13,0xff342532u);
}

void battle_interact_draw(bool inspect,bool down)
{
    /* WB_InteractInputButton shares a bottom anchor for talk and inspect. */
    int y=STOOL_Y+(down ? 2 : 0);
    u32 ink=down ? ROSE : PAPER;
    if (!original_ui_draw("/Game/Bacchus/Art/UI/MainGame/BeforeStart/daialgue_0316",
                          STOOL_X-STOOL_W/2,STOOL_Y-STOOL_H/2,STOOL_W,STOOL_H,false))
        original_ui_dialogue(true,STOOL_X-STOOL_W/2,STOOL_Y-STOOL_H/2,STOOL_W,STOOL_H);
    label(inspect ? "调查" : "交谈",STOOL_X-14,y,13,ink);
    C2D_DrawCircleSolid(STOOL_X+17,y,.5f,10,ink);
    label("A",STOOL_X+17,y,13,C2D_Color32(30,19,30,255));
}

unsigned battle_soul_input(BattleTouch *t,StoryFlow *s,unsigned keys)
{
    bool advance=original_events_needs_advance();
    if (s->state==FLOW_SOUL && original_events_main_busy()) {
        battle_touch_reset(t);
        return keys&~KEY_TOUCH;
    }
    int target=release(t,SOUL+2*s->state+advance,false,false,keys);
    keys&=~KEY_TOUCH;
    if (s->state==FLOW_SEARCH && target==MENU) return KEY_START;
    if (s->state==FLOW_GROWTH) {
        if (target==BACK || (keys&KEY_X)) s->growth_help=!s->growth_help;
        else if (target==MIDDLE || (keys&(KEY_A|KEY_B))) {
            audio_play(SFX_CONFIRM);
            if (s->growth_help) s->growth_help=false;
            else return KEY_A;
        }
        return 0;
    }
    if (s->state==FLOW_SOUL_GAIN && (target==RIGHT || (keys&KEY_B))) {
        story_skip_soul(s);
        battle_touch_reset(t);
        return 0;
    }
    if (s->state==FLOW_SEARCH || s->state==FLOW_SOUL_GAIN)
        return target==MIDDLE && (s->state==FLOW_SEARCH || advance) ? KEY_A : keys;
    bool offer=s->state==FLOW_SOUL;
    if (offer && (keys&(KEY_LEFT|KEY_RIGHT))) {
        s->soul_cursor=(keys&KEY_RIGHT)!=0;
        audio_play(SFX_MOVE);
    } else if ((keys&KEY_B) || (offer && (target==LEFT || ((keys&KEY_A) && !s->soul_cursor))) ||
               (!offer && (target==MIDDLE || (keys&KEY_A)))) {
        story_soul_close(s);
        audio_play(offer ? SFX_CANCEL : SFX_CONFIRM);
    } else if (offer && (target==RIGHT || (keys&KEY_A))) {
        audio_play(story_soul_buy(s) ? SFX_CONFIRM : SFX_DENY);
    }
    return keys&~(KEY_A|KEY_B|KEY_LEFT|KEY_RIGHT);
}

void battle_soul_draw_upper(const StoryFlow *s,bool praying)
{
    /* Draw behind the hands. HideSoul ends the prayer movie as the glass
     * replaces the spirit, so it stays gone through the receipt. */
    if (s->state!=FLOW_SOUL && !(s->state==FLOW_SOUL_GAIN && praying)) return;
    original_ui_soul(soul_text[s->soul_index].icon,s->now,136,56,128);
}

static void soul_caption(const char *text,int y)
{
    if (locale_current()) {
        ui_paragraph(text,32,y,256,y==39 ? 52 : 46,10,PAPER);
        return;
    }
    float size=original_ui_text_width(text,13)<=256 ? 13 : 10;
    float width=fminf(256,original_ui_text_width(text,size));
    original_ui_text(text,160-width/2,y,width+1,size,PAPER);
}

void battle_drink_corners(const StoryFlow *s)
{
    const Round *r=s->round;
    unsigned age=s->now-s->action_started;
    for (unsigned side=0;side<2;side++) {
        unsigned start=side ? story_player_tally_start(s) : 0;
        unsigned mask=side ? r->player_mask : r->cpu_mask;
        if (!mask || age<start) continue;
        unsigned t=age-start;
        float slide=t<250 ? 1-t/250.f : 0;
        int y=174+66*slide*slide;
        int delta=side ? r->player_delta : r->cpu_delta;
        unsigned first=side ? mask&~(1u<<r->pick) : 1u<<r->cpu_pick;
        if (!first) first=mask;
        bool pair=mask!=first;
        int sum=0;
        for (unsigned i=0;i<3;i++) if (mask&(1u<<i)) sum+=r->cups[i];
        for (unsigned i=0;i<3;i++) if (mask&(1u<<i)) {
            int cx=pair ? ((first&(1u<<i)) ? 22 : 54) : 39;
            if (side) cx=400-cx;
            unsigned id=r->drink_ids[i]/10;
            if (id && id<=12) original_ui_draw_source(id,cx-28,y,56);
            if (t>=320 && (!pair || sum==delta))
                original_ui_number(pair ? r->cups[i] : delta,cx,155,pair ? 19 : 22,false);
        }
        /* A modifier on the entire pair has no per-glass split. */
        if (pair && sum!=delta && t>=320) original_ui_number(delta,side ? 362 : 38,155,22,false);
    }
}

void battle_receipt_upper(const StoryFlow *s)
{
    if (s->state==FLOW_SOUL_RESULT)
        C2D_DrawRectSolid(0,7,.5f,400,225,0xb0000000u);
    if (s->state==FLOW_GROWTH) {
        C2D_DrawRectSolid(0,7,.5f,400,225,0xff000000u);
        original_ui_draw("frame",0,7,400,225,false);
    }
    if (s->state==FLOW_GROWTH) {
        unsigned xp,next,level=story_player_level(s,&xp,&next,NULL);
        char buf[40];
        label("等级",148,100,13,PAPER);
        snprintf(buf,sizeof buf,"%u",level);
        label(buf,199,94,26,MINT);
        label("/ 20",246,100,13,PAPER);
        C2D_DrawRectSolid(91,118,.5f,218,15,0xff776f78u);
        C2D_DrawRectSolid(91,118,.5f,next ? 218.f*xp/next : 218,15,0xffa5bd00u);
        original_ui_draw_source(0,61,104,42);
        if (next) snprintf(buf,sizeof buf,"%u / %u",xp,next);
        else snprintf(buf,sizeof buf,"MAX");
        label(buf,202,125,10,0xff080408u);
    }
    if (s->state==FLOW_SOUL_RESULT) original_ui_draw("frame",0,7,400,225,false);
    if (s->state==FLOW_SOUL_RESULT)
        original_ui_soul(soul_text[s->soul_index].icon,s->now,144,56,112);
    original_ui_draw("band.white",0,207,113,18,false);
    label(s->save_failed ? "存档失败" : "自动保存完成",52,215,10,0xff16121au);
}

static void receipt(const BattleTouch *t,const StoryFlow *s)
{
    static const char *const names[]={"醉酒度上限","剩余生命（蜡烛数）","初始手牌数","手牌上限"};
    static const int order[]={0,2,3,1};
    bool win=s->state==FLOW_GROWTH;
    label(win ? "等级" : soul_text[s->soul_index].name,160,14,13,MINT);
    if (win) {
        original_ui_table_art(14,254,37,26,22,0);
        label("?",267,47,13,PAPER);
    }
    if (win && s->growth_help) {
        label("喝下的酒会增加经验值",160,83,13,PAPER);
        label("升级后可以提高醉酒度上限",160,107,13,PAPER);
        label("以及初始手牌数和手牌上限",160,131,13,PAPER);
    } else {
        int values[4];story_player_stats(s,values);
        for (int j=0;j<4;j++) {
            int k=win ? order[j] : j,y=(win ? 66 : 49)+j*23;
            char buf[28];
            ui_fit(names[k],120,y,146,13,PAPER);
            snprintf(buf,sizeof buf,win ? "%02d" : "%d",values[k]);
            label(buf,211,y,13,win ? 0xffbfb7beu : PAPER);
            int delta=values[k]-s->before_soul[k];
            if (!win && delta) {
                snprintf(buf,sizeof buf,"(%+d)",delta);
                label(buf,252,y,13,MINT);
            }
            C2D_DrawRectSolid(46,y+10,.5f,228,1,0x504a454cu);
        }
        if (!win) {
            const char *effect=soul_text[s->soul_index].effect;
            ui_paragraph(effect,46,131,228,42,10,MINT);
        }
    }
    original_ui_button(t->pressed==MIDDLE ? 2 : 1,101,177,118,26);
    label("OK",160,188,13,PAPER);
}

void battle_soul_draw(const BattleTouch *t,const StoryFlow *s,bool door)
{
    original_ui_page("lcd_battle",0,0,320,240);
    if (s->state==FLOW_SEARCH) {
        original_ui_draw("pause",9,t->pressed==MENU ? 11 : 9,30,18,true);
        label(door ? "梵的房间" : "灵魂",160,14,13,MINT);
        char wallet[24];
        snprintf(wallet,sizeof wallet,"%u",(unsigned)s->save.coins);
        original_ui_draw("coin",145,74,30,30,true);
        label(wallet,160,121,13,PAPER);
        action(t,MIDDLE,"调查",true);
        return;
    }
    if (s->state==FLOW_GROWTH || s->state==FLOW_SOUL_RESULT) {
        receipt(t,s);
        return;
    }
    const SoulText *soul=&soul_text[s->soul_index];
    bool offer=s->state==FLOW_SOUL,drink=s->state==FLOW_SOUL_GAIN;
    label(soul->name,160,14,13,MINT);
    if (drink) {
        original_ui_table_art(14,209,177,76,26,0);
        label("B 跳过",247,189,10,PAPER);
        if (original_events_needs_advance()) {
            soul_caption(soul->accept,98);
            action(t,MIDDLE,"继续",true);
        }
        return;
    }
    if (offer) soul_caption(soul->prompt,39);
    else label("已获得",160,54,13,PAPER);
    soul_caption(soul->effect,94);
    char line[192];
    unsigned cost=story_soul_price(s->soul_index);
    bool poor=offer && s->save.coins<cost;
    if (offer) snprintf(line,sizeof line,locale_current() ? "%u / %u   %s" : "持有 %u    需要 %u   %s",
                        (unsigned)s->save.coins,cost,ui_label(poor ? "金币不足" : s->save_failed ? "存档失败" : ""));
    else snprintf(line,sizeof line,"%u",(unsigned)s->save.coins);
    original_ui_draw("coin",135-fminf(232,original_ui_text_width(line,12))/2,142,20,20,true);
    ui_fit(line,167,152,232,12,poor || s->save_failed ? ROSE : MINT);
    if (!offer) action(t,MIDDLE,"完成",true);
    else if (!original_events_main_busy()) {
        action(t,LEFT,"拒绝",!s->soul_cursor);
        action(t,RIGHT,"喝下",s->soul_cursor);
    }
}

static void table_header(const BattleTouch *t,const StoryFlow *s,bool input)
{
    if (input) original_ui_draw("pause",9,t->pressed==MENU ? 11 : 9,30,18,true);
    char value[224];
    unsigned money=s->save.coins;
    unsigned age=s->now-s->coin_started;
    int delta=s->coin_delta;
    if (delta && age<900) {
        if (age<400) money-=(int64_t)delta*(400-age)/400;
        if (s->state!=FLOW_SHUFFLE) {
            snprintf(value,sizeof value,"%+d",delta);
            label(value,105,39,11,delta>0 ? PAPER : ROSE);
        }
    }
    original_ui_draw("money",51,4,93,23,false);
    snprintf(value,sizeof value,"%u",money);
    label(value,87,17,original_ui_text_width(value,13)>65 ? 10 : 13,PAPER);
    original_ui_draw("band.white",159,9,154,15,false);
    if (s->challenge)
        snprintf(value,sizeof value,"%s  %s %u",ui_label("地狱的99场对决"),ui_label("轮"),(unsigned)s->save.level_wins+1);
    else snprintf(value,sizeof value,"%s %u  %s %u",ui_label("等级"),(unsigned)s->save.level,ui_label("轮"),(unsigned)s->save.level_wins+1);
    ui_fit(value,236,16,133,10,0xff100810u);
    snprintf(value,sizeof value,"TURN %d",s->round->number);
    label(value,237,34,10,PAPER);
}

/* WB_MainGame_BeforeStart_V2.Card_31..33, face down. */
static void hand_button(const BattleTouch *t,bool compact,unsigned count)
{
    C3D_Mtx saved;
    C2D_ViewSave(&saved);
    float w=compact ? 34 : 52,h=w*112/63;
    for (int i=0;i<3;++i) {
        C3D_Mtx rot,view;
        Mtx_Identity(&rot);
        float theta=fan_layout[i][0]*(3.14159265f/180.f);
        float c=cosf(theta),s=sinf(theta);
        float x=160+(i-1)*w*.72f+fan_layout[i][1]*w/170.f;
        float y=(compact ? 147 : 113)+fan_layout[i][2]*w/170.f;
        rot.r[0]=FVec4_New(c,-s,0,x);
        rot.r[1]=FVec4_New(s,c,0,y);
        Mtx_Multiply(&view,&saved,&rot);
        C2D_ViewRestore(&view);
        original_ui_draw("card.back",-w/2,-h/2,w,h,false);
    }
    C2D_ViewRestore(&saved);
    bool down=t->pressed==MIDDLE;
    original_ui_button(down ? 1 : 0,115,176,90,28);
    char caption[128];
    snprintf(caption,sizeof caption,"L  %s %u",ui_label("查看手牌"),count);
    ui_fit(caption,160,189,82,13,down ? PAPER : 0xff211b27u);
}

void battle_draw_bonus(const StoryFlow *s)
{
    /* Reuse the native-sized panel below the raised shelf, above the letterbox. */
    enum { dx=40,dy=112 };
    original_ui_page("lcd_bonus_plate",dx,dy,320,240);
    char value[128];
    label("挑战加成",dx+160,dy+58,10,PAPER);
    snprintf(value,sizeof value,"%s  %d",ui_label("基础点数"),s->base);
    ui_fit(value,dx+99,dy+78,62,10,PAPER);
    snprintf(value,sizeof value,"%s  %d",ui_label("特殊酒"),s->rare);
    ui_fit(value,dx+99,dy+94,62,10,PAPER);
    snprintf(value,sizeof value,"%s ×%u.%u",ui_label("同类"),s->multiplier10/10,s->multiplier10%10);
    ui_fit(value,dx+165,dy+78,56,10,PAPER);
    original_ui_draw("coin",dx+197,dy+76,20,20,true);
    snprintf(value,sizeof value,"+%u",s->bonus);
    label(value,dx+238,dy+86,13,PAPER);
}

static void offer_page(const BattleTouch *t,const StoryFlow *s,bool input)
{
    if (s->hand==HAND_WAIT && input) hand_button(t,s->challenge,s->cards.count);
    /* Play through Yes and No even while the event owns input. */
    if (s->hand)
        original_player_choice(s->hand,s->now-s->hand_started,s->focus_left,
                               s->now-s->focus_started,story_reroll_cost(s),true);
}

static void table_actions(const BattleTouch *t,const char *right,const char *left,bool enabled)
{
    original_ui_table_art(14,-1,193,106,35,0);
    label(left,53,210,13,t->holding ? MINT : PAPER);
    original_ui_draw("pause",125,202,26,16,true);
    label("START",175,210,10,PAPER);
    original_ui_table_art(enabled ? 15 : 14,216,193,108,36,enabled ? -.07f : 0);
    label(right,267,210,13,enabled ? PAPER : 0xff988992);
}

static void table_wallet(const StoryFlow *s)
{
    char value[24];
    snprintf(value,sizeof value,"%u",(unsigned)s->save.coins);
    original_ui_draw("money",7,5,93,23,false);
    label(value,43,17,original_ui_text_width(value,13)>65 ? 10 : 13,PAPER);
}

unsigned battle_fam_input(BattleTouch *t,StoryFlow *s,unsigned keys)
{
    FamRules *f=&s->fam;
    if (s->state!=FLOW_RULE || (keys&KEY_START)) return keys&KEY_START;
    unsigned view=t->page==CARDS ? CARDS : f->help ? RULE_HELP : RULE;
    int target=release(t,t->rule_status ? STATUS : view,false,false,keys);
    unsigned held=hidKeysHeld();
    if ((keys&KEY_TOUCH) && t->pressed==HOLD) t->holding=true;
    if (!(held&KEY_TOUCH)) t->holding=false;
    // Keep the underlying page and focus. Swallow both edges, including
    // a pen that started over Accept before L was pressed.
    bool preview=t->holding || (held&KEY_L);
    if (preview || t->rule_status) {
        if (preview!=t->rule_status) debug_log("PGSD Fam status=%d\n",preview);
        status_input(t,s,keys,!t->rule_status,preview);
        t->rule_status=preview;
        return 0;
    }
    if (t->page==CARDS) {
        if (target==MENU) return KEY_START;
        hand_input(t,s,target,keys&(KEY_LEFT|KEY_RIGHT|KEY_B));
        return 0;
    }
    if (target==BACK || (keys&KEY_X)) {
        f->help=!f->help;
        return 0;
    }
    if (f->help) {
        if (target==MIDDLE || (keys&(KEY_A|KEY_B))) f->help=false;
        return 0;
    }
    if (target==MIDDLE || (keys&(KEY_B|KEY_UP))) {
        t->card=0;
        t->selected=s->cards.count!=0;
        t->fan_ready=false;
        page(t,CARDS);
        audio_play(SFX_CONFIRM);
        return 0;
    }
    if (keys&(KEY_LEFT|KEY_RIGHT)) f->change=(keys&KEY_LEFT) && s->save.coins>=f->price;
    if (target==LEFT || target==RIGHT || (keys&KEY_A)) {
        bool change=target==LEFT || (target<0 && f->change);
        audio_play(story_fam_choose(s,change) ? SFX_CONFIRM : SFX_DENY);
    }
    return 0;
}

static void rule_info(unsigned id,int y,bool pair)
{
    const FamDescription *d=story_fam_description(id);
    int height=pair ? 21 : 28;
    original_ui_draw("dialogue.fam",46,y,228,height,false);
    label(d->title,160,y+height/2,pair ? 13 : 16,PAPER);
    ui_paragraph(d->text,26,y+height+(pair ? 3 : 11),268,pair ? 40 : 80,pair ? 10 : 13,PAPER);
}

static void hand_page(BattleTouch *t,const StoryFlow *s);

static void fam_panel(BattleTouch *t,const StoryFlow *s)
{
    const FamRules *f=&s->fam;
    original_ui_page("lcd_table",0,0,320,240);
    C2D_DrawRectSolid(0,0,0,320,240,C2D_Color32(16,6,11,89));
    if (s->state==FLOW_RULE && t->page==CARDS) {
        t->visible_cards=s->cards.count;
        hand_page(t,s);
        return;
    }
    table_wallet(s);
    label("梵 诡",150,18,16,MINT);
    if (s->state==FLOW_RULE && !f->help) {
        char caption[128];
        snprintf(caption,sizeof caption,"%s %u",ui_label("B  手牌"),s->cards.count);
        bool down=t->pressed==MIDDLE;
        original_ui_button(down ? 1 : 0,191,5,80,28);
        ui_fit(caption,231,down ? 19 : 17,74,13,down ? PAPER : 0xff211b27u);
    }
    if (s->state==FLOW_RULE && !original_ui_draw("help",282,7,24,24,true)) label("?",294,19,16,PAPER);
    original_ui_dialogue(false,12,38,296,149);
    if (f->help) {
        ui_paragraph(story_fam_description(0)->text,28,58,264,119,13,PAPER);
        original_ui_draw("nav.focus",95,195,130,34,false);
        label("返回",160,211,14,PAPER);
        return;
    }
    rule_info(s->rule,f->partner ? 46 : 61,!!f->partner);
    if (f->partner) rule_info(f->partner,114,true);
    if (s->state!=FLOW_RULE) {
        label("已接受",160,211,14,MINT);
        return;
    }
    bool left=t->pressed==LEFT || (t->pressed!=RIGHT && f->change);
    u32 dark=0xff352534u;
    u32 ink=left ? PAPER : dark;
    original_ui_draw(left ? "nav.focus" : "nav.normal",8,195,102,34,false);
    original_ui_table_art(14,114,195,92,34,0);
    ui_fit("L  查看状态",160,211,84,13,PAPER);
    original_ui_draw(left ? "nav.normal" : "nav.focus",210,195,102,34,false);
    ui_fit("更改",32,210,43,13,ink);
    original_ui_draw("coin",54,202,17,17,true);
    char cost[16];
    snprintf(cost,sizeof cost,"%u",f->price);
    ui_fit(cost,89,210,34,13,ink);
    label("接受",261,210,14,left ? dark : PAPER);
    if (s->save.coins<f->price) C2D_DrawRectSolid(8,195,0,102,34,C2D_Color32(0,0,0,135));
}

void battle_fam_draw(BattleTouch *t,const StoryFlow *s)
{
    if (t->rule_status) battle_status_hand(t,s);
    else fam_panel(t,s);
}

static void coaster(int x,int y,int value,bool focus)
{
    float side=focus ? 96 : 86;
    C2D_DrawCircleSolid(x,y,.5f,side*.31f,focus ? C2D_Color32(122,15,63,230) : C2D_Color32(46,25,45,180));
    original_ui_known_ring(x,y,side,side);
    if (value==ROUND_HIDDEN) {
        if (!original_ui_table_art(16,x-12,y-16,24,33,0)) label("?",x,y,24,PAPER);
    } else original_ui_number(value,x,y,33,false);
    if (focus) original_ui_draw("dialogue.obi",x-22,y+44,44,5,false);
}

static void diamond(int x,int y,int w,int h,u32 colour)
{
    C2D_DrawTriangle(x-w,y,colour,x,y-h,colour,x+w,y,colour,0);
    C2D_DrawTriangle(x-w,y,colour,x+w,y,colour,x,y+h,colour,0);
}

static void cup_page(const BattleTouch *t,const StoryFlow *s)
{
    const Round *r=s->round;
    original_ui_table_art(14,227,6,86,23,0);
    if (s->cards.twice) label(s->cards.taken ? "右手  2 / 2" : "左手  1 / 2",268,17,13,MINT);
    else label("B  手牌",270,17,13,PAPER);
    original_ui_draw("line.alcohol",39,99,242,18,false);
    for (int i=0;i<3;i++) {
        int x=X0+STEP*i;
        if (s->cards.taken&(1u<<i)) continue;
        diamond(x,108,14,6,0xff695763u);
        diamond(x,108,6,11,0xff695763u);
    }
    int x=t->dragging ? (int)(X0+STEP*t->slider+.5f) : X0+STEP*r->focus;
    diamond(x,108,10,19,0xff66465cu);
    diamond(x,108,8,16,MINT);
    diamond(x,108,4,9,PAPER);
    table_actions(t,"A  确定","L  查看状态",true);
}

static void target_page(const BattleTouch *t,const StoryFlow *s,unsigned id)
{
    const Round *r=s->round;
    label(card_text[id].name,160,13,13,MINT);
    label("选择一杯",160,42,10,PAPER);
    for (int i=0;i<3;++i) {
        int x=X0+STEP*i;
        bool focus=t->cursor==(unsigned)i;
        coaster(x,105,round_visible(r,i),focus);
        if (focus) original_ui_draw("line.alcohol",x-32,161,64,5,false);
    }
    action(t,LEFT,"返回",false);
    action(t,RIGHT,"确定",id!=TRICK_CHECK || !(r->known&(1u<<t->cursor)));
}

static unsigned face_index(unsigned id,unsigned rank)
{
    return id<=10 ? (id-1)*4+rank : 40+id-TRICK_LIVER;
}

static void face(unsigned id,unsigned rank,int x,int y,int w,int h)
{
    if (!original_ui_card(face_index(id,rank),x,y,w,h,0)) original_ui_draw("card.back",x,y,w,h,false);
}

static float draw_ease(float t)
{
    t=fminf(1,fmaxf(0,t));
    return t*t*(3-2*t);
}

void battle_draw_cards(const StoryFlow *s)
{
    /* WB_MainGame_SkillCard_Draw / ChangeToCard, keys every 2000/60000 s. */
    static const float scale[][2]={
        {1.39f,.40f},{1.39f,.40f},{.91f,1.18f},{1.02f,.98f},{1.13f,.79f},
        {1.13f,.79f},{1.09f,.87f},{1.05f,.94f},{1,1.02f},{1,1}
    };
    const TrickHand *h=&s->cards;
    unsigned age=s->now-h->draw_started,n=h->count-h->draw_first;
    float time=(float)age,slide=draw_ease((time-DRAW_SLIDE_MS)/300);
    float key=fminf(9,fmaxf(0,(time-DRAW_FLIP_MS)*.03f));
    unsigned k=key>=9 ? 8 : (unsigned)key;
    float f=draw_ease(key-k);
    float sx=scale[k][0]*(1-f)+scale[k+1][0]*f;
    float sy=scale[k][1]*(1-f)+scale[k+1][1]*f;
    float spacing=fminf(125,244.f/(n>1 ? n-1 : 1));
    float step=fminf(53,248.f/(h->count>1 ? h->count-1 : 1));
    float size=fminf(54,209.f/n);
    original_ui_page("lcd_table",0,0,320,240);
    C2D_DrawRectSolid(0,0,.5f,320,240,C2D_Color32(0,0,0,104));
    for (unsigned i=0;i<h->count;i++) {
        bool fresh=i>=h->draw_first;
        unsigned id=h->cards[i].id;
        /* The pair crosses on the way down. This only affects the picture,
         * never the order of the playable hand or the next RNG roll. */
        unsigned slot=fresh ? h->count-1-(i-h->draw_first) : i;
        float x=160+(slot-(h->count-1)*.5f)*step,y=178,w=46,height=82;
        float angle=C3D_AngleFromDegrees(slot%2 ? 3.f : -4.f);
        if (fresh) {
            float offset=i-h->draw_first-(n-1)*.5f;
            float from=160+offset*spacing;
            if (age<DRAW_FLIP_MS) {
                float side=fminf(86,spacing*1.35f);
                original_ui_draw_source(h->draw_source[i],from-side*.5f,91-side*.5f,side);
                continue;
            }
            x=from+(x-from)*slide;
            y=91+(y-91)*slide+sinf(slide*3.141593f)*(i%2 ? 11 : -11);
            w=size*sx*(1-slide)+w*slide;
            height=size*16/9*sy*(1-slide)+height*slide;
            angle*=slide;
        }
        original_ui_card(face_index(id,story_trick_rank(s,id)),x-w*.5f,y-height*.5f,w,height,angle);
    }
    float fade=1-draw_ease(time/250)*draw_ease((DRAW_END_MS-time)/300);
    if (fade>0) C2D_DrawRectSolid(0,0,.5f,320,240,C2D_Color32(0,0,0,(unsigned)(255*fade)));
}

static void card_detail(const StoryFlow *s,unsigned id,unsigned rank,unsigned turns)
{
    char title[160];
    face(id,rank,31,43,72,128);
    ui_fit(card_text[id].name,200,43,175,13,PAPER);
    if (turns) snprintf(title,sizeof title,"%s %u %s",ui_label("剩余"),turns,locale_text("SYS_05BTN_TURN_020","回合"));
    else snprintf(title,sizeof title,"Lv. %u   %s %d",rank+1,ui_label("醉酒度要求"),story_trick_requirement(s,id,rank));
    ui_fit(title,200,65,175,10,MINT);
    ui_paragraph(card_text[id].effect[rank],113,82,179,93,10,PAPER);
}

void battle_album_draw(const GameMenu *menu,const StoryFlow *s)
{
    if (!menu->card_detail) {
        original_hud_pause(menu,s,false);
        for (unsigned i=0;i<10;++i) if (story_card_unlocked(s,i+1))
            face(i+1,s->cards.rank_cap[i+1],54+44*(i%5),44+71*(i/5),35,63);
        return;
    }
    BattleTouch t={.pressed=-1};
    original_ui_page("lcd_battle",0,0,320,240);
    label("酒诡卡",160,13,13,MINT);
    card_detail(s,menu->focus+1,s->cards.rank_cap[menu->focus+1],0);
    action(&t,LEFT,"返回",true);
    action(&t,RIGHT,"下一张",false);
}

static float jitter(uint32_t *state)
{
    *state=*state*1664525u+1013904223u;
    return (float)(*state>>8)*(1.f/16777216.f)-.5f;
}

/* Preserve both the deal order and the face visible on each overlap.
 * The expanded card gets a full slot before its right neighbour. */
static float fan_push(int j,int active,int n,float w,float step)
{
    if (active<0 || n<2) return 0;
    if (n<=3) {
        int d=j-active;
        return !d ? 0 : (d<0 ? -14.f : 14.f)/(1+.32f*(fabsf((float)d)-1));
    }
    if (active==n-1) return j==active ? 0 : -8.f-6.f*j/(n-2);
    float slot=w*1.04f+7,pitch=(300-w-slot)/(n-2);
    return -9+(pitch-step)*j+(j>active ? slot-pitch : 0);
}

static void fan_draw(BattleTouch *t,const StoryFlow *s,bool preview)
{
    const TrickHand *h=&s->cards;
    unsigned card=preview ? t->status_card : t->card;
    unsigned first=card/FAN_SIZE*FAN_SIZE;
    unsigned count=preview ? status_count(s) : h->count;
    int n=(int)(count-first);
    if (n>FAN_SIZE) n=FAN_SIZE;
    bool discard=!preview && s->state==FLOW_DISCARD;
    int active=(preview || t->selected) && !discard ? (int)(card-first) : -1;
    bool reset=!t->fan_ready || first!=t->fan_first || n!=(int)t->fan_count;
    if (reset || t->fan_active!=active) {
        for (int j=0;j<n;j++) t->from[j]=t->poses[j];
        t->fan_started=s->now-(reset ? 180u : 0u);
        t->fan_first=first;t->fan_count=n;t->fan_active=active;t->fan_ready=true;
    }
    float mix=draw_ease((s->now-t->fan_started)/180.f);
    float w=n>5 ? 76 : 80,step=n<2 ? 0 : fminf(w+3,(282-w)/(n-1));
    float span=step*(n-1)*.5f;
    uint32_t seed=s->save.seed^s->deal_revision^first;
    for (int j=0;j<n;++j) {
        float u=n<2 ? 0 : 2.f*j/(n-1)-1;
        FanPose p;
        p.x=160+u*span+jitter(&seed)*2.5f+fan_push(j,active,n,w,step);
        p.y=109+span*.04374433f*u*u+jitter(&seed)*4.5f;
        p.angle=C3D_AngleFromDegrees(5*u+jitter(&seed)*(fabsf(u)==1 ? .85f : 2.6f));
        p.w=w;
        if (j==active) {
            p.angle=0;p.w=w*1.08f;
            p.y=fmaxf(p.y-9,(p.x<145 ? 30 : 17)+p.w*56/63);
        }
        if (mix<1) {
            FanPose a=t->from[j];
            p.x=a.x+mix*(p.x-a.x);p.y=a.y+mix*(p.y-a.y);
            p.w=a.w+mix*(p.w-a.w);p.angle=a.angle+mix*(p.angle-a.angle);
        }
        t->poses[j]=p;
        float height=p.w*112/63,x=p.x-p.w/2,y=p.y-height/2;
        if (j==active && mix>.9f)
            C2D_DrawRectSolid(x-1,y-1,.5f,p.w+2,height+2,ROSE);
        unsigned id=h->cards[first+j].id;
        original_ui_card(face_index(id,story_trick_rank(s,id)),x,y,p.w,height,p.angle);
    }
    if (discard) {
        // Keep the fan and its hit boxes fixed. Anchor badges in the exposed
        // strip, even with seven cards and only part of each face visible.
        for (int j=0;j<n;++j) {
            FanPose p=t->poses[j];
            float x=p.x-p.w/2+17;
            if (h->discard_mask&(1u<<(first+j))) {
                float y=p.y-p.w*56/63+16;
                C2D_DrawCircleSolid(x,y,.5f,12,0xff1b0819);
                C2D_DrawCircleSolid(x,y,.5f,10,0xff5300db);
                C2D_DrawLine(x-6,y,PAPER,x-2,y+4,PAPER,3,.5f);
                C2D_DrawLine(x-2,y+4,PAPER,x+6,y-5,PAPER,3,.5f);
            }
            if (first+j==t->card) {
                float y=p.y+p.w*56/63-7;
                C2D_DrawRectSolid(x-14,y-2,.5f,28,8,0xff1b0819);
                C2D_DrawRectSolid(x-12,y,.5f,24,4,MINT);
            }
        }
    }
    if (count>FAN_SIZE) {
        char pages[96];
        snprintf(pages,sizeof pages,"%s %u/%u",ui_label("下一组"),first/FAN_SIZE+1,(count+FAN_SIZE-1)/FAN_SIZE);
        original_ui_table_art(14,222,6,94,23,0);label(pages,269,17,10,PAPER);
    }
}

void battle_table_upper(const BattleTouch *t,const StoryFlow *s,bool status)
{
    if (status || !t->displayed || t->revision!=s->deal_revision ||
        (t->page!=CARDS && (t->page!=TABLE || s->round->phase!=ROUND_PICK))) return;
    if (s->state!=FLOW_DISCARD) {
        char line[384];
        original_ui_draw("band.white",254,13,140,16,false);
        if (s->challenge) snprintf(line,sizeof line,"%s  %s %u",ui_label("地狱的99场对决"),ui_label("轮"),(unsigned)s->save.level_wins+1);
        else snprintf(line,sizeof line,"%s %u  %s %u",ui_label("等级"),(unsigned)s->save.level,ui_label("轮"),(unsigned)s->save.level_wins+1);
        ui_fit(line,324,21,126,10,0xff100810u);
        snprintf(line,sizeof line,"TURN %d",s->round->number);
        label(line,324,37,10,PAPER);
    }
    battle_hand_detail(t,s);
}

static void card_title(const TrickCard *card,unsigned rank,int x,int y)
{
    char line[384];
    const char *name=ui_label(card_text[card->id].name);
    if (card->id>=TRICK_LIVER) snprintf(line,sizeof line,"%s  %s %u %s",name,ui_label("剩余"),card->turns,locale_text("SYS_05BTN_TURN_020","回合"));
    else snprintf(line,sizeof line,"%s  Lv. %u",name,rank+1);
    label(line,x,y,13,MINT);
}

void battle_status_hand(BattleTouch *t,const StoryFlow *s)
{
    unsigned count=status_count(s);
    const TrickHand *h=&s->cards;
    original_ui_page("lcd_table",0,0,320,240);
    table_wallet(s);
    char title[128];
    snprintf(title,sizeof title,"%s  %u",ui_label("手牌"),count);
    ui_fit(title,160,15,112,13,MINT);
    if (!count) {
        label("没有手牌",160,112,14,PAPER);
        return;
    }
    if (t->status_card>=count) t->status_card=0;
    fan_draw(t,s,true);
    const TrickCard *card=&h->cards[t->status_card];
    unsigned rank=story_trick_rank(s,card->id);
    original_ui_dialogue(false,4,188,312,50);
    card_title(card,rank,160,199);
    ui_paragraph(card_text[card->id].effect[rank],14,208,292,27,10,PAPER);
}

bool battle_hand_detail(const BattleTouch *t,const StoryFlow *s)
{
    if (t->page!=CARDS || !t->selected || t->card>=s->cards.count) return false;
    char line[384];
    unsigned id=s->cards.cards[t->card].id,rank=story_trick_rank(s,id);
    original_ui_dialogue(false,20,162,360,74);
    card_title(&s->cards.cards[t->card],rank,200,173);
    const char *desc=card_text[id].effect[rank];
    float width=fminf(330,original_ui_text_width(desc,10));
    if (locale_current()) ui_paragraph(desc,35,182,330,35,10,PAPER);
    else original_ui_text(desc,200-width*.5f,184,width+2,10,PAPER);
    bool ready=story_trick_available(s,id);
    if (s->state==FLOW_DISCARD) {
        bool marked=s->cards.discard_mask&(1u<<t->card);
        label(marked ? "A  取消" : "A  选择",200,224,10,marked ? ROSE : MINT);
        return true;
    }
    const char *hint=id>=TRICK_LIVER ? "自动生效" : s->round->phase==ROUND_GROUP ? "洗杯后使用" :
        s->cards.forced ? "已进入选杯" : id==TRICK_CHECK && s->round->known==7 ? "已全部查验" :
        story_has_rule(s,12) && id!=s->fam.allowed ? "限制" :
        story_has_rule(s,19) && s->save.coins<100 ? "硬币不足" :
        ready ? (story_has_rule(s,19) ? "A 使用 -100" : "A 使用") : "不可用";
    if (id>=TRICK_LIVER) snprintf(line,sizeof line,"%s",hint);
    else snprintf(line,sizeof line,"%s %d   %s %d / %d    %s",ui_label("醉酒度要求"),
                  story_trick_requirement(s,id,rank),ui_label("醉酒度"),s->round->player_heat,s->round->player_limit,ui_label(hint));
    label(line,200,224,10,ready ? MINT : ROSE);
    return true;
}

int battle_cup_focus(const BattleTouch *t,const Round *r)
{
    if (t->page==TARGET) return (int)t->cursor;
    return t->page==TABLE ? r->focus : -1;
}

unsigned battle_board_drink(BattleTouch *t,const StoryFlow *s,bool status)
{
    const Round *r=s->round;
    int i=status ? t->inspect : battle_cup_focus(t,r);
    if (!t->displayed || r->phase!=ROUND_PICK || i<0 || (s->cards.taken&(1u<<i)) || round_visible(r,i)==ROUND_HIDDEN) {
        t->hover=-1;
        return 0;
    }
    if (t->hover!=i) { t->hover=i;t->hover_started=s->now; }
    return s->now-t->hover_started>=280 ? r->drink_ids[i]/10 : 0;
}

static void hand_page(BattleTouch *t,const StoryFlow *s)
{
    const TrickHand *h=&s->cards;
    if (!h->count) {
        label("查看手牌",160,13,13,MINT);
        label("没有手牌",160,92,13,PAPER);
        label("饮酒后抽牌",160,120,10,ROSE);
        action(t,RIGHT,"返回",true);
        return;
    }
    unsigned id=h->cards[t->card].id;
    if (t->page==TARGET) { target_page(t,s,id);return; }
    fan_draw(t,s,false);
    if (s->state==FLOW_DISCARD) {
        unsigned marked=__builtin_popcount(h->discard_mask),need=h->count-h->capacity;
        bool ready=marked==need;
        int center=h->count>FAN_SIZE ? 110 : 160;
        ui_fit("超出手牌上限",center-30,17,150,13,PAPER);
        char tally[32];
        snprintf(tally,sizeof tally,"%u / %u",marked,need);
        ui_fit(tally,center+77,17,56,13,ready ? MINT : ROSE);
        table_actions(t,"X  弃牌","B  取消",ready);
    } else if (s->state==FLOW_RULE) {
        table_wallet(s);
        table_actions(t,"B 返回","L  查看状态",true);
    } else {
        table_wallet(s);
        table_actions(t,s->state==FLOW_TRICKS ? "对决" : "返回",
                      s->round->phase==ROUND_GROUP ? "返回" : "L  查看状态",true);
    }
}

unsigned battle_movie_input(BattleTouch *t,const StoryFlow *s,unsigned keys)
{
    int id=release(t,MOVIE,false,s->cards.after_drink,keys);
    return id==LEFT ? KEY_B : id==RIGHT ? KEY_A : keys&~KEY_TOUCH;
}

static void movie_action(const BattleTouch *t,int id,int cx,const char *title)
{
    bool down=t->pressed==id,primary=id==RIGHT;
    original_ui_button(down ? 2 : primary,cx-60,181,120,38);
    label(title,cx,down ? 200 : 198,13,primary || down ? PAPER : C2D_Color32(35,25,35,255));
}

void battle_movie_draw(const BattleTouch *t,const StoryFlow *s)
{
    const TrickHand *h=&s->cards;
    original_ui_page("lcd_table",0,0,320,240);
    label(card_text[h->played].name,160,19,13,MINT);
    face(h->played,h->rank,124,35,72,128);
    if (!h->after_drink) movie_action(t,LEFT,86,"B  取消");
    movie_action(t,RIGHT,h->after_drink ? 160 : 234,"A  跳过");
}

void battle_coin_draw(const StoryFlow *s)
{
    bool spin=s->state==FLOW_COIN_SPIN;
    const TrickHand *h=&s->cards;
    original_ui_page("lcd_table",0,0,320,240);
    label(card_text[TRICK_COIN].name,160,17,14,MINT);
    unsigned frame=spin ? h->spin_frame : h->water ? 0 : 9;
    float t=fminf(1,(s->now-s->action_started)/250.f);
    float size=spin ? 126 : 126+12*sinf(t*3.14159265f);
    if (!original_drinks_coin(h->rank,frame,160,109,size))
        label(story_coin_water(frame) ? "水" : "地狱生命之水",160,109,16,PAPER);
    if (spin) {
        original_ui_table_art(15,88,188,144,38,-.035f);
        label("A  停止",160,207,15,PAPER);
    } else {
        original_ui_dialogue(false,62,188,196,37);
        label(h->water ? "水  -3" : "地狱生命之水  +9",160,206,15,h->water ? MINT : ROSE);
    }
}

void battle_touch_draw(BattleTouch *t,const StoryFlow *s,bool status,bool input)
{
    const Round *r=s->round;
    if (t->revision!=s->deal_revision || t->turn!=r->number || t->phase!=(int)r->phase)
        battle_touch_reset(t);
    t->revision=s->deal_revision;t->turn=r->number;t->phase=r->phase;
    if (input && t->page==TABLE && (s->state==FLOW_TRICKS || s->state==FLOW_DISCARD)) {
        if (!t->fan_ready) t->card=0;
        if (s->state==FLOW_DISCARD) t->selected=true;
        page(t,CARDS);
    }
    bool table=t->page==TABLE;
    if (t->card>=s->cards.count) t->card=0;
    t->visible_cards=s->cards.count;
    t->displayed=input;
    unsigned view=status ? STATUS : t->page;
    if (input && t->last_panel!=view) {
        t->last_panel=view;
        debug_log("PGSD touch panel=%u phase=%d linear=%lu\n",view,(int)r->phase,
                  (unsigned long)linearSpaceFree());
    }
    if (status) { battle_status_hand(t,s);return; }
    if (!original_ui_page((table || t->page==CARDS) ? "lcd_table" : "lcd_battle",0,0,320,240))
        original_ui_dialogue(true,0,0,320,240);
    if (table && r->phase==ROUND_PICK && s->state!=FLOW_SHUFFLE) table_wallet(s);
    else if (table) table_header(t,s,input);
    if (t->page!=TABLE) hand_page(t,s);
    else if (r->phase==ROUND_GROUP) offer_page(t,s,input);
    else if (s->state==FLOW_SHUFFLE) {
        char award[24];
        original_ui_draw("coin",136,64,48,48,true);
        snprintf(award,sizeof award,"%+d",s->coin_delta);
        label(award,160,134,18,PAPER);
    } else cup_page(t,s);
}
