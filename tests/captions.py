"""Check all exported dialogue with the runtime layout and actual PGF advances."""
from collections import Counter
from pathlib import Path
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / '.local/original-full'
PROBE = r'''
#include "caption.h"
#include <stdio.h>
#include <assert.h>
static unsigned char advance[65536];

float original_ui_text_width(const char *line,float px)
{
    assert(px==13);
    const unsigned char *p=(const unsigned char *)line;
    unsigned width=0;
    while (*p) {
        unsigned c=*p++;
        if (c>=128) {
            assert(c>=192 && c<240);
            int n=c<224 ? 1 : 2;
            c&=n==1 ? 31 : 15;
            while (n--) {
                assert((*p&192)==128);
                c=c*64+(*p++&63);
            }
        }
        assert(advance[c]);
        width+=advance[c];
    }
    return width;
}

int main(int argc,char **argv)
{
    assert(argc==2);
    FILE *file=fopen(argv[1],"rb");
    assert(file && fread(advance,1,sizeof advance,file)==sizeof advance);
    char input[4096];
    unsigned short n;
    while (fread(&n,2,1,file)) {
        assert(n<sizeof input && fread(input,1,n,file)==n);
        input[n]=0;
        Caption caption={0};
        caption_layout(&caption,input);
        const char *src=input;
        for (unsigned i=0;i<caption.count;i++) {
            const char *part=caption.text+caption.row[i].start;
            assert(!strncmp(part,src,strlen(part)));
            assert(caption.row[i].width<=CAPTION_WIDTH);
            assert(caption.row[i].width==original_ui_text_width(part,CAPTION_PX));
            src+=strlen(part);
            if (*src=='\n') ++src;
        }
        assert(!*src && caption.count>0 && caption.count<=3);
        printf("%u\n",caption.count);
    }
    fclose(file);
    return 0;
}
'''


def dialogue():
    for path in (ASSETS/'events/scripts').glob('*.evb'):
        data = path.read_bytes()
        magic, version, nodes, edges, _, _, size = struct.unpack_from('<8s6I', data)
        assert (magic, version, size) == (b'PGSDEV01', 1, 68)
        strings = data[32+nodes*size+4*edges:]
        for i in range(nodes):
            node = struct.unpack_from('<17I', data, 32+i*size)
            if node[0] == 3:
                line = strings[node[12]:].split(b'\0', 1)[0]
                if line:
                    yield line


if __name__ == '__main__':
    font = (ASSETS/'runtime/original/ui/font.pgf').read_bytes()
    count, = struct.unpack_from('<I', font, 16)
    widths = bytearray(65536)
    for i in range(count):
        cp, *_, advance, size = struct.unpack_from('<3H2B2b2B', font, 24+12*i)
        if size == 13:
            widths[cp] = advance
    lines = list(dialogue())
    assert lines
    with tempfile.TemporaryDirectory(dir=ROOT/'build/tmp') as tmp:
        folder = Path(tmp)
        (folder/'probe.c').write_text(PROBE)
        (folder/'cases').write_bytes(widths+b''.join(struct.pack('<H', len(t))+t for t in lines))
        subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-O2',
                        '-I'+str(ROOT/'source'), 'probe.c', '-lm', '-o', 'probe.exe'], cwd=folder, check=True)
        rows = subprocess.check_output([folder/'probe.exe', 'cases'], cwd=folder, text=True).splitlines()
        assert len(rows) == len(lines)
        print('PASS:', len(lines), 'captions, rows', dict(Counter(rows)))
