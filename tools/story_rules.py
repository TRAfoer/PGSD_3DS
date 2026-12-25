"""Generate campaign limits, music cues and initial drink groups from the game tables."""
import json
import sys
from pathlib import Path


def generate(root):
    import soul_rules
    folder=root/'properties'
    index=json.loads((folder/'index.json').read_bytes())
    def read(name):
        entry,=[v for k,v in index.items() if k.endswith('/'+name+'.uasset')]
        return json.loads((folder/entry['file']).read_bytes())[0]
    def asset(ref):
        return ref['AssetPathName'].split('.')[0]
    rule=read('DA_MainGameRule')['Properties']
    hard=round(rule['HardModifiers']['FamAlcoholMaxMultiplier']*100)
    assert hard>0
    unlocked=[read(asset(ref).split('/')[-1])['Properties'] for ref in rule['InitialUnlockedDrinks']]
    weak,strong=sorted(unlocked,key=lambda d:d['Alcohol'])
    assert weak['Alcohol']<strong['Alcohol'] and weak['DrinkID']!=strong['DrinkID']
    patterns=[]
    for pattern in rule['DrinkDeckPatterns']:
        weight=pattern['Weight']
        high,low=pattern['StrongDrinkCount'],pattern['WeakDrinkCount']
        assert all(type(v) is int and v>=0 for v in (weight,high,low)) and high+low==3
        patterns.append(f'    {{{weight},{high},{low}}},')
    total=sum(row['Weight'] for row in rule['DrinkDeckPatterns'])
    assert 0<total<=0xffffffff
    progression=read('DT_PlayerLevelStatus')['Rows']
    player=progression['1']['AlcoholMax']
    xp=0
    growth=[]
    for i in range(1,len(progression)+1):
        row=progression[str(i)]
        xp+=row['XPToThisLevel']
        growth.append(f'    {{{xp},{row["AlcoholMax"]},{row["TrickCount"]},{row["HandLimit"]},{row["SoulCapacity"]}}},')
    clips={Path(c['source']).stem:c for c in json.loads((root/'media/index.json').read_bytes())['clips']}
    tricks=[]
    for i in range(1,11):
        name=f'DA_SkillItemV2_{i:04d}'
        entry,=[v for k,v in index.items() if k.endswith('/'+name+'.uasset')]
        objects=json.loads((folder/entry['file']).read_bytes())
        card=objects[0]['Properties']
        active,=[x['Value'] for x in card['SkillDataMap'] if x['Key'].endswith('::ActiveSkill')]
        def short(ref):
            return Path(ref['ObjectPath']).stem
        movie=clips[short(active['SkillVideo']).rstrip('_') if i!=9 else 'T_PLAYER_PUKEYKISS_A']
        script=short(active['SkillScript']) if i!=9 else 'CS_Trick_PukeyKiss'
        reaction=short(active['ReactionScript']) if active['ReactionScript'] else (
                  'CS_Trick_PukeyKiss_Reaction' if i==9 else '')
        params=[]
        for rank in sorted(active['RankDataMap'],key=lambda x:int(x['Key'])):
            effects=[objects[int(ref['ObjectPath'].split('.')[-1])].get('Properties',{})
                     for ref in rank['Value']['SkillEffects']]
            value=next((p['RandomPercent'] for p in effects if 'RandomPercent' in p),0)
            extra=0
            if i==1:value=effects[0].get('RandomAdditionlalChance',0)
            if i==3:value,extra=[p['Value'] for p in effects]
            if i==4:value=effects[0].get('Multiply',2)
            if i in (6,10):extra=sum(len(p.get('Additional Skill Item Data Assets',[])) for p in effects)
            if i==8:value=effects[0].get('RotateSpeedPercent',100)
            if i==9:value=len(effects[-1].get('ReplacementSkillItems',[]))
            params.append((value,extra))
        def array(values):
            return '{'+','.join(map(str,values))+'}'
        fields=[array(card['RankRequiredAlcohol']),*(array(v) for v in zip(*params)),
                card.get('RandomDrawRate',0),round(card.get('HandCountDrawDecay',1)*100),
                int(active['bForceMoveToSelectGlass']),json.dumps(movie['source']),
                round(movie['duration_120hz']*1000/120),json.dumps(script),json.dumps(reaction)]
        tricks.append(f'    [{i}]='+array(fields)+',')
    rewards=[]
    for i in range(10,121,10):
        drink=read(f'DA_Drink_{i:04d}')['Properties']
        weights=[p['Weight'] for p in drink['AdditionalSkills']]
        assert [int(short(p['Skill']).split('_')[-1]) for p in drink['AdditionalSkills']]==[1,2,3]
        special=int(short(drink['AdditionalSpecialSkill']).split('_')[-1]) if 'AdditionalSpecialSkill' in drink else 0
        rewards.append(f'    [{i//10}]=' + array([array(weights),special])+',')
    assert player>0
    rows=[]
    for level,ref in enumerate(rule['GameLevelDatas'][:5],1):
        data=read(asset(ref).split('/')[-1])
        assert data['Package']==asset(ref)
        props=data['Properties']
        limits=[row['FamAlcoholMax'] for row in props['Rounds']]
        cues=props['BattleBGMByAlcohol']
        if level==5:
            count=props['AdvanceCondition']['RequiredLevelWinCount']
            assert count==len(limits)==99
            challenge=[]
            for row in props['Rounds']:
                cost=row['RerollCostBaseOverride'] or props['RerollCostBase']
                values=[row['FamAlcoholMax'],row['FamTableLevel'],row['InternalLevel'],cost]
                assert all(isinstance(n,int) and n>0 for n in values)
                challenge.append('    {'+','.join(map(str,values))+'},')
            limits=limits[:3]
        assert len(limits)==3 and min(limits)>0 and len(cues)==3 and cues[0]['MinAlcohol']==0
        # Level 1 omits the default of 10 on the play/drink game state.
        costs=[row['RerollCostBaseOverride'] or props.get('RerollCostBase',10) for row in props['Rounds'][:3]]
        assert all(isinstance(c,int) and c>0 for c in costs)
        fields=[limits,costs,[row['MinAlcohol'] for row in cues],[asset(row['Sound']) for row in cues]]
        rows.append('    {'+', '.join('{'+','.join(map(json.dumps,v))+'}' for v in fields)+
                    ', '+json.dumps(asset(props['SearchBGM']))+'},')
    assert len(rows)==5
    return ('#ifdef STORY_DRINK_RULES\n'
            f'enum {{ STORY_WEAK_ID={weak["DrinkID"]}, STORY_STRONG_ID={strong["DrinkID"]} }};\n'
            'static const DeckTemplate story_patterns[]={\n'
            +'\n'.join(patterns)+'\n};\n#else\n'
            f'enum {{ STORY_PLAYER_MAX={player}, CHALLENGE_COUNT={count}, HARD_PERCENT={hard} }};\n'
            f'enum {{ SELF_DESTRUCT_ID={int(asset(rule["SelfDestructTrick"]).split("_")[-1])}, '
            f'SELF_DESTRUCT_COUNT={rule["SelfDestructUseCount"]} }};\n'
            'static const TrickRule trick_rules[]={\n'+'\n'.join(tricks)+'\n};\n'
            'static const DrawRule draw_rules[]={\n'+'\n'.join(rewards)+'\n};\n'
            +soul_rules.generate(root)+
            'static const struct { unsigned xp; int limit; unsigned initial,capacity,soul_capacity; } growth[]={\n'
            +'\n'.join(growth)+'\n};\n'
            'static const struct { int limit,table,internal,reroll_cost; } challenge_rounds[CHALLENGE_COUNT]={\n'
            +'\n'.join(challenge)+'\n};\n'
            'static const struct { int limit[3], reroll_cost[3], threshold[3]; const char *battle[3], *search; } levels[]={\n'
            +'\n'.join(rows)+'\n};\n#endif\n')


if __name__=='__main__':
    Path(sys.argv[2]).write_text(generate(Path(sys.argv[1])),encoding='ascii')
