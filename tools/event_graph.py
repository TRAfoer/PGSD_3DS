"""Read 3DS event bytecode in command order without executing it.

python -B tools/event_graph.py CS_Title_NewGame CS_EVENT_000_00
python -B tools/event_graph.py --check
python -B tools/event_graph.py --unsupported CS_Battle_Win
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from original_events import NODE, SCRIPT_HEADER, SCRIPT_RECORD, OPS, PRESENT, VARS

INDEX = struct.Struct("<8sII")
OP = {i: name for name, i in OPS.items()}
VAR = {i: name for name, i in VARS.items()}
CMP = ("==", "!=", "<", "<=", ">", ">=")
GROUPS = {"if": ("when", "then", "else"), "case": ("when", "do"),
          "switch": ("cases",), "random": ("weights",)}


def check(test, message):
    if not test:
        raise ValueError(message)


def script_index(folder):
    data = (folder/"index.bin").read_bytes()
    magic, count, size = INDEX.unpack_from(data)
    check(magic == b"PGSDEVI1" and size == SCRIPT_RECORD.size and 0 < count <= 256
          and len(data) == INDEX.size + count*size, "invalid index.bin")
    result = {}
    for name, key in SCRIPT_RECORD.iter_unpack(data[INDEX.size:]):
        package = name.split(b"\0")[0].decode()
        ident = key.split(b"\0")[0].decode()
        check(package and package not in result and re.fullmatch("[0-9a-f]{16}", ident),
              f"invalid script ID or duplicate package {package}")
        result[package] = folder / "scripts" / (ident + ".evb")
    return result


def parse(data):
    magic, version, count, nedge, size, root, stride = SCRIPT_HEADER.unpack_from(data)
    start = SCRIPT_HEADER.size
    edge = start + count * stride
    pool = edge + nedge * 4
    check(magic == b"PGSDEV01" and version == 1 and stride == NODE.size
          and root < count <= 16384 and nedge <= 32768 and 0 < size <= 2097152
          and len(data) == pool + size, "invalid script header or length")
    edges = struct.unpack_from(f"<{nedge}I", data, edge)
    check(all(i < count for i in edges), "edge outside script")
    strings = data[pool:]

    def string(i):
        end = strings.find(b"\0", i)
        check(end >= 0, f"invalid string offset {i}")
        return strings[i:end].decode()

    nodes = []
    for i, row in enumerate(NODE.iter_unpack(data[start:edge])):
        check(row[0] in OP, f"#{i} unknown opcode {row[0]}")
        op, flags = OP[row[0]], row[1]
        branches = {}
        for g in range(3):
            offset, length = row[2+g*2:4+g*2]
            check(offset + length <= nedge, f"#{i} invalid branch bounds")
            if length:
                labels = GROUPS.get(op, ("do",))
                check(g < len(labels), f"#{i} unexpected branch")
                branches[labels[g]] = edges[offset:offset+length]
        a, b, c, d = row[8:12]
        text, key, resource, kind, extra = map(string, row[12:])
        node = dict(op=op, type=kind, flags=flags, branches=branches, args=(a,b,c,d),
                    text=text, key=key, resource=resource)
        if op == "unknown":
            node["properties"] = json.loads(extra)
        elif op == "presentation":
            check(a in PRESENT.values() and b+32 <= size, f"#{i} invalid presentation")
            node["values"] = struct.unpack_from("<8f", strings, b)
            node["script"] = string(c)
        elif op == "condition":
            check(a in VAR and b < len(CMP), f"#{i} invalid condition")
            node["condition"] = f"{'!' if flags&1 else ''}{VAR[a]} {CMP[b]} {c if c < 2**31 else c-2**32}"
        elif op == "choice":
            check(1 <= a <= 8 and b+8*a <= size, f"#{i} invalid choices")
            node["choices"] = [(string(x),string(y)) for x,y in
                               struct.iter_unpack("<2I",strings[b:b+8*a])]
        nodes.append(node)
    check(nodes[root]["op"] == "root", "entry point must be a root")
    return root, nodes


def describe(node):
    op, args = node["op"], node["args"]
    parts = [re.sub(r"^(?:BCS_Chobi|CBS_)(?:Command|Condition)_", "", node["type"])]
    if op == "unknown":
        parts = ["UNSUPPORTED", node["type"], json.dumps(node["properties"], ensure_ascii=False)]
    elif op == "condition":
        parts = [node["condition"]]
    elif op == "presentation":
        parts.append("["+",".join(f"{x:g}" for x in node["values"])+"]")
        if node["script"]:
            parts.append("script="+node["script"].split("/")[-1])
    elif op == "choice":
        parts.append(json.dumps(node["choices"], ensure_ascii=False))
    elif op == "dialogue":
        parts.extend([node["key"], f"{args[1]}ms", json.dumps(node["text"],ensure_ascii=False)])
    elif op in ("wait", "script_time"):
        parts.append(f"{args[0]}ms")
    elif op in ("weight", "jump"):
        parts.append(str(args[0]))
    if node["resource"]:
        parts.append(node["resource"].split("/")[-1])
    if node["flags"]:
        parts.append(f"flags={node['flags']}")
    return " ".join(parts)


def show(root, nodes):
    seen = set()
    pending = [(root, 0, "")]
    while pending:
        index, level, branch = pending.pop()
        node = nodes[index]
        print("  "*level + f"{branch}#{index}", describe(node) if index not in seen else "(see above)")
        if index in seen:
            continue
        seen.add(index)
        for name, children in reversed(node["branches"].items()):
            prefix = name+" " if node["op"] in GROUPS else ""
            pending.extend((i, level+1, prefix) for i in reversed(children))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--events", type=Path, default=ROOT/".local/original-full/events")
    cli.add_argument("scripts", nargs="*", help="Package paths or exact short names")
    cli.add_argument("--check", action="store_true", help="Validate the selected files or the whole index")
    cli.add_argument("--unsupported", action="store_true", help="List opcode-zero nodes including their source JSON")
    args = cli.parse_args()
    index = script_index(args.events)
    names = []
    for name in args.scripts:
        matches = [p for p in index if name.casefold() in (p.casefold(), p.split("/")[-1].casefold())]
        if len(matches) != 1:
            cli.error(f"Unknown or ambiguous script {name}")
        names.extend(matches)
    counts = Counter()
    for name in names or index:
        try:
            root, nodes = parse(index[name].read_bytes())
        except (ValueError, OSError, struct.error) as error:
            cli.error(f"{name}: {error}")
        unknown = [(i,n) for i,n in enumerate(nodes) if n["op"] == "unknown"]
        counts.update(scripts=1, nodes=len(nodes), unsupported=len(unknown), clean=int(not unknown))
        if args.unsupported:
            for i,n in unknown:
                print(f"{name.split('/')[-1]} #{i}", describe(n))
        elif not args.check:
            print(name, f"({len(nodes)} nodes, {len(unknown)} unsupported)")
            if names:
                show(root, nodes)
    print(dict(counts))


if __name__ == "__main__":
    main()
