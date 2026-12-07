"""Swap the 1-lane packout in the team line scene for pil2ya's three-lane packout.

    py -3 factoryio/tools/swap_packout_3line.py

    in : factoryio/scenes/line_2a_fixed_candidate.factoryio   team line (hand-fixed layout, keeps ① and ②)
         bridge/config/line_2a_fixed_candidate.toml           its [fio] point lists (port order -> device)
         factoryio/scenes/pil2ya_packout_3line.factoryio      pil2ya L1~L3 packout (same floor coordinates)
         plc/pil2ya_packout_3line/                           pil2ya's port -> PLC device map
    out: factoryio/scenes/line_2a_packout3.factoryio (+ .io.csv)
         bridge/config/line_2a_packout3.toml                 copy of the fixed config, [fio] lists rewritten

Regenerating the line with merge_line.py would lose the hand-fixed layout, so this only replaces ③:
every object whose key belongs to a pil2ya packout scene leaves, and the three-lane scene's objects come
in, minus what merge_line.py also drops (stand-ins for ②: pushers at X 212, cell emitters, sensors and
belts on top of ② parts). ① and ② objects, their I/O addresses and their Modbus ports stay as they are.

PLC addresses: the three-lane ladder runs unchanged on its own simulator. Its local addresses are moved
into the team address space by the bridge's address_map:
    local M2500~M2599 (run/pause/reset, step bits)  -> team M2800~M2899   (as for the 1-lane packout)
    local M2800~M2899 (L2/L3 outputs, sensors, steps) -> team M3000~M3099 (team M2800s are taken)
    local M2700~M2799, D2060~D2080, D2600~D2602      -> same number
    local D2030 (packout's own ID vision)              -> not wired (② vision is used, the part is dropped)
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCENES = ROOT / "factoryio" / "scenes"
PACKOUT = ROOT / "plc" / "pil2ya_packout_3line"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from merge_line import IO_TAGS, io_names, near, pos, update_config  # noqa: E402
from add_lane_vision import add_sensors  # noqa: E402

KINDS = ("BitInput", "BitOutput", "NumericInput", "NumericOutput")
PORT_GROUP = {"BitInput": "coil", "BitOutput": "input", "NumericInput": "holding", "NumericOutput": "register"}


def team_device(local: str | None) -> str | None:
    if not local:
        return None
    bank, n = local[0], int(local[1:])
    if bank == "M" and 2500 <= n <= 2599:
        return f"M{n + 300}"
    if bank == "M" and 2800 <= n <= 2899:
        return f"M{n + 200}"
    if local == "D2030":
        return None
    return local


def packout_ports() -> dict[str, tuple]:
    """pil2ya's own port -> local device tables, exactly as packout_ladder_analog_bridge.py --parallel builds them."""
    sys.path.insert(0, str(PACKOUT))
    import packout_ladder_analog_bridge as analog
    from packout_io_mapping import load_assignments, mapped_ports
    from packout_parallel_bridge import parallel_ports
    defaults, _ = parallel_ports(analog.DEFAULT_PORTS)
    return mapped_ports(defaults, load_assignments())


def driver_keys(root: ET.Element) -> dict[str, list[str | None]]:
    """Port index -> point key. Unused ports are left out of the scene file, so the list keeps them as None."""
    mb = root.find("Drivers/ModbusTCPClient")
    count = mb.find("PointIOCount")
    out: dict[str, list[str | None]] = {k: [None] * int(count.get(f"{k}Count", 0)) for k in KINDS}
    for c in mb:
        m = re.fullmatch(r"(BitInput|BitOutput|NumericInput|NumericOutput)(\d+)", c.tag)
        if m:
            out[m[1]][int(m[2])] = c.get("PointIOKey")
    return out


def old_packout_keys() -> set[str]:
    keys = set()
    log = subprocess.check_output(["git", "log", "--format=%h", "--", "factoryio/scenes/pil2ya_packout.factoryio"],
                                  cwd=ROOT, text=True).split()
    for commit in log:
        try:
            src = subprocess.check_output(["git", "show", f"{commit}:factoryio/scenes/pil2ya_packout.factoryio"],
                                          cwd=ROOT, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            continue
        keys |= {o.find("Proxy").get("Key") for o in ET.fromstring(src).findall("Object")}
    return keys


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scene", type=Path, default=SCENES / "line_2a_fixed_candidate.factoryio")
    ap.add_argument("--config", type=Path, default=ROOT / "bridge/config/line_2a_fixed_candidate.toml")
    ap.add_argument("--wired", type=Path, default=SCENES / "line_2a_packout_candidate.factoryio",
                    help="scene with the same ①② ports, used to refill ports the --scene file lost")
    ap.add_argument("--packout", type=Path, default=SCENES / "pil2ya_packout_3line.factoryio")
    ap.add_argument("--output", type=Path, default=SCENES / "line_2a_packout3.factoryio")
    ap.add_argument("--output-config", type=Path, default=ROOT / "bridge/config/line_2a_packout3.toml")
    a = ap.parse_args()

    line = ET.parse(a.scene).getroot()
    three = ET.parse(a.packout).getroot()
    fio = tomllib.loads(a.config.read_text(encoding="utf-8"))["fio"]

    # current port -> device, from the team config (sensors then Run/Pause/Reset on the coils)
    keys = driver_keys(line)
    devs = {"BitInput": fio["sensors"]["devices"] + [fio["control"][k] for k in ("running", "paused", "reset")],
            "BitOutput": fio["actuators"]["devices"], "NumericInput": fio["registers"]["devices"],
            "NumericOutput": fio["analog_out"]["devices"]}
    for k in KINDS:
        if len(keys[k]) != len(devs[k]):
            raise SystemExit(f"{a.config.name}: {k} has {len(devs[k])} devices, scene driver has {len(keys[k])}")
    # The hand-fixed scene lost nine ② belt ports (c16 under the ID vision, c2/c4/c12/c13/c18/c23/c24/c26 of the
    # rework loop) while its config still lists their devices. Refill each hole from the candidate scene, which
    # has the same ①② port layout with those belts wired.
    line_points = {e.get("Key") for e in line.iter() if e.tag in IO_TAGS}
    wired = driver_keys(ET.parse(a.wired).getroot())
    for k in KINDS:
        for i, key in enumerate(keys[k]):
            if key is None and i < len(wired[k]) and wired[k][i] in line_points:
                keys[k][i] = wired[k][i]
    if fio["control"]["first_coil"] != len(devs["BitInput"]) - 3:
        raise SystemExit("control coils are expected right after the sensors")

    # 1. take the old packout out
    # pil2ya's scenes hold copies of some ② parts under ②'s own keys (the ID vision and its bracket): never
    # remove a key that belongs to ① or ②
    ours = {o.find("Proxy").get("Key") for name in ("role1_pivot_arm_sorter", "role2_sorter")
            for o in ET.parse(SCENES / f"{name}.factoryio").getroot().findall("Object")}
    packout_keys = (old_packout_keys() | {o.find("Proxy").get("Key") for o in three.findall("Object")}) - ours
    removed_points, removed = set(), []
    for o in line.findall("Object"):
        if o.find("Proxy").get("Key") in packout_keys:
            removed_points |= {e.get("Key") for e in o.iter() if e.tag in IO_TAGS}
            removed.append(o)
            line.remove(o)
    rest = [pos(o) for o in line.findall("Object")]

    # 2. three-lane objects, minus stand-ins for ② (same rules as merge_line.py)
    def why_drop(o) -> str | None:
        p = pos(o)
        if any(near(p, q) for q in rest):
            return "duplicate of a line part"
        if p[0] == "Pusher" and abs(p[1] - 212) < 1:
            return "stand-in for ② pivot arm"
        if p[0] == "Emitter" and p[1] < 232 and "pallet" not in " ".join(io_names(o)).lower():
            return "stand-in cell emitter (cells come from ②)"
        if p[0] in ("DiffusePhotoelectricSensor", "VisionSensor", "Bracket", "MetalCorner") and any(
                q[0] in ("DiffusePhotoelectricSensor", "VisionSensor", "Bracket", "MetalCorner")
                and abs(p[1] - q[1]) <= 4 and abs(p[3] - q[3]) <= 4 for q in rest):
            return "same spot as a ② sensor"
        return None

    added, dropped = [], []
    for o in three.findall("Object"):
        reason = why_drop(o)
        (dropped.append((o, reason)) if reason else added.append(o))

    at = list(line).index(line.find("Instructor"))
    used: dict[str, set[int]] = {}
    for e in line.iter():
        if e.tag in IO_TAGS and e.get("Address") is not None:
            used.setdefault(e.tag, set()).add(int(e.get("Address")))
    for o in added:
        for e in o.iter():
            if e.tag in IO_TAGS and e.get("Address") is not None:
                n = max(used.setdefault(e.tag, set()), default=-1) + 1
                e.set("Address", str(n))
                used[e.tag].add(n)
        line.insert(at, o)
        at += 1

    # 3. Modbus ports: keep ①② ports in place, drop old ③ ports, append three-lane ports
    ports = packout_ports()
    tkeys = driver_keys(three)
    added_points = {e.get("Key") for o in added for e in o.iter() if e.tag in IO_TAGS}
    # line names win: pil2ya's scene holds some ② points under ②'s keys with other names
    point_name = {e.get("Key"): e.get("Name") for root in (three, line) for e in root.iter() if e.tag in IO_TAGS}
    # Run/Pause/Reset are driver keys (no scene object): keep them, last on the coils
    control = list(zip(keys["BitInput"][-3:], devs["BitInput"][-3:]))
    keys["BitInput"], devs["BitInput"] = keys["BitInput"][:-3], devs["BitInput"][:-3]
    new = {k: [(key, dev) for key, dev in zip(keys[k], devs[k]) if key and key not in removed_points]
           for k in KINDS}
    unwired = []
    for k in KINDS:
        table = ports[PORT_GROUP[k]]
        for i, key in enumerate(tkeys[k]):
            if key not in added_points:
                continue
            dev = team_device(table[i] if i < len(table) else None)
            if dev:
                new[k].append((key, dev))
            else:
                unwired.append(point_name.get(key))
    new["BitInput"] += control
    for k in KINDS:
        seen = [d for _, d in new[k]]
        dup = {d for d in seen if seen.count(d) > 1}
        if dup:
            raise SystemExit(f"{k}: device used twice {sorted(dup)}")

    # The team wired these formerly forced belts to the common run bit, in this port order.
    belt_names = ["Belt Conveyor (4m) 10", "Curved Belt Conveyor 0 CW", "Curved Belt Conveyor 1 CW",
                  *(f"Belt Conveyor (2m) {n}" for n in (5, *range(7, 17)))]
    belts = {e.get("Name"): e for e in line.iter("BinaryOutput") if e.get("Name") in belt_names}
    for name in belt_names:
        belt = belts[name]
        belt.set("UseForcedValue", "False")
        new["BitOutput"].append((belt.get("Key"), "M2000"))
    for key, name, word in add_sensors(line):
        point_name[key] = name
        new["NumericInput"].append((key, word))

    mb = line.find("Drivers/ModbusTCPClient")
    for c in list(mb):
        if re.fullmatch(r"(BitInput|BitOutput|NumericInput|NumericOutput)\d+", c.tag) or c.tag == "PointIOCount":
            mb.remove(c)
    count = ET.Element("PointIOCount", BitInputCount=str(len(new["BitInput"])),
                       BitOutputCount=str(len(new["BitOutput"])), FloatInputCount="0", FloatOutputCount="0",
                       IntInputCount="0", IntOutputCount="0", NumericInputCount=str(len(new["NumericInput"])),
                       NumericOutputCount=str(len(new["NumericOutput"])))
    mb.insert(0, count)
    props = mb.find("Properties")
    at = list(mb).index(props) if props is not None else len(mb)
    for k in KINDS:
        for n, (key, _) in enumerate(new[k]):
            mb.insert(at, ET.Element(f"{k}{n}", PointIOKey=key))
            at += 1

    desc = line.find("Description")
    desc.set("Data", "2A line, pil2ya three-lane packout (factoryio/tools/swap_packout_3line.py)")
    ET.indent(line, space="  ")
    with open(a.output, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(ET.tostring(line, encoding="unicode") + "\n")

    rows = [{"kind": k, "index": n, "role": "role1" if k == "BitOutput" and dev == "M2000" else "",
             "name": point_name.get(key, ""), "device": dev}
            for k in KINDS for n, (key, dev) in enumerate(new[k])]
    rows[len(new["BitInput"]) - 3]["name"] = "Running"
    with open(a.output.with_suffix(".io.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "index", "role", "name", "device"])
        w.writeheader()
        w.writerows(rows)
    if not a.output_config.exists():
        a.output_config.write_text(a.config.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    update_config(rows, a.output_config)

    print(f"{a.output.name}: removed {len(removed)} old packout objects, added {len(added)} three-lane objects")
    for o, why in dropped:
        print(f"  not taken: {pos(o)[0]} {pos(o)[1:]} {io_names(o)[:1]} - {why}")
    print("  ports:", {k: len(v) for k, v in new.items()}, "| three-lane points not wired:", unwired)
    print(f"  {a.output_config.name}: [fio] lists written")


if __name__ == "__main__":
    main()
