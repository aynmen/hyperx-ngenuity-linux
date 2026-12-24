"""Where the app lives on the system: menu entry, automatic start and paths."""
import os
import sys

NAME = "HyperX NGENUITY Linux"
APP_ID = "hyperx-linux"
HERE = os.path.dirname(os.path.abspath(__file__))
_HOME = os.path.expanduser("~")
CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME", _HOME + "/.config")
DATA_HOME = os.environ.get("XDG_DATA_HOME", _HOME + "/.local/share")
INSTALL_DIR = os.path.join(DATA_HOME, "hyperx-ngenuity-linux")
AUTOSTART = os.path.join(CONFIG_HOME, "autostart", APP_ID + ".desktop")
MENU = os.path.join(DATA_HOME, "applications", APP_ID + ".desktop")
ICON = os.path.join(HERE, "assets", "icon.svg")


def _quote(path):
    for char in '\\"`$':
        path = path.replace(char, "\\" + char)
    # Desktop files unescape twice, and % starts a field code.
    return '"' + path.replace("\\", "\\\\").replace("%", "%%") + '"'


def command(here=HERE, python=sys.executable, script="main.py"):
    return f"{_quote(python)} {_quote(os.path.join(here, script))}"


def entry(run, icon=ICON, comment="Control HyperX headsets, mice, keyboards and monitors", extra=""):
    return f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment={comment}
Exec={run}
Icon={icon}
Terminal=false
Categories=Settings;HardwareSettings;
StartupWMClass={APP_ID}
{extra}"""


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".new", "w") as f:
        f.write(text)
    os.chmod(path + ".new", mode)
    os.replace(path + ".new", path)


def starts_with_computer():
    return os.path.exists(AUTOSTART)


def start_with_computer(on, run=None, icon=ICON):
    """The app starts hidden: only its tray icon appears."""
    if on:
        write(AUTOSTART, entry((run or command()) + " --hidden", icon,
                               extra="X-GNOME-Autostart-enabled=true\n"))
    elif os.path.exists(AUTOSTART):
        os.remove(AUTOSTART)
