"""Check the event inspector against synthetic corruptions and the optional converted pack."""
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from event_graph import NODE, SCRIPT_HEADER, parse, script_index
from original_events import compile_script

EVENTS = ROOT / ".local/original-full/events"


class EventGraph(unittest.TestCase):
    def setUp(self):
        def ref(i):
            return {"ObjectPath": f"/Game/Test.{i}"}

        self.data, _ = compile_script("/Game/Test", [
            {"Type": "CBS_ScriptAsset", "Properties": {"Commands": [ref(3), ref(2), ref(1)]}},
            {"Type": "BCS_ChobiCommand_WarpPlayer", "Properties": {"Point": "OP_EnterBar"}},
            {"Type": "BCS_ChobiCommand_FadeIn", "Properties": {"duration": .25}},
            {"Type": "BCS_ChobiCommand_WaitChoice",
             "Properties": {"Choices": [{"SourceString": "A"}, {"SourceString": "B"}]}}
        ], {}, {}, [])

    def test_export_order_and_payloads(self):
        root, nodes = parse(self.data)
        self.assertEqual(nodes[root]["branches"]["do"], (3, 2, 1))
        self.assertEqual(nodes[1]["properties"], {"Point": "OP_EnterBar"})
        self.assertEqual(nodes[2]["values"][4], 250)
        self.assertEqual(nodes[3]["choices"], [("A",""), ("B","")])

    def test_truncated_or_out_of_bounds(self):
        with self.assertRaises(ValueError):
            parse(self.data[:-1])
        for offset in [NODE.size*4, 3*4, NODE.size + 16*4, 2*NODE.size + 9*4, 3*NODE.size + 9*4]:
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                corrupt = bytearray(self.data)
                struct.pack_into("<I", corrupt, SCRIPT_HEADER.size + offset, 0xffffffff)
                parse(corrupt)

    @unittest.skipUnless((EVENTS / "coverage.json").is_file(), "Requires the local event conversion")
    def test_entire_pack_matches_converter_report(self):
        index = script_index(EVENTS)
        report = json.loads((EVENTS / "coverage.json").read_bytes())
        self.assertEqual(len(index), report["scripts"])
        for row in report["script_reports"]:
            with self.subTest(name=row["package"]):
                root, nodes = parse(index[row["package"]].read_bytes())
                self.assertEqual(root, row["root_export"])
                self.assertEqual(len(nodes), row["nodes"])
                self.assertEqual(sum(len(g) for n in nodes for g in n["branches"].values()), row["edges"])
                unknown = [dict(export=i, type=n["type"], properties=n["properties"])
                           for i, n in enumerate(nodes) if n["op"] == "unknown"]
                self.assertEqual(unknown, row["unsupported"])


if __name__ == "__main__":
    unittest.main()
