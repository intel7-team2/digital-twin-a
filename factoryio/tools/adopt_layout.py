"""Adopt a hand-edited layout (positions) while keeping the candidate's I/O contract.

Use when someone fixes belt lengths/corners in Factory I/O starting from a diagnostic copy
(forced belts, DIAG emitter). The output keeps every object position from --layout but:

- objects that also exist in --base (same Key): I/O names, Address and forced values come from --base
- c16 / c23 replacements (new 6 m belts at the c16 / return positions) are swapped back to the base
  c16 / c23 objects (PLC role2 outputs) at the new position, with the base flow direction
- other new belts/curves: always-on like the role1 merge belts they replace (forced ON, unique Address)
- the DIAG emitter is removed; initial blue cells from --base are restored (shifted with the role1 area)
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import xml.etree.ElementTree as ET

IO_TAGS = ("BinaryInput", "BinaryOutput", "AnalogueInput", "AnalogueOutput", "FloatInput", "FloatOutput",
           "IntInput", "IntOutput")
BELTS = {"BeltConveyor2M", "BeltConveyor4M", "BeltConveyor6M", "CurvedBeltConveyor"}


def key(o):
    return o.find("Proxy").get("Key")


def pos(o):
    p = o.find("Proxy/Position")
    return o.find("Proxy").get("PrefabName"), float(p.get("X")), float(p.get("Z"))


def names(o):
    return [e.get("Name") for e in o.iter("BinaryOutput")]


def place(obj, like):
    """Give obj the position of `like` (orientation of obj kept)."""
    obj.find("Proxy/Position").attrib.update(like.find("Proxy/Position").attrib)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layout", type=Path, required=True, help="hand-edited scene (positions to keep)")
    ap.add_argument("--base", type=Path, required=True, help="candidate scene with the I/O contract")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--role1-shift-x", type=float, default=8, help="x shift applied to the role1 area in --layout")
    a = ap.parse_args()
    lt, bt = ET.parse(a.layout), ET.parse(a.base)
    L, B = lt.getroot(), bt.getroot()
    base = {key(o): o for o in B.findall("Object")}

    def base_named(n):
        return next(o for o in B.findall("Object") if n in names(o))

    report = []
    for o in list(L.findall("Object")):
        k = key(o)
        prefab, x, z = pos(o)
        if "DIAG merge cells" in names(o):
            L.remove(o); report.append("removed DIAG emitter"); continue
        if k in base:  # restore I/O contract from base
            for tag in IO_TAGS:
                lp, bp = list(o.iter(tag)), list(base[k].iter(tag))
                for le, be in zip(lp, bp):
                    le.attrib.clear(); le.attrib.update(be.attrib)
            continue
        if prefab == "BeltConveyor6M" and (x, z) == (219, 208):  # c16 replacement
            c16 = copy.deepcopy(base_named("c16")); place(c16, o)
            L.remove(o); L.append(c16); report.append("c16 restored at (219,208), base flow direction"); continue
        if prefab == "BeltConveyor6M" and z == 42 and 140 < x < 200:  # c23 replacement on the return line
            c23 = copy.deepcopy(base_named("c23")); place(c23, o)
            L.remove(o); L.append(c23); report.append(f"c23 restored at ({x:g},42), base flow direction"); continue
        if prefab in BELTS:
            report.append(f"always-on {prefab} at ({x:g},{z:g})")
    # unique addresses for new always-on belts, forced ON
    used = {int(e.get("Address")) for e in L.iter("BinaryOutput") if e.get("Address", "").isdigit()}
    nxt = 300
    for o in L.findall("Object"):
        if key(o) in base or pos(o)[0] not in BELTS or set(names(o)) & {"c16", "c23"}:
            continue
        for e in o.iter("BinaryOutput"):
            while nxt in used:
                nxt += 1
            e.set("Address", str(nxt)); used.add(nxt)
            e.set("UseForcedValue", "True"); e.set("ForcedValue", "True")
    # restore initial blue cells removed by the diagnostic tool
    have = {key(o) for o in L.findall("Object")}
    for o in B.findall("Object"):
        if o.find("Proxy").get("PrefabName") == "RawMaterialBlue" and key(o) not in have:
            c = copy.deepcopy(o)
            p = c.find("Proxy/Position")
            if float(p.get("X")) < 140:
                p.set("X", f"{float(p.get('X')) + a.role1_shift_x:g}")
            L.append(c); report.append(f"restored blue cell at ({p.get('X')},{p.get('Z')})")
    L.find("Description").text = (B.find("Description").text or "") + \
        f" | layout adopted from {a.layout.name} (adopt_layout.py)"
    ET.indent(L, space="  ")
    lt.write(a.output, encoding="utf-8", xml_declaration=True)
    print("\n".join(report)); print(a.output)


if __name__ == "__main__":
    main()
