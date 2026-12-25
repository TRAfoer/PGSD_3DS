"""Run a fixed-seed Old 3DS match, restart, resume and quit via tests/azahar.py."""
import json
import re

from azahar import BUILD, run_scenario

APP = BUILD / "checks/PGSD_Test.3dsx"

# Emulated 60 Hz ticks from the first visible LCD. Natural reveals take about
# 72 unpaused ticks. All actions must be reachable without a touch screen.
INPUTS = [
    "25:A",  # Enter from the lounge.
    # One reroll. Cancel before peeking, then try cancelling after peeking.
    "80:X", "105:A", "130:B", "155:A", "180:RIGHT", "205:Y", "230:B",
    "255:A", "266:A:2",  # Too early to skip.
    # Wrap left to cup three. Pause the reveal for longer than 1200 ms.
    "370:A", "400:A", "440:LEFT", "480:A",
    "515:START", "545:Y", "580:Y", "630:A",
    # Skip deal three. Holding A must not also start deal four.
    "730:A", "770:A", "800:LEFT", "830:A", "865:A:20",
    # Inspect and then select the middle cup.
    "940:A", "970:A", "1005:RIGHT", "1040:Y", "1075:A",
    # Restart, resume, verify input is live, then explicitly quit.
    "1200:A", "1240:START", "1280:B", "1310:A", "1340:START", "1370:X",
]


def expected_events():
    """Golden sequence from seed 0x50534744, including all score transitions."""
    def state(phase, number, action, heat, coins=2, focus=0, peek=-1, cpu=-1):
        pick = focus if cpu >= 0 else -1
        return (f"PGSD phase={phase} round={number} action={action} heat={heat} "
                f"coins={coins} focus={focus} peek={peek} pick={pick} cpu={cpu}")

    return [
        state("group", 1, "init", "0,0", 3),
        state("group", 1, "reroll", "0,0"),
        state("pick", 1, "accept", "0,0"),
        state("group", 1, "cancel", "0,0"),
        state("pick", 1, "accept", "0,0"),
        state("pick", 1, "move", "0,0", focus=1),
        state("pick", 1, "peek", "0,0", focus=1, peek=1),
        state("reveal", 1, "lock", "0,0", focus=1, peek=1, cpu=0),
        state("result", 1, "settle", "0,1", focus=1, peek=1, cpu=0),
        state("group", 2, "next", "0,1"),
        state("pick", 2, "accept", "0,1"),
        state("pick", 2, "move", "0,1", focus=2),
        state("reveal", 2, "lock", "0,1", focus=2, cpu=1),
        "PGSD pause=1", "PGSD mute=1", "PGSD mute=0", "PGSD pause=0",
        state("result", 2, "settle", "0,6", focus=2, cpu=1),
        state("group", 3, "next", "0,6"),
        state("pick", 3, "accept", "0,6"),
        state("pick", 3, "move", "0,6", focus=2),
        state("reveal", 3, "lock", "0,6", focus=2, cpu=0),
        state("result", 3, "settle", "1,9", focus=2, cpu=0),
        state("group", 4, "next", "1,9"),
        state("pick", 4, "accept", "1,9"),
        state("pick", 4, "move", "1,9", focus=1),
        state("pick", 4, "peek", "1,9", focus=1, peek=1),
        state("reveal", 4, "lock", "1,9", focus=1, peek=1, cpu=0),
        state("over", 4, "settle", "5,11", focus=1, peek=1, cpu=0),
        state("group", 1, "restart", "0,0", 3),
        "PGSD pause=1", "PGSD pause=0",
        state("pick", 1, "accept", "0,0", 3),
        "PGSD pause=1", "PGSD exit",
    ]


def check(folder):
    report = json.loads((folder / "report.json").read_text(encoding="utf8"))
    if not report["exited"] or report["memory_faults"]:
        raise RuntimeError("Missing guest exit or memory fault")
    events = report["events"]
    if len([e for e in events if e.startswith("PGSD begin seed=1347635012 ")]) != 1:
        raise RuntimeError("Expected the fixed-seed PGSD_Test build")
    observed = [e for e in events if e.startswith(("PGSD phase=", "PGSD pause=",
                                                  "PGSD mute=", "PGSD exit"))]
    expected = expected_events()
    for i in range(max(len(expected), len(observed))):
        if expected[i:i+1] != observed[i:i+1]:
            raise RuntimeError(f"Event {i}: expected {expected[i:i+1]}, got {observed[i:i+1]}")

    # libretro tick prefixes include repeated frames. Exclude paused ticks
    # to check the simulated clock independently of host rendering speed.
    log = (folder / "azahar.log").read_text(encoding="utf8", errors="replace")
    ticks = re.findall(r"^(\d+) .*\bPGSD (?:.*?action=)?(lock|settle|pause=[01])\b", log, re.M)
    elapsed = []
    for tick, event in ticks:
        if event == "lock":
            start = int(tick)
        elif event == "pause=1":
            paused = int(tick)
        elif event == "pause=0":
            start += int(tick) - paused
        elif event == "settle":
            elapsed.append(int(tick) - start)
    if len(elapsed) != 4 or any(not (25 <= t <= 45 if i == 2 else 62 <= t <= 83)
                                for i, t in enumerate(elapsed)):
        raise RuntimeError(f"Unexpected unpaused reveal durations {elapsed}")
    print(f"PASS: 4 settlements, heat 5/11, restart 0/0, 3 coins, resume, exit. Reveal ticks {elapsed}")


def main():
    check(run_scenario(APP, [15, 65, 330, 600, 910, 1180, 1230, 1260, 1330], INPUTS))


if __name__ == "__main__":
    main()
