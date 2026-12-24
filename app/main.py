#!/usr/bin/env python3
"""HyperX NGENUITY Linux: an unofficial NGENUITY-style app for HyperX products."""
import contextlib
import os
import signal
import socket
import subprocess
import sys
import threading

from PySide6.QtCore import (
    QLibraryInfo, QLocale, QObject, QSize, QSocketNotifier, Qt, QTimer, QTranslator, Signal)
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QMenu, QPushButton,
    QScrollArea, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

import audio
import desktop
import devices
import hid
import monitor as mon
from drawer import ProfileDrawer
from i18n import LANGUAGES, language, rtl, tr
from pages import ASSETS, GearPage, HeadsetPage, MonitorPage
from store import Store, running_programs
from widgets import STYLE, Toggle, label, leading

SOCKET = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or audio.CONFIG_DIR,
                      desktop.APP_ID + ".socket")


class Bridge(QObject):
    """Carries worker-thread callbacks to the GUI thread."""
    state = Signal(dict)
    error = Signal(str)


class Scanner(threading.Thread):
    """Looks for devices that were plugged in or out. on_scan runs on this thread."""

    def __init__(self, on_scan):
        super().__init__(daemon=True)
        self.on_scan = on_scan
        self.awake = threading.Event()  # set while the window is visible
        self.now = threading.Event()

    def run(self):
        while True:
            try:
                self.scan()
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                print(f"scan: {e}", file=sys.stderr, flush=True)  # the next one may work
            self.now.wait(1.5 if self.awake.is_set() else 5)
            self.now.clear()

    def scan(self):
        sinks, sources = audio.devices()
        nodes = hid.nodes(devices.VENDORS)
        self.on_scan({"products": devices.find(nodes, sinks, sources), "sinks": sinks,
                      "sources": sources, "monitors": mon.find_monitors()})


class Scans(QObject):
    found = Signal(dict)


class Item:
    """One connected product: its page, its menu button and its worker."""

    def __init__(self, key, name, kind, page):
        self.key, self.name, self.kind, self.page = key, name, kind, page
        self.node = self.worker = self.button = None
        self.bridge = Bridge()
        self.bridge.state.connect(page.update_state)
        self.bridge.error.connect(page.show_error)


class Window(QWidget):
    def __init__(self):
        super().__init__(objectName="window")
        self.setWindowTitle(desktop.NAME)
        self.resize(1120, 740)
        self.store = Store()
        self.active_game, self.before_game = None, None
        self.items, self.shown = {}, []
        self.sounds = {}
        self.target = None
        self.audio_bridge = Bridge()
        self.audio_error = ""
        self.sound = audio.Worker(self.store.gains(), self.store.surround,
                                  self.audio_bridge.error.emit)
        self.audio_bridge.error.connect(self.show_audio_error)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._sidebar())
        main = QVBoxLayout()
        main.setSpacing(0)
        root.addLayout(main, 1)
        main.addLayout(self._header())
        self.stack = QStackedWidget()
        self.stack.addWidget(self._empty())
        main.addWidget(self.stack, 1)
        self.drawer = ProfileDrawer(self)
        self.drawer.hide()
        self.presets.toggled.connect(self.drawer.setVisible)
        root.addWidget(self.drawer)
        self.current = None
        self.show_item(None)

        self.sound.start()
        self.scans = Scans()
        self.scans.found.connect(self.scanned)
        self.scanner = Scanner(self.scans.found.emit)
        self.scanner.start()
        self.games = QTimer(self, interval=4000)
        self.games.timeout.connect(self.check_games)
        self.games.start()

    # Layout

    def _sidebar(self):
        side = QFrame(objectName="side")
        side.setFixedWidth(220)
        box = QVBoxLayout(side)
        box.setContentsMargins(0, 22, 0, 16)
        box.setSpacing(2)
        for text, name in (("NGENUITY LINUX", "brand"), (tr("Connected Products"), "heading")):
            w = label(text, name)
            w.setContentsMargins(14, 0, 14, 12)
            w.setAlignment(leading())
            box.addWidget(w)
        self.nav = QButtonGroup(self)
        self.nav_box = QVBoxLayout()
        self.nav_box.setSpacing(2)
        self.nav_box.addStretch()
        inner = QWidget(objectName="navlist")
        inner.setLayout(self.nav_box)
        self.nav_box.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea(widgetResizable=True, objectName="navarea")
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(inner)
        box.addWidget(area, 1)
        self.startup = Toggle(tr("Start with the computer"))
        self.startup.setChecked(desktop.starts_with_computer())
        self.startup.clicked.connect(desktop.start_with_computer)
        row = QHBoxLayout()
        row.setContentsMargins(14, 8, 14, 10)
        text = label(tr("Start with the computer"))
        text.setWordWrap(True)
        row.addWidget(text, 1)
        row.addWidget(self.startup)
        box.addLayout(row)
        w = label(tr("Language"))
        w.setContentsMargins(14, 0, 14, 0)
        box.addWidget(w)
        self.language = QComboBox()
        self.language.setAccessibleName(tr("Language"))
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(language()))
        self.language.activated.connect(self.change_language)
        row = QHBoxLayout()
        row.setContentsMargins(14, 4, 14, 0)
        row.addWidget(self.language)
        box.addLayout(row)
        return side

    def _header(self):
        box = QVBoxLayout()
        box.setContentsMargins(20, 10, 20, 0)
        box.setSpacing(4)
        self.device = label("", "device")
        self.device.setAlignment(leading())
        box.addWidget(self.device)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.tabs = QButtonGroup(self)
        for i in range(2):
            button = QPushButton(objectName="tab", checkable=True)
            self.tabs.addButton(button, i)
            row.addWidget(button)
        self.tabs.idClicked.connect(self.show_tab)
        row.addStretch()
        self.factory = QPushButton(tr("Factory Reset"), objectName="tool")
        self.factory.clicked.connect(lambda: self.current.page.factory_reset())
        row.addWidget(self.factory)
        self.presets = QPushButton(tr("Profiles"), objectName="tool", checkable=True)
        row.addWidget(self.presets)
        box.addLayout(row)
        return box

    @staticmethod
    def _empty():
        page = QWidget()
        box = QVBoxLayout(page)
        title = label(tr("No HyperX products are connected"), "big")
        title.setAlignment(Qt.AlignCenter)
        text = label(tr("Plug in a HyperX headset, mouse, keyboard, microphone, mouse pad or "
                        "monitor. It appears here by itself."), "dim")
        text.setAlignment(Qt.AlignCenter)
        box.addStretch()
        box.addWidget(title)
        box.addWidget(text)
        box.addStretch()
        return page

    # Devices

    def scanned(self, scan):
        self.sounds = {d["name"]: d for d in scan["sinks"] + scan["sources"]}
        shown = []
        for product in scan["products"]:
            model = product.model
            item = self.items.get(model.name)
            if not item:
                page = HeadsetPage(model, self.store, self.sound) if model.kind == "headset" \
                    else GearPage(model, self.store)
                item = self._add(model.name, model.name, model.kind, page)
                if model.kind == "headset":
                    page.error.setText(self.audio_error)
            self._connect(item, model, product.node)
            shown.append(item)
        for connector, name, edid in scan["monitors"]:
            key = f"{name} {connector}"
            item = self.items.get(key)
            if not item:
                page = MonitorPage(None, armada25=name.endswith("25"))
                item = self._add(key, name, "monitor", page)
            if not item.worker:
                item.worker = item.page.monitor = mon.Monitor(
                    edid, item.bridge.state.emit, item.bridge.error.emit)
                item.worker.start()
            shown.append(item)
        for item in self.items.values():
            if item not in shown and item.worker:
                item.worker.stop()
                item.worker = item.node = item.page.control = None
        # The first headset that is plugged in gets the equalizer.
        target = next((p.sink for p in scan["products"] if p.model.kind == "headset" and p.sink),
                      None)
        self.target = target
        self.sound.set_target(target)
        for product in scan["products"]:
            page = self.items[product.model.name].page
            page.set_sound(self.sounds.get(product.sink), self.sounds.get(product.source))
            if product.model.kind == "headset":
                page.set_target(product.sink is not None and product.sink == target)
        if shown != self.shown:
            self._fill_nav(shown)

    def _add(self, key, name, kind, page):
        item = self.items[key] = Item(key, name, kind, page)
        self.stack.addWidget(page)
        return item

    def _connect(self, item, model, node):
        if node is item.node:
            return
        if item.worker:
            item.worker.stop()
        item.node = node
        item.worker = item.page.control = None
        if node:
            item.worker = item.page.control = devices.Control(
                model, node, item.bridge.state.emit, item.bridge.error.emit,
                self.store.gear.get(model.name, {}).get("light"))
            item.worker.start()

    def _fill_nav(self, shown):
        for item in self.shown:
            self.nav.removeButton(item.button)
            item.button.deleteLater()
            item.button = None
        self.shown = shown
        for i, item in enumerate(shown):
            button = QPushButton(QIcon(os.path.join(ASSETS, f"nav_{item.kind}.svg")),
                                 "  " + item.name.removeprefix("HyperX "), objectName="nav",
                                 checkable=True)
            button.setIconSize(QSize(20, 20))
            button.setToolTip(item.name)
            button.clicked.connect(lambda _=0, item=item: self.show_item(item))
            self.nav.addButton(button)
            self.nav_box.insertWidget(i, button)
            item.button = button
        self.show_item(self.current if self.current in shown else shown[0] if shown else None)

    def show_audio_error(self, text):
        self.audio_error = text
        for item in self.items.values():
            if item.kind == "headset":
                item.page.error.setText(text)

    def show_item(self, item):
        self.current = item
        tabs = item.page.tabs if item else []
        for i in range(2):
            self.tabs.button(i).setVisible(i < len(tabs))
            if i < len(tabs):
                self.tabs.button(i).setText(tabs[i])
        self.device.setText(item.name if item else "")
        self.factory.setVisible(bool(item) and item.kind == "monitor")
        if item:
            self.stack.setCurrentWidget(item.page)
            item.button.setChecked(True)
            self.show_tab(item.page.stack.currentIndex())
        else:
            self.stack.setCurrentIndex(0)

    def show_tab(self, index):
        self.tabs.button(index).setChecked(True)
        self.current.page.stack.setCurrentIndex(index)

    # Profiles

    def _first(self, kind):
        return next((i.page for i in self.shown if i.kind == kind), None)

    def capture(self):
        """The current settings as a profile. The input source is left out on purpose."""
        page, screen = self._first("headset"), self._first("monitor")
        headset = {k: int(page.state[k]) for k in ("sidetone_volume", "auto_off")
                   if k in page.state} if page else {}
        levels = {k: device["percent"] for k, device in
                  (("volume", page.sink), ("mic", page.source)) if device} if page else {}
        monitor = {k: v[0] for k, v in screen.state.items()
                   if k not in ("input", "freesync")} if screen else {}
        return {"game": "", "eq_on": self.store.eq_on, "surround": self.store.surround,
                "eq": self.store.eq, "gains": [float(g) for g in
                                               self.store.presets()[self.store.eq]],
                "headset": headset, "monitor": monitor, "levels": levels,
                "gear": {k: dict(v) for k, v in self.store.gear.items()}}

    def apply_profile(self, profile):
        name = profile["eq"]
        existing = self.store.presets().get(name)
        if existing is None or [float(g) for g in existing] != profile["gains"]:
            # The preset was deleted or edited since: bring back the saved sound.
            name = self.store.free_name(name, self.store.presets())
            self.store.custom[name] = profile["gains"]
        self.store.eq, self.store.eq_on = name, profile["eq_on"]
        self.store.surround = profile["surround"]
        self.store.save()
        self.sound.set(self.store.gains(), self.store.surround)
        for item in self.shown:
            if item.kind == "headset":
                item.page.follow_store()
            if item.kind != "monitor":
                item.page.apply_gear(profile["gear"].get(item.name, {}))
        page, screen = self._first("headset"), self._first("monitor")
        if page:
            for key, value in profile["headset"].items():
                if key in ("sidetone_volume", "auto_off") and page.state.get(key) != value:
                    page.send(key, value)
            for key, device in (("volume", page.sink), ("mic", page.source)):
                if key in profile["levels"]:
                    page.set_level(device, percent=profile["levels"][key])
        if screen:
            for key, value in profile["monitor"].items():
                current = screen.state.get(key)
                if key in mon.FEATURES and key not in ("input", "freesync") and \
                        current and current[0] != value:
                    screen.monitor.set(key, value)

    def check_games(self):
        # A restart would forget the settings to return to after the game.
        self.language.setEnabled(not self.active_game)
        linked = {p["game"].lower(): p for p in self.store.profiles.values() if p["game"]}
        if not linked and not self.active_game:
            return
        running = running_programs()
        if self.active_game and self.active_game not in running:
            self.active_game = None
            self.apply_profile(self.before_game)
        if not self.active_game:
            for game, profile in linked.items():
                if game in running:
                    self.before_game = self.capture()
                    self.active_game = game
                    self.apply_profile(profile)
                    break

    # Window

    def change_language(self, index):
        """Save the choice and restart the app; the sound runs in its own service."""
        code = self.language.itemData(index)
        if code == language():
            return
        self.store.language = code
        self.store.save()
        self.stop()
        forget_socket()
        os.environ.pop("HYPERX_LANG", None)  # it would win over the saved choice
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])

    def stop(self):
        workers = [i.worker for i in self.items.values() if i.worker]
        for w in workers:
            w.stop()
        for w in workers:
            w.join(2)

    def open(self):
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event):
        self.startup.setChecked(desktop.starts_with_computer())
        self.scanner.awake.set()
        self.scanner.now.set()
        super().showEvent(event)

    def hideEvent(self, event):
        self.scanner.awake.clear()
        super().hideEvent(event)

    def closeEvent(self, event):
        """With a tray icon the app stays there, so game profiles and lights go on."""
        event.accept()
        if not QSystemTrayIcon.isSystemTrayAvailable():
            QApplication.quit()


def set_language(app):
    """Set the layout direction and translate Qt's own buttons and dialogs."""
    app.setLayoutDirection(Qt.RightToLeft if rtl() else Qt.LeftToRight)
    locale = QLocale({"pt": "pt_BR", "zh": "zh_CN"}.get(language(), language()))
    QLocale.setDefault(locale)
    translator = QTranslator(app)
    if translator.load(locale, "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)


def tell_running(message):
    """Send a message to the copy that is already running. False if there is none."""
    token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(1)
        try:
            s.connect(SOCKET)
            s.sendall(f"{message} {token}".encode())
            s.settimeout(8)
            while s.recv(64):  # it hangs up when done
                pass
        except OSError:
            return False
    return True


def forget_socket():
    with contextlib.suppress(FileNotFoundError):
        os.remove(SOCKET)


def listen(app, window):
    """Answer other copies of the app. Keep the returned objects."""
    os.makedirs(os.path.dirname(SOCKET), exist_ok=True)
    forget_socket()  # left over: nobody answered on it
    server = socket.socket(socket.AF_UNIX)
    server.bind(SOCKET)
    os.chmod(SOCKET, 0o600)
    server.listen(4)

    def connected():
        client, _ = server.accept()
        client.settimeout(1)
        try:
            message, _, token = client.recv(4096).decode(errors="replace").partition(" ")
        except OSError:
            message = ""
        if message == "show":
            # Wayland lets a window come to the front only with this token.
            if token:
                os.environ["XDG_ACTIVATION_TOKEN"] = token
            window.open()
        if message == "quit":
            app.quitting = client  # stays open until this copy is really gone
            app.quit()
        else:
            client.close()

    notifier = QSocketNotifier(server.fileno(), QSocketNotifier.Read, app)
    notifier.activated.connect(connected)
    return server, notifier


def tray_ready():
    """Is there a panel that shows tray icons yet?"""
    bus = QDBusConnection.sessionBus()
    return bus.isConnected() and bool(
        bus.interface().isServiceRegistered("org.kde.StatusNotifierWatcher").value())


def add_tray_later(app, window, tries):
    """At login the panel can start after us, and Qt looks for it only once."""
    if tray_ready() or not tries:
        app.tray = add_tray(app, window)
    else:
        QTimer.singleShot(2000, lambda: add_tray_later(app, window, tries - 1))


def add_tray(app, window):
    tray = QSystemTrayIcon(app.windowIcon(), app)
    tray.setToolTip(desktop.NAME)
    menu = QMenu()
    menu.addAction(tr("Open"), window.open)
    menu.addAction(tr("Quit"), app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda why: window.open() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    return tray, menu


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setApplicationName(desktop.NAME)
    app.setDesktopFileName(desktop.APP_ID)
    app.setQuitOnLastWindowClosed(False)
    if "--quit" in sys.argv:
        tell_running("quit")
        return
    hidden = "--hidden" in sys.argv
    if tell_running("hello" if hidden else "show"):
        return
    app.setWindowIcon(QIcon(desktop.ICON))
    set_language(app)
    app.setStyleSheet(STYLE)
    window = Window()
    app.server = listen(app, window)
    add_tray_later(app, window, 30 if hidden else 0)
    app.aboutToQuit.connect(window.stop)
    if not hidden:
        window.show()
    code = app.exec()
    forget_socket()
    # Worker threads may be waiting for a device; leave without them.
    sys.stdout.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
