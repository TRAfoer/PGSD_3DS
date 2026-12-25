"""Test lounge interactions, upgrade purchases, SD restore and a rewarded game."""
import json
import struct
import zlib

from PIL import Image

from azahar import PROFILE_DIR, BUILD, SAVE_NAMES, require, run_scenario

APP = BUILD / "checks/PGSD_Test.3dsx"


def profile(stars, levels="0,0,0", gift=1, games=0, saved=1):
    # The only completed match in this script is a win.
    return (f"PGSD profile stars={stars} upgrades={levels} gift={gift} "
            f"games={games} wins={games} saved={saved}")


def verify(folder, expected):
    report = json.loads((folder / "report.json").read_text(encoding="utf8"))
    events = report["events"]
    require(report["exited"] and "PGSD exit" in events, "Guest did not request exit")
    profiles = [e for e in events if e.startswith("PGSD profile ")]
    require(profiles == expected, f"Expected {expected}, observed {profiles}")
    # Independently verify both 3DS-written slots, including the final purchase.
    slots = {}
    for name in SAVE_NAMES:
        data = (folder / PROFILE_DIR / name).read_bytes()
        magic, version, serial, stars, wins, games, coins, cool, bonus, gift, crc = struct.unpack(
            "<4s5I4BI", data)
        require(magic == b"PGSD" and version == 1 and zlib.crc32(data[:-4]) == crc,
                f"Invalid save in {name}")
        require(wins == games, "Unexpected win/loss counters")
        slots[serial] = profile(stars, f"{coins},{cool},{bonus}", gift, games)
    require(len(slots) == 2 and slots[max(slots)] == expected[-1], f"Incorrect save data {slots}")
    return report


def check_camera(folder, ticks):
    """Check changes across the middle of the 3D view, away from the HUD."""
    previous = None
    for tick in ticks:
        with Image.open(folder / f"frame_{tick:05d}_top.png") as screen:
            pixels = screen.tobytes()[50 * 400 * 3:185 * 400 * 3]
        if previous:
            changed = sum(abs(a - b) > 10 for a, b in zip(previous, pixels))
            require(changed > len(pixels) * 0.03, f"View did not move before tick {tick}")
        previous = pixels


def main():
    first = run_scenario(APP, [15, 55, 90, 150, 220, 260, 350, 415, 452], [
        # Visit the gift, attempt a repeat, then go to the workshop.
        "35:Y", "70:Y", "105:A", "135:A", "165:Y", "195:Y", "225:A",
        # Buy coins and cooling. One remaining star cannot buy the bonus.
        "265:A", "300:DOWN", "330:A", "365:DOWN", "395:A", "430:B",
        "470:START", "505:X",
    ])
    before = verify(first, [
        profile(2, gift=0, saved=0), profile(5), profile(5), profile(3, "1,0,0"),
        profile(1, "1,1,0"), profile(1, "1,1,0"),
    ])
    require(len({before["frames"][str(t)]["top"] for t in (15, 55, 90)}) == 3,
            "The three lounge stations have identical views")
    views = [1180, 1211, 1236, 1275]
    second = run_scenario(APP, [15, 115, 195, 228, 285, 440, 965, 1015, 1060, 1145, *views], [
        # Cycle locations, retry the gift, enter the table, suspend and resume.
        "35:Y", "65:Y", "95:A", "130:Y", "165:A", "205:L", "250:A",
        # Same picks as full_match.py. The opening bonus supplies four coins.
        "290:X", "320:A", "350:RIGHT", "380:Y", "410:A",
        "515:A", "545:A", "575:LEFT", "605:A",
        "700:A", "730:A", "760:LEFT", "790:A", "820:A",
        "850:A", "875:A", "900:RIGHT", "925:A",
        # A full reveal lasts 72 ticks. Return to the lounge, spend the reward.
        "1020:X", "1050:X", "1080:UP", "1115:A", "1160:B",
        # Walk away from the table, turn, and tilt the camera with R.
        "1185:DOWN:24", "1215:RIGHT:17", "1240:R:20",
        "1290:START", "1320:X",
    ], first / PROFILE_DIR)
    after = verify(second, [
        profile(1, "1,1,0"), profile(1, "1,1,0"), profile(5, "1,1,0", games=1),
        profile(3, "1,1,1", games=1),
    ])
    phases = [e for e in after["events"] if e.startswith("PGSD phase=")]
    perks = [e for e in after["events"] if e.startswith("PGSD match ")]
    require(perks == ["PGSD match limit=11 coins=4"], f"Unexpected match bonuses {perks}")
    require(len([e for e in phases if "action=init" in e]) == 1 and
            "action=init heat=0,0 coins=4 " in phases[0], "Missing coin upgrade or lost suspended match")
    def controls(tick):
        with Image.open(second / f"frame_{tick:05d}_top.png") as screen:
            return screen.crop((8,208,384,236)).tobytes()

    require(controls(195) == controls(285) != controls(228),
            "Did not leave and resume the same match")
    require(len([e for e in phases if "action=settle" in e]) == 4 and
            "phase=over round=4 action=settle heat=5,11" in phases[-1], "Unexpected match outcome")
    check_camera(second, views)
    print("PASS: gift claimed once, two purchases, insufficient funds, SD restore, "
          "suspend/resume, 4-coin start, one win reward and a third purchase.")


if __name__ == "__main__":
    main()
