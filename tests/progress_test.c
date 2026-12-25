/* Run in an empty temporary directory or pass its path as argv[1]. */
#include "progress.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { \
    if (!(expr)) { \
        fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

static void check_same(const Progress *a, const Progress *b)
{
    CHECK(a->stars == b->stars && a->serial == b->serial);
    CHECK(a->wins == b->wins && a->games == b->games && a->gift_taken == b->gift_taken);
    for (int i = 0; i < UP_COUNT; ++i)
        CHECK(a->level[i] == b->level[i]);
}

static void progression(void)
{
    Progress p;
    progress_init(&p);
    check_same(&p, &(Progress){ .stars = 2 });
    CHECK(progress_gift(&p) == 3 && p.stars == 5);
    CHECK(progress_gift(&p) == 0 && p.gift_taken && p.stars == 5);
    CHECK(progress_reward(&p, MATCH_WIN) == 4);
    CHECK(progress_reward(&p, MATCH_TIE) == 3);
    CHECK(progress_reward(&p, MATCH_LOSS) == 2);
    CHECK(p.stars == 14 && p.wins == 1 && p.games == 3);
    CHECK(progress_reward(&p, (Outcome)-1) == 0 && p.games == 3);
    CHECK(!progress_buy(&p, (Upgrade)-1) && !progress_buy(&p, UP_COUNT));
    CHECK(progress_cost(&p, UP_COUNT) == 0 && p.stars == 14);

    for (int i = 0; i < UP_COUNT; ++i) {
        for (unsigned n = 1; n <= 3; ++n) {
            CHECK(progress_cost(&p, i) == 2 * n);
            p.stars = 2 * n - 1;
            Progress before = p;
            CHECK(!progress_buy(&p, i));
            check_same(&p, &before);
            ++p.stars;
            CHECK(progress_buy(&p, i) && p.level[i] == n && p.stars == 0);
            CHECK(progress_reward(&p, MATCH_WIN) == 4 + p.level[UP_BONUS]);
            CHECK(progress_reward(&p, MATCH_LOSS) == 2 + p.level[UP_BONUS]);
            CHECK(progress_reward(&p, MATCH_TIE) == 3 + p.level[UP_BONUS]);
        }
        Progress capped = p;
        CHECK(!progress_cost(&p, i) && !progress_buy(&p, i));
        check_same(&p, &capped);
    }
    p.games = p.wins = p.stars = 9998;
    CHECK(progress_reward(&p, MATCH_WIN) == 1);
    CHECK(progress_reward(&p, MATCH_WIN) == 0);
    CHECK(p.games == 9999 && p.wins == 9999 && p.stars == 9999);
    progress_init(&p);
    p.stars = 9997;
    CHECK(progress_gift(&p) == 2 && p.stars == 9999);
    CHECK(progress_buy(&p, UP_COOL));
    CHECK(progress_gift(&p) == 0 && p.stars == 9997);
}

static void restore(const char *directory, const Progress *expected)
{
    Progress actual;
    CHECK(progress_load(&actual, directory));
    check_same(&actual, expected);
}

static void slots(const char *directory)
{
    char path[2][1024];
    for (int i = 0; i < 2; ++i) {
        int n = snprintf(path[i], sizeof path[i], "%s/pgsd%d.sav", directory, i);
        CHECK(n > 0 && (size_t)n < sizeof path[i]);
        /* Refuse to overwrite any pre-existing saves, even invalid ones. */
        errno = 0;
        FILE *file = fopen(path[i], "rb");
        CHECK(!file && errno == ENOENT);
    }
    Progress p = { .stars = 99 };
    CHECK(!progress_load(&p, directory));
    check_same(&p, &(Progress){ .stars = 2 });
    CHECK(!progress_save(&p, "") && p.serial == 0);
    CHECK(progress_gift(&p) == 3);
    CHECK(progress_buy(&p, UP_BONUS));
    CHECK(progress_reward(&p, MATCH_WIN) == 5);
    CHECK(progress_buy(&p, UP_COOL));
    CHECK(progress_save(&p, directory) && p.serial == 1);
    restore(directory, &p);
    Progress older = p;

    CHECK(progress_buy(&p, UP_COINS));
    CHECK(progress_reward(&p, MATCH_LOSS) == 3);
    CHECK(progress_save(&p, directory) && p.serial == 2);
    restore(directory, &p);
    CHECK(progress_load(&p, directory) && !progress_gift(&p));
    /* Swap a byte in the low-order star count, keeping the value in range. */
    FILE *file = fopen(path[1], "r+b");
    CHECK(file && fseek(file, 12, SEEK_SET) == 0);
    int original = fgetc(file);
    CHECK(original == (int)p.stars && fseek(file, 12, SEEK_SET) == 0);
    CHECK(fputc(original ^ 1, file) != EOF && fclose(file) == 0);
    restore(directory, &older);

    p = older;
    CHECK(progress_reward(&p, MATCH_TIE) == 4);
    CHECK(progress_save(&p, directory) && p.serial == 2);
    older = p;
    CHECK(progress_reward(&p, MATCH_WIN) == 5);
    CHECK(progress_save(&p, directory) && p.serial == 3);
    restore(directory, &p);
    file = fopen(path[0], "wb");
    CHECK(file && fwrite("PGSD", 1, 4, file) == 4 && fclose(file) == 0);
    restore(directory, &older);
    file = fopen(path[1], "ab");
    CHECK(file && fputc(0, file) == 0 && fclose(file) == 0);
    CHECK(!progress_load(&p, directory));
    check_same(&p, &(Progress){ .stars = 2 });

    p.serial = UINT32_MAX - 1u;
    CHECK(progress_save(&p, directory) && p.serial == UINT32_MAX);
    CHECK(progress_reward(&p, MATCH_WIN) == 4);
    CHECK(progress_save(&p, directory) && p.serial == 0);
    restore(directory, &p);
    CHECK(progress_save(&p, directory) && p.serial == 1);
    restore(directory, &p);
    older = p;
    p.level[UP_COINS] = 4;
    CHECK(!progress_save(&p, directory) && p.serial == 1);
    restore(directory, &older);
    CHECK(remove(path[0]) == 0 && remove(path[1]) == 0);
}

int main(int argc, char **argv)
{
    CHECK(argc <= 2);
    const char *directory = argc == 2 ? argv[1] : ".";
    CHECK(*directory);
    progression();
    slots(directory);
    puts("progress tests passed (rewards, costs, caps, dual-slot recovery, serial wrap)");
    return 0;
}
