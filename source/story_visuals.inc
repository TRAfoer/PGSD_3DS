/* Top screen only. The event menu owns the buttons on the lower LCD. */
#include "ending_data.h"
#include <math.h>

static void fit_story(const char *line,float x,float y,float size,float max,u32 colour)
{
    if (!*line) return;
    ui_fit(line,x,y,max,size,colour);
}

void original_hud_ending(const StoryFlow *s)
{
    if (!s->ending || s->ending>11) return;
    const OriginalPresentationState *p=original_presentation_state();
    unsigned i=s->ending-1;
    bool full=s->ending>=10;
    C2D_DrawRectSolid(0,0,0,400,240,0xff000000);
    /* The thumbnail and the two full illustrations share a frame, but
     * their caption and name strips have different anchors. */
    if (full) original_ui_draw(p->widget,30,24,340,191,true);
    else original_ui_draw(p->widget,112,69,176,99,true);
    original_ui_draw("frame",0,7,400,225,false);
    original_ui_draw("heading.serif",108,6,184,29,false);
    const char *title=full ? "HAPPY END" : i==2 ? "TRUE END?" : i==8 ? "TRUE END" : "BAD END";
    const u32 jade=C2D_Color32(43,218,142,255);
    centred(title,200,20,13,jade);
    if (full) {
        C2D_DrawRectSolid(32,36,.6f,336,28,0x99000000);
        C2D_DrawRectSolid(50,179,.6f,300,16,0xf3000000);
    }
    fit_story(endings[i].voice,200,49,11,326,0xffffffff);
    centred(endings[i].name,200,187,14,jade);
}

void original_hud_interlude(const StoryFlow *s)
{
    const OriginalPresentationState *p=original_presentation_state();
    C2D_DrawRectSolid(0,0,0,400,240,0xff000000);
    if (p->death_call) {
        float t=fminf(1,p->death_ms/1500.f);
        centred(endings[4].name,200,120,15+5*t,C2D_Color32(190,9,33,(unsigned)(255*t)));
        return;
    }
    if (!s->credits_duration) return;
    unsigned count=sizeof credits/sizeof credits[0];
    float t=fminf(1,(s->now-s->credits_at)/(float)s->credits_duration);
    float y=235-t*(235+count*17);
    for (unsigned i=0;i<count;++i,y+=17) {
        if (y<7 || y>232) continue;
        fit_story(credits[i][0],103,y,10,182,0xffc6bdc7);
        fit_story(credits[i][1],200,y,13,374,0xffffffff);
        fit_story(credits[i][2],297,y,10,182,0xffffffff);
    }
    if (t==1) centred("PUKEY GODDESS SHOT TRICK",200,120,13,0xffffffff);
}

static void key_image(unsigned key,float x,float y,float height,float opacity)
{
    static const char *const path[]={
        "/Game/Bacchus/Art/Prop/Key/T_KEY_I_00_SilverKey",
        "/Game/Bacchus/Art/Prop/Key/T_KEY_I_01_GoldKey",
        "/Game/Bacchus/Art/Prop/Key/T_KEY_I_02_GoddessKey"
    };
    original_ui_key(path[key],x,y,height,opacity);
}

void original_hud_item(const StoryFlow *s,bool down)
{
    unsigned item=s->item_receipt;
    unsigned key=item==DISPLAY_SILVER ? 0 : item==DISPLAY_GOLD ? 1 : 2;
    const char *const *row=item_labels[key];
    const char *text=locale_text(row[2],row[3]);
#ifdef PGSD_BATTLE_TOUCH
    const int x=0;
#else
    const int x=40;
#endif
    C2D_DrawRectSolid(x,0,0,320,240,0xff0e0810u);
    original_ui_page("lcd_battle",x,0,320,240);
    ui_fit(locale_text(row[0],row[1]),x+160,14,124,13,0xffb3f400u);
    /* Separate the dark stem of the fragment from the charcoal panel. */
    for (int r=54;r>=10;r-=4)
        C2D_DrawCircleSolid(x+160,82,.45f,r,C2D_Color32(255,231,165,10));
    key_image(key,x+160,82,100,1);
    if (original_ui_text_width(text,13)<=252)
        ui_fit(text,x+160,155,252,13,0xffffffff);
    else ui_paragraph(text,x+34,139,252,43,13,0xffffffff);
    original_ui_button(down ? 2 : 1,x+92,184,136,34);
    ui_fit("A   OK",x+160,down ? 202 : 200,112,14,0xffffffff);
    float t=fminf(1,(s->now-s->receipt_at)/200.f);
    if (t<1) C2D_DrawRectSolid(x,0,.96f,320,240,C2D_Color32(0,0,0,(unsigned)(255*(1-t*t*(3-2*t)))));
}

void original_hud_story_effects(const StoryFlow *s,unsigned choice)
{
    const OriginalPresentationState *p=original_presentation_state();
#ifndef PGSD_BATTLE_TOUCH
    if (s->item_receipt) { original_hud_item(s,false);return; }
#endif
    if (p->fullscreen_visible || p->ui_visible&PRESENT_UI_ENDING) return;
    if (p->ghost && p->comic_mode) {
        float size=p->ghost_size;
        original_ui_soul(p->ghost,s->now,p->ghost_x-size/2,p->ghost_y-size/2,size);
    }
    if (p->glow) {
        static const int xyh[][3]={{48,133,77},{108,110,81},{320,129,77}};
        float a=fminf(1,p->glow_ms/800.f);
        for (unsigned i=0;i<3 && i<p->glow;i++) {
            float x=xyh[i][0],y=xyh[i][1],h=xyh[i][2];
            for (int r=42;r>=8;r-=4)
                C2D_DrawCircleSolid(x,y,.45f,r,C2D_Color32(255,231,165,(unsigned)(12*a)));
            key_image(i,x,y,h*(.8f+.2f*a),a);
        }
    }
    if (s->pickup) {
        /* Release from the mouth during the forward movement, not from
         * the top edge of the screen. Keep the trigger live throughout. */
        float t=fminf(1,fmaxf(0,((float)(s->now-s->pickup_at)-120)/540.f));
        float a=fminf(1,t*2.2f);
        a=a*a*(3-2*a);
        float y=119+46*t*t*(3-2*t);
        if (s->pickup==1) key_image(2,200,y,76*(.55f+.45f*a),a);
        else {
            key_image(0,200+46*t,y,68*(.55f+.45f*a),a);
            key_image(1,200-46*t,y,68*(.55f+.45f*a),a);
        }
    }
    if (s->fate && !p->comic_mode) {
        unsigned focus=original_events_fate_focus(choice);
        for (unsigned i=0;i<2;i++) {
            bool selected=focus==i;
            float x=i ? 250 : 150;
            float lift=selected ? 7+1.5f*sinf(s->now*.008f) : 0;
            original_ui_fate_cup(selected,x,181-lift,selected ? (i ? -.28f : .28f) : 0);
            const char *text=i ? EVE_240_CHOICE_CONTINUE : EVE_240_CHOICE_CLOSE;
            float size=selected ? 16 : 14;
            ui_fit(text,x+1,141-lift,94,size,0xff000000);
            ui_fit(text,x,140-lift,94,size,0xffffffff);
        }
    }
}
