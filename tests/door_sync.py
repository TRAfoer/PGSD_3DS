"""Compare actual Old 3DS audio output to the beginning and end of SYS_NEWGAME."""
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.signal import correlate

from battle_touch import APP, ASSETS, ROOT
from challenge_flow import MENU
from stereo import views


def run(challenge):
    presses = MENU if challenge else ['30:A:23', '200:A:28']
    start = 250 if challenge else 200
    shots = [start + t for t in (50, 145, 245, 290, 420)]
    cmd = [sys.executable, '-B', 'tests/azahar.py', '--app', str(APP), '--assets', str(ASSETS),
           '--stereo', '100', '--shots', ','.join(map(str,shots)), '--capture-pcm', '--expect-audio']
    for spec in presses:
        cmd.extend(['--press',spec])
    result = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                            env=dict(os.environ,PGSD_FULL='1'), check=True, timeout=180)
    folder = Path(result.stdout.splitlines()[0].removeprefix('Run folder '))
    report = json.loads((folder/'report.json').read_bytes())
    assert not report['memory_faults']
    assert report['events'].count('PGSD door start') == 1
    # The rendered movie and the same caption occupy both eyes. The caption
    # must still be present in the fade to black at the end of the movie.
    captions = []
    for tick in shots[:-1]:
        left,right = views(folder,tick)
        assert np.array_equal(left,right)
        captions.append(left[12:28,55:145,:3].min(axis=2)>140)
    assert all(c.sum()>40 for c in captions)
    assert all(np.mean(c != captions[0])<.02 for c in captions[1:])
    last = views(folder,shots[-1])
    if challenge:
        assert not np.array_equal(*last)
    else:
        assert any(e.startswith('PGSD audio stream=667 bus=1 ') for e in report['events'])
    offsets = np.array(json.loads((folder/'mix.json').read_bytes()))
    mix = np.fromfile(folder/'mix.pcm','<i2').reshape(-1,2).mean(axis=1)
    voice = np.fromfile(ASSETS/'audio/0877.pcm','<i2').astype(float)
    # NDSP outputs 32,728 Hz, input is 24 kHz mono. Check that the last
    # syllables aren't replaced by the first comic voice on the same bus.
    origins = []
    for seconds in (.15,1.12,2.97,4.10,4.56):
        clip = np.interp((seconds+np.arange(9000)/32728)*24000,np.arange(len(voice)),voice)
        i = int(correlate(mix,clip,mode='valid').argmax())
        score = np.corrcoef(clip,mix[i:i+len(clip)])[0,1]
        assert score>.8,(seconds,score)
        origins.append(np.interp(i-seconds*32728,offsets[:,1],offsets[:,0]))
    assert np.ptp(origins)<4 and start<=origins[0]<shots[0], origins
    print('PASS:', 'challenge' if challenge else 'story', folder.name,
          'full welcome, matching captions in both eyes, start tick', round(origins[0]))


if __name__ == '__main__':
    run(False)
    run(True)
