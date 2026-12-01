"""Create a separate, forced-transport scene for the c6/c16 physical transfer.

No PLC grade/process validation is performed. Keep the collector disabled.
The source scene is preserved; opening/playing the output forces the selected belts.
"""
from __future__ import annotations

import argparse
import copy
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, default=Path(__file__).resolve().parents[1] / "scenes/line_2a_packout_candidate.factoryio")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--entry", choices=("role1", "return"), required=True)
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument("--interval", type=float, default=4)
    args = parser.parse_args()
    if args.output.resolve() == args.scene.resolve():
        parser.error("output must differ from the source scene")
    if args.count < 1 or args.interval <= 0:
        parser.error("count and interval must be positive")
    root = ET.parse(args.scene).getroot()
    belt_names = {"c6", "c16", "c17", "c15", "c1", "c18"}
    if args.entry == "return":
        belt_names.add("c2")
    for obj in list(root.findall("Object")):
        proxy = obj.find("Proxy")
        if proxy.get("PrefabName") == "RawMaterialBlue":
            root.remove(obj)
            continue
        pos = proxy.find("Position")
        xyz = (float(pos.get("X")), float(pos.get("Z")))
        for tag in ("BinaryOutput", "AnalogueOutput", "FloatOutput", "IntOutput"):
            for point in obj.iter(tag):
                running = tag == "BinaryOutput" and (point.get("Name") in belt_names or
                          xyz in {(165, 243), (193, 243), (193, 230)})
                point.set("UseForcedValue", "True")
                point.set("ForcedValue", str(running) if tag == "BinaryOutput" else "0")
    emitter = copy.deepcopy(next(o for o in root.findall("Object") if o.find("Proxy").get("PrefabName") == "Emitter"))
    for item in emitter.iter():
        if "Key" in item.attrib:
            item.set("Key", str(uuid.uuid4()))
    emitter.find("Proxy/Position").attrib.update(
        X="165" if args.entry == "role1" else "186", Y="12",
        Z="243" if args.entry == "role1" else "211")
    emitter.find("Emitter").attrib.update(MinTimeToEmit=str(args.interval), MaxTimeToEmit=str(args.interval),
        UpTo=str(args.count), RandomPartPosition="False", RandomPartOrientation="False")
    emitter.find("Emitter/Parts").attrib.clear()
    emitter.find("Emitter/Parts").set("RawMaterialBlue", "True")
    emitter.find("Emitter/Bases").attrib.clear()
    next(emitter.iter("BinaryOutput")).attrib.update(Name="DIAG merge cells", UseForcedValue="True",
                                                     ForcedValue="True", Address="400")
    root.append(emitter)
    root.find("Description").text = (f"LOCAL TRANSFER DIAGNOSTIC: {args.entry}, {args.count} blue cells, "
        f"{args.interval}s interval; forced belts; no process or production DB validation.")
    data = root.find("Camera/CameraPosition/Data")
    data.find("PivotPosition").attrib.update(X="24.5", Y="1", Z="28.8")
    data.find("CameraPosition").attrib.update(X="29", Y="9", Z="35")
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(args.output, encoding="utf-8", xml_declaration=True)
    print(args.output)


if __name__ == "__main__":
    main()
