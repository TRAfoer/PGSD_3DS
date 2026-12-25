"""Exercise the production source-drink dealer and identity binding on the host."""
from pathlib import Path
import os
import struct
import subprocess
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
with TemporaryDirectory(prefix='drinks-',dir=ROOT/'build/tmp') as temp:
    folder=Path(temp)
    (folder/'citro3d.h').write_text('#pragma once\ntypedef struct C3D_Mtx C3D_Mtx;\n')
    (folder/'redirect.h').write_text('#include <stdio.h>\nFILE *drink_fopen(const char *,const char *);\n')
    blob=struct.pack('<8s5I',b'PGDRK001',3,2,6,54,2)
    for id,value in ((10,1),(20,5),(30,-3)):blob+=struct.pack('<3iI24s',id,value,1,0,b'source_icon')
    blob+=struct.pack('<4I',0,3,3,3)+bytes(54*16*4)
    blob+=struct.pack('<6I',60,3,3,40,4,2)
    blob+=b'number_array'.ljust(24,b'\0')+b'aura'.ljust(24,b'\0')
    blob+=struct.pack('<7f',480,240,80,1,.96,.86,1)+bytes(6*20)
    (folder/'drinks.bin').write_bytes(blob)
    exe=folder/'test.exe'
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(folder),'-Isource',
        '-include',str(folder/'redirect.h'),'-Dfopen=drink_fopen','-DORIGINAL_DRINKS_TEST',
        'source/original_drinks.c','tests/original_drinks_runtime_test.c','-lm','-o',str(exe)],cwd=ROOT,check=True)
    subprocess.run([str(exe)],cwd=ROOT,env=dict(os.environ,PGSD_DRINK_TEST=str(folder/'drinks.bin')),check=True)
