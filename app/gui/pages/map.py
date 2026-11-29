from __future__ import annotations
import math
import html
import json
import os
import random
import re
import traceback
from pathlib import Path
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QVBoxLayout, QWidget
from app.services import AppServices
from app.gui.widgets import BasePage, StableComboBox, help_button, warning_icon


RED_FIELD_BOSS_KINDS = {
    46520, 46530, 46540, 46560, 46580, 46630, 46640,
    46660, 46670, 46680, 46740, 46870,
}

WHITE_FIELD_BOSS_KINDS = {
    45510, 46510, 46550, 46570, 46590, 46620, 46650, 46690,
    46710, 46720, 46770, 46810, 46820, 46860, 46880, 46910, 46950,
}

CAMP_CONTENT_KINDS = frozenset(range(32000, 32202))

def map_surface_icon_name(kind: int, category: str = "", danger: bool = False) -> str:
    """Return the map marker selected for each known landmark category."""
    if category == "merchant":
        return "MENU_MenuIcon_42024.png"
    if category == "hollowLargeMerchant":
        return "MENU_MAP_21.png"
    if category == "legendaryMerchant":
        return "MENU_MAP_42049_079.png"
    if category == "forestBlessing":
        return "MENU_MenuIcon_42200.png"
    if category == "nightCircle":
        return "MENU_MenuIcon_42220.png"
    if category == "evergaol":
        return "MENU_MenuIcon_42004.png"
    if category == "fieldBoss":
        return "MENU_MenuIcon_42027.png" if danger else "MENU_MenuIcon_42015.png"
    if category == "mageTower" or kind in (40000, 51100):
        return "MENU_MenuIcon_42005.png"
    if category == "tower":
        return "MENU_MenuIcon_42043.png"
    if kind in RED_FIELD_BOSS_KINDS:
        return "MENU_MenuIcon_42027.png"
    if kind in WHITE_FIELD_BOSS_KINDS:
        return "MENU_MenuIcon_42015.png"
    if category == "castle":
        return "MENU_MenuIcon_42010.png"
    if 34000 <= kind <= 34300:
        return "MENU_MenuIcon_42002.png"
    if kind == 37900:
        return "MENU_MenuIcon_42003.png"
    if 40000 <= kind <= 40009:
        return "MENU_MenuIcon_42005.png"
    if 40900 <= kind <= 40909:
        return "MENU_MenuIcon_42021.png"
    if 30000 <= kind <= 30301:
        return "MENU_MenuIcon_42006.png"
    if kind in CAMP_CONTENT_KINDS:
        return "MENU_MenuIcon_42009.png"
    if 38000 <= kind <= 38101:
        return "MENU_MenuIcon_42023.png"
    if kind in {41000, 41001, 41010, 41011}:
        return "MENU_MenuIcon_42001.png"
    if kind in {45000, 45001, 45010, 45011}:
        return "MENU_MAP_124.png"
    if kind in {44010, 44011}:
        return "MENU_MAP_135.png"
    if 51100 <= kind <= 51109:
        return "MENU_MenuIcon_42005.png"
    if 52400 <= kind <= 52499:
        return "MENU_MenuIcon_42023.png"
    if 52500 <= kind <= 52599:
        return "MENU_MenuIcon_42002.png"
    if 50000 <= kind <= 50099:
        return "MENU_MenuIcon_42047.png"
    if 50100 <= kind <= 50199:
        return "MENU_MenuIcon_42048.png"
    if kind in {53580, 53590}:
        return "MENU_MenuIcon_42045.png"
    if kind in {53670, 53680}:
        return "MENU_MenuIcon_42044.png"
    return ""

MAP_ATTRIBUTE_ICON_BY_KIND = {
    30301: 42600,
    32200: 42601, 32101: 42601,
    32102: 42602,
    34003: 42603, 38000: 42603,
    34100: 42604, 34101: 42604,
    34001: 42606,
    34200: 42607,
    34002: 42608, 34103: 42608,
    34104: 42609,
    32201: 42610,
    34102: 42600, 38100: 42601, 34300: 42602,
    50001: 42604, 50011: 42604, 50020: 42608,
    50030: 42609, 50040: 42605, 50050: 42610, 50060: 42606,
    50102: 42606, 50103: 42602, 50104: 42603,
    50113: 42601, 50114: 42604, 50116: 42602,
    52400: 42603, 52420: 42608, 52450: 42609, 52460: 42602,
    52500: 42606, 52520: 42604, 52550: 42600, 52570: 42609,
}

def map_attribute_icon_name(kind: int, name: str = "") -> str:
    icon_id = MAP_ATTRIBUTE_ICON_BY_KIND.get(kind)
    return f"MENU_MenuIcon_{icon_id}.png" if icon_id else ""

class MapCanvas(QWidget):
    startSelected = Signal(int)
    pointSelected = Signal(str)
    pointCleared = Signal(str)
    crystalSelected = Signal(int)
    crystalCleared = Signal(int)
    MAP_CROP = (.034, .048, .931, .922)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.pixmap = QPixmap()
        self.lower_pixmap = QPixmap()
        project_root = Path(str(QApplication.instance().property("projectRoot") or ""))
        self.spawn_pixmap = QPixmap(str(project_root / "app" / "ui" / "assets" / "game" / "map" / "MENU_MAP_61.png"))
        self.map_icon_root = project_root / "app" / "ui" / "assets" / "game" / "map"
        self.map_icon_cache: dict[str, QPixmap] = {}
        self.terrain = 0
        self.points: list[dict] = []
        self.starts: list[dict] = []
        self.selected_start: int | None = None
        self.phase = "spawn"
        self.selected: dict[str, int] = {}
        self.inferred: set[str] = set()
        self.resolved_details: list[dict] = []
        self.focused: str | None = None
        self.crystals: dict = {}
        self.crystal_result: dict = {}
        self.show_crystals = False
        self.map_layer = "surface"
        self.hovered: str | None = None
        self.setMouseTracking(True)

    def set_map(self, path: str, setup: dict, selected: dict[str, int], focused: str | None,
                inferred: set[str] | None = None, selected_start: int | None = None,
                phase: str = "spawn", resolved_details: list[dict] | None = None,
                map_layer: str = "surface", lower_path: str = "",
                show_crystals: bool = False, crystal_result: dict | None = None) -> None:
        self.pixmap = QPixmap(path)
        self.lower_pixmap = QPixmap(lower_path) if lower_path else QPixmap()
        self.points = setup.get("points", [])
        self.terrain = int(setup.get("terrain", 0))
        self.starts = setup.get("starts", [])
        self.selected_start = selected_start
        self.phase = phase
        self.selected = selected
        self.inferred = inferred or set()
        self.resolved_details = resolved_details or []
        self.focused = focused
        self.crystals = setup.get("crystals") or {}
        self.crystal_result = crystal_result or {}
        self.show_crystals = show_crystals
        self.map_layer = map_layer
        self.hovered = None
        self.update()

    def landmark_pixmap(self, kind: int, name: str = "", category: str = "",
                        danger: bool = False) -> QPixmap:
        landmark_name = map_surface_icon_name(kind, category, danger)
        attribute_name = map_attribute_icon_name(kind, name)
        cache_key = f"composite:{landmark_name}:{attribute_name}"
        if cache_key in self.map_icon_cache:
            return self.map_icon_cache[cache_key]
        landmark = QPixmap(str(self.map_icon_root / landmark_name)) if landmark_name else QPixmap()
        attribute = QPixmap(str(self.map_icon_root / attribute_name)) if attribute_name else QPixmap()
        if attribute.isNull():
            self.map_icon_cache[cache_key] = landmark
            return landmark
        combined = QPixmap(56, 56)
        combined.fill(Qt.GlobalColor.transparent)
        icon_painter = QPainter(combined)
        icon_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not landmark.isNull():
            icon_painter.drawPixmap(QRect(0, 0, 46, 46), landmark)
        icon_painter.drawPixmap(QRect(30, 30, 26, 26), attribute)
        icon_painter.end()
        self.map_icon_cache[cache_key] = combined
        return combined

    def crystal_pixmap(self, state: str) -> QPixmap:
        """Render pending, present, and explicitly absent crystal states."""
        cache_key = f"crystal:{state}"
        if cache_key in self.map_icon_cache:
            return self.map_icon_cache[cache_key]
        base_name = "MENU_MAP_42042_072.png" if state == "pending" else "MENU_MAP_42041_071.png"
        base = QPixmap(str(self.map_icon_root / base_name))
        if state != "absent":
            self.map_icon_cache[cache_key] = base
            return base
        combined = QPixmap(100, 100)
        combined.fill(Qt.GlobalColor.transparent)
        icon_painter = QPainter(combined)
        icon_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not base.isNull():
            icon_painter.drawPixmap(QRect(0, 0, 100, 100), base)
        cross = QPixmap(str(self.map_icon_root / "MENU_MAP_204.png"))
        if not cross.isNull():
            icon_painter.drawPixmap(QRect(0, 0, 100, 100), cross)
        icon_painter.end()
        self.map_icon_cache[cache_key] = combined
        return combined

    @staticmethod
    def point_display_name(point: dict, selected_id: int, details: list[dict]) -> str:
        name = next((item["name"] for item in point.get("types", [])
                     if item["id"] == selected_id), f"地标 {selected_id}")
        tower = next((
            detail for detail in details
            if detail.get("category") == "mageTower" and detail.get("pointKey") == point.get("key")
        ), None)
        if tower and selected_id:
            name = f"魔法师塔：{tower['name']}"
        if point.get("category") == "forestBlessing" and selected_id:
            return "腐败森林增益"
        sewer = next((
            detail for detail in details
            if detail.get("category") == "citySewer" and int(detail.get("cityKind", 0)) == selected_id
        ), None)
        if sewer:
            name = f"{name}\n{sewer['name']}"
            if selected_id in {53580, 53590}:
                west_red = next((
                    detail for detail in details
                    if detail.get("pointKey") == "fieldBoss:1103"
                ), None)
                if west_red:
                    name += f"\n红名：{west_red['name']}"
        return name

    @staticmethod
    def _label_below(painter: QPainter, anchor: QPointF, text: str, bounds: QRectF,
                     occupied: list[QRectF], accent: QColor, icon_radius: float = 16,
                     text_color: str | QColor | None = None) -> None:
        font = painter.font(); font.setPointSize(8); font.setBold(True); painter.setFont(font)
        lines = str(text).splitlines() or [""]
        metrics = painter.fontMetrics()
        width = min(180, max(42, max(metrics.horizontalAdvance(line) for line in lines) + 12))
        height = len(lines) * 16 + 6
        label = QRectF(anchor.x() - width / 2, anchor.y() + icon_radius + 2, width, height)
        label.moveLeft(min(max(label.left(), bounds.left() + 2), bounds.right() - label.width() - 2))
        label.moveTop(min(label.top(), bounds.bottom() - label.height() - 2))
        occupied.append(label)
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 150), 1))
        painter.setBrush(QColor(2, 4, 8, 158))
        painter.drawRoundedRect(label, 4, 4)
        painter.setPen(QColor(text_color) if text_color is not None else QColor("#ffffff"))
        painter.drawText(label.adjusted(5, 2, -5, -2), Qt.AlignmentFlag.AlignCenter, text)

    def point_widget_position(self, key: str) -> QPoint:
        point = next((item for item in self.points if item["key"] == key), None)
        if not point:
            return QPoint(self.width() // 2, self.height() // 2)
        center = self._map_point(float(point["x"]), float(point["y"]))
        return QPoint(round(center.x()), round(center.y()))

    def crystal_widget_position(self, point_id: int) -> QPoint:
        point = next((item for item in self._crystal_points() if item["id"] == point_id), None)
        if not point:
            return QPoint(self.width() // 2, self.height() // 2)
        center = self._map_point(float(point["x"]), float(point["y"]))
        return QPoint(round(center.x()), round(center.y()))

    @staticmethod
    def _callout(painter: QPainter, anchor: QPointF, text: str, bounds: QRectF,
                 occupied: list[QRectF], accent: QColor) -> None:
        font = painter.font(); font.setPointSize(7); font.setBold(True); painter.setFont(font)
        width = min(145, max(58, painter.fontMetrics().horizontalAdvance(text) + 14))
        height = 22
        candidates = [
            QRectF(anchor.x() + 13, anchor.y() - 11, width, height),
            QRectF(anchor.x() - width - 13, anchor.y() - 11, width, height),
            QRectF(anchor.x() - width / 2, anchor.y() - 35, width, height),
            QRectF(anchor.x() - width / 2, anchor.y() + 13, width, height),
        ]
        chosen = next((candidate for candidate in candidates
                       if bounds.contains(candidate) and not any(candidate.intersects(other) for other in occupied)), candidates[0])
        chosen.moveLeft(min(max(chosen.left(), bounds.left() + 2), bounds.right() - chosen.width() - 2))
        chosen.moveTop(min(max(chosen.top(), bounds.top() + 2), bounds.bottom() - chosen.height() - 2))
        occupied.append(chosen)
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 190), 1))
        painter.setBrush(QColor(12, 14, 22, 215))
        painter.drawRoundedRect(chosen, 5, 5)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(chosen.adjusted(7, 0, -7, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

    def _map_rect(self) -> QRectF:
        left, top, right, bottom = self.MAP_CROP
        aspect = (right - left) / (bottom - top)
        width, height = float(self.width()), float(self.height())
        if width / max(1.0, height) > aspect:
            width = height * aspect
        else:
            height = width / aspect
        return QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)

    def _map_point(self, x: float, y: float) -> QPointF:
        left, top, right, bottom = self.MAP_CROP
        rect = self._map_rect()
        return QPointF(
            rect.left() + (x - left) / (right - left) * rect.width(),
            rect.top() + (y - top) / (bottom - top) * rect.height(),
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self._map_rect()
        if not self.pixmap.isNull():
            left, top, right, bottom = self.MAP_CROP
            source = QRectF(
                self.pixmap.width() * left, self.pixmap.height() * top,
                self.pixmap.width() * (right - left), self.pixmap.height() * (bottom - top),
            )
            painter.drawPixmap(rect, self.pixmap, source)
            if self.map_layer == "lower" and not self.lower_pixmap.isNull():
                painter.fillRect(rect, QColor(0, 0, 0, 145))
                lower_source = QRectF(
                    self.lower_pixmap.width() * left, self.lower_pixmap.height() * top,
                    self.lower_pixmap.width() * (right - left), self.lower_pixmap.height() * (bottom - top),
                )
                painter.drawPixmap(rect, self.lower_pixmap, lower_source)
        else:
            painter.fillRect(rect, QColor(10, 12, 20, 180))
        if self.show_crystals:
            self._paint_crystals(painter)
        occupied: list[QRectF] = []
        if self.phase == "spawn":
            if self.map_layer != "surface":
                return
            for start in self.starts:
                center = self._map_point(float(start["x"]), float(start["y"]))
                active = self.hovered == f"start:{start['id']}"
                size = 46 if active else 40
                if not self.spawn_pixmap.isNull():
                    painter.drawPixmap(QRectF(center.x() - size / 2, center.y() - size / 2, size, size).toRect(), self.spawn_pixmap)
                else:
                    painter.setPen(QPen(QColor("#fff4c0"), 2.2)); painter.setBrush(QColor("#bf812d"))
                    painter.drawEllipse(center, size / 2, size / 2)
                self._label_below(painter, center, start["name"], rect, occupied, QColor("#e8ad58"), size / 2)
            return
        for index, point in enumerate(self.points, 1):
            if str(point.get("layer", "surface")) != self.map_layer:
                continue
            center = self._map_point(float(point["x"]), float(point["y"]))
            key = point["key"]
            if self.phase == "resolved" and key == "fieldBoss:1103":
                continue
            if self.phase == "resolved" and self.selected.get(key, 0) == 0:
                continue
            active = key in {self.focused, self.hovered}
            selected_id = int(self.selected.get(key, 0) or 0)
            selected_name = self.point_display_name(point, selected_id, self.resolved_details)
            category = str(point.get("category", ""))
            danger = category == "fieldBoss" and selected_id in RED_FIELD_BOSS_KINDS
            if key in self.selected and selected_id:
                icon = self.landmark_pixmap(selected_id, selected_name, category, danger)
            elif key in self.selected:
                icon = QPixmap()
            elif category == "fieldBoss":
                icon = QPixmap(str(self.map_icon_root / "MENU_MenuIcon_42034.png"))
            elif category == "evergaol":
                icon = QPixmap(str(self.map_icon_root / "MENU_MenuIcon_42004.png"))
            elif category == "forestBlessing":
                icon = QPixmap(str(self.map_icon_root / "MENU_MenuIcon_42200.png"))
            elif category == "hollowLargeMerchant":
                icon = QPixmap(str(self.map_icon_root / "MENU_MAP_21.png"))
            else:
                icon = QPixmap()
            if not icon.isNull():
                icon_size = (46 if active else 42) if self.terrain == 4 else (42 if active else 38)
                painter.drawPixmap(QRectF(center.x() - icon_size / 2, center.y() - icon_size / 2,
                                          icon_size, icon_size).toRect(), icon)
            else:
                painter.setPen(QPen(QColor("#ffffff"), 2.2 if active else 1.4))
                painter.setBrush(
                    QColor("#9acb72") if category == "forestBlessing" and selected_id
                    else QColor("#73b8ee") if key in self.inferred
                    else QColor("#83d2be") if key in self.selected
                    else QColor("#dc8e35")
                )
                radius = 11 if active else 9
                painter.drawEllipse(center, radius, radius)
                painter.setPen(QColor("#ffffff"))
                font = painter.font(); font.setBold(True); font.setPointSize(8 if index < 100 else 7); painter.setFont(font)
                painter.drawText(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
                                 Qt.AlignmentFlag.AlignCenter, "×" if key in self.selected and selected_id == 0 else str(index))
            if key in self.selected:
                self._label_below(
                    painter, center, selected_name,
                    rect, occupied, QColor("#73b8ee") if key in self.inferred else QColor("#83d2be"),
                    21 if not icon.isNull() else 11,
                )
        if self.phase == "resolved":
            for detail in self.resolved_details:
                if detail.get("category") == "citySewer":
                    continue
                if detail.get("pointKey") and detail["pointKey"] in self.selected:
                    continue
                if str(detail.get("layer", "surface")) != self.map_layer:
                    continue
                center = self._map_point(float(detail["x"]), float(detail["y"]))
                category = str(detail.get("category", ""))
                danger = bool(detail.get("danger"))
                icon = self.landmark_pixmap(int(detail["id"]), str(detail["name"]), category, danger)
                if not icon.isNull():
                    if self.terrain == 4:
                        icon_size = 56 if category == "nightCircle" else 44
                    else:
                        icon_size = 52 if category == "nightCircle" else 40
                    painter.drawPixmap(QRectF(center.x() - icon_size / 2, center.y() - icon_size / 2,
                                              icon_size, icon_size).toRect(), icon)
                    icon_radius = icon_size // 2
                else:
                    accent = QColor("#c7a8ff") if category == "nightCircle" else QColor("#d7ad67") if category == "merchant" else QColor("#e06d55") if danger else QColor("#d9c784") if category == "evergaol" else QColor("#84b7db")
                    painter.setPen(QPen(QColor("#ffffff"), 1.2)); painter.setBrush(accent)
                    radius = 9 if self.terrain == 4 else 8
                    painter.drawEllipse(center, radius, radius)
                    icon_radius = radius
                evergaol_color = {
                    "blue": QColor("#74baff"),
                    "purple": QColor("#c38cff"),
                    "gold": QColor("#e7c769"),
                }.get(str(detail.get("tier", "")), QColor("#d9c784"))
                accent = QColor("#c7a8ff") if category == "nightCircle" else QColor("#d7ad67") if category == "merchant" else QColor("#e06d55") if danger else evergaol_color if category == "evergaol" else QColor("#84b7db")
                if category == "evergaol":
                    # Tier coloring belongs to the name text, not the box border.
                    self._label_below(
                        painter, center, str(detail["name"]), rect, occupied,
                        QColor("#84b7db"), icon_radius, text_color=evergaol_color,
                    )
                else:
                    self._label_below(painter, center, str(detail["name"]), rect, occupied, accent, icon_radius)
        if self.selected_start is not None:
            if self.map_layer != "surface":
                return
            start = next((item for item in self.starts if item["id"] == self.selected_start), None)
            if start:
                center = self._map_point(float(start["x"]), float(start["y"]))
                if not self.spawn_pixmap.isNull():
                    painter.drawPixmap(QRectF(center.x() - 20, center.y() - 20, 40, 40).toRect(), self.spawn_pixmap)
                else:
                    painter.setPen(QPen(QColor("#fff4c0"), 2.2)); painter.setBrush(QColor("#bf812d"))
                    painter.drawEllipse(center, 12, 12)

    def _crystal_points(self) -> list[dict]:
        groups = [("underground_crystals", True)] if self.map_layer == "lower" else [
            ("crystals", False), ("underground_crystals", True),
        ]
        return [
            {"id": int(point_id), "x": float(pos[0]), "y": float(pos[1]), "lower": lower}
            for key, lower in groups
            for point_id, pos in (self.crystals.get(key) or {}).items()
        ]

    def _paint_crystals(self, painter: QPainter) -> None:
        observed = {int(value) for value in self.crystal_result.get("observed", [])}
        absent = {int(value) for value in self.crystal_result.get("absent", [])}
        active = {int(value) for value in self.crystal_result.get("active", [])}
        possible = {int(value) for value in self.crystal_result.get("possible", [])}
        guaranteed = {int(value) for value in self.crystal_result.get("guaranteed", [])}
        resolved = bool(self.crystal_result.get("resolved"))
        depth_icon_name = "MENU_MenuIcon_42622.png"
        if depth_icon_name not in self.map_icon_cache:
            self.map_icon_cache[depth_icon_name] = QPixmap(str(self.map_icon_root / depth_icon_name))
        depth_icon = self.map_icon_cache[depth_icon_name]
        for point in self._crystal_points():
            point_id = point["id"]
            if resolved and point_id not in active:
                continue
            if not resolved and possible and point_id not in possible and point_id not in observed | absent:
                continue
            center = self._map_point(point["x"], point["y"])
            selected = point_id in observed
            hovered = self.hovered == f"crystal:{point_id}"
            size = 52 if hovered else 46
            confirmed = selected or resolved or point_id in guaranteed
            state = "absent" if point_id in absent else "present" if confirmed else "pending"
            crystal_icon = self.crystal_pixmap(state)
            if not crystal_icon.isNull():
                painter.drawPixmap(QRectF(center.x() - size / 2, center.y() - size / 2, size, size).toRect(), crystal_icon)
            else:
                painter.setPen(QPen(Qt.GlobalColor.white, 1.5))
                painter.setBrush(QColor("#85d8f0"))
                painter.drawEllipse(center, size / 4, size / 4)
            if self.map_layer == "surface" and point["lower"] and not depth_icon.isNull():
                badge_size = 28
                painter.drawPixmap(
                    QRectF(center.x() - size / 2 - 4, center.y() - badge_size / 2,
                           badge_size, badge_size).toRect(),
                    depth_icon,
                )

    def _nearest(self, pos, limit: float = 18.0) -> tuple[dict | None, float]:
        rect = self._map_rect()
        nearest = None
        distance = limit
        for point in self.points:
            if str(point.get("layer", "surface")) != self.map_layer:
                continue
            center = self._map_point(float(point["x"]), float(point["y"]))
            px, py = center.x(), center.y()
            current = math.hypot(pos.x() - px, pos.y() - py)
            if current < distance:
                nearest, distance = point, current
        return nearest, distance

    def _nearest_crystal(self, pos, limit: float = 28.0) -> tuple[dict | None, float]:
        nearest = None
        distance = limit
        active = {int(value) for value in self.crystal_result.get("active", [])}
        possible = {int(value) for value in self.crystal_result.get("possible", [])}
        observed = {int(value) for value in self.crystal_result.get("observed", [])}
        absent = {int(value) for value in self.crystal_result.get("absent", [])}
        resolved = bool(self.crystal_result.get("resolved"))
        for point in self._crystal_points():
            if resolved and point["id"] not in active:
                continue
            if not resolved and possible and point["id"] not in possible and point["id"] not in observed | absent:
                continue
            center = self._map_point(point["x"], point["y"])
            current = math.hypot(pos.x() - center.x(), pos.y() - center.y())
            if current < distance:
                nearest, distance = point, current
        return nearest, distance

    def _nearest_start(self, pos, limit: float = 24.0) -> tuple[dict | None, float]:
        if self.map_layer != "surface":
            return None, limit
        nearest = None
        distance = limit
        for start in self.starts:
            center = self._map_point(float(start["x"]), float(start["y"]))
            px, py = center.x(), center.y()
            current = math.hypot(pos.x() - px, pos.y() - py)
            if current < distance:
                nearest, distance = start, current
        return nearest, distance

    def mousePressEvent(self, event) -> None:
        if self.show_crystals and event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            point, _distance = self._nearest_crystal(event.position())
            if point:
                point_id = int(point["id"])
                filled = point_id in self.crystal_result.get("observed", []) or point_id in self.crystal_result.get("absent", [])
                if event.button() == Qt.MouseButton.RightButton and filled and not self.crystal_result.get("resolved"):
                    self.crystalCleared.emit(point_id)
                elif event.button() == Qt.MouseButton.LeftButton:
                    self.crystalSelected.emit(point_id)
                return
        if self.phase == "spawn":
            start, _distance = self._nearest_start(event.position())
            if start and event.button() == Qt.MouseButton.LeftButton:
                self.startSelected.emit(int(start["id"]))
            return
        if event.button() == Qt.MouseButton.LeftButton and self.selected_start is not None:
            start, _distance = self._nearest_start(event.position(), 20.0)
            if start and int(start["id"]) == self.selected_start:
                self.startSelected.emit(self.selected_start)
                return
        point, _distance = self._nearest(event.position())
        if point:
            if event.button() == Qt.MouseButton.RightButton and point["key"] in self.selected:
                self.pointCleared.emit(point["key"])
            elif event.button() == Qt.MouseButton.LeftButton:
                self.pointSelected.emit(point["key"])

    def mouseMoveEvent(self, event) -> None:
        start = None
        crystal = None
        if self.show_crystals:
            crystal, _distance = self._nearest_crystal(event.position())
        if crystal:
            point = None
            key = f"crystal:{crystal['id']}"
        elif self.phase == "spawn":
            start, _distance = self._nearest_start(event.position())
            point = None
            key = f"start:{start['id']}" if start else None
        else:
            point, _distance = self._nearest(event.position())
            start, _distance = self._nearest_start(event.position(), 20.0)
            if not start or int(start["id"]) != self.selected_start:
                start = None
            key = f"start:{start['id']}" if start else point["key"] if point else None
        if key != self.hovered:
            self.hovered = key
            self.update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if point or start or crystal else Qt.CursorShape.ArrowCursor)
        window = self.window()
        if crystal and hasattr(window, "show_tooltip"):
            point_id = int(crystal["id"])
            if self.crystal_result.get("resolved"):
                action = "水晶配置已确定，点击可重置"
            elif point_id in self.crystal_result.get("observed", []):
                action = "已填：有水晶；右键撤销"
            elif point_id in self.crystal_result.get("absent", []):
                action = "已填：无水晶；右键撤销"
            elif point_id in self.crystal_result.get("guaranteed", []):
                action = "剩余组合均有水晶"
            else:
                action = "左键填入观察结果"
            window.show_tooltip(self, f"水晶点位 {crystal['id']}\n{action}", event.globalPosition().toPoint())
        elif start and hasattr(window, "show_tooltip"):
            action = "再次点击可重置全部地图填写" if self.phase != "spawn" else "点击确认此出生点"
            window.show_tooltip(self, f"{start['name']}\n{action}", event.globalPosition().toPoint())
        elif point and hasattr(window, "show_tooltip"):
            index = self.points.index(point) + 1
            selected_id = self.selected.get(key)
            selected_name = next((item["name"] for item in point.get("types", [])
                                  if item["id"] == selected_id), "未设置")
            window.show_tooltip(self, f"点位 {index:02d}\n当前：{selected_name}\n左键设置；右键清除", event.globalPosition().toPoint())
        elif hasattr(window, "hide_tooltip"):
            window.hide_tooltip(self)

    def leaveEvent(self, event) -> None:
        self.hovered = None
        self.update()
        window = self.window()
        if hasattr(window, "hide_tooltip"):
            window.hide_tooltip(self)
        super().leaveEvent(event)

class MapPreviewDialog(QDialog):
    """In-app map window showing one fully resolved seed."""

    def __init__(self, window: "NativeWindow", analyzer, pattern_ids: list[int] | None = None,
                 index: int = 0):
        super().__init__(window)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("mapPreviewDialog")
        self.setWindowTitle("地图预览")
        self.window_ref = window
        self.analyzer = analyzer
        self.pattern_ids = [int(value) for value in (pattern_ids or [])]
        self.current_index = max(0, min(int(index), len(self.pattern_ids) - 1))
        self.map_layer = "surface"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(12, 8, 12, 6)
        self.title = QLabel()
        self.title.setObjectName("mapPreviewTitle")
        head.addWidget(self.title)
        head.addStretch(1)
        close = QPushButton("×")
        close.setObjectName("mapPopupClose")
        close.setFixedSize(32, 32)
        close.clicked.connect(self.accept)
        head.addWidget(close)
        layout.addLayout(head)

        body = QHBoxLayout()
        body.setContentsMargins(10, 0, 10, 10)
        body.setSpacing(10)
        self.prev_button = QPushButton("‹")
        self.prev_button.setObjectName("mapPreviewNav")
        self.next_button = QPushButton("›")
        self.next_button.setObjectName("mapPreviewNav")
        for button, delta in ((self.prev_button, -1), (self.next_button, 1)):
            button.setFixedSize(46, 46)
            button.clicked.connect(lambda _checked=False, step=delta: self._step(step))
        self.canvas = MapCanvas()
        body.addWidget(self.prev_button, 0, Qt.AlignmentFlag.AlignVCenter)
        body.addWidget(self.canvas, 1)
        body.addWidget(self.next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(body, 1)
        self.lord_avatar = QLabel(self.canvas)
        self.lord_avatar.setObjectName("mapLordAvatar")
        self.lord_avatar.setFixedSize(184, 184)
        self.lord_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.raid_pill = QLabel(self.canvas)
        self.raid_pill.setObjectName("mapRaidPill")
        self.raid_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.raid_pill.hide()
        self.surface_layer_button = QPushButton(self.canvas)
        self.lower_layer_button = QPushButton(self.canvas)
        for button, icon_id, layer_name, tip in (
            (self.surface_layer_button, 40754, "surface", "显示上层"),
            (self.lower_layer_button, 40755, "lower", "显示下层"),
        ):
            button.setObjectName("mapLayerIconButton")
            button.setFixedSize(58, 42)
            button.setIcon(QIcon(str(
                self.window_ref.root / "app" / "ui" / "assets" / "game" / "map" /
                f"MENU_MenuIcon_{icon_id}.png"
            )))
            button.setIconSize(QSize(46, 32))
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, value=layer_name: self.set_map_layer(value))
            button.hide()

        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        width = min(980, available.width() - 60) if available else 900
        height = min(940, available.height() - 60) if available else 900
        self.resize(max(760, width), max(720, height))
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)
        if self.pattern_ids:
            self._load(self.current_index)

    def show_patterns(self, pattern_ids: list[int], index: int = 0) -> None:
        """Replace the candidates and reuse the same non-modal preview window."""
        self.pattern_ids = [int(value) for value in pattern_ids]
        if not self.pattern_ids:
            self.hide()
            return
        self.map_layer = "surface"
        self._load(max(0, min(int(index), len(self.pattern_ids) - 1)))
        self.show()
        self.raise_()
        self.activateWindow()

    def _load(self, index: int) -> None:
        if not (0 <= index < len(self.pattern_ids)):
            return
        self.current_index = index
        payload = self.analyzer.pattern_payload(self.pattern_ids[index])
        if payload is None:
            return
        if int(payload["terrain"]) != 4:
            self.map_layer = "surface"
        map_root = self.window_ref.root / "app" / "ui" / "assets" / "maps"
        terrain_path = str(map_root / f"{payload['terrain']}.jpg")
        lower_path = str(map_root / "4_lower_overlay.png") if int(payload["terrain"]) == 4 else ""
        self.canvas.set_map(
            terrain_path,
            payload["setup"],
            payload["poi"],
            None,
            set(),
            payload["start"],
            "resolved",
            payload["details"],
            self.map_layer,
            lower_path,
        )
        hollow = int(payload["terrain"]) == 4
        self.surface_layer_button.setVisible(hollow)
        self.lower_layer_button.setVisible(hollow)
        self.surface_layer_button.setChecked(self.map_layer == "surface")
        self.lower_layer_button.setChecked(self.map_layer == "lower")
        lord = int(payload["nightLord"])
        if lord < 0:
            icon_id = 41808
        elif lord < 8:
            icon_id = 41800 + lord
        elif lord == 8:
            icon_id = 41810
        else:
            icon_id = 41811
        icon_path = str(self.window_ref.root / "app" / "ui" / "assets" / "game" / "map" /
                        f"MENU_MenuIcon_{icon_id}.png")
        pixmap = QPixmap(icon_path)
        if not pixmap.isNull():
            self.lord_avatar.setPixmap(pixmap.scaled(
                152, 152, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        raid = format_raid_label(payload["raid"])
        raid_target = str(payload.get("raidTarget") or "")
        if raid_target:
            raid = f"{raid} · {raid_target}"
        if raid:
            self.raid_pill.setText(raid)
            self.raid_pill.show()
        else:
            self.raid_pill.hide()
        self.title.setText(f"地图 #{self.pattern_ids[index]} · {index + 1}/{len(self.pattern_ids)}")
        self.prev_button.setEnabled(index > 0)
        self.next_button.setEnabled(index < len(self.pattern_ids) - 1)
        QTimer.singleShot(0, self._layout_preview_overlays)

    def _step(self, delta: int) -> None:
        self._load(self.current_index + delta)

    def set_map_layer(self, layer: str) -> None:
        if layer == self.map_layer:
            return
        self.map_layer = layer
        self._load(self.current_index)

    def _layout_preview_overlays(self) -> None:
        map_rect = self.canvas._map_rect()
        margin = 6
        top = round(map_rect.top()) + margin
        x = round(map_rect.left()) + margin
        self.lord_avatar.move(x, top)
        control_x = round(map_rect.right()) - self.surface_layer_button.width() - margin
        self.surface_layer_button.move(control_x, top + 6)
        self.lower_layer_button.move(control_x, top + 54)
        if self.raid_pill.isVisible():
            self.raid_pill.adjustSize()
            pill_height = 30
            self.raid_pill.resize(max(self.raid_pill.minimumWidth(), self.raid_pill.width()), pill_height)
            pill_x = self.lord_avatar.x() + self.lord_avatar.width() + 10
            pill_x = min(pill_x, round(map_rect.right()) - self.raid_pill.width() - margin)
            pill_y = top + round((self.lord_avatar.height() - pill_height) / 2)
            self.raid_pill.move(pill_x, pill_y)
            self.raid_pill.raise_()
        self.lord_avatar.raise_()
        self.surface_layer_button.raise_()
        self.lower_layer_button.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.canvas and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._layout_preview_overlays)
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.RightButton:
            self.accept()
            return True
        return super().eventFilter(watched, event)

def format_raid_label(label: str) -> str:
    """Move the DAY prefix of raid events to a Chinese day suffix.

    Keep parentheses ASCII for consistent formatting across map labels.
    Events that can only appear on the first day keep no day marker.
    """
    text = str(label or "").strip()
    if text.startswith("DAY 1 "):
        event = text[len("DAY 1 "):]
        return event if event == "安定者事件" else f"{event}(初始日)"
    if text.startswith("DAY 2 "):
        event = text[len("DAY 2 "):]
        return f"{event}(中间日)"
    return text

_RAID_EVENT_PINYIN_KEYS = {
    "安定者事件": "andingzheshijian",
    "冰龙": "binglong",
    "虫群大量出现": "chongqundaliangchuxian",
    "癫火现世": "dianhuoxianshi",
    "“恶兆妖鬼”入侵": "ezhaoyaoguiruqin",
    "古老魔法师塔": "gulaomofashita",
    "黑夜势力倾巢而出": "heiyeshiliqingchaoerchu",
    "巨大水泡现踪": "judashuipaoxianzong",
    "利普拉入侵": "lipularuqin",
    "狩猎火焰的野兽现身": "shouliehuoyandeyeshouxianshen",
    "新型黑夜威胁": "xinxingheiyeweixie",
    "移动灵庙": "yidonglingmiao",
    "陨石坠落": "yunshizhuiluo",
}

def raid_event_sort_key(label: str) -> tuple[str, int, str]:
    """Sort raid events by pinyin while keeping day variants adjacent."""
    text = str(label or "").strip()
    day = 0
    event = text
    if text.startswith("DAY 1 "):
        day = 1
        event = text[len("DAY 1 "):]
    elif text.startswith("DAY 2 "):
        day = 2
        event = text[len("DAY 2 "):]
    return (_RAID_EVENT_PINYIN_KEYS.get(event, event.casefold()), day, text)

class MapPage(BasePage):
    TERRAIN = ["宁姆韦德", "山顶", "火山口", "腐败森林", "大空洞", "“隐城”诺克拉提欧"]
    LORDS = ["“黑夜野兽”格拉狄乌斯", "“黑夜之爵”艾德雷", "“黑夜之智”格诺斯塔",
             "“深海黑夜”玛利斯", "“黑夜之魔”利普拉", "“黑夜光骑士”弗格尔",
             "“黑夜雾霾”卡莉果", "“黑夜王”布德奇冥", "安定者们", "废弃物之王"]
    LORD_ICON_IDS = {-1: 41808, **{index: 41800 + index for index in range(8)}, 8: 41810, 9: 41811}
    EVERDARK_LORD_ICON_IDS = {**{index: 41830 + index for index in range(8)}, 8: 41838}

    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.canvas = MapCanvas()
        self.canvas.setMinimumSize(720, 720)
        self.canvas.startSelected.connect(self.select_start)
        self.canvas.pointSelected.connect(self.focus_poi)
        self.canvas.pointCleared.connect(self.clear_point)
        self.canvas.crystalSelected.connect(self.focus_crystal)
        self.canvas.crystalCleared.connect(self.clear_crystal)
        self.canvas.installEventFilter(self)
        layout.addWidget(self.canvas, 1)

        self.lord = StableComboBox(self.canvas)
        self.lord.addItem("未知夜王", -1)
        for index, name in enumerate(self.LORDS):
            self.lord.addItem(name, index)
        self.lord.currentIndexChanged.connect(lambda _index: self.load_setup(False))
        self.lord.hide()
        self.lord_was_inferred = False

        self.lord_button = QPushButton(self.canvas)
        self.lord_button.setObjectName("mapLordAvatar")
        self.lord_button.setFixedSize(145, 145)
        self.lord_button.setIconSize(QSize(125, 125))
        self.lord_button.clicked.connect(self.toggle_lord_popup)
        self.lord_button.installEventFilter(self)

        self.lord_popup = QFrame(self.canvas)
        self.lord_popup.setObjectName("mapLordPopup")
        lord_layout = QVBoxLayout(self.lord_popup)
        lord_layout.setContentsMargins(6, 6, 6, 6)
        lord_layout.setSpacing(0)
        self.lord_choices = QListWidget()
        self.lord_choices.setObjectName("mapLordChoices")
        self.lord_choices.setIconSize(QSize(38, 38))
        self.lord_choices.setFixedSize(290, 430)
        self.lord_choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for name, value in [("未知夜王", -1), *list(enumerate(self.LORDS))]:
            if isinstance(name, int):
                name, value = value, name
            item = QListWidgetItem(str(name))
            item.setData(Qt.ItemDataRole.UserRole, int(value))
            item.setIcon(QIcon(self._lord_icon_path(int(value))))
            item.setSizeHint(QSize(0, 38))
            self.lord_choices.addItem(item)
        self.lord_choices.itemClicked.connect(self.choose_lord)
        lord_layout.addWidget(self.lord_choices)
        self.lord_popup.adjustSize()
        self.lord_popup.hide()
        self._sync_lord_button()

        self.terrain = StableComboBox(self.canvas)
        self.terrain.setObjectName("mapOverlayCombo")
        for index, name in enumerate(self.TERRAIN):
            self.terrain.addItem(name, index)
        overlay_width = 186
        self.terrain.setFixedSize(overlay_width, 38)
        self.terrain.currentIndexChanged.connect(lambda _index: self.load_setup(False))

        self.raid = StableComboBox(self.canvas)
        self.raid.setObjectName("mapOverlayCombo")
        self.raid.addItem("无指定突袭事件", "")
        self.raid.setFixedSize(overlay_width, 38)
        self.raid.setToolTip("按突袭事件筛选地图种子")
        self.raid.currentIndexChanged.connect(lambda _index: self.load_setup(False))

        self.surface_layer_button = QPushButton(self.canvas)
        self.lower_layer_button = QPushButton(self.canvas)
        for button, icon_id, layer_name, tip in (
            (self.surface_layer_button, 40754, "surface", "显示上层"),
            (self.lower_layer_button, 40755, "lower", "显示下层"),
        ):
            button.setObjectName("mapLayerIconButton")
            button.setFixedSize(self.terrain.width() // 3, 42)
            button.setIcon(QIcon(str(
                self.window_ref.root / "app" / "ui" / "assets" / "game" / "map" /
                f"MENU_MenuIcon_{icon_id}.png"
            )))
            button.setIconSize(QSize(46, 32))
            button.setCheckable(True)
            button.setToolTip(tip)
            button.clicked.connect(lambda _checked=False, value=layer_name: self.set_map_layer(value))
            button.hide()
        self.crystal_reset_button = QPushButton(self.canvas)
        self.crystal_reset_button.setObjectName("mapLayerIconButton")
        self.crystal_reset_button.setFixedSize(self.terrain.width() // 3, 42)
        self.crystal_reset_button.setIcon(QIcon(str(
            self.window_ref.root / "app" / "ui" / "assets" / "game" / "map" /
            "MENU_MAP_42042_072.png"
        )))
        self.crystal_reset_button.setIconSize(QSize(36, 36))
        self.crystal_reset_button.setToolTip("重置所有水晶点位")
        self.crystal_reset_button.clicked.connect(self.reset_crystals)
        self.crystal_reset_button.hide()

        self.map_status = QLabel("选择夜王/地形/出生点", self.canvas)
        self.map_status.setObjectName("mapOverlayStatus")
        self.map_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.map_status.setMinimumWidth(170)
        self.map_status.setFixedHeight(32)
        self.map_help = help_button(
            "本功能可以辅助筛选出局内地图的实际种子。\n"
            "选定本局夜王、地形，选定你们的出生点，然后把周围观测到的建筑地标填入预设位置，"
            "将会自动缩小定位、并确认、补全实际的地图信息。如果本局为未知夜王，"
            "本功能同样可以帮助确认具体的夜王身份。\n"
            "如有必要，一些直观的突袭事件(灵庙、魔法师塔)也会缩小定位的范围，"
            "但是一般情况下，它不是必须的。"
        )
        self.map_help.setParent(self.canvas)
        self.map_help.show()
        self.raid_label = QLabel(self.canvas)
        self.raid_label.setObjectName("mapRaidPill")
        self.raid_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.raid_label.hide()
        self.choice_popup = QFrame(self.canvas)
        self.choice_popup.setObjectName("mapChoicePopup")
        popup_layout = QVBoxLayout(self.choice_popup)
        popup_layout.setContentsMargins(8, 8, 8, 8)
        popup_layout.setSpacing(5)
        popup_head = QHBoxLayout()
        self.choice_title = QLabel("选择地标")
        self.choice_title.setObjectName("mapChoiceTitle")
        popup_head.addWidget(self.choice_title, 1)
        close_popup = QPushButton("×")
        close_popup.setObjectName("mapPopupClose")
        close_popup.setFixedSize(26, 26)
        close_popup.clicked.connect(self.choice_popup.hide)
        popup_head.addWidget(close_popup)
        popup_layout.addLayout(popup_head)
        self.poi_choices = QListWidget()
        self.poi_choices.setObjectName("mapPopupChoices")
        self.poi_choices.setIconSize(QSize(38, 38))
        self.poi_choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.poi_choices.itemClicked.connect(self.choose_poi)
        popup_layout.addWidget(self.poi_choices)
        self.choice_popup.hide()

        self.crystal_popup = QFrame(self.canvas)
        self.crystal_popup.setObjectName("mapChoicePopup")
        crystal_layout = QVBoxLayout(self.crystal_popup)
        crystal_layout.setContentsMargins(8, 8, 8, 8)
        crystal_layout.setSpacing(5)
        crystal_head = QHBoxLayout()
        self.crystal_title = QLabel("水晶点位")
        self.crystal_title.setObjectName("mapChoiceTitle")
        crystal_head.addWidget(self.crystal_title, 1)
        close_crystal = QPushButton("×")
        close_crystal.setObjectName("mapPopupClose")
        close_crystal.setFixedSize(26, 26)
        close_crystal.clicked.connect(self.crystal_popup.hide)
        crystal_head.addWidget(close_crystal)
        crystal_layout.addLayout(crystal_head)
        self.crystal_choices = QListWidget()
        self.crystal_choices.setObjectName("mapPopupChoices")
        self.crystal_choices.setIconSize(QSize(38, 38))
        self.crystal_choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.crystal_choices.itemClicked.connect(self.choose_crystal_action)
        crystal_layout.addWidget(self.crystal_choices)
        self.crystal_popup.setFixedWidth(230)
        self.crystal_popup.hide()

        self.setup: dict | None = None
        self.selected_start: int | None = None
        self.poi: dict[str, int] = {}
        self.inferred_poi: dict[str, int] = {}
        self.point_options: dict[str, list[dict]] = {}
        self.resolved_poi: dict[str, int] = {}
        self.resolved_details: list[dict] = []
        self.focused: str | None = None
        self.result_total = 0
        self.map_layer = "surface"
        self.observed_crystals: set[int] = set()
        self.absent_crystals: set[int] = set()
        self.crystal_result: dict = {}
        self.focused_crystal: int | None = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        lord_button = getattr(self, "lord_button", None)
        if lord_button is not None and watched is lord_button:
            if event.type() == QEvent.Type.Enter:
                self._show_lord_tip()
            elif event.type() == QEvent.Type.MouseMove:
                self._show_lord_tip(event.globalPosition().toPoint())
            elif event.type() == QEvent.Type.Leave:
                self.window_ref.hide_tooltip(lord_button)
        elif watched is self.canvas and event.type() == QEvent.Type.Resize:
            QTimer.singleShot(0, self._reposition_overlays)
        return super().eventFilter(watched, event)

    def _show_lord_tip(self, global_pos=None) -> None:
        if not self.window_ref:
            return
        value = int(self.lord.currentData())
        name = "未知夜王" if value < 0 else self.LORDS[value]
        self.window_ref.show_tooltip(
            self.lord_button,
            f"{name}\n点击切换夜王",
            global_pos or QCursor.pos(),
        )

    def _reposition_overlays(self) -> None:
        map_rect = self.canvas._map_rect()
        margin = 14
        top = round(map_rect.top()) + margin
        self.lord_button.move(round(map_rect.left()) + margin, top)
        self.terrain.move(round(map_rect.right()) - self.terrain.width() - margin, top)
        self.raid.move(round(map_rect.right()) - self.raid.width() - margin,
                       top + self.terrain.height() + 8)
        control_x = round(map_rect.right()) - self.terrain.width() - margin
        control_top = self.raid.y() + self.raid.height() + 8
        self.surface_layer_button.move(control_x, control_top)
        self.lower_layer_button.move(control_x + self.surface_layer_button.width(), control_top)
        self.crystal_reset_button.move(control_x + self.surface_layer_button.width() * 2, control_top)
        self.map_status.adjustSize()
        self.map_status.resize(max(170, self.map_status.width()), 32)
        self.map_status.move(round(map_rect.center().x() - self.map_status.width() / 2), top + 7)
        self.map_help.move(self.map_status.x() - self.map_help.width() - 8, self.map_status.y() + 6)
        self.map_help.raise_()
        self.raid.raise_()
        if self.raid_label.isVisible():
            self.raid_label.adjustSize()
            label_x = self.lord_button.x() + self.lord_button.width() + 12
            available = max(80, self.raid.x() - label_x - 8)
            label_width = min(
                max(self.raid_label.minimumWidth(), self.raid_label.width()), available
            )
            self.raid_label.resize(label_width, 32)
            self.raid_label.move(label_x, top + 1)
            self.raid_label.raise_()
        self.lord_popup.move(self.lord_button.x() + self.lord_button.width() + 8, top)
        self.lord_popup.raise_()
        if self.choice_popup.isVisible() and self.focused:
            self._position_choice_popup(self.focused)
        if self.crystal_popup.isVisible() and self.focused_crystal is not None:
            self._position_crystal_popup(self.focused_crystal)

    def _terrain_id(self) -> int:
        terrain = int(self.terrain.currentData() or 0)
        return terrain if terrain >= 0 else 0

    def _sync_hollow_controls(self) -> None:
        visible = self._terrain_id() == 4
        self.surface_layer_button.setVisible(visible)
        self.lower_layer_button.setVisible(visible)
        self.crystal_reset_button.setVisible(visible)
        self.surface_layer_button.setChecked(self.map_layer == "surface")
        self.lower_layer_button.setChecked(self.map_layer == "lower")
        if visible:
            self.surface_layer_button.raise_()
            self.lower_layer_button.raise_()
            self.crystal_reset_button.raise_()

    def set_map_layer(self, layer: str) -> None:
        if self._terrain_id() != 4:
            return
        if layer == self.map_layer:
            return
        self.map_layer = layer
        self.choice_popup.hide()
        self.crystal_popup.hide()
        self.focused_crystal = None
        self._sync_hollow_controls()
        self._update_canvas()

    def reset_crystals(self) -> None:
        self.observed_crystals.clear()
        self.absent_crystals.clear()
        self.focused_crystal = None
        self.crystal_popup.hide()
        self.refresh_crystals()

    def refresh_crystals(self) -> None:
        if not self.services:
            return
        self.crystal_result = self.services.map_analyzer.filter_crystals(
            self.observed_crystals, self.absent_crystals
        )
        self._update_canvas()

    def _lord_icon_path(self, value: int) -> str:
        icon_id = self.LORD_ICON_IDS.get(value, 41808)
        return str(self.window_ref.root / "app" / "ui" / "assets" / "game" / "map" / f"MENU_MenuIcon_{icon_id}.png")

    def _sync_lord_button(self) -> None:
        value = int(self.lord.currentData())
        name = "未知夜王" if value < 0 else self.LORDS[value]
        self.lord_button.setIcon(QIcon(self._lord_icon_path(value)))
        index = next((row for row in range(self.lord_choices.count())
                      if int(self.lord_choices.item(row).data(Qt.ItemDataRole.UserRole)) == value), 0)
        self.lord_choices.setCurrentRow(index)

    def toggle_lord_popup(self) -> None:
        self.choice_popup.hide()
        self.lord_popup.setVisible(not self.lord_popup.isVisible())
        if self.lord_popup.isVisible():
            self._reposition_overlays()

    def choose_lord(self, item: QListWidgetItem) -> None:
        value = int(item.data(Qt.ItemDataRole.UserRole))
        index = self.lord.findData(value)
        self.lord_popup.hide()
        self.lord_was_inferred = False
        if index == self.lord.currentIndex():
            self._sync_lord_button()
            return
        self.lord.setCurrentIndex(index)
        self._sync_lord_button()

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        self.load_setup()

    def _refresh_raid_options(self) -> None:
        if not self.services:
            return
        selected = str(self.raid.currentData() or "")
        nightlord = None if int(self.lord.currentData()) < 0 else int(self.lord.currentData())
        options = self.services.map_analyzer.raid_event_options(self._terrain_id(), nightlord)
        self.raid.blockSignals(True)
        self.raid.clear()
        self.raid.addItem("无指定突袭事件", "")
        warning_path = self.window_ref.root / "app" / "ui" / "assets" / "warning.png"
        conflict_icon = warning_icon(str(warning_path), 18)
        selected_index = 0
        for option in sorted(options, key=lambda item: raid_event_sort_key(str(item["name"]))):
            event = str(option["name"])
            self.raid.addItem(format_raid_label(event), event)
            index = self.raid.count() - 1
            item = self.raid.model().item(index)
            if not bool(option["compatible"]):
                # Keep ItemIsEnabled so Qt does not gray out the original red
                # warning asset; removing selection still prevents choosing it.
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setForeground(QColor("#ff8292"))
                item.setToolTip("与当前地形或夜王完全无交集")
                item.setIcon(conflict_icon)
            elif event == selected:
                selected_index = index
        self.raid.setCurrentIndex(selected_index)
        self.raid.blockSignals(False)
        self._reposition_overlays()

    def load_setup(self, preserve: bool = False) -> None:
        if not self.services:
            return
        self.selected_start = None
        self.poi.clear(); self.inferred_poi.clear(); self.point_options.clear()
        self.resolved_poi.clear(); self.resolved_details.clear(); self.focused = None
        self.result_total = 0
        if self._terrain_id() != 4:
            self.map_layer = "surface"
            self.observed_crystals.clear()
            self.absent_crystals.clear()
            self.crystal_result.clear()
            self.focused_crystal = None
        self.choice_popup.hide(); self.crystal_popup.hide(); self.lord_popup.hide(); self._sync_lord_button()
        self.raid_label.hide()
        self._refresh_raid_options()
        nightlord = None if int(self.lord.currentData()) < 0 else int(self.lord.currentData())
        raid_event = str(self.raid.currentData() or "")
        self.setup = self.services.map_analyzer.setup(self._terrain_id(), nightlord, raid_event or None)
        if self._terrain_id() == 4:
            self.crystal_result = self.services.map_analyzer.filter_crystals(
                self.observed_crystals, self.absent_crystals
            )
        self.map_status.setText("选择夜王/地形/出生点")
        self._sync_hollow_controls()
        self._reposition_overlays()
        self._update_canvas()

    def _set_raid_event(self, text: str) -> None:
        text = str(text or "").strip()
        if text:
            self.raid_label.setText(text)
            self.raid_label.setToolTip(text)
            self.raid_label.show()
        else:
            self.raid_label.hide()
        self._reposition_overlays()

    def select_start(self, start_id: int) -> None:
        if not self.setup or not any(item["id"] == start_id for item in self.setup["starts"]):
            return
        if self.selected_start == start_id:
            self.poi.clear(); self.inferred_poi.clear(); self.point_options.clear()
            self.resolved_poi.clear(); self.resolved_details.clear(); self.focused = None
            self.choice_popup.hide(); self.crystal_popup.hide(); self.selected_start = None; self.result_total = 0
            if self.lord_was_inferred:
                self.lord.blockSignals(True)
                self.lord.setCurrentIndex(self.lord.findData(-1))
                self.lord.blockSignals(False)
                self.lord_was_inferred = False
                self._sync_lord_button()
            self.map_status.setText("选择夜王/地形/出生点")
            self.raid_label.hide()
            self._update_canvas()
            return
        self.selected_start = start_id
        self.poi.clear(); self.inferred_poi.clear(); self.point_options.clear()
        self.resolved_poi.clear(); self.resolved_details.clear(); self.focused = None
        self.choice_popup.hide(); self.crystal_popup.hide()
        self.refresh_results()

    def _update_canvas(self) -> None:
        if not self.setup:
            return
        displayed = dict(self.inferred_poi)
        displayed.update(self.resolved_poi)
        displayed.update(self.poi)
        inferred = (set(self.inferred_poi) | set(self.resolved_poi)) - set(self.poi)
        phase = "resolved" if self.result_total == 1 else "poi" if self.selected_start is not None else "spawn"
        map_root = self.window_ref.root / "app" / "ui" / "assets" / "maps"
        map_path = map_root / f"{self._terrain_id()}.jpg"
        lower_path = map_root / "4_lower_overlay.png" if self._terrain_id() == 4 else ""
        self.canvas.set_map(
            str(map_path),
            self.setup, displayed, self.focused, inferred, self.selected_start, phase,
            self.resolved_details, self.map_layer, str(lower_path), self._terrain_id() == 4,
            self.crystal_result,
        )
        self._reposition_overlays()

    def _position_choice_popup(self, key: str) -> None:
        anchor = self.canvas.point_widget_position(key)
        width, height = self.choice_popup.width(), self.choice_popup.height()
        x = anchor.x() + 24
        if x + width > self.canvas.width() - 10:
            x = anchor.x() - width - 24
        y = anchor.y() - height // 2
        x = max(10, min(x, self.canvas.width() - width - 10))
        y = max(64, min(y, self.canvas.height() - height - 10))
        self.choice_popup.move(x, y)
        self.choice_popup.raise_()

    def _position_crystal_popup(self, point_id: int) -> None:
        anchor = self.canvas.crystal_widget_position(point_id)
        width, height = self.crystal_popup.width(), self.crystal_popup.height()
        x = anchor.x() + 24
        if x + width > self.canvas.width() - 10:
            x = anchor.x() - width - 24
        y = anchor.y() - height // 2
        x = max(10, min(x, self.canvas.width() - width - 10))
        y = max(64, min(y, self.canvas.height() - height - 10))
        self.crystal_popup.move(x, y)
        self.crystal_popup.raise_()

    def focus_poi(self, key: str) -> None:
        if not self.setup or self.selected_start is None:
            return
        point = next((item for item in self.setup["points"] if item["key"] == key), None)
        if not point:
            return
        self.crystal_popup.hide()
        self.focused = key
        number = self.setup["points"].index(point) + 1
        options = list(self.point_options.get(key) or point["types"])
        selected_id = self.poi.get(key, self.inferred_poi.get(key))
        if selected_id is not None and not any(int(option["id"]) == selected_id for option in options):
            fallback = next((option for option in point["types"] if int(option["id"]) == selected_id), None)
            if fallback:
                options.insert(0, fallback)
        category_name = {
            "fieldBoss": "野外敌人", "evergaol": "封印监牢",
            "mageTower": "魔法师塔", "forestBlessing": "腐败森林增益",
            "hollowLargeMerchant": "大商人",
        }.get(str(point.get("category", "")), "地标")
        if key == "fieldBoss:1103":
            category_name = "西北城下水道红名"
        self.choice_title.setText(f"点位 {number:02d} · 选择{category_name}")
        self.poi_choices.clear()
        longest = self.choice_title.fontMetrics().horizontalAdvance(self.choice_title.text()) + 58
        for option in options:
            kind, name = int(option["id"]), str(option["name"])
            selected = selected_id == kind
            item = QListWidgetItem(("✓  " if selected else "    ") + name)
            item.setData(Qt.ItemDataRole.UserRole, kind)
            pixmap = self.canvas.landmark_pixmap(kind, name)
            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap))
            item.setSizeHint(QSize(0, 42))
            self.poi_choices.addItem(item)
            longest = max(longest, self.poi_choices.fontMetrics().horizontalAdvance(item.text()) + 68)
        visible_rows = max(1, min(7, len(options)))
        self.poi_choices.setFixedHeight(visible_rows * 42 + 4)
        self.choice_popup.setFixedWidth(min(360, max(205, longest + 16)))
        self.choice_popup.adjustSize()
        self.choice_popup.show()
        self._position_choice_popup(key)
        self._update_canvas()

    def choose_poi(self, item: QListWidgetItem) -> None:
        if not self.focused:
            return
        self.poi[self.focused] = int(item.data(Qt.ItemDataRole.UserRole))
        self.choice_popup.hide()
        self.refresh_results()

    def focus_crystal(self, point_id: int) -> None:
        if self._terrain_id() != 4:
            return
        self.choice_popup.hide(); self.lord_popup.hide()
        self.focused_crystal = int(point_id)
        resolved = self.crystal_result.get("resolved")
        remaining = len(self.crystal_result.get("remaining", []))
        self.crystal_choices.clear()
        if resolved:
            self.crystal_title.setText(f"水晶配置 {resolved} 已确定")
            actions = [("重置所有水晶预设", "reset", True)]
        else:
            self.crystal_title.setText(f"水晶点位 {point_id} · 剩余 {remaining} 种")
            state = "present" if point_id in self.observed_crystals else "absent" if point_id in self.absent_crystals else ""
            actions = [
                ("有水晶", "present", state != "present"),
                ("无水晶", "absent", state != "absent"),
            ]
        present_icon = QIcon(self.canvas.crystal_pixmap("present"))
        absent_icon = QIcon(self.canvas.crystal_pixmap("absent"))
        for text, action, enabled in actions:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, action)
            if action == "present":
                item.setIcon(present_icon)
            elif action == "absent":
                item.setIcon(absent_icon)
            if not enabled:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            item.setSizeHint(QSize(0, 42))
            self.crystal_choices.addItem(item)
        self.crystal_choices.setFixedHeight(len(actions) * 42 + 4)
        self.crystal_popup.adjustSize()
        self.crystal_popup.show()
        self._position_crystal_popup(point_id)

    def choose_crystal_action(self, item: QListWidgetItem) -> None:
        if self.focused_crystal is None:
            return
        action = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if action == "present":
            self.observed_crystals.add(self.focused_crystal)
            self.absent_crystals.discard(self.focused_crystal)
        elif action == "absent":
            self.absent_crystals.add(self.focused_crystal)
            self.observed_crystals.discard(self.focused_crystal)
        elif action == "reset":
            self.observed_crystals.clear()
            self.absent_crystals.clear()
        else:
            return
        self.focused_crystal = None
        self.crystal_popup.hide()
        self.refresh_crystals()

    def clear_crystal(self, point_id: int) -> None:
        if self.crystal_result.get("resolved"):
            return
        self.observed_crystals.discard(int(point_id))
        self.absent_crystals.discard(int(point_id))
        self.focused_crystal = None
        self.crystal_popup.hide()
        self.refresh_crystals()

    def clear_point(self, key: str) -> None:
        if key in self.poi:
            self.poi.pop(key)
        self.resolved_poi.clear(); self.resolved_details.clear()
        self.focused = None
        self.choice_popup.hide()
        self.refresh_results()

    def clear_focused(self) -> None:
        if self.focused:
            self.clear_point(self.focused)

    def reset_all(self) -> None:
        self.lord.blockSignals(True); self.terrain.blockSignals(True); self.raid.blockSignals(True)
        self.lord.setCurrentIndex(0); self.terrain.setCurrentIndex(0); self.raid.setCurrentIndex(0)
        self.lord.blockSignals(False); self.terrain.blockSignals(False); self.raid.blockSignals(False)
        self.map_layer = "surface"
        self.observed_crystals.clear(); self.absent_crystals.clear(); self.crystal_result.clear()
        self.load_setup(False)

    def refresh_results(self) -> None:
        if not self.services or not self.setup:
            return
        if self.selected_start is None:
            self.result_total = 0
            self.inferred_poi.clear(); self.resolved_poi.clear(); self.resolved_details.clear()
            self.raid_label.hide()
            self.map_status.setText("选择夜王/地形/出生点")
            self._update_canvas()
            return
        filters = {
            "Special": self._terrain_id(),
            "Start_190": self.selected_start,
            "poi": [{"key": key, "type": value} for key, value in self.poi.items()],
            "pointKeys": [point["key"] for point in self.setup["points"]],
        }
        if int(self.lord.currentData()) >= 0:
            filters["NightLord"] = int(self.lord.currentData())
        if self.raid.currentData():
            filters["raidEvent"] = str(self.raid.currentData())
        result = self.services.map_analyzer.filter_patterns(filters)
        self.result_total = int(result["total"])
        self.point_options = result.get("pointOptions", {})
        self.inferred_poi = result.get("inferredPoi", {})
        self.resolved_poi = result.get("resolvedPoi", {})
        self.resolved_details = result.get("resolvedDetails", [])
        raid_event = str(result.get("raidEvent") or "")
        extra_boss = str(result.get("raidTarget") or "")
        resolved_raid = f"{raid_event} · {extra_boss}" if extra_boss else raid_event
        self._set_raid_event(resolved_raid)
        self.raid.setToolTip(
            f"已确定：{resolved_raid}" if resolved_raid and not self.raid.currentData()
            else "按突袭事件筛选地图种子"
        )
        if self.result_total == 1:
            if int(self.lord.currentData()) < 0 and result.get("items"):
                resolved_lord = int(result["items"][0]["NightLord"])
                self.lord.blockSignals(True)
                self.lord.setCurrentIndex(self.lord.findData(resolved_lord))
                self.lord.blockSignals(False)
                self.lord_was_inferred = True
                self._sync_lord_button()
            self.map_status.setText("地图种子已确定")
        elif self.result_total == 0:
            self.raid_label.hide()
            self.map_status.setText("没有匹配，右键清除点位")
        else:
            inferred_count = len(set(self.inferred_poi) - set(self.poi))
            suffix = f" · 自动确定 {inferred_count}" if inferred_count else ""
            self.map_status.setText(f"已填 {len(self.poi)} · 候选 {self.result_total}{suffix}")
        self._update_canvas()


FORTRESS_KINDS = frozenset(range(30000, 30302))

RUIN_KINDS = frozenset((*range(34000, 34301), *range(52500, 52600)))

CHURCH_KINDS = frozenset((
    *range(38000, 38102), *range(52400, 52500),
    41300, 41301,
))

MARSH_KINDS = frozenset(range(50000, 50100))

FORGE_KINDS = frozenset(range(50100, 50200))

VILLAGE_KINDS = frozenset({37900})

MAGE_TOWER_KINDS = frozenset((*range(40000, 40010), *range(51100, 51110)))

HOLLOW_UPPER_CITY_KINDS = frozenset({53580, 53590})

HOLLOW_LOWER_CITY_KINDS = frozenset({53670, 53680})

HOLLOW_CITY_FILTER_NAMES = {
    53580: "火焰骑士", 53590: "神皮",
    53670: "尊腐", 53680: "角人",
}

MAP_CONFLICT_COLOR = "#ff5c73"
