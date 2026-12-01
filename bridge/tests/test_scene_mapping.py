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
