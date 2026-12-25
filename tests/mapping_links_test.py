"""Validate the two-phase type proof without original executable data."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/asset-converters"))
from mapping_links import install_two_phase_links


class FakeLinks:
    blocked = False

    def __init__(self):
        self.stats = Counter()
        self.parameter_outputs = {1000: {9000}}
        self.singleton_copies = {1008: {("call", 4000, 4030)}}
        self.singleton_copy_writers = {(1008, ("call", 4000, 4030)): {2000}}
        self.state = dict(unknown_returns=False, return_arguments=set(), return_argument_calls=set(),
                          returns={1000, 1008}, return_calls={4000}, params={9000},
                          call_sites=[dict(target=4000, address=4030,
                                           registers={"rcx": 2000, "r8": 8000},
                                           addresses={"rcx", "r8"})])

    def constructor_id(self, root, records, depth=2):
        return None

    def read(self, root, size):
        return b"\x48\x83\xec\x28\x80\xf9\x01\x75\x33"

    def scan(self, root):
        return self.state

    def wide(self, pointer):
        return "AnchorData" if pointer == 8000 else "WrongType"


class MappingLinks(unittest.TestCase):
    def setUp(self):
        self.original = install_two_phase_links(SimpleNamespace(CodeLinks=FakeLinks))
        self.addCleanup(setattr, FakeLinks, "constructor_id", self.original)
        self.records = {9000: ("struct", "AnchorData")}

    def test_two_singletons_require_matching_record_and_name(self):
        instance = FakeLinks()
        self.assertEqual(instance.constructor_id(2000, self.records), 9000)
        self.assertEqual(instance.stats["two_phase_constructor_links"], 1)

    def test_other_name_or_callback_cannot_assign_type(self):
        for register, value in (("r8", 8008), ("rcx", 2010)):
            instance = FakeLinks()
            instance.state["call_sites"][0]["registers"][register] = value
            with self.subTest(register=register):
                self.assertIsNone(instance.constructor_id(2000, self.records))

    def test_unrelated_store_or_unproven_return_rejected(self):
        instance = FakeLinks()
        instance.singleton_copy_writers = {(1008, ("call", 4000, 4030)): {2010}}
        self.assertIsNone(instance.constructor_id(2000, self.records))
        instance = FakeLinks()
        instance.state["unknown_returns"] = True
        self.assertIsNone(instance.constructor_id(2000, self.records))

    def test_ambiguous_parameter_records_rejected(self):
        instance = FakeLinks()
        instance.state["params"].add(9008)
        self.assertIsNone(instance.constructor_id(2000, dict(self.records, **{}) | {9008: ("struct", "Other")}))


if __name__ == "__main__":
    unittest.main()
