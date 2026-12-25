"""Record additional dual LCD cuts and unaltered emulator mixes on isolated SD cards."""
from pathlib import Path
import os,sys,subprocess,hashlib,json
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root/'tests'))
from story_fixture import write_story,write_challenge
from battle_touch import PRESSES
from challenge_flow import MENU
base=root/'build/full/checks/dual-touch/cia/compact512'
v=json.loads((base/'verified.json').read_bytes())
app=base/v['stage']/'game.cxi'
with app.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==v['cxi']
out=Path('promo/work/montage')
def record(name,ranges,params,keys,taps):
    if len(sys.argv)>1 and name not in sys.argv[1:]:return
    path=out/name
    path.mkdir(parents=True,exist_ok=True)
    (write_challenge if name=='last' else write_story)(path,**params)
    ticks=[str(t) for a,b in ranges for t in range(a,b,2)]
    cmd=[sys.executable,'-B','tests/azahar.py','--app',str(app),'--shots',','.join(ticks),'--import-story',str(path),'--expect-change','--capture-pcm','--expect-audio','--timeout','290']
    for p in keys:cmd+=['--press',p]
    for p in taps:cmd+=['--tap',p]
    with open(path/'capture.log','w') as f:subprocess.run(cmd,env=dict(os.environ,PGSD_FULL='1'),stdout=f,check=True)
    loc=Path((path/'capture.log').read_text().splitlines()[0][11:])
    r=json.loads((loc/'report.json').read_bytes())
    assert not r['memory_faults']
    print(name,loc,[e for e in r['events'] if any(a in e for a in ['focus ','discovery','event start','challenge round','action=','examine='])],flush=True)
record('story',[(54,1952)],dict(search=True),PRESSES[:4],
        ['1090:160:196:28','1540:160:112:28','1830:160:54:28'])
record('last',[(90,1690)],dict(wins=98,best=98,xp=1500,table_level=3,coins=849),MENU[:3]+['314:A:25','438:A:30','523:A:30','936:A:30','1370:A:30'],[])
record('explore',[(750,1682),(2220,3050)],dict(search=True,coins=100,seed=1),PRESSES[:4]+['915:LEFT:25','990:PADUP:21','2100:Y:25','2250:PADRIGHT:68','2405:UP:7'],
       ['1160:160:196:28','1920:160:168:25','2570:160:196:28','2750:72:46:28','2880:160:46:28','3030:245:198:28'])
record('intro',[(54,1154),(1780,3270)],dict(search=True),['30:A:25','200:A:32','285:A:28','640:A:30','820:A:30','1370:A:30','1570:A:30','1930:A:30','2240:PADUP:120'],['2510:160:196:70'])
