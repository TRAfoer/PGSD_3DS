#include "progress.h"
#include <stdio.h>
#include <string.h>

enum { MAX_STAT = 9999, MAX_LEVEL = 3 };

void progress_init(Progress *p)
{
    *p = (Progress){ .stars = 2 };
}

static unsigned credit(Progress *p, unsigned amount)
{
    unsigned space = MAX_STAT - p->stars;
    if (amount > space)
        amount = space;
    p->stars += amount;
    return amount;
}

unsigned progress_gift(Progress *p)
{
    if (p->gift_taken)
        return 0;
    p->gift_taken = true;
    return credit(p, 3);
}

unsigned progress_reward(Progress *p, Outcome outcome)
{
    static const unsigned payout[] = { [MATCH_WIN] = 4, [MATCH_LOSS] = 2, [MATCH_TIE] = 3 };
    if ((unsigned)outcome >= sizeof payout / sizeof payout[0])
        return 0;
    if (p->games < MAX_STAT)
        ++p->games;
    if (outcome == MATCH_WIN && p->wins < MAX_STAT)
        ++p->wins;
    return credit(p, payout[outcome] + p->level[UP_BONUS]);
}

unsigned progress_cost(const Progress *p, Upgrade up)
{
    if ((unsigned)up >= UP_COUNT || p->level[up] >= MAX_LEVEL)
        return 0;
    return 2 * (p->level[up] + 1);
}

bool progress_buy(Progress *p, Upgrade up)
{
    unsigned cost = progress_cost(p, up);
    if (!cost || p->stars < cost)
        return false;
    p->stars -= cost;
    ++p->level[up];
    return true;
}

/* Version 1 uses little-endian fields, independent of native struct layout.
 * 0 magic, 4 version, 8 serial, 12 stars, 16 wins, 20 games,
 * 24..26 levels, 27 gift, 28 CRC-32 of the preceding bytes. */
enum { SAVE_BYTES = 32, CHECKSUM_OFFSET = 28, SAVE_VERSION = 1 };
_Static_assert(UP_COUNT == 3, "Update the save format when adding upgrades");

static uint32_t checksum(const uint8_t *data)
{
    uint32_t crc = UINT32_MAX;
    for (int i = 0; i < CHECKSUM_OFFSET; ++i) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ ((crc & 1u) ? UINT32_C(0xedb88320) : 0);
    }
    return ~crc;
}

static void put32(uint8_t *dst, uint32_t value)
{
    for (int i = 0; i < 4; ++i)
        dst[i] = (uint8_t)(value >> (8 * i));
}

static uint32_t get32(const uint8_t *src)
{
    uint32_t value = 0;
    for (int i = 0; i < 4; ++i)
        value |= (uint32_t)src[i] << (8 * i);
    return value;
}

static bool valid(const Progress *p)
{
    if (p->stars > MAX_STAT || p->games > MAX_STAT || p->wins > p->games)
        return false;
    for (int i = 0; i < UP_COUNT; ++i)
        if (p->level[i] > MAX_LEVEL)
            return false;
    return true;
}

static FILE *open_slot(const char *directory, unsigned slot, const char *mode)
{
    char path[1024];
    if (!directory || !*directory)
        return NULL;
    int n = snprintf(path, sizeof path, "%s/pgsd%u.sav", directory, slot);
    if (n < 0 || (size_t)n >= sizeof path)
        return NULL;
    return fopen(path, mode);
}

static bool read_slot(const char *directory, unsigned slot, Progress *p, uint8_t *data)
{
    FILE *file = open_slot(directory, slot, "rb");
    if (!file)
        return false;
    bool complete = fread(data, 1, SAVE_BYTES, file) == SAVE_BYTES &&
                    fgetc(file) == EOF && !ferror(file);
    if (fclose(file) || !complete || memcmp(data, "PGSD", 4) ||
        get32(data + 4) != SAVE_VERSION || data[27] > 1 ||
        get32(data + CHECKSUM_OFFSET) != checksum(data))
        return false;
    Progress value = {
        .serial = get32(data + 8),
        .stars = get32(data + 12),
        .wins = get32(data + 16),
        .games = get32(data + 20),
        .gift_taken = data[27] != 0,
    };
    for (int i = 0; i < UP_COUNT; ++i)
        value.level[i] = data[24 + i];
    /* An odd serial belongs in slot 0, and an even serial in slot 1. */
    if (!valid(&value) || (value.serial & 1u) == slot)
        return false;
    *p = value;
    return true;
}

bool progress_load(Progress *p, const char *directory)
{
    uint8_t data[SAVE_BYTES];
    Progress other;
    progress_init(p);
    bool first = read_slot(directory, 0, p, data);
    bool second = read_slot(directory, 1, &other, data);
    /* A small unsigned difference remains newer across serial wraparound. */
    if (second && (!first || other.serial - p->serial < UINT32_C(0x80000000)))
        *p = other;
    return first || second;
}

bool progress_save(Progress *p, const char *directory)
{
    if (!valid(p))
        return false;
    unsigned slot = p->serial & 1u;
    uint8_t data[SAVE_BYTES];
    memcpy(data, "PGSD", 4);
    put32(data + 4, SAVE_VERSION);
    put32(data + 8, p->serial + 1u);
    put32(data + 12, p->stars);
    put32(data + 16, p->wins);
    put32(data + 20, p->games);
    for (int i = 0; i < UP_COUNT; ++i)
        data[24 + i] = (uint8_t)p->level[i];
    data[27] = (uint8_t)p->gift_taken;
    put32(data + CHECKSUM_OFFSET, checksum(data));

    FILE *file = open_slot(directory, slot, "wb");
    if (!file)
        return false;
    bool complete = fwrite(data, 1, sizeof data, file) == sizeof data;
    if (fclose(file) || !complete)
        return false;

    Progress verified;
    uint8_t copy[SAVE_BYTES];
    if (!read_slot(directory, slot, &verified, copy) || memcmp(data, copy, sizeof data))
        return false;
    p->serial = verified.serial;
    return true;
}
