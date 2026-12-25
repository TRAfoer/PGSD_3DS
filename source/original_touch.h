#pragma once
#include "original_hud.h"

enum { FAN_SIZE=7 };
typedef struct { float x,y,w,angle; } FanPose;
typedef struct {
    unsigned page, card, status_card, revision, owner, cursor, last_panel,visible_cards;
    int pressed, turn, phase;
    int start_x, last_x;
    float slider;
    bool dragging;
    bool displayed,selected,holding,fan_ready,rule_status,wait_status;
    unsigned fan_first,fan_count,fan_started,hover_started;
    int fan_active,inspect,hover;
    FanPose from[FAN_SIZE],poses[FAN_SIZE];
} BattleTouch;

bool battle_wait_input(BattleTouch *t,const StoryFlow *s,unsigned keys,bool held);
void battle_status_hand(BattleTouch *t,const StoryFlow *s);
unsigned battle_fam_input(BattleTouch *t,StoryFlow *s,unsigned keys);
void battle_fam_draw(BattleTouch *t,const StoryFlow *s);
void battle_drink_corners(const StoryFlow *s);
void battle_receipt_upper(const StoryFlow *s);
bool battle_hand_detail(const BattleTouch *t,const StoryFlow *s);
void battle_table_upper(const BattleTouch *t,const StoryFlow *s,bool status);
int battle_cup_focus(const BattleTouch *t,const Round *r);
unsigned battle_board_drink(BattleTouch *t,const StoryFlow *s,bool status);
void battle_draw_bonus(const StoryFlow *s);
unsigned battle_movie_input(BattleTouch *t,const StoryFlow *s,unsigned keys);
void battle_movie_draw(const BattleTouch *t,const StoryFlow *s);
void battle_coin_draw(const StoryFlow *s);
void battle_draw_cards(const StoryFlow *s);
void battle_touch_reset(BattleTouch *t);
void battle_interact_draw(bool inspect,bool down);
void battle_challenge_back(void);
unsigned battle_soul_input(BattleTouch *t,StoryFlow *s,unsigned keys);
void battle_soul_draw_upper(const StoryFlow *s,bool praying);
void battle_soul_draw(const BattleTouch *t,const StoryFlow *s,bool door);
void battle_album_draw(const GameMenu *menu,const StoryFlow *s);
unsigned battle_album_input(BattleTouch *t,GameMenu *menu,unsigned keys);
unsigned battle_touch_input(BattleTouch *t,StoryFlow *s,bool status,unsigned keys);
/* Draw during the response animations too, even when input is locked. */
void battle_touch_draw(BattleTouch *t,const StoryFlow *s,bool status,bool input);
