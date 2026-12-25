#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    SFX_MOVE, SFX_CONFIRM, SFX_DEAL, SFX_PEEK, SFX_REVEAL,
    SFX_WIN, SFX_LOSS, SFX_CANCEL, SFX_DENY, SFX_COUNT
} SoundCue;

typedef enum { AUDIO_MUSIC, AUDIO_VOICE, AUDIO_EFFECT } AudioBus;
typedef struct { unsigned resources; uint32_t underruns, read_errors, loops, blocks; } AudioStreamStats;

void audio_init(void);
void audio_play(SoundCue cue);
void audio_set_muted(bool muted);
/* Menu percentages, retained independently of mute and scripted fades. */
void audio_user_volume(unsigned master, unsigned music, unsigned effect, unsigned voice);
void audio_close(void);
/* Full asset catalog APIs. Return false/-1 when running the independent bank. */
unsigned audio_resource_count(void);
int audio_find_resource(const char *name);
bool audio_play_resource(unsigned id, AudioBus bus);
bool audio_play_named(const char *resource, AudioBus bus);
bool audio_play_movie(const char *relative_movie_path);
void audio_menu_voice(const char *name);
void audio_stop_bus(AudioBus bus);
void audio_pause_bus(AudioBus bus, bool paused);
void audio_set_bus_volume(AudioBus bus, float volume);
AudioStreamStats audio_stream_stats(void);
