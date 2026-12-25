"""Build the offline two-LCD mockup from the game's sheets and touch_animation test."""
import base64
import json
from pathlib import Path
import sys
from io import BytesIO

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from original_widgets import Widgets
from original_ui import ALIASES,PREFIX

def uri(data):
    return 'data:image/png;base64,'+base64.b64encode(data).decode('ascii')

def build():
    checks=ROOT/'build/full/checks'
    widgets=checks/'dual-touch/widgets'
    out=checks/'hand-preview'
    out.mkdir(exist_ok=True)
    layout=json.loads((widgets/'layouts.json').read_bytes())['layers']
    shot=json.loads((checks/'touch-animation-latest.json').read_bytes())
    source=Path(shot['folder'])
    art=Widgets(ROOT/'.local/original-full')
    def texture(path):
        img=art.image(path)
        f=BytesIO()
        img.save(f,'PNG')
        return uri(f.getvalue())
    layers={k:uri((widgets/layout[k]['file']).read_bytes()) for k in ('lcd_table','card_faces','draw_sources')}
    layers.update(ring=texture(PREFIX+'Effect/Glass/T_MAT_CIRCLE'),
                  stroke=texture(PREFIX+ALIASES['dialogue.obi']),
                  line=texture(PREFIX+ALIASES['line.alcohol']),
                  money=texture(PREFIX+ALIASES['money']),band=texture(PREFIX+ALIASES['band.white']),
                  status=texture(PREFIX+'UI/Common/Texture/title03_Button_Normal_'),
                  duel=texture(next(k for k in art.assets if k.endswith('Hand_focus_obi_1W_Dup_0'))),
                  pause=texture(PREFIX+ALIASES['pause']),memo=texture(PREFIX+ALIASES['dialogue.main']))
    header=(widgets/'battle_cards.h').read_text(encoding='utf8')
    cards=[json.loads(line.strip()[:-1].replace('{','[').replace('}',']'))
           for line in header.splitlines() if line.strip().startswith('{"')]
    assert len(cards)==18
    def frame(t,lcd):
        return uri((source/f'frame_{t:05d}_{lcd}.png').read_bytes())
    layers.update(rack=frame(980,'top'),
                  offer=frame(980,'bottom'))
    status=json.loads((checks/'status-view-latest.json').read_bytes())
    source=Path(status['folder'])
    for name in ('known','unknown'):
        capture=source/f"frame_{status['shots'][name]:05d}.png"
        (out/f'status-{name}.png').write_bytes(capture.read_bytes())
    # Sample only the top LCD. The lower LCD stays live during camera moves.
    def clip(start,length):
        return [frame(t,'top') for t in range(start,start+length,2)]
    # Prefer captures from before HUD integration to avoid painting labels
    # and the identified bottle twice in the interactive mock-up.
    folder=checks/'camera-preview'
    clean=json.loads((folder/'clean.json').read_bytes()) if (folder/'clean.json').exists() else {}
    def camera_source(name):
        if name in clean and (checks/clean[name]).is_dir():
            return checks/clean[name]
        return Path(json.loads((folder/(name+'.json')).read_bytes())['folder'])
    source=camera_source('shots')
    layers.update(table=frame(2010,'top'), handPano=frame(2144,'top'))
    motion=dict(cups=clip(2350,44),mock=clip(2760,44),
                handWide=clip(2110,20),handBack=clip(2220,20))
    source=camera_source('known')
    motion.update(wide=clip(3820,20),back=clip(3960,20))
    layers.update(motion=motion,pano=frame(3910,'top'),
                  cups=[frame(t,'top') for t in (4020,4120,4230)])
    draw=json.loads((checks/'card-draw-latest.json').read_bytes())
    source=Path(draw['folder'])
    times=[t for t in draw['shots'] if -10<=t-draw['start']<=163]
    replay=[[frame(t,'top'),frame(t,'bottom')] for t in times]
    html=Path(__file__).with_name('hand_preview.html').read_text(encoding='utf8')
    html=html.replace('/*ASSETS*/',json.dumps(dict(art=layers,cards=cards,replay=replay),ensure_ascii=False))
    (out/'index.html').write_text(html,encoding='utf8')
    cups=checks/'cup-preview'
    cups.mkdir(exist_ok=True)
    (cups/'index.html').write_text(html.replace('data-start="mock"','data-start="cups"'),encoding='utf8')
    print(out/'index.html')

if __name__=='__main__':
    build()
