"""Analog Pick & Place 2 bridge. The ladder owns all motion sequencing."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from queue import Empty, Full, Queue
import struct
import sys
import tempfile
import time
from threading import Event, Lock, Thread

import packout_ladder_bridge as base
from packout_io_mapping import SCENE, load_assignments, mapped_ports, scene_layout

# Provisional solo-test map, within the team's ② and ③ allocations.
# The bridge writes only the inputs below. The ladder owns all outputs.
INPUTS = {
    "Run": "M2501", "Pause": "M2502", "Reset": "M2503",
    "Diffuse Sensor 4": "M2510",
    "Pusher 1 (Front Limit)": "M2511", "Pusher 1 (Back Limit)": "M2512",
    "Retroreflective Sensor 0": "M2710", "Retroreflective Sensor 4": "M2711",
    "Before Turntable1 Sensor": "M2722",  # 0 when a pallet blocks the beam.
    "Cell Mid Sensor": "M2723",  # Coil 9. Forward the raw sensor state.
    "Pick & Place 2 (Box Detected)": "M2714",
    "Turntable 2 (Limit 0)": "M2715", "Turntable 2 (Limit 90)": "M2716",
    "Turntable 2 (Front Limit)": "M2717", "Turntable 2 (Back Limit)": "M2718",
    "Right Positioner 0 (Limit)": "M2719", "Right Positioner 0 (Clamped)": "M2720",
}
OUTPUTS = {
    "Emitter 0 (Emit)": "M2550", "Belt Conveyor (6m) 7": "M2551", "Pusher 1": "M2552",
    "Unused input 3": None, "Emitter 3 (Emit)": "M2751",  # cell conv1 uses Input Reg 3.
    "Roller Conveyor (4m) 3": "M2752", "Roller Conveyor (6m) 2": "M2753",
    "Roller Stop 0": "M2768",
    "remover conv stop1": "M2769", "Unused input 9": None, "Unused input 10": None,
    "Unused input 11": None, "Unused input 12": None,
    "Pick & Place 2 (Grab)": "M2760", "Turntable 2 Turn": "M2761",
    "Turntable 2 Roll (+)": "M2762", "Turntable 2 Roll (-)": "M2763",
    "Roller Conveyor (4m) 2": "M2764", "Remover 0 (Remove)": "M2765",
    "Right Positioner 0 (Raise)": "M2766", "Right Positioner 0 (Clamp)": "M2767",
}

NUMERIC_DEVICES = ("D2030", "D2060", "D2061", "D2062")
TARGET_DEVICES = ("D2063", "D2064", "D2065")
CONVEYOR_SPEED_DEVICE = "D2066"
CONVEYOR_SPEED_REGISTER = len(TARGET_DEVICES)
READY = "M2721"
ARM = "M2781"
GRAB_PORT = 13
GRAB_DEVICE = "M2760"
GRAB_SETTLE_SECONDS = 0.050
CLAMP_TRACE_DEVICES = ("M2522", "M2523", "M2529", "M2530", "M2767")
CLAMP_TRACE_COILS = {
    0: "FIO Run", 1: "FIO Pause", 2: "FIO Reset",
    6: "FIO cell ref sensor1 (M2710)", 16: "FIO Clamped (M2720)",
}
CLAMP_OUTPUT_PORT = 20
DEFAULT_PORTS = {
    "coil": tuple(INPUTS.values()),
    "input": tuple(OUTPUTS.values()),
    "holding": NUMERIC_DEVICES,
    "register": (*TARGET_DEVICES, CONVEYOR_SPEED_DEVICE),
}


def write_trace(queue, folder):
    with (folder / "cellect-motion-trace.log").open("w", encoding="utf-8") as motion, (
        folder / "cellect-modbus-poll.log"
    ).open("w", encoding="utf-8") as polls:
        files = {"motion": motion, "poll": polls}
        while True:
            item = queue.get()
            while item is not None:
                kind, line = item
                files[kind].write(line)
                try:
                    item = queue.get_nowait()
                except Empty:
                    break
            motion.flush()
            polls.flush()
            if item is None:
                return


class AnalogBridge(base.ModbusBridge):
    input_devices = tuple(INPUTS.values())
    output_devices = tuple(OUTPUTS.values())
    numeric_devices = NUMERIC_DEVICES
    extra_registers = ()
    actuator_devices = tuple(device for device in output_devices if device)
    snapshot_devices = (*actuator_devices, ARM, CONVEYOR_SPEED_DEVICE, *TARGET_DEVICES)

    def write_pending_position(self):
        with self.poll_lock:
            pending = self.pending_position
            self.pending_position = None
        if pending is not None:
            started = time.monotonic()
            self.server.mx.write(NUMERIC_DEVICES[1:], pending)
            self.trace_mx("write_xyz", started, tuple(pending))

    def poll_position_writes(self):
        try:
            while not self.poll_stop.is_set():
                self.position_available.wait(0.1)
                self.position_available.clear()
                if not self.poll_stop.is_set():
                    self.write_pending_position()
        except (OSError, RuntimeError) as error:
            self.poll_error = error
            self.poll_stop.set()

    def poll_mx(self):
        addresses = self.snapshot_devices
        reader = self.server.mx_reader or self.server.mx
        while not self.poll_stop.is_set():
            with self.poll_lock:
                generation = self.output_generation
            try:
                if self.server.mx_reader is None:
                    self.write_pending_position()
                if self.poll_stop.is_set():
                    return
                started = time.monotonic()
                values = reader.read(addresses)
                completed = time.monotonic()
                self.trace_mx("read_outputs", started, tuple(values[-3:]), completed)
                sample = dict(zip(addresses, values, strict=True))
                with self.poll_lock:
                    if generation == self.output_generation:
                        self.latest_outputs = (completed, sample)
                self.trace_clamp_plc(sample, completed)
            except (OSError, RuntimeError) as error:
                self.poll_error = error
                self.poll_stop.set()
                return
            self.poll_stop.wait(0.005)

    def trace_mx(self, operation, started, values, completed=None):
        if self.server.trace:
            completed = time.monotonic() if completed is None else completed
            elapsed_ms = (completed - started) * 1000
            self.queue_trace("poll", f"{completed:.6f} MX={operation} elapsed_ms={elapsed_ms:.2f} xyz={values}\n")

    def read_actuator_snapshot(self, request_type, devices):
        if self.poll_thread is not None:
            if self.poll_error is not None:
                raise RuntimeError(f"Background MX exchange failed: {self.poll_error}")
            sample = self.latest_outputs
            if sample is not None and time.monotonic() - sample[0] <= 0.120:
                return [sample[1][device] for device in devices]
        # Reuse a fresh snapshot only for the complementary Modbus read.
        if self.snapshot is not None:
            kind, captured, values = self.snapshot
            self.snapshot = None
            if kind != request_type and time.monotonic() - captured <= 0.050:
                return [values[device] for device in devices]
        if not self.server.mx.batch_reads:
            return self.server.mx.read(devices)
        addresses = self.snapshot_devices
        results = self.server.mx.read(addresses)
        self.snapshot = (request_type, time.monotonic(), dict(zip(addresses, results, strict=True)))
        self.trace_clamp_plc(self.snapshot[2], self.snapshot[1])
        return [self.snapshot[2][device] for device in devices]

    def clear_connection(self):
        self.stop_polling()

    def read_digital_outputs(self, devices):
        return self.read_actuator_snapshot("digital", devices)

    def handle(self):
        self.last_motion_sample = {}
        self.last_clamp_plc_sample = {}
        self.sent_grab = None
        self.grab_sent_at = 0.0
        self.sent_z = None
        self.snapshot = None
        self.last_request_at = {}
        self.position_seen = set()
        self.latest_outputs = None
        self.output_generation = 0
        self.pending_position = None
        self.poll_lock = Lock()
        self.poll_stop = Event()
        self.poll_error = None
        self.poll_thread = None
        self.position_thread = None
        self.position_available = Event()
        self.ready = False
        self.hold = None
        self.armed = False
        try:
            super().handle()
        finally:
            self.server.mx.write([READY], [0])

    def stop_polling(self):
        if self.poll_thread is not None:
            self.poll_stop.set()
            self.position_available.set()
            self.poll_thread.join()
            self.poll_thread = None
        if self.position_thread is not None:
            self.position_thread.join()
            self.position_thread = None

    def write_inputs(self, mapping, cache, start, values):
        if (self.poll_thread is not None and mapping is self.numeric_devices
                and start <= 1 and start + len(values) >= 4
                and (start == 1 or cache[0] == values[0])):
            changed = list(values[1 - start:4 - start])
            if changed != cache[1:4]:
                with self.poll_lock:
                    self.pending_position = changed
                self.position_available.set()
                cache[1:4] = changed
            if start + len(values) > 4:
                self.write_inputs(mapping, cache, 4, values[4 - start:])
            return
        if any(mapping[index] is not None and cache[index] != value
               for index, value in enumerate(values, start)):
            self.snapshot = None
            if self.poll_thread is not None:
                with self.poll_lock:
                    self.output_generation += 1
                    self.latest_outputs = None
        super().write_inputs(mapping, cache, start, values)
        if mapping is self.numeric_devices:
            self.position_seen.update(range(max(1, start), min(4, start + len(values))))
            if len(self.position_seen) == 3 and not self.ready:
                self.server.mx.write([READY], [1])
                self.ready = True
                self.hold = list(self.numeric[1:4])
                print(f"XYZ feedback ready: {self.hold}", flush=True)
                if self.server.background_mx and self.server.mx.batch_reads and self.server.mx.batch_writes:
                    self.poll_thread = Thread(target=self.poll_mx, daemon=True)
                    self.poll_thread.start()
                    if self.server.mx_reader is not None:
                        self.position_thread = Thread(target=self.poll_position_writes, daemon=True)
                        self.position_thread.start()

    def response_sent(self, request, response, received_at):
        function = request[0]
        if response[0] != function:
            return
        start, count = struct.unpack_from(">HH", request, 1)
        grab = None
        if function == 2 and start <= GRAB_PORT < start + count:
            bit = GRAB_PORT - start
            grab = (response[2 + bit // 8] >> (bit % 8)) & 1
            if grab != self.sent_grab:
                self.sent_grab = grab
                self.grab_sent_at = time.monotonic()
        elif function == 4 and start <= 2 < start + count:
            self.sent_z = struct.unpack_from(">H", response, 2 + 2 * (2 - start))[0]

        if not self.server.trace:
            return
        if function in (5, 15):
            for index, label in CLAMP_TRACE_COILS.items():
                if function == 5 and index == start:
                    self.record_motion(label, int(count != 0), received_at)
                elif function == 15 and start <= index < start + count:
                    bit = index - start
                    self.record_motion(label, (request[6 + bit // 8] >> (bit % 8)) & 1, received_at)
        elif function == 2 and start <= CLAMP_OUTPUT_PORT < start + count:
            bit = CLAMP_OUTPUT_PORT - start
            self.record_motion("FIO Clamp output (Input 20)", (response[2 + bit // 8] >> (bit % 8)) & 1, received_at)
        if function in (2, 4, 15, 16):
            previous = self.last_request_at.get(function)
            self.last_request_at[function] = received_at
            gap_ms = (received_at - previous) * 1000 if previous is not None else 0
            elapsed_ms = (time.monotonic() - received_at) * 1000
            self.queue_trace("poll", f"{received_at:.6f} FC={function} gap_ms={gap_ms:.2f} request_ms={elapsed_ms:.2f}\n")
        if grab is not None:
            self.record_motion("Grab", grab, received_at)
        elif function == 4:
            for index in range(start, start + count):
                offset = 2 + 2 * (index - start)
                if index == CONVEYOR_SPEED_REGISTER:
                    self.record_motion("cell conv1 speed", struct.unpack_from(">h", response, offset)[0], received_at)
                elif index < CONVEYOR_SPEED_REGISTER:
                    self.record_motion(f"{'XYZ'[index]} target", struct.unpack_from(">H", response, offset)[0], received_at)
        elif function in (6, 16):
            feedback_end = start + (1 if function == 6 else count)
            for index in range(max(1, start), min(4, feedback_end)):
                self.record_motion(f"{'XYZ'[index - 1]} position", self.numeric[index], received_at)

    def trace_clamp_plc(self, sample, observed_at):
        if not self.server.trace:
            return
        for device in CLAMP_TRACE_DEVICES:
            if device not in sample:
                continue
            value = sample[device]
            if self.last_clamp_plc_sample.get(device) != value:
                self.last_clamp_plc_sample[device] = value
                self.queue_trace("motion", f"{observed_at:.6f} PLC {device}={value}\n")

    def record_motion(self, name, value, received_at):
        if self.last_motion_sample.get(name) == value:
            return
        self.last_motion_sample[name] = value
        sent_at = time.monotonic()
        elapsed_ms = (sent_at - received_at) * 1000
        self.queue_trace("motion", f"{sent_at:.6f} {name}={value} request_ms={elapsed_ms:.2f}\n")

    def queue_trace(self, kind, line):
        try:
            self.server.trace_queue.put_nowait((kind, line))
        except Full:
            pass

    def dispatch(self, message):
        if message[0] != 4:
            return super().dispatch(message)
        if len(message) != 5:
            return bytes((0x84, 3))
        start, count = struct.unpack_from(">HH", message, 1)
        extra_start = CONVEYOR_SPEED_REGISTER + 1
        register_count = extra_start + len(self.extra_registers)
        if not 1 <= count <= register_count or start + count > register_count:
            return bytes((0x84, 2))
        run = self.digital[0] and not (self.digital[1] or self.digital[2])
        reads_robot = start < CONVEYOR_SPEED_REGISTER
        reads_speed = start <= CONVEYOR_SPEED_REGISTER < start + count
        robot_devices = (ARM, GRAB_DEVICE, *TARGET_DEVICES) if run and self.ready and reads_robot else ()
        speed_devices = (CONVEYOR_SPEED_DEVICE,) if run and reads_speed else ()
        extra_lo = max(0, start - extra_start)
        extra_hi = max(0, start + count - extra_start)
        extra_ports = self.extra_registers[extra_lo:extra_hi]
        devices = robot_devices + speed_devices + tuple(device for device in extra_ports if run and device)
        sample = self.read_actuator_snapshot("analog", devices) if devices else []
        if reads_robot:
            self.update_robot_targets(sample[:len(robot_devices)])
        speed = sample[len(robot_devices)] if speed_devices else 0
        if not -1000 <= speed <= 1000:
            speed = 0
        values = list((*(self.hold or [0, 0, 0]), speed & 0xFFFF)[start:start + count])
        extra_values = iter(sample[len(robot_devices) + len(speed_devices):])
        values.extend(next(extra_values) & 0xFFFF if run and device else 0 for device in extra_ports)
        return bytes((4, 2 * count)) + struct.pack(">" + "H" * count, *values)

    def update_robot_targets(self, sample):
        if sample:
            enabled, grab, *targets = sample
            if enabled and all(0 <= value <= 1000 for value in targets):
                # Smaller Z targets raise the head. Wait for the requested Grab state to be sent.
                if self.sent_z is not None and targets[2] < self.sent_z and (
                    self.sent_grab != int(bool(grab))
                    or time.monotonic() - self.grab_sent_at < GRAB_SETTLE_SECONDS
                ):
                    targets[2] = self.sent_z
                self.hold = targets
                self.armed = True
                return
        if self.armed and self.ready:
            self.hold = list(self.numeric[1:4])
        self.armed = False


def configured_bridge(assignments, scene_counts=None, trace=False):
    ports = mapped_ports(DEFAULT_PORTS, assignments, scene_counts)
    extra_trace_devices = tuple(device for device in CLAMP_TRACE_DEVICES if trace and device not in ports["input"])

    class ConfiguredBridge(AnalogBridge):
        input_devices = ports["coil"]
        output_devices = ports["input"]
        numeric_devices = ports["holding"]
        extra_registers = ports["register"][len(DEFAULT_PORTS["register"]):]
        actuator_devices = tuple(device for device in ports["input"] if device)
        snapshot_devices = (*actuator_devices, *(device for device in extra_registers if device),
                            *extra_trace_devices, ARM, CONVEYOR_SPEED_DEVICE, *TARGET_DEVICES)

    return ConfiguredBridge


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", type=int, default=1)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--parallel", action="store_true", help="Use the three-lane scene and PLC map")
    parser.add_argument("--dual-mx", action="store_true", help="Use separate MX connections for background reads and writes")
    parser.add_argument("--sync-mx", action="store_true", help="Use synchronous MX exchange for comparison")
    parser.add_argument('--stop-on-stdin', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.dual_mx and args.sync_mx:
        parser.error("--dual-mx requires background MX exchange")
    if args.parallel:
        from packout_parallel_bridge import Lane, SCENE as PARALLEL_SCENE, parallel_handler

    scene = PARALLEL_SCENE if args.parallel else SCENE
    if not scene.is_file():
        parser.exit(1, f"Scene file missing: {scene}\n")
    print(f"Scene: {scene}", flush=True)
    try:
        _, scene_counts = scene_layout(scene)
        if args.parallel:
            handler = parallel_handler(AnalogBridge, DEFAULT_PORTS, load_assignments(),
                                       Lane(1, 0, GRAB_PORT, READY, ARM), GRAB_SETTLE_SECONDS)
        else:
            handler = configured_bridge(load_assignments(), scene_counts, trace=args.trace)
        with ExitStack() as stack:
            mx = stack.enter_context(base.MxStation(args.station))
            reader = stack.enter_context(base.MxStation(args.station)) if args.dual_mx else None
            server = stack.enter_context(base.LocalServer(("127.0.0.1", 502), handler))
            server.mx, server.trace = mx, args.trace
            server.mx_reader = reader
            print(f"MX read/write sessions: {2 if reader else 1}", flush=True)
            server.background_mx = not args.sync_mx
            if args.trace:
                server.trace_queue = Queue(maxsize=4096)
                writer = Thread(target=write_trace, args=(server.trace_queue, Path(tempfile.gettempdir())), daemon=True)
                writer.start()
            inputs = [device for device in (*handler.input_devices, *handler.numeric_devices) if device]
            inputs.extend(handler.startup_controls if args.parallel else (READY, ARM, CONVEYOR_SPEED_DEVICE))
            mx.write(inputs, [0] * len(inputs))
            print(f"MX station {args.station} connected. Listening on 127.0.0.1:502.", flush=True)
            if args.stop_on_stdin:
                def stop_on_input():
                    sys.stdin.readline()
                    server.stop_requested.set()
                    server.shutdown()

                Thread(target=stop_on_input, daemon=True).start()
            try:
                server.serve_forever()
            finally:
                if args.trace:
                    try:
                        server.trace_queue.put(None, timeout=0.25)
                    except Full:
                        pass
                    writer.join(timeout=1)
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
