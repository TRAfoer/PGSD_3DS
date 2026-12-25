"""Title gallery, two input methods and return to a live battle."""
from battle_touch import APP, capture
from PIL import Image, ImageChops

def main():
    times=[100,260,293,380,460,520,625,735,845,955,1100,1220,1350,1460,1570,1690,1910,2070,2600]
    folder,report=capture(APP,False,shots={t:t for t in times},taps=[
        '30:160:125:25','155:160:168:25','315:260:65:25','405:160:118:25',
        '675:221:36:25','787:134:117:25','1290:100:202:25','1380:165:91:25',
        '1620:260:201:25','2010:160:70:25','2130:160:115:25'],
        presses=['485:A:20','553:A:20','890:DOWN:22','993:A:20','1150:R:20',
                 '1510:X:25','1800:A:25','1950:B:25','2980:START:30','3130:X:30'])
    assert report['exited'] and not report['memory_faults']
    log=(folder/'azahar.log').read_text(encoding='utf8',errors='replace')
    events=[s.split('PGSD gallery ')[-1] for s in log.splitlines() if 'PGSD gallery ' in s]
    assert sum('motion=' in s for s in events)==4,events
    assert sum('voice=' in s for s in events)==3,events
    assert sum('close' in s for s in events)==2,events
    assert all('ready=0' not in s for s in events)
    audition=log.split("PGSD gallery motion=",1)[1].split("PGSD gallery close",1)[0]
    assert sum('PGSD audio stream=' in s and 'bus=1 ' in s for s in audition.splitlines())==3
    assert 'PGSD event start=CS_Battle_Start' in log and 'PGSD story interrupted' not in log
    def lcd(t,screen='top'):
        return Image.open(folder/f'frame_{t:05d}_{screen}.png').convert('RGB')
    assert ImageChops.difference(lcd(260),lcd(293)).getbbox()
    assert ImageChops.difference(lcd(735,'bottom'),lcd(1350,'bottom')).getbbox()
    print('PASS: gallery motion, voice, paging, close, reopen and continue battle')

if __name__=='__main__':
    main()
