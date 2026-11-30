"""B4: MC 3E server for the HMI, the write allow-list and the command desk."""
import json
import struct
import time
import unittest
import urllib.error
import urllib.request

from bridge import settings
from bridge.app import Bridge
from bridge.devices import Device
from bridge.hmi import DONE, REASON_CODES, REJECTED
from bridge.mc_proto import (ERR_DEVICE, ERR_NOT_SUPPORTED, ERR_STALE, ERR_WRITE_REFUSED, McClient, McError,
                             encode_device, handle, pack_nibbles, unpack_nibbles)
from bridge.tests.test_e2e import NC_ESTOP, NC_STOP, ROOT, RUNNING, FakeFactoryIO, free_port, wait_until


class DictModel:
    def __init__(self):
        self.mem: dict[Device, int] = {}

    def read(self, device, count, bit_units):
        if device.is_bit and not bit_units:
            bits = [self.mem.get(device.offset(i), 0) for i in range(count * 16)]
            return [sum(b << j for j, b in enumerate(bits[16 * w:16 * w + 16])) for w in range(count)]
        return [self.mem.get(device.offset(i), 0) for i in range(count)]

    def write(self, device, values, bit_units):
        if device.is_bit and not bit_units:
            values = [(w >> j) & 1 for w in values for j in range(16)]
        for i, v in enumerate(values):
            self.mem[device.offset(i)] = v


class ProtocolTest(unittest.TestCase):
    def test_nibbles(self):
        self.assertEqual(pack_nibbles([1, 0, 1]), b"\x10\x10")
        self.assertEqual(unpack_nibbles(b"\x11\x01", 4), [1, 1, 0, 1])

    def test_device_encoding(self):
        self.assertEqual(encode_device(Device("D", 2200)), b"\x98\x08\x00\xA8")
        self.assertEqual(encode_device(Device("M", 0x12345)), b"\x45\x23\x01\x90")

    def test_batch_and_random(self):
        m = DictModel()
        m.mem[Device("D", 10)] = 0x1234
        m.mem[Device("D", 11)] = 0x0001
        m.mem[Device("M", 3)] = 1
        dev = encode_device(Device("D", 10))
        self.assertEqual(handle(m, 0x0401, 0x0000, dev + struct.pack("<H", 2)), b"\x34\x12\x01\x00")
        self.assertEqual(handle(m, 0x0401, 0x0001, encode_device(Device("M", 2)) + struct.pack("<H", 3)), b"\x01\x00")
        self.assertEqual(handle(m, 0x0401, 0x0000, encode_device(Device("M", 0)) + struct.pack("<H", 1)), b"\x08\x00")
        handle(m, 0x1401, 0x0001, encode_device(Device("M", 5)) + struct.pack("<H", 2) + b"\x11")
        self.assertEqual((m.mem[Device("M", 5)], m.mem[Device("M", 6)]), (1, 1))
        out = handle(m, 0x0403, 0x0000, b"\x01\x01" + encode_device(Device("D", 10)) + encode_device(Device("D", 10)))
        self.assertEqual(struct.unpack("<HI", out), (0x1234, 0x00011234))
        handle(m, 0x1402, 0x0001, b"\x01" + encode_device(Device("M", 9)) + b"\x01")
        self.assertEqual(m.mem[Device("M", 9)], 1)
        with self.assertRaises(McError) as e:
            handle(m, 0x0619, 0x0000, b"")
        self.assertEqual(e.exception.code, ERR_NOT_SUPPORTED)
        with self.assertRaises(McError) as e:
            handle(m, 0x0401, 0x0000, b"\x00\x00\x00\x77\x01\x00")
        self.assertEqual(e.exception.code, ERR_DEVICE)


class HmiEndToEndTest(unittest.TestCase):
    """WinGP's view: MC client -> bridge (MC server) -> simulated line_v0 PLC, Factory I/O faked."""

    def setUp(self):
        cfg = settings.load(ROOT / "bridge" / "config" / "line_v0.toml")
        sim_port = free_port()
        cfg["sim"]["port"] = cfg["plc"]["modbus"]["port"] = sim_port
        cfg["fio"]["port"] = self.fio_port = free_port()
        cfg["live"]["port"] = self.live_port = free_port()
        cfg["hmi"]["port"] = self.mc_port = free_port()
        cfg["hmi"]["audit_path"] = None
        cfg["hmi"]["confirm_s"] = 2.0
        self.bridge = Bridge(cfg)
        self.bridge.start()
        self.fio = FakeFactoryIO(self.fio_port)
        self.fio.coils[NC_STOP] = self.fio.coils[NC_ESTOP] = 1
        self.fio.start()
        self.fio.coils[RUNNING] = 1
        self.assertTrue(wait_until(lambda: self.bridge.engine.value("line_running") is True, timeout=4))
        self.mc = McClient("127.0.0.1", self.mc_port)

    def tearDown(self):
        self.mc.close()
        self.fio.stop()
        self.bridge.stop()

    def status(self):
        return self.mc.read_words("D2290", 8)

    def wait_status(self, seq, timeout=4):
        ok = wait_until(lambda: self.status()[2] == seq and self.status()[0] in (DONE, REJECTED, 5), timeout)
        self.assertTrue(ok, f"command {seq} did not finish: {self.status()}")
        return self.status()

    def test_reads_stop_start_and_refusals(self):
        self.assertEqual(self.mc.read_bits("M2300", 1), [1], "run latch visible to the HMI")
        self.assertTrue(wait_until(lambda: self.mc.read_words("D2201", 1) == [3800]))
        self.assertEqual(self.status()[4] & 0b11, 0b11, "link bits: PLC online, data good")

        # STOP button: momentary 1 then 0
        self.mc.write_bits("M2261", [1])
        self.mc.write_bits("M2261", [0])
        st = self.wait_status(1)
        self.assertEqual((st[0], st[1], st[3]), (DONE, 0, 2))
        self.assertEqual(self.mc.read_bits("M2300", 1), [0])

        # RESET is refused while running only; here the line is stopped, START brings it back
        self.mc.random_write_bits({"M2260": 1})
        self.mc.random_write_bits({"M2260": 0})
        st = self.wait_status(2)
        self.assertEqual((st[0], st[3]), (DONE, 1))
        self.assertEqual(self.mc.read_bits("M2300", 1), [1])

        # START while running: done, reason ALREADY, nothing sent
        self.mc.write_bits("M2260", [1])
        self.mc.write_bits("M2260", [0])
        st = self.wait_status(3)
        self.assertEqual((st[0], st[1]), (DONE, REASON_CODES["ALREADY"]))

        # E-stop pressed in the field: START is rejected by the bridge interlock
        self.fio.coils[NC_ESTOP] = 0
        self.assertTrue(wait_until(lambda: self.mc.read_bits("M2300", 1) == [0]))
        self.mc.write_bits("M2260", [1])
        self.mc.write_bits("M2260", [0])
        st = self.wait_status(4)
        self.assertEqual((st[0], st[1]), (REJECTED, REASON_CODES["ESTOP"]))
        self.fio.coils[NC_ESTOP] = 1

        # anything outside the allow-list is refused and not written
        with self.assertRaises(McError) as e:
            self.mc.write_words("D2400", [7])
        self.assertEqual(e.exception.code, ERR_WRITE_REFUSED)
        with self.assertRaises(McError) as e:
            self.mc.write_bits("M2100", [1])
        self.assertEqual(e.exception.code, ERR_WRITE_REFUSED)
        with self.assertRaises(McError) as e:
            self.mc.read_words("D5000", 1)
        self.assertEqual(e.exception.code, ERR_DEVICE)

    def test_criteria_needs_level_and_order(self):
        self.assertTrue(wait_until(lambda: self.mc.read_words("D2201", 1) == [3800]))
        self.mc.write_words("D2201", [3900])  # level 0
        st = self.wait_status(1)
        self.assertEqual((st[0], st[1], st[3]), (REJECTED, REASON_CODES["PERMISSION"], 6))

        self.mc.write_words("D2295", [2])     # GP-Pro EX security level storage
        self.mc.write_words("D2201", [3600])  # ocv_max below grade_a_min 3750
        st = self.wait_status(2)
        self.assertEqual((st[0], st[1]), (REJECTED, REASON_CODES["ORDER"]))

        self.mc.write_words("D2202", [999])   # ir_max outside 1..200
        st = self.wait_status(3)
        self.assertEqual((st[0], st[1]), (REJECTED, REASON_CODES["RANGE"]))

        self.mc.write_words("D2201", [3900])
        st = self.wait_status(4)
        self.assertEqual((st[0], st[1]), (DONE, 0))
        self.assertEqual(self.mc.read_words("D2201", 1), [3900])

    def test_plc_down_and_http_commands(self):
        url = f"http://127.0.0.1:{self.live_port}/commands"

        def post(body, headers):
            req = urllib.request.Request(url, json.dumps(body).encode(), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as e:
                return e.code, json.load(e)

        status, _ = post({"action": "STOP"}, {"Content-Type": "application/json", "Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status, _ = post({"action": "STOP"}, {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, cmd = post({"action": "STOP", "wait": True}, {"Content-Type": "application/json"})
        self.assertEqual((status, cmd["status"], cmd["action"]), (200, "DONE", "STOP"))
        with urllib.request.urlopen(url, timeout=2) as r:
            self.assertEqual(json.load(r)["commands"][-1]["id"], cmd["id"])

        self.bridge.sim.stop()
        self.assertTrue(wait_until(lambda: self.bridge.engine.snapshot.link.value == "OFFLINE"))
        with self.assertRaises(McError) as e:
            self.mc.read_bits("M2300", 1)
        self.assertEqual(e.exception.code, ERR_STALE, "HMI must show a comm error, not frozen values")
        self.assertEqual(self.status()[4] & 1, 0, "local status words still readable, PLC-online bit 0")
        self.mc.write_bits("M2260", [1])
        st = self.wait_status(2)
        self.assertEqual((st[0], st[1]), (REJECTED, REASON_CODES["PLC_LINK"]))


if __name__ == "__main__":
    unittest.main()
