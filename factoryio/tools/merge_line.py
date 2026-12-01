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

import csv
import re
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
    pts, out = modbus_points(root), {}
    for n, k in enumerate(pts.get("BitInput", [])):
        out[k] = f"X{0x1100 + n:X}"
    for n, k in enumerate(pts.get("BitOutput", [])):
        out[k] = f"Y{0x1100 + n:X}"
    for n, k in enumerate(pts.get("NumericInput", [])):
        out[k] = f"D{2030 + n}"
    return out


def role3_devices(root: ET.Element, names: dict[str, str]) -> dict[str, str]:
    """pil2ya_packout_bridge.py INPUTS / OUTPUTS by point name; numeric in/out by order."""
    src = (ROOT / "plc" / "pil2ya_packout_bridge.py").read_text(encoding="utf-8")
    table = dict(re.findall(r'"([^"]+)":\s*"(M\d+)"', src))
    num_in = re.search(r"NUMERIC_DEVICES = \(([^)]*)\)", src).group(1)
    num_out = re.search(r"TARGET_DEVICES = \(([^)]*)\)", src).group(1)
    num_in = re.findall(r'"(D\d+)"', num_in)
    num_out = re.findall(r'"(D\d+)"', num_out) + [re.search(r'CONVEYOR_SPEED_DEVICE = "(D\d+)"', src).group(1)]
    pts, out = modbus_points(root), {}
    for kind in ("BitInput", "BitOutput"):
        for k in pts.get(kind, []):
            if names.get(k) in table:
                out[k] = table[names[k]]
    for k, d in zip(pts.get("NumericInput", []), num_in):
        out[k] = d
    for k, d in zip(pts.get("NumericOutput", []), num_out):
        out[k] = d
    return out


# ── merge ───────────────────────────────────────────────────────────────────────────────────────

def main() -> None:
    roots = {r: ET.parse(SCENES / f"{name}.factoryio").getroot() for r, name in SRC.items()}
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
    ET.SubElement(mb, "Properties", ReadCoils="False", ReadHoldingRegisters="False", ScaleFactor="1")

    ET.indent(base, space="  ")
    with open(OUT, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(ET.tostring(base, encoding="unicode") + "\n")
    with open(OUT.with_suffix(".io.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "index", "role", "name", "device"])
        w.writeheader()
        w.writerows(rows)

    total = sum(len(v) for v in objs.values())
    print(f"{OUT.name}: {total} objects (① {len(objs['1'])}, ② {len(objs['2'])}, ③ {len(objs['3'])})")
    for role in SRC:
        for o, why in drop[role]:
            name, x, y, z = pos(o)
            print(f"  dropped {role}: {name} ({x:g},{y:g},{z:g}) {io_names(o)[:1]} - {why}")
    print("  driver:", {k: len(v) for k, v in maps.items()}, "->", OUT.with_suffix(".io.csv").name)
    if CONFIG.exists():
        update_config(rows)
        print(f"  {CONFIG.relative_to(ROOT)}: [fio] lists updated")


CONFIG = ROOT / "bridge" / "config" / "line_2a_full.toml"


def update_config(rows: list[dict]) -> None:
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
    for line in CONFIG.read_text(encoding="utf-8").splitlines():
        if line.startswith("["):
            section = line.split("]")[0] + "]"
        key = line.split("=", 1)[0].strip()
        if section == "[fio]" and key in lines:
            line = lines.pop(key)
        out.append(line)
    if lines:
        raise SystemExit(f"{CONFIG}: [fio] is missing {', '.join(lines)} (add placeholder lines)")
    CONFIG.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
