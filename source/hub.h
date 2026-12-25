#pragma once
#include "progress.h"
#include "lounge.h"

typedef enum { HALL, WORKSHOP, MATCH } Mode;
typedef enum { FIRST_VISIT, SAVED, SAVE_FAILED } SaveStatus;
typedef enum { NOTE_NONE, NOTE_GIFT, NOTE_EMPTY, NOTE_PAID, NOTE_POOR,
               NOTE_MAX, NOTE_FAR, NOTE_RESULT } Notice;

typedef struct {
    Mode mode;
    Progress profile;
    SaveStatus save;
    Walker player, workbench;
    Spot last;
    Upgrade choice;
    Notice note;
    unsigned note_ms, reward;
    bool suspended;
    bool wait_for_l_release,wait_for_r_release;
    int touch, x, y;
} Hub;

void debug_log(const char *fmt, ...);
void hub_init(Hub *h);
void hub_return(Hub *h, bool finished);
void hub_reward(Hub *h, Outcome outcome);
void hub_update(Hub *h, unsigned dt, unsigned keys, bool pen, int x, int y);
void hub_retry(Hub *h);
int hub_button(int x, int y);
void hub_marker(Spot spot, int *x, int *y);
