"""Play a single encounter on the latest verified build and record the two LCDs + stereo mix."""
from pathlib import Path
import sys,subprocess,os,json,hashlib
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root/'tests'))
from story_fixture import write_story
base=root/'build/full/checks/dual-touch/cia/compact512'
v=json.loads((base/'verified.json').read_bytes())
app=base/v['stage']/'game.cxi'
with app.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==v['cxi']
out=Path('promo/work/continuous')
out.mkdir(parents=True,exist_ok=True)
write_story(out,search=False,xp=186,seed=1235,bar_drink=True)
cmd=[sys.executable,'-B','tests/azahar.py','--app',str(app),'--shots',','.join(map(str,range(54,2682,2))),'--import-story',str(out),'--expect-change','--capture-pcm','--expect-audio','--timeout','290']
for p in ['30:A:25','194:DOWN:28','258:A:32','346:A:28','672:A:30']:
    cmd+=['--press',p]
for p in ['1040:160:108:30','1180:160:108:30','1630:160:108:40','1670:250:108:42','1712:160:108:65','1830:160:108:30']:
    cmd+=['--tap',p]
with open(out/'capture.log','w') as f:subprocess.run(cmd,env=dict(os.environ,PGSD_FULL='1'),stdout=f,check=True)
loc=Path((out/'capture.log').read_text().splitlines()[0][11:])
report=json.loads((loc/'report.json').read_bytes())
assert not report['memory_faults']
print(loc,[e for e in report['events'] if 'action=' in e or 'cards play' in e or 'cards resolved' in e])
