"""Every HyperX product NGENUITY knows, and how to talk to each family.

The byte layouts were worked out from NGENUITY's own code. The Cloud III Wireless
constants come from HyperHeadset (MIT, (c) 2023 Lennard Kittner).
"""
import collections
import colorsys
import math
import queue
import struct
import threading
import time

import hid

KINGSTON, HP = 0x0951, 0x03F0
VENDORS = (KINGSTON, HP)
MINUTES = (0, 10, 20, 30)
EFFECTS = ("solid", "breathing", "cycle", "wave", "off")
DPI_COLORS = ("#ff0000", "#0060ff", "#ffe000", "#00c040", "#ffffff")


class Offline(Exception):
    """The device did not answer; wireless ones do that while asleep."""


# What a reply that is too short, or a missing report or effect, leads to.
BAD_REPLY = (LookupError, ValueError, struct.error)


# Lighting

def shade(light, position, now):
    """The colour of one LED (position 0-1 along the device) at this moment."""
    level = light["brightness"] / 100
    effect, turn = light["effect"], now * light["speed"] / 250
    if effect == "off":
        return 0, 0, 0
    if effect in ("cycle", "wave"):
        hue = turn - position if effect == "wave" else turn
        rgb = [c * 255 for c in colorsys.hsv_to_rgb(hue % 1, 1, 1)]
    else:
        rgb = list(bytes.fromhex(light["color"][1:]))
        if effect == "breathing":
            level *= (1 - math.cos(turn * 2 * math.pi)) / 2
    return tuple(round(c * level) for c in rgb)


def frame_blocks(count, per_packet, header, tail=False):
    """Keyboards, mats and microphones: a start packet, then 81 R G B per LED."""
    def frame(led):
        start = bytearray(10)
        start[1], start[2], start[9] = 0x04, 0xF2, header
        packets = [("feature", start)]
        for first in range(0, count, per_packet):
            packet = bytearray(1)
            for i in range(first, min(first + per_packet, count)):
                packet += bytes([0x81, *led(i, count)])
            packets.append(("feature", packet))
        if tail:
            packets.append(("feature", bytes(1)))
        return packets
    return frame


def frame_origins_core(led):
    # Blocks of 48 bytes: 16 green, 16 red, 16 blue; bytes 6-7 and 14-15 are unused.
    data = bytearray(380)
    for i in range(94):
        base = i // 12 * 48 + (i // 6 & 1) * 8 + i % 6
        r, g, b = led(i, 94)
        for offset, value in ((0, g), (16, r), (32, b)):
            if base + offset < len(data):
                data[base + offset] = value
    return [("out", bytes([0, 0xA2, n, 0, len(data[s:s + 60])]) + data[s:s + 60])
            for n, s in enumerate(range(0, len(data), 60))]


def frame_planes(led):
    """Alloy FPS RGB and Elite RGB: one packet for each of red, green and blue."""
    colors = [led(i, 144) for i in range(144)]
    return [("feature", bytes([7, 0x16, c + 1, 0xA0, 0, 0, 0, 0]) + bytes(x[c] for x in colors))
            for c in range(3)]


ELITE_BAR = (
    (0x08, 0x48, 0x88, 0x09, 0x89, 0x0A, 0x8A, 0x0B, 0x8B, 0x0C, 0x8C, 0x0D, 0x8D, 0x0E, 0x8F,
     0x8E, 0x0F, 0x4F, 0x92, 0x13, 0x93, 0x12),
    (0x29, 0x28, 0x78, 0x19, 0x79, 0x1A, 0x7A, 0x1B, 0x7B, 0x1C, 0x7C, 0x1D, 0x7D, 0x1E, 0x6E,
     0x7E, 0x1F, 0x6F, 0x82, 0x23, 0x83, 0x22),
    (0x39, 0x38, 0x68, 0x3A, 0x69, 0x2A, 0x6A, 0x2B, 0x6B, 0x2C, 0x6C, 0x2D, 0x6D, 0x2E, 0x5E,
     0x5D, 0x2F, 0x5F, 0x72, 0x33, 0x73, 0x32))


def frame_elite(led):
    bar = bytearray(0x98)
    bar[:4] = 7, 0x16, 4, 0xA0
    for i, places in enumerate(zip(*ELITE_BAR)):
        for place, value in zip(places, led(i, 22)):
            bar[place] = value
    return frame_planes(led) + [("feature", bar)]


def frame_surge(led):
    data = bytearray(0x6F)
    data[:4] = 7, 0x14, 0, 0xA0
    for i in range(32):
        data[8 + i], data[40 + i], data[72 + i] = led(i, 32)
    data[0x6C:0x6F] = bytes(led(0, 32))
    return [("feature", data)]


def frame_small_mouse(end):
    return lambda led: [("feature", bytes([7, 0x0A, *led(0, 1), 0, 0, 0, end]))]


def frame_raid(led):
    return [("feature", bytes([7, 0x0A, *led(0, 2), *led(1, 2), 0xA0]))]


def frame_red_only(led):
    """QuadCast 2: a red microphone, so the brightest channel sets its level."""
    level = max(led(0, 1))
    start = bytes([7, 0x04, 0xF2, 0, 0, 0, 0, 0, 0, 1])
    return [("feature", start), ("feature", bytes([7, 0x81, level, 0, 0, 0x81, level, 0, 0]))]


# Drivers. state holds what the device last reported; set() changes one thing.

class Driver:
    needs = None        # the report this driver talks through: (kind, id)
    settings = ()       # state names the user may change
    auto_off = MINUTES
    poll = 10

    def __init__(self, port, model):
        self.port, self.model, self.state = port, model, {}
        self.light, self.next_frame = None, 0

    def refresh(self):
        """Read everything. Raises Offline when the device does not answer."""

    def set(self, name, value):
        pass

    def handle(self, data):
        """Update the state from an input report."""

    def ask(self, packet, answer, timeout=0.5):
        """Send a packet and return the report for which answer(data) is true."""
        if ("out", packet[0]) not in self.port.node.reports:
            return None  # this model lacks the feature
        self.port.write(packet)
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            data = self.port.read(left)
            if data:
                self.handle(data)
                if answer(data):
                    return data
        return None

    def set_light(self, light):
        """Start showing a light. Devices without memory get every frame from here."""
        self.light, self.next_frame = light, 0

    def tick(self, now):
        if self.light and self.model.frame and now >= self.next_frame:
            self.next_frame = now + 0.05
            for kind, packet in self.model.frame(
                    lambda i, n: shade(self.light, i / n, now)):
                (self.port.write if kind == "out" else self.port.set_feature)(packet)


class Lights(Driver):
    """Older gear whose lighting is streamed; it offers nothing else to read."""

    def refresh(self):
        self.state["connected"] = True


class Cloud3(Driver):
    """Cloud III Wireless and Cloud II Core Wireless."""
    needs = ("out", 0x66)
    settings = ("sidetone", "sidetone_volume", "auto_off", "muted")
    GET = {"connected": 130, "charging": 138, "battery": 137, "auto_off": 133,
           "muted": 134, "color": 143, "sidetone": 132, "sidetone_volume": 136}
    SET = {"sidetone": 1, "auto_off": 2, "muted": 3, "sidetone_volume": 5}
    NAMES = {**{v: k for k, v in GET.items()}, 9: "sidetone", 10: "muted", 11: "connected",
             12: "charging", 13: "battery"}
    # The headset echoes a write after 0.6-0.8 s; reads before that return the old value.
    ACK_SECONDS = 1.2

    def handle(self, data):
        if len(data) < 5 or data[0] != 0x66 or data[1] not in self.NAMES:
            return
        name, value = self.NAMES[data[1]], data[2]
        if name == "battery":
            # Bytes 2-3 are the cell voltage in mV; zero means no reading yet.
            if data[2] or data[3]:
                self.state[name] = data[4]
            return
        if name in ("connected", "muted", "sidetone"):
            value = value == 1
        elif name == "sidetone_volume":
            value = value - 256 if value > 127 else value
        self.state[name] = value

    def _get(self, name):
        return self.ask([0x66, self.GET[name]], lambda d: d[:2] == bytes([0x66, self.GET[name]]))

    def refresh(self):
        for name in self.GET:
            self._get(name)
            if name == "connected" and not self.state.get("connected"):
                return

    def set(self, name, value):
        command = self.SET[name]
        self.ask([0x66, command, value & 0xFF], lambda d: d[:2] == bytes([0x66, command]),
                 self.ACK_SECONDS)
        self._get(name)


class Table(Driver):
    """Headsets with one command byte per value; subclasses give the layout."""
    prefix = reply = b""
    value_at = 0
    connected = (1,)
    get, commands, events = {}, {}, {}

    def handle(self, data):
        n = len(self.reply)
        if data[:n] != self.reply or len(data) <= self.value_at + 3:
            return
        name = {**{v: k for k, v in self.get.items()}, **self.events}.get(data[n])
        if not name:
            return
        value = data[self.value_at]
        if name == "connected":
            value = value in self.connected
        elif name == "battery":
            value = data[self.battery_at]
            if value > 100:
                return
        elif name in ("muted", "sidetone"):
            value = value == 1
        self.state[name] = value

    def refresh(self):
        for name, command in self.get.items():
            self.ask(self.prefix + bytes([command]),
                     lambda d: d[:len(self.reply) + 1] == self.reply + bytes([command]))
            if name == "connected" and not self.state.get("connected"):
                return

    def set(self, name, value):
        self.port.write(self.prefix + bytes([self.commands[name], int(value) & 0xFF]))
        time.sleep(0.1)
        self.state[name] = bool(value) if name in ("muted", "sidetone") else value


class AlphaWireless(Table):
    needs = ("out", 0x21)
    settings = ("sidetone", "auto_off", "muted")
    prefix = reply = b"\x21\xBB"
    value_at = battery_at = 3
    connected = (2,)
    get = {"connected": 3, "battery": 11, "charging": 12, "sidetone": 5, "auto_off": 7,
           "muted": 10}
    commands = {"sidetone": 16, "auto_off": 18, "muted": 21}
    events = {34: "sidetone", 35: "muted", 36: "connected", 37: "battery", 38: "charging"}


class Dts(Table):
    """Cloud II Wireless (HP models) and Cloud Stinger 2 Wireless."""
    needs = ("out", 6)
    settings = ("sidetone", "auto_off", "muted")
    prefix = reply = b"\x06\xFF\xBB"
    value_at, battery_at = 4, 7
    connected = (1, 4)
    get = {"connected": 1, "battery": 2, "charging": 3, "muted": 5, "sidetone": 6, "auto_off": 7}
    commands = {"muted": 32, "sidetone": 33, "auto_off": 34}


class Kingston(Table):
    """The first Cloud II Wireless, and Cloud Flight S."""
    needs = ("out", 6)
    settings = ("sidetone",)
    prefix = bytes([6, 0, 2, 0, 0x9A, 0, 0, 0x68, 0x4A, 0x8E, 0x0A, 0, 0, 0, 0xBB])
    value_at, battery_at = 4, 7
    connected = (1, 4)
    get = {"connected": 1, "battery": 2, "charging": 3}
    commands = {"sidetone": 25, "auto_off": 24}
    reply = b"\xBB"

    def handle(self, data):
        if len(data) < 9:
            return
        if data[0] == 0x0A:  # status flags
            self.state["sidetone"] = bool(data[4] & 0x10)
        elif data[0] == 0x0B:
            # The byte after the report id is not ours: compare from the marker on.
            name = {**{v: k for k, v in self.get.items()}, **self.events}.get(data[3])
            if data[2] != 0xBB or not name:
                return
            if name == "connected":
                self.state[name] = data[4] in self.connected
            elif name == "battery":
                if data[7] <= 100:
                    self.state[name] = data[7]
            else:
                self.state[name] = data[4] == 1 if name in ("sidetone", "muted") else data[4]

    def refresh(self):
        for name, command in self.get.items():
            self.ask(self.prefix + bytes([command]),
                     lambda d: len(d) > 3 and d[0] == 0x0B and d[2:4] == bytes([0xBB, command]))
            if name == "connected" and not self.state.get("connected"):
                return
        self.ask(bytes([6, 0, 0, 0, 0xFF, 0, 0, 0x68, 0x4A, 0x8E]), lambda d: d[0] == 0x0A)


class Cloud2Kingston(Kingston):
    settings = ("sidetone", "auto_off")
    get = {**Kingston.get, "auto_off": 26}
    events = {8: "muted"}


class FlightS(Kingston):
    events = {8: "sidetone", 9: "sidetone"}


class CloudFlight(Driver):
    """Only reports the battery voltage; no answer means it is off."""
    needs = ("out", 0x21)
    poll = 30
    LEVELS = {0x0E: ((89, 10), (119, 15), (148, 20), (159, 25), (169, 30), (179, 35), (189, 40),
                     (199, 45), (209, 50), (219, 55), (239, 60), (255, 65)),
              0x0F: ((19, 70), (49, 75), (69, 80), (99, 85), (119, 90), (129, 95), (255, 100))}

    def refresh(self):
        data = self.ask([0x21, 0xFF, 5], lambda d: d[0] == 0x21 and len(d) in (15, 20), 2)
        self.state["connected"] = bool(data)
        if data:
            high, low = data[3], data[4]
            self.state["charging"] = int(high == 0x11 or high == 0x10 and low >= 20)
            self.state["battery"] = next(
                (level for top, level in self.LEVELS.get(high, ()) if low <= top),
                100 if high > 0x0F else 5)


class StingerCoreWireless(Driver):
    needs = ("feature", 0xFF)
    poll = 30
    LINK = bytes([255, 7, 0, 253, 4, 0, 0, 2, 130, 3, 5, 41, 15, 0, 0, 3, 104, 16])
    BATTERY = bytes([255, 7, 0, 253, 4, 12, 241, 2, 1, 4, 240, 12])
    CHARGING = (3.4, 3.8309, 3.8707, 3.9162, 3.9299, 3.9456, 3.9674, 4, 4.0497, 4.09, 4.13)
    RESTING = (3.5174, 3.6508, 3.6998, 3.7381, 3.7633, 3.7847, 3.8381, 3.9052, 3.9542, 4.0423,
               4.1205)

    def _exchange(self, packet):
        self.port.set_feature(packet)
        time.sleep(0.02)
        return self.port.get_feature(0xFF)

    def refresh(self):
        self.state["connected"] = self._exchange(self.LINK)[11] == 1
        if not self.state["connected"]:
            return
        data = self._exchange(self.BATTERY)
        if data[9] not in (3, 5, 6):
            return
        volts = struct.unpack_from("<H", data, 11)[0] / 1000
        if not 3 < volts < 4.6:
            return
        self.state["charging"] = {3: 0, 5: 1, 6: 2}[data[9]]
        steps = self.RESTING if data[9] == 3 else self.CHARGING
        level = 100 if data[9] == 6 or volts >= steps[-1] else 0
        for i, (low, high) in enumerate(zip(steps, steps[1:])):
            if low <= volts < high:
                level = i * 10 + int((volts - low) / (high - low) * 10)
        self.state["battery"] = level


class Cloud3Wired(Driver):
    needs = ("feature", 0x20)
    settings = ("sidetone",)

    def _get(self, command):
        self.port.set_feature([0x20, command])
        time.sleep(0.02)
        return self.port.get_feature(0x20)

    def refresh(self):
        self.state["connected"] = True
        data = self._get(6)
        if data[1] == 6:
            self.state["sidetone"] = data[2] == 1

    def set(self, name, value):
        if value and self._get(5)[2] != 240:
            self.port.set_feature([0x20, 133, 240])
            self.port.set_feature([0x20, 135, 1])
        self.port.set_feature([0x20, 134, int(value)])
        time.sleep(0.05)
        self.refresh()


class Adapter(Driver):
    """HyperX Internal Wireless Audio Adapter and the headsets paired with it."""
    needs = ("out", 0x0C)
    settings = ("sidetone", "sidetone_volume", "auto_off", "muted")
    GET = {"battery": 13, "charging": 14, "auto_off": 3, "muted": 4, "sidetone": 5,
           "sidetone_volume": 6}

    def handle(self, data):
        if len(data) < 8 or data[0] not in (0x0C, 0x0D):
            return
        if data[1:3] == b"\x01\x01" and data[4] == 1:
            self.state["connected"] = data[5] == 1
        elif data[1:3] == b"\x02\x02":
            name = {v: k for k, v in self.GET.items()}.get(data[4])
            value = data[5]
            if name == "battery":
                if data[5] or data[6]:
                    self.state[name] = data[7]
            elif name in ("muted", "sidetone"):
                self.state[name] = value == 1
            elif name == "sidetone_volume":
                self.state[name] = value - 256 if value > 127 else value
            elif name:
                self.state[name] = value

    def _get(self, name):
        command = self.GET[name]
        self.ask([0x0C, 2, 2, 2, command], lambda d: len(d) > 4 and d[1] == 2 and d[4] == command)

    def refresh(self):
        self.state["connected"] = False
        self.ask([0x0C, 1, 1, 2, 1], lambda d: len(d) > 4 and d[1:3] == b"\x01\x01")
        if self.state["connected"]:
            for name in self.GET:
                self._get(name)

    def set(self, name, value):
        self.port.write([0x0C, 2, 2, 1, self.GET[name], value & 0xFF])
        time.sleep(0.1)
        self._get(name)


class Cloud3S(Driver):
    """Cloud III S Wireless, and Cloud MIX 2 with its own numbers."""
    needs = ("out", 0x0C)
    settings = ("sidetone", "auto_off", "muted")
    GET = {"connected": 2, "battery": 6, "charging": 72, "muted": 4, "sidetone": 22,
           "auto_off": 75}
    SET = {"muted": 1, "sidetone": 13, "auto_off": 74}
    EVENTS = {1: "battery", 3: "muted", 5: "sidetone", 10: "charging", 12: "connected"}
    CONNECTED = 2

    def handle(self, data):
        if len(data) < 9 or data[1:3] != b"\x02\x03":
            return
        if data[0] == 0x0D:
            name, value, rest = self.EVENTS.get(data[4]), data[5], data[6]
        elif data[0] == 0x0C and data[3] == 1:
            name = {v: k for k, v in self.GET.items()}.get(data[5])
            value, rest = data[6], data[7]
        else:
            return
        if not name or value == 0xFF:
            return
        if name == "connected":
            value = value == self.CONNECTED
        elif name in ("muted", "sidetone"):
            value = value == 1
        elif name == "auto_off":
            value = (value << 8 | rest) // 60
        self.state[name] = value

    def _get(self, name):
        command = self.GET[name]
        self.ask([0x0C, 2, 3, 1, 0, command],
                 lambda d: len(d) > 5 and d[0] == 0x0C and d[3] == 1 and d[5] == command)

    def refresh(self):
        self.state["connected"] = False
        for name in self.GET:
            self._get(name)
            if not self.state["connected"]:
                return

    def set(self, name, value):
        data = divmod(value * 60, 256) if name == "auto_off" else (int(value),)
        self.port.write([0x0C, 2, 3, 0, 0, self.SET[name], *data])
        time.sleep(0.1)
        self._get(name)


class Mix2(Cloud3S):
    settings = ("sidetone", "muted")
    GET = {"connected": 2, "battery": 6, "muted": 4, "sidetone": 22}
    SET = {"muted": 1, "sidetone": 13}
    EVENTS = {1: "battery", 3: "muted", 4: "connected"}
    CONNECTED = 1


class Buds(Driver):
    """Cloud MIX Buds: the battery of each bud. The lower one is shown."""
    needs = ("feature", 0x0C)
    poll = 30
    LINK, LINK_REPLY, BATTERY, BATTERY_REPLY = 2, None, 34, None

    def _exchange(self, command):
        self.port.set_feature([0x0C, 0x1E, command])
        time.sleep(0.2)
        return self.port.get_feature(0x0C)

    def refresh(self):
        data = self._exchange(self.LINK)
        ok = self.LINK_REPLY is None or data[0] == self.LINK_REPLY
        self.state["connected"] = ok and data[1] == 1
        if self.state["connected"]:
            data = self._exchange(self.BATTERY)
            levels = [v for v in data[1:3] if 0 < v <= 100]
            if levels and (self.BATTERY_REPLY is None or data[0] == self.BATTERY_REPLY):
                self.state["battery"] = min(levels)


class Buds2(Buds):
    LINK_REPLY, BATTERY, BATTERY_REPLY = 1, 6, 6


class Universal(Driver):
    """The protocol shared by all recent products."""
    needs = ("out", 0x10)
    settings = ("sidetone", "sidetone_volume", "auto_off", "muted")
    MODES = {"off": 0, "solid": 1, "breathing": 2, "wave": 3, "cycle": 4}
    POLLING = {8000: 1, 4000: 2, 2000: 4, 1000: 8, 500: 0x10, 250: 0x20, 125: 0x40}

    def __init__(self, port, model):
        super().__init__(port, model)
        self.auto_off = MINUTES if model.kind == "headset" else (1, 5, 10, 20, 30)
        self.audio = None

    def _call(self, *packet):
        """The reply comes back with the command id plus one, sub-command unchanged."""
        # The top bits of the sub-command name a second device behind the same dongle.
        reply = bytes([packet[0] + 1, packet[1]])
        return self.ask(packet, lambda d: d[:2] == reply)

    def handle(self, data):
        if len(data) < 12:
            return
        if data[0] == 0xFB:
            if data[1] == 10 and self.model.wireless:
                self.state["connected"] = bool(data[2])
            elif data[1] == 13:
                self.state["muted"] = bool(data[2])
            elif data[1] == 14:
                self.state["sidetone"] = not data[2]
        elif data[:2] == b"\x51\x02" and data[2] <= 100:
            self.state["battery"], self.state["charging"] = data[2], data[3]
        elif data[:2] == b"\x53\x01":
            self.state["connected"] = bool(data[2])
        elif data[:2] == b"\x55\x02":
            seconds = int.from_bytes(data[2:5], "little")
            if seconds:
                self.state["auto_off"] = max(1, round(seconds / 60))
        elif data[:2] == b"\x61\x02":
            self.audio = bytearray(data[4:18])
            self.state["muted"] = data[4] == 1
            self.state["sidetone"], self.state["sidetone_volume"] = data[8] == 1, data[9]

    def refresh(self):
        self.state["connected"] = not self.model.wireless
        if self.model.wireless:
            if not self._call(0x52, 1):
                # On a cable there may be no radio link to report.
                if not self._call(0x10, 1):
                    raise Offline
                self.state["connected"] = True
            if not self.state["connected"]:
                return
            self._call(0x50, 2)
            self._call(0x54, 2, 0)
        elif not self._call(0x10, 1):
            raise Offline
        if self.model.audio:
            self._call(0x60, 2)

    def set(self, name, value):
        if name == "auto_off":
            seconds = (value * 60).to_bytes(3, "little")
            self.ask([0x54, 1, 0, 0, *seconds], lambda d: d[0] == 0xFF)
            self._call(0x54, 2, 0)
            return
        # The device takes all sound settings at once: read them and change only one.
        self.audio = None
        self._call(0x60, 2)
        if not self.audio:
            raise Offline
        self.audio[{"muted": 0, "sidetone": 4, "sidetone_volume": 5}[name]] = int(value)
        self.ask([0x60, 1, *self.audio], lambda d: d[0] == 0xFF)
        self._call(0x60, 2)

    def set_light(self, light):
        effect = light["effect"]
        speed = max(1, round(1100 - light["speed"] * 10))
        color = bytes.fromhex(light["color"][1:])
        spectrum = effect in ("wave", "cycle")
        self.ask([0x42, 2, 0, 0, self.MODES[effect], *speed.to_bytes(2, "little"),
                  1 if effect == "wave" else 0, 0 if effect == "off" else 254 if spectrum else 1,
                  *(b"" if spectrum else color)], lambda d: d[0] == 0xFF)
        self.ask([0x40, 1, 0, 0, round(light["brightness"] * 2.55)], lambda d: d[0] == 0xFF)

    def set_mouse(self, mouse):
        packet = [0x32, 1, 0, 0, self.POLLING[mouse["polling"]], (1 << len(mouse["dpi"])) - 1,
                  mouse["stage"]]
        for dpi, color in zip(mouse["dpi"], DPI_COLORS):
            packet += [*(dpi // 50 - 1).to_bytes(2, "little"), *bytes.fromhex(color[1:])]
        self.ask(packet, lambda d: d[0] == 0xFF)


class Mouse65(Driver):
    """Pulsefire Dart, Haste Wireless and FPS Pro CD: 64-byte commands without report ids."""
    needs = ("out", 0)
    poll = 30
    MODES = {"solid": 0, "off": 0, "cycle": 0x12, "breathing": 0x20}
    DONGLES = {0x16E1, 0x068E, 0x028E}

    def _call(self, *packet):
        return self.ask([0, *packet], lambda d: d[1] == packet[0])

    def refresh(self):
        if self.port.node.pid in self.DONGLES:
            self.state["connected"] = False
            data = self._call(0x46)
            if data and len(data) > 5:
                self.state["connected"] = data[4] == 1 and data[5] == 1
            if not self.state["connected"]:
                return
        self.state["connected"] = True
        if self.model.battery:
            data = self._call(0x51)
            if data and len(data) > 6 and data[5] <= 100:
                self.state["battery"], self.state["charging"] = data[5], data[6]

    def set_light(self, light):
        color = bytes.fromhex(light["color"][1:])
        level = 0 if light["effect"] == "off" else light["brightness"]
        if self.model.flash:  # FPS Pro CD: wheel, logo, brightness
            self._call(0xD8, 0, 0, 6, *color, *color, level)
            return
        speed = 0 if light["effect"] == "solid" else 100 - light["speed"]
        self._call(0xD2, 0x20, self.MODES[light["effect"]], 8, *color, *color, level, speed)
        self._call(0xDE, 0xFF)

    def set_mouse(self, mouse):
        polling = {125: 0, 250: 1, 500: 2, 1000: 3}[mouse["polling"]]
        self._call(0xD0, 0, 0, 1, polling)
        self._call(0xD3, 1, 0, 1, (1 << len(mouse["dpi"])) - 1)
        for i, (dpi, color) in enumerate(zip(mouse["dpi"], DPI_COLORS)):
            # Dart counts in steps of 50, Haste Wireless in steps of 100.
            step = dpi // self.model.dpi_step
            self._call(0xD3, 2, i, 2, step & 0xFF, step >> 8)
            self._call(0xD3, 3, i, 3, *bytes.fromhex(color[1:]))
        self._call(0xD3, 0, 0, 1, mouse["stage"])
        self._call(0xDE, 3 if self.model.dpi_step == 100 else 0xFF)


class Mkw100(Driver):
    """The keyboard stores 15 pages: one for each effect, then which one to play."""
    needs = ("feature", 0)
    MODES = {"breathing": 1, "cycle": 3, "solid": 4, "off": 4, "wave": 5}

    def refresh(self):
        self.state["connected"] = True

    def _command(self, command, extra=0):
        self.port.set_feature([0, 4, command, 0, 0, 0, 0, 0, 0, extra])
        time.sleep(0.03)
        data = self.port.get_feature(0)
        if data[2] != command or data[4] != 1:
            raise Offline

    def set_light(self, light):
        color = bytes(3) if light["effect"] == "off" else bytes.fromhex(light["color"][1:])
        level, speed = min(5, 1 + light["brightness"] // 20), 1 + light["speed"] * 4 // 100
        pages = [bytearray(65) for _ in range(15)]
        for page, mode in zip(pages, (1, 3, 4, 5, 8)):
            page[1], page[63], page[64] = mode, level, speed
        pages[0][2:17] = pages[4][2:17] = color * 5
        pages[2][2:5] = color
        for page in pages[5:14]:
            page[1:65:4] = b"\x80" * 16
        pages[14][1], pages[14][2] = self.MODES[light["effect"]], 5
        pages[14][63], pages[14][64] = 0xAA, 0x55
        self._command(10, 15)
        for page in pages:
            self.port.set_feature(page)
            time.sleep(0.006)
        self._command(2)


# The products

class Model:
    def __init__(self, name, kind, driver=None, ids=(), interface=None, wireless=False,
                 frame=None, light=(), dpi=0, polling=(1000, 500, 250, 125), dpi_step=50,
                 battery=False, audio=False, flash=False, audio_ids=(), sidetone=(-5, 5)):
        self.name, self.kind, self.driver = "HyperX " + name, kind, driver
        self.ids, self.audio_ids = tuple(ids), tuple(ids) + tuple(audio_ids)
        self.interface, self.wireless, self.frame = interface, wireless, frame
        self.light = EFFECTS if frame else tuple(light)
        self.dpi, self.polling, self.dpi_step = dpi, polling, dpi_step
        self.battery, self.audio, self.flash = battery or wireless, audio, flash
        self.sidetone = sidetone

    def pick(self, nodes):
        """The node that accepts this driver's reports, by NGENUITY's interface if possible."""
        good = [n for n in nodes if (n.vid, n.pid) in self.ids and
                (self.needs() in n.reports)]
        # A cable comes before the dongle: the lists put cable ids first.
        good.sort(key=lambda n: (self.ids.index((n.vid, n.pid)), n.interface != self.interface))
        return good[0] if good else None

    @property
    def settings(self):
        """What the user can change besides light and mouse settings."""
        found = self.driver.settings if self.driver else ()
        if self.driver is Universal:
            found = [s for s in found if (self.wireless if s == "auto_off" else self.audio)]
        return found

    def needs(self):
        if self.driver.needs:
            return self.driver.needs
        kind, packet = self.frame(lambda i, n: (0, 0, 0))[0]
        return kind, packet[0]


def K(*pids):
    return [(KINGSTON, p) for p in pids]


def H(*pids):
    return [(HP, p) for p in pids]


FAST = (8000, 4000, 2000, 1000, 500, 250, 125)
MID = FAST[1:]
KEYBOARD, MOUSE, HEADSET, MIC, MAT = "keyboard", "mouse", "headset", "microphone", "mousepad"


def new_mouse(name, ids, dpi=26000, polling=FAST[3:], wireless=True, interface=2):
    return Model(name, MOUSE, Universal, ids, interface, wireless, light=EFFECTS, dpi=dpi,
                 polling=polling)


MODELS = [
    # Headsets
    Model("Cloud III Wireless", HEADSET, Cloud3, H(0x05B7, 0x0C9D), 3, True),
    Model("Cloud II Core Wireless", HEADSET, Cloud3, H(0x0995, 0x069F), 3, True),
    Model("Cloud III S Wireless", HEADSET, Cloud3S, H(0x06BE, 0x02CC), 3, True),
    Model("Cloud III", HEADSET, Cloud3Wired, H(0x089D), 3),
    Model("Cloud Alpha 2 Wireless", HEADSET, Universal, H(0x08BE), 2, True, audio=True,
          audio_ids=H(0x0ABE), sidetone=(0, 20)),
    Model("Cloud Alpha Wireless", HEADSET, AlphaWireless, K(0x1743, 0x1765) + H(0x098D), 3, True),
    Model("Cloud Alpha S", HEADSET, ids=K(0x16ED) + H(0x0C91)),
    Model("Cloud II Wireless", HEADSET, Cloud2Kingston, K(0x1718) + H(0x0C8A), 3, True),
    Model("Cloud II Wireless + DTS", HEADSET, Dts, H(0x018B, 0x0696), 3, True),
    Model("Cloud Stinger 2 Wireless", HEADSET, Dts, H(0x0D93), 3, True),
    Model("Cloud Stinger Core Wireless", HEADSET, StingerCoreWireless, K(0x170B), 3, True),
    Model("Cloud Stinger Core", HEADSET, ids=K(0x1709)),
    Model("Cloud Stinger S", HEADSET, ids=K(0x1715)),
    Model("Cloud Flight 2", HEADSET, Universal, H(0x0AC1), 3, True, light=EFFECTS, audio=True,
          sidetone=(0, 20)),
    Model("Cloud Flight S", HEADSET, FlightS, K(0x16EA), 5, True),
    Model("Cloud Flight Wireless", HEADSET, CloudFlight, K(0x16C4, 0x1723, 0x1749) + H(0x0E90), 3,
          True),
    Model("Cloud MIX 2", HEADSET, Mix2, H(0x0FAE), None, True),
    Model("Cloud MIX Buds", HEADSET, Buds, H(0x078A), 3, True),
    Model("Cloud MIX Buds 2", HEADSET, Buds2, H(0x039E), 3, True),
    Model("Internal Wireless Audio Adapter", HEADSET, Adapter,
          H(0x099C, 0x0EBC, 0x0AA0, 0x089F, 0x0A9F, 0x08B7), 3, True),
    # Mice
    new_mouse("Pulsefire Haste 2", H(0x0B97), polling=FAST, wireless=False),
    new_mouse("Pulsefire Haste 2 Wireless", H(0x0F98, 0x0D97)),
    new_mouse("Pulsefire Haste 2 Pro", H(0x0CBD, 0x0ABD), polling=MID),
    new_mouse("Pulsefire Haste 2 Mini Wireless", H(0x0BA0, 0x0DA0)),
    new_mouse("Pulsefire Haste 2 Core", H(0x04B5), 8000, wireless=False),
    new_mouse("Pulsefire Haste 2 Core Wireless", H(0x0AB5), 12000),
    new_mouse("Pulsefire Haste 2 S", H(0x0AB8, 0x0BB8)),
    new_mouse("Pulsefire Fuse Wireless", H(0x0FBD), 12000),
    new_mouse("Pulsefire Saga", H(0x0EBE), polling=FAST, wireless=False),
    new_mouse("Pulsefire Saga Pro", H(0x04BF, 0x06BF), polling=MID),
    Model("Pulsefire Haste Wireless", MOUSE, Mouse65, H(0x048E, 0x028E), 2, True,
          light=("solid", "breathing", "cycle", "off"), dpi=16000, dpi_step=100),
    Model("Pulsefire Haste", MOUSE, Lights, K(0x1727) + H(0x0F8F), 3,
          frame=frame_blocks(1, 16, 2, tail=True)),
    Model("Pulsefire Dart", MOUSE, Mouse65, K(0x16E2, 0x16E1) + H(0x088E, 0x068E), 1, True,
          light=("solid", "breathing", "cycle", "off"), dpi=16000),
    Model("Pulsefire Surge", MOUSE, Lights, K(0x16D3) + H(0x0490), 1, frame=frame_surge),
    Model("Pulsefire Raid", MOUSE, Lights, K(0x16E4) + H(0x0290), 1, frame=frame_raid),
    Model("Pulsefire FPS Pro", MOUSE, Lights, K(0x16D7) + H(0x0E8F), 1,
          frame=frame_small_mouse(0xA0)),
    Model("Pulsefire FPS Pro 2", MOUSE, Mouse65, K(0x1729) + H(0x0693), 2,
          light=("solid", "off"), flash=True),
    Model("Pulsefire Core", MOUSE, Lights, K(0x16DE) + H(0x0D8F), 1,
          frame=frame_small_mouse(0xFF)),
    # Keyboards
    Model("Alloy Rise", KEYBOARD, Universal, H(0x0FA0), 2, light=EFFECTS),
    Model("Alloy Rise 75", KEYBOARD, Universal, H(0x02A1), 2, light=EFFECTS),
    Model("Alloy Rise 75 Wireless", KEYBOARD, Universal, H(0x0EB8, 0x01B9), 2, True,
          light=EFFECTS),
    Model("Origins 2 65", KEYBOARD, Universal, H(0x0CC2), 3, light=EFFECTS),
    Model("Eve 1800", KEYBOARD, Universal, H(0x08C2), 2, light=EFFECTS),
    Model("Alloy Origins", KEYBOARD, Lights, K(0x16E5) + H(0x0591), 3,
          frame=frame_blocks(144, 16, 9)),
    Model("Alloy Origins Core", KEYBOARD, Lights, K(0x16E6) + H(0x098F), 2,
          frame=frame_origins_core),
    Model("Alloy Origins 60", KEYBOARD, Lights, K(0x1734) + H(0x0C8E), 3,
          frame=frame_blocks(80, 16, 5)),
    Model("Alloy Origins 65", KEYBOARD, Lights, H(0x038F), 3, frame=frame_blocks(80, 16, 5)),
    Model("Alloy Elite 2", KEYBOARD, Lights, K(0x1711) + H(0x058F), 3,
          frame=frame_blocks(144, 16, 9)),
    Model("Alloy Elite RGB", KEYBOARD, Lights, K(0x16BE), 2, frame=frame_elite),
    Model("Alloy FPS RGB", KEYBOARD, Lights, K(0x16DC), 2, frame=frame_planes),
    Model("Alloy MKW100", KEYBOARD, Mkw100, K(0x1756) + H(0x0B8F), 0,
          light=EFFECTS),
    # Microphones
    Model("QuadCast S", MIC, Lights, K(0x171F) + H(0x0F8B, 0x048C, 0x068C, 0x0294, 0x028C, 0x0D8B),
          0, frame=frame_blocks(2, 16, 1, tail=True)),
    Model("QuadCast 2 S", MIC, Universal, H(0x02B5), 1, light=EFFECTS, audio_ids=H(0x0D84)),
    Model("QuadCast 2", MIC, Lights, H(0x09AF), 0, frame=frame_red_only,
          audio_ids=H(0x07B4, 0x07AF)),
    Model("DuoCast", MIC, Lights, H(0x098C), 0, frame=frame_blocks(14, 14, 1, tail=True),
          audio_ids=H(0x0A8C)),
    Model("SoloCast", MIC, ids=H(0x0592, 0x0992)),
    # Mouse pads
    Model("Pulsefire Mat", MAT, Lights, K(0x1741) + H(0x0F8D), 1,
          frame=frame_blocks(2, 16, 2, tail=True)),
    Model("FURY Ultra", MAT, Lights, K(0x1705) + H(0x0493), 0, frame=frame_blocks(24, 16, 2)),
]
BY_AUDIO = {i: m for m in MODELS for i in m.audio_ids}
Product = collections.namedtuple("Product", "model node sink source")


def find(nodes, sinks, sources):
    """The connected products, in the order of MODELS.

    sinks and sources are lists of {"name", "title", "id": (vid, pid) or None}.
    HyperX sound devices that are not in the list still get a page of their own.
    """
    found = {}
    for model in MODELS:
        node = model.pick(nodes) if model.driver else None
        if node:
            found[model.name] = [model, node, None, None]
    for place, devices in ((2, sinks), (3, sources)):
        for device in devices:
            model = BY_AUDIO.get(device["id"])
            if not model:
                title = device["title"]
                kind = MIC if any(w in title.lower() for w in ("cast", "microphone")) else HEADSET
                # A wireless headset can show its sound under another id than its controls.
                model = next((m for m, *rest in found.values()
                              if m.kind == kind and m.name.lower() == title.lower()), None)
                model = model or Model(title.removeprefix("HyperX "), kind)
            entry = found.setdefault(model.name, [model, None, None, None])
            entry[place] = entry[place] or device["name"]
    order = {m.name: i for i, m in enumerate(MODELS)}
    return [Product(*p) for _, p in sorted(found.items(),
                                           key=lambda i: order.get(i[0], len(order)))]


class Control(threading.Thread):
    """Owns one device. on_state(dict) and on_error(str) run on this thread."""

    def __init__(self, model, node, on_state, on_error, light=None, port=None):
        super().__init__(daemon=True)
        self.model, self.node, self.light = model, node, light
        self.on_state, self.on_error = on_state, on_error
        self.open = port or hid.Port
        self.commands = queue.Queue()
        self.stopping = threading.Event()

    def set(self, name, value):
        """name is a state name, 'light' or 'mouse'."""
        self.commands.put((name, value))

    def stop(self):
        self.stopping.set()

    def run(self):
        while not self.stopping.is_set():
            try:
                port = self.open(self.node)
            except OSError as e:
                self.on_error("permission" if isinstance(e, PermissionError) else "missing")
                self.stopping.wait(2)
                continue
            try:
                self._session(self.model.driver(port, self.model))
            except (OSError, *BAD_REPLY):
                self.on_error("missing")
                self.stopping.wait(2)
            finally:
                port.close()

    def _session(self, driver):
        next_poll, was_on, told = 0, False, None
        while not self.stopping.is_set():
            now = time.monotonic()
            if now >= next_poll:
                try:
                    driver.refresh()
                except Offline:
                    driver.state = {"connected": False}
                next_poll = time.monotonic() + driver.poll
            on = bool(driver.state.get("connected"))
            pending = {}
            while not self.commands.empty():
                name, value = self.commands.get_nowait()
                pending[name] = value
            if "light" in pending:
                self.light = pending["light"]
            if on and self.light and (not was_on or "light" in pending):
                self._try(driver.set_light, self.light)
            if on and "mouse" in pending:
                self._try(driver.set_mouse, pending["mouse"])
            for name, value in pending.items():
                if on and name in self.model.settings:
                    self._try(driver.set, name, int(value))
            if on and not was_on and told is not None:
                next_poll = 0  # it just woke up: read the rest
            was_on = on
            if driver.state != told or pending:
                told = dict(driver.state)
                self.on_state(dict(told))
            if on:
                driver.tick(now)
            streaming = on and driver.light and self.model.frame
            data = driver.port.read(0.02 if streaming else 0.1)
            if data:
                driver.handle(data)

    @staticmethod
    def _try(action, *args):
        try:
            action(*args)
        except (Offline, *BAD_REPLY):
            pass  # asleep, or something this model does not know
