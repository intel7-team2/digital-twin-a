import struct
import unittest

from bridge.core import Link
from bridge.devices import Device
from bridge.fio import FioModel
from bridge.modbus_proto import dispatch
from bridge.tests.test_rework import FakeEngine


class MotionTest(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.engine.snapshot.age_s = lambda: 0
        self.model = FioModel(self.engine, {"devices": ["M2710"]},
                              {"running": "M2253", "paused": "M2254", "reset": "M2255"},
                              {"devices": ["M2760"]},
                              {"devices": ["D2030", "D2061", "D2062", "D2060"]},
                              analog_out={"devices": ["D2066", "D2064", "D2065", "D2063"]},
                              motion={"enabled": True})
        self.guard = self.model.motion
        self.now = 10.0
        self.model.coils[self.model.ctrl_first] = 1
        self.guard.clock = lambda: self.now
        self.raw = self.engine.snapshot.raw
        self.raw.update({Device.parse(d): value for d, value in
                         {"M2801": 1, "M2781": 1, "M2760": 0, "D2063": 80,
                          "D2064": 150, "D2065": 600, "D2066": 350}.items()})

    def feedback(self):
        self.model.write_registers(1, [150, 600, 80])

    def test_all_three_feedback_axes_required_for_ready(self):
        self.model.write_registers(1, [150, 600])
        self.assertFalse(self.guard.ready)
        self.model.write_registers(3, [80])
        self.assertTrue(self.guard.ready)
        self.assertEqual(self.raw[Device.parse("M2721")], 1)

    def test_partial_analog_reads_keep_scene_order_and_speed(self):
        self.feedback()
        self.assertEqual(self.model.read_input_registers(0, 4), [350, 150, 600, 80])
        self.assertEqual(self.model.read_input_registers(2, 2), [600, 80])

    def test_grab_response_must_be_sent_before_z_lift_and_settled(self):
        self.feedback()
        req = struct.pack(">BHH", 4, 2, 1)
        response = dispatch(self.model, req)
        self.model.response_sent(req, response)
        self.raw[Device.parse("M2760")] = 1
        self.raw[Device.parse("D2065")] = 300
        self.assertEqual(self.model.read_input_registers(2, 1), [600])
        self.now += 1
        self.assertEqual(self.model.read_input_registers(2, 1), [600], "time alone cannot replace Grab acknowledgement")
        req = struct.pack(">BHH", 2, 0, 1)
        response = dispatch(self.model, req)
        self.model.response_sent(req, response)
        self.now += 0.049
        self.assertEqual(self.model.read_input_registers(2, 1), [600])
        self.now += 0.002
        self.assertEqual(self.model.read_input_registers(2, 1), [300])

    def test_disarm_stop_and_link_loss_hold_feedback(self):
        self.feedback()
        self.raw[Device.parse("D2063")] = 900
        self.assertEqual(self.model.read_input_registers(3, 1), [900])
        for device in ("M2781", "M2801"):
            self.raw[Device.parse(device)] = 0
            self.assertEqual(self.model.read_input_registers(3, 1), [80])
            self.raw[Device.parse(device)] = 1
        self.engine.snapshot.link = Link.OFFLINE
        self.assertEqual(self.model.read_input_registers(0, 4), [0, 150, 600, 80])

    def test_disconnect_restarts_feedback_handshake(self):
        self.feedback()
        self.model.on_disconnect()
        self.assertFalse(self.guard.ready)
        self.assertEqual(self.raw[Device.parse("M2721")], 0)
        self.feedback()
        self.assertTrue(self.guard.ready)

    def test_cpu_word_reset_is_repaired_without_new_physical_motion(self):
        self.feedback()
        self.raw[Device.parse("D2060")] = 0
        self.feedback()
        self.assertEqual(self.raw[Device.parse("D2060")], 80)

    def test_scene_pause_reset_and_stop_hold_feedback(self):
        self.feedback()
        self.raw[Device.parse("D2063")] = 900
        self.assertEqual(self.model.read_input_registers(3, 1), [900])
        for controls in ([1, 1, 0], [1, 0, 1], [0, 0, 0]):
            start = self.model.ctrl_first
            self.model.coils[start:start+3] = controls
            self.assertEqual(self.model.read_input_registers(3, 1), [80])
            self.assertFalse(self.guard.armed)
            self.assertEqual(self.model.read_input_registers(0, 1), [0])

    def test_belt_speed_needs_run_but_not_robot_arm(self):
        self.feedback()
        self.raw[Device.parse("M2781")] = 0
        self.assertEqual(self.model.read_input_registers(0, 1), [350])
        self.raw[Device.parse("M2801")] = 0
        self.assertEqual(self.model.read_input_registers(0, 1), [0])

    def test_invalid_targets_do_not_move_robot(self):
        self.feedback()
        self.raw[Device.parse("D2063")] = 65535
        self.assertEqual(self.model.read_input_registers(3, 1), [80])
