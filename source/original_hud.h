#pragma once
#include "round.h"
#include "hub.h"
#include "story_flow.h"
#include "scene_aa.h"

typedef enum {
    MENU_ROOT, MENU_TRICKS, MENU_VOLUME, MENU_TO_TITLE, MENU_QUIT, MENU_TITLE_QUIT
} MenuPage;

enum { GENERAL_ROWS=5, GENERAL_TOP=83, GENERAL_STEP=20 };
typedef struct {
    unsigned sensitivity,invert,speed,effects;
    uint16_t language,aa;
} Preferences;

typedef struct {
    MenuPage page;
    unsigned row, focus;
    unsigned volume[4], saved[4]; /* Master, sound effects, BGM, voice. */
    bool saved_mute,card_detail;
#ifdef PGSD_LOCALE
    unsigned tab;
    bool about,settings_error;
    Preferences prefs,pending;
#endif
} GameMenu;

#ifdef PGSD_DUAL_MENU
void original_hud_use_lower_menu(void);
#endif
void original_hud_item(const StoryFlow *s,bool down);
void original_hud_story_effects(const StoryFlow *s,unsigned choice);
void original_hud_interlude(const StoryFlow *s);
void original_hud_ending(const StoryFlow *s);
void original_hud_victory(const StoryFlow *s);
#ifdef PGSD_LOCALE
void original_hud_about(void);
#endif
void original_hud_title(unsigned focus,const GameMenu *menu,bool muted);
void original_hud_challenge(unsigned mode,unsigned focus,unsigned round);
void original_hud_challenge_bonus(unsigned coins,int delta,unsigned age,int base,int rare,
                                  unsigned multiplier10,unsigned bonus,bool bottles);
/* Supply the current save's progress before drawing play. Zero keeps the
 * original test-harness template and suppresses the search banner. */
void original_hud_level_round(unsigned level,unsigned round);
void original_hud_play(const Round *r,const Hub *h,unsigned phase_ms,bool status_check,bool lower_menu);
void original_hud_pause(const GameMenu *menu,const StoryFlow *story,bool muted);
