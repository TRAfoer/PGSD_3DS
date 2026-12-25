#pragma once
#include <stdbool.h>
#include <stdint.h>

/* inspected: bits 0..15 are outline points, 16 is the downstairs mirror. */
enum { FOUND_RABBIT=1u<<17, IN_FAM_ROOM=1u<<18, ROOM_RABBIT=1u<<19, TRIP_PENDING=1u<<20,
       NOTE_COUNT=17, NOTE_MASK=(1u<<(NOTE_COUNT+1))-2u };
enum { STORY_BATTLE=1, STORY_SEARCH=2, STORY_OVER=3 };

/* A stable battle start, a search visit or a finished run. Never a live deal. */
typedef struct {
    uint32_t serial, stage, level, table_level, lives, wins, losses, draws;
    uint32_t flags, seed, inspected, endings, level_wins;
    uint32_t xp, coins;
    /* Stable DA_Soul IDs, this visit's four packed offers and permanent tips. */
    uint32_t souls[2],offers,tips;
    uint32_t run_endings,nights;
} StorySave;

/* directory must already exist. A failed load clears the result. */
bool story_save_load(StorySave *state,const char *directory);
bool story_save_write(StorySave *state,const char *directory);

/* Separate level-5 slots. flags stores the challenge marker (bit 0),
 * hard mode (bit 15), music (bits 16..18), Goddess Fragment unlock (bit 19)
 * and best completed count (bits 24..30).
 * level_wins includes skipped rounds. A count of 99 ends the run. */
bool story_challenge_load(StorySave *state,const char *directory);
bool story_challenge_write(StorySave *state,const char *directory);
