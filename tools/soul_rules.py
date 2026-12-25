"""Bind the cooked souls to stable V3 checkpoint bits and upper-screen flipbooks."""
import json
from pathlib import Path

# Append only. The position in this list, not the package index, is the save ID.
SINS=('Pride','Sloth','Lust','Wrath','Greed','Envy','Gluttony')
SERIES=[*SINS,'Dareka','Virtue','Ice','Common','Key']
NAMES=[f'Unique_{sin}{i:02d}' for sin in SINS for i in range(1,5)]
NAMES+=[f'Unique_Dareka0{i}' for i in (1,2,3)]
NAMES+=[f'Unique_{n}01' for n in ('Charity','Hope','Faith','Justice','Prudence','Courage','Order')]
NAMES+=[f'Unique_Ice0{i}' for i in (1,2,3)]
NAMES+=[f'Common_{n}01' for n in ('Blessed','Drunkard','Miser','Rejection')]
NAMES+=[f'Common_{sin}05' for sin in SINS]+['Special_Silver01','Special_Gold01']


def load(folder):
    root=folder/'properties'
    index=json.loads((root/'index.json').read_bytes())
    files={Path(k).stem:root/v['file'] for k,v in index.items() if '/DA_Soul_' in k or '/PF_GHOST_' in k}
    def read(n):
        return json.loads(files[n].read_bytes())[0]['Properties']
    assert len(NAMES)==54 and {n for n in files if n.startswith('DA_Soul_')}=={'DA_Soul_'+n for n in NAMES}
    return [read('DA_Soul_'+n) for n in NAMES],read


def generate(folder):
    data,_=load(folder)
    ids={d['SoulID']:i+1 for i,d in enumerate(data)}
    def number(ref):
        return int(ref['AssetPathName'].split('.')[0].split('_')[-1])
    lines=[]
    for n,d in zip(NAMES,data):
        c=d.get('AppearCondition',{})
        required=c.get('RequiredSoulIDs',[])
        assert len(required)<=1 and c.get('RequiredTipID') in (None,'LustSoul')
        series=d.get('DrawSeriesID','Ice' if 'Ice' in n else 'Key' if 'Special' in n else 'Common')
        a=d.get('AcquireEffect',{})
        p=d.get('PassiveEffect',d.get('NextRoundEffect',{}))
        cards=sum(1<<number(r) for r in a.get('RankUpSkillItems',[]))
        boost=p.get('SpecialDrinkRateBoosts',[])
        if boost: assert len(boost)==1 and boost[0]['RateMultiplier']==2
        if 'DrawSkillItemCandidates' in p:
            assert [(number(r['SkillItem']),r['Weight']) for r in p['DrawSkillItemCandidates']]==[(1,1),(2,1),(3,1)]
        values=[d.get('RequiredCoin',0),d.get('DrawWeight',1),SERIES.index(series),
                c.get('MinGameLevel',1),ids[required[0]] if required else 0,
                c.get('RequiredUnlockedSpecialDrinkCount',0),int('RequiredTipID' in c),
                sum(1<<(number(r)//10-5) for r in a.get('UnlockDrinks',[])),
                cards,a.get('RankUpTo',0),p.get('AlcoholMaxBonus',0),
                p.get('FreeChangeCountBonus',0),p.get('DrawSkillItemCount',0),
                p.get('RequiredAlcoholOffset',0),int(p.get('CoinGainedMultiplier',1)),
                (1<<(number(boost[0]['Drink'])//10-5)) if boost else 0]
        lines.append('    {'+','.join(map(str,values))+'}, /* '+n+' */')
    return 'static const SoulRule souls[]={\n'+'\n'.join(lines)+'\n};\n'


def widgets(folder,out,export):
    data,read=load(folder)
    strings={k:v['zh-hans'] for f in (folder/'texts').glob('*.json')
             for k,v in json.loads(f.read_bytes()).items() if isinstance(v,dict) and 'zh-hans' in v}
    icons={}
    rows=[]
    for d in data:
        name=d['IconFlipbook']['AssetPathName'].split('.')[-1]
        if name not in icons:
            row=icons[name]=len(icons)
            flip=read(name)
            frames=[f['Sprite']['ObjectPath'].split('.')[0] for f in flip['KeyFrames'] for _ in range(f['FrameRun'])]
            assert len(frames)==24 and flip['FramesPerSecond']==24 and frames==[f for f in frames[::3] for _ in range(3)]
            # Keep the whole cooked texture, including its pivot margins. The
            # PaperSprite editor canvas is 1500px but the shipped mip is 1116px.
            # One 4x2 sheet per spirit keeps the active RGBA4 sheet at 256 KiB.
            art=[]
            for i,res in enumerate(frames[::3]):
                assert res.endswith('_Sprite')
                art.append(dict(kind='image',resource=res[:-7],rect=(i%4*128,i//4*128,128,128),
                                tint=(255,255,255,255)))
            export(f'soul_faces_{row}',art,(512,256),(512,256))
        fields=[json.dumps(strings[d[k]['Key']],ensure_ascii=False) for k in
                ('SoulName','DescriptionMain','DescriptionSub','AcceptDescription')]
        rows.append('    {'+str(icons[name])+','+','.join(fields)+'},')
    assert len(icons)==13
    (out/'soul_text.h').write_text('static const SoulText soul_text[]={\n'+'\n'.join(rows)+'\n};\n',encoding='utf8')
