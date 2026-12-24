"""Small widgets styled after NGENUITY."""
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QMessageBox, QSlider, QVBoxLayout, QWidget)

from i18n import rtl

ACCENT = "#0a84e0"
STYLE = """
QWidget { color: #f2f2f2; font-size: 14px; }
QWidget#window, QDialog, QMessageBox, QInputDialog { background: #1f1f1f; }
QFrame#side { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #4a4468, stop:1 #2f2b45); }
QFrame#column { background: #1f1f1f; border: 0; border-@end: 1px solid #383838; }
QFrame#drawer { background: #2b2b2b; }
QScrollArea, QScrollArea > QWidget > QWidget { background: #1f1f1f; border: 0; }
QScrollArea#navarea, QScrollArea#navarea > QWidget, QWidget#navlist { background: transparent; }
QLabel { background: transparent; }
QLabel#brand { font-size: 16px; font-weight: 700; letter-spacing: 2px; }
QLabel#heading { font-weight: 700; }
QLabel#device { color: #c4c4c4; font-size: 13px; }
QLabel#big { font-size: 26px; font-weight: 700; }
QLabel#dim { color: #b4b4b4; font-size: 13px; }
QLabel#error { color: #ff9d95; font-size: 13px; }
QPushButton { background: #4a4a4a; border: 1px solid transparent; padding: 7px 14px; }
QPushButton:hover { background: #5a5a5a; }
QPushButton:focus { border-color: #ffffff; }
QPushButton:disabled { color: #808080; background: #333333; }
QPushButton:checked { background: #0a84e0; }
QPushButton#nav { background: transparent; text-align: left; padding: 11px 14px; }
QPushButton#nav:hover { background: rgba(255,255,255,25); }
QPushButton#nav:checked { background: rgba(255,255,255,40); border-@start: 3px solid #35a2f4; }
QPushButton#tab { background: transparent; font-size: 19px; padding: 4px 2px; border: 0;
  border-bottom: 3px solid transparent; color: #c4c4c4; }
QPushButton#tab:hover, QPushButton#tab:focus { color: #ffffff; }
QPushButton#tab:checked { color: #ffffff; border-bottom-color: #0a84e0; }
QPushButton#tool { background: transparent; font-size: 13px; padding: 6px 12px; }
QPushButton#tool:hover { background: #3a3a3a; }
QPushButton#tool:checked { background: #3a3a3a; border-bottom: 2px solid #0a84e0; }
QListWidget { background: transparent; border: 0; outline: 0; }
QListWidget::item { padding: 8px 10px; }
QListWidget::item:hover { background: #333333; }
QListWidget::item:selected { background: #0b3f6b; color: #ffffff; border-@start: 3px solid #0a84e0; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #6a6a6a; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QComboBox, QLineEdit, QSpinBox { background: #333333; border: 1px solid #6a6a6a; padding: 6px 10px; }
QComboBox:focus, QLineEdit:focus, QSpinBox:focus { border-color: #35a2f4; }
QComboBox QAbstractItemView { background: #333333; selection-background-color: #0b3f6b; }
QCheckBox { background: transparent; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 2px solid #c8c8c8; }
QCheckBox::indicator:checked { background: #0a84e0; border-color: #ffffff; }
QCheckBox:focus { color: #7cc4ff; }
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 3px; background: #8a8a8a; }
QSlider::handle:horizontal { width: 9px; margin: -9px 0; border-radius: 4px; background: #0a84e0; }
QSlider::groove:vertical { width: 3px; background: #8a8a8a; }
QSlider::handle:vertical { height: 9px; margin: 0 -9px; border-radius: 4px; background: #0a84e0; }
QSlider::handle:focus, QSlider::handle:hover { background: #7cc4ff; }
QSlider::handle:disabled { background: #6a6a6a; }
""".replace("@start", "right" if rtl() else "left").replace("@end", "left" if rtl() else "right")


def leading():
    """The reading side, also for Latin text in a right-to-left layout."""
    return (Qt.AlignRight if rtl() else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter


def label(text, name=None):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(name in ("dim", "error"))
    if name == "big":
        w.setAlignment(leading())
    return w


class Toggle(QAbstractButton):
    """A Windows-style on/off switch."""

    def __init__(self, name):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 24)

    def sizeHint(self):
        return QSize(46, 24)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(1 if self.isEnabled() else 0.4)
        on = self.isChecked()
        p.setPen(QPen(QColor("#ffffff" if self.hasFocus() else ACCENT if on else "#c8c8c8"), 2))
        p.setBrush(QColor(ACCENT) if on else Qt.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, 42, 20), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff" if on else "#c8c8c8"))
        right = on != (self.layoutDirection() == Qt.RightToLeft)
        p.drawEllipse(QRectF(28 if right else 7, 6.5, 11, 11))


class Level(QWidget):
    """A slider with its value; reports the value shortly after it settles."""
    changed = Signal(int)

    def __init__(self, name, low, high, title=True, delay=150):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(2)
        row = QHBoxLayout()
        self.value = label("—", "dim")
        self.value.setWordWrap(False)
        if title:
            box.addWidget(label(name))
        self.slider = QSlider(Qt.Horizontal, minimum=low, maximum=high)
        self.slider.setMinimumHeight(24)
        self.slider.setAccessibleName(name)
        self.value.setMinimumWidth(34)
        row.addWidget(self.slider, 1)
        row.addWidget(self.value)
        box.addLayout(row)
        self.timer = QTimer(self, singleShot=True, interval=delay)
        self.timer.timeout.connect(lambda: self.changed.emit(self.slider.value()))
        self.slider.valueChanged.connect(self._moved)

    def _moved(self, value):
        self.value.setText(str(value))
        self.timer.start()

    def show_value(self, value):
        if self.slider.isSliderDown() or self.timer.isActive():
            return
        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)
        self.value.setText(str(value))


class Column(QFrame):
    """One of the panels in the lower half of a page."""

    def __init__(self, title=None, toggle=None):
        super().__init__(objectName="column")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 14, 18, 14)
        self.box.setSpacing(10)
        self.toggle = None
        if title:
            self.toggle = self.heading(title, toggle)

    def heading(self, title, toggle=None):
        row = QHBoxLayout()
        row.addWidget(label(title, "heading"))
        row.addStretch()
        switch = None
        if toggle:
            switch = Toggle(toggle)
            row.addWidget(switch)
        self.box.addLayout(row)
        return switch

    def add(self, item):
        if isinstance(item, QWidget):
            self.box.addWidget(item)
        else:
            self.box.addLayout(item)
        return item


def confirm(parent, title, text):
    return QMessageBox.question(parent, title, text) == QMessageBox.StandardButton.Yes
