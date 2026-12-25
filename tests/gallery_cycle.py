"""Exercise each installed portrait with the final title's D-pad controls."""
from battle_touch import APP, capture, ROOT
import sys
sys.path.insert(0,str(ROOT/'tools/asset-converters'))
from gallery import index

def main():
    groups,_=index(ROOT/'.local/original-full')
    keys=['30:A:25','100:UP:22','168:UP:22','230:A:20']
    ticks=[280]
    expected=[]
    for i,(_,items) in enumerate(groups):
        for j,(key,_,_) in enumerate(items):
            if i or j:
                button='DOWN' if j else 'R'
                keys.append(f'{ticks[-1]+15}:{button}:22')
                ticks.append(ticks[-1]+63)
            expected.append(key)
    keys += [f'{ticks[-1]+50}:B:25',f'{ticks[-1]+140}:START:30']
    folder,report=capture(APP,False,shots={t:t for t in ticks},presses=keys,taps=[])
    assert report['exited'] and not report['memory_faults']
    log=(folder/'azahar.log').read_text(encoding='utf8',errors='replace')
    got=[s.split('PGSD gallery motion=')[1].split(' ready=')[0] for s in log.splitlines()
         if 'PGSD gallery motion=' in s and 'ready=1' in s]
    assert got==expected,(len(got),len(expected))
    print('PASS: entered via D-pad and opened all',len(got),'portrait streams in order')

if __name__=='__main__':
    main()
