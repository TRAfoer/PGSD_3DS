#include "original_hud.h"
#include "original_ui.h"
#include "original_presentation.h"
#include <citro2d.h>
#include <stdio.h>

/* The only viewport transform here is the fit from 1920x1080 to 400x225.
 * Template positions, brushes and labels are compiled in runtime_widgets.py. */
static void layer(const char *name)
{
    original_ui_page(name,0,7,400,225);
}

/* Menu geometry never changes the gameplay HUD or story choice canvas. */
typedef struct {
    const char *prefix;
    float width,height,top,offset_y;
    float coin,round,stats;
    float row_x,row_step,value,track,length;
} MenuLayout;
static const MenuLayout upper_layout={
    .prefix="",.width=400,.height=225,.top=7,
    .row_x=150,.row_step=830,.value=371,.track=401,.length=341
};
static const MenuLayout *layout=&upper_layout;
#ifdef PGSD_DUAL_MENU
#include "lower_layout.h"
void original_hud_use_lower_menu(void) { layout=&lower_layout; }
#endif

static void menu_page(const char *name,float dy)
{
    char alias[48];
    snprintf(alias,sizeof alias,"%s%s",layout->prefix,name);
    original_ui_page(alias,0,layout->top+dy,layout->width,layout->height);
}

static void centred(const char *label,float x,float y,float pixels,uint32_t colour)
{
    ui_fit(label,x,y,layout->width-68,pixels,colour);
}

#include <string.h>
#include "story_visuals.inc"

void original_hud_victory(const StoryFlow *s)
{
    const Victory *v=&s->victory;
    unsigned ui=original_presentation_state()->ui_visible;
    unsigned age=s->now-v->sparks_at,fade=s->now-v->stop_at;
    if (v->sparks && (!v->stopping || fade<400)) {
        for (unsigned i=0;i<24;i++) {
            unsigned delay=i*16;
            if (age<delay) break;
            float t=((age-delay)%1250)/1250.f;
            float x=(v->side ? 100 : 200)+((int)(i*37%113)-56)*(.45f+t);
            float y=187-(80+i%5*14)*t;
            float alpha=t<.3f ? t/.3f : (1-t)/.7f;
            if (v->stopping) alpha*=1-fade/400.f;
            C2D_DrawCircleSolid(x,y,0,3,C2D_Color32(60,255,209,(unsigned)(55*alpha)));
            C2D_DrawCircleSolid(x,y,0,1,C2D_Color32(220,255,237,(unsigned)(255*alpha)));
        }
    }
    if (v->paid && (ui&PRESENT_UI_COIN)) {
        char text[24];
        unsigned elapsed=s->now-v->paid_at;
        unsigned left=elapsed<400 ? (400-elapsed)*v->payout/400 : 0;
        original_ui_draw("money",7,37,100,24,false);
        snprintf(text,sizeof text,"%u",(unsigned)s->save.coins-left);
        centred(text,45,49,14,0xffffffffu);
        if (v->payout) {
            snprintf(text,sizeof text,"+%u",v->payout);
            centred(text,131,49,13,C2D_Color32(51,255,190,255));
        }
    }
    if (ui&PRESENT_UI_OVERKILL) {
        original_ui_draw("dialogue.fam",7,67,106,18,false);
        ui_fit("超醉加成",60,76,98,13,0xffffffffu);
    }
}

static void indexed_layer(const char *base,unsigned focus)
{
    char alias[32];
    snprintf(alias,sizeof(alias),"%s_%u",base,focus);
    menu_page(alias,0);
}

#ifdef PGSD_LOCALE
#include "settings_draw.inc"
#endif

static void sound_menu(const GameMenu *menu,bool muted)
{
#ifdef PGSD_LOCALE
    indexed_layer("volume",menu->tab==1 ? menu->focus : 0);
    settings_draw(menu);
    if (menu->tab!=1) return;
#else
    indexed_layer("volume",menu->focus);
#endif
    /* WB_Setting_VolumeRow retains its 18x26 brush on both LCDs. */
    const float s=400.f/1920;
    for (unsigned i=0;i<4;++i) {
        unsigned value=(!i && muted) ? 0 : menu->volume[i];
        float x=layout->row_x+(i%2)*layout->row_step,y=layout->offset_y+(i/2)*96.f;
        char label[12];
        snprintf(label,sizeof label,"%u",value);
        float size=locale_current() ? 10.f : 7.5f;
        if (locale_current()) y+=(i<2 ? 17 : 35)*4.8f;
        float end=(layout->value+x)*s-(locale_current() ? 12 : 0);
        original_ui_text(label,end-original_ui_text_width(label,size),layout->top+(489+y)*s-size*.5f,
                         25,size,0xffffffffu);
        C2D_DrawRectSolid((x+layout->track+(layout->length-18)*value/100.f)*s,
            layout->top+(476+y)*s,.5f,18*s,26*s,
            menu->focus==i ? C2D_Color32(149,255,211,255) : C2D_Color32(0,244,179,255));
    }
}

void original_hud_title(unsigned focus,const GameMenu *menu,bool muted)
{
    if (menu->page==MENU_VOLUME) { sound_menu(menu,muted);return; }
#ifdef PGSD_LOCALE
    if (menu->about) { credits_draw();return; }
#endif
    indexed_layer("title",focus);
#ifdef PGSD_LOCALE
    if (menu->page==MENU_ROOT) {
        C2D_DrawRectSolid(69,216,.5f,182,21,C2D_Color32(9,5,12,225));
        ui_fit("SELECT   周边与制作人员",160,226,178,13,0xffffffffu);
    }
#endif
    if (menu->page==MENU_TITLE_QUIT) indexed_layer("title_quit",menu->focus);
}

void original_hud_challenge(unsigned mode,unsigned focus,unsigned round)
{
    if (mode==2) {
        menu_page(focus ? "challenge_confirm_1" : "challenge_confirm_0",0);
        return;
    }
    if (mode!=1) return;
    /* WB_Title.ChoiceDialogDim and the two WB_ChoiseSimple choices in
     * ChallengeChoice: GetChallengeContinueLabel, then SYS_05BTN_TTL_000. */
    C2D_DrawRectSolid(0,layout->top,.5f,layout->width,layout->height,0xe6000000u);
    char resume[160];
    snprintf(resume,sizeof resume,"%s  (%s %u)",ui_label("继续游戏"),ui_label("轮"),round);
    const float scale=400.f/1920.f;
    for (unsigned i=0;i<2;++i) {
        bool selected=focus==i;
        bool lower=layout!=&upper_layout;
        float dy=(i-.5f)*(lower ? 48.f : 81.5f*scale);
        menu_page(selected ? "choice_focus" : "choice",dy);
        ui_fit(i ? "新游戏" : resume,layout->width/2,layout->top+layout->height/2+dy-4*scale,208,
                lower ? 13.f : 24.f*96/72*scale,
                selected ? 0xffffffffu : 0xff5a504bu);
    }
}

void original_hud_challenge_bonus(unsigned coins,int delta,unsigned age,int base,int rare,
                                  unsigned multiplier10,unsigned bonus,bool bottles)
{
    const float s=400.f/1920.f;
    char value[32];
    layer(bottles ? "challenge_bonus" : "challenge_coin");
    if (delta && age<900) {
        if (age<400) coins-=(int64_t)delta*(400-age)/400;
        snprintf(value,sizeof value,"%+d",delta);
        centred(value,315*s,7+392*s,40.5f*96/72*s,0xffffffffu);
    }
    snprintf(value,sizeof value,"%u",coins);
    centred(value,196*s,7+448*s,40.5f*96/72*s,0xffffffffu);
    if (!bottles) return;

    /* WB_MainGame_DrinkDeckBonus. Static labels and the coin are already
     * on the layer, so only the live numeric slots use the glyph cache. */
    const float px=24.f*96/72*s;
    snprintf(value,sizeof value,"%d",base);
    original_ui_text(value,722*s,7+816*s-px*.5f,80*s,px,0xffffffffu);
    snprintf(value,sizeof value,"%d",rare);
    original_ui_text(value,690*s,7+870*s-px*.5f,110*s,px,0xffffffffu);
    snprintf(value,sizeof value,"%u.%u",multiplier10/10,multiplier10%10);
    original_ui_text(value,922*s,7+816*s-px*.5f,225*s,px,0xffffffffu);
    snprintf(value,sizeof value,"+ %u",bonus);
    original_ui_text(value,1268*s,7+843*s-24*s,160*s,48*s,0xffffffffu);
}

static unsigned shown_level,shown_round;

void original_hud_level_round(unsigned level,unsigned round)
{
    shown_level=level;
    shown_round=round;
}

static void level_round(bool battle)
{
    /* WB_MainGame_RountTurnCount and WB_SearchLevelRoundBanner centre a
     * horizontal row with a 20-unit gap on the 500 x 34.5 white strip. */
    layer(battle ? "battle_round" : "search_round");
    char number[96],round[96];
    snprintf(number,sizeof number,"%s %u",ui_label("等级"),shown_level);
    const char *level=shown_level==5 ? ui_label("地狱的99场对决") : number;
    snprintf(round,sizeof round,"%s %u",ui_label("轮"),shown_round);
    const float scale=400.f/1920.f, px=15.75f*96/72*scale;
    float x=1620*scale, y=7+((battle ? 209.75f : 207.f)+17.25f)*scale;
    if (locale_current()) {
        char full[208];
        snprintf(full,sizeof full,"%s  %s",level,round);
        ui_fit(full,x,y,99,7,0xff000000u);
        return;
    }
    float a=original_ui_text_width(level,px),b=original_ui_text_width(round,px);
    centred(level,x-(b+20*scale)*.5f,y,px,0xff000000u);
    centred(round,x+(a+20*scale)*.5f,y,px,0xff000000u);
}

static void pause_stats(const StoryFlow *story)
{
    if (story->state==FLOW_NONE || !story->save.level) return;
    const StorySave *save=&story->save;
    const float s=400.f/1920;
    unsigned xp,next;
    int cap;
    unsigned level=story_player_level(story,&xp,&next,&cap);
    char text[224];
    snprintf(text,sizeof text,"%u",(unsigned)save->coins);
    float width=original_ui_text_width(text,11.f);
    float y=layout->top+layout->offset_y*s,dx=layout->stats*s;
    float round_x=(1470+layout->round)*s;
    centred(text,(270+layout->coin)*s,y+217*s,width>44 ? 11*44/width : 11,0xffffffffu);
    if (story->challenge)
        snprintf(text,sizeof text,"%s  %s %u",ui_label("地狱的99场对决"),ui_label("轮"),(unsigned)save->level_wins+1);
    else snprintf(text,sizeof text,"%s %u  %s %u",ui_label("等级"),(unsigned)save->level,ui_label("轮"),(unsigned)save->level_wins+1);
    ui_fit(text,round_x,y+202*s,92,5.8f,0xff000000u);
    if (story->table && !story->preview && story->round->number>0) {
        snprintf(text,sizeof text,"TURN %d",story->round->number);
        centred(text,round_x,y+255*s,8,0xffffffffu);
        cap=story->round->player_limit;
    }
    snprintf(text,sizeof text,"%u",level);
    bool lower=layout!=&upper_layout;
    centred(text,dx+(lower ? 600 : 574)*s,y+(lower ? 355 : 367)*s,lower ? 16 : 18,0xffffffffu);
    centred("/20",dx+(lower ? 694 : 660)*s,y+(lower ? 377 : 400)*s,8,0xffffffffu);
    if (next) {
        snprintf(text,sizeof text,"%u/%u",xp,next);
        centred(text,dx+(lower ? 640 : 605)*s,y+(lower ? 435 : 427)*s,lower ? 6 : 5,0xffffffffu);
    }
    snprintf(text,sizeof text,"%d",cap);
    centred(text,dx+722*s,y+484*s,7,0xffffffffu);
    snprintf(text,sizeof text,"%u",(unsigned)save->lives);
    centred(text,dx+722*s,y+532*s,7,0xffffffffu);
}

void original_hud_pause(const GameMenu *menu,const StoryFlow *story,bool muted)
{
    if (menu->page==MENU_VOLUME) { sound_menu(menu,muted);return; }
    if (menu->page==MENU_TRICKS) { indexed_layer("trick",menu->focus);return; }
    indexed_layer("pause",menu->row);
    pause_stats(story);
    if (menu->page==MENU_TO_TITLE) indexed_layer("pause_title",menu->focus);
    if (menu->page==MENU_QUIT) indexed_layer("pause_quit",menu->focus);
}

void original_hud_play(const Round *r,const Hub *h,unsigned phase_ms,bool status_check,bool lower_menu)
{
    const OriginalPresentationState *state=original_presentation_state();
    if (!state->world_visible || *state->image) return;
    if (!lower_menu && (state->ui_visible&PRESENT_UI_HUD)) layer("menu_open");
    if (h->mode!=MATCH) {
        if (shown_level && (state->ui_visible&PRESENT_UI_HUD)) level_round(false);
        return;
    }
    if (state->ui_visible&PRESENT_UI_HUD) {
        if (shown_level) level_round(true);
        else layer("round_info");
        char turn[12];
        int count=snprintf(turn,sizeof(turn),"%d",r->number);
        for (int i=0;i<count;++i) {
            char id[]="turn_0";
            id[5]=turn[i];
            /* Font_Heading at 48 pt, half-scale, then the 400/1920 fit. */
            original_ui_page(id,(i-(count-1)*.5f)*3.75f,7,400,225);
        }
    }
    bool pick=r->phase==ROUND_PICK;
    if (pick && status_check) { layer("status_back");return; }
    if (pick && (state->ui_visible&PRESENT_UI_HUD)) layer("status_check");
    /* WB_MainGame_SelectGlassGuide.In / Out: zero-tangent cubic, 9000 ticks. */
    if (pick || (r->phase==ROUND_REVEAL && phase_ms<150)) {
        float t=phase_ms>=150 ? 1 : phase_ms/150.f;
        float alpha=t*t*(3-2*t);
        if (!pick) alpha=1-alpha;
        original_ui_layer("select_glass",0,7,400,225,alpha);
    }
}
