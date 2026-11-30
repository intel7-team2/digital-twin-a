import unittest

from bridge.devices import Device
from bridge.tags import Tag, TagTable, plan_blocks


class DeviceTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(Device.parse("M2000"), Device("M", 2000))
        self.assertEqual(Device.parse("d2100"), Device("D", 2100))
        self.assertEqual(Device.parse("X1F"), Device("X", 31))
        self.assertEqual(str(Device("X", 31)), "X1F")
        self.assertEqual(Device.parse("SM400"), Device("SM", 400))
        self.assertTrue(Device("M", 1).is_bit)
        self.assertFalse(Device("D", 1).is_bit)

    def test_invalid(self):
        for bad in ("", "Q12", "M", "D1A", "M-1"):
            with self.assertRaises(ValueError, msg=bad):
                Device.parse(bad)


class TagTest(unittest.TestCase):
    def test_decode_encode(self):
        raw = {Device("D", 10): 0xFFFE, Device("D", 11): 0x0001, Device("M", 5): 1}
        self.assertEqual(Tag("a", Device("D", 10), "word").decode(raw), 0xFFFE)
        self.assertEqual(Tag("b", Device("D", 10), "int").decode(raw), -2)
        self.assertEqual(Tag("c", Device("D", 10), "dword").decode(raw), 0x1FFFE)
        self.assertIs(Tag("d", Device("M", 5)).decode(raw), True)
        self.assertIsNone(Tag("e", Device("D", 99), "word").decode(raw))
        self.assertAlmostEqual(Tag("v", Device("D", 10), "word", scale=0.001).decode({Device("D", 10): 3712}), 3.712)
        self.assertEqual(Tag("c", Device("D", 10), "dword").encode(0x1FFFE), [0xFFFE, 1])
        self.assertEqual(Tag("b", Device("D", 10), "int").encode(-2), [0xFFFE])
        self.assertEqual(Tag("v", Device("D", 10), "word", scale=0.001).encode(3.712), [3712])
        with self.assertRaises(ValueError):
            Tag("a", Device("D", 10), "word").encode(70000)

    def test_table_validation(self):
        with self.assertRaises(ValueError):
            TagTable([Tag("a", Device("M", 1)), Tag("a", Device("M", 2))])
        with self.assertRaises(ValueError):
            TagTable([Tag("a", Device("D", 1), "bit")])
        with self.assertRaises(ValueError):
            TagTable([Tag("a", Device("M", 1), writer="hmi")])
        t = TagTable.from_config([{"name": "x", "device": "D5", "kind": "dword"}])
        self.assertEqual(t.devices(), {Device("D", 5), Device("D", 6)})

    def test_plan_blocks(self):
        devs = {Device("M", i) for i in (2000, 2001, 2018, 2100, 2300)} | {Device("D", 2000), Device("D", 2400), Device("D", 2423)}
        self.assertEqual(plan_blocks(devs, max_gap=32), [
            ("D", 2000, 1), ("D", 2400, 24),
            ("M", 2000, 19), ("M", 2100, 1), ("M", 2300, 1),
        ])
        self.assertEqual(plan_blocks({Device("D", i) for i in range(10)}, max_words=4),
                         [("D", 0, 4), ("D", 4, 4), ("D", 8, 2)])


if __name__ == "__main__":
    unittest.main()
