"""Exercise the real cup state bridge against synthetic source clip metadata."""
from pathlib import Path
import os
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
with TemporaryDirectory(prefix='cups-',dir=ROOT/'build/tmp') as temp:
    folder=Path(temp)
    (folder/'citro3d.h').write_text('#pragma once\ntypedef struct C3D_Tex C3D_Tex;\ntypedef struct C3D_Mtx C3D_Mtx;\n')
    (folder/'redirect.h').write_text('#include <stdio.h>\nFILE *cup_fopen(const char *,const char *);\n')
    names=lambda values:b''.join(x.encode().ljust(24,b'\0') for x in values)
    colours=(1,1,1,1, 1,.84,.84,1, .047,.047,.7,1, .134,.134,1,1)
    (folder/'cups.bin').write_bytes(struct.pack('<8s72s96s3I16f',b'PGCUP001',names(('left','centre','right')),
        names(('start','loop','selected','pick')),1167,1000,375,*colours))
    exe=folder/'test.exe'
    flags=[]
    if '--shuffle' in sys.argv:
        sys.path.insert(0,str(ROOT/'tools'))
        import glass_shuffle
        (folder/'glass_shuffle.h').write_text(glass_shuffle.generate(ROOT/'.local/original-full'))
        flags=['-DPGSD_FULL']
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(folder),'-Isource',
        '-include',str(folder/'redirect.h'),'-Dfopen=cup_fopen',*flags,'source/original_cups.c',
        'tests/original_cups_runtime_test.c','-lm','-o',str(exe)],cwd=ROOT,check=True)
    subprocess.run([str(exe)],cwd=ROOT,env=dict(os.environ,PGSD_CUP_TEST=str(folder/'cups.bin')),check=True)
