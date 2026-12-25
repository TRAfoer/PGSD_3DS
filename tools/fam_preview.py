"""Build the offline Fam offer study from the local game tables and private LCD capture."""
import base64
from itertools import groupby
import re
import json
import sys
import wave
from io import BytesIO
from pathlib import Path

from cup_table_preview import ROOT, OUT as CUPS, uri

sys.path.insert(0, str(ROOT/'tools/asset-converters'))
from original_ui import PREFIX, ALIASES
from original_widgets import Widgets

ASSETS = ROOT/'.local/original-full'
OUT = CUPS.parent/'fam-preview'
CUES = {1:'DOUBLE', 2:'TRIPLE', 3:'CHASER', 4:'SPIRYTUS', 6:'ASTARQUIL',
        7:'CHAOS', 8:'SUDDENDEATH', 9:'FOG', 11:'ARMAGEDDON', 12:'LIMIT',
        13:'DECREE', 14:'LAST', 15:'HANGOVER', 17:'BLESS', 19:'TAX'}


def suggestion_poses():
    """Use the original animation chooser and the displayed-frame log of the LCD study."""
    anim = json.loads((ASSETS/'events/animations.json').read_bytes())
    prefix = 'Bacchus.Anim.Fam.MainGame.Suggest'
    rows = {tag: {tuple(row[:-1]):row[-1] for key,row in anim['chooser_rows'] if key==tag}
            for tag in (prefix,prefix+'.Yes')}
    choices = []
    for condition, show in rows[prefix].items():
        _, _, low, high, start, end, tenth = condition
        assert low == high
        yes = rows[prefix+'.Yes'][condition]
        # Fourth-level / tenth-round pair. The one-shot Yes must end before
        # CS_Battle_FamRule_CutIn restarts the same media with looping enabled.
        special = low == 4 or (low == 5 and tenth == 1)
        if special:
            confirm = anim['assets'][yes]
            loop = next(a for a in anim['assets'] if a['package'].endswith('/DA_FamAnim_Idle_C_06_Loop'))
            assert confirm['source']==loop['source'] and not confirm['loop'] and loop['loop']
        # The next state requests MainGame.Idle. Its alcohol thresholds can
        # split a single suggestion row into two different resting poses.
        for tag, row in anim['chooser_rows']:
            if tag!='Bacchus.Anim.Fam.MainGame.Idle':
                continue
            _, _, lo, hi, left, right, multiple, idle = row
            if not lo<=low<=hi or multiple not in (-1,tenth):
                continue
            begin, last = max(start,left,0), min(end,right)
            if begin<=last:
                choices.append(dict(level=low, start=begin, end=last, tenth=tenth,
                                    special=special, show=show, yes=yes, idle=idle))
    sources = [f'Fam/T_FAM_{action}_A_TYPE{variant}.mp4'
               for variant in 'ABC' for action in ('SUGGEST','YES')]
    sources += ['Fam/T_FAM_STANDBY_A_TYPEC_05.mp4','Fam/T_FAM_STANDBY_A_TYPEC_06.mp4']
    poses = lcd_poses(anim, choices, ('show','yes'), 'fam-suggest', sources)
    idle_sources = [anim['assets'][i]['source'] for i in (29,31,34,35,36,38)]
    poses.update(lcd_poses(anim, choices, ('idle',), 'fam-idle', idle_sources))
    assert all(poses[c['idle']]['loop'] for c in choices)
    return choices, poses


def lcd_poses(anim, choices, keys, fixture, sources):
    # The captured media frame is held for three submissions. Use the middle tick.
    lcd = OUT.parent/(OUT/(fixture+'.txt')).read_text().strip()
    report = json.loads((lcd/'report.json').read_bytes())
    assert report['exited'] and not report['memory_faults']
    trace = (lcd/'azahar.log').read_text(encoding='utf8',errors='replace')
    timeline = re.findall(r'(?m)^(\d+).*?PGSD study=(\d+) frame=(\d+)',trace)
    movies = {c['source']:c for c in json.loads((ASSETS/'media/index.json').read_bytes())['clips']}
    poses = {}
    for idx in {c[k] for c in choices for k in keys}:
        asset = anim['assets'][idx]
        source = asset['source']
        number = sources.index(source)
        frames = []
        for tick,clip,frame in timeline:
            if int(clip)!=number:
                continue
            assert int(frame)==len(frames)
            t = int(tick)-report['first_visible']+1
            frames.append(uri((lcd/f'frame_{t:05d}_top.png').read_bytes()))
        assert len(frames)==movies[source]['frames']
        poses[idx] = dict(frames=frames, fps=120/movies[source]['step_120hz'], loop=asset['loop'])
    return poses


def build():
    art = Widgets(ASSETS)
    tables = ASSETS/'properties'
    index = {Path(k).stem:v['file'] for k,v in json.loads((tables/'index.json').read_bytes()).items()}
    def read(name):
        return json.loads((tables/index[name]).read_bytes())[0]['Properties']
    text = json.loads((ASSETS/'events/text-zh-hans.json').read_bytes())
    sounds = {v['package'].split('/')[-1]:v
              for v in json.loads((ASSETS/'audio/index.json').read_bytes())['records']}
    def sound(name):
        item = sounds[name]
        buf = BytesIO()
        with wave.open(buf, 'wb') as f:
            f.setnchannels(item['channels'])
            f.setsampwidth(2)
            f.setframerate(item['rate'])
            f.writeframes((ASSETS/'audio'/item['file']).read_bytes())
        return 'data:audio/wav;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

    def image(package):
        file = next(f for f in art.assets[package]['files'] if f.endswith('.png'))
        return uri((ASSETS/file).read_bytes())

    ui = {name:image(PREFIX+ALIASES[name]) for name in (
        'dialogue.main','dialogue.fam','money','nav.normal','nav.focus','line.alcohol','help')}
    choices, poses = suggestion_poses()
    widgets = CUPS.parent/'dual-touch/widgets'
    layers = json.loads((widgets/'layouts.json').read_bytes())['layers']
    ui['table'] = uri((widgets/layers['lcd_table']['file']).read_bytes())

    # Preserve repeated source keys. The three single types have different frame widths.
    textures, clips = {}, {}
    for entry in read('DA_FamTrickCutIn')['Flipbooks']:
        name = entry['Key'].split('::')[-1]
        flip = read(entry['Value']['AssetPathName'].split('.')[-1])
        frames = []
        for key in flip['KeyFrames']:
            sprite = key['Sprite']['ObjectPath'].split('.')[0]
            meta = json.loads((ASSETS/art.assets[sprite]['files'][0]).read_bytes())['decoded'][0]
            package = meta['texture']['package']
            id_ = art.assets[package]['id']
            if id_ not in textures:
                textures[id_] = image(package)
            frames.extend([id_] * key['FrameRun'])
        # The last full-size image is held longer than all other keys.
        # Its first replacement is the start of the closing motion.
        runs = [len(list(group)) for _,group in groupby(frames)]
        closing = sum(runs[:runs.index(max(runs))+1])
        assert closing==27 and len(frames)==42
        clips[name] = dict(fps=flip['FramesPerSecond'], frames=frames, closing=closing)
    assert len(clips)==9 and all(len(v['frames'])==42 for v in clips.values())

    def number(ref):
        return int(ref['AssetPathName'][-4:])
    def cue(kind):
        k = 'BATTLE_F-TRICK_' + kind + '_000'
        return dict(line=text['DA_LocalizeTextData_Battle:'+k], voice=sound(k))
    rules, levels = {}, []
    for level in range(1,6):
        data = read(f'DA_GameLevel_{level:02}')
        offers = []
        for row in data['FamSkillItems']:
            i = number(row['SkillItem'])
            item = read(f'DA_FamSkillItem_{i:04}')
            if item.get('bIsEnabled') is False or row['Weight']<=0:
                continue
            if i not in rules:
                k = f'DA_LocalizeTextData_FamRule:SYS_01RUL_{i:02}_'
                rules[i] = dict(name=text[k+'00'], desc=text[k+'01'],
                                kind=item['CutInCategory'].split('::')[-1], **cue(CUES[i]))
            offers.append(dict(ids=[i],cost=row['ChangeCost'],weight=row['Weight']))
        for pair in data.get('FamSkillCombos', []):
            if pair['bRandomPair'] or pair['Weight']<=0:
                continue
            ids = [number(pair[x]) for x in ('SkillItem','PartnerSkillItem')]
            assert all(i in rules for i in ids)
            offers.append(dict(ids=ids,cost=pair['ChangeCost'],weight=pair['Weight']))
        levels.append(offers)
    assert len(rules)==15
    sfx = {k:sound('FemmeTrick_'+k) for k in ('Rule','Bottle','Card','Combo1','Combo2')}
    data = dict(ui=ui,choices=choices,poses=poses,textures=textures,clips=clips,rules=rules,levels=levels,
                combo=cue('COMBO'),sfx=sfx,help=text['DA_LocalizeTextData_Help:HELP_040_TEXT'])
    template = Path(__file__).with_name('fam_preview.html').read_text(encoding='utf8')
    OUT.mkdir(exist_ok=True)
    (OUT/'index.html').write_text(template.replace('__FAM_DATA__',json.dumps(data,ensure_ascii=False)),encoding='utf8')


if __name__ == '__main__':
    build()
