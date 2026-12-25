"""Generate local game schemas from shipping-file data without executing it."""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def generate(game, out, data_only=False):
    source = ROOT / ".local/thirdparty/marauder"
    if not (source / "src/usmap_generator/pipeline.py").is_file():
        raise FileNotFoundError("Marauder source is required at .local/thirdparty/marauder")
    sys.path.insert(0, str(ROOT / "tools/inspection"))
    sys.path.insert(0, str(source / "src"))
    from local_kraken import decompress
    from usmap_generator import pipeline
    from usmap_generator.install import locate
    from usmap_generator.engine import archives, usmap, code_links, scan
    from mapping_links import install_two_phase_links, install_packed_struct_records
    original_constructor = install_two_phase_links(code_links)
    original_struct_scanner = install_packed_struct_records(scan)

    class LocalKraken:
        @staticmethod
        def OodleLZ_Decompress(raw, length, destination, size, *unused):
            decoded = decompress(bytes(raw[:length]), size)
            ctypes.memmove(destination, decoded, size)
            return size

    # Reuse the project's already validated, local block decoder. No extra DLL.
    archives._Oodle.lib = LocalKraken()
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    install = locate(Path(game).resolve())
    original_generate = pipeline.G.generate

    def initial(*args, **kwargs):
        enums, structs, report = original_generate(*args, **kwargs)
        usmap.write(out / "PGSD.bootstrap.usmap", enums, structs)
        (out / "PGSD.bootstrap.schema.json").write_text(json.dumps(
            {"enums": enums, "structs": structs}, ensure_ascii=False)+"\n", encoding="utf8")
        print(f"Bootstrap schema ready: {len(structs)} classes/structs, {len(enums)} enums", flush=True)
        return enums, structs, report

    pipeline.G.generate = initial
    try:
        result = pipeline.generate(install, engine_version="5.8", code_links=not data_only,
                                   progress=lambda message: print(message, flush=True))
    finally:
        pipeline.G.generate = original_generate
        code_links.CodeLinks.constructor_id = original_constructor
        scan.Scanner.structs_raw = original_struct_scanner
    def unresolved_type(value):
        if value.get("struct") == "None" or value.get("enum") == "None":
            return True
        return any(unresolved_type(child) for child in value.values() if isinstance(child, dict))
    unresolved = [(name, prop["name"]) for name, schema in result.structs.items()
                  for prop in schema["props"] if unresolved_type(prop["type"])]
    if unresolved:
        raise ValueError(f"Incomplete native schemas: {len(unresolved)} unresolved types; first {unresolved[:8]}")
    usmap.write(out / "PGSD.usmap", result.enums, result.structs)
    (out / "PGSD.schema.json").write_text(json.dumps(
        {"enums": result.enums, "structs": result.structs}, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=source,
                              capture_output=True, text=True, check=True).stdout.strip()
    with install.exe.open("rb") as handle:
        executable_hash = hashlib.file_digest(handle, "sha256").hexdigest()
    report = dict(result.report, unreadable=result.unreadable,
                  classes_structs=len(result.structs), enums=len(result.enums),
                  source_executable_sha256=executable_hash, marauder_revision=revision,
                  data_only=data_only, local_kraken=True,
                  unresolved_property_types=0,
                  schema_fixes=["Validated UE5.8 two-phase constructor/singleton dataflow links",
                                "Validated packed struct records without size/alignment divisibility assumption"],
                  usmap_sha256=hashlib.sha256((out / "PGSD.usmap").read_bytes()).hexdigest())
    (out / "mappings-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(f"PGSD.usmap ready: {len(result.structs)} classes/structs, {len(result.enums)} enums; unreadable {len(result.unreadable)}", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-full")
    parser.add_argument("--data-only", action="store_true")
    args = parser.parse_args()
    generate(args.game, args.out, args.data_only)
