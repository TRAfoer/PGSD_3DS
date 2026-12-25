#pragma once
#include <stdbool.h>

typedef enum {
    PANEL_NONE, PANEL_INTRO, PANEL_TITLE, PANEL_CHALLENGE, PANEL_OVERWRITE,
    PANEL_SOUND, PANEL_CONFIRM, PANEL_PAUSE, PANEL_TITLE_SCRIPT, PANEL_DOOR,
    PANEL_DIALOGUE, PANEL_GLASS, PANEL_OPTIONS, PANEL_WALK, PANEL_TALK, PANEL_INSPECT, PANEL_COMIC, PANEL_ITEM
} MenuPanel;

enum { TOUCH_OPEN_MENU=11 };

typedef struct {
    MenuPanel owner;
    unsigned count, previous;
    int down;
    bool active;
} MenuTouch;

/* Returns one existing button action. Only slider drags also set level. */
unsigned menu_touch_input(MenuTouch *t,MenuPanel panel,unsigned count,unsigned *focus,
                          unsigned keys,int *level);
void menu_draw_choices(unsigned focus,unsigned count);
