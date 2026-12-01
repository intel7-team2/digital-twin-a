"""Add an all-ID vision sensor over each role1 tester exit belt end (for grade hand-in by cell ID).

Each sensor is a copy of role2's upper vision (Vision Sensor 11, all-ID mode) and gets the next
Modbus NumericInput port. With the matching bridge config the ports feed D2400/D2410/D2420/D2430
(role1 "cell ID" words, D24n0). Source scene is preserved.
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET

# tester n -> exit belt z (fixed layout: exit belts at x=125, belt end near x=141)
EXITS = {1: 214, 2: 159, 3: 105, 4: 50}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scene", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--x", type=float, default=136, help="sensor x over the exit belt end")
    a = ap.parse_args()
    if a.output.resolve() == a.scene.resolve():
        ap.error("output must differ from the source scene")
    tree = ET.parse(a.scene)
    root = tree.getroot()
    vs11 = next(o for o in root.findall("Object") if any(e.get("Name") == "Vision Sensor 11 (ID)"
                                                         for e in o.iter("IntInput")))
    drv = root.find("Drivers/ModbusTCPClient")
    ports = sorted(int(c.tag[len("NumericInput"):]) for c in drv if c.tag.startswith("NumericInput"))
    port = ports[-1] + 1 if ports else 0
    addr = max(int(e.get("Address")) for e in root.iter("IntInput")) + 1
    for n, z in EXITS.items():
        if any(e.get("Name") == f"Exit Vision {n} (ID)" for e in root.iter("IntInput")):
            raise SystemExit(f"Exit Vision {n} already present")
        v = copy.deepcopy(vs11)
        for e in v.iter():
            if "Key" in e.attrib:
                e.set("Key", str(uuid.uuid4()))
        v.find("Proxy/Position").attrib.update(X=f"{a.x:g}", Y="16", Z=f"{z:g}")
        io = next(v.iter("IntInput"))
        io.set("Name", f"Exit Vision {n} (ID)")
        io.set("Address", str(addr)); addr += 1
        root.append(v)
        ET.SubElement(drv, f"NumericInput{port}", PointIOKey=io.get("Key"))
        print(f"tester {n}: NumericInput{port} -> D24{n - 1}0")
        port += 1
    counts = drv.find("PointIOCount")
    if counts is not None:  # Factory I/O only sends this many numeric inputs
        counts.set("NumericInputCount", str(port))
    ET.indent(root, space="  ")
    tree.write(a.output, encoding="utf-8", xml_declaration=True)
    print(a.output)


if __name__ == "__main__":
    main()
