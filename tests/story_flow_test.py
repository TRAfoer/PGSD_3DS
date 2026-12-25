"""Play the converted story graphs through the real VM and round code, without a GPU."""
import json
import os
import sys
import subprocess
import tempfile
import shutil
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'tools'))
import story_rules

with tempfile.TemporaryDirectory(dir=root/'build/tmp') as tmp:
    out=Path(tmp)
    assets=root/'.local/original-full'
    strings=json.loads((assets/'events/text-zh-hans.json').read_bytes())
    with (out/'story_test_labels.h').open('w',encoding='utf8') as labels:
        for key in ('EVE_120_CHOICE_DOOR','EVE_220_CHOICE_END08','EVE_220_CHOICE_CONTINUE',
                    'EVE_240_CHOICE_CLOSE','EVE_240_CHOICE_CONTINUE','EVE_010_070'):
            value=strings['DA_LocalizeTextData_Event:'+key]
            labels.write(f'#define {key} {json.dumps(value,ensure_ascii=False)}\n')
    (out/'story_rules.h').write_text(story_rules.generate(assets))
    shutil.copyfile(assets/'drinks/drinks.bin',out/'drinks.bin')
    (out/'drinks.c').write_text('''#include <stdio.h>
#define fopen(name,mode) fopen("drinks.bin",mode)
#define ORIGINAL_DRINKS_TEST 1
#define STORY_DRINK_RULES 1
#include "original_drinks.c"
''')
    exe=out/'story.exe'
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Itests/events_stubs',
                    '-Isource','-I'+tmp,'tests/story_flow_test.c','source/story_flow.c','source/story_save.c',
                    'source/round.c','source/original_events.c','source/original_presentation.c',str(out/'drinks.c'),
                    '-lm','-o',str(exe)],cwd=root,check=True)
    env=dict(os.environ,PGSD_EVENT_ASSETS=str(assets/'events'))
    if '--routes' in sys.argv:
        # Each test starts without a profile. Route 12 checks the second way into END 8.
        logs=root/'build/full/checks/ending-routes'
        logs.mkdir(exist_ok=True,parents=True)
        # Route 13 repeats the 99-round challenge without any coin skips.
        for route in range(1,14):
            folder=out/str(route)
            folder.mkdir()
            shutil.copyfile(out/'drinks.bin',folder/'drinks.bin')
            with (logs/f'{route:02}.log').open('wb') as log:
                subprocess.run([str(exe),str(route)],cwd=folder,env=env,stderr=log,timeout=60,check=True)
    else:
        subprocess.run([str(exe)],cwd=tmp,env=env,check=True)
