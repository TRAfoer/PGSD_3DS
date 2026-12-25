#include "original_menu_touch.h"
#include "original_ui.h"
#include "original_events.h"
#include "audio.h"
#include <citro2d.h>
#include <stdlib.h>

typedef struct { int x,y,right,bottom; } MenuRect;
#include "menu_hits.h"

enum { BACK=10, SLIDE=20, DECREASE=30, INCREASE=40 };

static bool inside(MenuRect r,int x,int y,int dx,int dy)
{
    return x>=r.x-dx && x<r.right+dx && y>=r.y-dy && y<r.bottom+dy;
}

static int choice_y(int row,int count)
{
    int step=count<=4 ? 48 : 232/count;
    return 120+(2*row+1-count)*step/2;
}

static float choice_scale(int count)
{
    return count<=5 ? 1.f : (232.f/count-2)/38.f;
}

static int hit(MenuPanel view,int count,int x,int y)
{
    switch (view) {
    case PANEL_ITEM:
        return x>=92 && x<228 && y>=184 && y<218 ? 0 : -1;
    case PANEL_COMIC:
        return x>=202 && y>=184 ? BACK : 0;
    case PANEL_INTRO:case PANEL_TITLE_SCRIPT:case PANEL_DOOR:
    case PANEL_DIALOGUE:case PANEL_GLASS:
        return 0;
    case PANEL_TITLE:
        for (int i=0;i<6;++i)
            if (inside(title_hits[i],x,y,12,1)) return i;
        break;
    case PANEL_PAUSE:
        for (int i=0;i<5;++i)
            if (inside(pause_hits[i],x,y,6,i==4 ? 7 : 4)) return i;
        break;
    case PANEL_SOUND:
        for (int i=0;i<7;++i) {
            int shift=locale_current() && i<4 ? (i<2 ? 17 : 35) : 0;
            if (shift && inside(sound_hits[i],x,y-shift+15,2,1)) return i;
            if (!inside(sound_hits[i],x,y-shift,2,i==6 ? 2 : i<4 ? 4 : 7)) continue;
            if (i>=4) return i;
            if (x<tracks[i].x-9) return i; /* Label selects without changing volume. */
            if (x<tracks[i].x) return DECREASE+i;
            if (x>tracks[i].right) return INCREASE+i;
            return SLIDE+i;
        }
        break;
    case PANEL_OVERWRITE:case PANEL_CONFIRM:
        for (int i=0;i<2;++i)
            if (inside(confirm_hits[i],x,y,4,3)) return i;
        break;
    case PANEL_CHALLENGE:
        if (inside((MenuRect){121,183,199,209},x,y,5,4)) return BACK;
        count=2;
        /* fall through */
    case PANEL_OPTIONS:
        if (view==PANEL_OPTIONS && x<48 && y<35) return TOUCH_OPEN_MENU;
        if (abs(x-160) < (choice_hit[0].right-choice_hit[0].x)*.5f*choice_scale(count)) {
            int h=count<=4 ? 21 : 114/count;
            for (int i=0;i<count;++i)
                if (abs(y-choice_y(i,count))<h) return i;
        }
        break;
    case PANEL_WALK:case PANEL_TALK:case PANEL_INSPECT:
        if (x<48 && y<35) return TOUCH_OPEN_MENU;
        if (view!=PANEL_WALK && x>=40 && x<280 && y>=174 && y<218) return 0;
        break;
    default:break;
    }
    return -1;
}

unsigned menu_touch_input(MenuTouch *t,MenuPanel panel,unsigned count,unsigned *focus,
                          unsigned keys,int *level)
{
    unsigned buttons=keys&~KEY_TOUCH;
    *level=-1;
    if (t->owner!=panel || t->count!=count || panel==PANEL_NONE)
        *t=(MenuTouch){.owner=panel,.count=count};
    if (buttons) {
        if (t->active && focus && t->down<BACK) *focus=t->previous;
        t->active=false;
        return buttons;
    }
    if (hidKeysHeld()&KEY_TOUCH) {
        touchPosition p;
        hidTouchRead(&p);
        int target=hit(panel,count,p.px,p.py);
        if (keys&KEY_TOUCH) {
            t->down=target;
            t->active=target>=0;
            if (t->active && focus && target!=BACK && target!=TOUCH_OPEN_MENU) {
                t->previous=*focus;
                unsigned row=target>=SLIDE ? target%10 : target;
                if (*focus!=row) audio_play(SFX_MOVE);
                *focus=row;
            }
        }
        if (!t->active) return 0;
        if (t->down>=SLIDE && t->down<DECREASE) {
            /* Lock to the initial channel through the drag. Pulling past
             * either end reaches 0 or 100 without hitting another control. */
            MenuRect r=tracks[t->down-SLIDE];
            int span=r.right-r.x-4, x=p.px-r.x-2;
            *level=x<=0 ? 0 : x>=span ? 100 : ((x*20+span/2)/span)*5;
        } else if (target!=t->down) {
            if (focus && t->down!=BACK && t->down!=TOUCH_OPEN_MENU) *focus=t->previous;
            t->active=false;
        }
        return 0;
    }
    if (!t->active) return 0;
    t->active=false;
    if (!(hidKeysUp()&KEY_TOUCH)) return 0;
    if (t->down==TOUCH_OPEN_MENU) return KEY_START;
    if (t->down==BACK) return KEY_B;
    if (panel==PANEL_SOUND) {
        if (t->down>=INCREASE) return KEY_RIGHT;
        if (t->down>=DECREASE) return KEY_LEFT;
        if (t->down>=SLIDE || t->down<4) return 0;
    }
    return KEY_A;
}

void menu_draw_choices(unsigned focus,unsigned count)
{
    if (!count) return;
    float scale=choice_scale(count);
    for (unsigned i=0;i<count;++i) {
        float y=choice_y(i,count);
        bool selected=i==focus%count;
        original_ui_page(selected ? "lcd_choice_focus" : "lcd_choice",
                         160-160*scale,y-120*scale,320*scale,240*scale);
        const char *text=original_events_choice_text(i);
        ui_fit(text,160,y-1,208*scale,13,selected ? 0xffffffffu : 0xff5a504bu);
    }
}
