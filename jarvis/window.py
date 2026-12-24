"""The app: an icon by the clock, and an animated orb that appears when Jarvis is listening or talking."""
import math
import os
import subprocess
import sys
import threading
import time
import traceback

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QActionGroup, QBrush, QColor, QDesktopServices, QFont, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QMessageBox, QSystemTrayIcon, QWidget

from . import config, hub, names, phone, startup
from . import __version__, providers, update
from .dashboard import Dashboard
from .guard import Guard
from .model_window import ModelWindow
from .phrase_window import PhraseWindow
from .planner import greeting

LOG = config.HOME / "jarvis.log"
BLUE, AMBER, RED = (64, 196, 255), (255, 176, 64), (255, 84, 84)
COLOURS = {"starting": BLUE, "idle": BLUE, "listening": (72, 240, 220), "thinking": AMBER, "speaking": BLUE, "no_mic": RED}
SPEED = {"starting": 1.6, "idle": 0.4, "listening": 0.8, "thinking": 3.2, "speaking": 1.0, "no_mic": 0.2}


def paint_orb(p: QPainter, centre: QPointF, r: float, colour, turn: float, t: float, level: float, rippling: bool):
    """turn: how far the rings have rotated. level: 0 to 1, how loud it is."""
    def shade(alpha, lighter=0.0):
        return QColor(*(round(c + (255 - c) * lighter) for c in colour), round(max(0, min(1, alpha)) * 255))

    def disc(radius, *stops):
        gradient = QRadialGradient(centre, radius)
        for place, c in stops:
            gradient.setColorAt(place, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(gradient))
        p.drawEllipse(centre, radius, radius)

    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    disc(r * 1.45, (0, shade(0.34 + 0.3 * level)), (0.55, shade(0.12 + 0.12 * level)), (1, shade(0)))
    disc(r * 0.98, (0, QColor(4, 12, 24, 215)), (0.86, QColor(4, 14, 28, 190)), (1, QColor(4, 14, 28, 0)))
    p.setBrush(Qt.BrushStyle.NoBrush)

    if rippling:
        for k in range(3):
            age = (t * 0.7 + k / 3) % 1
            p.setPen(QPen(shade(0.4 * (1 - age)), r * 0.012))
            p.drawEllipse(centre, r * (0.95 + 0.45 * age), r * (0.95 + 0.45 * age))

    for i in range(90):         # a ring of bars that moves with the sound
        angle = math.tau * i / 90 + turn * 0.12
        wave = 0.5 + 0.5 * math.sin(i * 0.7 + t * 9) * math.sin(i * 0.23 - t * 5)
        length = r * (0.045 + 0.17 * level * wave)
        x, y = math.cos(angle), math.sin(angle)
        p.setPen(QPen(shade(0.35 + 0.55 * level * wave, 0.25), r * 0.014, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(centre.x() + x * r * 0.8, centre.y() + y * r * 0.8),
                   QPointF(centre.x() + x * (r * 0.8 + length), centre.y() + y * (r * 0.8 + length)))

    # (radius, width, speed, alpha, arcs as start and length in degrees)
    for radius, width, speed, alpha, arcs in (
            (0.70, 0.030, 0.55, 0.85, ((0, 95), (120, 40), (185, 130))),
            (0.60, 0.012, -0.9, 0.60, ((20, 150), (200, 110))),
            (0.52, 0.045, 1.3, 0.50, ((0, 35), (90, 35), (180, 35), (270, 35))),
            (0.43, 0.014, -1.8, 0.90, ((0, 70), (180, 70)))):
        p.setPen(QPen(shade(alpha, 0.15), r * width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        box = QRectF(centre.x() - r * radius, centre.y() - r * radius, 2 * r * radius, 2 * r * radius)
        for start, length in arcs:
            p.drawArc(box, round((start + math.degrees(turn * speed)) * 16), length * 16)

    core = r * (0.27 + 0.02 * math.sin(t * 2.2) + 0.11 * level)
    disc(core * 1.5, (0, shade(0.95, 0.85)), (0.35, shade(0.9, 0.45)), (0.65, shade(0.45)), (1, shade(0)))


def make_icon(colour=BLUE) -> QIcon:
    picture = QPixmap(256, 256)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    circle = QPainterPath()
    circle.addEllipse(QPointF(128, 128), 127, 127)
    p.setClipPath(circle)
    paint_orb(p, QPointF(128, 128), 122, colour, 0.4, 0.3, 0.8, False)
    p.end()
    return QIcon(picture)


class Orb(QWidget):
    """Never takes focus or clicks, so it can't get in the way of what the user is doing."""
    WIDTH, HEIGHT, RADIUS = 440, 400, 92

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.jarvis, self.always, self.state = None, False, "starting"
        self.colour, self.level, self.turn, self.shown = [float(c) for c in BLUE], 0.0, 0.0, 0.0
        self.last_tick, self.last_active = time.perf_counter(), time.perf_counter()
        self.said, self.caption = "", "Waking up..."
        self.dashboard = None
        self.timer = QTimer(self, timeout=self.tick, interval=16)
        self.timer.start()

    def tick(self):
        now = time.perf_counter()
        step, self.last_tick = min(0.1, now - self.last_tick), now
        loud = 0.0
        if j := self.jarvis:
            self.state = j.state
            if self.state == "speaking" and not j.speaker.busy and j.talking_until < now:
                self.state = "thinking" if now - j.talking_until > 0.8 else "speaking"
            source = j.speaker if self.state == "speaking" else j.mic if self.state == "listening" else None
            loud = min(1.0, (source.level * (5 if source is j.speaker else 9)) ** 0.7) if source else 0.0
            if self.state != "idle":        # otherwise leave the last words up while it fades
                self.said = j.heard
                spoken = [text for starts, text in list(j.captions) if starts <= now]
                self.caption = spoken[-1] if spoken else {"listening": "Listening...", "no_mic": "I can't find a microphone"}.get(self.state, "")
        if self.state != "idle":
            self.last_active = now
        self.level += (loud - self.level) * min(1, step * (22 if loud > self.level else 8))
        self.turn += step * SPEED[self.state]
        self.colour = [c + (want - c) * min(1, step * 6) for c, want in zip(self.colour, COLOURS[self.state])]
        big = self.dashboard and self.dashboard.isVisible()
        visible = (self.always or now - self.last_active < 1.2) and not (big and self.dashboard.covers_orb())
        self.shown = max(0.0, min(1.0, self.shown + (step * 5 if visible else -step * 2.5)))
        if self.shown == 0:
            if self.isVisible():
                self.hide()
            self.timer.setInterval(33 if big else 80)      # barely uses the processor while hidden
            return
        if not self.isVisible():
            self.timer.setInterval(16)
            area = QApplication.primaryScreen().availableGeometry()
            self.move(area.right() - self.WIDTH - 4, area.bottom() - self.HEIGHT - 4)
            self.show()
        self.timer.setInterval(33 if self.state == "idle" else 16)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        ease = 1 - (1 - self.shown) ** 3
        p.setOpacity(ease)
        bottom = self._text(p)
        paint_orb(p, QPointF(self.WIDTH / 2, bottom - self.RADIUS * 1.45), self.RADIUS * (0.7 + 0.3 * ease), self.colour,
                  self.turn, time.perf_counter(), self.level, self.state == "listening")
        p.end()

    def _text(self, p: QPainter) -> float:
        """Draw what was said, from the bottom up. Returns where the orb can start."""
        y = self.HEIGHT - 10.0
        if self.state == "idle" and self.always and time.perf_counter() - self.last_active > 1.2:
            return y
        wrap = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        for text, size, colour, weight in ((self.caption, 12, QColor(236, 247, 255), QFont.Weight.DemiBold),
                                           (self.said, 10, QColor(160, 190, 210), QFont.Weight.Normal)):
            if not text:
                continue
            text = text if len(text) < 150 else text[:147] + "..."
            font = QFont("Segoe UI", size, weight)
            box = QFontMetricsF(font).boundingRect(QRectF(0, 0, self.WIDTH - 60, 200), wrap, text)
            back = QRectF((self.WIDTH - box.width()) / 2 - 14, y - box.height() - 10, box.width() + 28, box.height() + 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(6, 14, 26, 215))
            p.drawRoundedRect(back, 12, 12)
            p.setFont(font)
            p.setPen(colour)
            p.drawText(back, wrap, text)
            y = back.top() - 6
        return y


class App(QObject):
    key_wanted = Signal(str)
    ready = Signal()
    broken = Signal(str)
    dashboard_wanted = Signal(bool)
    phone_code = Signal(str, str)
    phone_problem = Signal(str)
    phone_paired = Signal()
    update_found = Signal(str)

    def __init__(self, qt: QApplication):
        super().__init__()
        self.qt, self.jarvis, self.orb = qt, None, Orb()
        self.dashboard = self.orb.dashboard = Dashboard(self.orb)
        self.dashboard_wanted.connect(self.dashboard.open)
        hub.show_dashboard = self.dashboard_wanted.emit
        self.icon, self.icon_paused = make_icon(), make_icon((130, 140, 150))
        qt.setWindowIcon(self.icon)
        self.tray = QSystemTrayIcon(self.icon, toolTip="Jarvis is waking up")
        self.menu = QMenu()
        self.talk = self.menu.addAction("Talk now", self.poke)
        self.menu.addAction("Command centre", lambda: self.dashboard.open())
        self.pause = self.menu.addAction("Pause listening", self.set_paused)
        self.pause.setCheckable(True)
        self.menu.addSeparator()
        self.voices = self.menu.addMenu("Voice")
        self.model_item = self.menu.addAction("AI model", self.choose_model)
        always = self.menu.addAction("Always show the orb", lambda: self.show_always(always.isChecked()))
        always.setCheckable(True)
        always.setChecked(startup.load("always_show", False))
        self.orb.always = always.isChecked()
        login = self.menu.addAction("Start with Windows", lambda: self.start_with_windows(login.isChecked()))
        login.setCheckable(True)
        login.setChecked(startup.load("start_with_windows", True))
        self.phrases_item = self.menu.addAction("My phrases", self.edit_phrases)
        self.menu.addAction("My keywords", self.edit_keywords)
        self.phone_item = self.menu.addAction("Connect my phone", self.connect_phone)
        self.menu.addAction("What he heard and did", lambda: subprocess.Popen(["notepad.exe", str(LOG)]))
        self.menu.addSeparator()
        self.menu.addAction("Quit Jarvis", self.quit)
        for item in (self.talk, self.pause, self.voices.menuAction(), self.phone_item, self.model_item, self.phrases_item):
            item.setEnabled(False)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and self.poke())
        self.tray.show()

        self.answer, self.answered = None, threading.Event()
        self.key_wanted.connect(self.ask_for_key)
        self.ready.connect(self.on_ready)
        self.broken.connect(self.on_broken)
        self.phone_code.connect(self.show_phone_code)
        self.phone_problem.connect(lambda text: QMessageBox.warning(None, "Jarvis", text))
        self.phone_paired.connect(self.on_phone_paired)
        self.phone_box = None
        self.update_found.connect(self.on_update)
        self.start_with_windows(login.isChecked())
        threading.Thread(target=self.work, daemon=True).start()

    # ---- the thread that is Jarvis ----
    def work(self):
        try:
            from .__main__ import connect
            from .app import Jarvis
            from .audio import DeviceLost, current_devices, open_devices
            from .speech import Ears, Voice
            started = time.perf_counter()
            current_devices()       # sets this thread up for Windows audio
            ears, voice = Ears(), Voice()
            while True:
                try:
                    mic, speaker = open_devices()
                    break
                except DeviceLost as e:
                    self.orb.caption = "Plug in a microphone, sir"
                    print(f"   [{e}]", flush=True)
                    time.sleep(3)
            self.orb.caption = "Connecting..."
            jarvis = Jarvis(mic, speaker, ears, voice, lambda announce: connect(announce, self.wait_for_key))
            jarvis.devices = current_devices() if not (config.MIC or config.SPEAKER) else None
            print(f"Ready in {time.perf_counter() - started:.0f}s. Microphone: {mic.name}. Speaker: {speaker.name}.", flush=True)
            hub.phone = phone.Phone(jarvis)
            hub.phone.on_paired = self.phone_paired.emit
            self.jarvis = jarvis
            self.ready.emit()
            jarvis.announcements.put(f"{greeting()} All systems are online.")
            jarvis.run()
        except BaseException as e:
            traceback.print_exc()
            self.broken.emit(f"{e}" if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}")

    def wait_for_key(self, message: str) -> str | None:
        self.answered.clear()
        self.key_wanted.emit(message)
        self.answered.wait()
        return self.answer

    # ---- the window thread ----
    def ask_for_key(self, message: str):
        dialog = ModelWindow(message)
        self.answer = dialog.key if dialog.exec() else None
        self.answered.set()

    def on_ready(self):
        self.orb.jarvis = self.jarvis
        self.tray.setToolTip('Jarvis: say "Hey Jarvis"')
        group = QActionGroup(self.voices)
        for name in self.jarvis.voice.styles:
            action = self.voices.addAction(name, lambda n=name: self.choose_voice(n))
            action.setCheckable(True)
            action.setChecked(name == self.jarvis.voice.name)
            group.addAction(action)
        for item in (self.talk, self.pause, self.voices.menuAction(), self.phone_item, self.model_item, self.phrases_item):
            item.setEnabled(True)
        self.show_phone_state()
        self.show_model()
        if config.ALERTS:
            Guard(self.jarvis.remind).start()
        update.watch(self.update_found.emit)

    # ---- the AI ----
    def show_model(self):
        service, model = providers.chosen()
        self.model_item.setText(f"AI model: {'Gemini, ' if model == providers.AUTOMATIC else ''}{model.rpartition('/')[2].lower()}")

    def choose_model(self):
        dialog = ModelWindow()
        if not dialog.exec():
            return
        self.show_model()

        def switch():       # waits for any answer he is in the middle of
            self.jarvis.brain.use(dialog.service, dialog.model, dialog.key)
            self.jarvis.announcements.put("My new mind is in place, sir.")
        threading.Thread(target=switch, daemon=True).start()

    def on_update(self, version: str):
        self.menu.insertAction(self.menu.actions()[0], self.menu.addAction(
            f"Get version {version}", lambda: QDesktopServices.openUrl(QUrl(update.PAGE))))
        self.tray.showMessage("Jarvis", f"Version {version} is out. You have {__version__}. Right-click my icon to get it.", self.icon)

    # ---- the phone ----
    def show_phone_state(self):
        self.phone_item.setText("Disconnect my phone" if hub.phone.linked else "Connect my phone")

    def connect_phone(self):
        if hub.phone.linked:
            sure = QMessageBox.question(None, "Jarvis", "Disconnect your phone? You can connect it again at any time.")
            if sure == QMessageBox.StandardButton.Yes:
                hub.phone.disconnect()
                self.show_phone_state()
            return
        dialog = QInputDialog()
        dialog.setWindowTitle("Connect my phone")
        dialog.setLabelText(phone.HELP)
        dialog.setTextEchoMode(QLineEdit.EchoMode.Password)
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        if not dialog.exec() or not (token := dialog.textValue().strip()):
            return

        def check():
            try:
                self.phone_code.emit(*hub.phone.begin(token))
            except phone.TelegramError as e:
                self.phone_problem.emit("Telegram didn't accept that token. Copy the whole line BotFather gave you, and try again."
                                        if e.status in (401, 404) else str(e))
            except OSError:
                self.phone_problem.emit("I can't reach Telegram. Check the internet and try again.")
        threading.Thread(target=check, daemon=True).start()

    def show_phone_code(self, bot: str, code: str):
        box = self.phone_box = QMessageBox(QMessageBox.Icon.Information, "Connect my phone",
                                           f"Nearly there. On your phone, open Telegram, search for @{bot}, press Start and send it this code:\n\n"
                                           f"{code}\n\nThe code works for 10 minutes. This box closes by itself once it arrives.")
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        here = box.addButton("Telegram is on this PC", QMessageBox.ButtonRole.ActionRole)
        here.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://t.me/{bot}?start={code}")))
        box.addButton("Close", QMessageBox.ButtonRole.RejectRole)
        box.show()

    def on_phone_paired(self):
        if self.phone_box:
            self.phone_box.close()
        self.show_phone_state()
        self.jarvis.announcements.put("Your phone is connected, sir.")

    def on_broken(self, problem: str):
        QMessageBox.critical(None, "Jarvis", f"Jarvis had to stop.\n\n{problem}\n\nDetails are in {LOG}")
        self.quit()

    def poke(self):
        if self.jarvis and not self.pause.isChecked():
            self.jarvis.poke.set()

    def set_paused(self):
        self.jarvis.paused = self.pause.isChecked()
        self.tray.setIcon(self.icon_paused if self.jarvis.paused else self.icon)
        self.tray.setToolTip("Jarvis is paused" if self.jarvis.paused else 'Jarvis: say "Hey Jarvis"')

    def choose_voice(self, name: str):
        self.jarvis.voice.choose(name)
        self.jarvis.announcements.put("Good evening, sir. How does this sound?")

    def edit_phrases(self):
        self.phrase_box = PhraseWindow(self.jarvis.brain.apps)
        self.phrase_box.show()

    def edit_keywords(self):
        names.make_file()
        subprocess.Popen(["notepad.exe", str(names.FILE)])

    def show_always(self, on: bool):
        self.orb.always = on
        startup.save("always_show", on)

    def start_with_windows(self, on: bool):
        startup.save("start_with_windows", on)
        try:
            startup.install(self.icon, on)
        except Exception:
            traceback.print_exc()

    def quit(self):
        self.tray.hide()
        self.orb.hide()
        self.dashboard.hide()
        sys.stdout.flush()
        os._exit(0)     # the listening thread is blocked on the microphone


def run():
    qt = QApplication(["Jarvis"])
    qt.setQuitOnLastWindowClosed(False)
    App(qt).setParent(qt)
    qt.exec()
