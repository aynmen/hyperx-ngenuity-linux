"""Saved settings: custom equalizer presets and profiles with linked games."""
import json
import os
import re

from audio import BANDS, BUILTIN, CONFIG_DIR, FLAT
from devices import DPI_COLORS, EFFECTS, Universal
from i18n import DEFAULT, LANGUAGES

PATH = os.path.join(CONFIG_DIR, "settings.json")
# Stored name; the app shows it translated.
OLD_EQ_NAME = "إعدادي السابق"
OLD_EQ = os.path.join(CONFIG_DIR, "eq.json")


def clean_gains(values):
    gains = [max(-12.0, min(12.0, float(v))) for v in values]
    if len(gains) != len(BANDS):
        raise ValueError("wrong number of bands")
    return gains


def clean_gear(gear):
    """Check the saved lighting and mouse settings of one product."""
    result = {}
    if "light" in gear:
        light = gear["light"]
        if light["effect"] not in EFFECTS or not re.fullmatch("#[0-9a-fA-F]{6}", light["color"]):
            raise ValueError("unknown light")
        result["light"] = {"effect": light["effect"], "color": light["color"],
                           **{k: max(0, min(100, int(light[k]))) for k in ("brightness", "speed")}}
    if "mouse" in gear:
        mouse = gear["mouse"]
        dpi = [max(100, min(26000, int(v))) for v in mouse["dpi"]]
        if not 0 < len(dpi) <= len(DPI_COLORS) or mouse["polling"] not in Universal.POLLING:
            raise ValueError("unknown mouse settings")
        result["mouse"] = {"dpi": dpi, "stage": max(0, min(len(dpi) - 1, int(mouse["stage"]))),
                           "polling": mouse["polling"]}
    return result


def clean_profile(profile):
    """Check a profile from a file; raises on anything unexpected."""
    result = {"game": str(profile.get("game", ""))[:200]}
    result["eq_on"] = bool(profile["eq_on"])
    result["surround"] = bool(profile["surround"])
    result["eq"] = str(profile["eq"])[:60]
    result["gains"] = clean_gains(profile["gains"])
    for part in ("headset", "monitor", "levels"):
        result[part] = {str(k): int(v) for k, v in profile.get(part, {}).items()}
    result["gear"] = {str(k): clean_gear(v) for k, v in profile.get("gear", {}).items()}
    return result


class Store:
    def __init__(self):
        self.eq_on, self.surround, self.eq = False, False, "Bass Boost"
        self.custom, self.profiles, self.gear = {}, {}, {}
        self.language = DEFAULT
        try:
            with open(PATH) as f:
                data = json.load(f)
            if data.get("language") in LANGUAGES:
                self.language = data["language"]
            self.eq_on, self.surround = bool(data["eq_on"]), bool(data["surround"])
            self.custom = {str(k): clean_gains(v) for k, v in data["custom"].items()}
            self.profiles = {str(k): clean_profile(v) for k, v in data["profiles"].items()}
            self.gear = {str(k): clean_gear(v) for k, v in data.get("gear", {}).items()}
            self.eq = data["eq"] if data["eq"] in self.presets() else "Bass Boost"
        except FileNotFoundError:
            self._import_old()
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            os.replace(PATH, PATH + ".broken")

    def _import_old(self):
        try:
            with open(OLD_EQ) as f:
                gains = clean_gains(json.load(f)["gains"])
        except (OSError, ValueError, KeyError, TypeError):
            return
        self.eq_on = any(gains)
        if self.eq_on:
            self.eq = next((n for n, g in BUILTIN.items() if g == gains), OLD_EQ_NAME)
            if self.eq not in BUILTIN:
                self.custom[self.eq] = gains

    def presets(self):
        return {**BUILTIN, **self.custom}

    def gains(self):
        """The gains to apply now: flat while the equalizer is off."""
        return [float(g) for g in self.presets()[self.eq]] if self.eq_on else list(FLAT)

    def free_name(self, base, taken):
        name, n = base, 2
        while name in taken:
            name, n = f"{base} {n}", n + 1
        return name

    def save(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(PATH + ".new", "w") as f:
            json.dump({"language": self.language, "eq_on": self.eq_on, "surround": self.surround,
                       "eq": self.eq,
                       "custom": self.custom, "profiles": self.profiles, "gear": self.gear},
                      f, ensure_ascii=False, indent=1)
        os.replace(PATH + ".new", PATH)


def running_programs():
    """Names of this user's running programs, for the game links."""
    names = set()
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid != os.getuid():
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                command = f.read().split(b"\0")[0].decode(errors="replace")
        except OSError:
            continue
        # Wine and Proton games show a Windows path here.
        name = command.replace("\\", "/").rsplit("/", 1)[-1]
        if name:
            names.add(name.lower())
    return names
