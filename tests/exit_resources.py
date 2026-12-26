"""Relink a built compact512 application and run an isolated HOME cancellation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from story_fixture import write_story

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "build/full/checks/dual-touch/cia/compact512"
TOOLS = Path(os.getenv("CTR_SDK_ROOT", "C:/devkitPro/3ds")) / "cia-tools"
LINK = r"""
set -eu
source "${CTR_SDK_ROOT:-/mnt/c/devkitPro/3ds}/env.sh"
export TMPDIR="$PWD/$1"
arch=(-march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft)
arm-none-eabi-gcc "${arch[@]}" -std=gnu11 -O2 -Wall -Wextra -Werror -D__3DS__ \
    -isystem "$CTRULIB/include" -c tests/exit_resources.c -o "$1/audit.o"
arm-none-eabi-gcc "${arch[@]}" -specs=3dsx.specs -Wl,--gc-sections,--wrap=gspSubmitGxCommand \
    -Wl,--wrap=main,--wrap=aptMainLoop,--wrap=HIDUSER_EnableGyroscope,--wrap=HIDUSER_DisableGyroscope \
    -Wl,--wrap=svcControlMemory,--wrap=svcExitProcess \
    -Wl,--wrap=fopen,--wrap=fclose,--wrap=threadCreate,--wrap=threadJoin,--wrap=threadFree,--wrap=romfsUnmount \
    -o "$1/audit.elf" "$1/audit.o" "$2"/*.o \
    -L"$CTRULIB/lib" -L"$PORTLIBS/lib" -lcitro2d -lcitro3d -lctru -llz4 -lz -lm
"""


ACTIVE = "PGSD audit active gyro=1 workers=2"
SUSPENDED = "PGSD audit suspend gyro=0"
CLEAN = "PGSD audit exit rc=0 gyro=0 workers=0 files=0 unmounted=1 dsp=0 linear=0 vram=0 errors=0"
RELEASED = "PGSD audit runtime heap_freed=1 linear_freed=1"


def check(app, presses, expected, *, new=False, title=False):
    args = [sys.executable, "-B", "tests/azahar.py", "--app", app, "--import-story", app.parent,
            "--shots", "100,680", "--expect-exit", "--expect-audio"]
    if new:
        args.append("--new-3ds")
    intro = ["30:A:25"]
    if not title:
        intro.extend(["110:DOWN:28", "200:A:32", "285:A:28"])
    for press in [*intro, *presses]:
        args.extend(["--press", press])
    run = subprocess.run(args, cwd=ROOT, env=dict(os.environ, PGSD_FULL="1"),
                         stdout=subprocess.PIPE, text=True, timeout=120)
    print(run.stdout, end="", flush=True)
    run.check_returncode()
    out = Path(next(s.removeprefix("Run folder ") for s in run.stdout.splitlines()
                    if s.startswith("Run folder ")))
    report = json.loads((out / "report.json").read_bytes())
    audit = [s for s in report["events"] if s.startswith("PGSD audit ")]
    print(*audit, sep="\n", flush=True)
    assert audit == [*expected, CLEAN, RELEASED], audit


def main():
    if (BASE / "arm/main.o").stat().st_mtime < (ROOT / "source/main.c").stat().st_mtime:
        raise RuntimeError("Rebuild first with bash build.sh full touch compact512")
    stage = BASE / json.loads((BASE / "verified.json").read_bytes())["stage"]
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        work = Path(tmp)
        subprocess.run(["wsl.exe", "-d", "Ubuntu", "-e", "bash", "-s", "--",
                        work.relative_to(ROOT).as_posix(), (BASE / "arm").relative_to(ROOT).as_posix()],
                       input=LINK.encode(), cwd=ROOT, check=True)
        app = work / "audit.cxi"
        subprocess.run([TOOLS / "makerom.exe", "-f", "cxi", "-target", "t", "-rsf", "standalone.rsf",
                        "-elf", work / "audit.elf", "-icon", "icon.smdh", "-banner", "banner.bnr",
                        "-exefslogo", "-DAPP_ROMFS=romfs", "-o", app], cwd=stage, check=True)
        write_story(work, search=True, wins=3, seed=23, coins=500)
        for new in (False, True):
            check(app, ["800:UP:25"], ["PGSD audit active gyro=0 workers=2", SUSPENDED],
                  new=new, title=True)
        check(app, ["800:UP:25"], [ACTIVE, SUSPENDED], new=True)
        # Each wake auto-pauses. Resume before checking the next handoff.
        check(app, ["800:LEFT:25", "1020:START:30", "1260:RIGHT:25", "1480:START:30", "1720:UP:25"],
              [ACTIVE, "PGSD audit sleep gyro=0", ACTIVE, SUSPENDED, ACTIVE, SUSPENDED])
        check(app, ["1210:START:35", "1410:X:40"], [], new=True)


if __name__ == "__main__":
    main()
