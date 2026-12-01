"""Reroute the rework return loop to feed the start of the role1 merge line in-line.

Before: return line (z=34, flowing -x) -> c26 curve -> c24 scale -> x=186 column
        (c4, c23, c13, c12, c2) -> side entry onto c6 (T merge with the role1 feed).
After:  return line continues along z=34 to x=136 -> c26 curve -> c24 scale ->
        start of the role1 merge line (x=136, flowing +z) -> verified role1 path -> c6 -> c16.

The bottom return line (c19-c22, c10, c25, c9, rollers) shifts +1 m; c23 and c26 move to the role1 line start; the c24 scale is removed; their Modbus outputs and
PLC devices are unchanged. The idle x=186 column (c4, c13, c12, c2) is left in place
unless --drop-idle-column is given. Source scene is preserved.

Assumes rework and production do not merge at the same time (mode separation); return
cells pass the four measuring-machine exit feeds on the role1 merge line.
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import xml.etree.ElementTree as ET

SCENES = Path(__file__).resolve().parents[1] / "scenes"


def find(root, prefab, x, z):
    hits = [o for o in root.findall("Object") if o.find("Proxy").get("PrefabName") == prefab
            and (float(o.find("Proxy/Position").get("X")), float(o.find("Proxy/Position").get("Z"))) == (x, z)]
    if len(hits) != 1:
        raise SystemExit(f"expected one {prefab} at ({x},{z}), found {len(hits)}")
    return hits[0]


def move(obj, x, z, like=None):
    proxy = obj.find("Proxy")
    proxy.find("Position").attrib.update(X=str(x), Z=str(z))
    if like is not None:  # copy orientation from a reference object
        src = like.find("Proxy")
        for tag in ("Rotation", "Forward", "Up", "Right"):
            proxy.find(tag).attrib.clear()
            proxy.find(tag).attrib.update(src.find(tag).attrib)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scene", type=Path, default=SCENES / "line_2a_packout_candidate.factoryio")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--drop-idle-column", action="store_true",
                    help="Remove c4/c13/c12/c2 and their aligners/rollers (outputs then disappear from the I/O list)")
    ap.add_argument("--inline-c16", action="store_true",
                    help="Also replace the c6 side transfers with an in-line run and one curve into c16")
    a = ap.parse_args()
    if a.output.resolve() == a.scene.resolve():
        ap.error("output must differ from the source scene")
    tree = ET.parse(a.scene)
    root = tree.getroot()
    c22 = find(root, "BeltConveyor6M", 215, 34)
    c23 = find(root, "BeltConveyor6M", 186, 89)
    c26 = find(root, "CurvedBeltConveyor", 186, 34)
    c24 = find(root, "ConveyorScale", 187, 44)
    gap_roller = find(root, "FreeRoller", 190, 34)  # bridges the straight -> curve joint
    find(root, "BeltConveyor6M", 136, 71)  # role1 merge line start (z 47..95) must exist
    # Shift the whole bottom return line by +8 (1 m) so the curve output meets the role1 belt
    # start directly (same joint geometry as the original role1 corner), without the scale.
    dz = 8
    for prefab, x, z in [("BeltConveyor6M", 362, 34), ("BeltConveyor6M", 313, 34), ("BeltConveyor6M", 264, 34),
                         ("BeltConveyor6M", 215, 34), ("BeltConveyor4M", 403, 34), ("CurvedBeltConveyor", 425, 34),
                         ("FreeRoller", 386, 34), ("FreeRoller", 337, 34), ("FreeRoller", 288, 34),
                         ("FreeRoller", 239, 34), ("FreeRoller", 421, 34), ("FreeRoller", 425, 38),
                         ("BeltConveyor4M", 425, 55)]:  # c19..c22, c10, c25, rollers, c9 (c3 still feeds c9 at z=68)
        move(find(root, prefab, x, z), x, z + dz)
    move(c23, 166, 34 + dz, like=c22)   # 142..190, flowing -x like c22
    move(c26, 136, 34 + dz)             # same -x -> +z turn; output meets role1 belt start (z=47)
    move(gap_roller, 140, 34 + dz)      # same offset from c26 as at the old joint
    root.remove(c24)                    # scale: different height, weight never mapped
    if a.drop_idle_column:
        for prefab, x, z in [("BeltConveyor2M", 186, 57), ("BeltConveyor6M", 186, 137),
                             ("BeltConveyor6M", 186, 185), ("BeltConveyor2M", 186, 217),
                             ("WheelAligner", 182, 57), ("WheelAligner", 182, 115), ("FreeRoller", 180, 110),
                             ("WheelAligner", 182, 175), ("FreeRoller", 180, 170),
                             ("FreeRoller", 180, 228), ("WheelAligner", 192, 223)]:
            root.remove(find(root, prefab, x, z))
    if a.inline_c16:
        # Remove both side transfers (role1 2 m drop onto c6, c6 end onto c16 side): lower the role1
        # top run by 7 (z 243 -> 236), extend it with c6, and turn once into the c16 upstream end (z=231).
        move(find(root, "BeltConveyor6M", 136, 215), 136, 208)       # 184..232, same-direction overlap with belt 7
        move(find(root, "CurvedBeltConveyor", 136, 243), 136, 236)   # role1 corner, input edge z=232
        move(find(root, "BeltConveyor6M", 165, 243), 165, 236)       # 141..189
        move(find(root, "BeltConveyor4M", 199, 228), 199, 236)       # c6: 183..215, overlaps the 6 m end
        move(find(root, "CurvedBeltConveyor", 193, 243), 219, 236)   # +x -> -z, output edge z=231 = c16 start
        for prefab, x, z in [("BeltConveyor2M", 193, 230),            # old role1 drop belt
                             ("Aligner3", 201, 226), ("WheelAligner", 215, 222), ("WheelAligner", 192, 223)]:
            root.remove(find(root, prefab, x, z))
    d = root.find("Description")
    d.text = (d.text or "") + " | return loop rerouted in-line to role1 merge line start (reroute_return.py)"
    ET.indent(root, space="  ")
    tree.write(a.output, encoding="utf-8", xml_declaration=True)
    print(a.output)


if __name__ == "__main__":
    main()
