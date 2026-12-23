"""Live readings from this PC, taken only while the command centre is open."""
import ctypes
import os
import threading
import time
from collections import deque

import psutil

SECONDS = 60


class Graphics:
    """Load and temperature of an NVIDIA card, from the library its driver installs."""

    def __init__(self):
        self.lib, self.card = None, ctypes.c_void_p()
        try:
            lib = ctypes.CDLL("nvml.dll")
            if lib.nvmlInit_v2() == 0 and lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.card)) == 0:
                self.lib = lib
        except (OSError, AttributeError):
            pass

    def read(self) -> tuple[int, int] | None:
        """(percent busy, degrees C)"""
        load, heat = (ctypes.c_uint * 2)(), ctypes.c_uint()
        if not self.lib or self.lib.nvmlDeviceGetUtilizationRates(self.card, load):
            return None
        self.lib.nvmlDeviceGetTemperature(self.card, 0, ctypes.byref(heat))
        return load[0], heat.value


class Stats:
    def __init__(self):
        self.history = {name: deque([0.0] * SECONDS, SECONDS) for name in ("cpu", "memory", "graphics", "network")}
        self.heat = self.battery = self.disk_free = self.weather = None
        self.used_gb = self.total_gb = 0.0
        self.has_graphics = False
        self.on = threading.Event()
        threading.Thread(target=self._work, daemon=True).start()
        threading.Thread(target=self._weather, daemon=True).start()

    def _work(self):
        graphics, last = Graphics(), None
        while True:
            if not self.on.is_set():
                last = None
                self.on.wait()
                psutil.cpu_percent()
            now, net = time.perf_counter(), psutil.net_io_counters()
            received = net.bytes_recv + net.bytes_sent if net else 0
            if last:
                memory = psutil.virtual_memory()
                self.used_gb, self.total_gb = (memory.total - memory.available) / 2**30, memory.total / 2**30
                self.history["cpu"].append(psutil.cpu_percent())
                self.history["memory"].append(memory.percent)
                self.history["network"].append(max(0, received - last[1]) / (now - last[0]) / 2**20)
                card = graphics.read()
                self.has_graphics = card is not None
                self.history["graphics"].append(card[0] if card else 0)
                self.heat = card[1] if card else None
                self.battery = psutil.sensors_battery()
                self.disk_free = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 2**30
            last = now, received
            time.sleep(1)

    def _weather(self):
        from . import lookup
        while True:
            self.on.wait()
            try:
                self.weather = lookup.home_weather()
            except (OSError, ValueError, KeyError):
                pass        # no internet: keep the last one and try again
            time.sleep(10)  # home_weather only asks the internet every 15 minutes
