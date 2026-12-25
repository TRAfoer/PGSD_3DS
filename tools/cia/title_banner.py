"""Apply the HOME preview constraint to the logo bone before CGFX serialization."""
from pathlib import Path
from PIL import Image
from cgfx import swizzler
from main import BillboardMode, BoneFlag, convert_gltf, gltflib, write

def build():
    model=convert_gltf(gltflib.GLTF.load('banner.gltf',load_file_resources=True))
    # The general glTF importer caps each dimension at 256. Replace its
    # bitmap in place, keeping the material and the original quad UVs.
    tex=model.data.textures['Logo']
    with Image.open('logo.png') as source:
        pixels=source.convert('RGBA').resize((512,256),Image.Resampling.LANCZOS)
    full=swizzler.to_txob(pixels.transpose(Image.Transpose.FLIP_TOP_BOTTOM))
    tex.width,tex.height=full.width,full.height
    tex.pixel_based_image=full.pixel_based_image
    assert len(tex.pixel_based_image.data)==512*256*2
    logo=model.data.models['COMMON'].skeleton.bones['PGSD']
    logo.billboard_mode=BillboardMode.Screen
    logo.flags &= ~BoneFlag.IsIdentity
    raw=write(model)
    # Check the serialized SOBJ bone too, including the actual billboard field.
    assert int.from_bytes(raw[logo.offset+logo.struct.size-12:logo.offset+logo.struct.size-8],'little')==3
    assert b'CANM' in raw and tex.pixel_based_image.data in raw
    Path('banner.cgfx').write_bytes(raw)

if __name__=='__main__':
    build()
