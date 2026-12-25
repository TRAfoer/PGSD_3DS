"""Exercise 3DS media byte layout and validate every converted original frame."""
import argparse
import json
from pathlib import Path
import struct
import sys
import unittest
import zlib

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "tools/asset-converters"))
from original_media import tile_rgba4, HEADER, ENTRY, MAGIC, PORTRAIT, WINDOW, portrait_window


class MediaBytes(unittest.TestCase):
    def test_rgba4_channels_and_bottom_origin(self):
        image=Image.new("RGBA",(8,8),(0,0,0,0))
        image.putpixel((0,0),(255,0,0,255))
        image.putpixel((1,7),(0,255,0,128))
        raw=tile_rgba4(image,8,8)
        words=struct.unpack("<64H",raw)
        # Top left at y=7, Morton index42. Bottom x=1,y=0 at index1.
        self.assertEqual(words[42],0xF00F)
        self.assertEqual(words[1],0x0F08)
        self.assertEqual(sum(value!=0 for value in words),2)

    def test_padding_does_not_stretch(self):
        raw=tile_rgba4(Image.new("RGBA",(2,3),"white"),8,8)
        self.assertEqual(struct.unpack("<64H",raw).count(0xFFFF),6)

    def test_portrait_bounds_are_shared_across_poses(self):
        poses=[Image.new("RGBA",(800,450)) for _ in range(2)]
        poses[0].putpixel((197,34),(255,0,0,255))
        poses[1].putpixel((601,449),(0,0,255,255))
        self.assertEqual(portrait_window(poses,800),(143,512))
        poses[1].putpixel((799,220),(0,255,0,255))
        self.assertEqual(portrait_window(poses,800),(0,800))


def check_all(folder):
    index=json.loads((folder / "index.json").read_text(encoding="utf8"))
    total=0
    for clip in index["clips"]:
        with (folder / clip["file"]).open("rb") as stream:
            magic,w,h,tw,th,count,step,flags,offset=HEADER.unpack(stream.read(HEADER.size))
            assert count==clip["frames"] and step==clip["step_120hz"]
            if clip["group"]=="Fam":
                assert magic==PORTRAIT and flags==(3 if tw==512 else 1) and (w,h)==(800,450) and th==512
                assert clip["levels"]==1+int(bool(flags&2))
                left,stored=WINDOW.unpack(stream.read(WINDOW.size))
                assert [left,0,stored,h]==clip["source_window"] and left+stored<=w
                assert (stored,tw) in ((512,512),(800,1024))
            else:
                assert magic==MAGIC and 0<w<=tw<=512 and 0<h<=th<=256 and flags in (0,1)
            assert offset==stream.tell()+ENTRY.size*count
            frames=[ENTRY.unpack(stream.read(ENTRY.size)) for _ in range(count)]
            for at,size,unpacked,crc in frames:
                assert unpacked==tw*th*2+(tw*th//2 if flags&2 else 0)
                stream.seek(at)
                pixels=zlib.decompress(stream.read(size))
                assert len(pixels)==unpacked and zlib.crc32(pixels)==crc
                total+=1
    assert total==index["frames"]==8811 and index["converted_movies"]==85
    print(f"PASS: all 85 original movies, {total} complete timed frames and CRCs")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--all",type=Path)
    args,remaining=parser.parse_known_args()
    if args.all:
        check_all(args.all)
    else:
        unittest.main(argv=[sys.argv[0]]+remaining)
