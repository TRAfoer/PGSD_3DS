"""Validated UE5.8 two-phase reflection constructor links for local Marauder."""


def install_two_phase_links(code_links):
    original = code_links.CodeLinks.constructor_id

    def constructor_id(self, root, records, depth=2):
        result = original(self, root, records, depth)
        if result is not None or self.blocked:
            return result
        # UE5.8 constructors select two singleton slots using the construction
        # phase in CL. The old resolver rejects the second recursive wrapper.
        prefix = self.read(root, 9)
        if not prefix.startswith(b"\x48\x83\xec\x28\x80\xf9\x01"):
            return None
        scan = self.scan(root)
        if (scan["unknown_returns"] or scan["return_arguments"] or scan["return_argument_calls"]
                or len(scan["returns"]) != 2 or len(scan["return_calls"]) != 1):
            return None
        candidates = scan["params"] & records.keys()
        if len(candidates) != 1:
            return None
        record, = candidates
        identity = records[record]
        if not isinstance(identity, tuple) or identity[0] not in ("struct", "enum"):
            return None
        slots = sorted(scan["returns"])
        if slots[1] - slots[0] != 8:
            return None
        constructed = [slot for slot in slots if record in self.parameter_outputs.get(slot, ())]
        if len(constructed) != 1:
            return None
        helper, = scan["return_calls"]
        wrappers = [site for site in scan["call_sites"] if site["target"] == helper
                    and site["registers"].get("rcx") == root
                    and {"rcx", "r8"} <= site["addresses"]
                    and self.wide(site["registers"].get("r8")) == identity[1]]
        if len(wrappers) != 1:
            return None
        wrapper, = wrappers
        expected = ("call", helper, wrapper["address"])
        other = next(slot for slot in slots if slot != constructed[0])
        # The other returned singleton is written from that very wrapper call;
        # neither an unrelated call nor string proximity can assign a type.
        if expected not in self.singleton_copies.get(other, ()):
            return None
        if root not in self.singleton_copy_writers.get((other, expected), ()):
            return None
        self.stats["two_phase_constructor_links"] += 1
        return record

    code_links.CodeLinks.constructor_id = constructor_id
    return original


def install_packed_struct_records(scan):
    """Keep validated 5.8 records without assuming size is alignment divisible."""
    original = scan.Scanner.structs_raw

    def structs_raw(self, layout):
        records = original(self, layout)
        if layout != "S5x":
            return records
        present = {record["va"] for record in records}
        im = self.img
        for address in self.cands_struct:
            if address in present:
                continue
            name = im.ident(im.Q(address + 0x18))
            size = im.rd(address + 0x2a, "<H")
            alignment = im.rd(address + 0x2c, "<B")
            count, pointer = im.rd(address + 0x28, "<H"), im.Q(address + 0x20)
            if (not name or not size or alignment not in (1, 2, 4, 8, 16, 32, 64)
                    or size % alignment == 0):
                continue
            if not ((count == 0 and pointer == 0) or (count and self.ptr_array(pointer, count))):
                continue
            if not im.tz(im.Q(address)) or not im.tz(im.Q(address + 8)) or not im.tz(im.Q(address + 0x10)):
                continue
            records.append({"va": address, "name": name, "size": size, "align": alignment,
                            "n": count, "pa": pointer, "super_fn": im.Q(address + 8) or None,
                            "ops": im.Q(address + 0x10) or None})
        return records

    scan.Scanner.structs_raw = structs_raw
    return original
