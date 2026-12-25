#pragma once
#include "round.h"

/* NULL hides spawned glasses outside the match. The configuration contains only
 * source handler/template transforms, clip IDs, colours and native durations. */
void original_cups_update(const Round *round,unsigned time_ms);
/* Start LS_GlassShuffle on the same pausable clock as original_cups_update. */
void original_cups_shuffle(unsigned now_ms);
void original_cups_single(unsigned time_ms);
void original_cups_hide(unsigned mask);
void original_cups_displacement(unsigned slot,float out[3]);
void original_cups_close(void);
