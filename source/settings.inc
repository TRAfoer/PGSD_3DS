/* Independent of story slots. Alternate files so an interrupted write leaves
 * the previous confirmed preferences usable on FAT. */
#include <zlib.h>
#include <stddef.h>
typedef struct {
    uint32_t magic,serial;
    Preferences prefs;
    unsigned volume[4],mute;
    uint32_t crc;
} SettingsFile;
/* V1 stored a little-endian 32-bit language. Its high half is now AA. */
_Static_assert(sizeof(SettingsFile)==52 && offsetof(Preferences,aa)==18,"settings layout");
enum { SETTINGS_V1=0x31534750, SETTINGS_V2=0x32534750 };
static unsigned settings_serial;
static const char *const settings_files[]={SAVE_DIR "/settings0.bin",SAVE_DIR "/settings1.bin"};
static const Preferences defaults={1,0,1,1,0,AA_4X};

static bool valid_settings(const SettingsFile *r)
{
    if ((r->magic!=SETTINGS_V1 && r->magic!=SETTINGS_V2) ||
        r->crc!=crc32(0,(const Bytef*)r,offsetof(SettingsFile,crc)))
        return false;
    for (unsigned i=0;i<4;i++) if (r->volume[i]>100) return false;
    const Preferences *p=&r->prefs;
    return p->sensitivity<=2 && p->invert<=1 && p->speed<=2 && p->effects<=1 &&
           p->language<15 && (r->magic==SETTINGS_V1 ? p->aa==0 : p->aa<AA_COUNT) && r->mute<=1;
}

static void settings_load(App *s)
{
    SettingsFile best={0};
    s->menu.prefs=defaults;
    settings_serial=0;
    for (unsigned i=0;i<2;i++) {
        FILE *f=fopen(settings_files[i],"rb");
        if (!f) continue;
        SettingsFile r;
        if (fread(&r,sizeof r,1,f)==1 && valid_settings(&r) && r.serial>best.serial) best=r;
        fclose(f);
    }
    if (!best.serial) return;
    settings_serial=best.serial;
    s->menu.prefs=best.prefs;
    if (best.magic==SETTINGS_V1) s->menu.prefs.aa=best.prefs.effects ? AA_4X : AA_OFF;
    if (!locale_select(best.prefs.language)) s->menu.prefs.language=0;
    memcpy(s->menu.volume,best.volume,sizeof best.volume);
    s->muted=best.mute;
    apply_volume(s);
    debug_log("PGSD settings loaded language=%u serial=%u\n",s->menu.prefs.language,settings_serial);
}

static bool settings_commit(App *s)
{
    GameMenu *m=&s->menu;
    SettingsFile r={.magic=SETTINGS_V2,.serial=settings_serial+1,.prefs=m->pending,.mute=s->muted};
    memcpy(r.volume,m->volume,sizeof r.volume);
    r.crc=crc32(0,(const Bytef*)&r,offsetof(SettingsFile,crc));
    if (!valid_settings(&r) || !locale_select(r.prefs.language)) return false;
    FILE *f=fopen(settings_files[r.serial&1],"wb");
    bool ok=f && fwrite(&r,sizeof r,1,f)==1;
    if (f && fclose(f)) ok=false;
    if (!ok) {
        locale_select(m->prefs.language);
        return false;
    }
    settings_serial=r.serial;
    if (m->prefs.language!=r.prefs.language) {
        original_events_refresh_language();
        s->line_ms=0;
    }
    m->prefs=r.prefs;
    debug_log("PGSD settings saved language=%u sensitivity=%u invert=%u speed=%u fx=%u\n",
        r.prefs.language,r.prefs.sensitivity,r.prefs.invert,r.prefs.speed,r.prefs.effects);
    return true;
}

static void settings_tab(GameMenu *m,unsigned tab)
{
    m->tab=tab;
    m->focus=tab==2 ? m->pending.language : 0;
    audio_play(SFX_MOVE);
}

static unsigned settings_touch(App *s,MenuPanel panel,unsigned keys,bool *handled)
{
    GameMenu *m=&s->menu;
    *handled=false;
    if (panel!=PANEL_TITLE && panel!=PANEL_SOUND) return keys;
    touchPosition pos={0};
    if (keys&KEY_TOUCH) hidTouchRead(&pos);
    unsigned x=pos.px,y=pos.py;
    if (panel==PANEL_TITLE) {
        if (!m->about && (!(keys&KEY_TOUCH) || y<215 || x<60 || x>=260)) return keys;
        *handled=true;
        s->menu_touch=(MenuTouch){0};
        if ((keys&KEY_TOUCH) && (!m->about || (y>=180 && x>=80 && x<240))) return KEY_SELECT;
        return keys&~KEY_TOUCH;
    }
    if ((keys&KEY_TOUCH) && y>=55 && y<83 && x>=31 && x<289) {
        *handled=true;
        s->menu_touch=(MenuTouch){0};
        settings_tab(m,(x-31)/86);
        return 0;
    }
    if (m->tab==1) return keys;
    *handled=true;
    s->menu_touch=(MenuTouch){0};
    if (!(keys&KEY_TOUCH)) return keys;
    if (x<31 || x>=289 || y<83 || y>=210) return 0;
    if (y>=185) {
        m->focus=(m->tab==2 ? 15 : GENERAL_ROWS)+(x-31)/86;
        return KEY_A;
    }
    if (m->tab==2) {
        if (y>=183) return 0;
        m->focus=((y-83)/20)*3+(x-31)/86;
        return KEY_A;
    }
    if (y>=GENERAL_TOP+GENERAL_ROWS*GENERAL_STEP) return 0;
    m->focus=(y-GENERAL_TOP)/GENERAL_STEP;
    return x<215 ? KEY_LEFT : KEY_RIGHT;
}

static void sound_controls(App *s,u32 keys);
static void sound_input(App *s,u32 keys)
{
    GameMenu *m=&s->menu;
    if (keys&(KEY_L|KEY_R)) {
        settings_tab(m,(m->tab+(keys&KEY_L ? 2 : 1))%3);
        return;
    }
    unsigned end=m->tab==2 ? 15 : GENERAL_ROWS;
    if ((keys&(KEY_B|KEY_X|KEY_START)) ||
        ((keys&KEY_A) && m->focus==(m->tab==1 ? 5 : end+2))) {
        sound_controls(s,KEY_B);
        return;
    }
    if ((keys&KEY_A) && (m->tab==1 ? m->focus<=4 : m->focus==end+1)) {
        m->settings_error=!settings_commit(s);
        if (!m->settings_error) {
            m->page=MENU_ROOT;
            audio_play(SFX_CONFIRM);
        } else audio_play(SFX_CANCEL);
        return;
    }
    if (m->tab==1) { sound_controls(s,keys); return; }
    if ((keys&KEY_A) && m->focus==end) {
        unsigned language=m->pending.language;
        if (m->tab==2) m->pending.language=0;
        else { m->pending=defaults; m->pending.language=language; }
        audio_play(SFX_CONFIRM);
    } else if (m->tab==2 || m->focus>=end) {
        unsigned row=m->tab==2 ? m->focus/3 : 0, col=m->focus%3;
        if (m->tab==0) col=m->focus-end;
        if (keys&(KEY_LEFT|KEY_RIGHT)) {
            navigate(&col,3,keys);
            m->focus=(m->tab==2 ? row*3 : end)+col;
        } else if (keys&(KEY_UP|KEY_DOWN)) {
            if (m->tab==2) { navigate(&row,6,keys); m->focus=row*3+col; }
            else { m->focus=(keys&KEY_UP) ? end-1 : 0; audio_play(SFX_MOVE); }
        } else if (keys&KEY_A) {
            m->pending.language=m->focus;
            audio_play(SFX_CONFIRM);
        }
    } else if (keys&(KEY_UP|KEY_DOWN)) {
        int next=(int)m->focus+(keys&KEY_UP ? -1 : 1);
        m->focus=(next<0 || (unsigned)next>=end) ? end+1 : (unsigned)next;
        audio_play(SFX_MOVE);
    } else if (keys&(KEY_LEFT|KEY_RIGHT|KEY_A)) {
        Preferences *p=&m->pending;
        unsigned aa=p->aa;
        unsigned *values[]={&p->sensitivity,&p->invert,&p->speed,&p->effects,&aa};
        static const unsigned counts[]={3,2,3,2,AA_COUNT};
        navigate(values[m->focus],counts[m->focus],keys&KEY_A ? KEY_RIGHT : keys);
        p->aa=aa;
    }
}
