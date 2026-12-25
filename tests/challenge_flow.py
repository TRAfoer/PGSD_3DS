"""Drive the release 3DSX through the real title and challenge save slots."""
import json
import struct
import sys
import tempfile
import zlib
from pathlib import Path
from full_art_flow import run, BUILD, ASSETS, check_scripts
from story_fixture import write_story, write_challenge
from video_orientation import check as check_movie

APP=BUILD/('checks/dual-touch/PGSD_3DS.3dsx' if '--battle-touch' in sys.argv else 'PGSD_3DS.3dsx')
CHECKS=BUILD/'checks'
MENU=['30:A:25','105:DOWN:25','170:DOWN:25','250:A:25']

def saves(name):
    r=json.loads((CHECKS/f'{name}-latest.json').read_bytes())
    return Path(r['folder'])/'Azahar/sdmc/3ds/PGSD_3DS'

def check_record(path):
    data=path.read_bytes()
    assert data[:8]==b'PGSTORY2' and len(data)==72
    assert zlib.crc32(data[:-4])==int.from_bytes(data[-4:],'little')
    return struct.unpack_from('<15I',data,8)

def main():
    with tempfile.TemporaryDirectory(dir=CHECKS) as folder:
        tmp=Path(folder)
        original=write_story(tmp,wins=2).read_bytes()
        events=run('challenge-start',APP,'200,400,435,520,690,840,1040,1150,1350,1580,1750',
                   [*MENU,'830:PADUP:120','1120:A:25','1290:A:25','1440:A:25',
                    '1700:START:35','1820:X:40'],story=tmp)
        order=['PGSD door start','PGSD challenge entrance','PGSD story stool=1','PGSD challenge round=1 internal=1 limit=6']
        assert [event for event in events if event in order]==order,events
        # Voice is queued on first video frame, not on the title.
        door=events.index('PGSD door start')
        welcome=events[door+1:events.index('PGSD challenge entrance')]
        assert sum(e.startswith('PGSD audio stream=877 bus=1 ') for e in welcome)==1
        assert any(e.startswith('PGSD audio stream=124 bus=2 ') for e in welcome)
        folder=Path(json.loads((CHECKS/'challenge-start-latest.json').read_bytes())['folder'])
        check_movie(folder,ASSETS/'media/74769d66ed0735b5.m3d',400,caption=True)
        check_scripts(events,'CS_Title_NewGame','CS_Battle_Start','CS_Battle_Bottle_Wait_Select')
        assert 'PGSD challenge round=1 internal=1 limit=6' in events,events
        saved=saves('challenge-start')
        record=check_record(saved/'challenge0.sav')
        assert record[1:5]==(1,5,1,3) and record[12]==0 and record[8]&1
        assert (saved/'story0.sav').read_bytes()==original
        # Re-open the actual newly written checkpoint. Cancel the overwrite
        # dialog, return to the first choice and continue with R held.
        events=run('challenge-continue',APP,'190,325,445,595,705,940,1410,1660',
                   [*MENU,'370:DOWN:25','500:A:25','655:B:25','760:UP:25',
                    '840:R:100','865:A:25','995:A:25','1600:START:32','1750:X:38'],story=saved)
        check_scripts(events,'CS_Title_Continue','CS_Search_Continue','CS_Battle_Start',
                      'CS_Battle_Bottle_Wait_Select')
        assert 'PGSD door start' not in events and 'PGSD challenge entrance' not in events
        resumed=saves('challenge-continue')
        assert check_record(resumed/'challenge0.sav')==record
        assert 'mode=full slot=2' in (resumed/'entry.log').read_text()
        assert not (resumed/'entry-basic.log').exists()
        assert (resumed/'story0.sav').read_bytes()==original
        assert not (resumed/'challenge1.sav').exists()
        print('PASS: challenge title, real checkpoint, overwrite cancellation and separate story save')
        write_challenge(tmp,wins=1,search=True)
        events=run('challenge-search',APP,'200,350,620,840,1100',
                   [*MENU,'400:A:30','515:A:30','1060:START:35','1190:X:40'],story=tmp)
        check_scripts(events,'CS_Title_Continue','CS_Search_Continue')
        assert 'PGSD story search level=5 lives=3 lower=0' in events,events
        assert not any('PGSD door' in e or 'challenge entrance' in e or 'CS_Battle_Start' in e for e in events)
        print('PASS: challenge search resumes in the tavern without a new entry or battle')
        write_challenge(tmp,wins=98,best=98,xp=1500,table_level=3)
        events=run('challenge-99',APP,'200,340,620,940,1180,1580,1970,2140',
                   [*MENU,'400:A:30','515:A:30','1190:A:30','1840:A:30','2110:START:36','2220:X:40'],story=tmp)
        assert 'PGSD challenge round=99 internal=12 limit=258' in events,events
        check_scripts(events,'CS_Battle_Start','CS_Battle_Bottle_Wait_Select',
                      'CS_Battle_Glass_Wait_Select','CS_Battle_Glass_Selected','CS_Battle_Cheers')
        assert (saves('challenge-99')/'story0.sav').read_bytes()==original
        print('PASS: challenge round 99, saved XP, table and controls')

if __name__=='__main__':
    main()
