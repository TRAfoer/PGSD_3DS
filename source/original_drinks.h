#pragma once
#include <stdbool.h>
#include <citro3d.h>
#include "round.h"
#include "drink_board.h"

bool original_drinks_init(void);
void original_drinks_close(void);
/* Source enabled deck templates and initially unlocked DrinkIDs10/20. */
bool original_drinks_deal(Round *round);
/* Main-game three-bottle patterns, with a separate hidden cup permutation. */
bool original_drinks_story_deal(Round *round);
/* Fam bottle modifiers for this deal. Zero restores the ordinary story deck. */
bool original_drinks_rule_deal(Round *round,unsigned rule_id);
bool original_drinks_fam_deal(Round *round,unsigned rule,unsigned partner,unsigned unlocked,unsigned boost);
void original_drinks_fam_cut(const char *clip,unsigned age);
bool original_drinks_soul_deal(Round *round,unsigned rule_id,unsigned unlocked,unsigned boost);
DrinkBoard *original_drinks_board(void);
/* Ordered cup identities, including transformed/special source DrinkIDs. */
bool original_drinks_set_group_ids(const unsigned ids[3],Round *round);
bool original_drinks_set_deck_ids(const unsigned *ids,unsigned count);
void original_drinks_draw(const Round *round,const C3D_Mtx *view_projection,unsigned time_ms,unsigned hidden,bool preview);
unsigned original_drinks_special_count(void);
/* Custom native GlassLabel text only; numeric values use source world planes. */
void original_drinks_set_glass_label(unsigned cup,const char *label);
void original_drinks_fate_break(unsigned elapsed);
void original_drinks_effect(const C3D_Mtx *vp,unsigned id,unsigned mask,unsigned elapsed);
void original_drinks_swirl(unsigned elapsed,float opacity);
bool original_drinks_coin(unsigned rank,unsigned frame,float x,float y,float diameter);
void original_drinks_labels(const Round *round,const C3D_Mtx *view_projection);
unsigned original_drinks_cup_id(unsigned cup);
