"""Verify the full original-asset runtime, including the release opening/title."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from PIL import Image
from story_fixture import write_story

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/'build/full'
ASSETS=ROOT/'.local/original-full'


def run(name,app,shots,inputs,*,story=None):
    command=[sys.executable,'-B',str(ROOT/'tests/azahar.py'),'--app',str(app),
             '--assets',str(ASSETS),'--shots',shots,'--expect-audio','--expect-change','--expect-exit']
    if app.parent.name!='dual-touch':
        command.append('--expect-black-bottom')
    for spec in inputs:
        command.extend(['--press',spec])
    with TemporaryDirectory(dir=BUILD/'checks') as tmp:
        if isinstance(story,Path):
            command.extend(['--import-story',str(story)])
        elif story is not None:
            write_story(tmp,search=story=='search')
            command.extend(['--import-story',tmp])
        result=subprocess.run(command,cwd=ROOT,stdout=subprocess.PIPE,text=True,timeout=210)
    print(result.stdout,end='',flush=True)
    result.check_returncode()
    folder=Path(next(line.removeprefix('Run folder ') for line in result.stdout.splitlines()
                     if line.startswith('Run folder ')))
    report=json.loads((folder/'report.json').read_bytes())
    events=report['events']
    assert report['exited'] and not report['memory_faults']
    assert any('original scene=1' in e for e in events),events
    assert any('original ui=1' in e for e in events),events
    assert any('original media=1 count=85' in e for e in events),events
    assert not any('event blocked=' in e for e in events),events
    assert not any('story missing' in e or 'story interrupted' in e or
                   'checkpoint ' in e and 'saved=0' in e for e in events),events
    assert 'PGSD exit' in events,events
    (BUILD/'checks'/f'{name}-latest.json').write_text(json.dumps(dict(folder=str(folder),report=report),indent=2)+'\n')
    return events


def check_entry_io(folder,slot):
    log=(folder/'azahar.log').read_text(encoding='utf8',errors='replace')
    opened=[s.split('/assets/')[1].split(']')[0] for s in log.splitlines()
            if 'fs_user.cpp:OpenFile:' in s and '/assets/' in s]
    movies=[f for f in opened if f.startswith('media/')]
    assert len(movies)==(2 if slot else 3),movies
    assert movies.count('media/74769d66ed0735b5.m3d')==(0 if slot else 1),movies
    assert not any(f.startswith(('scene/mesh/','scene/texture/')) for f in opened), 'Loose scene files at boot'
    trace=folder/'Azahar/sdmc/3ds/PGSD_3DS'/'entry.log'
    text=trace.read_text()
    for marker in ('scene_ms=', 'op_ms=', 'title_ms=', 'entry v3', 'title released', 'media ready',
                   'draw ready', 'submitted', 'world queue complete', 'stable'):
        assert marker in text,(marker,text)
    assert f"mode=full slot={slot}" in text,text
    # New Game starts with a full-screen movie before the opening comic.
    assert (' bloom ' in text)==bool(slot),text
    assert ('ppf=2 ' if slot else 'ppf=1 ') in text,text
    if slot:
        assert 'scene ready' in text and 'sprites ready' in text,text
    assert 'timeout' not in text,text


def check_scripts(events,*names):
    starts=[e for e in events if e.startswith('PGSD event start=')]
    for name in names:
        assert any(name in event for event in starts),(name,starts)
        start=next(i for i,event in enumerate(starts) if name in event)
        starts=starts[start+1:]


def check_title_entries():
    """Use the actual release title. Music alone cannot prove the GPU advanced."""
    for slot,hold_r in [(0,False),(1,False),(0,True),(1,True)]:
        label=('art-entry-hold-r-continue' if slot else 'art-entry-hold-r') if hold_r else f'art-entry-{slot}'
        nav=['110:DOWN:28'] if slot else []
        if hold_r: nav.append('180:R:95')
        # A confirms the title row, then a separate press skips its auto voice.
        # New Game has two manual lines before changing the comic picture.
        route=['790:LEFT:37'] if slot else ['545:A:30','690:A:30']
        events=run(label,BUILD/'PGSD_3DS.3dsx','80,165,385,520,750,900,1030,1180,1300',[
            '30:A:25',*nav,'200:A:32','285:A:28',*route,
            '950:START:32','1090:B:30','1240:START:35','1370:X:40'],
            story='search' if slot else None)
        result=json.loads((BUILD/'checks'/f'{label}-latest.json').read_bytes())
        folder=Path(result['folder'])
        def crop(tick,rect):
            with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
                return image.convert('RGB').crop(rect).tobytes()
        center=(178,53,222,128)
        # The selected button is pink. Verify the highlighted row itself,
        # since the title movie can change even if DOWN was missed.
        red=[sum(crop(165,(169,y-3,230,y+4))[::3]) for y in (136,149)]
        assert red[slot]>red[1-slot]*2, f'Wrong title row selected for {slot}'
        assert crop(750,center)!=crop(165,center), 'Title stuck after confirmation'
        if slot:
            check_scripts(events,'CS_Title_Continue','CS_Search_Continue')
            assert 'PGSD story search level=1 lives=3 lower=0' in events,events
            if not hold_r:
                initial_view=crop(750,center)
            else:
                # Holding R during confirmation must leave the camera unchanged.
                diff=sum(abs(a-b) for a,b in zip(initial_view,crop(750,center)))/len(initial_view)
                assert diff<10, f'Holding R on entry moved the camera ({diff:.1f})'
            assert crop(750,center)!=crop(900,center), 'Camera did not turn after entering'
            # Use static masonry away from pulsing highlights.
            region=(40,40,145,181)
        else:
            check_scripts(events,'CS_Title_NewGame','CS_EVENT_000_00')
            assert 'PGSD door start' in events and 'PGSD challenge entrance' not in events
            assert not any('CS_Search_Continue' in e for e in events)
            region=(65,65,335,180)
            assert crop(385,region)!=crop(900,region), 'Opening comic did not advance'
            assert not list((folder/'Azahar/sdmc/3ds/PGSD_3DS').glob('story*.sav')), 'Premature save'
        assert crop(900,region)==crop(1180,region), 'View did not return after pause'
        assert crop(1030,region)!=crop(900,region), 'Pause was not drawn'
        assert [e for e in events if e.startswith('PGSD pause=')]==[
            'PGSD pause=1','PGSD pause=0','PGSD pause=1'],events
        assert not any(e.startswith(('PGSD phase=', 'PGSD mute=1')) for e in events)
        # Allow the scripted fade and wait on Continue to finish before sampling.
        assert {11,12}.issubset(result['report']['audible_seconds']), 'Audio lost after leaving title'
        check_entry_io(folder,slot)
        print(f'PASS: {label}, {"resumed camera" if slot else "opening comic"}, sound, pause, resume, exit, boot I/O and SD trace')


def check_hold_r_battle():
    """Resume a battle checkpoint directly, then wait for the glass selection node."""
    name='art-entry-hold-r-battle'
    events=run(name,BUILD/'PGSD_3DS.3dsx','165,700,995,1190,1320,1460',[
        '30:A:25','110:DOWN:28','180:R:95','200:A:32','285:A:28',
        '770:A:30','1240:RIGHT:32','1380:START:38','1510:X:40'],story='battle')
    data=json.loads((BUILD/'checks'/f'{name}-latest.json').read_bytes())
    folder=Path(data['folder'])
    trace=(folder/'Azahar/sdmc/3ds/PGSD_3DS/entry.log').read_text()
    assert 'entry v3 mode=full slot=1' in trace and ' bloom ' in trace,trace
    assert 'stable' in trace and 'timeout' not in trace,trace
    check_scripts(events,'CS_Title_Continue','CS_Search_Continue','CS_Battle_Start',
                  'CS_Battle_Bottle_Wait_Select','CS_Battle_Bottle_Confirm','CS_Battle_Glass_Wait_Select')
    assert not any(e.startswith('PGSD story search') for e in events),events
    for action in ('accept','move'):
        assert any(f'action={action} ' in e for e in events),events
    def table(tick):
        with Image.open(folder/f'frame_{tick:05d}_top.png') as image:
            return image.convert('RGB').crop((90,120,310,215)).tobytes()
    assert table(700)!=table(1190) and table(1190)!=table(1320)
    print('PASS: R held on continue from battle checkpoint, bottle and cup selection')


def main():
    # Enter the battle, leave with a long L press, then use L again to look
    # down. The search actor and eye must be restored before the second press.
    events=run('art-search',BUILD/'checks/PGSD_Test.3dsx','20,200,365,450,570',[
        '60:A:35','265:L:55','490:L:35','635:START:40','720:X:40'])
    assert any('action=init ' in e for e in events),events
    folder=Path(json.loads((BUILD/'checks/art-search-latest.json').read_bytes())['folder'])
    def portrait(tick):
        with Image.open(folder/f'frame_{tick:05d}_top.png') as screen:
            return screen.crop((178,53,222,128)).tobytes()
    assert portrait(20)==portrait(365)==portrait(450), "Search portrait or camera changed after leaving the table"
    assert portrait(20)!=portrait(200) and portrait(20)!=portrait(570), "Match or resumed pitch input missing"
    print('PASS: search portrait restored after battle, held exit button ignored until release')
    # Long holds tolerate the source scene's variable GPU frame time. Separate
    # presses are still required: a held confirmation cannot advance two deals.
    events=run('art-match',BUILD/'checks/PGSD_Test.3dsx','20,90,220,360,460,555,660,730,820,970',[
        '35:A:30','110:A:30','295:RIGHT:32','390:RIGHT:32','485:X:32','575:B:32',
        '690:A:30','780:A:30','875:A:30','930:START:40','1010:X:40'])
    for action in ('init','accept','move','lock','settle','next'):
        assert any(f'action={action} ' in e for e in events),events
    assert any('CS_Battle_Bottle_Confirm' in e for e in events),events
    assert any('CS_Battle_Glass_Wait_Select' in e for e in events),events
    assert any('CS_Battle_Glass_Selected' in e for e in events),events
    assert all(f'PGSD status_check={i}' in events for i in (1,0)),events
    assert any('CS_Battle_Cheers' in e for e in events),events
    assert 'PGSD pause=1' in events,events
    # Release-only opening plays the full original OP, then title/settings.
    events=run('art-frontend',BUILD/'PGSD_3DS.3dsx','20,100,200,300,450,590,730',[
        '40:A:25','140:X:25','230:Y:25','320:A:25','410:A:30','505:A:30',
        '655:START:40','790:X:40'])
    check_scripts(events,'CS_Title_NewGame','CS_EVENT_000_00')
    assert 'PGSD mute=1' in events,events
    assert 'PGSD pause=1' in events,events
    print('PASS: full source art, opening/title/settings, dialogue, source audio, match, pause and exit')
    check_title_entries()
    check_hold_r_battle()


if __name__=='__main__':
    main()
