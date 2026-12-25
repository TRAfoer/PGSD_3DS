#ifndef PGSD_PROGRESS_H
#define PGSD_PROGRESS_H

#include <stdbool.h>
#include <stdint.h>

typedef enum { UP_COINS, UP_COOL, UP_BONUS, UP_COUNT } Upgrade;
typedef enum { MATCH_WIN, MATCH_LOSS, MATCH_TIE } Outcome;

typedef struct {
    unsigned stars, level[UP_COUNT], wins, games;
    bool gift_taken;
    uint32_t serial;
} Progress;

void progress_init(Progress *p);
unsigned progress_gift(Progress *p);
unsigned progress_reward(Progress *p, Outcome outcome);
unsigned progress_cost(const Progress *p, Upgrade up);
bool progress_buy(Progress *p, Upgrade up);

/* Pass an existing directory. Load initializes a fresh profile if neither
 * slot is valid. Save advances serial only after successfully reading back. */
bool progress_load(Progress *p, const char *directory);
bool progress_save(Progress *p, const char *directory);

#endif
