"""Record fresh dual-screen footage from the verified compact build, using isolated test saves."""
import hashlib,json,os,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root/'tests'))
from story_fixture import write_story,write_challenge
from battle_touch import PRESSES
from challenge_flow import MENU
base=root/'build/full/checks/dual-touch/cia/compact512'
v=json.loads((base/'verified.json').read_bytes())
app=base/v['stage']/'game.cxi'
with app.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==v['cxi']
out=Path('promo/work')/v['stage']
out.mkdir(parents=True,exist_ok=True)
Path('promo/work/source.json').write_text(json.dumps(v))
def run(name,a,b,params,keys,taps=()):
    folder=out/name
    folder.mkdir(exist_ok=True)
    (write_challenge if name=='challenge' else write_story)(folder,**params)
    cmd=[sys.executable,'-B','tests/azahar.py','--app',str(app),'--shots',','.join(map(str,range(a,b,2))),'--import-story',str(folder),'--expect-change']
    for p in keys:cmd+=['--press',p]
    for p in taps:cmd+=['--tap',p]
    with open(out/(name+'.log'),'w') as f:subprocess.run(cmd,env=dict(os.environ,PGSD_FULL='1'),stdout=f,check=True)
    loc=Path((out/(name+'.log')).read_text().splitlines()[0][11:])
    report=json.loads((loc/'report.json').read_bytes())
    assert not report['memory_faults']
    print(name,loc,[e for e in report['events'] if 'action=' in e or 'cards play' in e or 'challenge round=' in e],flush=True)
run('play',640,2020,dict(search=False),PRESSES[:5],['1010:160:108:40','1050:250:108:36','1086:160:108:36','1122:250:108:62','1220:250:108:30'])
run('hand',1290,2090,dict(search=False,xp=186,seed=1235,bar_drink=True),PRESSES[:5],['1390:160:108:30','1600:160:108:30'])
run('challenge',690,1080,dict(wins=98,best=98,xp=1500,table_level=3,coins=849),MENU+['400:A:30','515:A:30'])
run('bar',580,1110,dict(search=True,wins=3,seed=23,coins=500),PRESSES[:4]+['700:LEFT:92','755:UP:27','845:PADUP:8','975:RIGHT:92','1030:DOWN:27'])
