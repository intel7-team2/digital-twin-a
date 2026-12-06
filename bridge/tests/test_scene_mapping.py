"""Regression tests against the supplied role3 scene and standalone port contract."""
import unittest
import xml.etree.ElementTree as ET

from factoryio.tools.merge_line import ROOT, role2_devices, role3_devices


class SceneMappingTest(unittest.TestCase):
    def test_candidate_preserves_packout_analog_scale(self):
        def scale(name):
            root = ET.parse(ROOT / f"factoryio/scenes/{name}.factoryio").getroot()
            return root.find("Drivers/ModbusTCPClient/Properties").get("ScaleFactor")
        self.assertEqual(scale("pil2ya_packout"), "100")
        self.assertEqual(scale("line_2a_packout_candidate"), "100")

    def test_renamed_packout_points_keep_actual_port_mapping(self):
        root = ET.parse(ROOT / "factoryio/scenes/pil2ya_packout.factoryio").getroot()
        mapping = role3_devices(root, {})
        def device(port):
            return mapping[root.find(f"Drivers/ModbusTCPClient/{port}").get("PointIOKey")]
        self.assertEqual(device("BitInput6"), "M2710")  # renamed cell ref sensor1
        self.assertEqual(device("BitInput7"), "M2711")  # renamed pallet ref sensor 1
        self.assertEqual(device("BitInput9"), "M2723")
        self.assertEqual(device("BitOutput4"), "M2751")  # holes 3, 9..12 must not shift ports
        self.assertEqual(device("BitOutput13"), "M2760")
        self.assertEqual(device("BitOutput18"), "M2765")
        self.assertEqual(device("BitInput3"), "M2810")
        self.assertEqual(device("NumericInput0"), "D2067")
        self.assertEqual(device("NumericOutput0"), "D2063")
        self.assertEqual(device("NumericOutput3"), "D2066")

    def test_sparse_role2_ports_do_not_shift_output_addresses(self):
        root = ET.fromstring('<Scene><Drivers><ModbusTCPClient>'
                             '<BitOutput0 PointIOKey="first"/><BitOutput16 PointIOKey="last"/>'
                             '</ModbusTCPClient></Drivers></Scene>')
        self.assertEqual(role2_devices(root), {"first": "Y1100", "last": "Y1110"})


class ThreeLanePackoutTest(unittest.TestCase):
    """line_2a_packout3: the [fio] lists must follow the scene's Modbus ports one to one."""

    def test_config_lists_match_scene_ports(self):
        import tomllib
        from factoryio.tools.swap_packout_3line import driver_keys
        root = ET.parse(ROOT / "factoryio/scenes/line_2a_packout3.factoryio").getroot()
        fio = tomllib.loads((ROOT / "bridge/config/line_2a_packout3.toml").read_text(encoding="utf-8"))["fio"]
        keys = driver_keys(root)
        self.assertNotIn(None, sum(keys.values(), []))  # no holes: every port has a scene point
        self.assertEqual(len(keys["BitInput"]), len(fio["sensors"]["devices"]) + 3)
        self.assertEqual(fio["control"]["first_coil"], len(fio["sensors"]["devices"]))
        self.assertEqual(len(keys["BitOutput"]), len(fio["actuators"]["devices"]))
        self.assertEqual(len(keys["NumericInput"]), len(fio["registers"]["devices"]))
        self.assertEqual(len(keys["NumericOutput"]), len(fio["analog_out"]["devices"]))
        names = {e.get("Key"): e.get("Name") for e in root.iter() if e.get("Key")}
        port = {d: names[k] for k, d in zip(keys["BitOutput"], fio["actuators"]["devices"])}
        self.assertEqual(port["M2760"], "Pick & Place 2 (Grab)")
        self.assertEqual(port["M3009"], "L2 Pick & Place (Grab)")   # ladder M2809
        self.assertEqual(port["M3023"], "L3 Pick & Place (Grab)")   # ladder M2823
        self.assertEqual(port["Y1132"], "Pivot Arm Sorter 3 Belt (+)")  # ② untouched
        # ② belts the hand-fixed scene had lost: c16 carries cells under the ID vision, the rest are the rework loop
        for dev, name in {"Y1136": "c16", "Y1121": "c18", "Y1126": "c23", "Y1129": "c26"}.items():
            self.assertEqual(port[dev], name)

    def test_role2_id_vision_survives_the_swap(self):
        root = ET.parse(ROOT / "factoryio/scenes/line_2a_packout3.factoryio").getroot()
        names = {e.get("Name") for e in root.iter() if e.get("Name")}
        self.assertIn("Vision Sensor 11 (ID)", names)
        self.assertNotIn("cell vision 1", names)       # packout's own copy stays out
        self.assertNotIn("L2 cell emitter", names)     # cells come from ②
