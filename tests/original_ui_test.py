"""Check source artwork packing and source UMG layout arithmetic with synthetic data."""
from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/asset-converters"))
from original_ui import key_hash, prepare_image
from original_widgets import canvas_rect, align_rect, color


class OriginalUI(unittest.TestCase):
    def test_stable_resource_identity(self):
        self.assertEqual(key_hash("button.normal"),key_hash("button.normal"))
        self.assertNotEqual(key_hash("button.normal"),key_hash("button.focus"))
        self.assertEqual(key_hash("hello"),0x4f9f2cab)

    def test_alpha_crop_and_aspect_preservation(self):
        image=Image.new("RGBA",(200,100))
        image.paste((240,80,170,128),(30,20,130,70))
        resized,bounds=prepare_image(image,(80,80))
        self.assertEqual(bounds,[30,20,130,70])
        self.assertEqual(resized.size,(80,40))
        self.assertEqual(resized.getpixel((30,20))[3],128)

    def test_canvas_anchor_fixed_size_and_alignment(self):
        layout={"Offsets":{"Left":10,"Top":-20,"Right":200,"Bottom":100},
                "Anchors":{"Minimum":{"X":0.5,"Y":1},"Maximum":{"X":0.5,"Y":1}},
                "Alignment":{"X":0.5,"Y":1}}
        self.assertEqual(canvas_rect((0,0,1920,1080),layout,(0,0)),(870,960,200,100))

    def test_canvas_stretch_and_auto_size(self):
        layout={"Offsets":{"Left":10,"Top":20,"Right":30,"Bottom":40},
                "Anchors":{"Maximum":{"X":1,"Y":1}}}
        self.assertEqual(canvas_rect((0,0,1000,500),layout,(0,0)),(10,20,960,440))
        self.assertEqual(canvas_rect((0,0,1000,500),{},(60,30),True),(0,0,60,30))

    def test_slot_padding_and_alignment(self):
        self.assertEqual(align_rect((0,0,200,100),(60,30),2,3,{"Left":10,"Right":10,"Bottom":5}),
                         (70,65,60,30))

    def test_slate_argb_colour_and_alpha(self):
        self.assertEqual(color({"SpecifiedColor":{"Hex":"CCB3B3B3","A":0.8}}),(179,179,179,204))
        self.assertEqual(color({"Hex":"FF005A"}),(255,0,90,255))


if __name__ == "__main__":unittest.main()
