"""Verify original player material keying and native timeline source evidence."""
from pathlib import Path
import json
import sys
import unittest
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from original_player import keyed_image


class OriginalPlayer(unittest.TestCase):
    def test_original_key_keeps_black_and_white_and_rejects_green(self):
        image=Image.new("RGBA",(3,1));image.putdata([(0,255,0,255),(0,0,0,255),(255,255,255,255)])
        result=keyed_image(image)
        self.assertEqual([result.getpixel((x,0))[3] for x in range(3)],[0,255,255])
        self.assertEqual(result.getpixel((2,0)),(255,255,255,255))

    def test_real_frame_maps_retain_held_frames(self):
        catalog=Path(__file__).resolve().parents[1]/".local/original-full/player/catalog.json"
        if not catalog.exists():self.skipTest("Local original player conversion not present")
        arrays=json.loads(catalog.read_bytes())["arrays"]
        cheer=next(v for k,v in arrays.items() if k.endswith("_Player_Cheer"))
        self.assertEqual(len(cheer["frame_to_slice"]),24)
        self.assertEqual(len(cheer["outputs"]),7)
        self.assertEqual(cheer["frame_to_slice"][:6],[0,0,0,1,1,1])


if __name__=="__main__":unittest.main()
