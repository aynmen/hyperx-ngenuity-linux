"""The pages: one for headsets, one for monitors and one for all other gear."""
import os
import shutil
import time

from PySide6.QtCore import QLocale, QPointF, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QGridLayout, QHBoxLayout,
    QInputDialog, QListWidget, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget)

import audio
import monitor as mon
from devices import DPI_COLORS, shade
from i18n import tr
from store import OLD_EQ_NAME
from widgets import Column, Level, confirm, label

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
# Pictures placed here by the user replace the drawings.
PICTURES = os.path.join(audio.CONFIG_DIR, "pictures")
EQ_NAMES = {"Bass Boost": tr("Bass Boost"), "Bass Cut": tr("Bass Cut"), "Treble Boost": tr("Treble Boost"),
            "Treble Cut": tr("Treble Cut"), "Voice": tr("Voice"), "Gaming": tr("Gaming"),
            "Music": tr("Music"),
            # The name given to the sound imported from the first version of this app.
            OLD_EQ_NAME: tr("My previous preset")}


class Hero(QWidget):
    """The purple stage that shows the device."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(250)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#2a2440"))
        g.setColorAt(0.5, QColor("#3b2f63"))
        g.setColorAt(1, QColor("#211c33"))
        p.fillRect(self.rect(), g)
        self.draw(p)

    def draw(self, p):
        pass


def picture(name):
    pixmap = QPixmap(os.path.join(PICTURES, name))
    return None if pixmap.isNull() else pixmap


class DeviceHero(Hero):
    """The device with its battery, and a glow in the colour of its light."""

    def __init__(self, model):
        super().__init__()
        self.light, self.photo = None, None
        self.art = QSvgRenderer(os.path.join(ASSETS, f"{model.kind}.svg"))
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 18, 24, 18)
        self.status = label(tr("Connecting…") if model.driver else tr("Connected"), "dim")
        self.battery = label("", "big")
        self.charging = label("", "dim")
        for w in (self.battery, self.charging, self.status):
            box.addWidget(w)
        box.addStretch()
        self.timer = QTimer(self, interval=60)
        self.timer.timeout.connect(self.update)

    def set_light(self, light):
        self.light = light
        self.animate()

    def animate(self):
        moving = self.light and self.light["effect"] in ("breathing", "cycle", "wave")
        if moving and self.isVisible():
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def showEvent(self, event):
        self.animate()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def draw(self, p):
        size = self.photo.size() if self.photo else self.art.defaultSize()
        size = size.scaled(self.width() - 40, self.height() - 24, Qt.KeepAspectRatio)
        area = QRectF((self.width() - size.width()) / 2, 12, size.width(), size.height())
        if self.light:
            glow = QRadialGradient(area.center(), area.height() * 0.75)
            color = QColor(*shade(self.light, 0, time.monotonic()))
            color.setAlpha(170)
            glow.setColorAt(0, color)
            color.setAlpha(0)
            glow.setColorAt(1, color)
            p.fillRect(self.rect(), glow)
        if self.photo:
            p.drawPixmap(area, self.photo, QRectF(self.photo.rect()))
        else:
            self.art.render(p, area)

    def show_state(self, s):
        on = bool(s.get("connected"))
        self.status.setText(tr("Connected") if on else tr("The device is off or out of range"))
        self.battery.setText(f"{s['battery']}%" if on and "battery" in s else "")
        self.charging.setText("" if not on or "charging" not in s else
                              tr("Charging") if s["charging"] == 1 else
                              tr("Fully charged") if s["charging"] == 2 else tr("On battery"))


class MonitorHero(Hero):
    """The monitor with a preview of the FPS counter and the crosshair."""

    def __init__(self):
        super().__init__()
        self.state = {}
        self.wallpaper = picture("wallpaper.png")
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 18, 24, 18)
        self.status = label(tr("Reading the monitor settings…"), "dim")
        box.addWidget(self.status)
        box.addStretch()

    def draw(self, p):
        def value(name, default=0):
            return self.state.get(name, (default, 0))[0]

        height = self.height() - 70
        width = height * 16 / 9
        screen = QRectF((self.width() - width) / 2, 18, width, height)
        middle = screen.center().x()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0d0d0f"))
        p.drawRect(QRectF(middle - 9, screen.bottom(), 18, 32))
        p.drawRoundedRect(QRectF(middle - 60, screen.bottom() + 30, 120, 7), 3, 3)
        p.drawRoundedRect(screen.adjusted(-6, -6, 6, 10), 4, 4)
        if self.wallpaper:
            p.drawPixmap(screen, self.wallpaper, QRectF(self.wallpaper.rect()))
        else:
            g = QLinearGradient(screen.topLeft(), screen.bottomRight())
            for at, color in ((0, "#101833"), (0.45, "#5b2a86"), (0.7, "#c2315d"), (1, "#f39a4a")):
                g.setColorAt(at, QColor(color))
            p.fillRect(screen, g)
        p.setClipRect(screen)
        if value("fps_on"):
            p.setPen(QColor(mon.COLORS.get(value("fps_color"), ("", "#ffffff"))[1]))
            corner = value("fps_corner")
            side = Qt.AlignRight if corner % 2 else Qt.AlignLeft
            edge = Qt.AlignBottom if corner > 1 else Qt.AlignTop
            p.drawText(screen.adjusted(8, 5, -8, -5), side | edge | Qt.AlignAbsolute, "165")
        if value("cross_on"):
            # The position is the crosshair's top-left corner; it is about 54 px wide.
            c = QPointF(screen.x() + (value("cross_x") + 27) / 2560 * width,
                        screen.y() + (value("cross_y") + 27) / 1440 * height)
            color = QColor(mon.COLORS.get(value("cross_color"), ("", "#ff0000"))[1])
            shape = value("cross_shape")
            arms = [(QPointF(dx * 4, dy * 4), QPointF(dx * 12, dy * 12))
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            if shape & 2:
                if shape & 4:
                    p.setPen(QPen(QColor("#000000" if color != QColor("#000000")
                                         else "#ffffff"), 4))
                    for a, b in arms:
                        p.drawLine(c + a, c + b)
                p.setPen(QPen(color, 2))
                for a, b in arms:
                    p.drawLine(c + a, c + b)
            p.setPen(QPen(color, 2))
            p.setBrush(Qt.NoBrush)
            if shape & 8:
                p.drawEllipse(c, 9, 9)
            if shape & 1:
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                p.drawEllipse(c, 2, 2)


class EqDialog(QDialog):
    """Live 10-band editor for one custom preset."""
    changed = Signal(list)

    def __init__(self, parent, title, gains):
        super().__init__(parent)
        self.setWindowTitle(title)
        box = QVBoxLayout(self)
        box.addWidget(label(tr("Changes are heard right away and saved automatically."), "dim"))
        bands = QWidget()
        bands.setLayoutDirection(Qt.LeftToRight)
        grid = QGridLayout(bands)
        grid.setHorizontalSpacing(16)
        self.sliders, self.values = [], []
        for i, (freq, gain) in enumerate(zip(audio.BANDS, gains)):
            slider = QSlider(Qt.Vertical, minimum=-24, maximum=24)
            slider.setMinimumSize(26, 220)
            slider.setAccessibleName(f"{freq} Hz")
            slider.setValue(round(gain * 2))
            slider.valueChanged.connect(self._moved)
            value = label("", "dim")
            value.setWordWrap(False)
            value.setMinimumWidth(34)
            value.setAlignment(Qt.AlignCenter)
            name = f"{freq // 1000}k" if freq >= 1000 else str(freq)
            grid.addWidget(value, 0, i, Qt.AlignCenter)
            grid.addWidget(slider, 1, i, Qt.AlignHCenter)
            grid.addWidget(label(name), 2, i, Qt.AlignCenter)
            self.sliders.append(slider)
            self.values.append(value)
        box.addWidget(bands)
        row = QHBoxLayout()
        flat = QPushButton(tr("Flatten"))
        flat.clicked.connect(lambda: [s.setValue(0) for s in self.sliders])
        done = QPushButton(tr("Done"))
        done.setDefault(True)
        done.clicked.connect(self.accept)
        row.addWidget(done)
        row.addWidget(flat)
        row.addStretch()
        box.addLayout(row)
        self._show()

    def _show(self):
        for s, v in zip(self.sliders, self.values):
            v.setText(f"{s.value() / 2:+g}" if s.value() else "0")

    def _moved(self):
        self._show()
        self.changed.emit([s.value() / 2 for s in self.sliders])


class LightColumns(QWidget):
    """Effect, colour, brightness and speed. Nothing is sent before the first change."""
    changed = Signal(dict)
    EFFECTS = {"solid": tr("Solid"), "breathing": tr("Breathing"), "cycle": tr("Color Cycle"),
               "wave": tr("Wave"), "off": tr("Off")}
    SWATCHES = ("#ff0000", "#ff7a00", "#ffe000", "#00d040", "#00c8ff", "#0040ff", "#b000ff",
                "#ffffff")

    def __init__(self, model):
        super().__init__()
        self.light = {"effect": "solid", "color": "#ff0000", "brightness": 100, "speed": 50}
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        first = Column(tr("Effect"))
        self.effects = QButtonGroup(self)
        grid = first.add(QGridLayout())
        for i, effect in enumerate(model.light):
            button = QPushButton(self.EFFECTS[effect], checkable=True)
            button.setProperty("effect", effect)
            self.effects.addButton(button)
            grid.addWidget(button, i // 2, i % 2)
        self.effects.buttonClicked.connect(
            lambda b: self.change("effect", b.property("effect")))
        self.levels = {}
        for key, text in (("brightness", tr("Brightness")), ("speed", tr("Speed"))):
            level = first.add(Level(text, 0, 100))
            level.changed.connect(lambda v, k=key: self.change(k, v))
            self.levels[key] = level
        first.box.addStretch()
        row.addWidget(first, 1)
        second = Column(tr("Color"))
        grid = second.add(QGridLayout())
        self.colors = second
        for i, color in enumerate(self.SWATCHES):
            button = QPushButton()
            button.setAccessibleName(color)
            button.setFixedHeight(30)
            button.setStyleSheet(f"QPushButton {{ background: {color}; border: 2px solid #1f1f1f; }}"
                                 "QPushButton:hover, QPushButton:focus { border-color: #ffffff; }")
            button.clicked.connect(lambda _=0, c=color: self.change("color", c))
            grid.addWidget(button, i // 4, i % 4)
        self.pick = second.add(QPushButton(tr("Other Color…")))
        self.pick.clicked.connect(self.choose)
        second.box.addStretch()
        row.addWidget(second, 1)
        self.show_light(self.light)

    def show_light(self, light):
        self.light = dict(light)
        for button in self.effects.buttons():
            button.setChecked(button.property("effect") == light["effect"])
        for key, level in self.levels.items():
            level.show_value(light[key])
        self.colors.setEnabled(light["effect"] in ("solid", "breathing"))
        self.levels["speed"].setEnabled(light["effect"] not in ("solid", "off"))
        self.levels["brightness"].setEnabled(light["effect"] != "off")

    def change(self, key, value):
        self.show_light({**self.light, key: value})
        self.changed.emit(dict(self.light))

    def choose(self):
        color = QColorDialog.getColor(QColor(self.light["color"]), self, tr("Color"))
        if color.isValid():
            self.change("color", color.name())


class MouseColumn(Column):
    """DPI stages and the polling rate."""
    changed = Signal(dict)

    def __init__(self, model):
        super().__init__(tr("DPI Stages"))
        self.model = model
        self.mouse = {"dpi": [800, 1600, 3200], "stage": 1, "polling": 1000}
        self.group = QButtonGroup(self)
        self.rows = []
        for i, color in enumerate(DPI_COLORS):
            row = self.add(QHBoxLayout())
            pick = QPushButton(str(i + 1), checkable=True)
            pick.setAccessibleName(f"DPI {i + 1}")
            pick.setFixedWidth(40)
            pick.setStyleSheet(f"QPushButton {{ border-bottom: 4px solid {color}; }}")
            self.group.addButton(pick, i)
            spin = QSpinBox(minimum=100, maximum=model.dpi, singleStep=model.dpi_step)
            spin.setAccessibleName(f"DPI {i + 1}")
            spin.setKeyboardTracking(False)
            spin.setLocale(QLocale.c())  # the same digits as everywhere else
            spin.valueChanged.connect(self.edited)
            row.addWidget(pick)
            row.addWidget(spin, 1)
            self.rows.append((pick, spin))
        self.group.idClicked.connect(self.edited)
        row = self.add(QHBoxLayout())
        self.more, self.less = QPushButton("＋"), QPushButton("－")
        self.more.setAccessibleName(tr("New"))
        self.less.setAccessibleName(tr("Delete"))
        self.more.clicked.connect(lambda: self.resize_stages(1))
        self.less.clicked.connect(lambda: self.resize_stages(-1))
        row.addWidget(self.more)
        row.addWidget(self.less)
        self.add(label(tr("Polling Rate"), "heading"))
        self.polling = self.add(QComboBox())
        self.polling.setAccessibleName(tr("Polling Rate"))
        for rate in model.polling:
            self.polling.addItem(f"{rate} Hz", rate)
        self.polling.activated.connect(self.edited)
        self.timer = QTimer(self, singleShot=True, interval=400)
        self.timer.timeout.connect(lambda: self.changed.emit(dict(self.mouse)))
        self.show_mouse(self.mouse)

    def show_mouse(self, mouse):
        self.mouse = {**mouse, "dpi": list(mouse["dpi"])}
        count = len(mouse["dpi"])
        for i, (pick, spin) in enumerate(self.rows):
            pick.setVisible(i < count)
            spin.setVisible(i < count)
            pick.setChecked(i == mouse["stage"])
            if i < count:
                spin.blockSignals(True)
                spin.setValue(mouse["dpi"][i])
                spin.blockSignals(False)
        self.more.setEnabled(count < len(self.rows))
        self.less.setEnabled(count > 1)
        self.polling.setCurrentIndex(max(0, self.polling.findData(mouse["polling"])))

    def edited(self, *_):
        step = self.model.dpi_step
        count = len(self.mouse["dpi"])
        self.mouse = {"dpi": [spin.value() // step * step for _, spin in self.rows[:count]],
                      "stage": max(0, self.group.checkedId()),
                      "polling": self.polling.currentData()}
        self.timer.start()

    def resize_stages(self, by):
        dpi = self.mouse["dpi"]
        dpi = dpi + [min(self.model.dpi, dpi[-1] * 2)] if by > 0 else dpi[:-1]
        self.show_mouse({**self.mouse, "dpi": dpi, "stage": min(self.mouse["stage"], len(dpi) - 1)})
        self.timer.start()


class DevicePage(QWidget):
    """What every page for a USB product shares."""
    ERRORS = {"missing": tr("The device stopped responding. Plug it in again."),
              "permission": tr("No permission to use the device. Run the setup file again.")}

    def __init__(self, model, store):
        super().__init__()
        self.model, self.store = model, store
        self.control = None  # set while the device is plugged in
        self.state, self.sink, self.source = {}, None, None
        self.lights = self.mouse = None
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.hero = DeviceHero(model)
        root.addWidget(self.hero, 5)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 6)

    def add_lights(self):
        self.lights = LightColumns(self.model)
        self.lights.changed.connect(self.change_light)
        saved = self.store.gear.get(self.model.name, {}).get("light")
        if saved:
            self.lights.show_light(saved)
            self.hero.set_light(saved)
        return self.lights

    def send(self, name, value):
        if self.control:
            self.control.set(name, value)

    def remember(self, name, value):
        self.store.gear.setdefault(self.model.name, {})[name] = value
        self.store.save()
        self.send(name, value)

    def change_light(self, light):
        self.hero.set_light(light)
        self.remember("light", light)

    def apply_gear(self, gear):
        """Settings from a profile."""
        if self.lights and gear.get("light"):
            self.lights.show_light(gear["light"])
            self.change_light(gear["light"])
        if self.mouse and gear.get("mouse"):
            self.mouse.show_mouse(gear["mouse"])
            self.remember("mouse", gear["mouse"])

    def set_sound(self, sink, source):
        self.sink, self.source = sink, source

    def update_state(self, s):
        self.state = s
        self.hero.show_state(s)

    def show_error(self, reason):
        self.update_state({})
        self.hero.status.setText(self.ERRORS[reason])

    # Shared parts

    def add_mic(self, column):
        self.mic_on = column.toggle or column.heading(tr("Microphone"), tr("Microphone"))
        self.mic = column.add(Level(tr("Microphone"), 0, 100, title=False, delay=40))
        self.mic.changed.connect(lambda v: self.set_level(self.source, percent=v))
        self.mic_on.clicked.connect(self.toggle_mic)

    def set_level(self, device, **change):
        if device:
            audio.set_level(device, **change)

    def toggle_mic(self, on):
        if "muted" in self.model.settings:
            self.send("muted", not on)
        if on or "muted" not in self.model.settings:
            self.set_level(self.source, muted=not on)

    def show_mic(self):
        self.mic.setEnabled(bool(self.source))
        self.mic_on.setEnabled(bool(self.source))
        if self.source:
            self.mic.show_value(self.source["percent"])
            self.mic_on.setChecked(not (self.source["muted"] or self.state.get("muted")))

    def add_auto_off(self, column):
        column.add(label(tr("Auto Power Off"), "heading"))
        self.auto_off = column.add(QComboBox())
        self.auto_off.setAccessibleName(tr("Auto Power Off"))
        for minutes in (0, 10, 20, 30) if self.model.kind == "headset" else (1, 5, 10, 20, 30):
            self.auto_off.addItem(self.minutes(minutes), minutes)
        self.auto_off.setCurrentIndex(-1)
        self.auto_off.activated.connect(
            lambda i: self.send("auto_off", self.auto_off.itemData(i)))

    @staticmethod
    def minutes(n):
        # Arabic needs another word form for ten.
        return tr("Never") if n == 0 else tr("10 minutes") if n == 10 else \
            tr("{n} minutes").format(n=n)

    def show_auto_off(self):
        minutes = self.state.get("auto_off")
        self.auto_off.setEnabled(minutes is not None)
        if minutes is not None and not self.auto_off.view().isVisible():
            index = self.auto_off.findData(minutes)
            if index < 0:
                self.auto_off.addItem(self.minutes(minutes), minutes)
                index = self.auto_off.count() - 1
            self.auto_off.setCurrentIndex(index)


class GearPage(DevicePage):
    """Mice, keyboards, microphones and mouse pads."""

    def __init__(self, model, store):
        super().__init__(model, store)
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.mic = self.auto_off = None
        if model.kind == "microphone":
            column = Column(tr("Microphone"), tr("Microphone"))
            self.add_mic(column)
            column.box.addStretch()
            row.addWidget(column, 1)
        if model.dpi:
            self.mouse = MouseColumn(model)
            saved = store.gear.get(model.name, {}).get("mouse")
            if saved:
                self.mouse.show_mouse(saved)
            self.mouse.changed.connect(lambda m: self.remember("mouse", m))
            row.addWidget(self.mouse, 1)
        if model.light:
            row.addWidget(self.add_lights(), 2)
        if "auto_off" in model.settings:
            column = self.mouse or Column()
            self.add_auto_off(column)
            if not self.mouse:
                column.box.addStretch()
                row.addWidget(column, 1)
        if self.mouse:
            self.mouse.box.addStretch()
        area = QScrollArea(widgetResizable=True)
        area.setWidget(page)
        self.stack.addWidget(area)
        self.tabs = [tr("Settings")]
        if model.driver:
            self.update_state({})
            self.hero.status.setText(tr("Connecting…"))

    def set_sound(self, sink, source):
        super().set_sound(sink, source)
        if self.mic:
            self.show_mic()

    def update_state(self, s):
        super().update_state(s)
        on = bool(s.get("connected"))
        for w in (self.lights, self.mouse):
            if w:
                w.setEnabled(on)
        if self.auto_off:
            self.show_auto_off()


class HeadsetPage(DevicePage):
    def __init__(self, model, store, sound):
        super().__init__(model, store)
        self.sound = sound
        self.photos = {n: picture(f"headset_{n}.png") for n in ("red", "black")} \
            if model.name == "HyperX Cloud III Wireless" else {}
        self.hero.photo = self.photos.get("red")
        page = QWidget()
        lower = QHBoxLayout(page)
        lower.setContentsMargins(0, 0, 0, 0)
        lower.setSpacing(0)
        self.stack.addWidget(page)
        self.tabs = [tr("Audio")]
        if model.light:
            self.stack.addWidget(self.add_lights())
            self.tabs.append(tr("Lighting"))

        first = Column(tr("Volume"), tr("Volume"))
        self.volume_on = first.toggle
        self.volume = first.add(Level(tr("Volume"), 0, 100, title=False, delay=40))
        # The next heading belongs to the microphone, not to the volume.
        first.toggle = None
        self.add_mic(first)
        self.side_on = self.side = None
        if "sidetone" in self.model.settings:
            self.side_on = first.heading(tr("Mic Monitoring"), tr("Mic Monitoring"))
            self.side_on.clicked.connect(self.toggle_side)
        if "sidetone_volume" in self.model.settings:
            self.side = first.add(Level(tr("Mic Monitoring"), *model.sidetone, title=False))
            self.side.changed.connect(lambda v: self.send("sidetone_volume", v))
        self.side_note = first.add(label("", "error"))
        first.box.addStretch()
        lower.addWidget(first, 1)

        second = Column(tr("Spatial Sound"), tr("Spatial Sound"))
        self.surround = second.toggle
        self.surround.setChecked(store.surround)
        second.add(label(tr("Spreads the sound around you, like speakers in a room."), "dim"))
        self.auto_off = None
        if "auto_off" in self.model.settings:
            self.add_auto_off(second)
        second.box.addStretch()
        self.error = second.add(label("", "error"))
        devices = second.add(QPushButton(tr("System Sound Devices")))
        devices.clicked.connect(self.open_sound_settings)
        lower.addWidget(second, 1)

        third = Column(tr("Equalizer"), tr("Equalizer"))
        self.sound_columns = (self.surround, third)
        self.eq_on = third.toggle
        self.eq_on.setChecked(store.eq_on)
        self.list = third.add(QListWidget())
        self.list.setAccessibleName(tr("Equalizer"))
        row = third.add(QHBoxLayout())
        self.new = QPushButton("＋ " + tr("New"))
        self.edit = QPushButton(tr("Edit"))
        self.delete = QPushButton(tr("Delete"))
        for b, f in ((self.new, self.new_eq), (self.edit, self.edit_eq),
                     (self.delete, self.delete_eq)):
            b.clicked.connect(f)
            row.addWidget(b)
        lower.addWidget(third, 1)
        self.fill_eq()

        self.volume.changed.connect(lambda v: self.set_level(self.sink, percent=v))
        self.volume_on.clicked.connect(lambda on: self.set_level(self.sink, muted=not on))
        self.surround.clicked.connect(self.toggle_surround)
        self.eq_on.clicked.connect(self.toggle_eq)
        self.list.currentRowChanged.connect(self.choose_eq)
        self.list.itemClicked.connect(self.reselect_eq)
        self.set_sound(None, None)
        if model.driver:
            self.update_state({})
            self.hero.status.setText(tr("Connecting…"))

    def follow_store(self):
        """Show sound settings that were changed elsewhere."""
        self.eq_on.setChecked(self.store.eq_on)
        self.surround.setChecked(self.store.surround)
        self.fill_eq()

    # Sound

    def commit(self):
        self.store.save()
        self.sound.set(self.store.gains(), self.store.surround)

    def fill_eq(self):
        self.list.blockSignals(True)
        self.list.clear()
        self.names = list(self.store.presets())
        self.list.addItems([EQ_NAMES.get(n, n) for n in self.names])
        self.list.setCurrentRow(self.names.index(self.store.eq))
        self.list.blockSignals(False)
        self.delete.setEnabled(self.store.eq in self.store.custom)

    def choose_eq(self, row):
        if row < 0:
            return
        self.store.eq = self.names[row]
        self.store.eq_on = True
        self.eq_on.setChecked(True)
        self.delete.setEnabled(self.store.eq in self.store.custom)
        self.commit()

    def reselect_eq(self, item):
        """Clicking the current preset turns a switched-off equalizer back on."""
        if not self.store.eq_on:
            self.choose_eq(self.list.row(item))

    def toggle_eq(self, on):
        self.store.eq_on = on
        self.commit()

    def toggle_surround(self, on):
        self.store.surround = on
        self.commit()

    def add_eq(self, title, gains):
        name = self.store.free_name(title, self.store.presets())
        name, ok = QInputDialog.getText(self, tr("New preset"), tr("Preset name:"), text=name)
        if not ok or not name.strip():
            return False
        name = self.store.free_name(name.strip()[:60], self.store.presets())
        self.store.custom[name] = [float(g) for g in gains]
        self.store.eq, self.store.eq_on = name, True
        self.eq_on.setChecked(True)
        self.fill_eq()
        self.commit()
        return True

    def new_eq(self):
        if self.add_eq(tr("My preset"), audio.FLAT):
            self.edit_eq()

    def edit_eq(self):
        if self.store.eq not in self.store.custom:
            # The built-in presets stay as they are: edit a copy.
            title = tr("{name} - my copy").format(name=EQ_NAMES[self.store.eq])
            if not self.add_eq(title, self.store.presets()[self.store.eq]):
                return
        name = self.store.eq
        self.store.eq_on = True
        self.eq_on.setChecked(True)

        def update(gains):
            self.store.custom[name] = gains
            self.sound.set(self.store.gains(), self.store.surround)

        dialog = EqDialog(self, name, self.store.custom[name])
        dialog.changed.connect(update)
        dialog.exec()
        self.commit()

    def delete_eq(self):
        if confirm(self, tr("Delete"), tr("Delete “{name}”?").format(
                name=EQ_NAMES.get(self.store.eq, self.store.eq))):
            del self.store.custom[self.store.eq]
            self.store.eq = "Bass Boost"
            self.fill_eq()
            self.commit()

    def open_sound_settings(self):
        open_sound_settings()

    def set_target(self, mine):
        """The equalizer works on one headset at a time."""
        for w in self.sound_columns:
            w.setEnabled(mine)

    def set_sound(self, sink, source):
        super().set_sound(sink, source)
        self.volume.setEnabled(bool(sink))
        self.volume_on.setEnabled(bool(sink))
        if sink:
            self.volume.show_value(sink["percent"])
            self.volume_on.setChecked(not sink["muted"])
        self.show_mic()

    # Headset

    def toggle_side(self, on):
        self.send("sidetone", on)
        QTimer.singleShot(2500, lambda: self.side_note.setText(
            "" if self.state.get("sidetone", False) == on else
            tr("The headset did not accept this command from the app.")))

    def update_state(self, s):
        super().update_state(s)
        on = bool(s.get("connected"))
        for w in (self.side, self.side_on, self.lights):
            if w:
                w.setEnabled(on)
        if self.auto_off:
            self.show_auto_off()
        if not on:
            return
        photo = self.photos.get("red" if s.get("color", 2) == 2 else "black")
        if photo is not self.hero.photo:
            self.hero.photo = photo
            self.hero.update()
        if self.side_on:
            self.side_on.setChecked(bool(s.get("sidetone")))
        if self.side:
            self.side.show_value(s.get("sidetone_volume", 0))
        self.show_mic()


def open_sound_settings():
    """The sound settings of whichever desktop this is."""
    for command in (["systemsettings", "kcm_pulseaudio"], ["gnome-control-center", "sound"],
                    ["cinnamon-settings", "sound"], ["cosmic-settings", "sound"],
                    ["mate-volume-control"], ["pavucontrol"], ["pavucontrol-qt"]):
        if shutil.which(command[0]):
            QProcess.startDetached(command[0], command[1:])
            return
    QMessageBox.information(None, tr("System Sound Devices"),
                            tr("Open the sound settings from your system's menu."))


class MonitorPage(QWidget):
    tabs = [tr("Picture"), tr("Gaming Tools")]

    def __init__(self, monitor, armada25=False):
        super().__init__()
        self.monitor, self.armada25 = monitor, armada25
        self.state, self.levels, self.toggles, self.combos = {}, {}, {}, {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.hero = MonitorHero()
        root.addWidget(self.hero, 5)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 6)
        self.stack.addWidget(self._picture())
        self.stack.addWidget(self._gaming())
        self.stack.setEnabled(False)

    def showEvent(self, event):
        # Long translations widen the columns: keep room for them and the scroll bar.
        for i in range(self.stack.count()):
            area = self.stack.widget(i)
            area.setMinimumWidth(area.widget().minimumSizeHint().width() + 16)
        super().showEvent(event)

    def _level(self, column, key, text, low, high):
        level = column.add(Level(text, low, high))
        level.changed.connect(lambda v: self.monitor.set(key, v))
        self.levels[key] = level

    def _combo(self, column, key, text, items):
        column.add(label(text))
        combo = column.add(QComboBox())
        combo.setAccessibleName(text)
        for value, name in items:
            combo.addItem(name, value)
        combo.activated.connect(lambda i: self.monitor.set(key, combo.itemData(i)))
        self.combos[key] = combo

    def _toggle(self, key, toggle, handler=None):
        toggle.clicked.connect(handler or (lambda on: self.monitor.set(key, on)))
        self.toggles[key] = toggle

    @staticmethod
    def _tab(*columns):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for c in columns:
            c.box.addStretch()
            row.addWidget(c, 1)
        area = QScrollArea(widgetResizable=True)
        area.setWidget(page)
        return area

    def _picture(self):
        modes = Column(tr("Color Mode"))
        grid = modes.add(QGridLayout())
        self.modes = QButtonGroup(self)
        modes_here = {v: n for v, n in mon.MODES.items() if v != mon.CUSTOM_RGB or self.armada25}
        for i, (value, name) in enumerate(modes_here.items()):
            button = QPushButton(name, checkable=True)
            self.modes.addButton(button, value)
            grid.addWidget(button, i // 2, i % 2)
        self.modes.idClicked.connect(lambda v: self.monitor.set("mode", v))
        image = Column(tr("Picture"))
        self._level(image, "brightness", tr("Brightness"), 0, 100)
        self._level(image, "contrast", tr("Contrast"), 0, 100)
        self._level(image, "sharpness", tr("Sharpness"), 1, 7)
        rgb = Column(tr("Custom Color"))
        self._level(rgb, "red", tr("Red"), 0, 255)
        self._level(rgb, "green", tr("Green"), 0, 255)
        self._level(rgb, "blue", tr("Blue"), 0, 255)
        return self._tab(modes, image, rgb)

    def _gaming(self):
        speed = Column(tr("Response Time"))
        self._level(speed, "response", tr("Speed (higher is faster)"), 1, 5)
        self._toggle("freesync", speed.heading("FreeSync Premium", "FreeSync Premium"),
                     self.change_freesync)
        speed.add(label(tr("Input Source"), "heading"))
        self.input = speed.add(QComboBox())
        self.input.setAccessibleName(tr("Input Source"))
        for value, name in mon.INPUTS.items():
            self.input.addItem(name, value)
        self.input.activated.connect(self.change_input)

        colors = [(v, name) for v, (name, _) in mon.COLORS.items()]
        fps = Column(tr("FPS Counter"), tr("FPS Counter"))
        self._toggle("fps_on", fps.toggle)
        self._combo(fps, "fps_color", tr("Color"), colors)
        self._combo(fps, "fps_corner", tr("Position"), mon.CORNERS.items())
        self._reset(fps, "reset_fps", tr("Reset"))

        cross = Column(tr("Crosshair"), tr("Crosshair"))
        self._toggle("cross_on", cross.toggle)
        grid = cross.add(QGridLayout())
        self.shapes = {}
        for i, (bit, name) in enumerate(mon.SHAPES.items()):
            box = QCheckBox(name)
            box.clicked.connect(self.change_shape)
            self.shapes[bit] = box
            grid.addWidget(box, i // 2, i % 2)
        self._combo(cross, "cross_color", tr("Color"), colors)
        self._level(cross, "cross_x", tr("Horizontal"), 0, 2506)
        self.levels["cross_x"].slider.setLayoutDirection(Qt.LeftToRight)
        self._level(cross, "cross_y", tr("Vertical"), 0, 1386)
        self._reset(cross, "reset_cross", tr("Reset"))
        return self._tab(speed, fps, cross)

    def _reset(self, column, name, text):
        button = column.add(QPushButton(text))
        button.clicked.connect(lambda: self.monitor.set(name))

    def change_shape(self):
        self.monitor.set("cross_shape", sum(b for b, w in self.shapes.items() if w.isChecked()))

    def change_freesync(self, on):
        if confirm(self, "FreeSync", tr("The screen may go black for a few seconds when FreeSync changes. Continue?")):
            self.monitor.set("freesync", on)
        else:
            self.toggles["freesync"].setChecked(not on)

    def change_input(self, index):
        current = self.input.findData(self.state.get("input", (0x0F,))[0])
        if index == current:
            return
        if confirm(self, tr("Input Source"),
                   tr("The monitor will switch to {input} and this computer's picture will "
                      "disappear. To come back, use the joystick behind the monitor. "
                      "Continue?").format(input=self.input.itemText(index))):
            self.monitor.set("input", self.input.itemData(index))
        else:
            self.input.setCurrentIndex(current)

    def factory_reset(self):
        if confirm(self, tr("Factory Reset"),
                   tr("All monitor settings will return to factory defaults. This cannot be undone. Continue?")):
            self.monitor.set("reset_all")

    def update_state(self, state):
        self.state = state
        self.hero.state = state
        self.hero.update()
        self.hero.status.setText(tr("Connected"))
        self.stack.setEnabled(True)
        for key, w in self.levels.items():
            w.setEnabled(key in state)
            if key in state:
                w.show_value(state[key][0])
        for key, w in self.toggles.items():
            w.setEnabled(key in state)
            w.setChecked(bool(state.get(key, (0,))[0]))
        for key, w in {**self.combos, "input": self.input}.items():
            if key in state and not w.view().isVisible():
                w.setCurrentIndex(w.findData(state[key][0]))
        for bit, w in self.shapes.items():
            w.setChecked(bool(state.get("cross_shape", (0,))[0] & bit))
        if self.armada25:
            for key in ("red", "green", "blue"):
                self.levels[key].setEnabled(state.get("mode", (0,))[0] == mon.CUSTOM_RGB)
        button = self.modes.button(state.get("mode", (-1,))[0])
        if button:
            button.setChecked(True)

    def show_error(self, text):
        self.hero.status.setText(tr("Could not control the monitor: {error}").format(error=text))
