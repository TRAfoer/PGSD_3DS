"""Produce an isolated story checkpoint for a release-build emulator test."""
from pathlib import Path
import struct
import zlib

STORY_BATTLE, STORY_SEARCH, STORY_OVER = 1, 2, 3
EVENT_CHALLENGE = 1
EVENT_LOSE_SEARCH = 1 << 13


def write_story(folder, search=True, lost=False, wins=1, lives=3, seed=1234, level=1,
                *, challenge=False, table_level=None, bgm=0, best=0, over=False, xp=0, coins=0,
                hard=False, bar_drink=False, souls=0, inspected=0):
    """Seed the first slot. Keep V1 compatibility coverage for runs with no rewards."""
    folder = Path(folder)
    stage = STORY_OVER if over else STORY_SEARCH if search else STORY_BATTLE
    flags = EVENT_LOSE_SEARCH if lost else 0
    if bar_drink:
        flags |= 1 << 11
    if not 0 <= lives <= 3:
        raise ValueError("Lives must be in 0..3")
    if challenge:
        level = 5
        if not (0 <= wins <= (99 if over else 98) and 0 <= best <= 99 and 0 <= bgm <= 5):
            raise ValueError("Invalid challenge progress, record or music selection")
        flags |= EVENT_CHALLENGE | (bgm << 16) | (best << 24)
        if hard:
            flags |= 1 << 15
    elif not 1 <= level <= 4 or bgm or best:
        raise ValueError("Story checkpoints require level 1..4 and no challenge settings")
    if table_level is None:
        table_level = 1 if challenge else level
    if not 1 <= table_level <= (3 if challenge else 5):
        raise ValueError("Invalid table level")
    magic = b"PGSTORY3" if souls else b"PGSTORY2" if xp or coins else b"PGSTORY1"
    prefix = struct.pack("<8s13I", magic, 1, stage, level, table_level, lives,
                         wins, int(lost), 0, flags, seed, inspected, 0, wins)
    if xp or coins or souls:
        prefix += struct.pack("<II", xp, coins)
    if souls:
        prefix += struct.pack("<QII", souls, 0, 0)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("challenge0.sav" if challenge else "story0.sav")
    path.write_bytes(prefix + struct.pack("<I", zlib.crc32(prefix)))
    return path


def write_challenge(folder, wins=0, lives=3, seed=1234, table_level=1, bgm=0, best=0,
                    over=False, search=False, lost=False, xp=0, coins=0, hard=False, bar_drink=False):
    """Seed a challenge checkpoint. wins counts completed and skipped rounds."""
    return write_story(folder, search=search, lost=lost, wins=wins, lives=lives, seed=seed,
                       challenge=True, table_level=table_level, bgm=bgm, best=best, over=over,
                       xp=xp, coins=coins, hard=hard, bar_drink=bar_drink)
