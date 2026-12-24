"""Simulated devices: each answers like the real protocol; no hardware is touched."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import devices as d  # noqa: E402
import hid  # noqa: E402

MODELS = {m.name.removeprefix("HyperX "): m for m in d.MODELS}
LIGHT = {"effect": "solid", "color": "#ff8000", "brightness": 100, "speed": 50}
SIZES = {6: 61, 7: 263, 0x0C: 63, 0x10: 63, 0x20: 63, 0x21: 19, 0x66: 61, 0xFF: 63, 0: 64}


class Clock:
    """Virtual time, so waiting for silent devices takes no real time."""
    now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Fast(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, d, "time", d.time)
        d.time = Clock()


class Port:
    """Records packets; reply(packet) returns the reports the device sends back."""

    def __init__(self, model, reply=lambda p: (), feature=lambda p: b"", pid=None):
        ids = {0, 6, 7, 0x0C, 0x20, 0x21, 0x66, 0xFF, *range(0x10, 0x64)}
        reports = {(k, i): SIZES.get(i, 63) for k in ("in", "out", "feature") for i in ids}
        reports["out", 6] = 61
        vid, first = model.ids[0]
        self.node = hid.Node("fake", vid, pid or first, 0, reports)
        self.reply, self.feature, self.sent, self.queue = reply, feature, [], []

    def write(self, data):
        self.sent.append(hid.Port._packet(self, "out", data))
        self.queue += [bytes(r).ljust(64, b"\0") for r in self.reply(self.sent[-1])]

    def set_feature(self, data):
        self.sent.append(hid.Port._packet(self, "feature", data))

    def get_feature(self, report):
        return bytes(self.feature(self.sent[-1])).ljust(65, b"\0")

    def read(self, timeout):
        if self.queue:
            return self.queue.pop(0)
        d.time.sleep(min(timeout, 0.05))
        return None

    def close(self):
        pass


def driver(name, **kw):
    port = Port(MODELS[name], **kw)
    return port, port.node and MODELS[name].driver(port, MODELS[name])


class Headsets(Fast):
    def test_cloud3(self):
        values = {130: [1], 138: [1], 137: [15, 160, 77], 133: [20], 134: [1], 143: [2],
                  132: [1], 136: [253]}

        def reply(p):
            if p[1] == 5:
                values[136] = [p[2]]
            return [[0x66, p[1], *values.get(p[1], [p[2]])]]
        port, dev = driver("Cloud III Wireless", reply=reply)
        dev.refresh()
        self.assertEqual(dev.state, {"connected": True, "charging": 1, "battery": 77,
                                     "auto_off": 20, "muted": True, "color": 2,
                                     "sidetone": True, "sidetone_volume": -3})
        dev.set("sidetone_volume", -5)
        self.assertEqual(dev.state["sidetone_volume"], -5)
        self.assertIn(bytes([0x66, 5, 251]).ljust(62, b"\0"), port.sent)

    def test_alpha_wireless(self):
        v = {3: 2, 11: 64, 12: 0, 5: 1, 7: 30, 10: 0}
        port, dev = driver("Cloud Alpha Wireless", reply=lambda p: [[0x21, 0xBB, p[2], v.get(p[2], 0)]])
        dev.refresh()
        self.assertEqual((dev.state["connected"], dev.state["battery"], dev.state["auto_off"],
                          dev.state["sidetone"], dev.state["muted"]), (True, 64, 30, True, False))
        dev.set("muted", True)
        self.assertEqual(port.sent[-1][:4], bytes([0x21, 0xBB, 21, 1]))
        dev.handle(bytes([0x21, 0xBB, 36, 1]).ljust(20, b"\0"))
        self.assertFalse(dev.state["connected"])

    def test_dts(self):
        v = {1: [4], 2: [0, 15, 160, 88], 3: [2], 5: [0], 6: [1], 7: [10]}
        for name in ("Cloud II Wireless + DTS", "Cloud Stinger 2 Wireless"):
            port, dev = driver(name, reply=lambda p: [[6, 0xFF, 0xBB, p[3], *v.get(p[3], [0])]])
            dev.refresh()
            self.assertEqual(dev.state, {"connected": True, "battery": 88, "charging": 2,
                                         "muted": False, "sidetone": True, "auto_off": 10})
            dev.set("auto_off", 30)
            self.assertEqual(port.sent[-1][:5], bytes([6, 0xFF, 0xBB, 34, 30]))

    def test_kingston(self):
        v = {1: [1], 2: [0, 0, 0, 42], 3: [1], 26: [20]}

        def reply(p):
            if p[2] == 0:
                return [[0x0A, 0, 0, 0, 0x10]]
            return [[0x0B, 0, 0xBB, p[15], *v.get(p[15], [0])]]
        for name in ("Cloud II Wireless", "Cloud Flight S"):
            port, dev = driver(name, reply=reply)
            dev.refresh()
            self.assertEqual((dev.state["connected"], dev.state["battery"], dev.state["charging"],
                              dev.state["sidetone"]), (True, 42, 1, True))
            dev.set("sidetone", False)
            self.assertEqual(port.sent[-1][:17], bytes(
                [6, 0, 2, 0, 154, 0, 0, 104, 74, 142, 10, 0, 0, 0, 187, 25, 0]))
        self.assertNotIn("auto_off", dev.state)

    def test_cloud_flight(self):
        for volts, level, charging in (((0x0F, 60), 80, 0), ((0x0E, 100), 15, 0),
                                       ((0x10, 30), 100, 1), ((0x0D, 9), 5, 0)):
            _, dev = driver("Cloud Flight Wireless",
                            reply=lambda p: [bytes([0x21, 0xFF, 5, *volts]).ljust(20, b"\0")])
            dev.port.write = lambda p, port=dev.port: port.queue.append(
                bytes([0x21, 0xFF, 5, *volts]).ljust(20, b"\0"))
            dev.refresh()
            self.assertEqual((dev.state["battery"], dev.state["charging"]), (level, charging))

    def test_stinger_core(self):
        def feature(p):
            if p[5] == 0:
                return bytes(11) + b"\x01"
            return bytes(9) + bytes([3, 0]) + (3800).to_bytes(2, "little")
        _, dev = driver("Cloud Stinger Core Wireless", feature=feature)
        dev.refresh()
        self.assertEqual((dev.state["connected"], dev.state["battery"]), (True, 52))

    def test_cloud3_wired(self):
        on = [0]

        def feature(p):
            return bytes([0x20, p[1], {6: on[0], 5: 200}.get(p[1], 0)])
        port, dev = driver("Cloud III", feature=feature)
        dev.set("sidetone", True)
        self.assertEqual([p[1:3] for p in port.sent if p[1] > 100],
                         [bytes([133, 240]), bytes([135, 1]), bytes([134, 1])])

    def test_adapter(self):
        v = {13: [15, 160, 55], 14: [0], 3: [30], 4: [1], 5: [0], 6: [254]}

        def reply(p):
            if p[1] == 1:
                return [[0x0C, 1, 1, 2, 1, 1]]
            return [[0x0C, 2, 2, p[3], p[4], *v[p[4]]]]
        port, dev = driver("Internal Wireless Audio Adapter", reply=reply)
        dev.refresh()
        self.assertEqual(dev.state, {"connected": True, "battery": 55, "charging": 0,
                                     "auto_off": 30, "muted": True, "sidetone": False,
                                     "sidetone_volume": -2})
        dev.set("auto_off", 10)
        self.assertIn(bytes([12, 2, 2, 1, 3, 10]).ljust(64, b"\0"), port.sent)

    def test_cloud3s_and_mix2(self):
        v = {2: [2], 6: [91], 72: [1], 4: [0], 22: [1], 75: [4, 176]}
        port, dev = driver("Cloud III S Wireless",
                           reply=lambda p: [[12, 2, 3, p[3], 0, p[5], *v.get(p[5], [0])]])
        dev.refresh()
        self.assertEqual(dev.state, {"connected": True, "battery": 91, "charging": 1,
                                     "muted": False, "sidetone": True, "auto_off": 20})
        dev.set("auto_off", 30)
        self.assertIn(bytes([12, 2, 3, 0, 0, 74, 7, 8]).ljust(64, b"\0"), port.sent)
        dev.handle(bytes([13, 2, 3, 0, 3, 1]).ljust(62, b"\0"))
        self.assertTrue(dev.state["muted"])
        v[2] = [1]
        _, dev = driver("Cloud MIX 2", reply=lambda p: [[12, 2, 3, p[3], 0, p[5], *v[p[5]]]])
        dev.refresh()
        self.assertEqual((dev.state["connected"], dev.state["battery"]), (True, 91))

    def test_buds(self):
        _, dev = driver("Cloud MIX Buds", feature=lambda p: {2: [0, 1], 34: [0, 70, 60, 90]}[p[2]])
        dev.refresh()
        self.assertEqual((dev.state["connected"], dev.state["battery"]), (True, 60))
        _, dev = driver("Cloud MIX Buds 2", feature=lambda p: {2: [1, 1], 6: [6, 70, 80, 90]}[p[2]])
        dev.refresh()
        self.assertEqual(dev.state["battery"], 70)


class Newer(Fast):
    def reply(self, p):
        if p[0] == 0x52:
            return [[0xFB, 9, 0], [0x53, 1, self.on]]
        if p[0] == 0x50:
            return [[0x51, 2, 66, 0]]
        if p[:2] == b"\x54\x02":
            return [[0x55, 2, 0x58, 2, 0]]
        if p[:2] == b"\x60\x02":
            return [[0x61, 2, 0, 0, *self.sound]]
        if p[:2] == b"\x60\x01":
            self.sound = list(p[2:16])
        if p[:2] == b"\x10\x01":
            return [[0x11, 1]]
        return [[0xFF, 1]]

    def setUp(self):
        super().setUp()
        self.on, self.sound = 1, [0, 50, 1, 0, 1, 7, 2, 3, 0x80, 0, 60, 1, 1, 0]

    def test_headset(self):
        port, dev = driver("Cloud Alpha 2 Wireless", reply=self.reply)
        dev.refresh()
        self.assertEqual(dev.state, {"connected": True, "battery": 66, "charging": 0,
                                     "auto_off": 10, "muted": False, "sidetone": True,
                                     "sidetone_volume": 7})
        before = list(self.sound)
        dev.set("sidetone_volume", 12)
        before[5] = 12
        self.assertEqual(self.sound, before)  # nothing else changed
        self.on = 0
        dev.refresh()
        self.assertFalse(dev.state["connected"])

    def test_mouse(self):
        port, dev = driver("Pulsefire Haste 2 Wireless", reply=self.reply)
        dev.refresh()
        port.sent.clear()
        dev.set_mouse({"dpi": [800, 1600, 26000], "stage": 1, "polling": 1000})
        self.assertEqual(port.sent[0][:22], bytes(
            [0x32, 1, 0, 0, 8, 7, 1, 15, 0, 255, 0, 0, 31, 0, 0, 0x60, 255, 7, 2, 255, 0xE0, 0]))
        port.sent.clear()
        dev.set_light(LIGHT)
        self.assertEqual(port.sent[0][:12], bytes([0x42, 2, 0, 0, 1, 88, 2, 0, 1, 255, 128, 0]))
        self.assertEqual(port.sent[1][:5], bytes([0x40, 1, 0, 0, 255]))
        self.assertTrue(all(p[:2] != b"\x10\x02" for p in port.sent))  # never a factory reset

    def test_silent_device_is_offline(self):
        _, dev = driver("Pulsefire Haste 2")
        with self.assertRaises(d.Offline):
            dev.refresh()


class Older(Fast):
    def test_dart(self):
        def reply(p):
            return [[0, p[1], 0, 0, 1, 1, 0]] if p[1] == 0x46 else [[0, p[1], 0, 0, 0, 80, 1]]
        port, dev = driver("Pulsefire Dart", reply=reply, pid=0x16E1)
        dev.refresh()
        self.assertEqual(dev.state, {"connected": True, "battery": 80, "charging": 1})
        port.sent.clear()
        dev.set_mouse({"dpi": [800, 16000], "stage": 0, "polling": 500})
        self.assertEqual([p[1:8] for p in port.sent], [bytes(x) for x in (
            [0xD0, 0, 0, 1, 2, 0, 0], [0xD3, 1, 0, 1, 3, 0, 0], [0xD3, 2, 0, 2, 16, 0, 0],
            [0xD3, 3, 0, 3, 255, 0, 0], [0xD3, 2, 1, 2, 0x40, 1, 0], [0xD3, 3, 1, 3, 0, 0x60, 255],
            [0xD3, 0, 0, 1, 0, 0, 0], [0xDE, 0xFF, 0, 0, 0, 0, 0])])

    def test_mkw100(self):
        port, dev = driver("Alloy MKW100", feature=lambda p: [0, 4, p[2], 0, 1])
        dev.set_light(LIGHT)
        self.assertEqual(len(port.sent), 17)
        self.assertEqual(port.sent[0][:10], bytes([0, 4, 10, 0, 0, 0, 0, 0, 0, 15]))
        self.assertEqual(port.sent[3][1:5], bytes([4, 255, 128, 0]))
        self.assertEqual((port.sent[15][1], port.sent[15][63], port.sent[15][64]), (4, 0xAA, 0x55))

    def test_frames(self):
        """Packet counts and first bytes, as NGENUITY sends them."""
        rgb = (255, 128, 0)
        expect = {
            "Alloy Origins": (10, [0, 4, 0xF2, 0, 0, 0, 0, 0, 0, 9], [0, 0x81, *rgb, 0x81, *rgb]),
            "Alloy Origins 60": (6, [0, 4, 0xF2, 0, 0, 0, 0, 0, 0, 5], [0, 0x81, *rgb]),
            "QuadCast S": (3, [0, 4, 0xF2, 0, 0, 0, 0, 0, 0, 1], [0, 0x81, *rgb, 0x81, *rgb]),
            "Pulsefire Haste": (3, [0, 4, 0xF2, 0, 0, 0, 0, 0, 0, 2], [0, 0x81, *rgb]),
            "FURY Ultra": (3, [0, 4, 0xF2, 0, 0, 0, 0, 0, 0, 2], [0, 0x81, *rgb]),
            "Alloy Origins Core": (7, [0, 0xA2, 0, 0, 60, 128, 128], [0, 0xA2, 1, 0, 60]),
            "Alloy FPS RGB": (3, [7, 0x16, 1, 0xA0, 0, 0, 0, 0, 255], [7, 0x16, 2, 0xA0]),
            "Alloy Elite RGB": (4, [7, 0x16, 1, 0xA0], [7, 0x16, 2, 0xA0]),
            "Pulsefire Surge": (1, [7, 0x14, 0, 0xA0, 0, 0, 0, 0, 255], None),
            "Pulsefire Raid": (1, [7, 0x0A, *rgb, *rgb, 0xA0], None),
            "Pulsefire FPS Pro": (1, [7, 0x0A, *rgb, 0, 0, 0, 0xA0], None),
            "Pulsefire Core": (1, [7, 0x0A, *rgb, 0, 0, 0, 0xFF], None),
            "QuadCast 2": (2, [7, 4, 0xF2, 0, 0, 0, 0, 0, 0, 1], [7, 0x81, 255, 0, 0, 0x81, 255]),
        }
        for name, (count, first, second) in expect.items():
            with self.subTest(name):
                port, dev = driver(name)
                dev.set_light(LIGHT)
                dev.tick(100.0)
                self.assertEqual(len(port.sent), count)
                self.assertEqual(port.sent[0][:len(first)], bytes(first))
                if second:
                    self.assertEqual(port.sent[1][:len(second)], bytes(second))

    def test_shade(self):
        self.assertEqual(d.shade({**LIGHT, "brightness": 50}, 0, 0), (128, 64, 0))
        self.assertEqual(d.shade({**LIGHT, "effect": "off"}, 0, 0), (0, 0, 0))
        self.assertEqual(d.shade({**LIGHT, "effect": "breathing"}, 0, 0), (0, 0, 0))
        wave = [d.shade({**LIGHT, "effect": "wave"}, p / 4, 0) for p in range(4)]
        self.assertEqual(len(set(wave)), 4)


class Everything(Fast):
    def test_every_driver_survives_silence_and_noise(self):
        """No product may crash the app when its device is asleep or sends junk."""
        import random
        rnd = random.Random(1)
        for model in d.MODELS:
            if not model.driver:
                continue
            for reply in (lambda p: (), lambda p: [rnd.randbytes(64) for _ in range(2)],
                          lambda p: [bytes([p[0]])]):
                with self.subTest(model.name):
                    port = Port(model, reply=reply, feature=lambda p: rnd.randbytes(64))
                    dev = model.driver(port, model)
                    for action in (dev.refresh, lambda: dev.set_light({**LIGHT, "effect": "wave"
                                   if "wave" in model.light else "solid"}) if model.light else 0,
                                   lambda: dev.tick(1.0)):
                        try:
                            action()
                        except d.Offline:
                            pass
                    self.assertTrue(all(0 <= dev.state.get("battery", 0) <= 100 for _ in "x"))

    def test_control_thread(self):
        d.time = time  # a real thread needs the real clock
        """Wake-up, light on connect, commands and stop."""
        on, states = [2], []

        def reply(p):
            return [[0x21, 0xBB, p[2], {3: on[0], 11: 50}.get(p[2], 0)]]
        model = MODELS["Cloud Alpha Wireless"]
        port = Port(model, reply=reply)
        c = d.Control(model, port.node, states.append, print, port=lambda n: port)
        c.start()
        time.sleep(0.4)
        self.assertEqual((states[-1]["connected"], states[-1]["battery"]), (True, 50))
        c.set("sidetone", True)
        time.sleep(0.5)
        self.assertTrue(states[-1]["sidetone"])
        port.queue.append(bytes([0x21, 0xBB, 36, 1]).ljust(20, b"\0"))
        time.sleep(0.3)
        self.assertFalse(states[-1]["connected"])
        c.stop()
        c.join(2)
        self.assertFalse(c.is_alive())

    def test_find(self):
        cloud3 = Port(MODELS["Cloud III Wireless"]).node
        sinks = [{"name": "s1", "title": "HyperX Cloud III Wireless", "id": (0x03F0, 0x05B7)},
                 {"name": "s2", "title": "HyperX Cloud II", "id": (0x0951, 0x16A4)}]
        sources = [{"name": "m1", "title": "HyperX SoloCast", "id": (0x0951, 0x170F)}]
        found = {p.model.name: p for p in d.find([cloud3], sinks, sources)}
        self.assertEqual(found["HyperX Cloud III Wireless"].sink, "s1")
        self.assertEqual(found["HyperX Cloud II"].node, None)
        self.assertEqual(found["HyperX SoloCast"].model.kind, "microphone")


if __name__ == "__main__":
    unittest.main()
