"""Cook the ordered tips, localized text and original world-space interaction boxes."""
import json
import math
from pathlib import Path
import sys


def cook(root):
    def read(path):
        return json.loads((root / path).read_bytes())

    index = {Path(k).stem: v['file'] for k, v in read('properties/index.json').items()}

    def package(key):
        return read('properties/' + index[key])

    text = read('events/text-zh-hans.json')
    items = package('DA_Tips')[0]['Properties']['Entries']
    assert len(items) == 17
    lines = ['static const struct { const char *title,*text; bool painting; } notes[]={']
    for item in items:
        table = item['TextTable'] if item['TextTable'] != 'None' else 'DA_LocalizeTextData_Item'
        key = table + ':' + item['TextKey']
        title, body = [json.dumps(text[key+'_'+field], ensure_ascii=False) for field in ('TITLE','TEXT')]
        lines.append('    {%s,%s,%d},' % (title,body,item['ID'].startswith('PaintingMemo')))
    lines += ['};', 'static const SearchPoint discoveries[]={']
    world = package('LV_Sandbox_MainGame_InteractObject')
    actors = {x['Properties']['InteractPointID'].split('::')[-1]: x['Properties']
              for x in world if 'InteractPointID' in x.get('Properties', {})}
    default = next(x['Properties']['BoxExtent'] for x in package('BP_InteractObject_Rabbit')
                   if x['Name'] == 'InteractBox')

    def prop(ref):
        return world[int(ref['ObjectPath'].split('.')[-1])]['Properties']

    def vector(p):
        return [p.get(c, 0)*.01 for c in 'XZY']

    def row(points):
        return '{'+','.join('%.7f' % f for f in points)+'}'

    for name in ['RabbitBarTable','RabbitBox','RabbitFamRoomSide','RabbitUnderFamTable',
                 'RabbitTreasureBox','RabbitToilet','RabbitFamRoomChair','RabbitArmorStool',
                 'FamRoomPainting','ToiletPainting','BarPainting','FamRoomDoorInside']:
        obj = actors[name]
        rabbit = name.startswith('Rabbit')
        box = prop(obj['InteractBox' if rabbit else 'Box'])
        origin = box if rabbit else prop(obj['DefaultSceneRoot'])
        x,y,z = vector(origin['RelativeLocation'])
        yaw = math.radians(origin.get('RelativeRotation', {}).get('Yaw', 0))
        s,c = math.sin(yaw), math.cos(yaw)
        if not rabbit:
            a,b,d = vector(box.get('RelativeLocation', {}))
            x,y,z = x+c*a-s*d, y+b, z+s*a+c*d
        extent = vector(box.get('BoxExtent', default))
        axes = '{'+row([c,0,s])+',{0,1,0},'+row([-s,0,c])+'}'
        lines.append('    {.name="%s",.center=%s,.extent=%s,.axes=%s},' %
                     (name,row([x,y,z]),row(extent),axes))
    lines.append('};')
    lines.append('static const char discovery_title[]='+json.dumps(
        text['DA_LocalizeTextData_UI:SYS_BAR_DISCOVERYUSAGI'], ensure_ascii=False)+';')
    # These placed UE sprites are templates, not independently visible props.
    components=read("sprites/sprite-catalog.json")["coverage"]["components"]
    dormant=[v["id"] for v in components.values() if "/Search/Rabbit/" in (v["source"] or "")]
    assert len(dormant)==24
    lines.append('static const char *const dormant_rabbits[]={'+','.join(map(json.dumps,dormant))+'};')
    return '\n'.join(lines)+'\n'


if __name__ == '__main__':
    Path(sys.argv[2]).write_text(cook(Path(sys.argv[1])), encoding='utf8')
