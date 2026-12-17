"""A tiny window for the UIA click and type tests: a button that counts clicks, a checkbox
and an empty text field.

Prints its state to stdout on every change so the test can read what really happened.
"""
import sys

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

sys.stdout.reconfigure(encoding="utf-8")

app = QApplication(sys.argv)
w = QWidget()
w.setWindowTitle("deskreins uia click target")
count = [0]
label = QLabel("clicks 0")
button = QPushButton("Count me")
box = QCheckBox("Remember me")
field = QLineEdit()
field.setAccessibleName("Search")


def report():
    print(f"clicks={count[0]} checked={box.isChecked()} text={field.text()}", flush=True)


def on_click():
    count[0] += 1
    label.setText(f"clicks {count[0]}")
    report()


button.clicked.connect(on_click)
box.toggled.connect(lambda _: report())
field.textChanged.connect(lambda _: report())
lay = QVBoxLayout(w)
for x in (label, button, box, field):
    lay.addWidget(x)
w.resize(320, 200)
w.show()
w.raise_()
w.activateWindow()
report()
sys.exit(app.exec())
