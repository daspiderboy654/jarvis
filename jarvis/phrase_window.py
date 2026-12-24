"""The window for the user's own phrases, such as "wakey wakey"."""
import re

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QTimeEdit, QVBoxLayout, QWidget)

from . import names, phrases
from .web import SITES

HELP = ('Say the words together with my name, such as <b>"Wakey wakey, Jarvis"</b>, and I open what you chose. You can also teach me out loud: '
        '<b>"Hey Jarvis, make the words movie time open the apps Netflix and Spotify."</b>')


class PhraseWindow(QDialog):
    def __init__(self, apps):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setWindowTitle("Jarvis: My phrases")
        self.setMinimumSize(680, 470)
        self.apps, self.entries, self.editing = apps, phrases.load(), None
        top, self.status = QLabel(HELP), QLabel()
        for label in (top, self.status):
            label.setWordWrap(True)
        self.list = QListWidget()
        self.say, self.also = QLineEdit(), QLineEdit()
        self.say.setPlaceholderText("wakey wakey")
        self.also.setPlaceholderText("Optional, for example: set the volume to 40")
        self.opens, self.pick = QListWidget(), QComboBox()
        self.pick.setEditable(True)         # type to search, or paste an address
        self.pick.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        unwanted = re.compile(r"uninstall|documentation|manual|release notes|readme", re.I)
        self.pick.addItems(sorted({*(n for n in apps.by_name if not unwanted.search(n)), *map(names.spoken, [*SITES, *names.mine()])}, key=str.lower))
        self.pick.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.pick.completer().setCompletionMode(self.pick.completer().CompletionMode.PopupCompletion)
        self.pick.setCurrentText("")
        self.opens.setMaximumHeight(130)
        self.pick.lineEdit().setPlaceholderText("Type an app, website or address")
        add, remove = QPushButton("Add"), QPushButton("Remove")
        self.when, self.days = QComboBox(), QComboBox()
        self.when.addItems([w.capitalize() for w in phrases.WHEN])
        self.days.addItems([d.capitalize() for d in phrases.DAYS])
        self.alone, self.at = QCheckBox("Also do it by yourself at"), QTimeEdit(QTime(8, 0))
        self.at.setDisplayFormat("hh:mm AP")
        self.chat = QCheckBox("Greet me and have a quick chat")
        new, delete, self.ok, close = QPushButton("New"), QPushButton("Delete"), QPushButton("Save"), QPushButton("Close")
        for button in (add, remove, new, delete, close):
            button.setAutoDefault(False)

        def row(*widgets) -> QHBoxLayout:
            box = QHBoxLayout()
            for widget in widgets:
                box.addWidget(widget, 1 if widget in (self.pick, self.opens) else 0)
            box.addStretch(0)
            return box
        form = QFormLayout()
        form.addRow("When I say", self.say)
        form.addRow("Open", row(self.pick, add))
        form.addRow("", row(self.opens, remove))
        form.addRow("At this time of day", self.when)
        form.addRow("", row(self.alone, self.at, self.days))
        form.addRow("Then also", self.also)
        form.addRow("", self.chat)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(self.list)
        left.addLayout(row(new, delete))
        right.addLayout(form)
        right.addWidget(self.status)
        right.addStretch(1)
        right.addLayout(row(self.ok, close))
        side = QWidget()
        side.setLayout(left)
        side.setFixedWidth(210)
        both = QHBoxLayout()
        both.addWidget(side)
        both.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(top)
        layout.addLayout(both)
        self.list.currentRowChanged.connect(self.show_entry)
        add.clicked.connect(self.add_app)
        self.pick.lineEdit().returnPressed.connect(self.add_app)
        remove.clicked.connect(lambda: self.opens.takeItem(self.opens.currentRow()))
        self.alone.toggled.connect(self.at.setEnabled)
        self.alone.toggled.connect(self.days.setEnabled)
        new.clicked.connect(self.start_new)
        delete.clicked.connect(self.delete)
        self.ok.clicked.connect(self.save)
        self.ok.setAutoDefault(False)       # Enter adds an app instead
        close.clicked.connect(self.accept)
        self.refresh(0)

    def refresh(self, row: int = -1):
        self.entries = phrases.load()
        self.list.blockSignals(True)
        self.list.clear()
        for e in self.entries:
            self.list.addItem(e["say"].capitalize() + ("" if e["when"] == phrases.ANY else f" ({e['when']})"))
        self.list.blockSignals(False)
        if 0 <= row < len(self.entries):
            self.list.setCurrentRow(row)
        else:
            self.start_new()

    def show_entry(self, row: int):
        entry = self.entries[row] if 0 <= row < len(self.entries) else {"say": "", "open": [], "when": phrases.ANY, "at": "", "days": phrases.DAYS[0], "chat": True, "also": ""}
        self.editing = (entry["say"], entry["when"]) if entry["say"] else None
        self.say.setText(entry["say"])
        self.also.setText(entry["also"])
        self.opens.clear()
        for name in entry["open"]:
            self._list_app(name)
        self.when.setCurrentText(entry["when"].capitalize())
        self.days.setCurrentText(entry["days"].capitalize())
        self.alone.setChecked(bool(entry["at"]))
        self.at.setTime(QTime.fromString(entry["at"], "HH:mm") if entry["at"] else QTime(8, 0))
        self.at.setEnabled(bool(entry["at"]))
        self.days.setEnabled(bool(entry["at"]))
        self.chat.setChecked(entry["chat"])
        self.pick.setCurrentText("")
        self.status.clear()

    def start_new(self):
        self.list.setCurrentRow(-1)
        self.show_entry(-1)
        self.say.setFocus()

    def _list_app(self, name: str):
        self.opens.addItem(name if "/" in name else names.spoken(name))
        self.opens.item(self.opens.count() - 1).setData(Qt.ItemDataRole.UserRole, name)

    def add_app(self) -> bool:
        """Put what is typed on the list. False if there is no such app or website."""
        typed = self.pick.currentText().strip()
        if not typed:
            return True
        found = names.lasting(typed, self.apps, guess=False) or names.lasting(typed, self.apps)
        if not found:
            self.status.setText(f'I can\'t find "{typed}" on this PC. For a website, type its address, such as example.com.')
            return False
        if found not in self.chosen():
            self._list_app(found)
        self.pick.setCurrentText("")
        self.status.clear()
        return True

    def chosen(self) -> list[str]:
        return [self.opens.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.opens.count())]

    def save(self):
        say = " ".join(phrases.NAME.sub(" ", self.say.text()).lower().split()).strip(" ,.!?")
        if not re.search(r"\w", say) or say in phrases.CANT_BE:
            self.status.setText("Choose the words you want to say. Ordinary answers such as yes and stop can't be used.")
            return
        if not self.add_app():
            return
        if not self.chosen() and not self.also.text().strip():
            self.status.setText("Add at least one app or website for me to open.")
            return
        when = self.when.currentText().lower()
        old = next((e for e in self.entries if (e["say"], e["when"]) == self.editing), {})
        at = self.at.time().toString("HH:mm") if self.alone.isChecked() else ""
        phrases.put({"say": say, "open": self.chosen(), "when": when, "at": at, "days": self.days.currentText().lower(), "chat": self.chat.isChecked(),
                     "also": self.also.text().strip(), "ran": old.get("ran", "") if old.get("at") == at else ""}, instead_of=self.editing)
        self.refresh(next(i for i, e in enumerate(phrases.load()) if (e["say"], e["when"]) == (say, when)))
        self.status.setText(f'Saved. Say "{say.capitalize()}, Jarvis".')

    def delete(self):
        if not self.editing:
            return
        sure = QMessageBox.question(self, "Jarvis", f'Delete "{self.editing[0]}"?')
        if sure == QMessageBox.StandardButton.Yes:
            phrases.save([e for e in phrases.load() if (e["say"], e["when"]) != self.editing])
            self.refresh(0)
