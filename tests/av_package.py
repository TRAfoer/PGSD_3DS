"""Run the installed touch ZIP with no fallback to the developer's asset tree."""
from pathlib import Path
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
import numpy as np
from PIL import Image
from battle_touch import APP, CHECKS, ROOT
from challenge_flow import MENU
from story_fixture import write_challenge


def verify():
    archive = APP.with_name('PGSD_3DS_Dual_Touch_SD.zip')
    with tempfile.TemporaryDirectory(dir=CHECKS) as tmp:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        game = Path(tmp)/'3ds/PGSD_3DS'
        assets = game/'assets'
        app = game/APP.name
        assert app.stat().st_size < 8*1024**2 and app.read_bytes() == APP.read_bytes()
        manifest = json.loads((game/'asset-manifest.json').read_bytes())
        for path, item in manifest.items():
            with (Path(tmp)/path).open('rb') as f:
                assert hashlib.file_digest(f, 'sha256').hexdigest() == item['sha256'], path
        data = (assets/'audio/catalog.bin').read_bytes()
        magic, version, count, _, size = struct.unpack_from('<8s4I',data)
        assert magic == b'PGSDAUD2' and version == 2
        names = [data[24+i*size+32:24+(i+1)*size].split(b'\0')[0].decode().split('/')[-1]
                 for i in range(count)]
        write_challenge(game, wins=17, xp=750, coins=849, hard=True, bar_drink=True)
        cmd = [sys.executable, '-B', str(ROOT/'tests/azahar.py'), '--app', str(app),
               '--assets', str(assets), '--import-story', str(game),
               '--shots','710,990,1360,1830,1960,2410,2660,2867,3190',
               '--expect-audio','--expect-change','--expect-exit']
        for p in [*MENU,'400:A:30','515:A:30','3370:START:32','3500:X:40']:
            cmd += ['--press', p]
        for t in ['1040:70:190:30','1160:70:190:30','1450:250:190:30','1570:250:190:30',
                  '2260:250:106:30','2400:250:106:30']:
            cmd += ['--tap', t]
        proc = subprocess.run(cmd,cwd=ROOT,env=dict(os.environ,PGSD_FULL='1'),
                              stdout=subprocess.PIPE,text=True,timeout=210)
        print(proc.stdout, end='')
        proc.check_returncode()
        folder = Path(next(s.removeprefix('Run folder ') for s in proc.stdout.splitlines()
                           if s.startswith('Run folder ')))
        report = json.loads((folder/'report.json').read_bytes())
        events = report['events']
        assert report['exited'] and not report['memory_faults'] and 'PGSD exit' in events
        assert not any('story interrupted' in e or 'event blocked=' in e or 'pending=BCS_ChobiCommand_RadialBlur' in e for e in events)
        fx = [names[int(m[1])] for e in events if (m:=re.search(r'audio stream=(\d+) bus=2',e))]
        print('SE', *fx)
        for key in ('FocusHand','FocusGlass','ChallengeBonus','GainCoins','BottleChange',
                    'JudgeBottleSlotin','Baccuhs_NumberUp_1'):
            assert key in fx, key
        assert fx.count('PutGlass') == 3
        draw = ['TrickCardServe', 'TakeTrickCard']
        assert [k for k in fx if k in draw] == draw
        cues = ['SelectGlass','CheersReaction','Drinking','DrinkingReaction']
        assert [k for k in fx if k in cues] == cues
        log = (folder/'azahar.log').read_text(encoding='utf8', errors='replace')
        for part in ['scene-stream.bin','media/portrait.bin','original/ui/font.pgf',
                     'original/ui/page_000.t3x','original/ui/sheets.bin']:
            assert '/assets/runtime/'+part in log, part
        with Image.open(folder/'frame_00990_top.png') as im:
            pixels = np.array(im.convert('RGB'),float)
        assert not pixels[:7].any() and not pixels[232:].any()
        window = pixels[31:59,94:126] @ [.2126,.7152,.0722]
        contrast = abs(np.diff(window,axis=1)).mean()
        print('Window horizontal contrast',round(contrast,2))
        assert 2 < contrast < 45 and window.mean()>50
        (CHECKS/'av-package-latest.json').write_text(json.dumps(dict(folder=str(folder),
            contrast=contrast, effects=fx),indent=2), encoding='utf8')
        print('PASS: extracted SD archive, external streams, focus and action audio')


if __name__ == '__main__':
    verify()
