"""Exercise the real 3DS presentation code with a recording display and media player."""
import json
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]


def verify_assets(exe,folder):
    sys.path.insert(0,str(ROOT/'tools'))
    from event_graph import parse,script_index
    from original_properties import Properties
    props=Properties(folder/'properties')
    catalogue=json.loads((folder/'media/index.json').read_bytes())
    clips={row['source']:row for row in catalogue['clips']}
    entries=json.loads((folder/'ui/images/manifest.json').read_bytes())['entries']
    movies=set()
    stills=set()
    for path in script_index(folder/'events').values():
        for node in parse(path.read_bytes())[1]:
            if node['type']=='BCS_ChobiCommand_PlayMovie':
                movies.add(node['resource'])
            if node['type']=='BCS_ChobiCommand_ChangeComicImage' and node['resource'] and not node['resource'].endswith('/MT_Comic_Movie'):
                stills.add(node['resource'])
    for name in sorted(movies):
        package='/Game/Bacchus/Art/UI/Comic/Movie/'+name.removesuffix('.mp4')
        data=props.package(package)[0]['Properties']['FamAnimationData']
        source=data['MediaSource']['ObjectPath'].split('/Movie/')[1].split('.')[0]+'.mp4'
        loop=data['MediaPlayerOptions']['Loop'].endswith('::Enabled')
        duration=round(clips[source]['duration_120hz']*1000/120)
        subprocess.run([str(exe),name,source,str(int(loop)),str(duration)],cwd=ROOT,check=True,timeout=5)
    for name in stills:
        assert (folder/'ui/images'/entries[name]['file']).is_file(), name
    print(f"PASS: {len(movies)} comic movies with original media, loops and durations, {len(stills)} indexed stills")


with TemporaryDirectory() as folder:
    exe=Path(folder)/'comic.exe'
    subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-Itests/events_stubs','-Isource',
                    'source/original_presentation.c','tests/comic_presentation_test.c','-lm','-o',str(exe)],
                   cwd=ROOT,check=True)
    subprocess.run([str(exe)],cwd=ROOT,check=True,timeout=10)
    assets=ROOT/'.local/original-full'
    if (assets/'properties/index.json').is_file():
        verify_assets(exe,assets)
