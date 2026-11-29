from __future__ import annotations

import math
import random
import time
from datetime import datetime

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPaintEvent, QPainter, QPen, QRegion
from PySide6.QtWidgets import QWidget


class ParticleOverlay(QWidget):
    """Native particle layer that does not consume Chromium's render thread."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self._random = random.Random()
        self._particles: list[dict[str, float | int]] = []
        self._enabled = True
        self._target = 56
        self._speed = 1.0
        self._last_frame = time.perf_counter()
        self._colors = _palette(datetime.now().hour)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        # 30 FPS is visually continuous for these slow particles and leaves the
        # UI thread enough headroom for Windows font/layout work.
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._advance)

    def set_colors(self, colors: tuple[str, ...]) -> None:
        self._colors = tuple(QColor(color) for color in colors)

    def apply_settings(self, settings: dict) -> None:
        self._enabled = settings.get("particles", True) is not False
        self._target = {"minimal": 32, "standard": 56}.get(settings.get("particleAmount"), 80)
        self._speed = {"calm": 0.76, "standard": 1.0}.get(settings.get("particleMotion"), 1.28)
        self._ensure_particles()
        if self._enabled:
            self.show()
            self.raise_()
            self.resume()
        else:
            self.suspend()
            self.hide()

    def resume(self) -> None:
        if self._enabled and not self._timer.isActive():
            self._last_frame = time.perf_counter()
            self._timer.start()

    def suspend(self) -> None:
        self._timer.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.resume()

    def hideEvent(self, event) -> None:
        self.suspend()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if event.oldSize().isEmpty():
            self._ensure_particles()

    def _ensure_particles(self) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        while len(self._particles) < self._target:
            particle: dict[str, float | int] = {}
            self._reset(particle, True)
            self._particles.append(particle)
        del self._particles[self._target :]

    def _reset(self, particle: dict[str, float | int], initial: bool) -> None:
        width, height = max(self.width(), 1), max(self.height(), 1)
        if initial or self._random.random() < 0.72:
            particle["x"] = self._random.random() * width
            particle["y"] = self._random.random() * height if initial else height + 10 + self._random.random() * 70
        else:
            particle["x"] = -10 - self._random.random() * 45
            particle["y"] = height * (0.28 + self._random.random() * 0.72)
        particle["radius"] = 0.55 + self._random.random() * 1.35
        particle["speed_y"] = 78 + self._random.random() * 92
        particle["speed_x"] = 22 + self._random.random() * 48
        particle["streak"] = 2.8 + self._random.random() * 6.5
        particle["sway"] = 1.2 + self._random.random() * 4.2
        particle["sway_speed"] = 0.7 + self._random.random() * 1.35
        particle["phase"] = self._random.random() * math.tau
        particle["pulse"] = self._random.random() * math.tau
        particle["pulse_speed"] = 0.25 + self._random.random() * 0.7
        particle["color"] = self._random.randrange(3)

    def _advance(self) -> None:
        now = time.perf_counter()
        delta = min(now - self._last_frame, 0.05)
        self._last_frame = now
        self._ensure_particles()
        dirty_tiles: set[tuple[int, int]] = set()
        tile_size = 160
        margin = 14

        def mark(x: float, y: float) -> None:
            left, top = int((x - margin) // tile_size), int((y - margin) // tile_size)
            right, bottom = int((x + margin) // tile_size), int((y + margin) // tile_size)
            for tile_y in range(top, bottom + 1):
                for tile_x in range(left, right + 1):
                    dirty_tiles.add((tile_x, tile_y))

        for particle in self._particles:
            old_x, old_y = float(particle["x"]), float(particle["y"])
            mark(old_x, old_y)
            particle["y"] = old_y - float(particle["speed_y"]) * self._speed * delta
            particle["x"] = old_x + (
                float(particle["speed_x"]) * self._speed
                + math.sin(now * float(particle["sway_speed"]) + float(particle["phase"])) * float(particle["sway"])
            ) * delta
            particle["pulse"] = float(particle["pulse"]) + delta * float(particle["pulse_speed"])
            if float(particle["y"]) < -18 or float(particle["x"]) > self.width() + 18:
                self._reset(particle, False)
            mark(float(particle["x"]), float(particle["y"]))
        # Tiny per-particle rectangles fragment QRegion and eventually stall;
        # repainting the whole translucent window makes complex item views below
        # it flash. Coarse fixed tiles keep both the region count and repaint area
        # bounded and stable.
        dirty = QRegion()
        for tile_x, tile_y in dirty_tiles:
            dirty |= QRegion(tile_x * tile_size, tile_y * tile_size, tile_size, tile_size)
        dirty &= QRegion(self.rect())
        dirty -= self._protected_region()
        if not dirty.isEmpty():
            self.update(dirty)

    def _protected_region(self) -> QRegion:
        """Keep animated translucency away from virtualized relic viewports."""
        protected = QRegion()
        window = self.window()
        if window is None:
            return protected
        for widget in window.findChildren(QWidget, "saveRelicList"):
            if not widget.isVisible():
                continue
            viewport = getattr(widget, "viewport", lambda: widget)()
            top_left = viewport.mapTo(self, viewport.rect().topLeft())
            protected |= QRegion(QRect(top_left, viewport.size()))
        return protected

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._enabled:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRegion(event.region() - self._protected_region())
        colors = self._colors
        for particle in self._particles:
            x, y = float(particle["x"]), float(particle["y"])
            speed_x, speed_y = float(particle["speed_x"]), float(particle["speed_y"])
            magnitude = math.hypot(speed_x, speed_y)
            tail = QPointF(
                x - speed_x / magnitude * float(particle["streak"]),
                y + speed_y / magnitude * float(particle["streak"]),
            )
            head = QPointF(x, y)
            alpha = int(60 + (math.sin(float(particle["pulse"])) + 1) * 42)
            base = colors[int(particle["color"])]

            glow = QColor(base)
            glow.setAlpha(alpha // 7)
            glow_pen = QPen(glow, max(2.1, float(particle["radius"]) * 3.3), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(glow_pen)
            painter.drawLine(tail, head)

            core = QColor(base)
            core.setAlpha(int(alpha * 0.68))
            core_pen = QPen(core, max(0.7, float(particle["radius"]) * 0.82), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(core_pen)
            painter.drawLine(tail, head)

            hot = QColor(*(_mix(channel) for channel in (base.red(), base.green(), base.blue())), alpha)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(hot)
            radius = float(particle["radius"])
            painter.drawEllipse(head, radius, radius)


def _mix(channel: int) -> int:
    return min(255, round(channel + (255 - channel) * 0.48))


def _palette(hour: int) -> tuple[QColor, QColor, QColor]:
    if 6 <= hour < 12:
        return QColor(103, 196, 255), QColor(111, 231, 235), QColor(164, 183, 255)
    if 12 <= hour < 18:
        return QColor(255, 178, 91), QColor(255, 115, 103), QColor(245, 151, 193)
    return QColor(147, 102, 210), QColor(88, 66, 145), QColor(199, 159, 215)
