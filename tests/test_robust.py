"""Failures that must not stop the app for good. No real device or sound is touched."""
import os
import sys
import tempfile
import time
import unittest

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
os.environ["XDG_RUNTIME_DIR"] = os.environ["XDG_CONFIG_HOME"]
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import audio  # noqa: E402
import devices as d  # noqa: E402
import main  # noqa: E402


class Robust(unittest.TestCase):
    def test_short_reply_keeps_thread(self):
        model = next(m for m in d.MODELS if m.name == "HyperX Cloud Stinger Core Wireless")
        errors = []

        class Port:
            def __init__(self, node): self.node = node
            def close(self): pass
            def set_feature(self, data): pass
            def get_feature(self, report): return b"\xff\x00"
        c = d.Control(model, None, print, errors.append, port=Port)
        c.start()
        time.sleep(0.3)
        self.assertTrue(c.is_alive())
        self.assertEqual(errors[0], "missing")
        c.stop()

    def test_unknown_effect_is_skipped(self):
        d.Control._try(lambda: d.Mouse65.MODES["wave"])

    def test_scanner_survives_timeout(self):
        calls, scans, old = [], [], audio.devices

        def slow():
            calls.append(1)
            if len(calls) == 1:
                raise main.subprocess.TimeoutExpired("pactl", 10)
            return [], []
        audio.devices = slow
        try:
            s = main.Scanner(scans.append)
            s.awake.set()
            s.now.set()
            s.start()
            time.sleep(0.3)
            s.now.set()
            time.sleep(0.3)
        finally:
            audio.devices = old
        self.assertTrue(scans)

    def test_total_failure_keeps_surround(self):
        old = audio._start, audio.running, audio.run
        audio._start, audio.running = lambda: "broken", lambda: False
        audio.run = lambda *a: main.subprocess.CompletedProcess(a, 0, "PipeWire 1.6.0", "")
        try:
            self.assertEqual(audio.ensure_running(audio.FLAT, False, "x"), "broken")
        finally:
            audio._start, audio.running, audio.run = old
        self.assertEqual(audio.engine.level, 0)
        self.assertFalse(os.path.exists(audio.LEVEL_PATH))

    def test_sound_is_retried(self):
        old, tries, errors = audio.ensure_running, [], []
        audio.ensure_running = lambda *a: tries.append(1) or "not yet"
        try:
            w = audio.Worker(audio.FLAT, False, errors.append)
            w.RETRY = 0.05
            w.set_target("x")
            w.start()
            time.sleep(0.8)
        finally:
            audio.ensure_running = old
        self.assertEqual(len(tries), 6)


if __name__ == "__main__":
    unittest.main()
