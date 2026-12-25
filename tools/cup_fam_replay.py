"""Encode continuous Old 3DS captures for the optional third-glass preview."""
from pathlib import Path
import json
import subprocess
from cup_table_preview import OUT


def encode():
    runs=json.loads((OUT/'drink-replay.json').read_bytes())
    assert len(runs)==3
    for name, slot in zip(runs,(1,0,2)):
        folder=OUT.parent/name
        events=json.loads((folder/'report.json').read_bytes())['events']
        assert any('action=lock ' in e and f'pick={slot} ' in e for e in events)
        assert any('action=settle ' in e for e in events)
        result=OUT/f'drink-{slot}.webm'
        proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','image2pipe','-c:v','png',
                               '-framerate','30','-i','pipe:0','-an','-c:v','libvpx-vp9',
                               '-cpu-used','4','-row-mt','1','-b:v','0','-crf','17',
                               '-pix_fmt','yuv420p',str(result)],stdin=subprocess.PIPE)
        with proc.stdin:
            for tick in range(4200,4882,2):
                proc.stdin.write((folder/f'frame_{tick:05d}_top.png').read_bytes())
        if proc.wait():
            raise RuntimeError(f'Failed to encode {name}')


if __name__=='__main__':
    encode()
