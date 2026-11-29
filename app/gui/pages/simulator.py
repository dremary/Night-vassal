from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.gui.delegates import _SaveRelicFlowList, ActionDetailDelegate, FilterHeader, relic_views
from app.gui.widgets import (
    _ToolPopupGuard,
    AffixPicker,
    BasePage,
    card,
    CardShadow,
    filter_action,
    heading,
    help_button,
    IconTabs,
    SimulatorTooltips,
    SquareCheckBox,
    StableComboBox,
    title_with_icon,
    weapon_slot_pixmap,
)
from app.services import AppServices
from app.gui.pages.simulator_enemy import EnemyConfiguration

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class HeroPicker(QPushButton):
    heroChanged = Signal(int)

    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self.heroes: list[dict] = []
        self.current_hero_id = 1
        self.setObjectName("heroPicker")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(132, 132))
        self.setFixedSize(146, 146)
        self.clicked.connect(self._open_popup)

    def set_heroes(self, heroes: list[dict]) -> None:
        self.heroes = heroes
        if heroes:
            self.set_current(int(heroes[0]["heroId"]), emit=False)

    def set_current(self, hero_id: int, emit: bool = True) -> None:
        hero = next((item for item in self.heroes if int(item["heroId"]) == int(hero_id)), None)
        if hero is None:
            return
        self.current_hero_id = int(hero_id)
        portrait = self.root / "app" / "ui" / "assets" / "portraits" / f"hero-{hero_id}.png"
        self.setIcon(QIcon(str(portrait)))
        self.setText("")
        self.setToolTip(f"选择角色：{hero['name']}")
        if emit:
            self.heroChanged.emit(self.current_hero_id)

    def _open_popup(self) -> None:
        if not self.heroes:
            return
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup._dismiss_guard = _ToolPopupGuard(popup)
        grid = QGridLayout(popup)
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setSpacing(8)
        for index, hero in enumerate(self.heroes):
            hero_id = int(hero["heroId"])
            button = QPushButton(str(hero["name"]))
            button.setObjectName("heroPopupChoice")
            button.setIcon(QIcon(str(self.root / "app" / "ui" / "assets" / "portraits" / f"hero-{hero_id}.png")))
            button.setIconSize(QSize(58, 58))
            button.setFixedSize(116, 92)
            button.clicked.connect(lambda _, value=hero_id: (self.set_current(value), popup.close()))
            grid.addWidget(button, index // 5, index % 5)
        popup.adjustSize()
        point = self.mapToGlobal(QPoint(0, self.height()))
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        popup.show()
        popup.raise_()


class ResourceBar(QWidget):
    changed = Signal()

    def __init__(self, label: str, fill_path: Path, maximum: int):
        super().__init__()
        self.label = label
        self.value = 0
        self.rate = 1.0
        self.maximum = maximum
        self.fraction = 1.0
        self.adjustable = label == "血量"
        self.fill = QPixmap(str(fill_path))
        self.setFixedHeight(48)
        self.setMinimumWidth(150)
        self.setToolTip("显示由角色属性换算并叠加当前词条上限倍率后的实际面板值。")
        if self.adjustable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("拖动血条上的光标调整当前血量；血量条件词条会自动生效。")

    def set_value(self, value: int, rate: float) -> None:
        self.value = int(value)
        self.rate = float(rate)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        ratio = min(1.0, max(0.0, self.value / self.maximum))
        filled_width = int(round(max(0, self.width() - 2) * ratio))
        if ratio > 0 and not self.fill.isNull():
            filled_width = max(2, filled_width)
            destination = QRect(1, 2, filled_width, 20)
            # The atlas' first column is a bright clamp edge. Fractional scaling made it
            # alternate between one and two screen pixels; integer geometry plus a small
            # source inset keeps the left cap stable.
            source = QRect(2, 0, max(1, self.fill.width() - 4), self.fill.height())
            painter.drawPixmap(destination, self.fill, source)
        if self.adjustable:
            x = 1 + round(filled_width * self.fraction)
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawLine(x, 0, x, 23)
        suffix = "" if abs(self.rate - 1.0) < 1e-8 else f"  ·  上限 ×{self.rate:.3g}"
        text_rect = QRect(2, 24, max(0, self.width() - 4), 22)
        painter.setPen(QPen(QColor(0, 0, 0, 185), 3))
        value = f"{round(self.value * self.fraction)}/{self.value}" if self.adjustable else str(self.value)
        painter.drawText(text_rect.translated(0, 1), Qt.AlignmentFlag.AlignVCenter,
                         f"{self.label}  {value}{suffix}")
        painter.setPen(QColor("#ffffff"))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter,
                         f"{self.label}  {value}{suffix}")

    def _drag(self, event) -> None:
        width = max(1, round((self.width() - 2) * min(1.0, self.value / self.maximum)))
        fraction = min(1.0, max(0.0, (event.position().x() - 1) / width))
        if fraction != self.fraction:
            self.fraction = fraction
            self.update()
            self.changed.emit()

    def mousePressEvent(self, event) -> None:
        if self.adjustable and event.button() == Qt.MouseButton.LeftButton:
            self._drag(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.adjustable and event.buttons() & Qt.MouseButton.LeftButton:
            self._drag(event)
            event.accept()
        else:
            super().mouseMoveEvent(event)


class AffixStackIcon(QLabel):
    changed = Signal()
    LIMITS = {7060000: 7, 7060200: 4}

    def __init__(self):
        super().__init__()
        self.setObjectName("affixIconBox")
        self.setFixedSize(34, 34)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layers = 1
        self.limit = 1
        self.minimum = 1
        self.automatic = False
        self.base_stage = False
        self.combo_thresholds: list[int] = []
        self.triggers: list[int] = []

    def set_effect(self, effect_id: int, *, stackable: bool = False, control: dict | None = None) -> None:
        control = control or {}
        self.triggers = control.get("triggers", [])
        self.automatic = control.get("mode") == "hp"
        self.base_stage = bool(control.get("baseStage"))
        self.combo_thresholds = control.get("thresholds", [])
        self.limit = int(control.get("maximum", self.LIMITS.get(effect_id, 99 if stackable else 1)))
        self.minimum = 0 if effect_id in self.LIMITS or control else 1
        self.layers = self.minimum
        self.setToolTip("根据当前血量自动启用，不能手动调整" if self.automatic else (
                         "左键 +1 层，右键 -1 层；99 层为界面输入上限，并非游戏上限"
                         if stackable and effect_id not in self.LIMITS else
                         "左键 +1 层，右键 -1 层" if self.minimum == 0 or self.limit > 1 else ""))
        if control.get("description"):
            self.setToolTip(self.toolTip() + "\n" + control["description"])
        if self.combo_thresholds:
            self.setToolTip("随局内词条的连击值自动切换，不能手动调整。\n" + str(control.get("description") or ""))
        self.update()

    def mousePressEvent(self, event) -> None:
        if not self.isEnabled():
            return
        if not self.automatic and not self.combo_thresholds and (self.minimum == 0 or self.limit > 1):
            delta = 1 if event.button() == Qt.MouseButton.LeftButton else -1
            updated = max(self.minimum, min(self.limit, self.layers + delta))
            if updated != self.layers:
                self.layers = updated
                self.changed.emit()
                self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.minimum == 1 and self.limit <= 1:
            return
        painter = QPainter(self)
        font = painter.font()
        font.setBold(True)
        font.setPointSize(9)
        painter.setFont(font)
        rect = QRect(17, 18, 16, 15)
        painter.setPen(QColor(0, 0, 0, 220))
        painter.drawText(rect.translated(1, 1), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                         str(self.layers))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                         str(self.layers))


class RelicSlotEditor(QFrame):
    triggerChanged = Signal(object)
    changed = Signal()
    officialRequested = Signal()

    def __init__(self, title_text: str, family: str, *, compact: bool = False,
                 start_index: int = 0, icon_root: Path | None = None):
        super().__init__()
        self.setObjectName("simRelicSlot")
        self.setProperty("compact", compact)
        self.family = family
        self.catalog = None
        self.effect_controls: dict[str, dict] = {}
        self.official_relic_id: int | None = None
        self.family_options: dict[str, list[dict]] = {"normal": [], "deep": []}
        layout = QVBoxLayout(self)
        if compact:
            layout.setContentsMargins(0, 0, 0, 0)
        else:
            layout.setContentsMargins(10, 8, 10, 9)
        layout.setSpacing(2 if compact else 6)
        top = QHBoxLayout()
        title_label = QLabel(title_text)
        title_label.setObjectName("simRelicTitle")
        top.addWidget(title_label)
        top.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("simRelicStatus")
        top.addWidget(self.status)
        self.official_button = QPushButton("官方", self)
        self.official_button.setObjectName("simRelicImport")
        self.official_button.setFixedSize(44, 28)
        self.official_button.clicked.connect(lambda: self.officialRequested.emit())
        top.addWidget(self.official_button)
        self.official_button.setVisible(family == "normal")
        reset_button = QPushButton("重置")
        reset_button.setObjectName("simRelicImport")
        reset_button.setToolTip("重置此遗物")
        reset_button.setFixedSize(44, 28)
        reset_button.clicked.connect(self.reset)
        top.addWidget(reset_button)
        layout.addLayout(top)
        self.pickers: list[AffixPicker] = []
        self.icons: list[AffixStackIcon] = []
        self.negative_pickers: list[AffixPicker] = []
        self.negative_icons: list[QLabel] = []
        self.negative_rows: list[QWidget] = []
        for index in range(3):
            prefix = "普通" if family == "normal" else "深夜"
            positive_row = QHBoxLayout()
            positive_row.setSpacing(8)
            icon = AffixStackIcon()
            icon.changed.connect(lambda target=icon: self._stack_changed(target))
            picker = AffixPicker(
                f"{prefix}词条 {start_index + index + 1}" if compact else f"词条 {index + 1}",
                icon_root=icon_root,
            )
            picker.setObjectName("simAffixPicker")
            picker.setFixedHeight(36)
            picker.affixSelected.connect(
                lambda _value, owner=picker, target=icon: self._picker_changed(owner, target)
            )
            positive_row.addWidget(icon)
            positive_row.addWidget(picker, 1)
            layout.addLayout(positive_row)
            self.pickers.append(picker)
            self.icons.append(icon)
            negative_host = QWidget()
            negative_row = QHBoxLayout(negative_host)
            negative_row.setContentsMargins(0, 0, 0, 0)
            negative_row.setSpacing(8)
            negative_icon = QLabel()
            negative_icon.setObjectName("affixIconBox")
            negative_icon.setFixedSize(34, 34)
            negative_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            negative = AffixPicker(f"负面词条 {index + 1}", icon_root=icon_root)
            negative.setObjectName("simAffixPicker")
            negative.setFixedHeight(34)
            negative.affixSelected.connect(
                lambda _value, owner=negative, target=negative_icon: self._picker_changed(owner, target)
            )
            negative_row.addWidget(negative_icon)
            negative_row.addWidget(negative, 1)
            layout.addWidget(negative_host)
            negative_host.hide()
            self.negative_rows.append(negative_host)
            self.negative_pickers.append(negative)
            self.negative_icons.append(negative_icon)

    def set_catalog(self, catalog, normal_options: list[dict], deep_options: list[dict],
                    negative_options: list[dict]) -> None:
        self.catalog = catalog
        self.family_options = {"normal": normal_options, "deep": deep_options}
        self._set_positive_options()
        curse_options = [{"id": -1, "name": "清空", "category": "操作"}, *negative_options]
        for picker in self.negative_pickers:
            picker.set_options(curse_options)
            picker.disable_conflicts = True
            picker.tone_resolver = lambda candidate, owner=picker: self._negative_candidate_tone(owner, candidate)

    def _set_positive_options(self) -> None:
        picker_options = [{"id": -1, "name": "清空", "category": "操作"}, *self.family_options[self.family]]
        for index, picker in enumerate(self.pickers):
            picker.placeholder = f"{'普通' if self.family == 'normal' else '深夜'}词条 {index + 1}"
            picker.set_options(picker_options)
            picker.tone_resolver = lambda candidate, owner=picker: self._candidate_tone(owner, candidate)

    def reset(self) -> None:
        self.official_relic_id = None
        self.official_button.setEnabled(True)
        for picker in self.pickers:
            picker.setEnabled(True)
        self.set_effects([], [])

    def set_official(self, relic: dict) -> None:
        self.set_effects([int(value) for value in relic.get("displaySlots", relic.get("slots", []))], [])
        self.official_relic_id = int(relic["id"])
        self.official_button.setEnabled(False)
        for picker in self.pickers:
            picker.setEnabled(False)
        self._selection_changed()

    def effect_ids(self) -> list[int]:
        return [int(picker.currentData()) for picker, icon in zip(self.pickers, self.icons)
                if int(picker.currentData()) > 0 for _ in range(1 if icon.automatic else icon.layers)]

    def curse_ids(self) -> list[int]:
        return [int(picker.currentData()) for picker in self.negative_pickers if int(picker.currentData()) > 0]

    def selected_ids(self) -> list[int]:
        return [*self.effect_ids(), *self.curse_ids()]

    def _set_picker_value(self, picker: AffixPicker, effect_id: int) -> None:
        effect_id = int(effect_id)
        if effect_id > 0 and not any(int(item["id"]) == effect_id for item in picker.options):
            source = self.catalog.affix_by_id.get(effect_id, {}) if self.catalog is not None else {}
            picker.options.append({
                "id": effect_id,
                "name": str(source.get("name") or f"词条 {effect_id}"),
                "category": str(source.get("category") or "存档词条"),
                "explanation": str(source.get("explanation") or ""),
                "icon": str(source.get("icon") or ""),
                "control": self.effect_controls.get(str(effect_id), {}),
            })
        picker.set_current(effect_id, emit=False)

    def set_effects(self, effects: list[int], curses: list[int] | None = None) -> None:
        for picker, icon, effect_id in zip(self.pickers, self.icons, [*effects, -1, -1, -1]):
            effect_id = int(effect_id)
            self._set_picker_value(picker, effect_id)
            self._sync_picker_icon(picker, icon)
        for picker, icon, effect_id in zip(
            self.negative_pickers, self.negative_icons, [*(curses or []), -1, -1, -1],
        ):
            self._set_picker_value(picker, int(effect_id))
            self._sync_picker_icon(picker, icon)
        self._selection_changed()

    @staticmethod
    def _sync_picker_icon(picker: AffixPicker, icon: QLabel, *, stackable: bool = False) -> None:
        option = next((item for item in picker.options if int(item["id"]) == int(picker.currentData())), None)
        if isinstance(icon, AffixStackIcon):
            icon.set_effect(int(picker.currentData()), stackable=stackable,
                            control=(option or {}).get("control"))
        source = picker._option_icon(option)
        if source.isNull() or int(picker.currentData()) <= 0:
            icon.clear()
        else:
            icon.setPixmap(source.pixmap(30, 30))

    def _picker_changed(self, picker: AffixPicker, icon: QLabel) -> None:
        self._sync_picker_icon(picker, icon)
        self._selection_changed()

    def _stack_changed(self, icon: AffixStackIcon) -> None:
        if icon.triggers:
            self.triggerChanged.emit(icon)
        self._selection_changed()

    def _candidate_tone(self, owner: AffixPicker, candidate: int) -> tuple[QColor, str]:
        if candidate <= 0 or self.catalog is None:
            return QColor("#e8e8ed"), ""
        others = [int(picker.currentData()) for picker in self.pickers if picker is not owner]
        if self.catalog.cannot_coexist(candidate, others):
            return QColor("#ff8d9b"), "与当前遗物上的词条不能共存"
        return (QColor("#cdbbff"), "深夜遗物词条") if self.family == "deep" else (QColor("#e8e8ed"), "")

    def _negative_candidate_tone(self, owner: AffixPicker, candidate: int) -> tuple[QColor, str]:
        if candidate <= 0:
            return QColor("#e8e8ed"), ""
        others = [int(picker.currentData()) for picker in self.negative_pickers if picker is not owner]
        if candidate in others:
            return QColor("#ff8d9b"), "与当前遗物上的负面词条重复，不可选择"
        return QColor("#ffb1ba"), "深夜遗物负面词条"

    def _selection_changed(self) -> None:
        effects = [int(picker.currentData()) for picker in self.pickers
                   if int(picker.currentData()) > 0]
        required = []
        for index, picker in enumerate(self.pickers):
            positive_id = int(picker.currentData())
            positive = self.catalog.affix_by_id.get(positive_id, {}) if self.catalog is not None else {}
            required.append(self.family == "deep" and positive_id > 0
                            and (bool(positive.get("requiresCurse"))
                                 or int(self.negative_pickers[index].currentData()) > 0))
        for index, (picker, icon) in enumerate(zip(self.negative_pickers, self.negative_icons)):
            requires_curse = required[index]
            self.negative_rows[index].setVisible(requires_curse)
            picker.setEnabled(requires_curse)
            picker.setToolTip("选择与上方深夜词条配对的负面词条" if requires_curse
                              else "上方深夜词条不需要负面词条")
            if not requires_curse and int(picker.currentData()) > 0:
                picker.set_current(-1, emit=False)
                icon.clear()
        tone = "pending"
        text = f"{len(effects)}/3" if effects else ""
        self.status.setToolTip("")
        if self.official_relic_id is not None:
            tone, text = "legal", "官方固定"
        elif len(effects) == 3 and self.catalog is not None:
            result = self.catalog.check_affix_combo(effects)
            allowed_family = self.family in self.catalog.possible_families(effects)
            if result["status"] == "legal" and allowed_family:
                tone, text = "legal", "合法"
            elif result["status"] == "order" and allowed_family:
                tone, text = "order", "顺序需调整"
            else:
                tone, text = "invalid", "组合非法"
            self.status.setToolTip("\n".join([*result.get("reasons", []), *result.get("notes", [])]))
        if self.family == "deep" and any(not row.isHidden() and int(picker.currentData()) <= 0
                                          for row, picker in zip(self.negative_rows, self.negative_pickers)):
            tone, text = "invalid", "缺少负面词条"
        self.status.setProperty("tone", tone)
        self.status.setText(text)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.changed.emit()


class SimulatorPanel(QWidget):
    recalculated = Signal()
    STAT_NAMES = ("生命", "专注", "耐力", "力量", "灵巧", "智力", "信仰", "感应")

    def __init__(self, window: "NativeWindow"):
        super().__init__()
        self.window_ref = window
        self.services: AppServices | None = None
        self.overview: dict = {}
        self.ingame_rows: list[tuple[QWidget, AffixPicker, AffixStackIcon, QSpinBox]] = []
        self.legendary_effect_id: int | None = None
        self._last_recalculate_signature: tuple | None = None
        self._last_weapon_visual_signature: tuple | None = None
        self.prominence_id: str | None = None
        self.active_triggers: set[int] = set()
        self._instant_tooltips = SimulatorTooltips(self)
        self._spell_collection_cache: tuple[tuple, list[dict]] | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        columns = QHBoxLayout()
        columns.setSpacing(14)
        root.addLayout(columns)

        left = card()
        left.setObjectName("simColumn")
        left.setMinimumWidth(376)
        left.setMaximumWidth(400)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(16, 16, 16, 18)
        left_layout.setSpacing(10)
        left_layout.addWidget(heading("角色面板"))
        profile_row = QHBoxLayout()
        profile_row.setSpacing(14)
        self.hero_picker = HeroPicker(window.root)
        self.hero_picker.heroChanged.connect(self._hero_changed)
        profile_row.addWidget(self.hero_picker, 0, Qt.AlignmentFlag.AlignTop)
        gauge_column = QVBoxLayout()
        gauge_column.setContentsMargins(0, 4, 0, 0)
        gauge_column.setSpacing(4)
        gauge_root = window.root / "app" / "ui" / "assets" / "game" / "simulator"
        self.resource_bars = {
            "生命": ResourceBar("血量", gauge_root / "MENU_FE_Gauge_03.png", 1500),
            "专注": ResourceBar("专注", gauge_root / "MENU_FE_Gauge_01.png", 350),
            "耐力": ResourceBar("精力", gauge_root / "MENU_FE_Gauge_02.png", 200),
        }
        for bar in self.resource_bars.values():
            gauge_column.addWidget(bar)
        self.resource_bars["生命"].changed.connect(self.recalculate)
        gauge_column.addStretch(1)
        profile_row.addLayout(gauge_column, 1)
        left_layout.addLayout(profile_row)
        identity_row = QHBoxLayout()
        self.hero_identity = QLabel("—")
        self.hero_identity.setObjectName("simHeroIdentity")
        self.hero_identity.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        identity_row.addWidget(self.hero_identity)
        identity_row.addStretch(1)
        level_caption = QLabel("等级：")
        level_caption.setObjectName("muted")
        identity_row.addWidget(level_caption)
        self.level = StableComboBox()
        for level in range(1, 16):
            self.level.addItem(str(level), level)
        self.level.setCurrentIndex(14)
        self.level.currentIndexChanged.connect(self.recalculate)
        self.level.setFixedWidth(54)
        identity_row.addWidget(self.level)
        self.transition_button = QPushButton("山羊转职")
        self.transition_button.setObjectName("filterAction")
        self.transition_button.clicked.connect(self._show_transition_popup)
        identity_row.addWidget(self.transition_button)
        left_layout.addLayout(identity_row)
        stat_grid = QGridLayout()
        stat_grid.setHorizontalSpacing(12)
        stat_grid.setVerticalSpacing(5)
        self.stat_values: dict[str, QLabel] = {}
        for index, name in enumerate(self.STAT_NAMES):
            key = QLabel(name)
            key.setObjectName("muted")
            value = QLabel("—")
            value.setObjectName("simStatValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            stat_grid.addWidget(key, index // 2, (index % 2) * 2)
            stat_grid.addWidget(value, index // 2, (index % 2) * 2 + 1)
            self.stat_values[name] = value
        left_layout.addLayout(stat_grid)
        left_layout.addWidget(heading("护符"))
        self.talisman_slots: list[StableComboBox] = []
        self.talisman_icons: list[QLabel] = []
        slots_row = QHBoxLayout()
        slots_row.setSpacing(8)
        slots_row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        for index in range(2):
            slot_host = QWidget()
            slot_host.setFixedWidth(158)
            slot = QVBoxLayout(slot_host)
            slot.setContentsMargins(0, 0, 0, 0)
            slot.setSpacing(5)
            icon = QLabel()
            icon.setObjectName("simTalismanIcon")
            icon.setFixedSize(112, 112)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            slot.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
            picker = StableComboBox()
            picker.addItem("不装备", None)
            picker.currentIndexChanged.connect(lambda _, slot=index: self._talisman_changed(slot))
            picker.setToolTip(f"护符槽位 {index + 1}")
            slot.addWidget(picker)
            slots_row.addWidget(slot_host)
            self.talisman_slots.append(picker)
            self.talisman_icons.append(icon)
        left_layout.addLayout(slots_row)
        left_layout.addStretch(1)
        columns.addWidget(left, 3, Qt.AlignmentFlag.AlignTop)

        middle = card()
        middle.setObjectName("simColumn")
        middle.setMinimumWidth(410)
        middle_layout = QVBoxLayout(middle)
        middle_layout.setContentsMargins(16, 16, 16, 18)
        middle_layout.setSpacing(7)
        affix_heading = QHBoxLayout()
        affix_heading.addWidget(heading("词条信息"))
        affix_heading.addStretch(1)
        self.import_preset_button = QPushButton("遗物预设")
        self.import_preset_button.setObjectName("filterAction")
        self.import_preset_button.setToolTip("读取存档并导入其中一个遗物预设")
        self.import_preset_button.clicked.connect(self.import_save_preset)
        affix_heading.addWidget(self.import_preset_button)
        middle_layout.addLayout(affix_heading)
        self.affix_tabs = QTabBar()
        self.affix_tabs.setObjectName("simAffixTabs")
        self.affix_tabs.setExpanding(False)
        self.affix_tabs.addTab("普通遗物")
        self.affix_tabs.addTab("深夜遗物")
        self.affix_tabs.addTab("局内词条")
        self.affix_tabs.addTab("敌人配置")
        middle_layout.addWidget(self.affix_tabs)
        self.affix_stack = QStackedWidget()
        self.affix_tabs.currentChanged.connect(self.affix_stack.setCurrentIndex)
        self.affix_scroll = QScrollArea()
        self.affix_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.affix_scroll.setWidgetResizable(True)
        self.affix_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.affix_scroll.setWidget(self.affix_stack)
        middle_layout.addWidget(self.affix_scroll, 1)

        self.relic_editors: list[RelicSlotEditor] = []
        self.relic_editors_by_family: dict[str, list[RelicSlotEditor]] = {"normal": [], "deep": []}
        affix_icon_root = window.root / "app" / "ui"
        for family in ("normal", "deep"):
            relic_page = QWidget()
            relic_layout = QVBoxLayout(relic_page)
            relic_layout.setContentsMargins(0, 4, 0, 0)
            relic_layout.setSpacing(7)
            for index in range(3):
                editor = RelicSlotEditor(f"遗物 {index + 1}", family, compact=True,
                                         icon_root=affix_icon_root)
                editor.changed.connect(self.recalculate)
                editor.triggerChanged.connect(self._trigger_changed)
                if family == "normal":
                    editor.officialRequested.connect(lambda slot=index: self._show_official_relic_picker(slot))
                relic_layout.addWidget(editor)
                self.relic_editors.append(editor)
                self.relic_editors_by_family[family].append(editor)
            relic_layout.addStretch(1)
            self.affix_stack.addWidget(relic_page)

        ingame_page = QWidget()
        ingame_layout = QVBoxLayout(ingame_page)
        ingame_layout.setContentsMargins(0, 4, 0, 0)
        ingame_layout.setSpacing(7)
        ingame_head = QHBoxLayout()
        ingame_note = QLabel("添加局内可获得的普通或深夜词条；已解析的常驻参数会实时计入面板。")
        ingame_note.setObjectName("muted")
        ingame_note.setWordWrap(True)
        ingame_head.addWidget(ingame_note, 1)
        ingame_head.addStretch(1)
        ingame_head.addWidget(QLabel("连击值："))
        self.combo_value = QSpinBox()
        self.combo_value.setRange(0, 2_147_483_647)
        self.combo_value.setFixedWidth(96)
        self.combo_value.setToolTip("控制部分连续攻击效果")
        self.combo_value.valueChanged.connect(self.recalculate)
        ingame_head.addWidget(self.combo_value)
        add_button = QPushButton("＋ 添加一行")
        add_button.setObjectName("squareTool")
        add_button.clicked.connect(self.add_ingame_row)
        ingame_head.addWidget(add_button)
        ingame_layout.addLayout(ingame_head)
        self.legendary_effect_row = QWidget()
        legendary_layout = QHBoxLayout(self.legendary_effect_row)
        legendary_layout.setContentsMargins(0, 0, 0, 0)
        legendary_layout.setSpacing(8)
        self.legendary_effect_icon = QLabel()
        self.legendary_effect_icon.setObjectName("affixIconBox")
        self.legendary_effect_icon.setFixedSize(34, 34)
        self.legendary_effect_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        legendary_layout.addWidget(self.legendary_effect_icon)
        self.legendary_effect_label = QLabel()
        self.legendary_effect_label.setObjectName("simForcedEffectLabel")
        self.legendary_effect_label.setWordWrap(True)
        legendary_layout.addWidget(self.legendary_effect_label, 1)
        lock_label = QLabel("固定")
        lock_label.setObjectName("muted")
        legendary_layout.addWidget(lock_label)
        self.legendary_effect_row.hide()
        ingame_layout.addWidget(self.legendary_effect_row)
        self.talisman_effect_rows: list[QWidget] = []
        for slot_index in range(2):
            effect_row = QWidget()
            effect_layout = QHBoxLayout(effect_row)
            effect_layout.setContentsMargins(2, 0, 2, 0)
            icon = AffixStackIcon()
            icon.changed.connect(lambda target=icon: self._trigger_changed(target))
            effect_layout.addWidget(icon)
            text = QLabel()
            text.setObjectName("simWeaponStatus")
            effect_layout.addWidget(text, 1)
            effect_row.icon = icon
            effect_row.label = text
            effect_row.effect_id = None
            remove = QPushButton("×")
            remove.setObjectName("miniRemove")
            remove.setFixedSize(30, 30)
            remove.clicked.connect(lambda _, slot=slot_index: self.talisman_slots[slot].setCurrentIndex(0))
            effect_layout.addWidget(remove)
            effect_row.hide()
            ingame_layout.addWidget(effect_row)
            self.talisman_effect_rows.append(effect_row)
        self.ingame_host = QVBoxLayout()
        self.ingame_host.setSpacing(6)
        ingame_layout.addLayout(self.ingame_host)
        ingame_layout.addStretch(1)
        self.affix_stack.addWidget(ingame_page)
        self.enemy_configuration = EnemyConfiguration(affix_icon_root)
        self.enemy_configuration.changed.connect(self.recalculate)
        self.affix_stack.addWidget(self.enemy_configuration)
        columns.addWidget(middle, 5)

        right = card()
        right.setObjectName("simColumn")
        right.setMinimumWidth(340)
        right.setMaximumWidth(360)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(16, 16, 16, 18)
        right_layout.setSpacing(6)
        right_layout.addWidget(heading("武器面板"))
        self.weapon_group_tabs = IconTabs()
        self.weapon_group_tabs.setObjectName("simWeaponTabs")
        self.weapon_group_tabs.setExpanding(True)
        self.weapon_group_tabs.setIconSize(QSize(32, 32))
        for label, icon_id in (("主武器", 40220), ("弓弩", 40221), ("触媒", 40223), ("盾牌火把", 40222)):
            icon = window.root / "app/ui/assets/game/nav" / f"MENU_MenuIcon_{icon_id}.png"
            index = self.weapon_group_tabs.addTab(QIcon(str(icon)), "")
            self.weapon_group_tabs.setTabToolTip(index, label)
            self.weapon_group_tabs.setTabData(index, label)
        self.weapon_group_tabs.setAccessibleName("武器分类")
        self.weapon_group_tabs.currentChanged.connect(self._populate_weapon_categories)
        right_layout.addWidget(self.weapon_group_tabs)
        selection_row = QHBoxLayout()
        selection_row.setSpacing(6)
        self.weapon_category = StableComboBox()
        self.weapon_category.setObjectName("simWeaponCategory")
        self.weapon_category.setFixedWidth(96)
        self.weapon_category.currentIndexChanged.connect(self._category_changed)
        selection_row.addWidget(self.weapon_category)
        self.weapon = StableComboBox()
        self.weapon.setObjectName("simWeaponSelector")
        self.weapon.setMaxVisibleItems(18)
        self.weapon.currentIndexChanged.connect(self._weapon_changed)
        selection_row.addWidget(self.weapon, 1)
        right_layout.addLayout(selection_row)
        weapon_header = QHBoxLayout()
        weapon_header.setSpacing(6)
        self.weapon_icon = QLabel()
        self.weapon_icon.setObjectName("simWeaponIcon")
        self.weapon_icon.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.weapon_icon.setFixedSize(112, 112)
        weapon_header.addWidget(self.weapon_icon)
        weapon_controls = QVBoxLayout()
        weapon_controls.setSpacing(5)
        upgrade_row = QHBoxLayout()
        upgrade_row.setSpacing(5)
        self.upgrade_minus = QPushButton("-")
        self.upgrade_plus = QPushButton("+")
        for button in (self.upgrade_minus, self.upgrade_plus):
            button.setObjectName("simUpgradeButton")
            button.setFixedSize(30, 30)
        self.upgrade_minus.clicked.connect(lambda: self._change_upgrade(-1))
        self.upgrade_plus.clicked.connect(lambda: self._change_upgrade(1))
        self.upgrade_value = QLabel("普通(+0)")
        self.upgrade_value.setObjectName("simUpgradeValue")
        self.upgrade_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        upgrade_row.addWidget(self.upgrade_minus)
        upgrade_row.addWidget(self.upgrade_value, 1)
        upgrade_row.addWidget(self.upgrade_plus)
        weapon_controls.addLayout(upgrade_row)
        self.upgrade_level = 0
        self.max_upgrade = 0
        self.skill_choice = StableComboBox()
        self.skill_choice.setObjectName("simWeaponSelector")
        self.skill_choice.currentIndexChanged.connect(self._skill_changed)
        weapon_controls.addWidget(self.skill_choice)
        self.spell_detail = QPushButton("法术/祷告明细")
        self.spell_detail.setObjectName("simPanelButton")
        self.spell_detail.clicked.connect(lambda: self._show_damage_detail(is_collection=True))
        self.spell_detail.hide()
        weapon_controls.addWidget(self.spell_detail)
        action_controls = QHBoxLayout()
        self.two_handed = SquareCheckBox("双持")
        self.two_handed.setToolTip("双手共持当前武器；力量补正按有效力量计算")
        self.two_handed.toggled.connect(self.recalculate)
        action_controls.addWidget(self.two_handed)
        self.damage_detail = QPushButton("详细伤害明细")
        self.damage_detail.setObjectName("simPanelButton")
        self.damage_detail.clicked.connect(self._show_damage_detail)
        action_controls.addWidget(self.damage_detail)
        weapon_controls.addLayout(action_controls)
        weapon_header.addLayout(weapon_controls, 1)
        right_layout.addLayout(weapon_header)

        basic_title = QLabel("基本性能")
        basic_title.setObjectName("simWeaponSection")
        right_layout.addWidget(basic_title)
        basic_grid = QGridLayout()
        basic_grid.setHorizontalSpacing(10)
        basic_grid.setVerticalSpacing(3)
        self.weapon_basic_values: dict[str, QLabel] = {}
        for row, name in enumerate(("攻击属性",)):
            key = QLabel(name)
            key.setObjectName("muted")
            value = QLabel("—")
            value.setObjectName("simWeaponValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            basic_grid.addWidget(key, row, 0)
            basic_grid.addWidget(value, row, 1)
            self.weapon_basic_values[name] = value
        right_layout.addLayout(basic_grid)
        self.weapon_status_box = QWidget()
        self.weapon_status_layout = QVBoxLayout(self.weapon_status_box)
        self.weapon_status_layout.setContentsMargins(0, 0, 0, 0)
        self.weapon_status_layout.setSpacing(3)
        right_layout.addWidget(self.weapon_status_box)

        attack_heading = QHBoxLayout()
        attack_title = QLabel("武器攻击力")
        attack_title.setObjectName("simWeaponSection")
        attack_heading.addWidget(attack_title)
        attack_heading.addStretch(1)
        self.total_caption = QLabel("总面板")
        self.total_caption.setObjectName("muted")
        attack_heading.addWidget(self.total_caption)
        self.panel_total = QLabel("—")
        self.panel_total.setObjectName("simPanelTotal")
        attack_heading.addWidget(self.panel_total)
        right_layout.insertLayout(2, attack_heading)
        attack_grid = QGridLayout()
        attack_grid.setHorizontalSpacing(8)
        attack_grid.setVerticalSpacing(3)
        self.element_values: dict[str, QLabel] = {}
        for index, name in enumerate(("物理", "雷", "魔力", "圣", "火", "致命一击")):
            row, pair = divmod(index, 2)
            key = QLabel(name)
            key.setObjectName("muted")
            value = QLabel("0")
            value.setObjectName("simElementValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            attack_grid.addWidget(key, row, pair * 2)
            attack_grid.addWidget(value, row, pair * 2 + 1)
            self.element_values[name] = value
        attack_grid.setColumnStretch(1, 1)
        attack_grid.setColumnStretch(3, 1)
        right_layout.addLayout(attack_grid)

        scaling_title = QLabel("能力加成")
        scaling_title.setObjectName("simWeaponSection")
        right_layout.addWidget(scaling_title)
        scaling_grid = QGridLayout()
        scaling_grid.setHorizontalSpacing(8)
        scaling_grid.setVerticalSpacing(3)
        self.scaling_values: dict[str, QLabel] = {}
        for index, name in enumerate(("力量", "灵巧", "智力", "信仰", "感应")):
            row, pair = divmod(index, 2)
            key = QLabel(name)
            key.setObjectName("muted")
            value = QLabel("—")
            value.setObjectName("simScalingValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            scaling_grid.addWidget(key, row, pair * 2)
            scaling_grid.addWidget(value, row, pair * 2 + 1)
            self.scaling_values[name] = value
        scaling_grid.setColumnStretch(1, 1)
        scaling_grid.setColumnStretch(3, 1)
        right_layout.addLayout(scaling_grid)

        guard_title = QLabel("防御时减伤率")
        guard_title.setObjectName("simWeaponSection")
        right_layout.addWidget(guard_title)
        guard_grid = QGridLayout()
        guard_grid.setHorizontalSpacing(8)
        guard_grid.setVerticalSpacing(3)
        self.guard_values: dict[str, QLabel] = {}
        for index, name in enumerate(("物理", "雷", "魔力", "圣", "火", "防御强度")):
            row, pair = divmod(index, 2)
            key = QLabel(name)
            key.setObjectName("muted")
            value = QLabel("0.0" if name != "防御强度" else "0")
            value.setObjectName("simWeaponValue")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            guard_grid.addWidget(key, row, pair * 2)
            guard_grid.addWidget(value, row, pair * 2 + 1)
            self.guard_values[name] = value
        guard_grid.setColumnStretch(1, 1)
        guard_grid.setColumnStretch(3, 1)
        right_layout.addLayout(guard_grid)

        caveat = QLabel("不含动作倍率、敌方防御、条件触发。")
        caveat.setObjectName("muted")
        caveat.setWordWrap(True)
        caveat.hide()
        self.weapon_caveat = caveat
        right_layout.addStretch(1)
        columns.addWidget(right, 3, Qt.AlignmentFlag.AlignTop)

    def set_services(self, services: AppServices, boot: dict) -> None:
        self.services = services
        self.overview = boot["overview"]
        heroes = self.overview["heroGrowth"]["heroes"]
        self.hero_picker.set_heroes(heroes)
        self.all_weapon_categories = services.simulator.categories()
        talisman_root = self.window_ref.root / "app" / "ui" / "assets" / "game" / "item" / "talismans"
        for picker in self.talisman_slots:
            picker.blockSignals(True)
            picker.clear()
            picker.addItem("不装备", None)
            for talisman in services.simulator.data["talismans"]:
                icon = talisman_root / f"MENU_ItemIcon_{int(talisman['iconId']):05d}.png"
                picker.addItem(QIcon(str(icon)), str(talisman["name"]), int(talisman["id"]))
            picker.blockSignals(False)
        controls = services.simulator.data["effectControls"]
        options = [{**item, "control": controls.get(str(item["id"]), {})} for item in boot["affixOptions"]]
        normal = [item for item in options if "normal" in services.catalog.affix_families(int(item["id"]))]
        deep = [item for item in options if "deep" in services.catalog.affix_families(int(item["id"])) and not item.get("isCurse")]
        curses = [item for item in options if item.get("isCurse")]
        for editor in self.relic_editors:
            editor.effect_controls = controls
            editor.set_catalog(services.catalog, normal, deep, curses)
            for picker in [*editor.pickers, *editor.negative_pickers]:
                picker.warning_path = str(self.window_ref.root / "app" / "ui" / "assets" / "warning.png")
        self._hero_changed(self.hero_picker.current_hero_id)
        self.enemy_configuration.set_catalog(services.enemies, list(services.simulator.enemy_debuffs.values()))
        self._populate_weapon_categories()
        self.add_ingame_row()

    def _talisman_changed(self, changed_slot: int) -> None:
        selected = [picker.currentData() for picker in self.talisman_slots]
        if selected[changed_slot] is not None and selected[0] == selected[1]:
            picker = self.talisman_slots[changed_slot]
            picker.blockSignals(True)
            picker.setCurrentIndex(0)
            picker.blockSignals(False)
            selected[changed_slot] = None
            self.window_ref._show_toast("同一护符不能重复装备", error=True)
        if self.services is not None:
            root = self.window_ref.root / "app" / "ui" / "assets" / "game" / "item" / "talismans"
            for item_id, icon_label in zip(selected, self.talisman_icons):
                talisman = self.services.simulator.talisman_by_id.get(int(item_id)) if item_id is not None else None
                icon_label.clear()
                if talisman is not None:
                    icon = root / f"MENU_ItemIcon_{int(talisman['iconId']):05d}.png"
                    icon_label.setPixmap(QPixmap(str(icon)).scaled(
                        66, 66, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    ))
            for item_id, row in zip(selected, self.talisman_effect_rows):
                talisman = self.services.simulator.talisman_by_id.get(int(item_id)) if item_id is not None else None
                row.setVisible(talisman is not None)
                if talisman is None:
                    row.effect_id = None
                    continue
                if row.effect_id != int(talisman["effectId"]):
                    row.effect_id = int(talisman["effectId"])
                    row.icon.set_effect(row.effect_id, control=self.services.simulator.data["effectControls"].get(str(row.effect_id)))
                icon = root / f"MENU_ItemIcon_{int(talisman['iconId']):05d}.png"
                row.icon.setPixmap(QPixmap(str(icon)).scaled(
                    30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))
                row.label.setText(f"护符 · {talisman['name']}")
                row.label.setToolTip(str(talisman.get("description") or ""))
            self.recalculate()

    def import_save_preset(self) -> None:
        if self.services is None:
            return
        dialog = QDialog(self)
        dialog.setObjectName("simPresetDialog")
        dialog.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        dialog.setWindowTitle("遗物预设")
        dialog.resize(640, 560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        title = QLabel("遗物预设选择")
        title.setObjectName("simDialogTitle")
        title_row = QHBoxLayout()
        title_row.addWidget(title)
        title_row.addStretch(1)
        close_button = QPushButton("×")
        close_button.setObjectName("mapPopupClose")
        close_button.setFixedSize(30, 30)
        close_button.clicked.connect(dialog.reject)
        title_row.addWidget(close_button)
        layout.addLayout(title_row)
        hint = QLabel("默认汇总本机存档；可按角色筛选，也可读取外部存档。")
        hint.setObjectName("muted")
        layout.addWidget(hint)
        source_panel = QFrame()
        source_panel.setObjectName("simDialogPanel")
        source_layout = QVBoxLayout(source_panel)
        source_layout.setContentsMargins(12, 12, 12, 12)
        source_layout.setSpacing(8)
        source_title = QLabel("存档来源")
        source_title.setObjectName("simDialogSection")
        source_layout.addWidget(source_title)
        save_row = QHBoxLayout()
        save_picker = StableComboBox()
        save_picker.setObjectName("simDialogCombo")
        local_saves = self.services._player_save_files()
        if local_saves:
            save_picker.addItem("本机所有存档", "__all_local__")
        for path in local_saves:
            save_picker.addItem(f"本机 · {path.parent.name} · {path.name}", str(path))
        save_row.addWidget(save_picker, 1)
        external = QPushButton("导入外部存档")
        external.setObjectName("simDialogAction")
        save_row.addWidget(external)
        source_layout.addLayout(save_row)
        hero_picker = StableComboBox()
        hero_picker.setObjectName("simDialogCombo")
        hero_picker.addItem("全部角色", 0)
        for hero in self.overview["heroGrowth"]["heroes"]:
            hero_picker.addItem(str(hero["name"]), int(hero["heroId"]))
        source_layout.addWidget(hero_picker)
        layout.addWidget(source_panel)
        preset_title = QLabel("可用预设")
        preset_title.setObjectName("simDialogSection")
        layout.addWidget(preset_title)
        presets = QListWidget()
        presets.setObjectName("simPresetList")
        layout.addWidget(presets, 1)
        status = QLabel("正在读取本机存档…" if local_saves else "未找到本机存档，可导入外部存档")
        status.setObjectName("muted")
        layout.addWidget(status)
        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("simDialogAction")
        cancel_button.clicked.connect(dialog.reject)
        actions.addWidget(cancel_button)
        apply_button = QPushButton("使用所选预设")
        apply_button.setObjectName("primary")
        apply_button.setEnabled(False)
        actions.addWidget(apply_button)
        layout.addLayout(actions)
        dialog._preset_rows = []
        dialog._save_picker = save_picker
        dialog._hero_picker = hero_picker
        dialog._presets = presets
        dialog._status = status
        dialog._apply_button = apply_button
        self._preset_dialog = dialog
        save_picker.currentIndexChanged.connect(lambda: self._load_save_presets(dialog))
        hero_picker.currentIndexChanged.connect(lambda: self._filter_save_presets(dialog))
        presets.currentRowChanged.connect(lambda row: apply_button.setEnabled(row >= 0))
        presets.itemDoubleClicked.connect(lambda _item: self._apply_selected_preset(dialog))
        apply_button.clicked.connect(lambda: self._apply_selected_preset(dialog))
        external.clicked.connect(lambda: self._select_external_preset_save(dialog))
        dialog.show()
        if local_saves:
            self._load_save_presets(dialog)

    def _select_external_preset_save(self, dialog: QDialog) -> None:
        configured = Path(str(self.services.settings.get("savePath") or ""))
        initial = configured.parent if configured.is_file() else configured
        path, _ = QFileDialog.getOpenFileName(
            dialog, "选择黑夜君临存档", str(initial),
            "黑夜君临存档 (*.sl2 *.co2);;所有文件 (*)",
        )
        if not path:
            return
        dialog._save_picker.addItem(f"外部 · {Path(path).name}", path)
        dialog._save_picker.setCurrentIndex(dialog._save_picker.count() - 1)

    def _inspect_preset_saves(self, paths: list[str]) -> tuple[list[tuple[str, dict]], list[str]]:
        loaded = []
        errors = []
        for path in paths:
            try:
                loaded.append((path, self.services.inspect_save(path)))
            except Exception as exc:
                errors.append(f"{Path(path).name}：{exc}")
        return loaded, errors

    def _load_save_presets(self, dialog: QDialog) -> None:
        path = dialog._save_picker.currentData()
        if not path:
            return
        paths = ([str(item) for item in self.services._player_save_files()]
                 if path == "__all_local__" else [str(path)])
        dialog._status.setText("正在解析存档…")
        dialog._status.setToolTip("")
        dialog._presets.clear()
        dialog._apply_button.setEnabled(False)
        self.window_ref.run_task(
            lambda: self._inspect_preset_saves(paths),
            lambda payload: self._choose_save_preset(dialog, path, payload),
            "解析并检测存档",
        )

    def _choose_save_preset(self, dialog: QDialog, path: str,
                            result: tuple[list[tuple[str, dict]], list[str]]) -> None:
        if not dialog.isVisible() or dialog._save_picker.currentData() != path:
            return
        choices: list[tuple[str, dict]] = []
        loaded, errors = result
        for save_path, payload in loaded:
            for character in payload.get("characters") or []:
                if character.get("parseError"):
                    continue
                loadouts = character.get("loadouts") or {}
                presets = list(loadouts.get("presets") or [])
                if not presets:
                    for hero in loadouts.get("heroes") or []:
                        presets.extend(hero.get("presets") or [])
                seen: set[tuple[int, str, int]] = set()
                for preset in presets:
                    key = (int(preset.get("index", 0)), str(preset.get("name") or ""),
                           int(preset.get("heroId", 0)))
                    if key in seen:
                        continue
                    seen.add(key)
                    slot = int(character.get("slot", 0)) + 1
                    character_name = str(character.get("name") or f"槽位 {slot}")
                    hero_name = str(preset.get("heroName") or "未知角色")
                    preset_name = str(preset.get("name") or f"预设 {int(preset.get('index', 0)) + 1}")
                    choices.append((f"{Path(save_path).parent.name} · 槽位 {slot} · {character_name} · {hero_name} · {preset_name}", preset))
        dialog._preset_rows = choices
        self._filter_save_presets(dialog)
        message = f"共 {len(choices)} 个遗物预设" if choices else "所选存档中没有遗物预设"
        if errors:
            message += f"；{len(errors)} 个存档读取失败"
            dialog._status.setToolTip("\n".join(errors))
        dialog._status.setText(message)

    def _filter_save_presets(self, dialog: QDialog) -> None:
        hero_id = int(dialog._hero_picker.currentData() or 0)
        dialog._presets.clear()
        for label, preset in dialog._preset_rows:
            if hero_id and int(preset.get("heroId") or 0) != hero_id:
                continue
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, preset)
            dialog._presets.addItem(item)
        if dialog._presets.count():
            dialog._presets.setCurrentRow(0)

    def _apply_selected_preset(self, dialog: QDialog) -> None:
        item = dialog._presets.currentItem()
        if item is None:
            return
        self._apply_save_preset(item.data(Qt.ItemDataRole.UserRole))
        dialog.accept()

    def _apply_save_preset(self, preset: dict) -> None:
        if self.services is None:
            return
        for editor in self.relic_editors:
            editor.reset()
        skipped = 0
        imported = 0
        family_slots = {"normal": 0, "deep": 0}
        for relic in preset.get("relics") or []:
            if not isinstance(relic, dict):
                continue
            effects = [int(value) for value in relic.get("effects") or []][:3]
            curses = [int(value) for value in relic.get("curses") or []][:3]
            relic_id = int(relic.get("itemId", -1))
            relic_data = self.services.catalog.relic_by_id.get(relic_id, {})
            possible = self.services.catalog.possible_families(effects)
            family = "deep" if relic_data.get("deep") or possible == {"deep"} else "normal"
            slot = family_slots[family]
            if slot >= 3:
                skipped += 1
                continue
            family_slots[family] += 1
            editor = self.relic_editors_by_family[family][slot]
            if self.services.catalog.is_official_relic_id(relic_id) and relic_data:
                editor.set_official(relic_data)
            else:
                editor.set_effects(effects, curses)
            imported += 1
        hero_id = int(preset.get("heroId") or 0)
        if hero_id:
            self.hero_picker.set_current(hero_id)
        self.affix_tabs.setCurrentIndex(1 if family_slots["deep"] and not family_slots["normal"] else 0)
        self.recalculate()
        suffix = f"，{skipped} 件超出槽位未导入" if skipped else ""
        self.window_ref.notify(f"已导入预设「{preset.get('name') or '未命名预设'}」：{imported} 件遗物{suffix}")

    def _show_official_relic_picker(self, slot: int) -> None:
        if self.services is None:
            return
        dialog = QDialog(self)
        dialog.setObjectName("simPresetDialog")
        dialog.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        dialog.setWindowTitle(f"导入官方遗物 · 遗物 {slot + 1}")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(1120, 700)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        title = QLabel(f"导入官方遗物 · 遗物 {slot + 1}")
        title.setObjectName("simDialogTitle")
        title_row = QHBoxLayout()
        title_row.addWidget(title)
        title_row.addStretch(1)
        close_button = QPushButton("×")
        close_button.setObjectName("mapPopupClose")
        close_button.setFixedSize(30, 30)
        close_button.clicked.connect(dialog.reject)
        title_row.addWidget(close_button)
        layout.addLayout(title_row)
        hint = QLabel("官方遗物词条固定；导入后只能重置此遗物，不能逐条修改。")
        hint.setObjectName("muted")
        layout.addWidget(hint)
        search = QLineEdit()
        search.setPlaceholderText("搜索官方遗物名称、词条或 ID")
        search.setObjectName("simDialogCombo")
        layout.addWidget(search)
        groups = ("夜王遗物", "支线遗物", "商店遗物")
        categories = QHBoxLayout()
        category_boxes = []
        for group in groups:
            box = SquareCheckBox(group)
            box.setChecked(True)
            categories.addWidget(box)
            category_boxes.append(box)
        categories.addStretch(1)
        layout.addLayout(categories)
        choices = _SaveRelicFlowList(stable_height=510)
        choices.setObjectName("saveRelicList")
        layout.addWidget(choices, 1)
        catalog = self.services.catalog
        if not hasattr(self, "_official_relic_views"):
            relics = [relic for relic in catalog.relics
                      if catalog.is_official_relic_id(int(relic["id"]))]
            relics.sort(key=lambda relic: (groups.index(catalog.official_relic_category(relic)), int(relic["id"])))
            items = []
            for relic in relics:
                effects = [catalog.affix_by_id.get(int(value), {})
                           for value in relic.get("displaySlots", relic.get("slots", [])) if int(value) > 0]
                items.append({"itemId": int(relic["id"]), "legal": True, "skipped": True,
                              "effectNames": [effect.get("name", "未知词条") for effect in effects],
                              "effectDetails": effects})
            self._official_relic_views = relic_views(
                items, self.services, lambda path: str(self.window_ref.root / "app/ui" / path))

        def populate() -> None:
            selected = {box.text() for box in category_boxes if box.isChecked()}
            query = search.text().strip().casefold()
            choices.set_views([view for view in self._official_relic_views
                               if query in view["haystack"]
                               and catalog.official_relic_category(catalog.relic_by_id[view["relic_id"]]) in selected])

        search.textChanged.connect(populate)
        for box in category_boxes:
            box.toggled.connect(populate)
        populate()
        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("simDialogAction")
        cancel.clicked.connect(dialog.reject)
        actions.addWidget(cancel)
        apply_button = QPushButton("导入此遗物")
        apply_button.setObjectName("primary")
        apply_button.setEnabled(False)
        actions.addWidget(apply_button)
        layout.addLayout(actions)
        choices.selectionModel().currentChanged.connect(
            lambda current, _previous: apply_button.setEnabled(current.isValid()))

        def apply() -> None:
            index = choices.currentIndex()
            if not index.isValid():
                return
            relic = catalog.relic_by_id[int(index.data(Qt.ItemDataRole.UserRole)["itemId"])]
            self.relic_editors_by_family["normal"][slot].set_official(relic)
            dialog.accept()

        apply_button.clicked.connect(apply)
        choices.doubleClicked.connect(lambda _index: apply())
        dialog.exec()

    def _update_transition_button(self) -> None:
        prominence = next(
            (str(row["label"]) for row in self.overview.get("heroGrowth", {}).get("merchantProminence", [])
             if str(row["id"]) == str(self.prominence_id)),
            "",
        )
        self.transition_button.setText(f"山羊转职 · {prominence}" if prominence else "山羊转职")
        self.transition_button.setToolTip(prominence or "选择持秤商人的突出能力(单选)")

    def _show_transition_popup(self) -> None:
        if not self.overview:
            return
        hero = next(item for item in self.overview["heroGrowth"]["heroes"]
                    if int(item["heroId"]) == self.hero_picker.current_hero_id)
        popup = QFrame(self.transition_button, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup._dismiss_guard = _ToolPopupGuard(popup)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        title = QLabel("山羊转职")
        title.setObjectName("simTransitionTitle")
        layout.addWidget(title)
        hint = QLabel("持秤商人的突出能力只能选择一项；角色专属转职请在遗物词条中选择。")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        merchant_title = QLabel("持秤商人 · 能力变得突出")
        merchant_title.setObjectName("simDialogSection")
        layout.addWidget(merchant_title)
        prominence_boxes: list[tuple[str, SquareCheckBox]] = []
        for option in self.overview["heroGrowth"].get("merchantProminence", []):
            box = SquareCheckBox(str(option["label"]))
            option_id = str(option["id"])
            box.setChecked(option_id == self.prominence_id)
            box.setToolTip(str(option.get("description") or ""))
            layout.addWidget(box)
            prominence_boxes.append((option_id, box))

        def choose_prominence(selected_id: str, checked: bool) -> None:
            if checked:
                self.prominence_id = selected_id
                for option_id, box in prominence_boxes:
                    if option_id != selected_id and box.isChecked():
                        box.blockSignals(True)
                        box.setChecked(False)
                        box.blockSignals(False)
            elif self.prominence_id == selected_id:
                self.prominence_id = None
            self._update_transition_button()
            self.recalculate()

        for option_id, box in prominence_boxes:
            box.toggled.connect(
                lambda checked, selected_id=option_id: choose_prominence(selected_id, checked)
            )
        popup.setFixedWidth(420)
        popup.adjustSize()
        point = self.transition_button.mapToGlobal(QPoint(
            self.transition_button.width() - popup.width(), self.transition_button.height()))
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        popup.show()
        popup.raise_()

    def _hero_changed(self, hero_id: int) -> None:
        if not self.overview:
            return
        hero = next(item for item in self.overview["heroGrowth"]["heroes"] if int(item["heroId"]) == int(hero_id))
        self.hero_identity.setText(str(hero["name"]))
        self._update_transition_button()
        self.recalculate()

    def _populate_weapon_categories(self, _index: int = 0) -> None:
        if self.services is None:
            return
        ranged = {"小弓", "弓", "大弓", "弩", "弩炮"}
        catalysts = {"法杖", "圣印记"}
        secondary = {"小盾", "中盾", "大盾", "火把"}
        group = self.weapon_group_tabs.currentIndex()
        categories = [category for category in self.all_weapon_categories
                      if (category in ranged if group == 1 else
                          category in catalysts if group == 2 else
                          category in secondary if group == 3 else
                          category not in ranged | catalysts | secondary)]
        selected = self.weapon_category.currentText()
        self.weapon_category.blockSignals(True)
        self.weapon_category.clear()
        self.weapon_category.addItems(categories)
        if selected in categories:
            self.weapon_category.setCurrentText(selected)
        self.weapon_category.blockSignals(False)
        self._category_changed()

    def _category_changed(self) -> None:
        if self.services is None:
            return
        category = self.weapon_category.currentText()
        weapons = self.services.simulator.weapons(category)
        self.weapon_base_ids = {}
        self.weapon.blockSignals(True)
        self.weapon.clear()
        affinity_icons = {
            "魔力": 40121, "火焰": 40122, "雷电": 40123, "神圣": 40124,
            "毒": 40130, "血": 40132, "寒冷": 40134,
        }
        status_root = self.window_ref.root / "app" / "ui" / "assets" / "game" / "status"
        for item in weapons:
            for choice in [item, *self.services.simulator.weapon_affinities(int(item["id"]))]:
                actual_id = int(choice["id"])
                self.weapon_base_ids[actual_id] = int(item["id"])
                affinity_icon = affinity_icons.get(str(choice.get("affinity") or ""))
                name = str(choice["name"]).translate(str.maketrans("\uFF08\uFF09", "()"))
                if affinity_icon is not None:
                    icon_path = status_root / f"MENU_MenuIcon_{affinity_icon:05d}.png"
                    self.weapon.addItem(QIcon(str(icon_path)), name, actual_id)
                else:
                    self.weapon.addItem(name, actual_id)
                quality_colors = ("#f2f2f2", "#73b9ff", "#c58aff", "#e7c36b")
                rarity = max(0, min(3, int(choice.get("rarity", 0))))
                self.weapon.setItemData(self.weapon.count() - 1, QColor(quality_colors[rarity]),
                                        Qt.ItemDataRole.ForegroundRole)
                self.weapon.setItemData(self.weapon.count() - 1, f"参数 ID：{actual_id}",
                                        Qt.ItemDataRole.ToolTipRole)
        self.weapon.blockSignals(False)
        self._weapon_changed()

    def _weapon_changed(self) -> None:
        if self.services is None:
            return
        weapon_id = self.weapon.currentData()
        self.upgrade_level = 0
        self.max_upgrade = 0
        if weapon_id is not None:
            self.weapon.setToolTip(f"参数 ID：{int(weapon_id)}")
            base_id = self.weapon_base_ids[int(weapon_id)]
            weapon = (self.services.simulator.weapon_by_id[base_id] if base_id == int(weapon_id)
                      else next(row for row in self.services.simulator.weapon_affinities(base_id)
                                if int(row["id"]) == int(weapon_id)))
            can_two_hand = bool(self.services.simulator.action_data["twoHandEquipable"].get(str(base_id)))
            self.two_handed.blockSignals(True)
            if not can_two_hand:
                self.two_handed.setChecked(False)
            self.two_handed.setEnabled(can_two_hand)
            self.two_handed.blockSignals(False)
            for level in range(4):
                if str(int(weapon["reinforceTypeId"]) + level) not in self.services.simulator.data["reinforce"]:
                    continue
                self.max_upgrade = level
            category = str(weapon["category"])
            is_catalyst = category in {"法杖", "圣印记"}
            self.skill_choice.setVisible(not is_catalyst)
            if is_catalyst:
                self.skill_choice.blockSignals(True)
                self.skill_choice.clear()
                self.skill_choice.blockSignals(False)
            else:
                self._populate_skill_choices(int(weapon_id))
            removed = False
            for _, picker, icon, _ in self.ingame_rows:
                if self.services.simulator.temporary_buff_unavailable(int(picker.currentData()), weapon):
                    picker.set_current(-1, emit=False)
                    icon.set_effect(-1)
                    icon.clear()
                    removed = True
            if removed:
                self.window_ref._show_toast("已清除与当前武器不适配的附魔")
        self._update_legendary_effect()
        self._refresh_upgrade_value()
        self.recalculate()

    def _update_legendary_effect(self) -> None:
        self.legendary_effect_id = None
        self.legendary_effect_row.hide()
        self.legendary_effect_icon.clear()
        weapon_id = self.weapon.currentData()
        if self.services is None or weapon_id is None:
            return
        base_id = self.weapon_base_ids.get(int(weapon_id), int(weapon_id))
        effect_id = self.services.simulator.data.get("legendaryBlessings", {}).get(str(base_id))
        if effect_id is None:
            return
        self.legendary_effect_id = int(effect_id)
        affix = self.services.catalog.affix_by_id.get(self.legendary_effect_id, {})
        name = str(affix.get("name") or f"传说庇佑 {self.legendary_effect_id}")
        self.legendary_effect_label.setText(name)
        self.legendary_effect_label.setToolTip(str(affix.get("explanation") or name))
        icon_path = self.window_ref.root / "app" / "ui" / str(affix.get("icon") or "")
        if icon_path.is_file():
            self.legendary_effect_icon.setPixmap(QPixmap(str(icon_path)).scaled(
                28, 28, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        self.legendary_effect_row.show()

    def _change_upgrade(self, amount: int) -> None:
        self.upgrade_level = max(0, min(self.max_upgrade, self.upgrade_level + amount))
        self._refresh_upgrade_value()
        self.recalculate()

    def _refresh_upgrade_value(self) -> None:
        weapon_id = self.weapon.currentData()
        if weapon_id is None:
            return
        base_id = self.weapon_base_ids[int(weapon_id)]
        weapon = (self.services.simulator.weapon_by_id[base_id] if base_id == int(weapon_id)
                  else next(row for row in self.services.simulator.weapon_affinities(base_id)
                            if int(row["id"]) == int(weapon_id)))
        rarity = min(3, int(weapon["rarity"]) + self.upgrade_level)
        self.upgrade_value.setText(f"{('普通', '稀有', '史诗', '传说')[rarity]}(+{self.upgrade_level})")
        self.upgrade_minus.setEnabled(self.upgrade_level > 0)
        self.upgrade_plus.setEnabled(self.upgrade_level < self.max_upgrade)

    def _populate_skill_choices(self, weapon_id: int) -> None:
        simulator = self.services.simulator
        entry = simulator.skill_data["weapons"].get(str(weapon_id), {})
        selected = getattr(self, "_pending_skill_id", None)
        self._pending_skill_id = None
        self.skill_choice.blockSignals(True)
        self.skill_choice.clear()
        self.skill_choice.addItem("战技：无", None)
        for skill in simulator.available_skills(weapon_id):
            required = {5: "火焰", 6: "雷电", 7: "神圣", 8: "魔力",
                        9: "寒冷", 10: "毒", 11: "血"}.get(int(skill["defaultWepAttr"]))
            if required:
                base_id = self.weapon_base_ids[weapon_id]
                target = next((row for row in simulator.weapon_affinities(base_id)
                               if row["affinity"] == required), None)
                if target is None or skill["id"] not in simulator.skill_data["weapons"].get(
                        str(target["id"]), {}).get("choices", []):
                    continue
            self.skill_choice.addItem(
                f"战技：{str(skill['name']).translate(str.maketrans('\uFF08\uFF09', '()'))}", int(skill["id"]))
            self.skill_choice.setItemData(self.skill_choice.count() - 1,
                                          f"战技 ID：{skill['id']}", Qt.ItemDataRole.ToolTipRole)
        default = selected if any(self.skill_choice.itemData(index) == selected
                                  for index in range(1, self.skill_choice.count())) else entry.get("default")
        index = self.skill_choice.findData(default)
        self.skill_choice.setCurrentIndex(index if index >= 0 else 0)
        self.skill_choice.setEnabled(not entry.get("fixed", True) and self.skill_choice.count() > 2)
        self.skill_choice.blockSignals(False)

    def _skill_changed(self) -> None:
        if self.services is None or self.weapon.currentData() is None:
            return
        skill_id = self.skill_choice.currentData()
        if skill_id is not None:
            skill = self.services.simulator.skill_by_id[int(skill_id)]
            required = {5: "火焰", 6: "雷电", 7: "神圣", 8: "魔力",
                        9: "寒冷", 10: "毒", 11: "血"}.get(int(skill["defaultWepAttr"]))
            if required:
                base_id = self.weapon_base_ids[int(self.weapon.currentData())]
                variant = next((row for row in self.services.simulator.weapon_affinities(base_id)
                                if row["affinity"] == required), None)
                if variant is not None:
                    index = self.weapon.findData(int(variant["id"]))
                    if index >= 0 and index != self.weapon.currentIndex():
                        self._pending_skill_id = int(skill_id)
                        self.weapon.setCurrentIndex(index)
                        return
        self.recalculate()

    def _update_weapon_visuals(self, weapon: dict, upgrade: int,
                               statuses: list[dict] | None = None) -> None:
        statuses = list(statuses if statuses is not None else weapon.get("statusEffects") or [])
        visual_signature = (
            int(weapon["id"]), int(upgrade),
            self.skill_choice.currentData(),
            tuple((item.get("name"), item.get("value"), item.get("menuIconId"))
                  for item in statuses),
        )
        if visual_signature == self._last_weapon_visual_signature:
            return
        self._last_weapon_visual_signature = visual_signature
        icon_id = int(weapon.get("iconId", -1))
        asset_root = self.window_ref.root / "app" / "ui" / "assets" / "game"
        icon_path = asset_root / "item" / "weapons" / f"MENU_ItemIcon_{icon_id:05d}.png"
        rarity = min(3, int(weapon.get("rarity", 0)) + int(upgrade))
        self.weapon_icon.setProperty("rarity", rarity)
        frame_path = asset_root / "simulator" / "MENU_In_bg_09.png"
        if icon_path.exists() and frame_path.exists():
            pixmap = weapon_slot_pixmap(str(frame_path), str(icon_path), rarity, 112)
        elif icon_path.exists():
            pixmap = QPixmap(str(icon_path)).scaled(
                112, 112, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        else:
            self.weapon_icon.clear()
            pixmap = QPixmap()
        affinity_icons = {
            "魔力": 40121, "火焰": 40122, "雷电": 40123, "神圣": 40124,
            "毒": 40130, "血": 40132, "寒冷": 40134,
        }
        affinity_icon = affinity_icons.get(str(weapon.get("affinity") or ""))
        if not pixmap.isNull():
            category = str(weapon["category"])
            is_catalyst = category in {"法杖", "圣印记"}
            skill_id = self.skill_choice.currentData() if not is_catalyst else None
            skill = self.services.simulator.skill_by_id.get(int(skill_id)) if skill_id is not None else None
            if affinity_icon is not None or skill is not None:
                pixmap = pixmap.copy()
                painter = QPainter(pixmap)
                badge_path = None
                if skill is not None:
                    badge_path = asset_root / "item" / "skills" / f"MENU_ItemIcon_{int(skill['iconId']):05d}.png"
                if badge_path is not None:
                    badge = QPixmap(str(badge_path))
                    if not badge.isNull():
                        painter.drawPixmap(4, 4, 36, 36, badge)
                if affinity_icon is not None:
                    badge_path = asset_root / "status" / f"MENU_MenuIcon_{affinity_icon:05d}.png"
                    badge = QPixmap(str(badge_path))
                    if not badge.isNull():
                        painter.drawPixmap(72, 80, 24, 24, badge)
                painter.end()
            self.weapon_icon.setPixmap(pixmap)

        while self.weapon_status_layout.count():
            item = self.weapon_status_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not statuses:
            statuses = [{"name": "—", "value": None, "menuIconId": -1}]
        for index, status in enumerate(statuses):
            row_widget = QWidget(self.weapon_status_box)
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(7)
            key = QLabel("异常状态", row_widget)
            key.setObjectName("muted")
            row.addWidget(key)
            if index == 0:
                key.ensurePolished()
                help = help_button(self._status_damage_tooltip(), text_sized=True, rich=True)
                help.setObjectName("simStatusHelp")
                help.setFont(key.font())
                help.setFixedSize(key.fontMetrics().height(), key.fontMetrics().height())
                row.addWidget(help)
            row.addStretch(1)
            name = str(status["name"])
            icon = QLabel()
            icon.setFixedSize(20, 20)
            icon_file = asset_root / "status" / f"MENU_MenuIcon_{int(status.get('menuIconId', -1)):05d}.png"
            if icon_file.is_file():
                icon.setPixmap(QPixmap(str(icon_file)).scaled(
                    20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                ))
                row.addWidget(icon)
            value = status.get("value")
            text = QLabel(name if value is None else f"{name} {int(value)}")
            text.setObjectName("simWeaponStatus")
            row.addWidget(text)
            self.weapon_status_layout.addWidget(row_widget)

    def _effect_sources_html(self, effect_ids: list[int], state: dict) -> str:
        options = {int(row["id"]): row for row in self._ingame_options()}
        lines = []
        for effect_id in effect_ids:
            option = options.get(effect_id) or self.services.catalog.affix_by_id.get(effect_id, {})
            name = " ".join(str(option.get("name") or f"词条 {effect_id}").split())
            description = " ".join(str(option.get("explanation") or "").split())
            raw_count = state["effectIds"].count(effect_id)
            count = raw_count
            control = self.services.simulator.data["effectControls"].get(str(effect_id), {})
            count -= int(bool(control.get("baseStage")))
            if raw_count > 1 or control.get("mode") == "stages":
                values = self.services.simulator.combine_modifiers(
                    [effect_id] * raw_count, hp_ratio=state["hpRatio"])
                details = []
                rates = {label: values[f"{element}AttackRate"]
                         for label, _, element in self.services.simulator.ELEMENTS
                         if f"{element}AttackRate" in values}
                if len(rates) == 5 and len(set(rates.values())) == 1:
                    rates = {"各属性": next(iter(rates.values()))}
                scoped = self.services.simulator.data["conditionalModifiers"].get(str(effect_id), [])
                if not rates and len(scoped) == 1:
                    source_rates = list(scoped[0]["rates"].values())
                    if len(set(source_rates)) == 1:
                        rates = {"对应攻击": float(source_rates[0]) ** raw_count}
                for label, rate in rates.items():
                    details.append(f"{label}伤害×{rate:.6f}(合计{(rate - 1) * 100:+.2f}%)")
                for label, field in self.services.simulator.STAT_FIELDS.items():
                    if field in values:
                        details.append(f"{label}{int(values[field]):+d}")
                if details:
                    description += f"；当前{count}层：" + "，".join(details)
            description = re.sub(r"([-+]?\d+(?:\.\d+)?)%",
                                 lambda match: format(float(match[1]),
                                                      "+.2f" if match[1].startswith("+") else ".2f") + "%",
                                 description)
            image = QPixmap(34, 34)
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            path = self.window_ref.root / "app/ui" / str(option.get("icon") or "")
            source = QPixmap(str(path)) if option.get("icon") else QPixmap()
            if not source.isNull():
                painter.drawPixmap(2, 2, source.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
            if count > 1 or str(effect_id) in self.services.simulator.data["effectControls"]:
                font = painter.font()
                font.setBold(True)
                font.setPointSize(9)
                painter.setFont(font)
                rect = QRect(17, 18, 16, 15)
                alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
                painter.setPen(QColor(0, 0, 0, 220))
                painter.drawText(rect.translated(1, 1), alignment, str(count))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(rect, alignment, str(count))
            painter.end()
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, "PNG")
            text = html.escape(name)
            if description and description != name:
                text += " | " + html.escape(description)
            lines.append('<tr><td valign="top"><img src="data:image/png;base64,'
                         + bytes(data.toBase64()).decode("ascii")
                         + '" width="34" height="34"></td><td>' + text + '</td></tr>')
        return '<table cellspacing="4">' + "".join(lines) + '</table>' if lines else "无额外加成"

    def _panel_effects_tooltip(self) -> str:
        cached = getattr(self, "_panel_tooltip_cache", None)
        if cached is None or cached[0] != self._last_recalculate_signature:
            effects = self.services.simulator.contributing_effects(self.current_weapon_panel, self.current_state)
            cached = (self._last_recalculate_signature,
                      "生效面板加成：<br>" + self._effect_sources_html(effects, self.current_state))
            self._panel_tooltip_cache = cached
        return cached[1]

    def _status_damage_tooltip(self) -> str:
        root = self.window_ref.root / "app/ui/assets/game/status"
        lines = []
        for detail in self.services.simulator.status_details:
            icon = root / f"MENU_MenuIcon_{int(detail['menuIconId']):05d}.png"
            name = "癫火" if detail["name"] == "发狂" else str(detail["name"])
            loss = []
            if detail["hpPercent"]:
                loss.append(f"目标血量上限的{detail['hpPercent']:g}%")
            if detail["hpPoint"]:
                loss.append(f"{detail['hpPoint']:g}点")
            damage = " + ".join(loss) if loss else "0点"
            if detail["instant"]:
                text = f"立即造成{damage}伤害"
                if name == "睡眠":
                    text = "使目标陷入睡眠，不造成生命伤害"
            else:
                text = f"{detail['duration']:g}秒内，每{detail['interval']:g}秒造成{damage}伤害"
            mp_loss = []
            if detail["mpPercent"]:
                mp_loss.append(f"目标专注值上限的{detail['mpPercent']:g}%")
            if detail["mpPoint"]:
                mp_loss.append(f"{detail['mpPoint']:g}点")
            if mp_loss:
                text += "，立即扣除" + " + ".join(mp_loss) + "专注值"
            lines.append(f'<img src="{icon.as_uri()}" width="18" height="18"> ({name})：{text}')
        return "<br>".join(lines)

    def _show_damage_detail(self, _checked: bool = False, *, is_collection: bool = False) -> None:
        if self.services is None or self.weapon.currentData() is None:
            return
        if is_collection and self.current_weapon_panel["spellScaling"] is None:
            return
        offset = 1 if is_collection else 0
        detail_name = self.weapon.currentText()
        detail_name = detail_name.translate(str.maketrans("\uFF08\uFF09", "()"))
        dialog = QDialog(self)
        dialog.setObjectName("simPresetDialog")
        dialog.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        caption = "法术/祷告明细" if is_collection else "详细伤害明细"
        dialog.setWindowTitle(f"{caption} · {detail_name}")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        dialog.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        dialog.resize(1280, 260)
        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QFrame(dialog)
        body.setObjectName("simDamagePanel")
        outer.addWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 16, 16, 16)
        heading_row = QHBoxLayout()
        detail_two_handed = SquareCheckBox("双持")
        detail_two_handed.setChecked(self.two_handed.isChecked())
        detail_two_handed.setEnabled(self.two_handed.isEnabled())
        detail_two_handed.setVisible(not is_collection)
        detail_two_handed.toggled.connect(self.two_handed.setChecked)
        self.two_handed.toggled.connect(detail_two_handed.setChecked)
        title = QLabel(f"{caption} · {detail_name}")
        title.setObjectName("simDialogTitle")
        heading_row.addWidget(title)
        heading_row.addWidget(detail_two_handed)
        enemy_enabled = SquareCheckBox("启用敌人配置模拟计算")
        enemy_enabled.setObjectName("simEnemyEnabled")
        heading_row.addWidget(enemy_enabled)
        heading_row.addStretch(1)
        close_button = QPushButton("×")
        close_button.setObjectName("mapPopupClose")
        close_button.setFixedSize(30, 30)
        close_button.clicked.connect(dialog.reject)
        heading_row.addWidget(close_button)
        layout.addLayout(heading_row)
        search = QLineEdit()
        search.setObjectName("spellCollectionSearch")
        search.setPlaceholderText("搜索法术/祷告名称…")
        catalyst_choice = StableComboBox()
        catalyst_choice.setObjectName("spellCollectionCatalyst")
        catalyst_choice.setMinimumWidth(210)
        detail_upgrade = QLabel()
        detail_upgrade.setObjectName("simUpgradeValue")
        detail_upgrade.setAlignment(Qt.AlignmentFlag.AlignCenter)
        detail_upgrade.setMinimumWidth(90)
        detail_minus = QPushButton("-")
        detail_plus = QPushButton("+")
        for button in (detail_minus, detail_plus):
            button.setObjectName("simUpgradeButton")
            button.setFixedSize(30, 30)
        detail_minus.clicked.connect(lambda: self._change_upgrade(-1))
        detail_plus.clicked.connect(lambda: self._change_upgrade(1))
        if is_collection:
            toolbar = QHBoxLayout()
            toolbar.addWidget(search, 1)
            toolbar.addWidget(QLabel("切换触媒"))
            for weapon in self.services.simulator.data["weapons"]:
                if weapon["category"] in {"法杖", "圣印记"}:
                    catalyst_choice.addItem(str(weapon["name"]).translate(str.maketrans("\uFF08\uFF09", "()")),
                                            int(weapon["id"]))
                    rarity = max(0, min(3, int(weapon.get("rarity", 0))))
                    catalyst_choice.setItemData(
                        catalyst_choice.count() - 1,
                        QColor(("#f2f2f2", "#73b9ff", "#c58aff", "#e7c36b")[rarity]),
                        Qt.ItemDataRole.ForegroundRole,
                    )
                    catalyst_choice.setItemData(
                        catalyst_choice.count() - 1,
                        f"{('普通', '稀有', '史诗', '传说')[rarity]} · 参数 ID：{weapon['id']}",
                        Qt.ItemDataRole.ToolTipRole,
                    )
            catalyst_choice.setCurrentIndex(catalyst_choice.findData(self.weapon.currentData()))
            toolbar.addWidget(catalyst_choice)
            toolbar.addWidget(detail_minus)
            toolbar.addWidget(detail_upgrade)
            toolbar.addWidget(detail_plus)
            layout.addLayout(toolbar)
        table = QTableWidget(0, 12 if is_collection else 10)
        table.setObjectName("spellCollectionTable" if is_collection else "weaponActionTable")
        headers = ["明细" if is_collection else "动作", "倍率", "理论伤害", "救人值", "削韧", "冲击力",
                   "连击计数", "耗精/耗蓝", "异常累计", "备注"]
        if is_collection:
            headers = ["法术/祷告名", *headers[:-1], "从属", "备注"]
        table.setHorizontalHeaderLabels(headers)
        filter_header = FilterHeader(table)
        if is_collection:
            table.setHorizontalHeader(filter_header)
            filter_header.set_map_style(True)
            filter_header.set_filter_section(10)
        delegate = ActionDetailDelegate(table)
        table.setItemDelegate(delegate)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        widths = [185, 165, 80, 65, 60, 62, 70, 100, 110, 220]
        if is_collection:
            widths = [160, 175, 165, 80, 65, 60, 62, 70, 100, 110, 176, 160]
        for column, width in enumerate(widths):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(column, width)
        layout.addWidget(table)
        empty = QLabel("没有符合筛选条件的法术/祷告。" if is_collection
                       else "当前姿态没有可列出的动作。可切换双持状态查看对应动作。")
        empty.setObjectName("muted")
        layout.addWidget(empty)

        colors = {"物理": "#e5e6eb", "魔力": "#91cfff", "火": "#ffad79",
                  "雷": "#ffe07e", "圣": "#f3d49b"}
        status_asset_root = self.window_ref.root / "app" / "ui" / "assets" / "game" / "status"

        def normalized(value: object) -> str:
            return str(value).translate(str.maketrans("\uFF08\uFF09", "()"))

        selected_affiliations: set[str] = set()
        collection: list[dict] = []
        switching = False

        def set_rich_cell(row: int, column: int, text: str, tooltip: str) -> int:
            item = QTableWidgetItem()
            item.setData(ActionDetailDelegate.RICH_ROLE, text)
            item.setToolTip(tooltip)
            table.setItem(row, column, item)
            plain = html.unescape(re.sub(r"<[^>]+>", "", text))
            return table.fontMetrics().boundingRect(
                QRect(0, 0, table.columnWidth(column) - 12, 10_000),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, plain,
            ).height()

        def fit_dialog() -> None:
            available = self.screen().availableGeometry()
            width = (sum(table.columnWidth(column) for column in range(table.columnCount()))
                     + table.verticalScrollBar().sizeHint().width() + table.frameWidth() * 2 + 32)
            height = min(760, available.height() - 60) if is_collection else dialog.height()
            dialog.setFixedWidth(min(width, available.width() - 40))
            dialog.resize(dialog.width(), height)

        def render() -> None:
            detail_state = dict(self.current_state)
            if enemy_enabled.isChecked():
                detail_state["enemyStatuses"] = self.enemy_configuration.payload()["statuses"]
            if is_collection:
                query = search.text().strip().casefold()
                actions = []
                for entry in collection:
                    if query and query not in str(entry["spell"]["name"]).casefold():
                        continue
                    affiliations = entry["affiliations"] or ["-"]
                    if selected_affiliations and not selected_affiliations.intersection(affiliations):
                        continue
                    actions.extend({**action, "spell": entry["spell"], "affiliations": affiliations}
                                   for action in (self.services.simulator.spell_actions(
                                       int(entry["spell"]["id"]), self.current_weapon_panel, detail_state)
                                       if enemy_enabled.isChecked() else entry["actions"]))
            else:
                base_id = self.weapon_base_ids[int(self.weapon.currentData())]
                actions = self.services.simulator.weapon_actions(
                    base_id, self.current_weapon_panel, str(self.hero_identity.text()),
                    detail_two_handed.isChecked(), detail_state)
                skill_id = self.skill_choice.currentData()
                if skill_id is not None:
                    actions += self.services.simulator.skill_actions(
                        int(skill_id), self.current_weapon_panel, detail_state)
            if enemy_enabled.isChecked():
                actions = self.services.simulator.enemy_damage(
                    actions, self.enemy_configuration.payload(), state=detail_state, panel=self.current_weapon_panel,
                    frost_rates=self.services.enemies.data["frostDamageTakenRates"])
            table.horizontalHeaderItem(2 + offset).setText("实际伤害" if enemy_enabled.isChecked() else "理论伤害")
            table.horizontalHeaderItem(4 + offset).setText("等效削韧" if enemy_enabled.isChecked() else "削韧")
            table.setUpdatesEnabled(False)
            table.clearSpans()
            table.setRowCount(0)
            table.setRowCount(sum(len(action["hits"]) for action in actions))
            spell_spans: dict[int, list[int]] = {}
            row = 0
            for action in actions:
                spell = action.get("spell")
                if spell is not None:
                    span = spell_spans.setdefault(int(spell["id"]), [row, 0])
                    span[1] += len(action["hits"])
                for index, hit in enumerate(action["hits"]):
                    phase = hit.get("phaseLabel") or ("候选判定" if action.get("candidateBranches")
                                                       else f"判定 {index + 1}")
                    name = (action["name"] if len(action["hits"]) == 1
                            else f"{action['name']} · {phase}")
                    if spell is not None and len(action["hits"]) == 1 and phase not in name:
                        name += f" · {phase}"
                    if spell is not None:
                        detail = str(action["name"]).removeprefix(str(spell["name"])).lstrip(" ·-")
                        phase_detail = str(phase).removeprefix(str(spell["name"])).lstrip(" ·-")
                        if len(action["hits"]) > 1 or phase_detail not in {"投射物", "直接判定"}:
                            detail = (phase_detail if not detail or detail in phase_detail
                                      else f"{detail} · {phase_detail}")
                        name = detail or "命中"
                        if spell is not None:
                            item = QTableWidgetItem(normalized(spell["name"]))
                            folder = "sorceries" if spell["kind"] == "魔法" else "incantations"
                            icon = (self.window_ref.root / "app/ui/assets/game/item" / folder
                                    / f"MENU_ItemIcon_{int(spell['iconId']):05d}.png")
                            item.setData(Qt.ItemDataRole.UserRole + 5, str(icon))
                            item.setToolTip(f"{normalized(spell['name'])}\nMagic ID：{spell['id']}")
                            table.setItem(row, 0, item)
                        affiliation = QTableWidgetItem(" / ".join(action["affiliations"]))
                        affiliation.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        table.setItem(row, 10, affiliation)
                    name = normalized(name)
                    if int(hit.get("numShoot", 1)) > 1:
                        name += f" · 发射 {hit['numShoot']} 枚"
                    bonus_names = list(dict.fromkeys(hit.get("appliedEffects", [])))
                    remarks = normalized(hit["notes"]) if hit.get("notes") not in (None, "—") else ""
                    values = (name, "", str(hit["damage"]) if hit["damage"] is not None else "—",
                              str(hit["rescue"]) if hit["rescue"] is not None else "—",
                              f"{hit['poise']:g}" if hit["poise"] is not None else "—",
                              f"{hit['impact']}号" if hit.get("impact") is not None else "—",
                              str(hit["combo"]) if hit.get("combo") is not None else "—",
                              "", "", "")
                    attack_ids = hit.get("atkIds")
                    if attack_ids is None:
                        attack_ids = [hit["atkId"]]
                    tooltip = ("AtkParam ID：" + " / ".join(map(str, attack_ids))
                               if attack_ids else "无直接 AtkParam")
                    if hit.get("formulaType"):
                        tooltip += f"\n计算类型：{hit['formulaType']}"
                    if hit.get("path"):
                        tooltip += f"\n参数链：{hit['path']}"
                    if hit.get("sourceLabel"):
                        tooltip += f"\n参数行名：{hit['sourceLabel']}"
                    if bonus_names:
                        tooltip += "\n条件加成：" + "、".join(bonus_names)
                    tooltip = normalized(tooltip)
                    for column, value in enumerate(values):
                        if column in (1, 7, 8, 9):
                            continue
                        item = QTableWidgetItem(value)
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        item.setToolTip(tooltip)
                        if column == 2:
                            parts = " + ".join(f"{label} {value:.1f}" for label, value in hit["components"].items())
                            if enemy_enabled.isChecked():
                                tooltip += "\n已计入敌人配置的属性吸收率、状态易伤、负面效果及种族特攻。"
                                tooltip += "\n每个动作独立演算；一次性负面效果仅作用于该动作首个造成伤害的命中。"
                            base_tip = f"{tooltip}\n伤害构成：{parts or '无伤害'}"
                            item.setToolTip(base_tip)
                            def damage_tooltip(current_action=action, current_hit=hit, current_state=detail_state,
                                               current_panel=self.current_weapon_panel, text=base_tip):
                                effects = self.services.simulator.contributing_effects(
                                    current_panel, current_state, action=current_action, hit=current_hit)
                                return (html.escape(text).replace("\n", "<br>") + "<br><br>生效加成：<br>"
                                        + self._effect_sources_html(effects, current_state))
                            item.setData(SimulatorTooltips.FACTORY_ROLE, damage_tooltip)
                            if bonus_names:
                                item.setForeground(QColor("#cdbbff"))
                                item.setBackground(QColor(80, 58, 135, 65))
                        table.setItem(row, column + offset, item)
                    colored = []
                    shown_rates = [normalized(rate) for rate in hit["rates"]]
                    for rate in shown_rates:
                        label = next((name for name in colors if rate.startswith(name)), None)
                        colored.append(f'<span style="color:{colors.get(label, "#e5e6eb")}">'
                                       f'{html.escape(rate)}</span>')
                    rate_height = set_rich_cell(row, 1 + offset, " / ".join(colored),
                                                " / ".join(shown_rates) + "\n" + tooltip)
                    stamina = normalized(hit.get("stamina") or "—")
                    mp = normalized(hit.get("mp") or "—")
                    costs = []
                    if stamina not in {"0", "—", ""}:
                        costs.append(f'<span style="color:#a7e0b9">{html.escape(stamina)}</span>')
                    if mp not in {"0", "—", ""}:
                        costs.append(f'<span style="color:#afd8ff">{html.escape(mp)}</span>')
                    cost_height = set_rich_cell(
                        row, 7 + offset, " / ".join(costs) or "—",
                        "绿色为耗精，蓝色为耗蓝；加号表示连续支付，斜线表示追加输入的另一档成本")
                    status_parts = []
                    for status in hit.get("statuses", []):
                        icon_file = status_asset_root / f"MENU_MenuIcon_{int(status['menuIconId']):05d}.png"
                        if icon_file.is_file():
                            status_parts.append(
                                f'<img src="{html.escape(icon_file.as_uri())}" width="18" height="18">'
                                f' {int(status["value"])}'
                            )
                        else:
                            status_parts.append(f'{html.escape(str(status["name"]))} {int(status["value"])}')
                    status_tip = ("、".join(
                        f"{item['name']} {item['value']}" for item in hit.get("statuses", [])
                    ) if hit.get("statuses") else "无异常累计") + f"\n{tooltip}"
                    status_height = set_rich_cell(row, 8 + offset,
                                                  "　".join(status_parts) if status_parts else "-", status_tip)
                    remark_column = 11 if is_collection else 9
                    remark_item = QTableWidgetItem(remarks or "-")
                    remark_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    remark_item.setToolTip((f"{remarks}\n" if remarks else "") + tooltip)
                    table.setItem(row, remark_column, remark_item)
                    remark_height = table.fontMetrics().boundingRect(
                        QRect(0, 0, max(80, table.columnWidth(remark_column) - 16), 10_000),
                        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                        remarks or "-",
                    ).height()
                    name_height = table.fontMetrics().boundingRect(
                        QRect(0, 0, table.columnWidth(offset) - 16, 10_000),
                        Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, name,
                    ).height()
                    table.setRowHeight(row, max(38, remark_height + 14, name_height + 14,
                                                rate_height + 14, cost_height + 14, status_height + 14))
                    row += 1
            if is_collection:
                for group_index, (first, count) in enumerate(spell_spans.values()):
                    background = QColor(100, 120, 170, 28 if group_index % 2 == 0 else 8)
                    for group_row in range(first, first + count):
                        for column in range(table.columnCount()):
                            item = table.item(group_row, column)
                            if item is not None and item.background().style() == Qt.BrushStyle.NoBrush:
                                item.setBackground(background)
            max_statuses = max((len(hit.get("statuses", [])) for action in actions
                                for hit in action["hits"]), default=0)
            table.setColumnWidth(8 + offset, max(110, min(260, 64 * max_statuses)))
            row_count = table.rowCount()
            table.setVisible(is_collection or row_count > 0)
            empty.setVisible(row_count == 0)
            if is_collection:
                filter_header.set_filter_active({10} if selected_affiliations else set())
            elif row_count:
                table_height = min(500, table.horizontalHeader().height()
                                   + sum(table.rowHeight(index) for index in range(row_count)) + 4)
                table.setFixedHeight(table_height)
                dialog.resize(dialog.width(), min(620, table_height + 84))
            else:
                dialog.resize(720, 132)
            table.setUpdatesEnabled(True)
            fit_dialog()

        def refresh() -> None:
            nonlocal collection
            if switching:
                return
            if is_collection:
                signature = self._last_recalculate_signature
                if self._spell_collection_cache is None or self._spell_collection_cache[0] != signature:
                    self._spell_collection_cache = (signature, self.services.simulator.spell_collection(
                        self.current_weapon_panel, self.current_state))
                collection = self._spell_collection_cache[1]
                catalyst_choice.blockSignals(True)
                catalyst_choice.setCurrentIndex(catalyst_choice.findData(self.weapon.currentData()))
                catalyst_choice.blockSignals(False)
                title.setText(f"{caption} · {normalized(self.weapon.currentText())} · {self.upgrade_value.text()}")
                detail_upgrade.setText(self.upgrade_value.text())
                detail_minus.setEnabled(self.upgrade_minus.isEnabled())
                detail_plus.setEnabled(self.upgrade_plus.isEnabled())
            render()

        def switch_catalyst() -> None:
            nonlocal switching
            weapon_id = catalyst_choice.currentData()
            if weapon_id is None or weapon_id == self.weapon.currentData():
                return
            weapon = self.services.simulator.weapon_by_id[int(weapon_id)]
            switching = True
            try:
                self.weapon_category.setCurrentText(str(weapon["category"]))
                self.weapon.setCurrentIndex(self.weapon.findData(int(weapon_id)))
            finally:
                switching = False
            selected_affiliations.clear()
            refresh()

        def open_filter() -> None:
            popup = QFrame(dialog, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
            popup.setObjectName("affixPopup")
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.setFixedWidth(290)
            popup_layout = QVBoxLayout(popup)
            reset = filter_action("显示全部从属")
            popup_layout.addWidget(reset)
            boxes = []
            for name in sorted({name for entry in collection for name in (entry["affiliations"] or ["-"])}):
                box = SquareCheckBox(name)
                box.setChecked(name in selected_affiliations)
                popup_layout.addWidget(box)
                boxes.append((name, box))

            def apply_filter() -> None:
                selected_affiliations.clear()
                selected_affiliations.update(name for name, box in boxes if box.isChecked())
                render()

            def clear_filter() -> None:
                selected_affiliations.clear()
                render()
                popup.close()

            for _, box in boxes:
                box.toggled.connect(apply_filter)
            reset.clicked.connect(clear_filter)
            popup.adjustSize()
            point = filter_header.mapToGlobal(filter_header.section_rect(10).bottomLeft())
            available = dialog.screen().availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
            popup.move(point)
            popup.show()

        search.textChanged.connect(render)
        enemy_enabled.toggled.connect(render)
        catalyst_choice.currentIndexChanged.connect(switch_catalyst)
        filter_header.filterClicked.connect(open_filter)
        self.recalculated.connect(refresh)
        dialog.finished.connect(lambda: self.recalculated.disconnect(refresh))
        dialog.ensurePolished()
        layout.activate()
        refresh()
        layout.activate()
        dialog.exec()

    def _ingame_options(self) -> list[dict]:
        rows = [*(self.overview.get("tabs", {}).get("inside") or []),
                *(self.overview.get("tabs", {}).get("deep-inside") or [])]
        unique = {}
        for item in rows:
            if item.get("sourceTalismanId") is not None:
                continue  # 护符词条由两个装备槽提供，不能通过自由词条槽额外装备。
            unique[int(item["id"])] = {
                "id": int(item["id"]), "name": str(item["name"]),
                "category": str(item.get("category") or "其他"),
                "explanation": str(item.get("explanation") or ""),
                "icon": str(item.get("icon") or ""),
                "requiresHeld": bool(item.get("requiresHeld")),
                "stack": str(item.get("stack") or ""),
                "control": self.services.simulator.data["effectControls"].get(str(item["id"]), {}),
            }
        for talisman in self.services.simulator.data["talismans"]:
            unique[int(talisman["effectId"])] = {
                "id": int(talisman["effectId"]), "name": talisman["name"], "category": "护符",
                "sourceTalismanId": int(talisman["id"]), "explanation": talisman["description"],
                "icon": f"assets/game/item/talismans/MENU_ItemIcon_{talisman['iconId']:05d}.png",
            }
        unique.update(self.services.simulator.temporary_buffs)
        return [{"id": -1, "name": "清空", "category": "操作"}, *unique.values()]

    def add_ingame_row(self) -> None:
        if not self.overview:
            return
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        icon = AffixStackIcon()
        icon.changed.connect(lambda target=icon: self._trigger_changed(target))
        picker = AffixPicker(f"局内词条 {len(self.ingame_rows) + 1}",
                             icon_root=self.window_ref.root / "app" / "ui")
        picker.setObjectName("simAffixPicker")
        picker.set_options(self._ingame_options())
        picker.warning_path = str(self.window_ref.root / "app" / "ui" / "assets" / "warning.png")
        picker.disable_conflicts = True
        picker.tone_resolver = lambda candidate, owner=picker: self._buff_candidate_tone(owner, candidate)
        picker.setFixedHeight(36)
        runes = QSpinBox()
        runes.setObjectName("simRuneInput")
        runes.setRange(0, 10_000_000)
        runes.setSingleStep(10_000)
        runes.setPrefix("卢恩 ")
        runes.setFixedWidth(126)
        runes.hide()
        runes.valueChanged.connect(self.recalculate)
        picker.affixSelected.connect(lambda _, p=picker, i=icon, r=runes:
                                     self._ingame_picker_changed(p, i, r))
        remove = QPushButton("×")
        remove.setObjectName("miniRemove")
        remove.setFixedSize(36, 36)
        remove.clicked.connect(lambda: self._remove_ingame_row(host, picker))
        row.addWidget(icon)
        row.addWidget(picker, 1)
        row.addWidget(runes)
        row.addWidget(remove)
        self.ingame_host.addWidget(host)
        self.ingame_rows.append((host, picker, icon, runes))

    def _buff_candidate_tone(self, owner: AffixPicker, candidate: int) -> tuple[QColor, str]:
        buff = self.services.simulator.temporary_buffs.get(candidate)
        if buff is None:
            return QColor("#e8e8ed"), ""
        weapon_id = self.weapon.currentData()
        if weapon_id is not None:
            base_id = self.weapon_base_ids[int(weapon_id)]
            weapon = (self.services.simulator.weapon_by_id[base_id] if base_id == int(weapon_id)
                      else next(row for row in self.services.simulator.weapon_affinities(base_id) if row["id"] == int(weapon_id)))
            reason = self.services.simulator.temporary_buff_unavailable(candidate, weapon)
            if reason:
                return QColor("#ff8d9b"), reason
        selected = [int(picker.currentData()) for _, picker, _, _ in self.ingame_rows if picker is not owner]
        if candidate in selected:
            return QColor("#ff8d9b"), "相同增益重复，不可选择"
        groups = set(buff["conflictGroups"])
        for effect_id in selected:
            other = self.services.simulator.temporary_buffs.get(effect_id)
            if other and groups.intersection(other["conflictGroups"]):
                return QColor("#ff8d9b"), f"与{other['name']}不能共存"
        return QColor("#e8e8ed"), ""

    def _ingame_picker_changed(self, picker: AffixPicker, icon: AffixStackIcon,
                               runes: QSpinBox) -> None:
        option = next((item for item in picker.options
                       if int(item["id"]) == int(picker.currentData())), None)
        _, conflict = self._buff_candidate_tone(picker, int(picker.currentData()))
        if conflict:
            self.window_ref._show_toast(conflict, error=True)
            picker.set_current(-1, emit=False)
            option = None
        if option and option.get("sourceTalismanId") is not None:
            talisman_id = int(option["sourceTalismanId"])
            if not any(slot.currentData() == talisman_id for slot in self.talisman_slots):
                slot = next((slot for slot in self.talisman_slots if slot.currentData() is None), None)
                if slot is None:
                    self.window_ref._show_toast("两个护符槽均已装备，请先移除一个护符", error=True)
                else:
                    slot.setCurrentIndex(slot.findData(talisman_id))
            picker.set_current(-1, emit=False)
            option = None
        RelicSlotEditor._sync_picker_icon(
            picker, icon, stackable=bool(option and option.get("stack") == "可叠加"))
        runes.setVisible(int(picker.currentData()) == 8970030)
        self.recalculate()

    def _remove_ingame_row(self, host: QWidget, picker: AffixPicker) -> None:
        self.ingame_rows = [item for item in self.ingame_rows if item[0] is not host]
        self.ingame_host.removeWidget(host)
        host.hide()
        host.deleteLater()
        self.recalculate()

    def selected_effects(self) -> list[int]:
        effects = [effect for editor in self.relic_editors
                   for effect in editor.selected_ids()]
        if self.legendary_effect_id is not None:
            effects.append(self.legendary_effect_id)
        effects.extend(int(picker.currentData()) for _, picker, icon, _ in self.ingame_rows
                       if int(picker.currentData()) > 0 for _ in range(1 if icon.automatic else icon.layers))
        if self.services is not None:
            for picker, row in zip(self.talisman_slots, self.talisman_effect_rows):
                talisman = self.services.simulator.talisman_by_id.get(int(picker.currentData())) if picker.currentData() is not None else None
                if talisman is not None and int(talisman["effectId"]) not in effects:
                    effects.extend([int(talisman["effectId"])] * (
                        1 if row.icon.automatic else row.icon.layers + int(row.icon.base_stage)))
        return effects

    def _trigger_changed(self, icon: AffixStackIcon) -> None:
        if icon.layers:
            self.active_triggers.update(icon.triggers)
        else:
            self.active_triggers.difference_update(icon.triggers)
        self.recalculate()

    def recalculate(self) -> None:
        if self.services is None:
            return
        icons = [icon for editor in self.relic_editors for icon in editor.icons]
        icons.extend(icon for _, _, icon, _ in self.ingame_rows)
        icons.extend(row.icon for row in self.talisman_effect_rows)
        for icon in icons:
            if icon.combo_thresholds:
                icon.layers = sum(self.combo_value.value() >= threshold for threshold in icon.combo_thresholds)
                icon.update()
            if icon.triggers:
                icon.layers = int(bool(self.active_triggers.intersection(icon.triggers)))
                icon.update()
        hero_id = self.hero_picker.current_hero_id
        level = int(self.level.currentData() or 15)
        hero = next(item for item in self.overview["heroGrowth"]["heroes"] if int(item["heroId"]) == hero_id)
        transitions: list[str] = []
        rune_count = next((runes.value() for _, picker, _, runes in self.ingame_rows
                           if int(picker.currentData()) == 8970030), 0)
        effect_ids = self.selected_effects()
        hp_ratio = self.resource_bars["生命"].fraction
        enemy_signature = json.dumps(self.enemy_configuration.payload(), sort_keys=True)
        signature = (
            hero_id, level, tuple(transitions), self.prominence_id, tuple(effect_ids), rune_count,
            self.weapon.currentData(), self.upgrade_level, self.two_handed.isChecked(),
            self.skill_choice.currentData(), hp_ratio, enemy_signature,
        )
        if signature == self._last_recalculate_signature:
            return
        state = self.services.simulator.character_state(
            hero_id, level, transitions, effect_ids, rune_count,
            prominence_id=self.prominence_id,
            hp_ratio=hp_ratio,
        )
        icons = [(picker, icon) for editor in self.relic_editors
                 for picker, icon in zip(editor.pickers, editor.icons)]
        icons.extend((picker, icon) for _, picker, icon, _ in self.ingame_rows)
        for picker, icon in icons:
            if icon.automatic:
                rule = self.services.simulator.data["effectControls"][str(picker.currentData())]
                icon.layers = int(self.services.simulator.condition_active(rule, hp_ratio))
                icon.update()
        for row in self.talisman_effect_rows:
            if row.effect_id is not None and row.icon.automatic:
                rule = self.services.simulator.data["effectControls"][str(row.effect_id)]
                row.icon.layers = int(self.services.simulator.condition_active(rule, hp_ratio))
                row.icon.update()
        self.hero_identity.setText(str(hero["name"]))
        for name, label in self.stat_values.items():
            value = int(state["stats"][name])
            delta = int(state["delta"][name])
            label.setText(f"{value}" if not delta else f"{value}  ({delta:+d})")
        for name, bar in self.resource_bars.items():
            bar.set_value(int(state["resources"][name]), float(state["resourceRates"][name]))
        overrides = self.services.simulator.data.get("startSkillOverrides", {})
        skill_override = next((overrides[str(effect)] for effect in effect_ids
                               if str(effect) in overrides), None)
        if skill_override is not None and self.weapon_category.currentText() not in {"法杖", "圣印记"}:
            skill_index = self.skill_choice.findData(int(skill_override))
            self.skill_choice.setToolTip("出击武器改战技遗物已生效" if skill_index >= 0
                                         else "出击武器改战技遗物与所选武器或质变不适配")
            if skill_index >= 0 and skill_index != self.skill_choice.currentIndex():
                self.skill_choice.setCurrentIndex(skill_index)
                return
        else:
            self.skill_choice.setToolTip("")
        selected_weapon_id = self.weapon.currentData()
        if selected_weapon_id is None:
            self.panel_total.setText("—")
            return
        weapon_id = self.weapon_base_ids[int(selected_weapon_id)]
        affinity_id = int(selected_weapon_id) if int(selected_weapon_id) != weapon_id else None
        panel = self.services.simulator.weapon_panel(
            int(weapon_id), self.upgrade_level, state,
            affinity_id,
            self.two_handed.isChecked(),
        )
        self.current_weapon_panel = panel
        self.current_state = state
        self.weapon_basic_values["攻击属性"].setText(" / ".join(panel["attackAttributes"]) or "—")
        is_catalyst = panel["spellScaling"] is not None
        self.spell_detail.setVisible(is_catalyst)
        self._update_weapon_visuals(panel["weapon"], int(panel["upgrade"]), panel["statusEffects"])
        self.total_caption.setText("法术加成" if is_catalyst else "总面板")
        self.panel_total.setText(f"{panel['spellScaling']:.1f}" if is_catalyst else str(panel["total"]))
        for label in (self.total_caption, self.panel_total):
            label.setProperty("tooltipFactory", self._panel_effects_tooltip)
            label.setToolTip("生效面板加成")
        caveat = ("系别词条加成按各法术分别计入明细；不含敌方防御和触媒专属系别加成。"
                  if is_catalyst else "不含动作倍率、敌方防御、条件触发。")
        if any(effect in {7120000, 7120100, 7120200, 7120300} for effect in effect_ids):
            caveat += " 出击附加属性已按所选武器的品质档位计入；所选武器视为出击武器。"
        self.weapon_caveat.setText(caveat)
        for name, label in self.element_values.items():
            if name == "致命一击":
                label.setText(str(panel["critical"]))
                continue
            label.setText(str(panel["elements"][name]))
        for name, label in self.guard_values.items():
            value = float(panel["guard"][name])
            label.setText(str(round(value)) if name == "防御强度" else f"{value:.1f}")
        for name, label in self.scaling_values.items():
            value = float(panel["scalingValues"][name])
            grade = str(panel["scaling"][name])
            label.setText("—" if grade == "-" and abs(value) < 1e-9 else grade)
            label.setToolTip(f"{name}能力加成：{value:g}")
        self._last_recalculate_signature = (
            hero_id, level, tuple(transitions), self.prominence_id, tuple(effect_ids), rune_count,
            self.weapon.currentData(), self.upgrade_level, self.two_handed.isChecked(),
            self.skill_choice.currentData(), hp_ratio, enemy_signature,
        )
        self.recalculated.emit()


class SimulatorPage(BasePage):
    """The simulator's three columns need the full window width, so it has its own page."""

    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.addWidget(title_with_icon("模拟计算", "MENU_MAP_177.png", window.root, centered=True))
        panel = card()
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(4, 4, 4, 4)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        self.simulator_panel = SimulatorPanel(window)
        area.setWidget(self.simulator_panel)
        panel_layout.addWidget(area)
        layout.addWidget(panel, 1)
        CardShadow(panel)

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        self.simulator_panel.set_services(services, boot)
