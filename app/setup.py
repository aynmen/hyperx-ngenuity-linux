#!/usr/bin/env python3
"""The setup window: installs, repairs or removes the app for the current user.

Files go to the home folder. Only the permission to use the devices needs the
administrator, through the system's own password window.
"""
import os
import shutil
import signal
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QProgressBar, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget)

import audio
import desktop
import devices
from i18n import LANGUAGES, language, tr
from main import set_language, tell_running
from store import Store
from widgets import STYLE, label

SOURCE = os.path.dirname(desktop.HERE)  # holds "app" and "python"
APP = os.path.join(desktop.INSTALL_DIR, "app")
PYTHON = os.path.join(desktop.INSTALL_DIR, "python", "bin", "python3")
RULES = "/etc/udev/rules.d/70-hyperx-linux.rules"
MODULES = "/etc/modules-load.d/hyperx-linux.conf"
RELOAD = """udevadm control --reload
udevadm trigger --action=change --subsystem-match=hidraw
udevadm trigger --action=change --subsystem-match=i2c-dev
"""


def rules():
    """Let the person at the computer use HyperX devices and the monitor's control line."""
    lines = ["# HyperX NGENUITY Linux"]
    for vid, pid in sorted({i for m in devices.MODELS for i in m.ids}):
        lines.append(f'SUBSYSTEM=="hidraw", ATTRS{{idVendor}}=="{vid:04x}", '
                     f'ATTRS{{idProduct}}=="{pid:04x}", TAG+="uaccess"')
    lines.append('SUBSYSTEM=="i2c-dev", ATTRS{class}=="0x03*", TAG+="uaccess"')
    return "\n".join(lines) + "\n"


def allowed():
    try:
        with open(RULES) as f:
            return f.read() == rules()
    except OSError:
        return False


def as_admin(script):
    """Run a shell script as root after the system's password window. True on success."""
    try:
        return subprocess.run(["pkexec", "/bin/sh", "-c", script]).returncode == 0
    except OSError:
        return False


def allow_devices():
    return allowed() or as_admin(
        f"set -e\nmkdir -p {os.path.dirname(RULES)} {os.path.dirname(MODULES)}\n"
        f"cat > {RULES} <<'END'\n{rules()}END\nchmod 644 {RULES}\n"
        f"echo i2c-dev > {MODULES}\nchmod 644 {MODULES}\nset +e\nmodprobe i2c-dev\n{RELOAD}"
        "udevadm settle --timeout=5\nexit 0\n")


def desktop_folder():
    try:
        path = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True,
                              text=True).stdout.strip()
    except OSError:
        path = ""
    home = os.path.expanduser("~")
    path = path or os.path.join(home, "Desktop")
    # Without a desktop folder, xdg-user-dir answers with the home folder.
    return path if os.path.isdir(path) and path.rstrip("/") != home else None


def stop_app():
    tell_running("quit")


def install(startup, shortcut, progress):
    """Copy the app, then make it visible. Raises OSError when something fails."""
    new, old = desktop.INSTALL_DIR + ".new", desktop.INSTALL_DIR + ".old"
    for path in (new, old):
        shutil.rmtree(path, ignore_errors=True)
    parts = ("app", "python")
    total = sum(len(files) for p in parts for _, _, files in os.walk(os.path.join(SOURCE, p)))
    done = 0

    def copy(src, dst):
        nonlocal done
        shutil.copy2(src, dst)
        done += 1
        progress(done * 90 // max(1, total))

    for part in parts:
        shutil.copytree(os.path.join(SOURCE, part), os.path.join(new, part), symlinks=True,
                        copy_function=copy)
    for folder, _, _ in os.walk(new):
        os.chmod(folder, 0o755)  # the setup file itself is read-only
    stop_app()
    if os.path.isdir(desktop.INSTALL_DIR):
        os.rename(desktop.INSTALL_DIR, old)
    os.rename(new, desktop.INSTALL_DIR)
    shutil.rmtree(old, ignore_errors=True)
    run = desktop.command(APP, PYTHON)
    icon = os.path.join(APP, "assets", "icon.svg")
    remove = desktop.command(APP, PYTHON, "setup.py") + " --remove"
    menu = desktop.entry(run, icon, extra=f"""Actions=remove;

[Desktop Action remove]
Name={tr("Remove")}
Exec={remove}
""")
    desktop.write(desktop.MENU, menu)
    folder = desktop_folder()
    if folder:
        link = os.path.join(folder, desktop.APP_ID + ".desktop")
        if shortcut:
            desktop.write(link, desktop.entry(run, icon), 0o755)
        elif os.path.exists(link):
            os.remove(link)
    desktop.start_with_computer(startup, run, icon)
    store = Store()
    store.language = language()
    store.save()
    refresh_menu()
    progress(95)


def refresh_menu():
    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", os.path.dirname(desktop.MENU)],
                       capture_output=True)


def remove(settings):
    """Remove everything the setup and the app have put on this computer."""
    stop_app()
    audio.remove()
    desktop.start_with_computer(False)
    folder = desktop_folder()
    for path in (desktop.MENU, folder and os.path.join(folder, desktop.APP_ID + ".desktop")):
        if path and os.path.exists(path):
            os.remove(path)
    refresh_menu()
    if settings:
        shutil.rmtree(audio.CONFIG_DIR, ignore_errors=True)
    shutil.rmtree(desktop.INSTALL_DIR, ignore_errors=True)
    if os.path.exists(RULES) or os.path.exists(MODULES):
        as_admin(f"rm -f {RULES} {MODULES}\n{RELOAD}")


class Signals(QObject):
    progress = Signal(int)
    finished = Signal(str, bool)


class Setup(QWidget):
    def __init__(self, removing=False):
        super().__init__(objectName="window")
        self.setWindowTitle(desktop.NAME)
        self.setFixedWidth(560)
        self.signals = Signals()
        self.signals.progress.connect(self.show_progress)
        self.signals.finished.connect(self.show_result)
        self.installed = os.path.isdir(desktop.INSTALL_DIR)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(16)
        icon = label("")
        icon.setPixmap(QIcon(desktop.ICON).pixmap(64, 64))
        head.addWidget(icon)
        text = QVBoxLayout()
        text.addWidget(label(desktop.NAME, "big"))
        text.addWidget(label(tr("Unofficial app, not made by HP or HyperX."), "dim"))
        head.addLayout(text, 1)
        root.addLayout(head)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.stack.addWidget(self._start())
        self.stack.addWidget(self._working())
        self.stack.addWidget(self._result())
        self.stack.addWidget(self._remove())
        if removing:
            self.stack.setCurrentIndex(3)

    @staticmethod
    def _page():
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        return page, box

    @staticmethod
    def _buttons(box, *buttons):
        box.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        for text, action, main in buttons:
            button = QPushButton(text)
            button.setMinimumWidth(120)
            button.setDefault(main)
            if main:
                button.setStyleSheet("QPushButton { background: #0a84e0; }"
                                     "QPushButton:hover { background: #2a9af0; }")
            button.clicked.connect(action)
            row.addWidget(button)
        box.addLayout(row)

    def _start(self):
        page, box = self._page()
        row = QHBoxLayout()
        row.addWidget(label(tr("Language")))
        self.language = QComboBox()
        self.language.setAccessibleName(tr("Language"))
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(language()))
        self.language.activated.connect(self.change_language)
        row.addWidget(self.language, 1)
        box.addLayout(row)
        box.addWidget(label(tr("Already installed on this computer.") if self.installed else
                            tr("Controls HyperX headsets, mice, keyboards, microphones, mouse "
                               "pads and monitors."), "dim"))
        self.startup = QCheckBox(tr("Start with the computer"))
        self.startup.setChecked(not self.installed or desktop.starts_with_computer())
        self.shortcut = QCheckBox(tr("Shortcut on the desktop"))
        folder = desktop_folder()
        self.shortcut.setVisible(bool(folder))
        self.shortcut.setChecked(bool(folder) and (
            not self.installed or os.path.exists(os.path.join(folder, desktop.APP_ID + ".desktop"))))
        box.addWidget(self.startup)
        box.addWidget(self.shortcut)
        if not allowed():
            box.addWidget(label(tr("Your password will be asked for once, to allow access to "
                                   "the devices."), "dim"))
        if self.installed:
            self._buttons(box, (tr("Remove"), lambda: self.stack.setCurrentIndex(3), False),
                          (tr("Update or Repair"), self.install, True))
        else:
            self._buttons(box, (tr("Cancel"), self.close, False),
                          (tr("Install"), self.install, True))
        return page

    def _working(self):
        page, box = self._page()
        self.step = label("")
        self.bar = QProgressBar(textVisible=False)
        self.bar.setFixedHeight(8)
        self.bar.setStyleSheet("QProgressBar { background: #3a3a3a; border: 0; }"
                               "QProgressBar::chunk { background: #0a84e0; }")
        box.addWidget(self.step)
        box.addWidget(self.bar)
        box.addStretch()
        return page

    def _result(self):
        page, box = self._page()
        self.title = label("", "heading")
        self.note = label("", "dim")
        box.addWidget(self.title)
        box.addWidget(self.note)
        box.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        self.open = QPushButton(tr("Open"))
        self.open.clicked.connect(self.open_app)
        for b in (close, self.open):
            b.setMinimumWidth(120)
            row.addWidget(b)
        box.addLayout(row)
        return page

    def _remove(self):
        page, box = self._page()
        box.addWidget(label(tr("Remove the app from this computer?"), "heading"))
        self.settings = QCheckBox(tr("Also delete my presets and profiles"))
        box.addWidget(self.settings)
        self._buttons(box, (tr("Cancel"), self.close, False), (tr("Remove"), self.remove, True))
        return page

    def change_language(self, index):
        code = self.language.itemData(index)
        if code != language():
            os.environ["HYPERX_LANG"] = code
            os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

    def _run(self, text, work):
        self.step.setText(text)
        self.stack.setCurrentIndex(1)

        def target():
            try:
                work()
            except (OSError, shutil.Error, subprocess.SubprocessError) as e:
                self.signals.finished.emit(tr("It did not work: {error}").format(error=e), False)
        threading.Thread(target=target, daemon=True).start()

    def install(self):
        startup, shortcut = self.startup.isChecked(), self.shortcut.isChecked()

        def work():
            install(startup, shortcut, self.signals.progress.emit)
            note = tr("You can find it in the applications menu.") if allow_devices() else \
                tr("Access to the devices was not allowed. The equalizer works, but battery, "
                   "lighting and monitor settings need it. Open this file again to retry.")
            self.signals.finished.emit(tr("Installed") + "\n" + note, True)
        self._run(tr("Installing…"), work)

    def remove(self):
        settings = self.settings.isChecked()

        def work():
            remove(settings)
            self.signals.finished.emit(tr("Removed"), False)
        self._run(tr("Removing…"), work)

    def show_progress(self, value):
        self.bar.setValue(value)

    def show_result(self, text, can_open):
        title, _, note = text.partition("\n")
        self.title.setWordWrap(True)
        self.title.setText(title)
        self.note.setText(note)
        self.open.setVisible(can_open)
        self.stack.setCurrentIndex(2)

    def open_app(self):
        os.environ.pop("HYPERX_LANG", None)  # the app reads the saved choice
        QProcess.startDetached(PYTHON, [os.path.join(APP, "main.py")])
        self.close()

    def closeEvent(self, event):
        # Leaving halfway would leave half an app behind.
        if self.stack.currentIndex() == 1:
            event.ignore()
        else:
            event.accept()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    os.environ.pop("PYTHONHOME", None)
    app = QApplication(sys.argv)
    app.setApplicationName(desktop.NAME)
    app.setDesktopFileName(desktop.APP_ID)
    app.setWindowIcon(QIcon(desktop.ICON))
    set_language(app)
    app.setStyleSheet(STYLE)
    window = Setup("--remove" in sys.argv)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
