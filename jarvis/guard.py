"""Speaks up, without being asked, when the PC needs attention."""
import os
import threading
import time
import traceback

import psutil

from .stats import Graphics


class Guard:
    def __init__(self, say):
        self.say, self.told, self.hot = say, set(), 0

    def look(self, battery, disk_free_gb: float, heat: int | None):
        """Called once a minute. Each problem is mentioned once, until it has gone away."""
        low = bool(battery and not battery.power_plugged and battery.percent <= 20)
        self._mention("battery", low, not low, battery and f"Sir, the battery is down to {battery.percent:.0f} percent. You may want to plug in.")
        self._mention("disk", disk_free_gb < 5, disk_free_gb > 8, f"Sir, there's only {disk_free_gb:.0f} gigabytes left on your disk.")
        self.hot = self.hot + 1 if heat and heat >= 90 else 0
        self._mention("heat", self.hot >= 3, not heat or heat < 80, f"Sir, the graphics card has been at {heat} degrees for a while. It could use some air.")

    def _mention(self, name, wrong, over, words):
        if wrong and name not in self.told:
            self.told.add(name)
            self.say(words)
        elif over:
            self.told.discard(name)

    def start(self):
        def work():
            graphics = Graphics()
            while True:
                time.sleep(60)
                try:
                    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 2**30
                    self.look(psutil.sensors_battery(), disk, (graphics.read() or (0, None))[1])
                except Exception:
                    traceback.print_exc()
        threading.Thread(target=work, daemon=True).start()
