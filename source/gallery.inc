/* Title-only viewer. It owns neither a game session nor event scripts. */
typedef struct { const char *key,*label; unsigned ms; } GalleryItem;
typedef struct { const char *name; unsigned first,count; } GalleryGroup;
#include "gallery_data.h"

enum { G_ROWS=4, G_MOTION=1,G_VOICE,G_PREV,G_NEXT,G_PAGE_BACK,G_PAGE_NEXT,G_BACK,G_PLAY,G_ROW };
static struct {
    bool active,voice,paused,failed;
    unsigned group[2],row[2],elapsed,remaining,press;
} gallery;

static const GalleryGroup *gallery_group(bool voice)
{
    return (voice ? voices_groups : motions_groups)+gallery.group[voice];
}

static const GalleryItem *gallery_item(bool voice)
{
    return (voice ? voices : motions)+gallery_group(voice)->first+gallery.row[voice];
}

static void gallery_silence(void)
{
    audio_stop_bus(AUDIO_VOICE);
    gallery.remaining=0;
    gallery.failed=false;
}

static void gallery_motion(void)
{
    const GalleryItem *item=gallery_item(false);
    gallery.elapsed=0;
    gallery.paused=false;
    gallery.failed=!media_play(MEDIA_FAM,item->key,true);
    debug_log("PGSD gallery motion=%s ready=%d\n",item->key,!gallery.failed);
}

static void gallery_open(void)
{
    memset(&gallery,0,sizeof gallery);
    gallery.active=true;
    gallery_silence();
    audio_set_bus_volume(AUDIO_MUSIC,.20f);
    gallery_motion();
}

static Caption gallery_caption;
static void gallery_play(void)
{
    if (!gallery.voice) {
        if (gallery.failed) gallery_motion();
        else gallery.paused=!gallery.paused;
        return;
    }
    const GalleryItem *item=gallery_item(true);
    char path[160];
    snprintf(path,sizeof path,"/Game/Bacchus/Audio/Voice/%s",item->key);
    gallery.failed=!audio_play_named(path,AUDIO_VOICE);
    gallery.remaining=gallery.failed ? 0 : item->ms;
    char fallback[64];
    snprintf(fallback,sizeof fallback,"%s  %02u",ui_label(gallery_group(true)->name),gallery.row[true]+1);
    caption_layout(&gallery_caption,*item->label ? locale_text(NULL,item->label) : fallback);
    debug_log("PGSD gallery voice=%s ready=%d\n",item->key,!gallery.failed);
}

/* Touch activates only on release over the original control. */
static unsigned gallery_hit(void)
{
    touchPosition p;
    hidTouchRead(&p);
    int x=p.px,y=p.py;
    if (x<21 || x>=299 || y<20 || y>=221) return 0;
    if (y<51) return x<160 ? G_MOTION : G_VOICE;
    if (y<80) return x<98 ? G_PREV : x>=222 ? G_NEXT : 0;
    if (y<184) return G_ROW+(y-80)/26;
    return x<80 ? G_PAGE_BACK : x<136 ? G_PAGE_NEXT : x<229 ? G_PLAY : G_BACK;
}

static void gallery_update(unsigned keys,unsigned dt)
{
    if (!gallery.paused && media_frame(MEDIA_FAM)!=~0u) gallery.elapsed+=dt;
    media_clock(MEDIA_FAM,gallery.elapsed);
    gallery.remaining=dt>=gallery.remaining ? 0 : gallery.remaining-dt;
    unsigned action=0;
    if (keys&~KEY_TOUCH) gallery.press=0;
    else if (hidKeysHeld()&KEY_TOUCH) {
        unsigned hit=gallery_hit();
        if (keys&KEY_TOUCH) gallery.press=hit;
        else if (gallery.press!=hit) gallery.press=0;
    } else {
        if (hidKeysUp()&KEY_TOUCH) action=gallery.press;
        gallery.press=0;
    }
    if (action==G_BACK || (keys&KEY_B)) {
        gallery_silence();
        audio_set_bus_volume(AUDIO_MUSIC,1);
        media_stop_portrait();
        gallery.active=false;
        debug_log("PGSD gallery close\n");
        return;
    }
    bool voice=gallery.voice;
    if ((keys&KEY_X) || action==G_VOICE || action==G_MOTION) {
        bool next=(keys&KEY_X) ? !voice : action==G_VOICE;
        if (next!=voice) {
            gallery_silence();
            gallery.voice=next;
            debug_log("PGSD gallery tab=%u\n",(unsigned)next);
        }
        return;
    }
    unsigned *group=&gallery.group[voice],*row=&gallery.row[voice];
    unsigned count=gallery_group(voice)->count;
    if (action==G_PREV || action==G_NEXT || (keys&(KEY_L|KEY_R))) {
        unsigned total=voice ? sizeof voices_groups/sizeof *voices_groups : sizeof motions_groups/sizeof *motions_groups;
        *group=(*group+((action==G_PREV || (keys&KEY_L)) ? total-1 : 1))%total;
        *row=0;
    } else if (action==G_PAGE_BACK || action==G_PAGE_NEXT || (keys&(KEY_LEFT|KEY_RIGHT))) {
        unsigned pages=(count+G_ROWS-1)/G_ROWS;
        unsigned page=(*row/G_ROWS+((action==G_PAGE_BACK || (keys&KEY_LEFT)) ? pages-1 : 1))%pages;
        *row=page*G_ROWS;
    } else if (keys&(KEY_UP|KEY_DOWN)) {
        *row=(*row+((keys&KEY_UP) ? count-1 : 1))%count;
    } else if (action>=G_ROW) {
        unsigned target=*row/G_ROWS*G_ROWS+(action-G_ROW);
        if (target>=count) return;
        *row=target;
    } else {
        if ((keys&KEY_A) || action==G_PLAY) gallery_play();
        return;
    }
    gallery_silence();
    if (!voice) gallery_motion();
    else if (action>=G_ROW) gallery_play();
}

static void gallery_label(const char *text,int x,int y,int size,u32 color)
{
    float width=original_ui_text_width(text,size);
    original_ui_text(text,x-width*.5f,y-size*.5f,width+1,size,color);
}

static void gallery_button(unsigned id,const char *label,int x,int y,int width,bool focus)
{
    bool pressed=gallery.press==id;
    original_ui_button(pressed ? 2 : focus,x-width/2,y-12,width,25);
    ui_fit(label,x,y-1,width-6,13,pressed || focus ? 0xffffffff : 0xff251725);
}

static void gallery_lower(void)
{
    bool voice=gallery.voice;
    const GalleryGroup *g=gallery_group(voice);
    unsigned row=gallery.row[voice],start=row/G_ROWS*G_ROWS;
    const u32 mint=C2D_Color32(53,255,194,255);
    C2D_DrawRectSolid(0,0,0,320,240,C2D_Color32(9,3,11,185));
    original_ui_page("lcd_gallery",0,0,320,240);
    gallery_button(G_MOTION,"立绘动态",92,37,130,!voice);
    gallery_button(G_VOICE,"语音试听",228,37,130,voice);
    gallery_label("L  <",53,65,13,0xffffffff);
    gallery_label(">  R",267,65,13,0xffffffff);
    char text[96];
    snprintf(text,sizeof text,"%s   %u / %u",ui_label(g->name),row+1,g->count);
    ui_fit(text,160,65,178,13,mint);
    for (unsigned i=0;i<G_ROWS && start+i<g->count;i++) {
        const GalleryItem *item=(voice ? voices : motions)+g->first+start+i;
        int y=80+26*i;
        bool selected=start+i==row;
        if (selected) original_ui_draw("dialogue.fam",25,y,270,25,false);
        else C2D_DrawRectSolid(30,y+25,0,260,1,C2D_Color32(210,168,192,60));
        snprintf(text,sizeof text,"%02u",start+i+1);
        gallery_label(text,47,y+12,10,selected ? 0xffffffff : mint);
        const char *label=ui_label(*item->label ? item->label : g->name);
        char motion[96];
        if (!voice && locale_current()) {
            snprintf(motion,sizeof motion,"%s  %02u",ui_label(g->name),start+i+1);
            label=motion;
        }
        /* Limit the list excerpt at a complete UTF-8 code point. */
        const char *end=label;
        for (unsigned n=0;n<20 && *end && *end!='\n';n++) {
            ++end;
            while (((unsigned char)*end&0xc0)==0x80) ++end;
        }
        snprintf(text,sizeof text,"%.*s%s",(int)(end-label),label,*end ? "..." : "");
        ui_fit(text,166,y+12,195,13,0xffffffff);
        snprintf(text,sizeof text,"%u.%us",item->ms/1000,item->ms/100%10);
        gallery_label(text,274,y+12,10,0xffffffff);
    }
    gallery_button(G_PAGE_BACK,"上页",52,202,51,false);
    gallery_button(G_PAGE_NEXT,"下页",107,202,51,false);
    gallery_button(G_PLAY,voice || gallery.paused ? "A 播放" : "A 暂停",182,202,88,true);
    gallery_button(G_BACK,"B 返回",263,202,66,false);
}

static void gallery_upper(bool muted)
{
    if (media_frame(MEDIA_FAM)!=~0u)
        media_draw(MEDIA_FAM,0,7,400,225);
    const GalleryItem *item=gallery_item(gallery.voice);
    if (gallery.voice && gallery.remaining) {
        int rows=gallery_caption.count;
        int height=rows>2 ? rows*CAPTION_STEP+14 : 46;
        original_ui_draw("dialogue.main",11,230-height,378,height,false);
        for (int i=0;i<rows;i++)
            gallery_label(gallery_caption.text+gallery_caption.row[i].start,200,
                          228-height/2+(2*i+1-rows)*CAPTION_STEP/2,13,0xffffffff);
        C2D_DrawRectSolid(24,225,0,352.f*(1.f-(float)gallery.remaining/item->ms),1,C2D_Color32(53,255,194,255));
    }
    if (gallery.failed || muted) {
        C2D_DrawRectSolid(8,11,0,78,20,C2D_Color32(5,1,6,210));
        ui_fit(gallery.failed ? "读取失败" : "Y 静音",47,21,74,13,0xffffffff);
    }
}
