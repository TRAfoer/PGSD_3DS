#include "audio.h"

#include <3ds.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { MUSIC = SFX_COUNT, TRACKS, RATE = 22050, VOICES = 4, MAX_BYTES = 2000000 };

typedef struct {
    char signature[8];
    u32 rate, count;
    u32 lengths[TRACKS];  // Mono PCM16 samples, effects in enum order, then music.
} BankHeader;

static s16 *samples;
static ndspWaveBuf tracks[TRACKS];
static ndspWaveBuf voices[VOICES];
static bool ready, muted;
static unsigned volume_step;
/* Low byte is the master, followed by one byte per AudioBus. Publish
 * the menu values together to the DSP callback and streaming worker. */
static uint32_t user_volume = 0x64646464u;

#include "audio_stream.inc"

static bool load_bank(void)
{
    FILE *file = fopen("romfs:/audio/lounge.bin", "rb");
    if (!file) return false;
    BankHeader h;
    bool ok = fread(&h, sizeof(h), 1, file) == 1 &&
              !memcmp(h.signature, "LOUNGE01", 8) && h.rate == RATE && h.count == TRACKS;
    u32 count = 0;
    for (unsigned i = 0; ok && i < TRACKS; ++i) {
        const u32 n = h.lengths[i];
        ok = n && !(n & 15u) && n <= MAX_BYTES / sizeof(s16) - count;
        if (ok) count += n;
    }
    if (ok) {
        samples = linearAlloc(count * sizeof(s16));
        ok = samples && fread(samples, sizeof(s16), count, file) == count &&
             R_SUCCEEDED(DSP_FlushDataCache(samples, count * sizeof(s16)));
    }
    fclose(file);
    if (!ok) {
        if (samples) linearFree(samples);
        samples = NULL;
        return false;
    }
    s16 *p = samples;
    for (unsigned i = 0; i < TRACKS; ++i) {
        tracks[i] = (ndspWaveBuf){.data_pcm16 = p, .nsamples = h.lengths[i], .looping = i == MUSIC};
        p += h.lengths[i];
    }
    return true;
}

// Five DSP frames for mute transitions. No waits, file I/O or mixing on the game thread.
static void volume_frame(void *unused)
{
    (void)unused;
    unsigned target = __atomic_load_n(&muted, __ATOMIC_RELAXED) ? 0 :
                      (__atomic_load_n(&user_volume, __ATOMIC_RELAXED) & 255u);
    if (target == volume_step) return;
    if (target > volume_step + 20) volume_step += 20;
    else if (volume_step > target + 20) volume_step -= 20;
    else volume_step = target;
    ndspSetMasterVol(volume_step * 0.01f);
}

void audio_init(void)
{
    if (ready || ndspInit() != 0) return;
    ndspSetOutputMode(NDSP_OUTPUT_STEREO);
    ndspSetMasterVol(0.0f);
    if (!stream_init() && !load_bank()) {
        ndspExit();
        return;
    }
    memset(voices, 0, sizeof(voices));
    ndspSetOutputMode(NDSP_OUTPUT_STEREO);
    ndspSetMasterVol(0.0f);
    volume_step = 0;
    for (int channel = 0; !stream_mode && channel <= VOICES; ++channel) {
        float gain = stream_bus_gain(channel ? AUDIO_EFFECT : AUDIO_MUSIC);
        float mix[12] = {gain, gain};
        ndspChnReset(channel);
        ndspChnSetFormat(channel, NDSP_FORMAT_MONO_PCM16);
        ndspChnSetRate(channel, RATE);
        ndspChnSetInterp(channel, NDSP_INTERP_POLYPHASE);
        ndspChnSetMix(channel, mix);
    }
    ndspSetCallback(volume_frame, NULL);
    if (!stream_mode) ndspChnWaveBufAdd(0, &tracks[MUSIC]);
    ready = true;
}

void audio_set_muted(bool value)
{
    __atomic_store_n(&muted, value, __ATOMIC_RELAXED);
}

void audio_play(SoundCue cue)
{
    if (!ready || (unsigned)cue >= SFX_COUNT || __atomic_load_n(&muted, __ATOMIC_RELAXED)) return;
    if (stream_mode) {
        static const char *const names[SFX_COUNT] = {
            "/Game/Bacchus/Audio/SE/FocusButton", "/Game/Bacchus/Audio/SE/ClickButton",
            "/Game/Bacchus/Audio/SE/BottleChange", "/Game/Bacchus/Audio/SE/TrickCardServe",
            "/Game/Bacchus/Audio/SE/CheersReaction", "/Game/Bacchus/Audio/SE/GainCoins",
            "/Game/Bacchus/Audio/SE/LoseCoins", "/Game/Bacchus/Audio/SE/CancelSelected",
            "/Game/Bacchus/Audio/SE/Error"};
        audio_play_named(names[cue], AUDIO_EFFECT);
        return;
    }
    // Keep one voice available for an outcome even during rapid input. Never interrupt a tail.
    const bool outcome = cue == SFX_WIN || cue == SFX_LOSS;
    for (int i = outcome ? VOICES - 1 : VOICES - 2; i >= 0; --i) {
        ndspWaveBuf *buf = &voices[i];
        const u8 status = __atomic_load_n(&buf->status, __ATOMIC_ACQUIRE);
        if (status != NDSP_WBUF_FREE && status != NDSP_WBUF_DONE) continue;
        *buf = tracks[cue];
        ndspChnWaveBufAdd(i + 1, buf);
        return;
    }
}

void audio_close(void)
{
    if (!ready) return;
    ready = false;
    if (stream_mode) stream_close();
    ndspSetCallback(NULL, NULL);
    ndspSetMasterVol(0.0f);
    for (int channel = 0; channel <= VOICES; ++channel) ndspChnWaveBufClear(channel);
    ndspExit();
    /* No DSP channel can still reference queued PCM after shutdown. */
    if (stream_samples) linearFree(stream_samples);
    stream_samples = NULL;
    if (samples) linearFree(samples);
    samples = NULL;
}
