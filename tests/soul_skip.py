"""Skip a saved soul acquisition without dismissing the receipt or granting twice."""
from battle_touch import APP, PRESSES, capture
from azahar import PROFILE_DIR
import struct

def run(touch):
    inputs = PRESSES[:4]+['1040:LEFT:82','1040:UP:37','1240:A:30','1360:RIGHT:28','1500:A:32']
    taps = []
    if touch:
        taps.append('1640:247:190:30')
    else:
        inputs.append('1640:B:30')
    path,report = capture(APP,False,shots=dict(pray=1600,early=1730,late=2020,back=2290),
                          presses=inputs+['2400:START:35','2510:X:40'],
                          taps=taps+['2100:160:190:32'],
                          story=dict(search=True,lost=True,seed=1224,coins=100))
    assert report['exited'] and not report['memory_faults']
    assert sum('soul bought id=38' in e for e in report['events'])==1
    hashes=[report['frames'][str(t)]['bottom'] for t in (1600,1730,2020,2290)]
    assert hashes[1]==hashes[2] and len(set(hashes))==3,hashes
    data=(path/PROFILE_DIR/'story1.sav').read_bytes()
    assert struct.unpack_from('<IQ',data,64)==(90,1<<38)
    print('PASS: single saved purchase, skip, receipt, return', 'touch' if touch else 'B')

if __name__=='__main__':
    run(True)
    run(False)
