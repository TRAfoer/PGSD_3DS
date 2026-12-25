"""Switch all locales in one session, including the artwork and focus cache."""
import json
import re
import struct
import zlib
from settings_locale import capture, tables, BASE, STAGE, ROOT

def verify_ui():
    # All data-driven labels must also resolve when the renderer gets only
    # the Simplified Chinese string, without its original localization key.
    files=[BASE.parent.parent/'widgets'/name for name in ('battle_cards.h','drink_names.h','soul_text.h')]
    files += [BASE.parent.parent/'arm'/name for name in ('ending_data.h','notebook_data.h')]
    files += [ROOT/'source/fam_data.inc']
    labels={json.loads(s) for path in files for s in re.findall(r'"(?:[^"\\]|\\.)*"',path.read_text('utf8'))
            if re.search('[一-龥]',s)}
    labels.update(['新游戏','继续游戏','设置','鉴赏','退出游戏','地狱的99场对决','笔记','查看手牌','查看状态',
                   '常规设置','语言设置','声音设置','切换设置','界面与字幕','选择一杯','周边与制作人员'])
    for idx in range(1,15):
        raw=(STAGE/f'romfs/locale/{idx}.bin').read_bytes()
        count,=struct.unpack_from('<I',raw,8)
        entries=dict(struct.iter_unpack('<II',raw[20:20+8*count]))
        assert not [s for s in labels if zlib.crc32(s.encode()) not in entries]
    assert len(list((STAGE/'romfs/locale').glob('*.t3x')))==42
    print('PASS:',len(labels),'translated gameplay labels and 42 shared menu layers')


if __name__ == '__main__':
    tables()
    verify_ui()
    inputs=['30:A']
    shots=[105]
    titles=[]
    for slot in [*range(1,15),0]:
        t=160+330*len(titles)
        inputs.extend([f'{t}:X',f'{t+68}:R',f'{t+126}:{74+slot%3*86}:{93+slot//3*20}',f'{t+196}:160:196'])
        shots.extend([t+42,t+166,t+278])
        titles.append(t+278)
    folder,events=capture(','.join(map(str,shots)),' '.join(inputs))
    order=[int(m[1]) for e in events if (m:=re.search(r'settings saved language=(\d+)',e))]
    assert order==[*range(1,15),0],order
    frames=json.loads((folder/'report.json').read_bytes())['frames']
    assert len(set(frames[str(t)]['bottom'] for t in titles))==15
    print('PASS: 15 language changes, sound and language tabs, title refresh')
