"""The panel with saved profiles, like NGENUITY's Presets."""
import json

from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGridLayout, QInputDialog, QLineEdit, QListWidget, QMessageBox,
    QPushButton, QVBoxLayout)

from i18n import tr
from store import clean_profile
from widgets import confirm, label


class ProfileDrawer(QFrame):
    """Saved profiles, like NGENUITY's Presets panel."""

    def __init__(self, window):
        super().__init__(objectName="drawer")
        self.window_, self.store = window, window.store
        self.setFixedWidth(270)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 16)
        box.addWidget(label(tr("Profiles"), "heading"))
        box.addWidget(label(tr("A profile saves the sound and the settings of your devices together."), "dim"))
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Profiles"))
        box.addWidget(self.list, 1)
        grid = QGridLayout()
        self.buttons = {}
        for i, (key, text, handler) in enumerate((
                ("save", "＋ " + tr("Save Current"), self.save), ("apply", tr("Apply"), self.apply),
                ("update", tr("Update"), self.update_profile), ("delete", tr("Delete"), self.delete),
                ("import", tr("Import"), self.import_), ("export", tr("Export"), self.export))):
            button = QPushButton(text)
            button.clicked.connect(handler)
            self.buttons[key] = button
            grid.addWidget(button, i // 2, i % 2)
        box.addLayout(grid)
        box.addWidget(label(tr("Link to a Game"), "heading"))
        self.game = QLineEdit(placeholderText=tr("Game file name, such as cs2"))
        self.game.setAccessibleName(tr("Link to a Game"))
        self.game.editingFinished.connect(self.set_game)
        box.addWidget(self.game)
        box.addWidget(label(tr("The profile is applied when the game starts, while this app is "
                               "open. Your settings return when the game closes."), "dim"))
        self.list.currentRowChanged.connect(self.select)
        self.list.itemActivated.connect(self.apply)
        self.fill()

    def name(self):
        item = self.list.currentItem()
        return item.text() if item else None

    def fill(self, current=None):
        self.list.clear()
        self.list.addItems(list(self.store.profiles))
        if current in self.store.profiles:
            self.list.setCurrentRow(list(self.store.profiles).index(current))
        self.select()

    def select(self, _row=0):
        name = self.name()
        for key in ("apply", "update", "delete", "export"):
            self.buttons[key].setEnabled(bool(name))
        self.game.setEnabled(bool(name))
        self.game.setText(self.store.profiles[name]["game"] if name else "")

    def save(self):
        name, ok = QInputDialog.getText(
            self, tr("Save Current"), tr("Profile name:"), text=self.store.free_name(tr("Profile"), self.store.profiles))
        if ok and name.strip():
            name = self.store.free_name(name.strip()[:60], self.store.profiles)
            self.store.profiles[name] = self.window_.capture()
            self.store.save()
            self.fill(name)

    def apply(self, *_):
        self.window_.apply_profile(self.store.profiles[self.name()])

    def update_profile(self):
        name = self.name()
        game = self.store.profiles[name]["game"]
        self.store.profiles[name] = {**self.window_.capture(), "game": game}
        self.store.save()

    def delete(self):
        if confirm(self, tr("Delete"), tr("Delete “{name}”?").format(name=self.name())):
            del self.store.profiles[self.name()]
            self.store.save()
            self.fill()

    def set_game(self):
        if self.name():
            self.store.profiles[self.name()]["game"] = self.game.text().strip()
            self.store.save()

    def import_(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Import"), "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
            profile = clean_profile(data["profile"])
            name = self.store.free_name(str(data["name"])[:60], self.store.profiles)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            QMessageBox.warning(self, tr("Import"), tr("This is not a valid settings file."))
            return
        self.store.profiles[name] = profile
        self.store.save()
        self.fill(name)

    def export(self):
        name = self.name()
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export"), name.replace("/", "-") + ".json", "JSON (*.json)")
        if path:
            try:
                with open(path, "w") as f:
                    json.dump({"name": name, "profile": self.store.profiles[name]}, f,
                              ensure_ascii=False, indent=1)
            except OSError as e:
                QMessageBox.warning(self, tr("Export"), str(e))
