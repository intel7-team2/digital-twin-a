"""Merge the three 2A scenes into one full-line scene (① 투입·측정 → ② 합류·분류·재측정 → ③ 포장).

    python factoryio/tools/merge_line.py

    in : factoryio/scenes/role1_pivot_arm_sorter.factoryio   (huks13, MX OPC driver)
         factoryio/scenes/role2_sorter.factoryio             (kdh00-dot, Modbus to Zone2BridgeV2.cs)
         factoryio/scenes/pil2ya_packout.factoryio           (pil2ya, Modbus to pil2ya_packout_bridge.py)
    out: factoryio/scenes/line_2a_full.factoryio             one Modbus TCP Client driver for the 2A bridge
         factoryio/scenes/line_2a_full.io.csv                every Modbus point -> role, scene name, original PLC device

The three scenes were drawn in one shared floor coordinate system, so nothing is moved. What the merge
removes is what each scene used to stand in for its neighbour (and exact duplicates):

    ②  "Emitter 0 (Emit)" at ②'s entry                                    -> ① feeds ② for real now
        (②'s rework return loop c26 -> c24 -> ... -> c2 -> c6 stays; ① joins it on c6)
    ③  copies of ②'s lane belts, sensors and ID vision (same place)        -> ②'s parts stay
    ③  Pushers 0~2 (stand-ins for ②'s Pivot Arm A/B/C) and the three cell emitters (stand-ins for cells
       arriving from ②)
    ①  last 6 m belt (X 193, heading -Z) replaced by a 2 m belt so it ends on ②'s c6 belt instead of
       crossing it
    all I/O point Address numbers renumbered per type (each scene started at 0; Factory I/O mixes up
       points with the same type and Address)

The source scenes are not changed. Re-run after anyone updates their scene.
PLC addresses differ per role and are listed in the .io.csv; one bridge config for the whole line needs the
roles' ladders on one simulator (or one per role) — see docs/bridge-plan.md.
"""
from __future__ import annotations

import argparse
import ast
import copy
import csv
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from plc.pil2ya_packout_io_mapping import GROUPS, load_assignments, mapped_ports
SCENES = ROOT / "factoryio" / "scenes"
SRC = {"1": "role1_pivot_arm_sorter", "2": "role2_sorter", "3": "pil2ya_packout"}
OUT = SCENES / "line_2a_full.factoryio"
NULL = "00000000-0000-0000-0000-000000000000"
IO_TAGS = ("BinaryInput", "BinaryOutput", "IntInput", "IntOutput", "FloatInput", "FloatOutput",
           "AnalogueInput", "AnalogueOutput")


def pos(o: ET.Element) -> tuple[str, float, float, float]:
    p = o.find("Proxy")
    q = p.find("Position")
    return p.get("PrefabName"), float(q.get("X")), float(q.get("Y")), float(q.get("Z"))


def io_names(o: ET.Element) -> list[str]:
    return [e.get("Name") for e in o.iter() if e.tag in IO_TAGS and e.get("Name")]


def near(a, b, d=1.5) -> bool:
    return a[0] == b[0] and all(abs(x - y) <= d for x, y in zip(a[1:], b[1:]))


# ── what each role's bridge maps to which PLC device (to label the merged points) ──────────────────

def role1_devices(root: ET.Element) -> dict[str, str]:
    """OPC item Dev01.X1021 -> point key."""
    out = {}
    for item in root.find("Drivers").find("OPCClientDA"):
        if not item.tag.startswith("Item"):
            continue
        dev = item.get("ItemName").split(".")[-1]
        for k in (item.get("InputPointIOKey"), item.get("OutputPointIOKey")):
            if k and k != NULL:
                out[k] = dev
    return out


def modbus_points(root: ET.Element) -> dict[str, list[str]]:
    mb = root.find("Drivers").find("ModbusTCPClient")
    pts: dict[str, list[tuple[int, str]]] = {}
    for c in mb:
        m = re.fullmatch(r"(BitInput|BitOutput|NumericInput|NumericOutput|IntInput|IntOutput|FloatInput|FloatOutput)(\d+)", c.tag)
        if m:
            pts.setdefault(m.group(1), []).append((int(m.group(2)), c.get("PointIOKey")))
    return {k: [key for _, key in sorted(v)] for k, v in pts.items()}


def role2_devices(root: ET.Element) -> dict[str, str]:
    """Zone2BridgeV2.cs: coil n -> X(1100h + n), discrete input n <- Y(1100h + n), holding n -> D(2030 + n)."""
    out = {}
    for item in root.find("Drivers/ModbusTCPClient"):
        match = re.fullmatch(r"(BitInput|BitOutput|NumericInput)(\d+)", item.tag)
        if match:
            kind, number = match[1], int(match[2])
            out[item.get("PointIOKey")] = (f"D{2030+number}" if kind == "NumericInput" else
                                           f"{'X' if kind == 'BitInput' else 'Y'}{0x1100+number:X}")
    return out


def role3_devices(root: ET.Element, names: dict[str, str]) -> dict[str, str]:
    """Use the standalone bridge's actual port order, including unused output holes.

    Display names in the scene have changed since INPUTS/OUTPUTS were named.
    The standalone bridge uses tuple positions, so names cannot define the wiring.
    M2500..2599 are exposed at M2800..2899; D2030 at D2067 (role2 owns D2030).
    """
    src = (ROOT / "plc" / "pil2ya_packout_bridge.py").read_text(encoding="utf-8")
    wanted = {"INPUTS", "OUTPUTS", "NUMERIC_DEVICES", "TARGET_DEVICES", "CONVEYOR_SPEED_DEVICE"}
    constants = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.parse(src).body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id in wanted}
    ports = mapped_ports({"coil": tuple(constants["INPUTS"].values()),
                          "input": tuple(constants["OUTPUTS"].values()),
                          "holding": constants["NUMERIC_DEVICES"],
                          "register": (*constants["TARGET_DEVICES"], constants["CONVEYOR_SPEED_DEVICE"])},
                         load_assignments())
    tables = {GROUPS[group][-1]: devices for group, devices in ports.items()}
    out = {}
    for item in root.find("Drivers/ModbusTCPClient"):
        match = re.fullmatch(r"(BitInput|BitOutput|NumericInput|NumericOutput)(\d+)", item.tag)
        if not match:
            continue
        table, port = tables[match[1]], int(match[2])
        device = table[port] if port < len(table) else None
        if not device:
            continue
        if device.startswith("M") and 2500 <= int(device[1:]) <= 2599:
            device = f"M{int(device[1:])+300}"
        if device == "D2030":
            device = "D2067"
        out[item.get("PointIOKey")] = device
    return out


# ── merge ───────────────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--source-ref", help="Read the three source scenes from a local Git ref for repeatable candidate generation")
    parser.add_argument("--clear-merge-seam", action="store_true",
                        help="Remove the vertical FreeRoller at the c6-to-c16 transfer seam (candidate only)")
    parser.add_argument("--guide-merge-entry", action="store_true",
                        help="Add a far-edge guide to c6 for the perpendicular role1 entry (candidate only)")
    args = parser.parse_args()
    output, config = args.output, args.config
    roots = {r: (ET.fromstring(subprocess.check_output(
                    ["git", "show", f"{args.source_ref}:factoryio/scenes/{name}.factoryio"], cwd=ROOT))
                 if args.source_ref else ET.parse(SCENES / f"{name}.factoryio").getroot())
             for r, name in SRC.items()}
    point_name, point_kind = {}, {}
    for root in roots.values():
        for e in root.iter():
            if e.tag in IO_TAGS and e.get("Key"):
                point_name[e.get("Key")] = e.get("Name") or ""
                point_kind[e.get("Key")] = e.tag
    devices = {"1": role1_devices(roots["1"]), "2": role2_devices(roots["2"]),
               "3": role3_devices(roots["3"], point_name)}

    objs = {r: roots[r].findall("Object") for r in SRC}
    drop: dict[str, list[tuple[ET.Element, str]]] = {r: [] for r in SRC}

    def remove(role, pred, why):
        for o in list(objs[role]):
            if pred(o):
                objs[role].remove(o)
                drop[role].append((o, why))

    # ② stand-in for ①: the emitter that made cells at ②'s entry. (The X 186 belt column c26 -> c2 -> c6
    # is ②'s rework return loop, not a stand-in: it stays, and ① now joins it on c6.)
    remove("2", lambda o: (pos(o)[0], pos(o)[1], pos(o)[3]) == ("Emitter", 218, 229), "② stand-in for ①'s cells")
    if args.clear_merge_seam:
        # This upright roller occupies the side-transfer seam. A one-cell FIO
        # comparison stalled with it present and passed to VS11 with it removed.
        remove("2", lambda o: pos(o) == ("FreeRoller", 213, 8, 228),
               "candidate: upright roller blocks c6 -> c16 side transfer")
    # ③ duplicates of ② (same part, same place) and parts sitting on ②'s parts
    p2 = [pos(o) for o in objs["2"]]
    remove("3", lambda o: any(near(pos(o), q) for q in p2), "duplicate of ② part")
    remove("3", lambda o: pos(o)[0] == "Pusher" and abs(pos(o)[1] - 212) < 1, "③ stand-in for ② Pivot Arm")
    remove("3", lambda o: pos(o)[0] == "Emitter" and pos(o)[1] < 232 and "pallet" not in " ".join(io_names(o)),
           "③ stand-in cell emitter (cells come from ②)")
    sensors2 = [q for q in p2 if q[0] in ("DiffusePhotoelectricSensor", "VisionSensor", "Bracket", "MetalCorner")]
    remove("3", lambda o: pos(o)[0] in ("DiffusePhotoelectricSensor", "VisionSensor", "Bracket", "MetalCorner")
           and any(abs(pos(o)[1] - q[1]) <= 4 and abs(pos(o)[3] - q[3]) <= 4 for q in sensors2),
           "same spot as a ② sensor")

    if args.guide_merge_entry:
        guide = copy.deepcopy(next(o for o in objs["2"] if pos(o) == ("Aligner3", 282, 8, 73)))
        proxy = guide.find("Proxy")
        proxy.set("Key", str(uuid.uuid5(uuid.NAMESPACE_URL, "2a/merge/c6/far-edge-guide")))
        proxy.find("Position").attrib.update(X="201", Y="8", Z="226")
        objs["2"].append(guide)

    # ① last belt: 6 m at (193, 214) heading -Z crosses ②'s c6 -> 2 m belt ending on c6
    for o in objs["1"]:
        name, x, y, z = pos(o)
        if name == "BeltConveyor6M" and (x, z) == (193, 214):
            o.find("Proxy").set("PrefabName", "BeltConveyor2M")
            o.find("Proxy").find("Position").set("Z", "230")

    # base = ① scene (camera, description), objects from all three
    base = roots["1"]
    for o in base.findall("Object"):
        base.remove(o)
    at = list(base).index(base.find("Instructor"))
    seen_keys: set[str] = set()
    for role in SRC:
        for o in objs[role]:
            for e in o.iter():  # keep every key unique (③ copied some ② parts with their keys)
                k = e.get("Key")
                if k and k != NULL:
                    if k in seen_keys:
                        e.set("Key", str(uuid.uuid4()))
                        if k in devices.get(role, {}):
                            devices[role][e.get("Key")] = devices[role][k]
                        point_name[e.get("Key")] = point_name.get(k, "")
                        point_kind[e.get("Key")] = point_kind.get(k, e.tag)
                    seen_keys.add(e.get("Key"))
            base.insert(at, o)
            at += 1
    # camera: whole line from above (scene units are 1/8 m; the floor spans X 25~425, Z 34~266)
    cam = base.find("Camera").find("CameraPosition").find("Data")
    cam.find("PivotPosition").attrib.update(X="28", Y="1", Z="18.5")
    cam.find("CameraPosition").attrib.update(X="22", Y="42", Z="52")
    # each scene numbered its I/O points from 0; Factory I/O tells points apart by (type, Address), so
    # duplicates read each other's value (③'s Before Turntable1 Sensor showed up as ①'s Start button)
    counters: dict[str, int] = {}
    for role in SRC:
        for o in objs[role]:
            for e in o.iter():
                if e.tag in IO_TAGS and e.get("Address") is not None:
                    e.set("Address", str(counters.get(e.tag, 0)))
                    counters[e.tag] = counters.get(e.tag, 0) + 1
    base.find("Description").text = ("2A full line (merged by factoryio/tools/merge_line.py): "
                                     "① 투입·측정 → ② 합류·분류·재측정 → ③ 포장")

    # one Modbus TCP Client driver: role ①, ②, ③ points in order, Run/Pause/Reset after the sensors
    kept = {role: [e for o in objs[role] for e in o.iter() if e.tag in IO_TAGS and e.get("Key")] for role in SRC}
    rows, maps = [], {"BitInput": [], "BitOutput": [], "NumericInput": [], "NumericOutput": []}
    kind_of = {"BinaryInput": "BitInput", "BinaryOutput": "BitOutput",
               "IntInput": "NumericInput", "FloatInput": "NumericInput",
               "IntOutput": "NumericOutput", "FloatOutput": "NumericOutput",
               "AnalogueInput": "NumericInput", "AnalogueOutput": "NumericOutput"}
    for role in SRC:
        for e in kept[role]:
            k = e.get("Key")
            dev = devices[role].get(k, "")
            if not dev and role != "1":
                continue  # a point this role's bridge never wired (unused in its ladder)
            if role == "1" and not dev:
                continue
            kind = kind_of[e.tag]
            rows.append({"kind": kind, "index": len(maps[kind]), "role": role, "name": e.get("Name"), "device": dev})
            maps[kind].append(k)
    drivers = base.find("Drivers")
    drivers.set("CurrentDriver", "64")
    for n, key in enumerate(("RunInputKey", "PauseInputKey", "ResetInputKey")):
        rows.append({"kind": "BitInput", "index": len(maps["BitInput"]), "role": "-",
                     "name": ("Running", "Paused", "Reset")[n], "device": ("M2253", "M2254", "M2255")[n]})
        maps["BitInput"].append(drivers.get(key))
    mb = drivers.find("ModbusTCPClient")
    for c in list(mb):
        mb.remove(c)
    ET.SubElement(mb, "PointIOCount", BitInputCount=str(len(maps["BitInput"])),
                  BitOutputCount=str(len(maps["BitOutput"])), FloatInputCount="0", FloatOutputCount="0",
                  IntInputCount="0", IntOutputCount="0", NumericInputCount=str(len(maps["NumericInput"])),
                  NumericOutputCount=str(len(maps["NumericOutput"])))
    ET.SubElement(mb, "PointIOOffset", **{k: "0" for k in (
        "BitInputOffset", "BitOutputOffset", "FloatInputOffset", "FloatOutputOffset",
        "IntInputOffset", "IntOutputOffset", "NumericInputOffset", "NumericOutputOffset")})
    for kind, keys in maps.items():
        for n, key in enumerate(keys):
            ET.SubElement(mb, f"{kind}{n}", PointIOKey=key)
    # Packout XYZ/speed words use 0..1000 for Factory I/O's 0..10 V.
    # Integer vision IDs are unaffected by this analog scale.
    ET.SubElement(mb, "Properties", ReadCoils="False", ReadHoldingRegisters="False", ScaleFactor="100")

    ET.indent(base, space="  ")
    with open(output, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(ET.tostring(base, encoding="unicode") + "\n")
    with open(output.with_suffix(".io.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "index", "role", "name", "device"])
        w.writeheader()
        w.writerows(rows)

    total = sum(len(v) for v in objs.values())
    print(f"{output.name}: {total} objects (① {len(objs['1'])}, ② {len(objs['2'])}, ③ {len(objs['3'])})")
    for role in SRC:
        for o, why in drop[role]:
            name, x, y, z = pos(o)
            print(f"  dropped {role}: {name} ({x:g},{y:g},{z:g}) {io_names(o)[:1]} - {why}")
    print("  driver:", {k: len(v) for k, v in maps.items()}, "->", output.with_suffix(".io.csv").name)
    if config.exists():
        update_config(rows, config)
        print(f"  {config}: [fio] lists updated")


CONFIG = ROOT / "bridge" / "config" / "line_2a_full.toml"


def update_config(rows: list[dict], config: Path = CONFIG) -> None:
    """Rewrite the [fio] point lists of the full-line bridge config from the merged driver order."""
    def devs(kind):
        return [r["device"] for r in sorted((r for r in rows if r["kind"] == kind), key=lambda r: int(r["index"]))]
    bits_in = devs("BitInput")
    q = lambda ds: ", ".join(f'"{d}"' for d in ds)  # noqa: E731
    lines = {
        "sensors": f"sensors    = {{ devices = [{q(bits_in[:-3])}] }}",
        "control": f'control    = {{ first_coil = {len(bits_in) - 3}, running = "M2253", paused = "M2254", reset = "M2255" }}',
        "actuators": f"actuators  = {{ devices = [{q(devs('BitOutput'))}] }}",
        "registers": f"registers  = {{ devices = [{q(devs('NumericInput'))}] }}",
        "analog_out": f"analog_out = {{ devices = [{q(devs('NumericOutput'))}] }}",
    }
    out, section = [], None
    for line in config.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            section = line.split("]")[0] + "]"
        key = line.split("=", 1)[0].strip()
        if section == "[fio]" and key in lines:
            line = lines.pop(key)
        out.append(line)
    if lines:
        raise SystemExit(f"{config}: [fio] is missing {', '.join(lines)} (add placeholder lines)")
    config.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
