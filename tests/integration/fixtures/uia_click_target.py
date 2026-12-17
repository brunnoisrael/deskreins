"""A tiny window for the UIA click test: a button that counts clicks and a checkbox.

Prints its state to stdout on every change so the test can read what really happened.
"""
import sys

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget

app = QApplication(sys.argv)
w = QWidget()
w.setWindowTitle("deskreins uia click target")
count = [0]
label = QLabel("clicks 0")
button = QPushButton("Count me")
box = QCheckBox("Remember me")


def report():
    print(f"clicks={count[0]} checked={box.isChecked()}", flush=True)


def on_click():
    count[0] += 1
    label.setText(f"clicks {count[0]}")
    report()


button.clicked.connect(on_click)
box.toggled.connect(lambda _: report())
lay = QVBoxLayout(w)
for x in (label, button, box):
    lay.addWidget(x)
w.resize(320, 160)
w.show()
w.raise_()
w.activateWindow()
report()
sys.exit(app.exec())
