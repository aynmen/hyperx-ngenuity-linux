"""Equalizer and virtual surround as a PipeWire filter in front of the headset.

With WirePlumber 0.5 or later it is a "smart filter": the headset stays the default
output. Older systems get an ordinary output called HyperX EQ, made the default.
Either way it runs all the time, so settings change without moving or pausing any
stream. "Off" means flat gains, not a stopped filter.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from devices import BY_AUDIO
from i18n import tr

PREFIX = "hyperx_linux"
UNIT = "hyperx-audio.service"
BANDS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
FLAT = [0.0] * len(BANDS)
_HERE = os.path.dirname(os.path.abspath(__file__))
LIMITER = os.path.join(_HERE, "limiter.so")
SURROUND = os.path.join(_HERE, "assets", "surround.wav")
BUILTIN = {
    "Bass Boost": [6, 5, 4, 2, 0, 0, 0, 0, 0, 0],
    "Bass Cut": [-6, -5, -4, -2, 0, 0, 0, 0, 0, 0],
    "Treble Boost": [0, 0, 0, 0, 0, 0, 2, 4, 5, 6],
    "Treble Cut": [0, 0, 0, 0, 0, 0, -2, -4, -5, -6],
    "Voice": [-4, -3, -1, 1, 3, 4, 3, 2, 0, -1],
    "Gaming": [-4, -3, -2, 0, 1, 2, 4, 5, 3, 1],
    "Music": [4, 3, 1, 0, -1, -1, 0, 2, 3, 4],
}
HOME = os.path.expanduser("~")
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME", HOME + "/.config")
CONFIG_DIR = os.path.join(CONFIG_HOME, "hyperx-linux")
UNIT_PATH = os.path.join(CONFIG_HOME, "systemd/user", UNIT)
CONF_PATH = os.path.join(CONFIG_DIR, "audio.conf")
LEVEL_PATH = os.path.join(CONFIG_DIR, "engine.json")
# Virtual speakers: input channel, angle (counter-clockwise from the front), level.
SPEAKERS = [("L", 30, 0.55), ("R", 330, 0.55), ("L", 110, 0.28), ("R", 250, 0.28)]


def run(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=10,
                              env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


class Engine:
    """What this system's PipeWire can do, found by trying.

    level 0 has everything, 1 leaves out the surround and 2 also the limiter: PipeWire
    can be built without the parts these need, and then the whole filter would refuse
    to start.
    """

    def __init__(self):
        self.version = self.smart = self.recent = None
        self.level = 0
        self.process = None  # the filter, on systems without systemd

    def detect(self):
        self.version = run("pipewire", "--version").stdout.strip().rsplit(" ", 1)[-1]
        self.recent = [int(n) for n in re.findall(r"\d+", self.version)[:2]] >= [1, 4]
        found = re.search(r"libwireplumber (\d+)\.(\d+)", run("wireplumber", "--version").stdout)
        self.smart = bool(found) and (int(found[1]), int(found[2])) >= (0, 5)
        try:
            with open(LEVEL_PATH) as f:
                saved = json.load(f)
            # A system update may bring the missing plugins: try again after one.
            self.level = saved["level"] if saved["version"] == self.version else 0
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def lower(self):
        self.level += 1
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(LEVEL_PATH, "w") as f:
            json.dump({"level": self.level, "version": self.version}, f)

    def reset(self):
        """Nothing worked, so the plugins were not the reason. Try everything next time."""
        self.level = 0
        if os.path.exists(LEVEL_PATH):
            os.remove(LEVEL_PATH)

    def surround(self):
        return self.level < 1 and os.path.exists(SURROUND)

    def limiter(self):
        return self.level < 2 and os.path.exists(LIMITER)


engine = Engine()


def preamp(gains):
    """The limiter catches peaks, so boosts keep the full volume.

    Without it, the input is lowered by the largest boost to avoid clipping.
    """
    return 1.0 if engine.limiter() else 10 ** (-max(0, *gains) / 20)


def controls(gains, wet):
    """Every live control of the graph. wet goes from 0 (stereo) to 1 (surround)."""
    values = {}
    for ch in "LR":
        values[f"pre{ch}:Gain 1"] = preamp(gains)
        for i, gain in enumerate(gains):
            values[f"{ch}{i}:Gain"] = gain
        values[f"mix{ch}:Gain 1"] = 1.0 - wet
        for n, (_, _, level) in enumerate(SPEAKERS, 2):
            values[f"mix{ch}:Gain {n}"] = level * wet
    return values


def _graph(gains, surround):
    values = controls(gains, float(surround and engine.surround()))
    nodes, links = [], []

    def node(name, kind, extra=""):
        own = " ".join(f'"{k.split(":")[1]}" = {v:.4f}' for k, v in values.items()
                       if k.split(":")[0] == name)
        nodes.append(f"{{ type = {kind} name = {name} {extra} control = {{ {own} }} }}")

    for ch in "LR":
        node(f"pre{ch}", "builtin", "label = mixer")
        previous = f"pre{ch}"
        for i, freq in enumerate(BANDS):
            nodes.append(
                f'{{ type = builtin name = {ch}{i} label = bq_peaking control = {{ '
                f'"Freq" = {freq}.0 "Q" = 1.41 "Gain" = {gains[i]:.4f} }} }}')
            links.append((f"{previous}:Out", f"{ch}{i}:In"))
            previous = f"{ch}{i}"
        node(f"mix{ch}", "builtin", "label = mixer")
        links.append((f"{previous}:Out", f"mix{ch}:In 1"))
    if engine.surround():
        for n, (ch, _, _) in enumerate(SPEAKERS, 2):
            for i, ear in enumerate("LR"):
                nodes.append(
                    f'{{ type = builtin name = s{n}{ear} label = convolver config = '
                    f'{{ filename = "{SURROUND}" channel = {2 * (n - 2) + i} }} }}')
                links.append((f"{ch}{len(BANDS) - 1}:Out", f"s{n}{ear}:In"))
                links.append((f"s{n}{ear}:Out", f"mix{ear}:In {n}"))
    outputs = '"mixL:Out" "mixR:Out"'
    if engine.limiter():
        nodes.append(f'{{ type = ladspa name = limiter plugin = "{LIMITER}" label = limiter }}')
        links += [("mixL:Out", "limiter:In L"), ("mixR:Out", "limiter:In R")]
        outputs = '"limiter:Out L" "limiter:Out R"'
    return ("nodes = [ " + "\n".join(nodes) + " ]\nlinks = [ " + "\n".join(
        f'{{ output = "{o}" input = "{i}" }}' for o, i in links) +
        ' ]\ninputs = [ "preL:In 1" "preR:In 1" ] outputs = [ ' + outputs + " ]")


def config(gains, surround, target, prefix=PREFIX):
    if engine.smart:
        capture = (f'filter.smart = true filter.smart.name = "{prefix}_eq" '
                   f'filter.smart.target = {{ node.name = "{target}" }}')
        playback = "node.passive = true"
    else:
        capture, playback = "", f'node.passive = true target.object = "{target}"'
    return f"""context.properties = {{ log.level = 2 }}
context.spa-libs = {{
  audio.convert.* = audioconvert/libspa-audioconvert
  support.* = support/libspa-support
}}
context.modules = [
  {{ name = libpipewire-module-rt flags = [ ifexists nofail ] }}
  {{ name = libpipewire-module-protocol-native }}
  {{ name = libpipewire-module-client-node }}
  {{ name = libpipewire-module-adapter }}
  {{ name = libpipewire-module-filter-chain
    args = {{
      node.description = "HyperX EQ"
      media.name = "HyperX EQ"
      filter.graph = {{ {_graph(gains, surround)} }}
      capture.props = {{
        node.name = "{prefix}_eq"
        media.class = Audio/Sink
        audio.position = [ FL FR ]
        {capture}
      }}
      playback.props = {{
        node.name = "{prefix}_eq_out"
        {playback}
        audio.position = [ FL FR ]
      }}
    }}
  }}
]
"""


def _devices(kind):
    """HyperX sound devices: name, title, (vendor, product) id, volume and mute."""
    try:
        entries = json.loads(run("pactl", "--format=json", "list", kind).stdout or "[]")
    except ValueError:
        return []
    found = []
    for e in entries:
        props = e.get("properties", {})
        name = e.get("name", "")
        title = props.get("device.product.name") or props.get("device.description") or \
            e.get("description") or name
        try:
            ident = (int(props["device.vendor.id"], 16), int(props["device.product.id"], 16))
        except (KeyError, ValueError):
            ident = None
        if name.startswith(PREFIX) or name.endswith(".monitor") or \
                not (ident in BY_AUDIO or "hyperx" in (name + title).lower()):
            continue
        percents = [int(v["value_percent"].rstrip("%")) for v in e.get("volume", {}).values()]
        found.append({"name": name, "title": title.strip(), "id": ident, "kind": kind[:-1],
                      "percent": max(percents, default=0), "muted": bool(e.get("mute"))})
    return found


def devices():
    return _devices("sinks"), _devices("sources")


def node_id(name):
    try:
        objects = json.loads(run("pw-dump", "Node").stdout or "[]")
    except ValueError:
        return None
    for o in objects:
        if o.get("info", {}).get("props", {}).get("node.name") == name:
            return o["id"]
    return None


def running(prefix=PREFIX):
    return node_id(f"{prefix}_eq") is not None


def _write_config(gains, surround, target):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONF_PATH + ".new", "w") as f:
        f.write(config(gains, surround, target))
    os.replace(CONF_PATH + ".new", CONF_PATH)


def _started_target():
    """The headset the running filter was set up for."""
    try:
        with open(CONF_PATH) as f:
            found = re.search(r'(?:node\.name|target\.object) = "((?!%s)[^"]+)"' % PREFIX, f.read())
    except OSError:
        return None
    return found and found[1]


def _ready(target):
    """Give the filter full volume: new outputs start lower, which would quieten everything.

    As an ordinary output it is what the user's volume keys change, so then this happens
    only while it takes over from the headset. Another output the user chose stays.
    """
    if not engine.smart and run("pactl", "get-default-sink").stdout.strip() != target:
        return
    run("pactl", "set-sink-volume", f"{PREFIX}_eq", "100%")
    run("pactl", "set-sink-mute", f"{PREFIX}_eq", "0")
    if not engine.smart:
        run("pactl", "set-default-sink", f"{PREFIX}_eq")


def _has_systemd():
    return run("systemctl", "--user", "show", "-p", "Version").returncode == 0


def _start():
    """(Re)start the filter with the current file. Returns an error or None."""
    pipewire = shutil.which("pipewire") or "/usr/bin/pipewire"
    if _has_systemd():
        unit = f"""[Unit]
Description=HyperX equalizer and surround
After=pipewire.service wireplumber.service
PartOf=pipewire.service

[Service]
ExecStart={pipewire} -c {CONF_PATH}
Restart=on-failure
RestartSec=2

[Install]
WantedBy=pipewire.service
"""
        os.makedirs(os.path.dirname(UNIT_PATH), exist_ok=True)
        with open(UNIT_PATH, "w") as f:
            f.write(unit)
        run("systemctl", "--user", "daemon-reload")
        run("systemctl", "--user", "enable", UNIT)
        r = run("systemctl", "--user", "restart", UNIT)
        error = r.stderr.strip() if r.returncode else None
    else:
        if engine.process:
            engine.process.terminate()
            engine.process.wait(5)
        engine.process = subprocess.Popen([pipewire, "-c", CONF_PATH], start_new_session=True,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        error = None
    for _ in range(30):
        if error or running():
            break
        time.sleep(0.1)
    return error or (None if running() else tr("The sound engine did not start"))


def ensure_running(gains, surround, target):
    """Start the filter for this headset if needed. Returns an error or None."""
    if engine.version is None:
        engine.detect()
        if "PipeWire" not in run("pactl", "info").stdout:
            engine.version = None
            return tr("The equalizer needs PipeWire, which is not running on this system.")
    was, same = running(), _started_target() == target
    _write_config(gains, surround, target)
    if was and same:
        _ready(target)
        return None
    error = _start()
    while error and engine.level < 2:
        engine.lower()
        _write_config(gains, surround, target)
        error = _start()
    if error:
        engine.reset()
    else:
        _ready(target)
    return error


def remove():
    """Stop the filter and take it out of the system."""
    run("systemctl", "--user", "disable", "--now", UNIT)
    if os.path.exists(UNIT_PATH):
        os.remove(UNIT_PATH)
        run("systemctl", "--user", "daemon-reload")
    if running():
        run("pkill", "-u", str(os.getuid()), "-f", f"pipewire -c {CONF_PATH}")


def apply(new, surround, old=None, old_surround=None, prefix=PREFIX, steps=8):
    """Glide from the old sound to the new one. Returns an error or None."""
    start = controls(old or new, float(surround if old_surround is None else old_surround))
    end = controls(new, float(surround))
    count = steps if start != end else 1
    for n in range(1, count + 1):
        values = [f'"{k}" {start[k] + (end[k] - start[k]) * n / count:.4f}' for k in end]
        # Old versions of pw-cli silently drop messages over 1 KB. Half is one channel.
        size = len(values) if engine.recent else len(values) // 2
        for first in range(0, len(values), size):
            params = " ".join(values[first:first + size])
            r = run("pw-cli", "set-param", f"{prefix}_eq", "Props", f"{{ params = [ {params} ] }}")
            # pw-cli succeeds even when there is no such node, and only prints an error.
            if r.returncode or "Error:" in r.stderr + r.stdout:
                return (r.stderr or r.stdout).strip()
    return None


def set_level(device, percent=None, muted=None):
    """device is an entry from devices()."""
    kind, name = device["kind"], device["name"]
    if percent is not None:
        run("pactl", f"set-{kind}-volume", name, f"{max(0, min(100, percent))}%")
    if muted is not None:
        run("pactl", f"set-{kind}-mute", name, "1" if muted else "0")


class Worker(threading.Thread):
    """Applies the newest requested sound; skips ones that were overtaken."""
    RETRY = 15

    def __init__(self, gains, surround, on_error):
        super().__init__(daemon=True)
        self.wanted = (list(gains), bool(surround))
        self.target = self.current = self.started = None
        self.on_error = on_error
        self.wake = threading.Event()

    def set(self, gains, surround):
        self.wanted = (list(gains), bool(surround))
        self.wake.set()

    def set_target(self, name):
        """The headset's output, or None while it is unplugged."""
        if name != self.target:
            self.target = name
            self.wake.set()

    def run(self):
        retries = 0
        while True:
            # At login the sound system may still be starting: try again a few times.
            if not self.wake.wait(self.RETRY if 0 < retries <= 5 else None):
                print("audio: trying again", flush=True)
            self.wake.clear()
            target, (gains, surround) = self.target, self.wanted
            if not target:
                continue
            try:
                error = None
                if target != self.started:
                    error = ensure_running(gains, surround, target)
                    self.current = None
                error = error or self._apply(gains, surround, target)
            except (OSError, subprocess.SubprocessError) as e:
                error = str(e)
            self.started = None if error else target
            retries = retries + 1 if error else 0
            self.current = (gains, surround)
            self.on_error(error or "")

    def _apply(self, gains, surround, target):
        error = apply(gains, surround, *(self.current or ()))
        if error:  # the filter was stopped: start it with the new sound
            return ensure_running(gains, surround, target)
        _write_config(gains, surround, target)  # used at the next login
        return None
