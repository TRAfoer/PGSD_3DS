#pragma once
#include <stdbool.h>
#include <stdint.h>

/* These values are supplied by the game; presentation scripts never guess them. */
typedef struct {
    int phase, game_level, fam_table_level, current_turn, remain_life;
    int fam_alcohol_percent, result_index, fam_alcohol;
    uint32_t flags, rng, time_ms;
    bool multiple_of_ten,trick_overuse;
} OriginalEventContext;

enum {
    EVENT_CHALLENGE = 1u << 0, EVENT_AFTER_RETRY = 1u << 1,
    EVENT_DEMO = 1u << 2, EVENT_LEVEL_ADVANCED = 1u << 3,
    EVENT_FAM_IN_ROOM = 1u << 4, EVENT_FAM_DEFEAT_SEALED = 1u << 5,
    EVENT_FAM_OVERKILL = 1u << 6, EVENT_KEY_ITEM_SPIT = 1u << 7,
    EVENT_KEY_ITEMS_RETURN = 1u << 8, EVENT_ADVANCE_WIN = 1u << 9,
    EVENT_FAM_RETREAT = 1u << 10, EVENT_BAR_DRINK_USED = 1u << 11,
    EVENT_SEARCH_RESUMED = 1u << 12, EVENT_LOSE_SEARCH = 1u << 13,
    EVENT_CAN_RESUME_SEARCH = 1u << 14
};

typedef struct {
    /* Explicit adapters for unsupported logic. False stops at that source node. */
    bool (*command)(const char *type, const char *properties_json, const char *script,
                    unsigned export_index, void *user);
    bool (*condition)(const char *type, const char *properties_json,
                      const OriginalEventContext *context, bool *result, void *user);
    void *user;
} OriginalEventHost;

bool original_events_init(void);
void original_events_close(void);
void original_events_set_host(OriginalEventHost host);
bool original_events_start(const char *script, const OriginalEventContext *context);
void original_events_then(const char *script);
void original_events_end_movie(void);
void original_events_leave_match(void);
void original_events_search_greeting(void);
typedef struct { char text[1024],voice[128]; unsigned ms; } MenuLine;
bool original_events_menu_line(const char *script,unsigned random,const char *last,MenuLine *out);
bool original_events_needs_advance(void);
bool original_events_skip_comic(void);
bool original_events_main_busy(void);
bool original_events_waiting_glass(void);
bool original_events_select_glass(void);
bool original_events_signal(const char *tag);
bool original_events_play_animation(const char *tag_or_asset, const OriginalEventContext *context);
/* Call with zero dt while paused. advance releases a manual dialogue/wait. */
void original_events_tick(unsigned dt_ms, bool advance);
void original_events_draw_image(void);
void original_events_refresh_language(void);
void original_events_draw(unsigned focused_choice,bool search,bool lower_choices,bool bottom_caption,bool reserve_round);
bool original_events_busy(void);
bool original_events_animation_active(void);
bool original_events_animation_finished(void);
const char *original_events_text(void);
const char *original_events_error(void);
const char *original_events_script(void);
unsigned original_events_choice_count(void);
const char *original_events_choice_text(unsigned index);
const char *original_events_choice_help(unsigned index);
void original_events_prompt(const char *first,const char *second);
void original_events_delay(unsigned ms);
unsigned original_events_fate_focus(unsigned live);
bool original_events_choose(unsigned index);
