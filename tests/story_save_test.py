"""Exercise the separate story and 99-round challenge checkpoint pairs."""
from pathlib import Path
import subprocess
import struct
import zlib
from tempfile import TemporaryDirectory
from story_fixture import write_challenge, write_story

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r'''
#include "story_save.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

static void check_load(StorySave expected)
{
    StorySave read;
    assert(story_save_load(&read,"."));
    assert(!memcmp(&expected,&read,sizeof read));
}

static void check_challenge(StorySave expected)
{
    StorySave read;
    assert(story_challenge_load(&read,"."));
    assert(!memcmp(&expected,&read,sizeof read));
}

static void challenge_test(StorySave regular)
{
    StorySave read=regular,zero={0};
    assert(!story_challenge_load(&read,".") && !memcmp(&read,&zero,sizeof read));
    assert(!story_challenge_write(&regular,"."));
    StorySave c={.stage=STORY_BATTLE,.level=5,.table_level=1,.lives=3,.flags=1};
    assert(!story_save_write(&c,"."));
    assert(story_challenge_write(&c,".") && c.serial==1);
    check_challenge(c);
    StorySave bad=c;
    bad.flags=0;
    assert(!story_challenge_write(&bad,".") && !story_save_write(&bad,"."));
    bad=c; bad.level=4;
    assert(!story_challenge_write(&bad,".") && !story_save_write(&bad,"."));
    bad=c; bad.table_level=0;
    assert(!story_challenge_write(&bad,"."));
    bad.table_level=4;
    assert(!story_challenge_write(&bad,"."));
    bad=c; bad.flags|=6u<<16;
    assert(!story_challenge_write(&bad,"."));
    bad=c; bad.flags|=100u<<24;
    assert(!story_challenge_write(&bad,"."));
    bad=c; bad.level_wins=99;
    assert(!story_challenge_write(&bad,"."));
    bad.stage=STORY_SEARCH;
    assert(!story_challenge_write(&bad,"."));
    bad.stage=STORY_OVER; bad.level_wins=100;
    assert(!story_challenge_write(&bad,"."));
    check_challenge(c);

    c.serial=0; c.level_wins=98; c.wins=21; c.table_level=3; c.xp=333; c.coins=17;
    c.flags|=(5u<<16)|(99u<<24);
    assert(story_challenge_write(&c,".") && c.serial==2);
    check_challenge(c);
    StorySave before_last=c;
    c.level_wins=99; c.stage=STORY_OVER;
    assert(story_challenge_write(&c,".") && c.serial==3);
    check_challenge(c);
    check_load(regular);
    FILE *f=fopen("challenge0.sav","wb");
    assert(f && fputs("partial",f)>=0 && !fclose(f));
    check_challenge(before_last);
    check_load(regular);

    assert(story_save_load(&read,"fixtures") && read.level==4 && read.flags==0);
    assert(read.xp==0 && read.coins==0);
    read.xp=0x12345678; read.coins=123;
    assert(story_save_write(&read,"fixtures") && read.serial==2);
    assert(story_save_load(&read,"fixtures") && read.serial==2 &&
           read.xp==0x12345678 && read.coins==123);
    assert(story_challenge_load(&read,"fixtures") && read.stage==STORY_BATTLE &&
           read.level==5 && read.table_level==3 && read.level_wins==98 &&
           read.flags==(1u|(5u<<16)|(99u<<24)) && read.xp==0 && read.coins==0);
    assert(story_challenge_load(&read,"rewards") && read.xp==1999 && read.coins==8);
    assert(!story_challenge_load(&read,"swapped") && !memcmp(&read,&zero,sizeof read));
    assert(!story_save_load(&read,"swapped") && !memcmp(&read,&zero,sizeof read));
}

int main(void)
{
    StorySave state={.serial=34,.stage=42},zero={0};
    assert(!story_save_load(&state,"."));
    assert(!memcmp(&state,&zero,sizeof state));
    state=(StorySave){.stage=STORY_BATTLE,.level=1,.table_level=1,.lives=3,
                      .flags=0x12345678,.seed=0x87654321};
    assert(!story_save_write(&state,"no-directory") && state.serial==0);
    assert(story_save_write(&state,".") && state.serial==1);
    StorySave first=state;
    check_load(first);
    state=(StorySave){.serial=first.serial,.stage=STORY_SEARCH,.level=4,.table_level=4,
                      .lives=0,.wins=32,.losses=2,.draws=8,.flags=122,.seed=0xffffffff,
                      .inspected=0x80000001,.endings=0x7fe,.level_wins=26,.xp=22,.coins=45};
    assert(story_save_write(&state,".") && state.serial==2);
    check_load(state);
    challenge_test(state);
    StorySave bad=state;
    bad.stage=4;
    assert(!story_save_write(&bad,".") && bad.serial==2);
    bad=state; bad.level=0;
    assert(!story_save_write(&bad,"."));
    bad=state; bad.table_level=6;
    assert(!story_save_write(&bad,"."));
    bad=state; bad.lives=4;
    assert(!story_save_write(&bad,"."));
    check_load(state);

    /* New game must keep the last valid checkpoint until its own file is complete. */
    StorySave restart={.stage=STORY_BATTLE,.level=1,.table_level=1,.lives=3,.seed=10};
    assert(story_save_write(&restart,".") && restart.serial==3);
    check_load(restart);
    FILE *f=fopen("story0.sav","r+b");
    assert(f && !fseek(f,24,SEEK_SET));
    int b=fgetc(f);
    assert(b!=EOF && !fseek(f,24,SEEK_SET) && fputc(b^1,f)!=EOF && !fclose(f));
    check_load(state);
    state.stage=STORY_OVER;
    assert(story_save_write(&state,".") && state.serial==3);
    check_load(state);
    f=fopen("story0.sav","wb");
    assert(f && fputs("partial",f)>=0 && !fclose(f));
    state.stage=STORY_SEARCH; state.serial=2;
    check_load(state);
    f=fopen("story1.sav","ab");
    assert(f && fputc(0,f)!=EOF && !fclose(f));
    assert(!story_save_load(&state,".") && !memcmp(&state,&zero,sizeof state));
    assert(story_challenge_load(&state,".") && state.serial==2 && state.level_wins==98);
    StorySave v3={.stage=STORY_SEARCH,.level=2,.table_level=2,.lives=3,.seed=55,
                  .souls={0x80000001u,1u<<21},.offers=0x28321f19u,.tips=1,.coins=600};
    assert(story_save_write(&v3,"."));
    check_load(v3);
    StorySave invalid=v3;
    invalid.souls[1]|=1u<<22;
    assert(!story_save_write(&invalid,"."));
    invalid=v3; invalid.offers=55;
    assert(!story_save_write(&invalid,"."));
    invalid=v3; invalid.stage=STORY_BATTLE;
    assert(!story_save_write(&invalid,"."));
    StorySave paid=v3;
    paid.coins-=50;
    paid.souls[0]|=1u<<24;
    paid.inspected=2;
    assert(story_save_write(&paid,"."));
    check_load(paid);
    f=fopen("story1.sav","r+b");
    assert(f && !fseek(f,68,SEEK_SET) && fputc(0,f)!=EOF && !fclose(f));
    check_load(v3);
    StorySave v4=v3;
    v4.endings=(1u<<4)|(1u<<2);
    v4.run_endings=1u<<2;
    v4.nights=2;
    v4.inspected=TRIP_PENDING;
    assert(story_save_write(&v4,"."));
    check_load(v4);
    return 0;
}
'''


def main():
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        legacy = folder / "pgsd0.sav"
        legacy.write_bytes(b"prototype")
        story = write_story(folder / "fixtures", level=4)
        challenge = write_challenge(folder / "fixtures", wins=98, table_level=3, bgm=5, best=99)
        assert story.stat().st_size == challenge.stat().st_size == 64
        write_challenge(folder / "rewards", xp=1999, coins=8)
        swapped = folder / "swapped"
        swapped.mkdir()
        (swapped / story.name).write_bytes(challenge.read_bytes())
        (swapped / challenge.name).write_bytes(story.read_bytes())
        (folder / "test.c").write_text(HARNESS)
        subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-I"+str(ROOT / "source"), str(ROOT / "source/story_save.c"),
                        "test.c", "-o", "test.exe"], cwd=folder, check=True)
        subprocess.run([str(folder / "test.exe")], cwd=folder, check=True)
        saved = (folder / "story1.sav").read_bytes()
        assert len(saved) == 96 and saved[:8] == b"PGSTORY4"
        assert struct.unpack_from("<III", saved, 84) == (4, 2, zlib.crc32(saved[:-4]))
        upgraded = (folder / "fixtures/story1.sav").read_bytes()
        assert len(upgraded) == 72 and upgraded[:8] == b"PGSTORY2"
        assert struct.unpack_from("<III", upgraded, 60) == (0x12345678, 123, zlib.crc32(upgraded[:-4]))
        assert story.read_bytes() == (swapped / challenge.name).read_bytes()
        assert legacy.read_bytes() == b"prototype" and not (folder / "pgsd1.sav").exists()
    print("PASS: V1/V2 migration, V3 ledger, V4 endings and nights, offer validation, atomic rollback and challenge isolation")


if __name__ == "__main__":
    main()
