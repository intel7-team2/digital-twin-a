"""Serve the three-lane scene with independent robot feedback and Grab ordering."""
from dataclasses import dataclass
import json
import struct
from threading import Thread
import time

from packout_io_mapping import FOLDER, mapped_ports, scene_layout
from packout_ladder_bridge import ModbusBridge

SCENE = FOLDER.parents[1] / "factoryio" / "scenes" / "pil2ya_packout_3line.factoryio"
MANIFEST = FOLDER / "ports_3line.json"


@dataclass(frozen=True)
class Lane:
    feedback: int
    command: int
    grab: int
    ready: str
    arm: str


@dataclass
class Robot:
    hold: tuple = (0, 0, 0)
    ready: bool = False
    armed: bool = False
    grab: int | None = None
    grab_at: float = 0
    sent_z: int | None = None


def parallel_ports(defaults):
    tags, counts = scene_layout(SCENE)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assignments = {}
    lanes = []
    if manifest["scene"] != SCENE.name or len(manifest["lanes"]) != 2:
        raise ValueError("3라인 씬과 포트표가 일치하지 않습니다.")
    for plan in manifest["lanes"].values():
        for kind in defaults:
            for port, entry in plan[kind].items():
                key = f"{kind}:{port}"
                if tags.get(key) != entry["tag"] or key in assignments:
                    raise ValueError(f"3라인 씬과 포트표의 태그가 다릅니다. · {key}")
                assignments[key] = entry
        grab = next(int(port) for port, entry in plan["input"].items() if entry["tag"].endswith("(Grab)"))
        feedback = min(map(int, plan["holding"]))
        command = min(map(int, plan["register"]))
        lanes.append(Lane(feedback, command, grab, plan["xyz_ready"], plan["xyz_arm"]))
    return mapped_ports(defaults, assignments, counts), tuple(lanes)


def parallel_handler(base, defaults, assignments, first_lane, settle_seconds):
    parallel_defaults, extra_lanes = parallel_ports(defaults)
    ports = mapped_ports(parallel_defaults, assignments)
    lanes = (first_lane, *extra_lanes)
    actuator_devices = tuple(device for device in ports["input"] if device)
    controls = tuple(lane.arm for lane in lanes)
    commands = tuple(device for device in ports["register"] if device)
    assigned = [device for group in ports.values() for device in group if device]
    assigned.extend((*controls, *(lane.ready for lane in lanes)))
    if len(set(assigned)) != len(assigned):
        raise ValueError("병렬 포트 또는 XYZ 상태 주소가 겹칩니다.")
    readers = (*actuator_devices, *controls, *commands[3:], *commands[:3])

    class ParallelBridge(base):
        input_devices = ports["coil"]
        output_devices = ports["input"]
        numeric_devices = ports["holding"]
        actuator_devices = tuple(device for device in ports["input"] if device)
        snapshot_devices = readers
        startup_controls = tuple(lane.ready for lane in lanes) + controls + tuple(
            ports["register"][lane.command + 3] for lane in lanes
        )

        def handle(self):
            self.robots = [Robot() for lane in lanes]
            try:
                super().handle()
            finally:
                self.server.mx.write([lane.ready for lane in extra_lanes], [0] * len(extra_lanes))

        def write_pending_position(self):
            with self.poll_lock:
                pending = self.pending_position
                self.pending_position = None
            if pending is not None:
                devices, values = pending
                started = time.monotonic()
                self.server.mx.write(devices, values)
                self.trace_mx("write_xyz", started, values)

        def write_inputs(self, mapping, cache, start, values):
            if mapping is not self.numeric_devices:
                return super().write_inputs(mapping, cache, start, values)

            changed = {
                index: value for index, value in enumerate(values, start)
                if mapping[index] is not None and cache[index] != value
            }
            if self.poll_thread is None:
                ModbusBridge.write_inputs(self, mapping, cache, start, values)
                if changed:
                    self.snapshot = None
            else:
                position_indices = [
                    i for lane, robot in zip(lanes, self.robots, strict=True) if robot.ready
                    for i in range(lane.feedback, lane.feedback + 3)
                ]
                position_changed = any(i in changed for i in position_indices)
                ordinary = {i: changed[i] for i in changed.keys() - set(position_indices)}
                if position_changed:
                    for i in position_indices:
                        if i in changed:
                            cache[i] = changed[i]
                    with self.poll_lock:
                        self.pending_position = (
                            tuple(mapping[i] for i in position_indices), tuple(cache[i] for i in position_indices),
                        )
                    self.position_available.set()
                if ordinary:
                    with self.poll_lock:
                        self.output_generation += 1
                        self.latest_outputs = None
                    self.snapshot = None
                    self.server.mx.write([mapping[i] for i in ordinary], list(ordinary.values()))
                    for i, value in ordinary.items():
                        cache[i] = value

            self.position_seen.update(range(start, start + len(values)))
            newly_ready = []
            for lane, robot in zip(lanes, self.robots, strict=True):
                indexes = range(lane.feedback, lane.feedback + 3)
                if not robot.ready and self.position_seen.issuperset(indexes):
                    robot.ready = True
                    robot.hold = tuple(cache[i] for i in indexes)
                    newly_ready.append(lane.ready)
            if newly_ready:
                self.server.mx.write(newly_ready, [1] * len(newly_ready))
                print("XYZ feedback ready:", ", ".join(newly_ready), flush=True)
            if (newly_ready and self.poll_thread is None and self.server.background_mx
                    and self.server.mx.batch_reads and self.server.mx.batch_writes):
                self.poll_thread = Thread(target=self.poll_mx, daemon=True)
                self.poll_thread.start()
                if self.server.mx_reader is not None:
                    self.position_thread = Thread(target=self.poll_position_writes, daemon=True)
                    self.position_thread.start()

        def dispatch(self, message):
            if message[0] != 4:
                return super().dispatch(message)
            if len(message) != 5:
                return bytes((0x84, 3))
            start, count = struct.unpack_from(">HH", message, 1)
            end = start + count
            registers = ports["register"]
            if not count or end > len(registers):
                return bytes((0x84, 2))
            run = self.digital[0] and not (self.digital[1] or self.digital[2])
            xyz_ports = {i for lane in lanes for i in range(lane.command, lane.command + 3)}
            requested = [registers[i] for i in range(start, end) if i not in xyz_ports and registers[i]]
            for lane, robot in zip(lanes, self.robots, strict=True):
                if robot.ready and start < lane.command + 3 and end > lane.command:
                    requested.extend((lane.arm, self.output_devices[lane.grab], *registers[lane.command:lane.command+3]))
            sample = dict(zip(requested, self.read_actuator_snapshot("analog", requested), strict=True)) if run and requested else {}
            values = [0] * len(registers)
            speed_ports = {lane.command + 3 for lane in lanes}
            for i in range(start, end):
                if i not in xyz_ports:
                    value = sample.get(registers[i], 0)
                    values[i] = value & 0xFFFF if i not in speed_ports or -1000 <= value <= 1000 else 0
            for lane, robot in zip(lanes, self.robots, strict=True):
                if start >= lane.command + 3 or end <= lane.command:
                    continue
                target_addresses = registers[lane.command:lane.command+3]
                if sample.get(lane.arm):
                    target = tuple(sample[address] for address in target_addresses)
                    permitted = all(0 <= value <= 1000 for value in target)
                else:
                    permitted = False
                if permitted:
                    grab = int(bool(sample[self.output_devices[lane.grab]]))
                    if robot.sent_z is not None and target[2] < robot.sent_z and (
                        robot.grab != grab or time.monotonic() - robot.grab_at < settle_seconds
                    ):
                        target = (*target[:2], robot.sent_z)
                    robot.hold = target
                elif robot.armed:
                    robot.hold = tuple(self.numeric[lane.feedback:lane.feedback+3])
                robot.armed = permitted
                values[lane.command:lane.command+3] = robot.hold
            return bytes((4, count * 2)) + struct.pack(f">{count}H", *values[start:end])

        def response_sent(self, request, response, received_at):
            super().response_sent(request, response, received_at)
            function = request[0]
            if response[0] != function or function not in (2, 4):
                return
            start, count = struct.unpack_from(">HH", request, 1)
            for number, (lane, robot) in enumerate(zip(lanes, self.robots, strict=True), 1):
                if function == 2 and start <= lane.grab < start + count:
                    bit = lane.grab - start
                    grab = (response[2 + bit // 8] >> (bit % 8)) & 1
                    if grab != robot.grab:
                        robot.grab, robot.grab_at = grab, time.monotonic()
                    if self.server.trace and number > 1:
                        self.record_motion(f"L{number} Grab", grab, received_at)
                elif function == 4 and start <= lane.command + 2 < start + count:
                    robot.sent_z = struct.unpack_from(">H", response, 2 + 2 * (lane.command + 2 - start))[0]

    return ParallelBridge
