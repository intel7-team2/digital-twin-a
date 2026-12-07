"""Add an all-ID vision sensor over each packout lane, just before the pick clamp (12/7).

    py -3 factoryio/tools/add_lane_vision.py --scene factoryio/scenes/line_2a_packout3.factoryio

The packout had no cell ID reading, so the bridge followed cells into a lane by order only. A cell the
role2 pivot arm knocked off the lane entry stayed in that order and every later cell in the lane got the
wrong ID. With these sensors the bridge (bridge/lanes.py, `vision`) records which cell actually reached
the pick point. Each sensor is a copy of a tester exit vision (all-ID mode) and gets the next Modbus
NumericInput port; with the matching bridge config the ports feed D2603 (L1), D2604 (L2), D2605 (L3).
The scene is rewritten in place; the `.io.csv` beside it gets the three new rows.
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET

# lane -> (pick sensor name, register); the vision goes 12 units before the pick sensor, outside the Pick & Place gantry, over the belt
# centre line, like the tester exit visions (sensor x 137, vision x 135).
LANES = (("L1", "cell ref sensor1", "D2603", 199), ("L2", "L2 cell pickup sensor", "D2604", 148),
         ("L3", "L3 cell pickup sensor", "D2605", 101))


def add_sensors(root):
    """Create the three pick visions and return their point keys, names and PLC words."""
    objs = root.findall("Object")

    def by_name(name):
        return next(o for o in objs if any(e.get("Name") == name for e in o.iter()))

    template = by_name("Exit Vision 2 (ID)")
    addr = max(int(e.get("Address")) for e in root.iter("IntInput")) + 1
    points = []
    for lane, sensor, reg, belt_z in LANES:
        name = f"{lane} Pick Vision (ID)"
        if any(e.get("Name") == name for e in root.iter("IntInput")):
            raise SystemExit(f"{name} already present")
        sx = float(by_name(sensor).find("Proxy/Position").get("X"))
        v = copy.deepcopy(template)
        for e in v.iter():
            if "Key" in e.attrib:
                e.set("Key", str(uuid.uuid4()))
        v.find("Proxy/Position").attrib.update(X=f"{sx - 12:g}", Y="16", Z=f"{belt_z:g}")
        io = next(v.iter("IntInput"))
        io.set("Name", name)
        io.set("Address", str(addr)); addr += 1
        root.append(v)
        points.append((io.get("Key"), name, reg))
    return points


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scene", type=Path, required=True)
    a = ap.parse_args()
    tree = ET.parse(a.scene)
    root = tree.getroot()
    drv = root.find("Drivers/ModbusTCPClient")
    port = max(int(c.tag[len("NumericInput"):]) for c in drv if c.tag.startswith("NumericInput")) + 1
    rows = []
    for key, name, reg in add_sensors(root):
        ET.SubElement(drv, f"NumericInput{port}", PointIOKey=key)
        rows.append(f"NumericInput,{port},,{name},{reg}")
        print(f"{name} -> NumericInput{port} -> {reg}")
        port += 1
    counts = drv.find("PointIOCount")
    if counts is not None:  # Factory I/O only sends this many numeric inputs
        counts.set("NumericInputCount", str(port))
    ET.indent(root, space="  ")
    tree.write(a.scene, encoding="utf-8", xml_declaration=True)
    csv = a.scene.with_suffix(".io.csv")
    if csv.exists():
        text = csv.read_text("utf-8")
        csv.write_text(text + ("" if text.endswith("\n") else "\n") + "\n".join(rows) + "\n", "utf-8")
    print(a.scene)


if __name__ == "__main__":
    main()
