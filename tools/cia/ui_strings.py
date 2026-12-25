"""Supplement the source text tables with labels specific to the two LCDs."""
import re
from pathlib import Path


def extend(mapping, rows, languages, idx):
    lang = languages[idx]
    for line in Path(__file__).with_name('port_labels.txt').read_text('utf8').splitlines():
        cols = line.split('|')
        assert len(cols) == len(languages), cols
        mapping.setdefault(cols[0], cols[idx])
    # Generated GalleryItem labels collapse authored line breaks and rich text.
    for row in rows.values():
        compact = ' '.join(re.sub('<[^>]*>', '', row['zh-hans']).split())
        if compact:
            mapping.setdefault(compact,row[lang])
    for key,row in rows.items():
        if key.startswith(('SYS_05BTN_', 'SYS_02BOT_')):
            mapping[row['zh-hans']] = row[lang]
    aliases = {'上下反转':'镜头反转','梵 诡':'梵诡','金币不足':'金币不足','硬币不足':'金币不足',
               '继续':'继续游戏','调查':'查看','选择一杯':'选吧','下一张':'下页','下一组':'下页',
               '不可用':'无法使用','丢弃':'弃牌','拒绝':'不喝','选择要丢弃的牌':'弃牌',
               '选择酒诡':'酒诡','设置保存失败，请检查存储空间':'存档失败',
               '对战结果':'结算','启动':'新游戏','标题':'标题画面','提出规则':'更改规则',
               '梵诡演出':'梵诡','接受梵诡':'接受','酒馆交谈':'吧台','挑战交谈':'地狱的99场对决'}
    for name, key in aliases.items():
        mapping[name]=mapping[key]
    for name, a, b in [('选酒回应','选酒','反应'),('饮酒反应','喝酒','反应')]:
        mapping[name]=mapping[a]+' / '+mapping[b]
    mapping['轮']=mapping['轮 {0}'].replace('{0}','').strip()
    mapping['待机变化']=mapping['待机']+' II'
    mapping['配音  JP']=mapping['配音']+'  JP'
    title={'ja':'PUKEY GODDESS SHOT TRICK','zh-hant':'酒鬼女神的酒詭'}.get(lang,'Drunken Goddess Reflux')
    mapping['原作   酒鬼女神的酒诡']=mapping['原作']+'   '+title
    mapping['PGSD_3DS（非官方移植）']='PGSD_3DS ('+mapping['非官方移植']+')'
    mapping['角色设计   odyk      配音   Nanahira']=mapping['角色设计']+'   odyk      '+mapping['配音']+'   Nanahira'
    for name,suffix in [('开发','Alliance Arts / WHO YOU'),('发行','Alliance Arts'),('音乐','Aiobahn +81')]:
        mapping[name+'   '+suffix]=mapping[name]+'   '+suffix
    for item in ('B  跳过','B 跳过','A  跳过','A  确定','B  取消','B  手牌','A  停止',
                 'L  查看状态','A  选择','A  取消','X  弃牌','A 使用','A 播放','A 暂停','B 返回','B   返回','Y 静音',
                 'SELECT   周边与制作人员','L  /  R     切换设置'):
        prefix,label=item.rsplit(' ',1)
        mapping[item]=prefix+' '+mapping[label]
    mapping['A 使用 -100']=mapping['A 使用']+' -100'
    mapping['水  -3']=mapping['水']+'  -3'
    mapping['地狱生命之水  +9']=mapping['地狱生命之水']+'  +9'
    mapping['右手  2 / 2']='R  2 / 2'
    mapping['左手  1 / 2']='L  1 / 2'
