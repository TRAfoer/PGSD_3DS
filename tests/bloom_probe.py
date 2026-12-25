"""Check the upper-screen bloom pass against an otherwise identical frame."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image
from azahar import PROFILE_DIR,require

ROOT=Path(__file__).resolve().parents[1]
CHECKS=ROOT/"build/full/checks"
ASSETS=ROOT/".local/original-full"


def frame(assets):
    cmd=[sys.executable,"-B",str(ROOT/"tests/azahar.py"),"--app",str(CHECKS/"PGSD_Test.3dsx"),
         "--assets",str(assets),"--shots","0","--expect-black-bottom","--no-dsp"]
    out=subprocess.run(cmd,cwd=ROOT,env=dict(os.environ,PGSD_FULL="1"),stdout=subprocess.PIPE,text=True,timeout=150)
    print(out.stdout,end="")
    folder=next(Path(line.removeprefix("Run folder ")) for line in out.stdout.splitlines() if line.startswith("Run folder "))
    link=folder/PROFILE_DIR/"assets"
    if folder.parent==CHECKS and link.resolve()==assets.resolve(): link.rmdir()
    out.check_returncode()
    report=json.loads((folder/"report.json").read_bytes())
    require(any("baked=1 bloom=1" in e for e in report["events"]),"GPU postprocess did not initialize")
    with Image.open(folder/"frame_00000_top.png") as im:
        return np.asarray(im.convert("RGB"),np.int16)


def main():
    with tempfile.TemporaryDirectory(dir=CHECKS,prefix="bloom_") as temporary:
        assets=Path(temporary)
        # Only the copied scene header is writable. Share the original runtime files read-only.
        for part in ("scene/mesh","scene/texture","sprites","media","environment","drinks","player","ui","events"):
            dest=assets/part
            dest.parent.mkdir(exist_ok=True,parents=True)
            for src in (ASSETS/part).rglob("*"):
                if src.is_file() and src.suffix in (".p3m",".pgt",".bin",".m3d",".pgi",".evb",".pgp"):
                    path=dest/src.relative_to(ASSETS/part)
                    path.parent.mkdir(exist_ok=True,parents=True)
                    os.link(src,path)
        buf=bytearray((ASSETS/"scene/scene.bin").read_bytes())
        off=buf.index(b"PGLIT001")+24
        (assets/"scene/scene.bin").write_bytes(buf)
        bright=frame(assets)
        struct.pack_into("<2f",buf,off,0,0)
        (assets/"scene/scene.bin").write_bytes(buf)
        plain=frame(assets)
        delta=bright-plain
        require(not np.any(bright[:7]) and not np.any(bright[232:]),"Bloom escaped the upper viewport")
        require(not delta[:26,:33].any(),"Menu button changed")
        print("Delta",delta.min(),delta.max(),"lit pixels",np.sum(delta.max(axis=-1)>1))
        require(delta.min()>=0 and np.count_nonzero(delta.max(axis=-1)>1)>100,"Bloom absent or misaligned frames")
        require(delta.max()<=52,"Bloom exceeded the 0.2 gain")
        print("PASS: additive glow, untouched menu and black bars")


if __name__=="__main__":
    main()
