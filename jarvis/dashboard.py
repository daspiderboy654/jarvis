"""The command centre: a full screen display with Jarvis in the middle and the user's day and PC around him."""
import math
import re
import time
from datetime import datetime, timedelta

import numpy as np
import psutil
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
                           QRadialGradient)
from PySide6.QtWidgets import QApplication, QWidget

from . import hub, startup
from .planner import clock, day
from .stats import SECONDS, Stats

CYAN, PINK, MINT, GOLD = QColor(64, 196, 255), QColor(255, 70, 150), QColor(72, 240, 220), QColor(255, 190, 90)
TEXT, DIM = QColor(232, 246, 255), QColor(120, 160, 190)
WORDS = {"starting": "WAKING UP", "idle": "STANDING BY", "listening": "LISTENING", "thinking": "THINKING", "speaking": "SPEAKING",
         "no_mic": "NO MICROPHONE"}
LEFT, CENTRE, RIGHT = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignRight
MIDDLE, TOP = Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignTop


def faded(colour, alpha: float) -> QColor:
    colour = QColor(colour)
    colour.setAlphaF(max(0.0, min(1.0, alpha)))
    return colour


def ball(count: int) -> np.ndarray:
    """Points spread evenly over a sphere."""
    i = np.arange(count) + 0.5
    height, angle = 1 - 2 * i / count, math.pi * (1 + 5 ** 0.5) * i
    ring = np.sqrt(1 - height ** 2)
    return np.stack([np.cos(angle) * ring, height, np.sin(angle) * ring], axis=1)


class Core(QWidget):
    """The dotted sphere that moves with his voice, and what is being said. Redrawn 30 times a second."""

    def __init__(self, board):
        super().__init__(board)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.board, self.points = board, ball(1100)

    def paintEvent(self, event):
        board, orb, u = self.board, self.board.orb, self.board.unit
        p = QPainter(self)
        p.drawPixmap(QPointF(-self.x(), -self.y()), board.back)     # the background behind this part
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        colour, t, level, turn = QColor(*(round(c) for c in orb.colour)), time.perf_counter(), orb.level, orb.turn
        middle, r = QPointF(self.width() / 2, 235 * u), 205 * u

        glow = QRadialGradient(middle, r * 1.12)
        for place, alpha in ((0, 0.30 + 0.3 * level), (0.6, 0.10 + 0.1 * level), (1, 0)):
            glow.setColorAt(place, faded(colour, alpha))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(middle, r * 1.12, r * 1.12)
        p.setBrush(Qt.BrushStyle.NoBrush)

        for i in range(120):        # tick marks that jump with the sound
            angle = math.tau * i / 120
            jump = level * (0.5 + 0.5 * math.sin(i * 0.9 + t * 8) * math.sin(i * 0.31 - t * 5))
            inner, outer = r * 0.80, r * (0.80 + (0.055 if i % 10 == 0 else 0.03) + 0.13 * jump)
            p.setPen(QPen(faded(colour, 0.35 + 0.6 * jump), max(1.0, 2 * u)))
            x, y = math.cos(angle), math.sin(angle)
            p.drawLine(QPointF(middle.x() + x * inner, middle.y() + y * inner), QPointF(middle.x() + x * outer, middle.y() + y * outer))
        for size, width, speed, alpha, arcs in ((0.97, 1.5, 0.25, 0.5, ((0, 100), (130, 60), (220, 110))),
                                                (0.73, 5, -0.5, 0.75, ((10, 70), (190, 70))),
                                                (0.68, 1.5, 0.8, 0.6, ((0, 140), (180, 140)))):
            p.setPen(QPen(faded(colour, alpha), width * u, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            box = QRectF(middle.x() - r * size, middle.y() - r * size, 2 * r * size, 2 * r * size)
            for start, length in arcs:
                p.drawArc(box, round((start + math.degrees(turn * speed)) * 16), length * 16)

        x, y, z = self.points.T
        spin, tilt = turn * 0.6, 0.35
        x, z = x * math.cos(spin) - z * math.sin(spin), x * math.sin(spin) + z * math.cos(spin)
        y, z = y * math.cos(tilt) - z * math.sin(tilt), y * math.sin(tilt) + z * math.cos(tilt)
        swell = r * (0.53 + 0.05 * level) * (1 + (0.015 + 0.13 * level) * np.sin(5 * x + t * 4) * np.sin(4 * y - t * 3))
        across, down = middle.x() + x * swell, middle.y() + y * swell
        near = np.clip(((z + 1) * 3).astype(int), 0, 5)         # six layers, back to front
        for layer in range(6):
            chosen = near == layer
            shine = colour.lighter(100 + 12 * layer)
            p.setPen(QPen(faded(shine, 0.14 + 0.16 * layer), (1.3 + 0.42 * layer) * u, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints(QPolygonF([QPointF(a, b) for a, b in zip(across[chosen].tolist(), down[chosen].tolist())]))

        board.write(p, WORDS[orb.state], QRectF(0, 452 * u, self.width(), 24 * u), 13, faded(colour, 0.95), CENTRE | MIDDLE, spacing=6)
        quiet = orb.state == "idle" and time.perf_counter() - orb.last_active > 6
        said, answer = ("", "At your service, sir.") if quiet else (orb.said, orb.caption)
        if said:
            board.write(p, f"You: {said}", QRectF(30 * u, 480 * u, self.width() - 60 * u, 26 * u), 13, DIM, CENTRE | MIDDLE)
        board.write(p, answer, QRectF(20 * u, 508 * u, self.width() - 40 * u, 72 * u), 21, TEXT, CENTRE | TOP, wrap=True, bold=True)
        p.end()


class Dashboard(QWidget):
    WIDTH, HEIGHT = 1920, 1080      # everything is laid out for this size, then scaled

    def __init__(self, orb):
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle("Jarvis command centre")
        self.setMinimumSize(960, 540)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.orb, self.stats = orb, Stats()
        self.unit, self.left, self.top, self.back = 1.0, 0.0, 0.0, QPixmap(1, 1)
        self.core = Core(self)
        self.fast = QTimer(self, timeout=self.core.update, interval=33)
        self.slow = QTimer(self, timeout=self.redraw, interval=1000)

    # ---- the window ----
    def open(self, on: bool = True):
        if not on:
            return self.close()
        if self.isVisible() and not self.isMinimized():
            return self.raise_()
        main = QApplication.primaryScreen()
        screen = next((s for s in QApplication.screens() if s is not main), main)   # leave the main screen free if there are two
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, screen is not main)
        self.setGeometry(screen.geometry())
        self.showFullScreen()
        if screen is main:
            self.raise_()
            self.activateWindow()

    def covers_orb(self) -> bool:
        """Whether the user can already see him here, so the small orb isn't needed."""
        return self.isVisible() and not self.isMinimized() and (self.isActiveWindow() or self.screen() is not QApplication.primaryScreen())

    def showEvent(self, event):
        self.stats.on.set()
        self.redraw()
        self.fast.start()
        self.slow.start()

    def hideEvent(self, event):
        self.stats.on.clear()
        self.fast.stop()
        self.slow.stop()

    def resizeEvent(self, event):
        self.unit = min(self.width() / self.WIDTH, self.height() / self.HEIGHT)
        self.left, self.top = (self.width() - self.WIDTH * self.unit) / 2, (self.height() - self.HEIGHT * self.unit) / 2
        self.core.setGeometry(self.box(480, 80, 960, 590).toRect())
        self.redraw()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_F, Qt.Key.Key_F11):
            self.mouseDoubleClickEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.isFullScreen():
            area = self.screen().availableGeometry()
            self.showNormal()
            self.setGeometry(area.adjusted(area.width() // 6, area.height() // 6, -area.width() // 6, -area.height() // 6))
        else:
            self.showFullScreen()

    # ---- drawing ----
    def box(self, x, y, w, h) -> QRectF:
        u = self.unit
        return QRectF(self.left + x * u, self.top + y * u, w * u, h * u)

    def write(self, p, text, box: QRectF, size, colour, where, wrap=False, bold=False, spacing=0.0, digits=False):
        font = QFont("Bahnschrift" if digits or spacing else "Segoe UI")
        font.setPixelSize(max(6, round(size * self.unit * 1.25)))
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        if spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing * self.unit)
        measure = QFontMetricsF(font)
        if not wrap:
            text = measure.elidedText(text, Qt.TextElideMode.ElideRight, box.width() + 1)
        else:
            while len(text) > 20 and measure.boundingRect(box, where | Qt.TextFlag.TextWordWrap, text).height() > box.height():
                text = text[:-12].rstrip(". ") + "..."
        p.setFont(font)
        p.setPen(colour)
        p.drawText(box, where | (Qt.TextFlag.TextWordWrap if wrap else Qt.TextFlag.TextSingleLine), text)

    def paintEvent(self, event):
        QPainter(self).drawPixmap(0, 0, self.back)

    def redraw(self):
        """Draw everything except the sphere. Once a second is enough."""
        ratio = self.devicePixelRatioF()
        self.back = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
        self.back.setDevicePixelRatio(ratio)
        p = QPainter(self.back)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        shade = QRadialGradient(self.width() / 2, self.height() * 0.32, self.width() * 0.65)
        for place, c in ((0, QColor(8, 30, 74)), (0.5, QColor(4, 14, 40)), (1, QColor(2, 6, 18))):
            shade.setColorAt(place, c)
        p.fillRect(self.rect(), QBrush(shade))
        p.setPen(QPen(faded(CYAN, 0.045), 1))
        step = 48 * self.unit
        for i in range(1, int(self.width() / step) + 1):
            p.drawLine(QPointF(i * step, 0), QPointF(i * step, self.height()))
        for i in range(1, int(self.height() / step) + 1):
            p.drawLine(QPointF(0, i * step), QPointF(self.width(), i * step))

        now = datetime.now()
        self.write(p, "J.A.R.V.I.S.", self.box(40, 24, 500, 40), 22, CYAN, LEFT | MIDDLE, spacing=6, bold=True)
        self.write(p, "Say \"close the command centre\", or press Esc", self.box(1380, 24, 500, 40), 11, DIM, RIGHT | MIDDLE)
        self._graphs(p)
        self._time(p, now)
        self._day(p, now)
        p.end()
        self.update()

    def panel(self, p, x, y, w, h, title, side=""):
        box, u = self.box(x, y, w, h), self.unit
        p.setPen(QPen(faded(CYAN, 0.22), 1))
        p.setBrush(QColor(6, 20, 46, 170))
        p.drawRoundedRect(box, 6 * u, 6 * u)
        p.setPen(QPen(CYAN, 2.5 * u))
        p.drawLine(box.topLeft(), box.topLeft() + QPointF(46 * u, 0))
        self.write(p, title, self.box(x + 18, y + 12, w - 36, 22), 11, CYAN, LEFT | MIDDLE, spacing=3)
        if side:
            self.write(p, side, self.box(x + 18, y + 12, w - 36, 22), 11, DIM, RIGHT | MIDDLE)

    def _graphs(self, p):
        s, last = self.stats, {name: values[-1] for name, values in self.stats.history.items()}
        speed = last["network"]
        rows = [("PROCESSOR", "cpu", f"{last['cpu']:.0f}%", "", CYAN), ("MEMORY", "memory", f"{last['memory']:.0f}%",
                 f"{s.used_gb:.1f} of {s.total_gb:.0f} GB", MINT)]
        if s.has_graphics:
            rows.append(("GRAPHICS", "graphics", f"{last['graphics']:.0f}%", f"{s.heat}°C" if s.heat else "", GOLD))
        rows.append(("NETWORK", "network", f"{speed:.1f} MB/s" if speed >= 1 else f"{speed * 1024:.0f} KB/s", "", PINK))
        height = (960 - 20 * (len(rows) - 1)) / len(rows)
        for i, (title, name, value, side, colour) in enumerate(rows):
            y = 80 + i * (height + 20)
            self.panel(p, 40, y, 400, height, title, side)
            self.write(p, value, self.box(58, y + 38, 364, 48), 30, TEXT, LEFT | MIDDLE, digits=True)
            values = list(s.history[name])
            self._line(p, self.box(58, y + 96, 364, height - 114), values, max(1.0, *values) if name == "network" else 100, colour)

    def _line(self, p, box, values, most, colour):
        points = [QPointF(box.left() + box.width() * i / (SECONDS - 1), box.bottom() - box.height() * min(1, v / most))
                  for i, v in enumerate(values)]
        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        under = QPainterPath(line)
        under.lineTo(box.bottomRight())
        under.lineTo(box.bottomLeft())
        fill = QLinearGradient(box.topLeft(), box.bottomLeft())
        fill.setColorAt(0, faded(colour, 0.45))
        fill.setColorAt(1, faded(colour, 0.03))
        p.fillPath(under, QBrush(fill))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(colour, 2 * self.unit))
        p.drawPath(line)

    def _time(self, p, now):
        self.panel(p, 480, 690, 960, 210, f"{now:%A} {now.day} {now:%B}".upper())
        self.write(p, f"{now:%I:%M:%S}".lstrip("0"), self.box(480, 722, 960, 160), 104, TEXT, CENTRE | MIDDLE, digits=True, bold=True)
        self.write(p, f"{now:%p}", self.box(1300, 722, 110, 160), 24, CYAN, RIGHT | MIDDLE, digits=True)
        s, up = self.stats, int(time.time() - psutil.boot_time()) // 60
        power = "Mains" if not s.battery else f"{s.battery.percent:.0f}%{' +' if s.battery.power_plugged else ''}"
        for i, (title, value) in enumerate((("BATTERY", power), ("DISK FREE", f"{s.disk_free:.0f} GB" if s.disk_free else "..."),
                                            ("PC ON FOR", f"{up // 1440}d {up // 60 % 24}h" if up >= 1440 else f"{up // 60}h {up % 60}m"),
                                            ("REQUESTS", f"{hub.asked}"))):
            x = 480 + i * 245
            self.panel(p, x, 920, 225, 120, title)
            self.write(p, value, self.box(x + 18, 958, 190, 66), 30, TEXT, LEFT | MIDDLE, digits=True)

    def _rows(self, p, y, rows, empty, room):
        """rows: (left text, right text, colour of the marker)"""
        if not rows:
            return self.write(p, empty, self.box(1498, y, 364, room * 34), 13, DIM, LEFT | TOP, wrap=True)
        if len(rows) > room:
            rows = rows[:room - 1] + [(f"and {len(rows) - room + 1} more", "", DIM)]
        for i, (text, side, colour) in enumerate(rows):
            p.fillRect(self.box(1498, y + i * 34 + 8, 4, 18), colour)
            wide = 150 if side else 0
            self.write(p, text, self.box(1514, y + i * 34, 348 - wide, 34), 14, TEXT, LEFT | MIDDLE)
            if side:
                self.write(p, side, self.box(1862 - wide, y + i * 34, wide, 34), 12, DIM, RIGHT | MIDDLE)

    @staticmethod
    def _title(text):
        text = re.sub(r"^(?:a|an|the|my) ", "", text, flags=re.I)
        return text[:1].upper() + text[1:]

    @staticmethod
    def _date(when):
        name = day(when)
        return "" if name == "today" else "Tomorrow, " if name == "tomorrow" else f"{when:%a} {when.day} {when:%b}, "

    def _day(self, p, now):
        x, w = 1480, 400
        sky = self.stats.weather
        self.panel(p, x, 80, w, 170, "WEATHER", sky["place"] if sky else "")
        if sky:
            self.write(p, f"{sky['temperature']}°", self.box(x + 18, 122, 150, 80), 50, TEXT, LEFT | MIDDLE, digits=True)
            self.write(p, sky["sky"].capitalize(), self.box(x + 170, 126, 212, 34), 16, TEXT, RIGHT | MIDDLE, bold=True)
            self.write(p, f"Feels like {sky['feels']}°", self.box(x + 170, 160, 212, 28), 12, DIM, RIGHT | MIDDLE)
            self.write(p, f"High {sky['high']}°   Low {sky['low']}°   Rain {sky['rain']}%", self.box(x + 18, 208, 364, 28), 12, DIM, LEFT | MIDDLE)
        else:
            known = startup.load("home_town", None)
            self.write(p, "Checking the sky..." if known else "Tell him \"I live in\" and your town, and your weather appears here.",
                       self.box(x + 18, 124, 364, 100), 13, DIM, LEFT | TOP, wrap=True)

        plans = hub.planner.between(now, now + timedelta(days=60)) if hub.planner else []
        self.panel(p, x, 270, w, 290, "COMING UP")
        self._rows(p, 312, [(self._title(title), f"{self._date(when)}{clock(when)}",
                             CYAN if day(when) == "today" else DIM) for when, title in plans],
                   "Nothing planned. Try \"put the dentist in my calendar for Friday at three\".", 7)

        lists = dict(hub.planner.lists) if hub.planner else {}
        jobs = [(item, "" if name == "to-do" else name, MINT if name == "to-do" else GOLD)
                for name in sorted(lists, key=lambda n: n != "to-do") for item in list(lists[name])]
        self.panel(p, x, 580, w, 290, "TO DO", f"{len(jobs)}" if jobs else "")
        self._rows(p, 622, jobs, "All clear. Try \"add homework to my to-do list\".", 7)

        running = sorted(hub.timers.remaining().items(), key=lambda t: t[1]) if hub.timers else []
        self.panel(p, x, 890, w, 150, "TIMERS")
        self._rows(p, 930, [(name, f"{left // 3600}:{left // 60 % 60:02}:{left % 60:02}" if left >= 3600 else f"{left // 60}:{left % 60:02}", PINK)
                            for name, left in running], "None running.", 3)
