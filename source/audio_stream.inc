/* The worker owns file I/O, compressed sample histories and DSP queues. */
#ifdef PGSD_COMPACT
#include "audio_adpcm.h"
#endif
enum { MENU_VOICE = 6, STREAM_LANES = 7, STREAM_BUFFERS = 3, STREAM_FRAMES = 8192,
       STREAM_CHANNELS = 2, STREAM_MAX_RESOURCES = 4096 };

typedef struct {
    char signature[8];
    u32 version, count, default_music, entry_size;
} StreamCatalogHeader;

typedef struct {
    u32 id, rate, channels, frames, loop_start, loop_end, flags, category;
    char name[160];
#ifdef PGSD_COMPACT
    u32 storage;
#endif
} StreamResource;

typedef struct {
    FILE *file;
    const StreamResource *resource;
    u32 position;
    unsigned next_buffer;
    bool eof, queued_once, starved;
    ndspWaveBuf buffers[STREAM_BUFFERS];
#ifdef PGSD_COMPACT
    AdpcmReader decoder;
#endif
} StreamLane;

static StreamResource *stream_resources;
static unsigned stream_count, stream_default_music, stream_effect_cursor;
static s16 *stream_samples;
static StreamLane stream_lanes[STREAM_LANES];
static const int stream_channels[STREAM_LANES] = {0, 5, 1, 2, 3, 4, 6};
static u32 stream_requests[STREAM_LANES];
static bool stream_pending[STREAM_LANES], stream_pause_pending;
static bool stream_bus_pause[3];
static bool stream_active_pause[3];
static LightLock stream_lock;
static LightEvent stream_wake;
static Thread stream_thread;
static bool stream_mode, stream_quit;
static u32 stream_underruns, stream_errors, stream_loops, stream_blocks;
static uint32_t stream_gain_bits[3] = {0x3f800000u,0x3f800000u,0x3f800000u};
static float stream_applied_gain[STREAM_LANES];

static float stream_bus_gain(AudioBus bus)
{
    uint32_t bits=__atomic_load_n(&stream_gain_bits[bus],__ATOMIC_RELAXED);
    uint32_t levels = __atomic_load_n(&user_volume, __ATOMIC_RELAXED);
    unsigned percent = (levels >> (8 * (1 + bus))) & 255u;
    float value;
    memcpy(&value,&bits,sizeof(value));
    return value * (percent * 0.01f);
}

static void stream_lane_mix(unsigned lane, float volume)
{
    AudioBus bus=lane==0 ? AUDIO_MUSIC : (lane==1 || lane==MENU_VOICE) ? AUDIO_VOICE : AUDIO_EFFECT;
    float base=bus==AUDIO_MUSIC ? 0.40f : bus==AUDIO_VOICE ? 0.80f : 0.60f;
    float gain=base*volume,mix[12]={gain,gain};
    ndspChnSetMix(stream_channels[lane],mix);
    stream_applied_gain[lane] = volume;
}

static bool stream_catalog_load(void)
{
    FILE *file = fopen("romfs:/audio/catalog.bin", "rb");
    if (!file) return false;
    StreamCatalogHeader header;
    bool ok = fread(&header, sizeof(header), 1, file) == 1 &&
#ifdef PGSD_COMPACT
              !memcmp(header.signature, "PGSDAUD3", 8) && header.version == 3 &&
#else
              !memcmp(header.signature, "PGSDAUD2", 8) && header.version == 2 &&
#endif
              header.count && header.count <= STREAM_MAX_RESOURCES &&
              header.default_music < header.count && header.entry_size == sizeof(StreamResource);
    if (ok) {
        stream_resources = malloc(header.count * sizeof(StreamResource));
        ok = stream_resources && fread(stream_resources, sizeof(StreamResource), header.count, file) == header.count &&
             fgetc(file) == EOF;
    }
    fclose(file);
    for (unsigned i = 0; ok && i < header.count; ++i) {
        const StreamResource *resource = &stream_resources[i];
        ok = resource->id == i && resource->rate == 24000 && resource->channels >= 1 &&
             resource->channels <= STREAM_CHANNELS && resource->frames && resource->frames < 24000u * 3600u &&
             resource->loop_start < resource->loop_end && resource->loop_end <= resource->frames &&
#ifdef PGSD_COMPACT
             resource->storage<header.count && !(resource->flags & ~3u) &&
             (!(resource->flags&2) || !resource->loop_start) &&
#else
             !(resource->flags & ~1u) &&
#endif
             resource->category < 5 &&
             memchr(resource->name, 0, sizeof(resource->name)) && resource->name[0] == '/';
    }
    if (!ok) {
        free(stream_resources);
        stream_resources = NULL;
        return false;
    }
    stream_count = header.count;
    stream_default_music = header.default_music;
    return true;
}

static AudioBus stream_lane_bus(unsigned lane)
{
    return lane == 0 ? AUDIO_MUSIC : (lane == 1 || lane == MENU_VOICE) ? AUDIO_VOICE : AUDIO_EFFECT;
}

static void stream_lane_stop(unsigned lane)
{
    StreamLane *state = &stream_lanes[lane];
    ndspChnWaveBufClear(stream_channels[lane]);
    if (state->file) fclose(state->file);
    memset(state, 0, sizeof(*state));
}

static void stream_note_error(void)
{
    __atomic_add_fetch(&stream_errors, 1u, __ATOMIC_RELAXED);
}

static void stream_lane_start(unsigned lane, u32 id)
{
    stream_lane_stop(lane);
    if (id >= stream_count) return;
    StreamLane *state = &stream_lanes[lane];
    const StreamResource *resource = &stream_resources[id];
    char path[100];
#ifdef PGSD_COMPACT
    bool packed=(resource->flags&2u)!=0;
    snprintf(path,sizeof path,"romfs:/audio/%04lu.%s",(unsigned long)resource->storage,packed ? "adp" : "pcm");
#else
    snprintf(path, sizeof(path), "romfs:/audio/%04lu.pcm", (unsigned long)id);
#endif
    FILE *file = fopen(path, "rb");
#ifndef PGSD_EMBEDDED_ASSETS
    if (!file) {
        snprintf(path, sizeof(path), "sdmc:/3ds/PGSD_3DS/assets/audio/%04lu.pcm", (unsigned long)id);
        file = fopen(path, "rb");
    }
#endif
    if (file) setvbuf(file, NULL, _IOFBF, 32768);
    u32 expected = resource->frames * resource->channels * sizeof(s16);
#ifdef PGSD_COMPACT
    if (packed) expected=(32+8*((resource->frames+13)/14))*resource->channels;
#endif
    if (!file || fseek(file, 0, SEEK_END) != 0 || ftell(file) != (long)expected ||
        fseek(file, 0, SEEK_SET) != 0) {
        if (file) fclose(file);
        stream_note_error();
        return;
    }
#ifdef PGSD_COMPACT
    if (packed && !adpcm_begin(&state->decoder,file,resource->channels)) {
        fclose(file);
        stream_note_error();
        return;
    }
#endif
    state->file = file;
    state->resource = resource;
    int channel = stream_channels[lane];
    ndspChnReset(channel);
    ndspChnSetFormat(channel, resource->channels == 2 ? NDSP_FORMAT_STEREO_PCM16 : NDSP_FORMAT_MONO_PCM16);
    ndspChnSetRate(channel, resource->rate);
    ndspChnSetInterp(channel, NDSP_INTERP_POLYPHASE);
    AudioBus bus = stream_lane_bus(lane);
    stream_lane_mix(lane, stream_bus_gain(bus));
    ndspChnSetPaused(channel, lane!=MENU_VOICE && stream_active_pause[bus]);
    for (unsigned i = 0; i < STREAM_BUFFERS; ++i)
        state->buffers[i].data_pcm16 = stream_samples +
            (lane * STREAM_BUFFERS + i) * STREAM_FRAMES * STREAM_CHANNELS;
    char message[140];
    int length = snprintf(message, sizeof(message), "PGSD audio stream=%lu bus=%u frames=%lu channels=%lu\n",
                          (unsigned long)id, (unsigned)bus, (unsigned long)resource->frames,
                          (unsigned long)resource->channels);
    if (length > 0 && (size_t)length < sizeof(message)) svcOutputDebugString(message, length);
}

static unsigned stream_read_frames(StreamLane *state, s16 *destination)
{
    const StreamResource *resource = state->resource;
    unsigned filled = 0;
    while (filled < STREAM_FRAMES && !state->eof) {
        u32 end = resource->flags & 1u ? resource->loop_end : resource->frames;
        if (state->position == end) {
            if (!(resource->flags & 1u)) { state->eof = true; break; }
            state->position = resource->loop_start;
            bool seek_ok=fseek(state->file,(long)(state->position*resource->channels*sizeof(s16)),SEEK_SET)==0;
#ifdef PGSD_COMPACT
            if (seek_ok && (resource->flags&2))
                seek_ok=adpcm_begin(&state->decoder,state->file,resource->channels);
#endif
            if (!seek_ok) {
                stream_note_error();
                state->eof = true;
                break;
            }
            __atomic_add_fetch(&stream_loops, 1u, __ATOMIC_RELAXED);
        }
        u32 remaining = end - state->position;
        unsigned wanted = STREAM_FRAMES - filled;
        if (wanted > remaining) wanted = remaining;
        s16 *out=destination+filled*resource->channels;
        size_t read;
#ifdef PGSD_COMPACT
        if (resource->flags&2)
            read=adpcm_read(&state->decoder,state->file,resource->channels,out,wanted);
        else
#endif
            read=fread(out,resource->channels*sizeof(s16),wanted,state->file);
        state->position += read;
        filled += read;
        if (read != wanted) {
            stream_note_error();
            state->eof = true;
        }
    }
    return filled;
}

static void stream_lane_fill(unsigned lane)
{
    StreamLane *state = &stream_lanes[lane];
    if (!state->file) return;
    unsigned queued = 0;
    for (unsigned i = 0; i < STREAM_BUFFERS; ++i) {
        u8 status = __atomic_load_n(&state->buffers[i].status, __ATOMIC_ACQUIRE);
        if (status == NDSP_WBUF_PLAYING || status == NDSP_WBUF_QUEUED) ++queued;
    }
    if (!queued && state->queued_once && !state->eof && !state->starved &&
        (lane==MENU_VOICE || !stream_active_pause[stream_lane_bus(lane)])) {
        __atomic_add_fetch(&stream_underruns, 1u, __ATOMIC_RELAXED);
        state->starved = true;
    }
    for (unsigned n = 0; n < STREAM_BUFFERS && !state->eof; ++n) {
        ndspWaveBuf *buffer = &state->buffers[state->next_buffer];
        u8 status = __atomic_load_n(&buffer->status, __ATOMIC_ACQUIRE);
        if (status != NDSP_WBUF_FREE && status != NDSP_WBUF_DONE) break;
        unsigned frames = stream_read_frames(state, buffer->data_pcm16);
        if (!frames) break;
        buffer->nsamples = frames;
        buffer->looping = false;
        if (R_FAILED(DSP_FlushDataCache(buffer->data_pcm16, frames * state->resource->channels * sizeof(s16)))) {
            stream_note_error();
            state->eof = true;
            break;
        }
        ndspChnWaveBufAdd(stream_channels[lane], buffer);
        state->next_buffer = (state->next_buffer + 1) % STREAM_BUFFERS;
        state->queued_once = true;
        state->starved = false;
        __atomic_add_fetch(&stream_blocks, 1u, __ATOMIC_RELAXED);
        ++queued;
    }
    if (state->eof && !queued) stream_lane_stop(lane);
}

static void stream_worker(void *unused)
{
    (void)unused;
    while (!__atomic_load_n(&stream_quit, __ATOMIC_ACQUIRE)) {
        LightLock_Lock(&stream_lock);
        u32 requests[STREAM_LANES];
        bool pending[STREAM_LANES], paused[3];
        memcpy(requests, stream_requests, sizeof(requests));
        memcpy(pending, stream_pending, sizeof(pending));
        memcpy(paused, stream_bus_pause, sizeof(paused));
        memset(stream_pending, 0, sizeof(stream_pending));
        bool pause_changed = stream_pause_pending;
        stream_pause_pending = false;
        LightLock_Unlock(&stream_lock);
        memcpy(stream_active_pause, paused, sizeof(paused));
        for (unsigned i = 0; i < STREAM_LANES; ++i) {
            if (pending[i]) stream_lane_start(i, requests[i]);
            if (pause_changed && i!=MENU_VOICE) ndspChnSetPaused(stream_channels[i], paused[stream_lane_bus(i)]);
            stream_lane_fill(i);
            /* A menu adjustment during SD reads must reach every lane,
             * including effects that were processed earlier this pass. */
            float gain = stream_bus_gain(stream_lane_bus(i));
            if (stream_applied_gain[i] != gain) stream_lane_mix(i, gain);
        }
        LightEvent_WaitTimeout(&stream_wake, 5000000);
    }
    for (unsigned i = 0; i < STREAM_LANES; ++i) stream_lane_stop(i);
}

static bool stream_init(void)
{
    if (!stream_catalog_load()) return false;
    stream_samples = linearAlloc(STREAM_LANES * STREAM_BUFFERS * STREAM_FRAMES * STREAM_CHANNELS * sizeof(s16));
    if (!stream_samples) goto fail;
    LightLock_Init(&stream_lock);
    LightEvent_Init(&stream_wake, RESET_ONESHOT);
    memset(stream_lanes, 0, sizeof(stream_lanes));
    memset(stream_pending, 0, sizeof(stream_pending));
    memset(stream_bus_pause, 0, sizeof(stream_bus_pause));
    memset(stream_active_pause, 0, sizeof(stream_active_pause));
    stream_pause_pending = false;
    stream_effect_cursor = 0;
    stream_underruns = stream_errors = stream_loops = stream_blocks = 0;
    for (unsigned bus=0;bus<3;++bus) stream_gain_bits[bus]=0x3f800000u;
    memset(stream_applied_gain, 0, sizeof(stream_applied_gain));
    stream_quit = false;
    stream_requests[0] = stream_default_music;
    stream_pending[0] = true;
    stream_thread = threadCreate(stream_worker, NULL, 16384, 0x2f, -2, false);
    if (stream_thread) { stream_mode = true; return true; }
fail:
    if (stream_samples) linearFree(stream_samples);
    stream_samples = NULL;
    free(stream_resources);
    stream_resources = NULL;
    stream_count = 0;
    return false;
}

static void stream_close(void)
{
    __atomic_store_n(&stream_quit, true, __ATOMIC_RELEASE);
    LightEvent_Signal(&stream_wake);
    threadJoin(stream_thread, U64_MAX);
    threadFree(stream_thread);
    stream_thread = NULL;
    free(stream_resources);
    stream_resources = NULL;
    stream_count = 0;
    stream_mode = false;
}

unsigned audio_resource_count(void) { return stream_count; }

int audio_find_resource(const char *name)
{
    if (!name) return -1;
    for (unsigned i = 0; i < stream_count; ++i)
        if (!strcmp(stream_resources[i].name, name)) return (int)i;
    return -1;
}

bool audio_play_resource(unsigned id, AudioBus bus)
{
    if (!ready || !stream_mode || id >= stream_count || (unsigned)bus > AUDIO_EFFECT) return false;
    LightLock_Lock(&stream_lock);
    unsigned lane = bus == AUDIO_MUSIC ? 0 : bus == AUDIO_VOICE ? 1 : 2 + stream_effect_cursor++ % 4;
    stream_requests[lane] = id;
    stream_pending[lane] = true;
    LightLock_Unlock(&stream_lock);
    LightEvent_Signal(&stream_wake);
    return true;
}

/* System lines share the voice slider but never replace a paused story line. */
void audio_menu_voice(const char *name)
{
    if (!ready || !stream_mode) return;
    int id=name ? audio_find_resource(name) : -1;
    LightLock_Lock(&stream_lock);
    stream_requests[MENU_VOICE]=id<0 ? UINT32_MAX : (unsigned)id;
    stream_pending[MENU_VOICE]=true;
    LightLock_Unlock(&stream_lock);
    LightEvent_Signal(&stream_wake);
}

bool audio_play_named(const char *resource, AudioBus bus)
{
    int id = audio_find_resource(resource);
    return id >= 0 && audio_play_resource((unsigned)id, bus);
}

bool audio_play_movie(const char *relative_movie_path)
{
    if (!relative_movie_path) return false;
    char resource[160];
    if (snprintf(resource,sizeof(resource),"/Movie/%s",relative_movie_path)>=(int)sizeof(resource)) return false;
    int id=audio_find_resource(resource);
    if (id<0) return false;
    audio_pause_bus(AUDIO_VOICE,false);
    return audio_play_resource((unsigned)id,AUDIO_VOICE);
}

void audio_stop_bus(AudioBus bus)
{
    if (!stream_mode || (unsigned)bus > AUDIO_EFFECT) return;
    LightLock_Lock(&stream_lock);
    for (unsigned i = 0; i < STREAM_LANES; ++i) {
        if (stream_lane_bus(i) != bus) continue;
        stream_requests[i] = UINT32_MAX;
        stream_pending[i] = true;
    }
    LightLock_Unlock(&stream_lock);
    LightEvent_Signal(&stream_wake);
}

void audio_pause_bus(AudioBus bus, bool paused)
{
    if (!stream_mode || (unsigned)bus > AUDIO_EFFECT) return;
    LightLock_Lock(&stream_lock);
    stream_bus_pause[bus] = paused;
    stream_pause_pending = true;
    LightLock_Unlock(&stream_lock);
    LightEvent_Signal(&stream_wake);
}

AudioStreamStats audio_stream_stats(void)
{
    return (AudioStreamStats){.resources = stream_count,
        .underruns = __atomic_load_n(&stream_underruns, __ATOMIC_RELAXED),
        .read_errors = __atomic_load_n(&stream_errors, __ATOMIC_RELAXED),
        .loops = __atomic_load_n(&stream_loops, __ATOMIC_RELAXED),
        .blocks = __atomic_load_n(&stream_blocks, __ATOMIC_RELAXED)};
}

static void bank_mix(AudioBus bus)
{
    /* The fallback bank contains only music and effects. */
    float gain = stream_bus_gain(bus);
    float mix[12] = {gain, gain};
    if (bus == AUDIO_MUSIC) ndspChnSetMix(0, mix);
    if (bus == AUDIO_EFFECT)
        for (unsigned i=1; i<=VOICES; ++i) ndspChnSetMix(i, mix);
}

static unsigned percent(unsigned value) { return value > 100 ? 100 : value; }

void audio_user_volume(unsigned master, unsigned music, unsigned effect, unsigned voice)
{
    uint32_t levels = percent(master) | (percent(music) << (8 * (1 + AUDIO_MUSIC))) |
                      (percent(effect) << (8 * (1 + AUDIO_EFFECT))) |
                      (percent(voice) << (8 * (1 + AUDIO_VOICE)));
    __atomic_store_n(&user_volume, levels, __ATOMIC_RELAXED);
    if (!ready) return;
    if (stream_mode) LightEvent_Signal(&stream_wake);
    else {
        bank_mix(AUDIO_MUSIC);
        bank_mix(AUDIO_EFFECT);
    }
}

void audio_set_bus_volume(AudioBus bus,float volume)
{
    if ((unsigned)bus>AUDIO_EFFECT || !(volume>=0 && volume<=1)) return;
    if (!ready) return;
    uint32_t bits;
    memcpy(&bits,&volume,sizeof(bits));
    if (__atomic_load_n(&stream_gain_bits[bus],__ATOMIC_RELAXED) == bits) return;
    __atomic_store_n(&stream_gain_bits[bus],bits,__ATOMIC_RELAXED);
    if (stream_mode) LightEvent_Signal(&stream_wake);
    else bank_mix(bus);
}
