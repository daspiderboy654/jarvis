"""The window for choosing which AI Jarvis thinks with."""
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from . import providers


class ModelWindow(QDialog):
    listed = Signal(str, list, str)     # service, models, problem
    tried = Signal(str)                 # problem, or "" if it works

    def __init__(self, message: str = ""):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setWindowTitle("Jarvis: AI model")
        self.setMinimumWidth(480)
        self.service, self.model = providers.chosen()
        self.key = None
        top = QLabel(message or "Choose which AI Jarvis thinks with. Hearing and speaking stay on this PC either way.")
        self.about, self.status = QLabel(), QLabel()
        for label in (top, self.about, self.status):
            label.setWordWrap(True)
        self.about.setOpenExternalLinks(True)
        self.services, self.keys, self.models = QComboBox(), QLineEdit(), QComboBox()
        self.services.addItems(list(providers.PROVIDERS))
        self.keys.setEchoMode(QLineEdit.EchoMode.Password)
        self.models.setEditable(True)       # type to search a long list
        self.models.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.models.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.models.completer().setCompletionMode(self.models.completer().CompletionMode.PopupCompletion)
        self.find, self.ok, cancel = QPushButton("Show models"), QPushButton("Use this"), QPushButton("Cancel")
        self.ok.setDefault(True)
        row = QHBoxLayout()
        row.addWidget(self.models, 1)
        row.addWidget(self.find)
        form = QFormLayout()
        form.addRow("AI service", self.services)
        form.addRow("", self.about)
        form.addRow("Key", self.keys)
        form.addRow("Model", row)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.ok)
        buttons.addWidget(cancel)
        layout = QVBoxLayout(self)
        layout.addWidget(top)
        layout.addLayout(form)
        layout.addWidget(self.status)
        layout.addLayout(buttons)
        self.services.currentTextChanged.connect(self.pick_service)
        self.find.clicked.connect(self.find_models)
        self.keys.editingFinished.connect(lambda: self.keys.text().strip() and self.models.count() <= 1 and self.find_models())
        self.models.activated.connect(lambda: self.status.clear())
        self.ok.clicked.connect(self.try_it)
        cancel.clicked.connect(self.reject)
        self.listed.connect(self.show_models)
        self.tried.connect(self.finish)
        self.services.setCurrentText(self.service)
        self.pick_service(self.service)

    def pick_service(self, service: str):
        _, page, words = providers.PROVIDERS[service]
        self.about.setText(words + (f'<br><a href="{page}">Get a key</a>' if page else ""))
        saved = bool(page and providers.saved_key(service))
        self.keys.clear()
        self.keys.setEnabled(bool(page))
        self.keys.setPlaceholderText("Saved. Leave empty to keep it" if saved else "Paste your key here. It stays hidden." if page else "Not needed")
        self.models.clear()
        if service == providers.GEMINI:
            self.models.addItem(providers.AUTOMATIC)
        if service == self.service and self.model != providers.AUTOMATIC:
            self.models.addItem(self.model)
            self.models.setCurrentText(self.model)
        self.status.clear()
        if saved or not page:
            self.find_models()

    def current_key(self) -> str | None:
        return self.keys.text().strip() or providers.saved_key(self.services.currentText())

    def find_models(self):
        service, key = self.services.currentText(), self.current_key()
        if not key:
            return self.status.setText("Paste your key first.")
        self.status.setText("Looking up the models...")

        def work():
            try:
                self.listed.emit(service, providers.connect(service, key).models(), "")
            except Exception as e:
                self.listed.emit(service, [], providers.problem_in_words(service, e))
        threading.Thread(target=work, daemon=True).start()

    def show_models(self, service: str, models: list, problem: str):
        if service != self.services.currentText():
            return      # the user has moved on to another service
        self.status.setText(problem or ("" if models else "It has no models yet. Download one first."))
        if models:
            before = self.models.currentText()
            self.models.clear()
            self.models.addItems(models)
            self.models.setCurrentText(before if before else models[0])

    def try_it(self):
        service, model, key = self.services.currentText(), self.models.currentText().strip(), self.current_key()
        if not key or not model:
            return self.status.setText("Paste your key first." if not key else "Choose a model first.")
        self.status.setText("Trying it out...")
        self.ok.setEnabled(False)
        self.picked = service, model, key

        def work():
            try:
                providers.try_out(service, model, key)
                self.tried.emit("")
            except Exception as e:
                self.tried.emit(providers.problem_in_words(service, e))
        threading.Thread(target=work, daemon=True).start()

    def finish(self, problem: str):
        self.ok.setEnabled(True)
        self.status.setText(problem)
        if problem or not self.isVisible():
            return
        self.service, self.model, self.key = self.picked
        providers.choose(self.service, self.model, self.keys.text().strip() or None)
        self.accept()
