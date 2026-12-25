/* Isolated Old3DS streaming check: music beyond 32s, voice, pause and short loop. */
#include <3ds.h>
#include <stdio.h>
#include <string.h>
#include "audio.h"

static void report(const char *step)
{
    AudioStreamStats stats = audio_stream_stats();
    char message[180];
    int length = snprintf(message, sizeof(message),
        "PGSD audio_check=%s resources=%u errors=%lu underruns=%lu loops=%lu blocks=%lu\n", step,
        stats.resources, (unsigned long)stats.read_errors, (unsigned long)stats.underruns,
        (unsigned long)stats.loops, (unsigned long)stats.blocks);
    if (length > 0 && (size_t)length < sizeof(message)) svcOutputDebugString(message, length);
}

int main(void)
{
    gfxInitDefault();
    consoleInit(GFX_BOTTOM, NULL);
    if (R_FAILED(romfsInit())) return 1;
    audio_init();
    u64 start = osGetTime();
    unsigned stage = 0, shown = 100;
    while (aptMainLoop()) {
        unsigned elapsed = (unsigned)(osGetTime()-start);
        if (elapsed / 1000 != shown) {
            shown = elapsed / 1000;
            printf("\x1b[1;1HFull original audio check\n%u seconds, catalog %u\n", shown, audio_resource_count());
        }
        if (stage == 0 && elapsed >= 1000) {
            report("start");
            audio_play_named("/Game/Bacchus/Audio/Voice/BAR_F_NEXTBATTLE_PHASE000_000", AUDIO_VOICE);
            ++stage;
        } else if (stage == 1 && elapsed >= 2000) {
            audio_pause_bus(AUDIO_VOICE, true);
            ++stage;
        } else if (stage == 2 && elapsed >= 4000) {
            audio_pause_bus(AUDIO_VOICE, false);
            ++stage;
        } else if (stage == 3 && elapsed >= 35000) {
            report("full_music_35s");
            audio_play_named("/Game/Bacchus/Audio/SE/ExpGauge_Loop", AUDIO_EFFECT);
            ++stage;
        } else if (stage == 4 && elapsed >= 41000) {
            report("looped_effect");
            audio_stop_bus(AUDIO_EFFECT);
            audio_stop_bus(AUDIO_MUSIC);
            ++stage;
        } else if (stage == 5 && elapsed >= 42000) break;
        gfxFlushBuffers();
        gfxSwapBuffers();
        gspWaitForVBlank();
    }
    report("finish");
    audio_close();
    romfsExit();
    gfxExit();
    return 0;
}
