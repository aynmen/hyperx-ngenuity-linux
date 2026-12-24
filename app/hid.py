"""Finding and talking to USB HID devices through /dev/hidraw*."""
import fcntl
import os
import re
import select

SYS = "/sys/class/hidraw"


def parse_reports(descriptor):
    """{(kind, report id): data bytes} with kind 'in', 'out' or 'feature'."""
    bits, size, count, rid, saved, i = {}, 0, 0, 0, [], 0
    while i < len(descriptor):
        prefix = descriptor[i]
        if prefix == 0xFE:  # long item
            i += 3 + (descriptor[i + 1] if i + 1 < len(descriptor) else 0)
            continue
        n = (0, 1, 2, 4)[prefix & 3]
        value = int.from_bytes(descriptor[i + 1:i + 1 + n], "little")
        tag = prefix & 0xFC
        if tag == 0x74:
            size = value
        elif tag == 0x94:
            count = value
        elif tag == 0x84:
            rid = value
        elif tag == 0xA4:
            saved.append((size, count, rid))
        elif tag == 0xB4 and saved:
            size, count, rid = saved.pop()
        elif tag in (0x80, 0x90, 0xB0):
            key = {0x80: "in", 0x90: "out", 0xB0: "feature"}[tag], rid
            bits[key] = bits.get(key, 0) + size * count
        i += 1 + n
    return {k: (v + 7) // 8 for k, v in bits.items()}


class Node:
    """One /dev/hidraw entry."""

    def __init__(self, path, vid, pid, interface, reports):
        self.path, self.vid, self.pid = path, vid, pid
        self.interface, self.reports = interface, reports


_known = {}


def nodes(vendors, sys=SYS):
    """The HID nodes of these USB vendors. Unchanged nodes come from a cache."""
    found = []
    try:
        names = os.listdir(sys)
    except OSError:
        return found
    for name in sorted(names):
        try:
            real = os.path.realpath(f"{sys}/{name}/device")
            key = (name, real)
            if key not in _known:
                with open(real + "/uevent") as f:
                    m = re.search(r"HID_ID=0003:0*([0-9A-F]{4}):0*([0-9A-F]{4})\b", f.read())
                node = None
                if m and int(m[1], 16) in vendors:
                    with open(real + "/report_descriptor", "rb") as f:
                        reports = parse_reports(f.read())
                    usb = re.search(r":\d+\.(\d+)/[^/]*$", real)
                    node = Node("/dev/" + name, int(m[1], 16), int(m[2], 16),
                                int(usb[1]) if usb else 0, reports)
                _known[key] = node
            if _known[key]:
                found.append(_known[key])
        except OSError:
            continue
    return found


class Port:
    """An open node. Packets start with the report id (0 when the device has none)."""

    def __init__(self, node):
        self.node = node
        self.fd = os.open(node.path, os.O_RDWR | os.O_NONBLOCK)

    def close(self):
        os.close(self.fd)

    def _packet(self, kind, data):
        size = self.node.reports.get((kind, data[0]))
        if size is None:
            raise ValueError(f"no {kind} report {data[0]:#x} on {self.node.path}")
        return bytes(data[:size + 1]).ljust(size + 1, b"\0")

    def write(self, data):
        os.write(self.fd, self._packet("out", data))

    def set_feature(self, data):
        packet = bytearray(self._packet("feature", data))
        fcntl.ioctl(self.fd, 0xC0004806 | len(packet) << 16, packet)

    def get_feature(self, report):
        packet = bytearray(self._packet("feature", [report]))
        fcntl.ioctl(self.fd, 0xC0004807 | len(packet) << 16, packet)
        return bytes(packet)

    def read(self, timeout):
        """One input report, or None. The first byte is always the report id."""
        if not select.select([self.fd], [], [], timeout)[0]:
            return None
        data = os.read(self.fd, 1024)
        numbered = any(k == "in" and r for k, r in self.node.reports)
        return data if numbered else b"\0" + data
