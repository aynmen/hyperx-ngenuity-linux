"""Make app/assets/surround.wav from the MIT KEMAR measurements in libmysofa.

One channel for each virtual speaker and ear: how a sound from there reaches that ear.
Usage: make_surround.py FILE.sofa. Needs libmysofa; run once, not on users' computers.
"""
import ctypes
import math
import os
import struct
import sys

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "app"))
from audio import SPEAKERS  # noqa: E402

RATE = 48000
lib = ctypes.CDLL("libmysofa.so.1")
lib.mysofa_open.restype = ctypes.c_void_p
length, error = ctypes.c_int(), ctypes.c_int()
sofa = lib.mysofa_open(sys.argv[1].encode(), ctypes.c_float(RATE), ctypes.byref(length),
                       ctypes.byref(error))
assert sofa, error.value
channels = []
for _, angle, _ in SPEAKERS:
    ir = (ctypes.c_float * (2 * length.value))()
    delays = ctypes.c_float(), ctypes.c_float()
    x, y = 1.4 * math.cos(math.radians(angle)), 1.4 * math.sin(math.radians(angle))
    lib.mysofa_getfilter_float(ctypes.c_void_p(sofa), ctypes.c_float(x), ctypes.c_float(y),
                               ctypes.c_float(0), ir, ctypes.byref(ir, 4 * length.value),
                               ctypes.byref(delays[0]), ctypes.byref(delays[1]))
    for ear in (0, 1):
        channels.append([0.0] * round(delays[ear].value * RATE)
                        + list(ir[ear * length.value:(ear + 1) * length.value]))
frames = max(map(len, channels))
channels = [c + [0.0] * (frames - len(c)) for c in channels]
data = b"".join(struct.pack(f"<{len(channels)}f", *f) for f in zip(*channels))
n = len(channels)
header = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 3, n,
                     RATE, RATE * n * 4, n * 4, 32, b"data", len(data))
with open(os.path.join(here, "..", "app", "assets", "surround.wav"), "wb") as f:
    f.write(header + data)
print(frames, "frames,", n, "channels, peaks", [round(max(map(abs, c)), 2) for c in channels],
      "energy", [round(math.sqrt(sum(v * v for v in c)), 2) for c in channels])
