"""HyperX Armada 25 and 27 over DDC/CI, talking to the I2C bus directly.

Codes 0xDC, 0xEB, 0xEC, 0xF4, 0xE4 and 0xE5 are HP's own; the others are standard.
Their values were taken from how NGENUITY talks to this monitor. To read a vendor
setting, a query value (high bit set) is written first and the code is then read.
"""
import ctypes
import fcntl
import os
import queue
import threading
import time

from i18n import tr

# EDID product numbers of the maker "HPN".
MODELS = {0x380C: "HyperX Armada 25", 0x380E: "HyperX Armada 25", 0x380F: "HyperX Armada 25",
          0x3810: "HyperX Armada 27", 0x3811: "HyperX Armada 27", 0x3812: "HyperX Armada 27"}
CUSTOM_RGB = 30  # Armada 25 only: the mode in which its red, green and blue count
INPUTS = {0x0F: "DisplayPort", 0x11: "HDMI 1", 0x12: "HDMI 2"}
MODES = {23: tr("Gaming"), 22: tr("Standard"), 19: tr("Warm"), 20: tr("Cool"), 26: tr("Cinema"), 0: tr("Native"), 24: tr("Vivid"),
         CUSTOM_RGB: tr("Custom Color")}
COLORS = {0: (tr("White"), "#ffffff"), 9: (tr("Red"), "#ff2020"), 2: (tr("Green"), "#20e040"),
          3: (tr("Blue"), "#3060ff"), 4: (tr("Yellow"), "#ffe020"), 5: (tr("Purple"), "#b040ff"),
          7: (tr("Orange"), "#ff9020"), 8: (tr("Black"), "#000000")}
CORNERS = {0: tr("Top left"), 1: tr("Top right"), 2: tr("Bottom left"), 3: tr("Bottom right")}
SHAPES = {1: tr("Dot"), 2: tr("Cross"), 4: tr("Cross outline"), 8: tr("Circle")}

# name: (code, base added when writing, query value or None)
FEATURES = {
    "mode": (0xDC, 0, 0x8000),
    "brightness": (0x10, 0, None),
    "contrast": (0x12, 0, None),
    "sharpness": (0x87, 0, None),
    "red": (0x16, 0, None),
    "green": (0x18, 0, None),
    "blue": (0x1A, 0, None),
    "response": (0xEB, 0, 0x8000),
    "freesync": (0xEC, 0, 0x8000),
    "fps_on": (0xF4, 0x0000, 0x8000),
    "fps_color": (0xF4, 0x0100, 0x8100),
    "fps_corner": (0xF4, 0x0200, 0x8200),
    "cross_on": (0xF4, 0x0A00, 0x8A00),
    "cross_color": (0xF4, 0x0B00, 0x8B00),
    "cross_shape": (0xF4, 0x1100, 0x9100),
    "cross_x": (0xE4, 0, None),
    "cross_y": (0xE5, 0, None),
    "input": (0x60, 0, None),
}
RESETS = {"reset_fps": (0xF4, 3), "reset_cross": (0xF4, 0x0A05), "reset_all": (0x04, 1)}
OSD_OPEN = 0xAAAA


class MonitorError(Exception):
    pass


class _Msg(ctypes.Structure):
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                ("len", ctypes.c_uint16), ("buf", ctypes.POINTER(ctypes.c_ubyte))]


class _Transfer(ctypes.Structure):
    _fields_ = [("msgs", ctypes.POINTER(_Msg)), ("count", ctypes.c_uint32)]


def _ioctl(fd, *messages):
    array = (_Msg * len(messages))(*messages)
    fcntl.ioctl(fd, 0x0707, _Transfer(array, len(messages)))


def find_monitors(drm="/sys/class/drm"):
    """[(connector, name, EDID)] of the connected Armada monitors."""
    found = []
    try:
        connectors = sorted(os.listdir(drm))
    except OSError:
        return found
    for connector in connectors:
        try:
            with open(f"{drm}/{connector}/edid", "rb") as f:
                edid = f.read(128)
        except OSError:
            continue
        # Bytes 8-9 are the maker (HPN), 10-11 the product.
        if len(edid) == 128 and edid[8:10] == b"\x22\x0e":
            name = MODELS.get(edid[10] | edid[11] << 8)
            if name:
                found.append((connector, name, edid))
    return found


def _is_display_bus(path):
    """Only buses of a graphics card: others reach memory and the mainboard."""
    try:
        with open(path + "/name") as f:
            if any(word in f.read().lower() for word in ("smu", "smbus", "designware")):
                return False
    except OSError:
        return False
    path = os.path.realpath(path)
    while path not in ("/", "/sys/devices"):
        try:
            with open(path + "/class") as f:
                return f.read().startswith("0x03")
        except OSError:
            path = os.path.dirname(path)
    return False


def find_bus(edid, i2c="/sys/class/i2c-dev"):
    """The bus whose monitor has this EDID."""
    denied = missing = True
    for name in sorted(os.listdir(i2c) if os.path.isdir(i2c) else (), key=lambda n: int(n[4:])):
        if not _is_display_bus(f"{i2c}/{name}/device"):
            continue
        missing = False
        try:
            fd = os.open("/dev/" + name, os.O_RDWR)
        except OSError:
            continue
        denied = False
        try:
            offset, data = (ctypes.c_ubyte * 1)(0), (ctypes.c_ubyte * 128)()
            _ioctl(fd, _Msg(0x50, 0, 1, offset), _Msg(0x50, 1, 128, data))
            if bytes(data) == edid:
                return "/dev/" + name
        except OSError:
            pass
        finally:
            os.close(fd)
    raise MonitorError(tr("No permission to control the monitor. Run the setup file again.")
                       if missing or denied else tr("Monitor not found"))


class Ddc:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)

    def close(self):
        os.close(self.fd)

    def _transfer(self, flags, data):
        buf = (ctypes.c_ubyte * len(data))(*data)
        msg = _Msg(0x37, flags, len(data), buf)
        _ioctl(self.fd, msg)
        time.sleep(0.05)
        return bytes(buf)

    def _send(self, payload):
        data = [0x51, 0x80 | len(payload), *payload]
        checksum = 0x6E
        for byte in data:
            checksum ^= byte
        self._transfer(0, data + [checksum])

    def write(self, code, value):
        for attempt in range(4):
            try:
                return self._send([3, code, value >> 8 & 0xFF, value & 0xFF])
            except OSError:
                time.sleep(0.05 * (attempt + 1))
        raise MonitorError(tr("The monitor is not responding"))

    def read(self, code):
        """Return (value, maximum), or None if the monitor lacks this code."""
        for attempt in range(4):
            try:
                self._send([1, code])
                r = self._transfer(1, [0] * 11)
                checksum = 0x50
                for byte in r[:10]:
                    checksum ^= byte
                if r[2] == 2 and r[4] == code and checksum == r[10]:
                    if r[3]:
                        return None
                    value, maximum = r[8] << 8 | r[9], r[6] << 8 | r[7]
                    if value == maximum == OSD_OPEN:
                        raise MonitorError(tr("Close the monitor's on-screen menu first"))
                    return value, maximum
            except OSError:
                pass
            time.sleep(0.05 * (attempt + 1))
        raise MonitorError(tr("The monitor is not responding"))

    def get(self, name):
        code, base, query = FEATURES[name]
        if query is not None:
            self.write(code, query)
        result = self.read(code)
        if result is None:
            return None
        value, maximum = result
        if name == "freesync":
            # Firmware uses either 0/1 or 6/7 for off/on.
            return value & 1, 1
        if name == "input":
            return value & 0xFF, maximum
        return value - base if code == 0xF4 else value, maximum

    def set(self, name, value):
        if name in RESETS:
            return self.write(*RESETS[name])
        code, base, query = FEATURES[name]
        if name == "freesync":
            self.write(code, query)
            current = self.read(code)
            value += 0 if current and current[0] in (0, 1) else 6
        self.write(code, base + value)


class Monitor(threading.Thread):
    """on_state({name: (value, maximum)}) and on_error(str) run on this thread."""

    def __init__(self, edid, on_state, on_error):
        super().__init__(daemon=True)
        self.edid = edid
        self.on_state, self.on_error = on_state, on_error
        self.commands = queue.Queue()
        self.state = {}

    def set(self, name, value=0):
        self.commands.put((name, int(value)))

    def refresh(self):
        self.commands.put(None)

    def stop(self):
        self.commands.put("stop")

    def run(self):
        ddc, failed = None, False
        self.refresh()
        while True:
            try:
                items = [self.commands.get(timeout=10 if failed else None)]
            except queue.Empty:
                items = [None]  # try again: the monitor may have been asleep or in its menu
            while not self.commands.empty():
                items.append(self.commands.get_nowait())
            if "stop" in items:
                if ddc:
                    ddc.close()
                return
            writes = dict(i for i in items if i)
            try:
                ddc = ddc or Ddc(find_bus(self.edid))
                reload_all = None in items
                # A mode carries its own picture settings, so it goes first.
                for name in sorted(writes, key=lambda n: n != "mode"):
                    if name in self.state and self.state[name][0] == writes[name]:
                        continue
                    print(f"monitor: {name} = {writes[name]}", flush=True)
                    ddc.set(name, writes[name])
                    if name == "mode" or name in RESETS:
                        time.sleep(0.5)
                        reload_all = True
                        self.state = {}
                    elif name != "input":
                        time.sleep(0.05)
                        self._read(ddc, name)
                for name in FEATURES if reload_all else ():
                    self._read(ddc, name)
                failed = False
                self.on_state(dict(self.state))
            except (OSError, MonitorError) as e:
                failed = True
                self.on_error(str(e))
                if ddc and not isinstance(e, MonitorError):
                    ddc.close()
                    ddc = None

    def _read(self, ddc, name):
        value = ddc.get(name)
        if value:
            self.state[name] = value
