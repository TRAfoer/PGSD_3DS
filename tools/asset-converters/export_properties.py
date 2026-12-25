"""Build the pinned CUE4Parse adapter and export checked original properties."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
CUE_COMMIT = "7d38ec367ee22a43cdb01c76df539a33fa8a819b"
CUE = ROOT / ".local/thirdparty/CUE4Parse"
PROJECT = ROOT / "tools/asset-converters/CueDump/CueDump.csproj"
EXE = PROJECT.parent / "bin/Release/net10.0/CueDump.dll"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / ".local/original-full")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not CUE.exists():
        subprocess.run(["git", "clone", "--filter=blob:none", "--no-checkout", "https://github.com/FabianFG/CUE4Parse.git", str(CUE)], check=True)
        subprocess.run(["git", "-C", str(CUE), "fetch", "--depth", "1", "origin", CUE_COMMIT], check=True)
        subprocess.run(["git", "-C", str(CUE), "checkout", "--detach", CUE_COMMIT], check=True)
    commit = subprocess.check_output(["git", "-C", str(CUE), "rev-parse", "HEAD"], text=True).strip()
    if commit != CUE_COMMIT:
        raise ValueError(f"Expected pinned CUE4Parse {CUE_COMMIT}, found {commit}")
    subprocess.run([sys.executable, "-B", str(PROJECT.parent / "patch_property_bag.py")], check=True)
    with (out / "cuebuild.log").open("w", encoding="utf8") as log:
        subprocess.run(["dotnet", "build", str(PROJECT), "-c", "Release", "-p:CUE4PARSE_SKIP_NATIVE=true",
                        "--nologo", "-v:q", "-clp:ErrorsOnly"], check=True, stdout=log, stderr=subprocess.STDOUT)
    metadata = json.loads((ROOT / ".local/zen/packages.json").read_bytes())
    files = [v["file"] for v in metadata.values() if v["class"] not in ("Texture2D", "Texture2DArray", "SoundWave", "StaticMesh")]
    selection = out / "property-packages.json"
    selection.write_text(json.dumps(files)+"\n", encoding="utf8")
    game = args.game.resolve()
    mapping = out / "PGSD.usmap"
    with (out / "cuedump.log").open("w", encoding="utf8") as log:
        run = subprocess.run(["dotnet", str(EXE), str(game / game.name / "Content/Paks"),
                              str(mapping), str(out / "properties"), str(selection)],
                             stdout=log, stderr=subprocess.STDOUT)
    index = json.loads((out / "properties/index.json").read_bytes())
    failed = {k: v for k, v in index.items() if v["status"] != "exported"}
    bags, bag_errors = [], []

    def inspect(value, location):
        if isinstance(value, dict):
            if "SerializedDataHex" in value:
                bags.append(location)
                if value.get("SerialSize", 0) and value.get("Values") is None:
                    bag_errors.append({"location": location, "error": value.get("ValueDecodeError") or "Unsupported bag values"})
            for key, item in value.items():
                inspect(item, location+"/"+key)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                inspect(item, location+"/"+str(i))

    for path, record in index.items():
        if "file" in record:
            inspect(json.loads((out / "properties" / record["file"]).read_bytes()), path)
    report = {"parser": "CUE4Parse", "parser_commit": CUE_COMMIT,
              "mapping_sha256": hashlib.sha256(mapping.read_bytes()).hexdigest(),
              "property_bag_patch_sha256": hashlib.sha256((PROJECT.parent / "patch_property_bag.py").read_bytes()).hexdigest(),
              "packages": len(index), "failed_packages": len(failed), "fatal_object_errors": True,
              "property_bags": len(bags), "property_bag_errors": bag_errors,
              "index": "properties/index.json"}
    (out / "properties/manifest.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")
    if failed or bag_errors or run.returncode or len(index) != len(files):
        raise RuntimeError(f"Property export incomplete: {len(failed)} failed; see {out / 'cuedump.log'}")
    print(f"Original properties: {len(index)} packages, zero failed exports, pinned parser {CUE_COMMIT[:12]}")


if __name__ == "__main__":
    main()
