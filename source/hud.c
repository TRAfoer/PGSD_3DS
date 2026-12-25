#include "hud.h"
#include <citro2d.h>
#include <math.h>
#include "ui_ids.h"
#include "ui_anim.h"

#define RGB(x) C2D_Color32(((x)>>16)&255, ((x)>>8)&255, (x)&255, 255)
#define INK RGB(0x172039)
#define PAPER RGB(0xf6f7ff)
#define MUTED RGB(0xc2cee2)
#define AMBER RGB(0xffd474)
#define TEAL RGB(0x72e3cc)
#define CORAL RGB(0xff9a89)
#define SLATE RGB(0x354662)
#define BACK RGB(0x10182b)

static C2D_SpriteSheet sheet;
static C2D_Image image[UI_COUNT];

bool hud_init(void)
{
    sheet = C2D_SpriteSheetLoad("romfs:/ui.t3x");
    if (!sheet || C2D_SpriteSheetCount(sheet) != UI_COUNT) return false;
    for (int i = 0; i < UI_COUNT; ++i) image[i] = C2D_SpriteSheetGetImage(sheet, i);
    C3D_TexSetFilter(image[0].tex, GPU_NEAREST, GPU_NEAREST);
    return true;
}

void hud_close(void)
{
    if (sheet) C2D_SpriteSheetFree(sheet);
    sheet = NULL;
}

static void tile(Sprite id, int x, int y, int w, int h)
{
    const C2D_Image im = image[id];
    C2D_DrawImageAt(im, x, y, 0.5f, NULL, (float)w / im.subtex->width, (float)h / im.subtex->height);
}

static void label(Sprite id, int x, int y, u32 tint)
{
    const C2D_Image im = image[id];
    C2D_ImageTint color;
    C2D_PlainImageTint(&color, tint, 1);
    C2D_DrawImageAt(im, x - im.subtex->width/2, y - im.subtex->height/2, 0.5f, &color, 1, 1);
}

static void rect(int x, int y, int w, int h, u32 c)
{
    C2D_DrawRectSolid(x, y, 0.5f, w, h, c);
}

static void number(int value, int x, int y, u32 color, bool large)
{
    int digits[10], count = 0;
    do {
        digits[count++] = value % 10;
        value /= 10;
    } while (value > 0);
    int step = large ? 13 : 10;
    x -= (count-1)*step/2;
    while (count) {
        label(UI_DIGIT_0 + 2*digits[--count] + large, x, y, color);
        x += step;
    }
}

static Sprite heat_sprite(int value, bool small)
{
    return UI_VALUE_0 + (value+1)*2 + small;
}

static bool shown(const Round *r, int i)
{
    // Keep the unselected value covered until both moving cups are in view.
    if (r->phase == ROUND_REVEAL && i != r->peek)
        return r->reveal_ms >= (i == r->pick ? 180 : i == r->cpu_pick ? 420 : 680);
    return round_visible(r, i) != ROUND_HIDDEN;
}

static void opponent(const Round *r, unsigned phase_ms, unsigned time_ms)
{
    // Keep all text outside the portrait so a replacement can use the full slot.
    int y = 24;
    if (r->phase == ROUND_REVEAL)
        y -= lroundf(10 * sinf((float)M_PI * r->reveal_ms / ROUND_REVEAL_MS));
    Sprite pose = r->phase == ROUND_REVEAL ? UI_TILE_PORTRAIT_ACTION :
                  r->phase == ROUND_OVER ? UI_TILE_PORTRAIT_END : UI_TILE_PORTRAIT_IDLE;
    unsigned state = r->phase == ROUND_REVEAL ? ANIM_CHEERS :
                     r->phase == ROUND_OVER ? (r->cpu_heat >= ROUND_LIMIT ? ANIM_LOSE : ANIM_WIN) : ANIM_IDLE;
    const UiAnimation *clip = &ui_animation[state];
    if (clip->count) {
        unsigned frame = (state == ANIM_IDLE ? time_ms : phase_ms) / clip->frame_ms;
        if (clip->loop) frame %= clip->count;
        else if (frame >= clip->count) frame = clip->count - 1;
        tile((Sprite)(clip->first + frame), 140, 2, 120, 108);
    } else tile(pose, 156, y, 88, 78);
}

static void gauge(int x, Sprite who, int heat, int limit, u32 color)
{
    rect(x, 6, 124, 38, BACK);
    label(who, x+23, 19, color);
    number(heat, x+67, 19, PAPER, false);
    label(UI_SEPARATOR, x+84, 19, MUTED);
    number(limit, x+103, 19, MUTED, false);
    for (int j=0; j<limit; j++)
        rect(x+7+110*j/limit, 32, 110*(j+1)/limit-110*j/limit-2, 5, j < heat ? color : SLATE);
}

static void button(int col, Sprite key, Sprite caption, bool enabled)
{
    int x = 8+col*128;
    bool primary = col == 2 && enabled;
    u32 ink = !enabled ? RGB(0x8695ae) : primary ? INK : PAPER;
    u32 fill = !enabled ? RGB(0x222d45) : primary ? AMBER : SLATE;
    rect(x, 208, 120, 28, fill);
    rect(x+6, 212, 20, 20, ink);
    label(key, x+16, 222, fill);
    label(caption, x+72, 222, ink);
}

static void help(bool match, bool muted)
{
    rect(0,0,400,240,C2D_Color32(7,11,22,180));
    rect(32,13,336,182,C2D_Color32(16,24,43,225));
    label(UI_TITLE_HELP,200,32,AMBER);
    rect(50,50,300,1,SLATE);
    Sprite first = match ? UI_TIP_INFO1 : UI_HUB_H1;
    for (int i=0; i<6; i++) label(first+i,200,67+22*i, i<3 ? PAPER : MUTED);
    button(0,UI_KEY_X,UI_BTN_EXIT,true);
    button(1,UI_KEY_Y,muted ? UI_BTN_UNMUTE : UI_BTN_MUTE,true);
    button(2,UI_KEY_A,UI_BTN_RESUME,true);
}

static void wallet(const Hub *h)
{
    const Progress *p = &h->profile;
    rect(8,6,384,27,BACK);
    label(UI_HUB_STARS,32,19,AMBER);
    number(p->stars,78,19,AMBER,false);
    label(UI_HUB_WINS,136,19,MUTED);
    number(p->wins,181,19,PAPER,false);
    label(UI_SEPARATOR,210,19,MUTED);
    number(p->games,239,19,PAPER,false);
    label(UI_HUB_NEW+h->save,344,19,h->save == SAVE_FAILED ? CORAL : TEAL);
}

static void upgrade_menu(const Hub *h)
{
    rect(8,36,384,166,BACK);
    const Progress *p = &h->profile;
    for (Upgrade i=UP_COINS; i<UP_COUNT; ++i) {
        int y = 40 + i*45;
        unsigned cost = progress_cost(p,i);
        bool chosen = h->choice == i;
        rect(12,y,376,42,chosen ? RGB(0x304565) : RGB(0x1d2a45));
        if (chosen) rect(12,y,4,42,AMBER);
        label(UI_HUB_COINS_UP+i,60,y+13,chosen ? AMBER : PAPER);
        for (unsigned j=0; j<3; ++j)
            rect(106+18*j,y+10,14,6,j<p->level[i] ? TEAL : RGB(0x566988));
        label(UI_HUB_COINS_DESC+i,106,y+30,MUTED);
        if (cost) {
            u32 tint = p->stars >= cost ? AMBER : CORAL;
            label(UI_HUB_COST,280,y+21,tint);
            number(cost,311,y+21,tint,false);
            label(UI_HUB_STARS,342,y+21,tint);
        } else label(UI_HUB_FULL,330,y+21,TEAL);
    }
    unsigned price = progress_cost(p,h->choice);
    bool allowed = price && price <= p->stars;
    Sprite tip = h->choice==UP_BONUS ? UI_HUB_IMMEDIATE : UI_HUB_TIMING;
    if (h->note == NOTE_PAID) tip=UI_HUB_DONE;
    if (h->note == NOTE_POOR) tip=UI_HUB_LACK;
    if (h->note == NOTE_MAX) tip=UI_HUB_MAXED;
    label(tip,200,187,h->note == NOTE_PAID ? TEAL : PAPER);
    button(0,UI_KEY_B,UI_BTN_BACK,true);
    button(1,UI_KEY_Y,UI_BTN_NEXT_UP,true);
    button(2,UI_KEY_A,allowed ? UI_BTN_BUY : price ? UI_BTN_POOR : UI_BTN_MAX,allowed);
}

static void lounge(const Hub *h)
{
    wallet(h);
    if (h->mode == WORKSHOP) {
        upgrade_menu(h);
        return;
    }
    Spot spot = lounge_target(&h->player);
    u32 color = spot == SPOT_NONE ? MUTED : AMBER;
    rect(195,119,11,2,color);
    rect(199,115,2,10,color);
    rect(8,37,96,23,BACK);
    label(UI_HUB_CAFE,56,48,TEAL);
    rect(296,37,96,23,BACK);
    label(UI_PAUSE,344,48,PAPER);
    Sprite tip = h->suspended ? UI_HUB_IN_GAME : UI_HUB_VISIT;
    if (h->note == NOTE_GIFT) tip = UI_HUB_GET_GIFT;
    if (h->note == NOTE_EMPTY) tip = UI_HUB_NO_GIFT;
    if (h->note == NOTE_FAR) tip = UI_HUB_NO_TARGET;
    if (h->note == NOTE_RESULT) tip = UI_HUB_EARNED;
    rect(80,177,240,24,BACK);
    label(tip,200,189,h->note != NOTE_NONE ? AMBER : PAPER);
    Sprite action = UI_BTN_FAR;
    if (spot == SPOT_TABLE) action = h->suspended ? UI_BTN_RESUME : UI_BTN_PLAY;
    if (spot == SPOT_UPGRADE) action = UI_BTN_SHOP;
    if (spot == SPOT_GIFT) action = h->profile.gift_taken ? UI_BTN_TAKEN : UI_BTN_CLAIM;
    button(0,UI_KEY_Y,UI_BTN_CYCLE,true);
    button(1,UI_KEY_X,UI_BTN_SHOP,true);
    button(2,UI_KEY_A,action,spot != SPOT_NONE && action != UI_BTN_TAKEN);
}

static void match(const Round *r, const Hub *h, const CupAnchor anchors[3])
{
    gauge(8,UI_YOUR,r->player_heat,r->player_limit,TEAL);
    gauge(268,UI_OPP,r->cpu_heat,ROUND_LIMIT,CORAL);
    rect(8,48,124,46,BACK);
    label(UI_ROUND,30,60,MUTED);
    number(r->number,58,60,PAPER,false);
    label(UI_COINS,91,60,AMBER);
    number(r->coins,118,60,AMBER,false);
    Sprite title=UI_TITLE_GROUP;
    if (r->phase==ROUND_PICK) title=r->peek>=0 ? UI_OPEN : UI_TITLE_SELECT;
    if (r->phase==ROUND_REVEAL) title=UI_TITLE_REVEAL;
    if (r->phase==ROUND_RESULT) title=UI_TITLE_RESULT;
    if (r->phase==ROUND_OVER) title=r->player_heat<r->player_limit ? UI_TITLE_WIN :
                                  r->cpu_heat<ROUND_LIMIT ? UI_TITLE_LOSS : UI_TITLE_TIE;
    label(title,70,81,PAPER);

    if (r->phase==ROUND_GROUP || r->phase==ROUND_PICK) {
        // Keep sorted clues separate from the hidden left-to-right cup order.
        rect(268,48,124,46,BACK);
        label(UI_HEAT,330,60,MUTED);
        for (int i=0;i<3;++i) label(heat_sprite(r->combo[i],true),290+40*i,81,AMBER);
    } else {
        Sprite line=UI_LINE_REVEAL;
        if (r->phase==ROUND_RESULT) line=round_visible(r,r->cpu_pick)>=3 ? UI_LINE_WARM : UI_LINE_SAFE;
        if (r->phase==ROUND_OVER) line=title==UI_TITLE_WIN ? UI_LINE_WIN :
                                       title==UI_TITLE_LOSS ? UI_LINE_LOSS : UI_LINE_TIE;
        rect(268,48,124,46,BACK);
        C2D_DrawTriangle(260,71,BACK, 268,65,BACK, 268,77,BACK, 0.5f);
        label(line,330,71,PAPER);
    }
    for (int i=0;i<3;++i) {
        int x=lroundf(anchors[i].x), y=lroundf(anchors[i].y);
        if (shown(r,i)) label(heat_sprite(round_visible(r,i),true),x,y,INK);
        else number(i+1,x,y,INK,true);
        if (r->phase==ROUND_PICK && r->focus==i)
            C2D_DrawTriangle(x-8,y-48,AMBER, x+8,y-48,AMBER, x,y-40,AMBER, .5f);
        if (r->phase>=ROUND_REVEAL && (i==r->pick || i==r->cpu_pick)) {
            rect(x-32,110,64,18,BACK);
            label(i==r->pick ? UI_YOU_PICK : UI_CPU_PICK,x,119,i==r->pick ? TEAL : CORAL);
        }
    }
    switch (r->phase) {
    case ROUND_GROUP:
        button(0,UI_KEY_B,UI_BTN_HUB,true);
        button(1,UI_KEY_X,r->coins ? UI_BTN_SWAP : UI_BTN_NO_COINS,r->coins>0);
        button(2,UI_KEY_A,UI_BTN_DEAL,true);
        break;
    case ROUND_PICK:
        button(0,UI_KEY_B,r->peek>=0 ? UI_BTN_LOCKED : UI_BTN_BACK,r->peek<0);
        button(1,UI_KEY_Y,r->peek>=0 ? UI_BTN_USED : UI_BTN_PEEK,r->peek<0);
        button(2,UI_KEY_A,UI_BTN_PICK,true);
        break;
    case ROUND_REVEAL:
        button(2,UI_KEY_A,UI_BTN_SKIP,r->reveal_ms>=ROUND_SKIP_MS);
        break;
    case ROUND_RESULT:
        button(2,UI_KEY_A,UI_BTN_NEXT,true);
        break;
    case ROUND_OVER:
        rect(8,208,120,28,BACK);
        label(UI_HUB_REWARD,54,222,AMBER);
        number(h->reward,102,222,AMBER,true);
        button(1,UI_KEY_X,UI_BTN_HUB,true);
        button(2,UI_KEY_A,UI_BTN_RESET,true);
        break;
    }
}

void hud_single(const Round *r,const Hub *h,const CupAnchor anchors[3],
                bool paused,bool muted,unsigned phase_ms,unsigned time_ms)
{
    if (h->mode==MATCH) {
        opponent(r,phase_ms,time_ms);
        match(r,h,anchors);
    } else lounge(h);
    if (paused) help(h->mode==MATCH,muted);
}
