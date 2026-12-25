"""Visit real search targets on an isolated Old 3DS profile and inspect the transaction."""
import argparse
import struct
import zlib
from PIL import Image, ImageChops, ImageStat
from azahar import BLACK_LCD, PROFILE_DIR, require
from battle_touch import APP, PRESSES, capture
from full_art_flow import check_scripts


def run(hold_r, lost):
    if lost:
        walk = ['1040:LEFT:82','1040:UP:37']
        buttons = ['1240:A:30','1360:RIGHT:28','1500:A:32','1900:A:32',
                   '2150:A:32','2400:START:35','2510:X:40']
        taps = []
        seed, cost, soul, spot = 1224, 10, 38, 1<<16
    else:
        walk = ['840:LEFT:47','914:PADUP:65','1000:RIGHT:47','1000:UP:9']
        buttons = ['2350:START:33','2930:B:30','3060:B:30','3160:START:28',
                   '3310:START:35','3426:X:40']
        taps = ['1240:160:190:30','1500:250:190:32','1900:160:190:34','2150:160:190:32',
                '2470:233:92:33','2580:160:147:30','2700:160:147:30']
        seed, cost, soul, spot = 1317, 50, 0, 2
    shots = dict(focus=1180, idle=1398, offer=1430, pray=1620, glass=1840, receipt=2060, search=2300)
    if not lost:
        shots.update(album=2530, detail=2800)
    path,report = capture(APP,hold_r,shots=shots,presses=PRESSES[:4]+walk+buttons,taps=taps,
                          story=dict(search=True,lost=lost,seed=seed,coins=100))
    events = report['events']
    require(not report['memory_faults'] and 'PGSD exit' in events, 'Exit or memory fault')
    check_scripts(events,'CS_Search_InteractSoul','CS_Search_AcquireSoul')
    require(len([e for e in events if e.startswith('PGSD soul bought')])==1,'Double grant')
    saved = (path/PROFILE_DIR/'story1.sav').read_bytes()
    assert saved[:8]==b'PGSTORY3' and len(saved)==88
    assert struct.unpack_from('<I',saved,84)[0]==zlib.crc32(saved[:-4])
    assert struct.unpack_from('<I',saved,48)[0]==spot
    assert struct.unpack_from('<IQ',saved,64)==(100-cost,1<<soul)
    lcd = {k:report['frames'][str(v)]['bottom'] for k,v in shots.items()}
    require(lcd.pop('idle')==lcd['offer'],'Animation leaked into the lower dialogue panel')
    require(lcd['search']!=BLACK_LCD and len(set(lcd.values()))==len(lcd),'Missing stage')
    with Image.open(path/f"frame_{shots['search']:05}_bottom.png") as screen:
        x,y,right,bottom=screen.convert('RGB').getbbox()
        require(0<=x<right<=48 and 0<=y<bottom<=35,'Expected only the pause button')
    def spirit(stage):
        with Image.open(path/f'frame_{shots[stage]:05}.png') as frame:
            return frame.crop((164,64,236,163)).convert('RGB')
    def changes(a,b):
        diff=ImageChops.difference(spirit(a),spirit(b)).convert('L')
        return sum(diff.histogram()[24:])
    require(changes('idle','offer')>20,'No animated spirit at the centre of the upper LCD')
    require(changes('offer','receipt')>250,'Upper spirit did not disappear after the exchange')
    with Image.open(path/'frame_01430.png') as frame:
        # Ignore HUD and letterbox. Incorrect upstairs fog used to whiten this whole region.
        require(ImageStat.Stat(frame.crop((0,45,400,220)).convert('L')).stddev[0]>2,
                'Invisible search room')
    print('PASS: mirror, buttons and cursed soul' if lost else
          'PASS: gramophone, touch purchase, checkpoint and Heaven or Hell album entry')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hold-r',action='store_true')
    args=parser.parse_args()
    run(args.hold_r,True)
    run(args.hold_r,False)
