"""Relink the existing full test build with a simulated HOME resume and close."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
CHECKS=ROOT/'build/full/checks'

LINK=r"""
set -eu
source "${CTR_SDK_ROOT:-/mnt/c/devkitPro/3ds}/env.sh"
export TMPDIR="$PWD/$1"
arch=(-march=armv6k -mtune=mpcore -mfloat-abi=hard -mtp=soft)
arm-none-eabi-gcc "${arch[@]}" -D__3DS__ -std=gnu11 -O2 -Wall -Wextra -Werror \
    -isystem "$CTRULIB/include" -c tests/home_exit.c -o "$1/home.o"
arm="$2"
arm-none-eabi-gcc "${arch[@]}" -specs=3dsx.specs -Wl,--gc-sections \
    -Wl,--wrap=aptMainLoop,--wrap=gspSubmitGxCommand -o "$1/home.elf" "$1/home.o" \
    "$arm"/{test,round,audio,scene,hud,lounge,hub,progress,media,entry_trace,story_flow,story_save,original_*}.o \
    -L"$CTRULIB/lib" -L"$PORTLIBS/lib" -lcitro2d -lcitro3d -lctru -llz4 -lz -lm
3dsxtool "$1/home.elf" "$1/home.3dsx" --smdh="$arm/app.smdh" --romfs="$1/romfs.bin"
"""


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    variant=parser.add_mutually_exclusive_group()
    variant.add_argument('--dual-menu',action='store_true')
    variant.add_argument('--battle-touch',action='store_true')
    parser.add_argument('--stereo',action='store_true')
    args=parser.parse_args()
    dual=args.dual_menu or args.battle_touch
    build=CHECKS/('dual-touch' if args.battle_touch else 'dual-menu') if dual else CHECKS.parent
    test=(build/'checks/PGSD_Test.3dsx').read_bytes()
    romfs,=struct.unpack_from('<I',test,40)
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp:
        folder=Path(tmp)
        (folder/'romfs.bin').write_bytes(test[romfs:])
        subprocess.run(['wsl.exe','-d','Ubuntu','-e','bash','-s','--',folder.relative_to(ROOT).as_posix(),
                        (build/'arm').relative_to(ROOT).as_posix()],
                       cwd=ROOT,input=LINK.encode(),check=True)
        # Restore at guest frame 20 and close at 65. Allow for the first
        # menu atlas read and voice start before comparing held frames.
        shots='1,12,45,58' if args.battle_touch else '1,12'
        run=subprocess.run([sys.executable,'-B','tests/azahar.py','--app',str(folder/'home.3dsx'),
                            *(['--stereo','100'] if args.stereo else []),
                            '--assets','.local/original-full','--shots',shots,'--expect-exit',
                            *([] if dual else ['--expect-black-bottom']),'--expect-audio'],cwd=ROOT,env=dict(os.environ,PGSD_FULL='1'),
                           stdout=subprocess.PIPE,text=True,timeout=100)
        print(run.stdout,end='')
        out=Path(next(s.removeprefix('Run folder ') for s in run.stdout.splitlines()
                      if s.startswith('Run folder ')))
        report=json.loads((out/'report.json').read_bytes())
        events=[e for e in report['events'] if e.startswith(('PGSD test HOME','PGSD pause=', 'PGSD exit'))]
        print(events, 'process exited', report['exited'])
        run.check_returncode()
        if dual:
            assert any(e.startswith('PGSD lower=1 dim=140') for e in report['events'])
        assert events==['PGSD test HOME restored','PGSD pause=1','PGSD test HOME cancelled','PGSD exit']
        if args.stereo:
            assert any(e.startswith('PGSD stereo=1 ') for e in report['events'])
            assert any(f['top']!=f['right'] for f in report['frames'].values())
        if args.battle_touch:
            from PIL import Image
            # Restoring should replace gameplay with a stable pause menu.
            def menu_strip(tick):
                scale=2 if args.stereo else 1
                with Image.open(out/f'frame_{tick:05d}_bottom.png') as lcd:
                    assert lcd.size==(320//scale,240)
                    return lcd.crop((28//scale,0,292//scale,50)).convert('RGB').tobytes()
            previous,paused,held=map(menu_strip,(12,45,58))
            assert previous!=paused==held and any(paused), 'Missing or unstable lower menu after HOME'
        print('PASS: HOME restore, auto-pause and close without a second restore')


if __name__=='__main__':
    main()
