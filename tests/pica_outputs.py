"""Check the straight-line Picasso vertex programs actually shipped on 3DS.

Real PICA can lock up on duplicate output writes that Azahar accepts.
Decode the DVLP instructions and DVLE output table, including both compiled
versions of original_scene. See 3dbrew GPU/Pitfalls and GPU/Shader_Instruction_Set.
"""
import argparse
from pathlib import Path
from struct import unpack_from


def check(path):
    return check_program(path.read_bytes(), path.name)


def check_program(data, name):
    magic, count, entry, dvlp = unpack_from("<4sII4s", data)
    if (magic, count, dvlp, data[entry:entry+4]) != (b"DVLB", 1, b"DVLP", b"DVLE"):
        raise ValueError(f"{name}: expected a single vertex program")
    code, size, desc, desc_count = unpack_from("<4I", data, 12+8)
    start, stop = unpack_from("<II", data, entry+8)
    table, total = unpack_from("<II", data, entry+40)
    # A semantic may only consume XY. Still write all four lanes of its
    # output register, as in the SDK's loop_subdivision vertex shader.
    used = {}
    for i in range(total):
        reg, = unpack_from("<H", data, entry+table+8*i+2)
        for part in range(4):
            used[reg, part] = []
    if not used or not (0 <= start < stop <= size):
        raise ValueError(f"{name}: invalid shader ranges")
    for pc in range(start, stop):
        word, = unpack_from("<I", data, 12+code+4*pc)
        opcode = word >> 26
        if opcode == 0x22:  # END
            break
        if opcode == 0x21:  # NOP
            continue
        if opcode not in (0, 1, 2, 8, 12, 13, 15, 19):
            raise ValueError(f"{name}: unsupported instruction {opcode:#x} at {pc}")
        dest = (word >> 21) & 31
        if dest >= 16:
            continue
        swizzle = word & 127
        if swizzle >= desc_count:
            raise ValueError(f"{name}: invalid operand descriptor at {pc}")
        mask, = unpack_from("<I", data, 12+desc+swizzle*8)
        for j in range(4):
            if (dest, j) in used and mask & (8 >> j):
                used[dest, j].append(pc)
    else:
        raise ValueError(f"{name}: missing END")
    return [f"{name} o{reg}.{'xyzw'[j]} written {len(writes)} times at {writes}"
            for (reg, j), writes in used.items() if len(writes) != 1]


def check_c2d(app_path):
    """Verify the linked Citro2D shader ABI used by the single-texture route."""
    raw = Path(app_path).read_bytes()
    if raw[:4] != b"3DSX":
        raise ValueError(f"{app_path}: not a 3DSX")
    # Search just the loadable read-only segment, excluding the icon and RomFS.
    header, reloc = unpack_from("<HH", raw, 4)
    code_size, ro_size = unpack_from("<II", raw, 16)
    ro = header + 3*reloc + code_size
    segment = raw[ro:ro+ro_size]
    symbol = segment.find(b"iProcTexCoord\0")
    pos = segment.rfind(b"DVLB", 0, symbol)
    if symbol < 0 or pos < 0:
        raise ValueError(f"{app_path}: no linked Citro2D vertex shader")
    data = segment[pos:]
    errors = check_program(data, "Citro2D")
    if errors:
        raise ValueError("\n".join(errors))
    entry, = unpack_from("<I", data, 8)
    constants, nc = unpack_from("<II", data, entry+24)
    outputs, no, uniforms, nu, symbols, ns = unpack_from("<6I", data, entry+40)
    names = data[entry+symbols:entry+symbols+ns]
    bindings = {}
    for i in range(nu):
        offset, first, last = unpack_from("<IHH", data, entry+uniforms+8*i)
        key = names[offset:].split(b"\0",1)[0].decode("ascii")
        bindings[key] = (first,last)
    # DVLE numbers v0..v15 first, then float uniforms starting at c0.
    expected = {"iPosition": (0,0), "iTexCoord": (1,1), "iProcTexCoord": (2,2),
                "iColor": (3,3), "mdlvMtx": (16,19), "projMtx": (20,23)}
    if bindings != expected:
        raise ValueError(f"Citro2D input or matrix register layout changed: {bindings}")
    out = [unpack_from("<HHB", data, entry+outputs+8*i) for i in range(no)]
    if out != [(0,0,15), (3,1,15), (5,2,15), (2,3,15)]:
        raise ValueError(f"Citro2D position, UV0, UV1 or color output changed: {out}")
    # c95.y supplies position W and c95.w scales byte colors by 1/255.
    const = [unpack_from("<HH4I", data, entry+constants+20*i) for i in range(nc)]
    if not any(t==2 and reg==95 and y==0x3f0000 and w==0x370101
               for t,reg,_,y,_,w in const):
        raise ValueError("Citro2D position or color conversion constants changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=Path("build/full/arm"))
    parser.add_argument("--c2d", type=Path, metavar="APP.3dsx")
    args = parser.parse_args()
    if args.c2d:
        check_c2d(args.c2d)
        print(f"PASS: {args.c2d.name} Citro2D vertex inputs, matrices and complete outputs.")
        return
    folder = args.folder
    programs = ("scene", "original_scene", "original_surface", "original_outline",
                "original_post", "original_sprites", "original_drinks")
    errors = [e for name in programs for e in check(folder / (name+".shbin"))]
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"PASS: {len(programs)} compiled vertex shaders write each output lane exactly once.")


if __name__ == "__main__":
    main()
