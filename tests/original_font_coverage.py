"""Check that every native original-presentation UI literal has a font glyph request."""
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]


def main():
    whitelist=ROOT/".local/original-full/ui/font-codepoints.txt"
    if not whitelist.is_file():
        raise SystemExit("Convert the original UI font before this coverage check")
    requested={int(value) for value in whitelist.read_text(encoding="ascii").split()}
    missing={}
    for path in (ROOT/"source").glob("original_*.c"):
        literals=re.findall(r'"(?:\\.|[^"\\])*"',path.read_text(encoding="utf8"))
        absent=sorted({character for text in literals for character in text if ord(character)>127 and ord(character) not in requested})
        if absent:missing[path.name]=absent
    if missing:
        raise SystemExit("Font requests omit runtime UI literals: "+json.dumps(missing,ensure_ascii=True))
    print("PASS: original native UI literals are all in the original-font whitelist")


if __name__=="__main__":main()
