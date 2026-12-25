"""Check the optional sequential scene stream and its real C reader."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from scene_stream import pack


def check_contents(folder, output, *, upgrade_wall=False):
    report = json.loads((folder / "runtime-report.json").read_bytes())
    walls = {"texture/"+row["id"]+".pgt" for row in report["textures"]
             if upgrade_wall and (row.get("source") or "").endswith("/T_ConcreteWall01_C")
             and row.get("format")=="RGB565"}
    paths = {"mesh/" + row["id"] + ".p3m" for row in report["batches"]}
    paths.update("texture/" + row["id"] + ".pgt" for row in report["textures"])
    with output.open("rb") as data:
        magic, count = struct.unpack("<8sI", data.read(12))
        assert magic == b"PGSTR001" and count == len(paths)
        entries = [struct.unpack("<32sII", data.read(40)) for _ in range(count)]
        for key, offset, size in entries:
            name = key.rstrip(b"\0").decode("ascii")
            paths.remove(name)
            assert data.tell() == offset
            original=(folder/name).read_bytes()
            member=data.read(size)
            if name in walls:
                width,height=struct.unpack_from("<II",original)
                assert struct.unpack_from("<II",member)==(width ^ 0xc0000000,height)
                assert 2*(len(member)-8)==3*(len(original)-8)
                walls.remove(name)
            else:
                assert member == original, name
        assert not paths and not walls and not data.read(1)
    print(f"PASS: {count} distinct scene files, {output.stat().st_size:,} bytes, upgrade_wall={upgrade_wall}")


HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
static unsigned opens, seeks;
static FILE *test_open(const char *name,const char *mode) {
    assert(!strcmp(name,"romfs:/scene-stream.bin"));
    ++opens;
    return fopen("bundle.bin",mode);
}
static int test_seek(FILE *f,long offset,int whence) {
    ++seeks;
    return fseek(f,offset,whence);
}
#define fopen test_open
#define fseek test_seek
#include "scene_stream.h"
#undef fopen
#undef fseek

static FILE *mesh(void) { return scene_stream_find("mesh/","1111111111111111.p3m"); }
int main(void) {
    assert(!scene_stream_open());
    assert(mesh()==NULL);
    assert(!rename("valid.bin","bundle.bin"));
    assert(scene_stream_open());
    assert(!scene_stream_find("texture/","3333333333333333.pgt"));
    FILE *f=mesh();
    char buf[16];
    assert(f && fread(buf,1,12,f)==12 && !memcmp(buf,"mesh-content",12));
    assert(scene_stream_finish(f));
    f=scene_stream_find("texture/","1111111111111111.pgt");
    assert(f && fread(buf,1,9,f)==9 && !memcmp(buf,"tex-bytes",9));
    assert(scene_stream_finish(f));
    assert(opens==2 && !seeks);
    f=mesh();
    assert(f && fread(buf,1,5,f)==5 && !scene_stream_finish(f));
    scene_stream_close();
    assert(!mesh());
    f=fopen("bundle.bin","rb");
    assert(f && !scene_stream_finish(f));
    f=fopen("bundle.bin","rb");
    assert(f && !fseek(f,0,SEEK_END) && scene_stream_finish(f));
    f=fopen("bundle.bin","wb");
    assert(f && fwrite("PGSTR001\xff\xff\xff\xff",1,12,f)==12 && !fclose(f));
    assert(!scene_stream_open() && !mesh());
    scene_stream_close();
    return 0;
}
'''


class StreamTest(unittest.TestCase):
    def test_native_reader(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "mesh").mkdir()
            (path / "texture").mkdir()
            (path / "mesh/1111111111111111.p3m").write_bytes(b"mesh-content")
            (path / "texture/1111111111111111.pgt").write_bytes(b"tex-bytes")
            row = {"id": "1"*16}
            (path / "runtime-report.json").write_text(json.dumps(
                {"batches": [row, row], "textures": [row, row]}))
            pack(path, path / "valid.bin")
            check_contents(path, path / "valid.bin")
            (path / "test.c").write_text(HARNESS)
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                            "-I"+str(ROOT / "source"), "test.c", "-o", "test.exe"], cwd=path, check=True)
            subprocess.run([str(path / "test.exe")], cwd=path, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", type=Path)
    args, remaining = parser.parse_known_args()
    if args.assets:
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "scene-stream.bin"
            pack(args.assets, dest)
            check_contents(args.assets, dest)
            pack(args.assets, dest, upgrade_wall=True)
            check_contents(args.assets, dest, upgrade_wall=True)
    unittest.main(argv=[sys.argv[0]] + remaining)
