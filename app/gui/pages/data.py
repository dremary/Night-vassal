from __future__ import annotations

import math
import html
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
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
    QSizePolicy,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.gui.delegates import FilterHeader, SimpleTableModel, sortable_table, TagCellDelegate
from app.gui.pages.map import (
    CAMP_CONTENT_KINDS,
    CHURCH_KINDS,
    FORGE_KINDS,
    format_raid_label,
    FORTRESS_KINDS,
    HOLLOW_CITY_FILTER_NAMES,
    HOLLOW_LOWER_CITY_KINDS,
    HOLLOW_UPPER_CITY_KINDS,
    MAGE_TOWER_KINDS,
    map_attribute_icon_name,
    map_surface_icon_name,
    MapPage,
    MARSH_KINDS,
    raid_event_sort_key,
    RED_FIELD_BOSS_KINDS,
    RUIN_KINDS,
    VILLAGE_KINDS,
    WHITE_FIELD_BOSS_KINDS,
)
from app.gui.widgets import (
    _ToolPopupGuard,
    BasePage,
    card,
    CardShadow,
    configure_table,
    filter_action,
    heading,
    layered_pixmap,
    SimulatorTooltips,
    SquareCheckBox,
    StableComboBox,
    SwitchButton,
    title_with_icon,
    VerticalTabs,
    weapon_slot_pixmap,
)
from app.services import AppServices

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class _MapAdvancedRuleRow(QFrame):
    """One landmark rule line inside the advanced map filter panel."""

    def __init__(self):
        super().__init__()
        self.setObjectName("advancedRuleRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(6)

        self.family = StableComboBox()
        self.family.setObjectName("advancedRuleCombo")
        self.family.setMinimumWidth(150)
        self.family.setMaxVisibleItems(6)
        layout.addWidget(self.family)

        self.value = StableComboBox()
        self.value.setObjectName("advancedRuleCombo")
        self.value.setMinimumWidth(190)
        self.value.setMaxVisibleItems(14)
        layout.addWidget(self.value, 1)

        self.roof_tag = QLabel("楼顶")
        self.roof_tag.setObjectName("advancedRuleTag")
        self.roof = StableComboBox()
        self.roof.setObjectName("advancedRuleCombo")
        self.roof.setMinimumWidth(166)
        self.roof.setMaxVisibleItems(12)
        layout.addWidget(self.roof_tag)
        layout.addWidget(self.roof)

        self.cellar_tag = QLabel("地下室")
        self.cellar_tag.setObjectName("advancedRuleTag")
        self.cellar = StableComboBox()
        self.cellar.setObjectName("advancedRuleCombo")
        self.cellar.setMinimumWidth(166)
        self.cellar.setMaxVisibleItems(12)
        layout.addWidget(self.cellar_tag)
        layout.addWidget(self.cellar)
        self.set_castle_visible(False)

        self.exists = StableComboBox()
        self.exists.setObjectName("advancedRuleCombo")
        self.exists.setMinimumWidth(96)
        self.exists.addItem("存在", True)
        self.exists.addItem("不存在", False)
        layout.addWidget(self.exists)

        self.remove = QPushButton("×")
        self.remove.setObjectName("advancedRemove")
        self.remove.setToolTip("删除这条规则")
        self.remove.setFixedSize(28, 28)
        layout.addWidget(self.remove)

    def set_castle_visible(self, visible: bool) -> None:
        for widget in (self.roof_tag, self.roof, self.cellar_tag, self.cellar):
            widget.setVisible(visible)


class _MapAtlasAdvancedFilter(QFrame):
    """Floating panel for landmark based map-seed filtering.

    Ordinary column filters are mirrored as chips in the top row and keep the
    same state as the main table.  Landmark rules below them only change the
    result table inside this panel, so advanced results never mix with the
    ordinary table view.
    """

    FAMILY_ICONS = {
        "merchant": "MENU_MenuIcon_42024.png",
        "camp": "MENU_MenuIcon_42009.png",
        "white": "MENU_MenuIcon_42015.png",
        "red": "MENU_MenuIcon_42027.png",
        "castle": "MENU_MenuIcon_42010.png",
        "ruins": "MENU_MenuIcon_42002.png",
        "church": "MENU_MenuIcon_42023.png",
        "fort": "MENU_MenuIcon_42006.png",
        "village": "MENU_MenuIcon_42003.png",
        "forge": "MENU_MenuIcon_42048.png",
        "marsh": "MENU_MenuIcon_42047.png",
        "mageTower": "MENU_MenuIcon_42005.png",
        "hollowUpperCity": "MENU_MenuIcon_42045.png",
        "hollowLowerCity": "MENU_MenuIcon_42044.png",
        "tower": "MENU_MenuIcon_42043.png",
    }
    FAMILY_ORDER = (
        ("merchant", "持秤商人"),
        ("camp", "营地"),
        ("white", "野外白名"),
        ("red", "野外红名"),
        ("castle", "主城"),
        ("ruins", "遗迹"),
        ("church", "教堂"),
        ("fort", "要塞"),
        ("forge", "锻造村"),
        ("marsh", "湖沼"),
        ("village", "村庄"),
        ("mageTower", "魔法师塔"),
        ("hollowUpperCity", "大空洞上城"),
        ("hollowLowerCity", "大空洞下城"),
        ("tower", "神授塔BOSS"),
    )
    CITY_ORDER = ("熔炉城", "失乡城", "山妖城")
    ANY_CASTLE = "任意主城"
    RESULT_HEADERS = ("地图编号", "地形", "夜间BOSS-初始日", "夜间BOSS-中间日", "突袭事件", "夜王")
    CHIP_LABELS = {
        1: "地形", 2: "初始日BOSS", 3: "中间日BOSS",
        4: "突袭事件", 5: "夜王",
    }

    def __init__(self, page: "DataPage"):
        super().__init__(page)
        self._page = page
        self.setObjectName("advancedPopup")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(900, 660)
        self._rows: list[_MapAdvancedRuleRow] = []
        self._matched: list[dict] = []
        self._catalog_ready = False
        self._result_filters: dict[int, set[object]] = {}
        self._result_filter_popup: QFrame | None = None
        self._result_filter_section = -1
        self._family_items: dict[str, list[tuple[int, str]]] = {}
        self._castle_names: dict[int, dict[str, str]] = {}
        self._landmark_names: dict[int, dict[str, set[str]]] = {}
        self._roof_by_city: dict[str, dict[int, str]] = {}
        self._cellar_by_city: dict[str, dict[int, str]] = {}
        self._roof_any: dict[int, str] = {}
        self._cellar_any: dict[int, str] = {}
        self._icon_root = self._page.window_ref.root / "app" / "ui" / "assets" / "game" / "map"
        self._build_ui()
        self._install_close_filters(self)
        self.hide()

    # ---------------------------------------------------------------- UI ----
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 11)
        root.setSpacing(9)

        header = QHBoxLayout()
        header.setSpacing(10)
        icon = QLabel()
        icon.setFixedSize(38, 38)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(self._icon_root / "MENU_MenuIcon_42010.png"))
        if not pixmap.isNull():
            icon.setPixmap(pixmap.scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        header.addWidget(icon)
        title_box = QWidget()
        title_layout = QVBoxLayout(title_box)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(1)
        title = QLabel("地图高级筛选")
        title.setObjectName("advancedTitle")
        hint = QLabel("组合持秤商人、营地、野外敌人、DLC 地标与神授塔等条件筛选地图种子。")
        hint.setObjectName("advancedHint")
        title_layout.addWidget(title)
        title_layout.addWidget(hint)
        header.addWidget(title_box, 1)
        clear_all = QPushButton("清空规则")
        clear_all.setObjectName("advancedClear")
        clear_all.setToolTip("删除全部高级规则(列头普通筛选保持不动)")
        clear_all.clicked.connect(self.clear_rules)
        header.addWidget(clear_all)
        close_button = QPushButton("×")
        close_button.setObjectName("mapPopupClose")
        close_button.setFixedSize(30, 30)
        close_button.setToolTip("关闭(右键也可关闭)")
        close_button.clicked.connect(self.hide)
        header.addWidget(close_button)
        root.addLayout(header)

        # 高级规则：只保留一条居左的标题行 + 紧凑加号，规则行本身不再套卡片。
        rules_head = QHBoxLayout()
        rules_head.setSpacing(7)
        rules_caption = QLabel("高级规则")
        rules_caption.setObjectName("advancedRulesTitle")
        rules_head.addWidget(rules_caption)
        add_button = QPushButton("＋")
        add_button.setObjectName("advancedAddCompact")
        add_button.setToolTip("新增一条高级规则")
        add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        add_button.clicked.connect(lambda: self.add_rule())
        rules_head.addWidget(add_button)
        rule_hint = QLabel("多条同时满足 · 右键 / Esc 关闭")
        rule_hint.setObjectName("advancedHint")
        rules_head.addWidget(rule_hint)
        rules_head.addStretch(1)
        root.addLayout(rules_head)

        self._rules_scroll = QScrollArea()
        self._rules_scroll.setWidgetResizable(True)
        self._rules_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._rules_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._rules_scroll.setMinimumHeight(108)
        self._rules_scroll.setMaximumHeight(212)
        host = QWidget()
        self._rules_layout = QVBoxLayout(host)
        self._rules_layout.setContentsMargins(0, 0, 0, 0)
        self._rules_layout.setSpacing(2)
        self._rules_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._rules_layout.addStretch(1)
        self._rules_scroll.setWidget(host)
        root.addWidget(self._rules_scroll)

        divider = QFrame()
        divider.setObjectName("advancedDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        results_head = QHBoxLayout()
        results_caption = QLabel("命中结果")
        results_caption.setObjectName("advancedSectionTitle")
        results_head.addWidget(results_caption)
        self._count_pill = QLabel("0 张")
        self._count_pill.setObjectName("advancedCountPill")
        self._count_pill.setProperty("tone", "muted")
        results_head.addWidget(self._count_pill)
        isolated_hint = QLabel("列头普通筛选 · 双击行打开整图")
        isolated_hint.setObjectName("advancedHint")
        results_head.addWidget(isolated_hint)
        results_head.addStretch(1)
        root.addLayout(results_head)

        self._result_stack = QStackedWidget()
        placeholder_host = QWidget()
        placeholder_layout = QVBoxLayout(placeholder_host)
        placeholder_layout.setContentsMargins(8, 8, 8, 8)
        self._result_placeholder = QLabel("没有符合条件的地图。\n可以放宽高级规则或列头普通筛选。")
        self._result_placeholder.setObjectName("emptyState")
        self._result_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._result_placeholder.setMinimumHeight(126)
        placeholder_layout.addWidget(self._result_placeholder)
        self._result_stack.addWidget(placeholder_host)

        self._result_model = SimpleTableModel(list(self.RESULT_HEADERS))
        self._result_view = QTableView()
        self._result_view.setObjectName("advancedResultTable")
        self._result_header = FilterHeader(self._result_view)
        self._result_header.square_badge = True
        self._result_view.setHorizontalHeader(self._result_header)
        self._result_header.filterSectionClicked.connect(self._open_result_column_popup)
        self._result_proxy = sortable_table(self._result_view, self._result_model, self._page.window_ref.notify)
        configure_table(self._result_view)
        result_header = self._result_view.horizontalHeader()
        result_header.setStretchLastSection(False)
        result_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._result_view.setColumnWidth(0, 84)
        for column in range(1, 6):
            result_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self._result_view.doubleClicked.connect(self._open_result_preview)
        self._result_view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self._result_view.verticalHeader().setDefaultSectionSize(28)
        self._result_view.setMinimumHeight(120)
        self._result_stack.addWidget(self._result_view)
        root.addWidget(self._result_stack, 1)

        footer = QLabel("普通筛选规则独立存在于此结果列表；修改高级规则不会清掉列头里已选的普通条件。")
        footer.setObjectName("advancedHint")
        root.addWidget(footer)

    # -------------------------------------------------------- dismissal ----
    def _install_close_filters(self, widget: QWidget) -> None:
        widget.installEventFilter(self)
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.RightButton:
            self.hide()
            return True
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.hide()
            return True
        return False

    def hideEvent(self, event) -> None:
        if self._result_filter_popup is not None and self._result_filter_popup.isVisible():
            self._result_filter_popup.close()
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        rules_scroll = getattr(self, "_rules_scroll", None)
        if rules_scroll is not None:
            rules_height = max(220, min(340, self.height() // 2 - 100))
            rules_scroll.setFixedHeight(rules_height)

    # --------------------------------------------------------- opening ----
    def toggle_open(self) -> None:
        if not self._ensure_catalog():
            return
        if self.isVisible():
            self.hide()
            return
        window_geometry = self._page.window_ref.frameGeometry()
        screen = QApplication.screenAt(window_geometry.center()) or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else window_geometry
        width = min(1180, available.width() - 24)
        height = min(820, available.height() - 24)
        self.resize(max(self.minimumWidth(), width), max(self.minimumHeight(), height))
        x = round(window_geometry.center().x() - self.width() / 2)
        y = round(window_geometry.top() + (window_geometry.height() - self.height()) / 2)
        x = max(available.left() + 6, min(x, available.right() - self.width() - 6))
        y = max(available.top() + 6, min(y, available.bottom() - self.height() - 6))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.refresh_state()

    def reset_catalog(self) -> None:
        self._catalog_ready = False

    # -------------------------------------------------------- catalog ----
    def _ensure_catalog(self) -> bool:
        if self._catalog_ready:
            return True
        analyzer = self._page._map_analyzer
        if analyzer is None:
            return False
        rows = analyzer.browse_seeds()
        seen: dict[str, dict[str, int]] = {code: {} for code, _label in self.FAMILY_ORDER}
        roof_by_city: dict[str, dict[int, str]] = {}
        cellar_by_city: dict[str, dict[int, str]] = {}
        roof_any: dict[int, str] = {}
        cellar_any: dict[int, str] = {}
        castle_names: dict[int, dict[str, str]] = {}
        landmark_names: dict[int, dict[str, set[str]]] = {}
        roof_names_by_city: dict[str, dict[str, int]] = {}
        cellar_names_by_city: dict[str, dict[str, int]] = {}

        def remember(family: str, pid: int, name: str, kind: int) -> None:
            if not name:
                return
            landmark_names.setdefault(pid, {}).setdefault(family, set()).add(name)
            store = seen.setdefault(family, {})
            if name not in store or kind < store[name]:
                store[name] = kind

        def landmark_family(kind: int) -> str:
            if kind == 49400:
                return "merchant"
            if kind in FORTRESS_KINDS:
                return "fort"
            if kind in RUIN_KINDS:
                return "ruins"
            if kind in CHURCH_KINDS:
                return "church"
            if kind in MARSH_KINDS:
                return "marsh"
            if kind in FORGE_KINDS:
                return "forge"
            if kind in VILLAGE_KINDS:
                return "village"
            if kind in MAGE_TOWER_KINDS:
                return "mageTower"
            if kind in HOLLOW_UPPER_CITY_KINDS:
                return "hollowUpperCity"
            if kind in HOLLOW_LOWER_CITY_KINDS:
                return "hollowLowerCity"
            if kind in CAMP_CONTENT_KINDS:
                return "camp"
            return ""

        for seed in rows:
            pid = int(seed["id"])
            for kind in analyzer.pattern_constructs.get(pid, {}).values():
                family = landmark_family(kind)
                if family:
                    name = "魔法师塔" if family == "mageTower" else analyzer.names.get(str(kind), "")
                    if kind in HOLLOW_CITY_FILTER_NAMES:
                        name = HOLLOW_CITY_FILTER_NAMES[kind]
                    remember(family, pid, name, kind)
            for detail in analyzer.pattern_details.get(pid, []):
                category = str(detail.get("category") or "")
                kind = int(detail.get("id") or 0)
                name = str(detail.get("name") or "")
                if category == "fieldBoss":
                    if kind in RED_FIELD_BOSS_KINDS:
                        remember("red", pid, name, kind)
                    elif kind in WHITE_FIELD_BOSS_KINDS:
                        remember("white", pid, name, kind)
                elif category == "castle":
                    info = self._parse_castle(detail)
                    if info:
                        castle_names[pid] = info
                        bucket = roof_names_by_city.setdefault(info["city"], {})
                        bucket[info["roof"]] = bucket.get(info["roof"], 0) + 1
                        bucket = cellar_names_by_city.setdefault(info["city"], {})
                        bucket[info["cellar"]] = bucket.get(info["cellar"], 0) + 1
                elif category == "tower":
                    for boss in detail.get("bosses", []):
                        remember("tower", pid, str(boss["name"]), int(boss["id"]))
                else:
                    family = landmark_family(kind)
                    if family:
                        if family == "mageTower":
                            kind, name = (51100 if kind >= 51100 else 40000), "魔法师塔"
                        if kind in HOLLOW_CITY_FILTER_NAMES:
                            name = HOLLOW_CITY_FILTER_NAMES[kind]
                        remember(family, pid, name, kind)

        def kind_for(name: str) -> int:
            kind = seen.get("red", {}).get(name) or seen.get("white", {}).get(name)
            if kind is not None:
                return kind
            return 0

        for city, names in roof_names_by_city.items():
            for name in names:
                kind = kind_for(name)
                roof_by_city.setdefault(city, {})[kind] = name
                roof_any.setdefault(kind, name)
        for city, names in cellar_names_by_city.items():
            for name in names:
                kind = kind_for(name)
                cellar_by_city.setdefault(city, {})[kind] = name
                cellar_any.setdefault(kind, name)

        self._family_items = {
            code: sorted(((kind, name) for name, kind in store.items()), key=lambda x: (x[0], x[1]))
            for code, store in seen.items() if code != "castle" and store
        }
        self._castle_names = castle_names
        self._landmark_names = landmark_names
        self._roof_by_city = roof_by_city
        self._cellar_by_city = cellar_by_city
        self._roof_any = roof_any
        self._cellar_any = cellar_any
        self._catalog_ready = True
        return True

    @staticmethod
    def _parse_castle(detail: dict) -> dict | None:
        lines = str(detail.get("name") or "").splitlines()
        if not lines:
            return None
        city, roof, cellar = "", "", ""
        for line in lines:
            line = line.strip()
            if line.startswith("楼顶："):
                roof = line[len("楼顶："):].strip()
            elif line.startswith("下水道："):
                cellar = line[len("下水道："):].strip()
            elif line:
                city = line
        if not city or not roof or not cellar:
            return None
        return {"city": city, "roof": roof, "cellar": cellar}

    def _icon(self, file_name: str) -> QIcon:
        if not file_name:
            return QIcon()
        return QIcon(str(self._icon_root / file_name))

    def _occupant_icon(self, name: str) -> QIcon:
        for family, icon in (("red", "MENU_MenuIcon_42027.png"),
                             ("white", "MENU_MenuIcon_42015.png")):
            if any(candidate == name for _kind, candidate in self._family_items.get(family, ())):
                return self._icon(icon)
        return QIcon()

    # ------------------------------------------------------ rule editor ----
    def add_rule(self) -> None:
        if not self._ensure_catalog() or len(self._rows) >= 24:
            return
        row = _MapAdvancedRuleRow()
        for family, label in self.FAMILY_ORDER:
            row.family.addItem(self._icon(self.FAMILY_ICONS[family]), label, family)
        row.family.currentIndexChanged.connect(lambda _index, r=row: self._family_changed(r))
        row.value.currentIndexChanged.connect(lambda _index, r=row: self._rule_changed(r))
        row.roof.currentIndexChanged.connect(lambda _index, r=row: self._rule_changed(r))
        row.cellar.currentIndexChanged.connect(lambda _index, r=row: self._rule_changed(r))
        row.exists.currentIndexChanged.connect(lambda _index, r=row: self._rule_changed(r))
        row.remove.clicked.connect(lambda _checked=False, r=row: self.remove_rule(r))
        self._rows.append(row)
        self._rules_layout.insertWidget(self._rules_layout.count() - 1, row)
        self._install_close_filters(row)
        self._fill_value_options(row, str(row.family.currentData() or "camp"))
        self.refresh_state()

    def remove_rule(self, row: _MapAdvancedRuleRow) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self._rules_layout.removeWidget(row)
        row.deleteLater()
        self.refresh_state()

    def clear_rules(self) -> None:
        rows = list(self._rows)
        self._rows.clear()
        for row in rows:
            self._rules_layout.removeWidget(row)
            row.deleteLater()
        self.refresh_state()

    def _family_changed(self, row: _MapAdvancedRuleRow) -> None:
        family = str(row.family.currentData() or "")
        row.set_castle_visible(family == "castle")
        self._fill_value_options(row, family)
        self.refresh_state()

    def _fill_value_options(self, row: _MapAdvancedRuleRow, family: str) -> None:
        row.value.blockSignals(True)
        row.value.clear()
        if family == "castle":
            row.value.addItem(self._icon("MENU_MenuIcon_42010.png"), self.ANY_CASTLE, self.ANY_CASTLE)
            for city in self.CITY_ORDER:
                row.value.addItem(self._icon("MENU_MenuIcon_42010.png"), city, city)
            row.value.setCurrentIndex(0)
            self._fill_occupants(row, self.ANY_CASTLE)
        else:
            items = self._family_items.get(family, [])
            labels = dict(self.FAMILY_ORDER)
            placeholder = f"选择{labels.get(family, '对象')}"
            if len(items) != 1:
                row.value.addItem(self._icon(self.FAMILY_ICONS.get(family, "")), placeholder, None)
            for kind, name in items:
                row.value.addItem(self._icon(self.FAMILY_ICONS.get(family, "")), name, kind)
            row.value.setCurrentIndex(0)
        row.value.setVisible(row.value.count() != 1)
        row.value.blockSignals(False)

    def _fill_occupants(self, row: _MapAdvancedRuleRow, city: str) -> None:
        if city == self.ANY_CASTLE:
            roof_map, cellar_map = self._roof_any, self._cellar_any
        else:
            roof_map = self._roof_by_city.get(city, self._roof_any)
            cellar_map = self._cellar_by_city.get(city, self._cellar_any)
        for combo, mapping in ((row.roof, roof_map), (row.cellar, cellar_map)):
            combo.blockSignals(True)
            previous = combo.currentData()
            combo.clear()
            combo.addItem("不限", "")
            for kind in sorted(mapping):
                name = mapping[kind]
                combo.addItem(self._occupant_icon(name), name, name)
            index = combo.findData(previous)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)

    def _rule_changed(self, row: _MapAdvancedRuleRow) -> None:
        if row.family.currentData() == "castle" and self.sender() is row.value:
            self._fill_occupants(row, str(row.value.currentData() or self.ANY_CASTLE))
        self.refresh_state()

    def _rules_specs(self) -> list[dict]:
        specs = []
        for row in self._rows:
            family = row.family.currentData()
            if family == "castle":
                pass
            elif family not in self._family_items:
                continue
            value = row.value.currentData()
            if value is None or value == "":
                continue
            if family == "castle":
                spec = {
                    "family": "castle",
                    "value": str(value),
                    "roof": str(row.roof.currentData() or ""),
                    "cellar": str(row.cellar.currentData() or ""),
                    "exists": bool(row.exists.currentData()),
                }
            else:
                spec = {
                    "family": family,
                    "value": str(row.value.currentText()),
                    "roof": "",
                    "cellar": "",
                    "exists": bool(row.exists.currentData()),
                }
            specs.append(spec)
        return specs

    # ------------------------------------------------------ state sync ----
    def refresh_state(self) -> None:
        if not self.isVisible():
            return
        self._sync_result_header()
        self._recompute_results()

    def _sync_result_header(self) -> None:
        header = self._result_header
        header.set_filter_sections({1, 2, 3, 4, 5})
        header.set_filter_section(-1)
        active = {column for column, values in self._result_filters.items() if values}
        header.set_filter_active(active)
        header.set_map_style(True)
        header.viewport().update()

    def _recompute_results(self) -> None:
        rules = self._rules_specs()
        analyzer = self._page._map_analyzer
        pool = self._page._map_pool()
        base = [seed for seed in pool if self._ordinary_filter_matches(seed)]
        self._matched = [
            seed for seed in base
            if all(self._spec_matches(seed, spec) for spec in rules)
        ]
        rows = []
        for seed in self._matched:
            rows.append([
                str(seed["id"]),
                analyzer.TERRAIN_NAMES.get(seed["terrain"], str(seed["terrain"])),
                analyzer.names.get(seed["day1Boss"], f"#{seed['day1Boss']}"),
                analyzer.names.get(seed["day2Boss"], f"#{seed['day2Boss']}"),
                format_raid_label(seed["raid"]) or "—",
                analyzer.NIGHTLORD_NAMES.get(seed["nightLord"], str(seed["nightLord"])),
            ])
        self._result_model.set_data(list(self.RESULT_HEADERS), rows, centered=True)
        if rows:
            self._result_stack.setCurrentIndex(1)
            self._count_pill.setText(f"{len(rows)} 张")
            self._count_pill.setProperty("tone", "ok" if rules else "muted")
            self._repolish(self._count_pill)
        else:
            self._result_stack.setCurrentIndex(0)
            if rules or self._result_filters:
                self._result_placeholder.setText(
                    "没有符合条件的地图。\n可以放宽列头普通筛选，或删除 / 修改高级规则。")
            else:
                self._result_placeholder.setText("地图种子库为空，暂时没有可显示的内容。")
            self._count_pill.setText("0 张")
            self._count_pill.setProperty("tone", "muted")
            self._repolish(self._count_pill)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)

    def _spec_matches(self, seed: dict, spec: dict) -> bool:
        pid = int(seed["id"])
        exists = bool(spec["exists"])
        if spec["family"] == "castle":
            castle = self._castle_names.get(pid)
            if castle is None:
                found = False
            else:
                found = (spec["value"] == self.ANY_CASTLE or castle["city"] == spec["value"])
                if found and spec["roof"]:
                    found = castle["roof"] == spec["roof"]
                if found and spec["cellar"]:
                    found = castle["cellar"] == spec["cellar"]
        else:
            found = spec["value"] in self._landmark_names.get(pid, {}).get(spec["family"], set())
        return found if exists else not found

    # ---------------------------------------------------------- results ----
    def _ordinary_filter_matches(self, seed: dict) -> bool:
        for column, values in self._result_filters.items():
            if not values:
                continue
            if not any(self._page._seed_matches_filter(seed, column, value) for value in values):
                return False
        return True

    def _result_rows_without_section(self, section: int) -> list[dict]:
        rows = self._page._map_pool()
        rules = self._rules_specs()
        for column, values in self._result_filters.items():
            if column == section or not values:
                continue
            rows = [seed for seed in rows
                    if any(self._page._seed_matches_filter(seed, column, value) for value in values)]
        if rules:
            rows = [seed for seed in rows if all(self._spec_matches(seed, spec) for spec in rules)]
        return rows

    def _result_candidates(self, section: int) -> list[tuple[object, str]]:
        analyzer = self._page._map_analyzer
        rows = self._result_rows_without_section(section)
        candidates: list[tuple[object, str]] = []
        if section == 1:
            for terrain in sorted({row["terrain"] for row in rows}):
                candidates.append((terrain, analyzer.TERRAIN_NAMES.get(terrain, str(terrain))))
        elif section in (2, 3):
            boss_names: dict[str, str] = {}
            for row in rows:
                boss_id = row["day1Boss"] if section == 2 else row["day2Boss"]
                boss_names[analyzer.names.get(boss_id, f"#{boss_id}")] = boss_id
            for name in sorted(boss_names):
                candidates.append((boss_names[name], name))
        elif section == 4:
            raid_values = sorted(
                {row["raid"] for row in rows if row["raid"]},
                key=raid_event_sort_key,
            )
            for raid in raid_values:
                candidates.append((raid, format_raid_label(raid)))
        elif section == 5:
            for lord in sorted({row["nightLord"] for row in rows}):
                candidates.append((lord, analyzer.NIGHTLORD_NAMES.get(lord, str(lord))))
        return candidates

    def _open_result_column_popup(self, section: int) -> None:
        if section not in {1, 2, 3, 4, 5}:
            return
        if self._result_filter_popup is not None and self._result_filter_popup.isVisible():
            same_section = self._result_filter_section == section
            self._result_filter_popup.close()
            if same_section:
                return
        self._result_filter_section = section
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("advancedColumnPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.destroyed.connect(self._on_result_filter_popup_destroyed)
        popup.setFixedWidth(340)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel(self.CHIP_LABELS.get(section, "筛选"))
        title.setObjectName("heading")
        head.addWidget(title)
        head.addStretch(1)
        select_all = filter_action("全选")
        invert = filter_action("反选")
        head.addWidget(select_all)
        head.addWidget(invert)
        layout.addLayout(head)

        values = self._result_candidates(section)
        entries: list[tuple[object, SquareCheckBox]] = []
        if not values:
            empty = QLabel("没有可筛选的条目")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(60)
            layout.addWidget(empty)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            host = QWidget()
            host_layout = QVBoxLayout(host)
            host_layout.setContentsMargins(0, 0, 0, 0)
            host_layout.setSpacing(3)
            host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            scroll.setWidget(host)
            layout.addWidget(scroll, 1)
            active_set = set(self._result_filters.get(section) or ())
            for value, name in values:
                box = SquareCheckBox(name)
                box.setChecked(value in active_set)
                host_layout.addWidget(box)
                entries.append((value, box))

            def refresh() -> None:
                selected = {value for value, box in entries if box.isChecked()}
                all_values = {value for value, _ in entries}
                if selected == all_values:
                    selected = set()
                if selected:
                    self._result_filters[section] = selected
                else:
                    self._result_filters.pop(section, None)
                self.refresh_state()

            for _, box in entries:
                box.toggled.connect(refresh)

            def set_all(checked: bool) -> None:
                for _, box in entries:
                    box.blockSignals(True)
                    box.setChecked(checked)
                    box.blockSignals(False)
                refresh()

            def invert_all() -> None:
                for _, box in entries:
                    box.blockSignals(True)
                    box.setChecked(not box.isChecked())
                    box.blockSignals(False)
                refresh()

            select_all.clicked.connect(lambda: set_all(True))
            invert.clicked.connect(invert_all)
        rect = self._result_header.section_rect(section)
        point = self._result_header.mapToGlobal(rect.bottomLeft())
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        self._result_filter_popup = popup
        _ToolPopupGuard(popup)
        popup.show()
        popup.raise_()

    def _on_result_filter_popup_destroyed(self) -> None:
        self._result_filter_popup = None

    def _open_result_preview(self, index: QModelIndex) -> None:
        if not index.isValid() or self._page._map_analyzer is None:
            return
        # The preview steps through the seeds in the order the table shows them.
        proxy = self._result_proxy
        seeds = [self._matched[proxy.mapToSource(proxy.index(row, 0)).row()] for row in range(proxy.rowCount())]
        self._page.window_ref.show_map_preview([int(seed["id"]) for seed in seeds], index.row())


class MerchantItemCard(QFrame):
    """Game rarity slot and price, with a concise immediate description."""

    def __init__(self, root: Path, entry: dict, item: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("merchantItem")
        self.setFixedSize(96, 112)
        self.setMouseTracking(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        slot = QLabel(self)
        slot.setObjectName("merchantSlot")
        slot.setFixedSize(94, 90)
        slot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        slot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        folder = {"goods": "goods", "talisman": "talismans", "weapon": "weapons"}[item["kind"]]
        icon_path = root / "app/ui/assets/game/item" / folder / f"MENU_ItemIcon_{item['iconId']:05d}.png"
        frame_path = root / "app/ui/assets/game/simulator/MENU_In_bg_09.png"
        pixmap = weapon_slot_pixmap(str(frame_path), str(icon_path), int(item["rarity"]), 90)
        if not pixmap.isNull():
            slot.setPixmap(pixmap)
        if entry["limit"] > 0:
            amount = QLabel(str(entry["limit"]), slot)
            amount.setObjectName("merchantAmount")
            amount.setGeometry(51, 61, 27, 22)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amount.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(slot)
        price = QLabel(f"{entry['price']:,} 卢恩", self)
        price.setObjectName("merchantPrice")
        price.setAlignment(Qt.AlignmentFlag.AlignCenter)
        price.setFixedHeight(22)
        price.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(price)
        self.setProperty("richTooltip", True)
        self.setToolTip(self._description(root, item))

    @staticmethod
    def _description(root: Path, item: dict) -> str:
        def icon_html(path: Path) -> str:
            return (f'<img src="{html.escape(path.resolve().as_uri(), quote=True)}" '
                    'width="23" height="23">')

        rows: list[str] = []
        if item["kind"] == "weapon":
            for spell in item.get("spells", []):
                folder = "sorceries" if spell["kind"] == "魔法" else "incantations"
                spell_path = root / "app/ui/assets/game/item" / folder / f"MENU_ItemIcon_{spell['iconId']:05d}.png"
                rows.append(f"<tr><td>{icon_html(spell_path)}</td><td>{html.escape(spell['name'])}</td></tr>")
            if item.get("skill") and item.get("skillIconId", -1) >= 0:
                skill_path = root / "app/ui/assets/game/item/skills" / f"MENU_ItemIcon_{item['skillIconId']:05d}.png"
                rows.append(f"<tr><td>{icon_html(skill_path)}</td><td>战技：{html.escape(item['skill'])}</td></tr>")
            for affix in item["affixes"]:
                affix_path = root / "app/ui/assets/affix-icons" / f"{affix['iconId']}.png"
                rows.append(f"<tr><td>{icon_html(affix_path)}</td><td>{html.escape(affix['name'])}</td></tr>")
        elif item["kind"] == "talisman":
            talisman_path = root / "app/ui/assets/game/item/talismans" / f"MENU_ItemIcon_{item['iconId']:05d}.png"
            rows.append(f"<tr><td>{icon_html(talisman_path)}</td><td>{html.escape(item['description'])}</td></tr>")
        else:
            rows.append(f"<tr><td colspan=\"2\">{html.escape(item['description'])}</td></tr>")
        return (f'<b>{html.escape(item["name"])}</b><br>'
                '<table cellspacing="3" cellpadding="1">' + "".join(rows) + "</table>")


class MerchantBazaarPanel(QWidget):
    """All merchants sharing one run's shop sequence."""

    def __init__(self, window: "NativeWindow"):
        super().__init__()
        self.window_ref = window
        self.catalog = None
        self._instant_tooltips = SimulatorTooltips(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(9)
        title_row.addStretch(1)
        title_icon = QLabel()
        title_icon.setFixedSize(37, 37)
        title_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_path = window.root / "app/ui/assets/game/map/MENU_MAP_42049_079.png"
        title_icon.setPixmap(QPixmap(str(icon_path)).scaled(
            36, 36, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))
        title_row.addWidget(title_icon)
        title_label = QLabel("商人百货")
        title_label.setObjectName("merchantTitle")
        title_row.addWidget(title_label)
        title_row.addStretch(1)
        outer.addLayout(title_row)
        controls = QHBoxLayout()
        controls.setSpacing(10)
        controls.addStretch(1)
        controls.addWidget(QLabel("售卖序列"))
        self.sequence = StableComboBox()
        for index in range(21):
            self.sequence.addItem(f"第 {index + 1:02d} 组", index)
        self.sequence.setFixedWidth(112)
        self.sequence.currentIndexChanged.connect(self.render)
        controls.addWidget(self.sequence)
        controls.addSpacing(8)
        controls.addWidget(QLabel("深夜模式"))
        self.deep_toggle = SwitchButton()
        self.deep_toggle.toggled.connect(self.render)
        controls.addWidget(self.deep_toggle)
        outer.addLayout(controls)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(4, 4, 8, 8)
        self.body_layout.setSpacing(14)
        scroll.setWidget(self.body)
        outer.addWidget(scroll, 1)

    def set_catalog(self, catalog) -> None:
        self.catalog = catalog
        self.render()

    def _section(self, title: str, shop: str, sequence: int, mode: str) -> QFrame:
        block = QFrame(self.body)
        block.setObjectName("simColumn")
        column = QVBoxLayout(block)
        column.setContentsMargins(12, 10, 12, 12)
        column.setSpacing(5)
        label = heading(title)
        column.addWidget(label)
        grouped: dict[str, list[tuple[dict, dict]]] = {"goods": [], "talisman": [], "weapon": []}
        for entry, item in self.catalog.inventory(sequence, mode, shop):
            grouped[item["kind"]].append((entry, item))
        for kind, group_title in (("goods", "道具"), ("talisman", "护符"), ("weapon", "武器")):
            if not grouped[kind]:
                continue
            subheading = QLabel(group_title)
            subheading.setObjectName("merchantGroupTitle")
            column.addWidget(subheading)
            grid_holder = QWidget(block)
            grid_holder.setFixedWidth(408)
            grid = QGridLayout(grid_holder)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(7)
            for index, (entry, item) in enumerate(grouped[kind]):
                grid.addWidget(MerchantItemCard(self.window_ref.root, entry, item, grid_holder),
                               index // 4, index % 4)
            centered = QHBoxLayout()
            centered.setContentsMargins(0, 0, 0, 0)
            centered.addStretch(1)
            centered.addWidget(grid_holder)
            centered.addStretch(1)
            column.addLayout(centered)
        return block

    def render(self) -> None:
        if self.catalog is None:
            return
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        sequence = int(self.sequence.currentData() or 0)
        mode = "deep" if self.deep_toggle.isChecked() else "normal"
        columns = QWidget(self.body)
        row = QHBoxLayout(columns)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        left = QWidget(columns)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)
        left_layout.addWidget(self._section("普通商人", "ordinary", sequence, mode))
        left_layout.addWidget(self._section("最终日商人", "final", sequence, mode))
        left_layout.addStretch(1)
        row.addWidget(left, 1, Qt.AlignmentFlag.AlignTop)
        right = QWidget(columns)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        right_layout.addWidget(self._section("村庄商人", "village", sequence, mode))
        right_layout.addWidget(self._section("大空洞金武商人", "hollow", sequence, mode))
        right_layout.addStretch(1)
        row.addWidget(right, 1, Qt.AlignmentFlag.AlignTop)
        self.body_layout.addWidget(columns)


class _DataDetailsPopup(QFrame):
    """Non-modal detail table using the advanced-filter panel's presentation."""

    def __init__(self, page: "DataPage", title: str, headers: list[str], rows: list[list[object]],
                 widths: list[int], hint: str = ""):
        super().__init__(page)
        self._page = page
        self.setObjectName("advancedPopup")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        header = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("advancedTitle")
        header.addWidget(label, 1)
        close = QPushButton("×")
        close.setObjectName("mapPopupClose")
        close.setFixedSize(30, 30)
        close.setToolTip("关闭(Esc 也可关闭)")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)
        if hint:
            label = QLabel(hint)
            label.setObjectName("advancedHint")
            label.setWordWrap(True)
            layout.addWidget(label)
        self.model = SimpleTableModel()
        self.table = QTableView()
        self.table.setHorizontalHeader(FilterHeader(self.table))
        self.proxy = sortable_table(self.table, self.model, page.window_ref.notify)
        configure_table(self.table)
        self.table.setItemDelegate(TagCellDelegate(self.table))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setWordWrap(True)
        self.model.set_data(headers, rows, centered=True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate(widths):
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setDefaultSectionSize(44)
        layout.addWidget(self.table, 1)
        for widget in (self, *self.findChildren(QWidget)):
            widget.installEventFilter(self)
        self.hide()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.hide()
            return True
        return super().eventFilter(watched, event)

    def toggle_open(self, width: int, height: int = 820) -> None:
        if self.isVisible():
            self.hide()
            return
        geometry = self._page.window_ref.frameGeometry()
        screen = QApplication.screenAt(geometry.center()) or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else geometry
        self.resize(min(width, available.width() - 24), min(height, available.height() - 24))
        x = max(available.left() + 6, min(geometry.center().x() - self.width() // 2,
                                        available.right() - self.width() - 6))
        y = max(available.top() + 6, min(geometry.center().y() - self.height() // 2,
                                       available.bottom() - self.height() - 6))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()


class DataPage(BasePage):
    TABS = [
        ("角色加点", "characters"),
        ("敌人信息", "enemies"),
        ("词条大全", "affixes"),
        ("地图合集", "map-atlas"),
        ("商人百货", "merchant-bazaar"),
    ]
    ENEMY_HEADER_STYLES = {
        "魔力": (40121, "#69bfff"),
        "火焰": (40122, "#ff6b6b"),
        "雷电": (40123, "#ffe568"),
        "神圣": (40124, "#f0a45b"),
        "中毒": (40130, "#6fd58b"),
        "腐败": (40131, "#a84b55"),
        "出血": (40132, "#d04452"),
        "冻伤": (40134, "#9edcf5"),
        "睡眠": (40135, "#bd91ff"),
    }

    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.addWidget(title_with_icon(
            "黑夜君临数据一览", "MENU_MAP_174.png", window.root, centered=True))
        panel = card()
        panel_layout = QHBoxLayout(panel)
        panel_layout.setContentsMargins(12, 14, 16, 14)
        panel_layout.setSpacing(14)
        self.tabs = VerticalTabs()
        self.tabs.setFixedWidth(164)
        tab_icons = ("MENU_MAP_171", "MENU_MAP_205", "MENU_MAP_175", "KG_MENU_MAP_060",
                     "MENU_MAP_42049_079")
        for (label, key), icon_name in zip(self.TABS, tab_icons):
            icon_folder = "map" if key == "merchant-bazaar" else "nav"
            self.tabs.addTab(label, QIcon(str(window.root / "app/ui/assets/game" / icon_folder /
                                              f"{icon_name}.png")))
            self.tabs.setTabData(self.tabs.count() - 1, key)
        self.tabs.currentChanged.connect(self._switch_tab)
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索角色、词条或地图编号…")
        self._tab_queries: dict[str, str] = {}
        self.query.textChanged.connect(self.render)
        panel_layout.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignTop)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(9)
        self.browser = QWidget()
        browser_layout = QVBoxLayout(self.browser)
        browser_layout.setContentsMargins(0, 0, 0, 0)
        browser_layout.setSpacing(9)
        query_row = QHBoxLayout()
        self.hero_level = StableComboBox()
        for level in range(1, 16):
            self.hero_level.addItem(f"等级 {level}", level)
        self.hero_level.setCurrentIndex(14)
        self.hero_level.setFixedWidth(112)
        self.hero_level.currentIndexChanged.connect(self.render)
        query_row.addWidget(self.hero_level)
        self.sinner_toggle = SquareCheckBox("查看罪人")
        self.sinner_toggle.toggled.connect(self.render)
        query_row.addWidget(self.sinner_toggle)
        self.upgrade_button = QPushButton("查看升级明细")
        self.upgrade_button.setObjectName("dataDetailsButton")
        self.upgrade_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upgrade_button.clicked.connect(self._toggle_upgrade_details)
        query_row.addWidget(self.upgrade_button)
        self.enemy_category = StableComboBox()
        for text, value in (("野外白名", "野外白名"), ("野外红名", "野外红名"),
                            ("小头目", "小头目"), ("地形BOSS", "地形BOSS"),
                            ("封印监牢", "封印监牢"), ("守夜BOSS", "守夜BOSS"),
                            ("夜王", "夜王"), ("突袭事件", "突袭事件"), ("罪人", "罪人")):
            self.enemy_category.addItem(text, value)
        self.enemy_category.setFixedWidth(112)
        self.enemy_category.currentIndexChanged.connect(self._enemy_category_changed)
        self.enemy_category.hide()
        query_row.addWidget(self.enemy_category)
        self.enemy_mode_group = QButtonGroup(self)
        self.enemy_mode_group.setExclusive(True)
        self.enemy_mode_holder = QWidget()
        self.enemy_mode_holder.setObjectName("modeTabs")
        enemy_mode_layout = QHBoxLayout(self.enemy_mode_holder)
        enemy_mode_layout.setContentsMargins(3, 3, 3, 3)
        enemy_mode_layout.setSpacing(3)
        for index, (text, value) in enumerate((("抗性一览", "resistance"), ("血量汇总", "hp"))):
            button = QPushButton(text)
            button.setObjectName("modeTab")
            button.setCheckable(True)
            button.setProperty("value", value)
            button.setFixedWidth(82)
            self.enemy_mode_group.addButton(button)
            enemy_mode_layout.addWidget(button)
            if index == 0:
                button.setChecked(True)
        self.enemy_mode_group.buttonClicked.connect(lambda _button: self.render())
        self.enemy_mode_holder.hide()
        query_row.addWidget(self.enemy_mode_holder)
        self.enemy_player_count = StableComboBox()
        for text, value in (("单人", 1), ("2 人", 2), ("3 人", 3)):
            self.enemy_player_count.addItem(text, value)
        self.enemy_player_count.setFixedWidth(82)
        self.enemy_player_count.currentIndexChanged.connect(self.render)
        self.enemy_player_count.hide()
        query_row.addWidget(self.enemy_player_count)
        self.everdark_holder = QWidget()
        everdark_layout = QHBoxLayout(self.everdark_holder)
        everdark_layout.setContentsMargins(4, 0, 4, 0)
        everdark_layout.setSpacing(7)
        everdark_label = QLabel("永夜之王")
        everdark_label.setObjectName("muted")
        everdark_layout.addWidget(everdark_label)
        self.everdark_toggle = SwitchButton()
        self.everdark_toggle.setProperty("accentColor", "#8b5cf6")
        self.everdark_toggle.toggled.connect(self.render)
        everdark_layout.addWidget(self.everdark_toggle)
        self.everdark_holder.hide()
        query_row.addWidget(self.everdark_holder)
        self.mutation_holder = QWidget()
        mutation_layout = QHBoxLayout(self.mutation_holder)
        mutation_layout.setContentsMargins(4, 0, 4, 0)
        mutation_layout.setSpacing(7)
        mutation_label = QLabel("突变")
        mutation_label.setStyleSheet("color: #ffc5c5; font-weight: 700;")
        mutation_layout.addWidget(mutation_label)
        self.mutation_toggle = SwitchButton()
        self.mutation_toggle.setProperty("accentColor", "#d04452")
        self.mutation_toggle.toggled.connect(self._mutation_changed)
        mutation_layout.addWidget(self.mutation_toggle)
        self.mutation_holder.hide()
        query_row.addWidget(self.mutation_holder)
        self.condemned_holder = QWidget()
        condemned_layout = QHBoxLayout(self.condemned_holder)
        condemned_layout.setContentsMargins(4, 0, 4, 0)
        condemned_layout.setSpacing(7)
        condemned_label = QLabel("灾域")
        condemned_label.setStyleSheet("color: #e0caff; font-weight: 700;")
        condemned_layout.addWidget(condemned_label)
        self.condemned_toggle = SwitchButton()
        self.condemned_toggle.setProperty("accentColor", "#8b5cf6")
        self.condemned_toggle.toggled.connect(self._condemned_changed)
        condemned_layout.addWidget(self.condemned_toggle)
        self.condemned_holder.hide()
        query_row.addWidget(self.condemned_holder)
        self.sinner_day = "初始日"
        self.sinner_day_button = QPushButton("当前补正：初始日")
        self.sinner_day_button.setObjectName("dataDetailsButton")
        self.sinner_day_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sinner_day_button.clicked.connect(self._toggle_sinner_day)
        self.sinner_day_button.hide()
        query_row.addWidget(self.sinner_day_button)
        self.libra_sinners_button = QPushButton("查看利普拉的罪人")
        self.libra_sinners_button.setObjectName("dataDetailsButton")
        self.libra_sinners_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.libra_sinners_button.clicked.connect(self._toggle_libra_sinners)
        self.libra_sinners_button.hide()
        query_row.addWidget(self.libra_sinners_button)
        self.affix_pool = StableComboBox()
        self.affix_pool.addItem("局内", "inside")
        self.affix_pool.addItem("局外", "outside")
        self.affix_pool.addItem("深夜局内", "deep-inside")
        self.affix_pool.addItem("深夜局外", "deep-outside")
        self.affix_pool.setFixedWidth(112)
        self.affix_pool.hide()
        self.affix_pool.currentIndexChanged.connect(self.render)
        query_row.addWidget(self.affix_pool)
        self.dlc_toggle = SquareCheckBox("展示DLC地图")
        self.dlc_toggle.setChecked(True)
        self.dlc_toggle.hide()
        self.dlc_toggle.toggled.connect(self.render)
        query_row.addWidget(self.dlc_toggle)
        self.advanced_button = QPushButton("高级筛选")
        self.advanced_button.setObjectName("advancedFilterButton")
        self.advanced_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.advanced_button.setToolTip("按持秤商人、营地、野外敌人、主城、DLC 地标与神授塔组合筛选种子")
        self.advanced_button.clicked.connect(self._toggle_advanced_filter)
        self.advanced_button.hide()
        query_row.addSpacing(6)
        query_row.addWidget(self.advanced_button)
        query_row.addWidget(self.query, 1)
        browser_layout.addLayout(query_row)
        self.model = SimpleTableModel()
        self.table = QTableView()
        self.filter_header = FilterHeader(self.table)
        self.table.setHorizontalHeader(self.filter_header)
        self.filter_header.filterClicked.connect(self._open_category_popup)
        self.filter_header.filterSectionClicked.connect(self._open_map_filter_popup)
        self.table_proxy = sortable_table(self.table, self.model, window.notify)
        self.table_proxy.layoutChanged.connect(self._apply_affix_row_heights)
        configure_table(self.table)
        self.empty_hint = QLabel(self.table.viewport())
        self.empty_hint.setObjectName("muted")
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.empty_hint.hide()
        self.table.viewport().setMouseTracking(True)
        self.table.viewport().installEventFilter(self)
        self.table.doubleClicked.connect(self._open_map_preview_from_row)
        # 单击行仅高亮、无任何操作，关闭该交互。
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setItemDelegate(TagCellDelegate(self.table))
        self.table.setWordWrap(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(44)
        browser_layout.addWidget(self.table, 1)
        self.source = QLabel()
        self.source.setObjectName("muted")
        # Long summaries wrap instead of setting the page's minimum width.
        self.source.setWordWrap(True)
        self.source.setOpenExternalLinks(True)
        browser_layout.addWidget(self.source)
        content_layout.addWidget(self.browser, 1)
        self.merchant_bazaar_panel = MerchantBazaarPanel(window)
        self.merchant_bazaar_panel.hide()
        content_layout.addWidget(self.merchant_bazaar_panel, 1)
        panel_layout.addWidget(content, 1)
        layout.addWidget(panel, 1)
        CardShadow(panel)
        self.overview: dict = {}
        self.category_active: set[str] = set()
        self.category_pool: set[str] = set()
        self._last_tab_key: str | None = None
        self._filter_popup: QFrame | None = None
        self.transition_active: set[str] = set()
        self.enemy_variant_value = "全部"
        self.night_boss_days = {"初始日", "中间日"}
        self._tab_cache: dict[str, list[tuple[dict, str]]] = {}
        self._width_cache: dict[str, tuple[int, int]] = {}
        self._affix_height_cache: dict[tuple[object, ...], int] = {}
        self._visible_affix_items: list[dict] = []
        self._affix_resize_timer = QTimer(self)
        self._affix_resize_timer.setSingleShot(True)
        self._affix_resize_timer.setInterval(60)
        self._affix_resize_timer.timeout.connect(self._apply_affix_row_heights)
        self._column_layout = ""
        self._map_analyzer = None
        self.map_filter_values: dict[int, set[object]] = {}
        self.map_atlas_rows: list[dict] = []
        self._map_filter_popup: QFrame | None = None
        self._map_filter_section = -1
        self._pool_key = ""
        self._advanced_filter = _MapAtlasAdvancedFilter(self)
        self._enemy_icon_cache: dict[tuple[int, str], QPixmap] = {}
        self._held_icon_cache: dict[str, QPixmap] = {}
        self._upgrade_popup: _DataDetailsPopup | None = None
        self._libra_sinners_popup: _DataDetailsPopup | None = None

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        self.overview = boot["overview"]
        self.merchant_bazaar_panel.set_catalog(services.merchant_bazaar)
        self._map_analyzer = services.map_analyzer
        self._advanced_filter.reset_catalog()
        self._tab_cache.clear()
        self._width_cache.clear()
        self._affix_height_cache.clear()
        self.render()

    def _switch_tab(self) -> None:
        """Each tab keeps its own search text."""
        for popup in (self._upgrade_popup, self._libra_sinners_popup):
            if popup is not None:
                popup.hide()
        if self._last_tab_key is not None:
            self._tab_queries[self._last_tab_key] = self.query.text()
        self.query.blockSignals(True)
        self.query.setText(self._tab_queries.get(self.tabs.tabData(self.tabs.currentIndex()), ""))
        self.query.blockSignals(False)
        self.filter_header.reset_sort()
        self.render()

    def _show_empty_hint(self, text: str) -> None:
        self.empty_hint.setText(text)
        self.empty_hint.setGeometry(self.table.viewport().rect())
        self.empty_hint.setVisible(bool(text))

    def render(self) -> None:
        if not self.overview:
            return
        key = self.tabs.tabData(self.tabs.currentIndex())
        tab_changed = self._last_tab_key != key
        self._last_tab_key = key
        if tab_changed:
            # The header keeps explicit row heights across model resets (the affix tab sizes rows to their
            # text), so drop the rows and let the next tab start from the default height.
            self.model.set_data(self.model.headers, [])
        self._show_empty_hint("")
        query = self.query.text().casefold().strip()
        self.browser.setVisible(key != "merchant-bazaar")
        self.merchant_bazaar_panel.setVisible(key == "merchant-bazaar")
        if key == "merchant-bazaar":
            if self._filter_popup is not None:
                self._filter_popup.close()
            if self._map_filter_popup is not None:
                self._map_filter_popup.close()
            return
        enemy_view = key == "enemies"
        if not enemy_view:
            self.window_ref.hide_tooltip(self.table.viewport())
        self.hero_level.setVisible(key == "characters")
        self.sinner_toggle.setVisible(key == "characters")
        self.upgrade_button.setVisible(key == "characters")
        self.hero_level.setEnabled(not self.sinner_toggle.isChecked())
        self.enemy_category.setVisible(enemy_view)
        category = str(self.enemy_category.currentData() or "野外白名")
        self.enemy_mode_holder.setVisible(enemy_view)
        self.enemy_player_count.setVisible(enemy_view)
        self.everdark_holder.setVisible(enemy_view and category == "夜王")
        self.mutation_holder.setVisible(
            enemy_view and category not in ("守夜BOSS", "夜王", "突袭事件", "罪人")
        )
        self.condemned_holder.setVisible(enemy_view and category == "小头目")
        self.sinner_day_button.setVisible(enemy_view and category == "罪人")
        self.libra_sinners_button.setVisible(enemy_view and category == "罪人")
        self.affix_pool.setVisible(key == "affixes")
        self.dlc_toggle.setVisible(key == "map-atlas")
        self.advanced_button.setVisible(key == "map-atlas")
        self.query.setPlaceholderText(
            "搜索地图编号…" if key == "map-atlas" else
            "搜索敌人或 NpcParam ID…" if enemy_view else
            "搜索角色…" if key == "characters" else "搜索词条…")
        fixed_characters = key == "characters" and self.sinner_toggle.isChecked()
        self.query.setEnabled(not fixed_characters)
        if key != "map-atlas" and self._map_filter_popup is not None:
            self._map_filter_popup.close()
        if key != "map-atlas" and self._advanced_filter.isVisible():
            self._advanced_filter.hide()
        if key == "map-atlas":
            self._render_map_atlas(query)
            return
        self.table.verticalHeader().setDefaultSectionSize(44)
        if key == "enemies":
            self._render_enemies(query)
            return
        if key == "characters":
            self._visible_affix_items = []
            headers = ["角色", "生命力", "集中力", "耐力", "力气", "灵巧", "智力", "信仰", "感应"]
            fields = ["生命", "专注", "耐力", "力量", "灵巧", "智力", "信仰", "感应"]
            growth = self.overview["heroGrowth"]
            level = int(self.hero_level.currentData() or 15)
            items = []
            for hero in ([] if self.sinner_toggle.isChecked() else growth["heroes"]):
                if query and query not in hero["name"].casefold():
                    continue
                base = hero["levels"][str(level)]
                stats = dict(base)
                for transition in hero["transitions"]:
                    if transition["id"] in self.transition_active:
                        for field, delta in transition["levels"][str(level)].items():
                            stats[field] += int(delta)
                items.append({**hero, "base": base, "stats": stats})
            rows = []
            for item in items:
                values: list[object] = [item["name"]]
                for field in fields:
                    delta = item["stats"][field] - item["base"][field]
                    suffix = f"  ↑{delta}" if delta > 0 else f"  ↓{abs(delta)}" if delta < 0 else ""
                    values.append({"value": f"{item['stats'][field]}{suffix}", "delta": delta})
                rows.append(values)
            if self.sinner_toggle.isChecked():
                rows = [[item["name"], *[item["stats"][field] for field in fields]]
                        for item in growth["sinners"]]
                headers[0] = "罪人"
            selected_count = len(self.transition_active)
            self.source.clear()
            self.source.hide()
            self.category_active.clear()
            self.category_pool.clear()
            self.filter_header.set_filter_section(-1 if fixed_characters else 0)
            self.filter_header.set_filter_sections(set())
            self.filter_header.set_filter_active(set())
            self.filter_header.set_map_style(False)
            self.filter_header.set_section_visuals({})
        else:
            self.source.show()
            headers = ["词条 ID", "词条名称", "类型", "说明", "备注", "叠加性"]
            pool_key = str(self.affix_pool.currentData() or "inside") if key == "affixes" else key
            if key == "affixes" and pool_key != self._pool_key:
                tab_changed = True
            self._pool_key = pool_key
            pool = self.overview["tabs"].get(pool_key, [])
            category_pool = {str(x.get("category") or "") for x in pool}
            if tab_changed:
                self.category_active = set(category_pool)
            else:
                self.category_active.intersection_update(category_pool)
            self.category_pool = category_pool
            cached = self._tab_cache.get(pool_key)
            if cached is None:
                cached = [(item, " ".join(map(str, item.values())).casefold()) for item in pool]
                self._tab_cache[pool_key] = cached
            filtered = [item for item, searchable in cached if not query or query in searchable]
            if self.category_active != self.category_pool:
                filtered = [x for x in filtered if str(x.get("category") or "") in self.category_active]
            self._show_empty_hint("" if self.category_active else "没有勾选任何词条类别")
            items = filtered
            self._visible_affix_items = items
            rows = [[x["id"], x["name"], x["category"], x["explanation"], x["note"], x["stack"]] for x in items]
            if pool_key in {"deep-inside", "deep-outside"}:
                rows = [[{"value": value, "color": "#ff9caa"} for value in row]
                        if item["category"] == "debuff" else row for item, row in zip(items, rows)]
            source_url = ("https://tieba.baidu.com/p/9935090782" if pool_key.startswith("deep-")
                          else "https://tieba.baidu.com/p/9906444262")
            source_title = "黑夜君临 新词条数据一览" if pool_key.startswith("deep-") else "黑夜君临 v1.01数据汇总"
            self.source.setText(
                f'显示 {len(items)} 条 · 品质数值：'
                '<span style="color:#e8e7ef">普通</span> / '
                '<span style="color:#a7d9ff">稀有</span> / '
                f'<span style="color:#e0caff">史诗</span> · 部分数据来自<a href="{source_url}" title="{source_title}" style="color:#88bcff">贴吧</a>'
            )
            self.filter_header.set_filter_section(2)
            self.filter_header.set_filter_sections(set())
            self.filter_header.set_filter_active(set())
            self.filter_header.set_map_style(False)
        icons: dict[tuple[int, int], str] = {}
        if key != "characters":
            for row, item in enumerate(items):
                icon = item.get("icon")
                if icon:
                    path = self.asset(icon)
                    if Path(path).exists():
                        if item.get("requiresHeld"):
                            if path not in self._held_icon_cache:
                                overlay = self.asset("assets/game/status/MENU_MenuIcon_40100.png")
                                self._held_icon_cache[path] = layered_pixmap(path, overlay)
                            icons[(row, 1)] = self._held_icon_cache[path]
                        else:
                            icons[(row, 1)] = path
        self.table.setUpdatesEnabled(False)
        self.filter_header.set_section_visuals({})
        self.model.set_data(headers, rows, icons, centered=key == "characters")
        if key == "characters":
            self.table.setWordWrap(False)
            self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
            if self._column_layout != "characters":
                self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
                self._column_layout = "characters"
        else:
            self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
            widths = self._width_cache.get(key)
            if widths is None:
                metrics = self.table.fontMetrics()
                widths = (
                    max(150, max((metrics.horizontalAdvance(str(x.get("category") or "")) + 28
                                  for x in pool), default=150)),
                    max(120, max((metrics.horizontalAdvance(str(x.get("stack") or "")) + 28
                                  for x in pool), default=120)),
                )
                self._width_cache[key] = widths
            layout_key = f"affixes:{key}"
            if self._column_layout != layout_key:
                type_width, stack_width = widths
                header = self.table.horizontalHeader()
                for column in range(6):
                    if column == 0:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                        self.table.setColumnWidth(column, 100)
                    elif column == 1:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
                        self.table.setColumnWidth(column, 240)
                    elif column == 2:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                        self.table.setColumnWidth(column, min(340, type_width))
                    elif column == 3:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
                        self.table.setColumnWidth(column, 360)
                    elif column == 4:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                        self.table.setColumnWidth(column, 240)
                    else:
                        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                        self.table.setColumnWidth(column, min(300, stack_width))
                header.setStretchLastSection(False)
                self._column_layout = layout_key
        self.table.setUpdatesEnabled(True)
        if key == "affixes":
            self._apply_affix_row_heights()
            self._affix_resize_timer.start()
        self.table.viewport().update()

    def _enemy_mode(self) -> str:
        button = self.enemy_mode_group.checkedButton()
        return str(button.property("value") if button else "resistance")

    @staticmethod
    def _enemy_number(value: object) -> str:
        number = float(value)
        return str(int(number)) if number.is_integer() else f"{number:.3f}".rstrip("0").rstrip(".")

    @staticmethod
    def _enemy_integer(value: object) -> str:
        return str(math.floor(float(value) + 0.5))

    def _enemy_landmark_pixmap(self, item: dict) -> QPixmap:
        kind = int(item.get("landmarkKind") or 0)
        landmark_name = str(item.get("landmarkName") or "")
        key = (kind, landmark_name)
        cached = self._enemy_icon_cache.get(key)
        if cached is not None:
            return cached
        root = Path(self.asset("assets/game/map"))
        base_name = map_surface_icon_name(kind)
        attribute_name = map_attribute_icon_name(kind, landmark_name)
        base = QPixmap(str(root / base_name)) if base_name else QPixmap()
        attribute = QPixmap(str(root / attribute_name)) if attribute_name else QPixmap()
        if attribute.isNull():
            self._enemy_icon_cache[key] = base
            return base
        combined = QPixmap(56, 56)
        combined.fill(Qt.GlobalColor.transparent)
        painter = QPainter(combined)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not base.isNull():
            painter.drawPixmap(QRect(0, 0, 46, 46), base)
        painter.drawPixmap(QRect(30, 30, 26, 26), attribute)
        painter.end()
        self._enemy_icon_cache[key] = combined
        return combined

    def _enemy_category_changed(self, _index: int = -1) -> None:
        if self._libra_sinners_popup is not None:
            self._libra_sinners_popup.hide()
        self.enemy_variant_value = "全部"
        self.night_boss_days = {"初始日", "中间日"}
        self.render()

    def _toggle_upgrade_details(self) -> None:
        if self._upgrade_popup is None:
            rows = [[item["level"], f'{item["total"]:,}', f'{item["cost"]:,}' if item["level"] > 1 else "-"]
                    for item in self.overview["heroGrowth"]["upgrades"]]
            self._upgrade_popup = _DataDetailsPopup(
                self, "升级明细", ["等级", "从 1 级升至该级", "从上一级升至该级"], rows,
                [100, 280, 280], "1–15 级所需卢恩")
        self._upgrade_popup.toggle_open(720)

    def _toggle_sinner_day(self) -> None:
        self.sinner_day = "中间日" if self.sinner_day == "初始日" else "初始日"
        self.sinner_day_button.setText(f"当前补正：{self.sinner_day}")
        self.render()

    def _toggle_libra_sinners(self) -> None:
        if self._libra_sinners_popup is None:
            rows = []
            for item in self.services.enemies.payload()["libraSinners"]:
                stats = list(item["stats"].items())
                stats_text = "\n".join("、".join(f"{label} {value}" for label, value in stats[index:index + 2])
                                       for index in range(0, len(stats), 2))
                rows.append([
                    item["name"], item["equipmentSet"],
                    "\n".join(weapon["name"] for weapon in item["right"]) or "无",
                    "\n".join(weapon["name"] for weapon in item["left"]) or "无",
                    "\n".join(spell["name"] for spell in item["spells"]) or "无",
                    "\n".join(f'{good["name"]}×{good["count"]}' for good in item["goods"]) or "无",
                    stats_text,
                ])
            widths = [100, 64, 170, 170, 210, 190, 260]
            self._libra_sinners_popup = _DataDetailsPopup(
                self, "永夜利普拉的罪人配置", ["角色", "配置", "主手", "副手", "法术/祷告", "道具", "加点"],
                rows, widths, "10 个角色，共 30 套战斗配置；装备、道具与加点相同的外观变体合并展示。")
            table = self._libra_sinners_popup.table
            metrics = table.fontMetrics()
            for index, row in enumerate(rows):
                height = max(metrics.boundingRect(QRect(0, 0, width - 16, 10_000),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, str(value)).height()
                             for value, width in zip(row, widths))
                table.setRowHeight(index, max(44, height + 16))
        self._libra_sinners_popup.toggle_open(1320)

    def _mutation_changed(self, checked: bool) -> None:
        if checked and self.condemned_toggle.isChecked():
            self.condemned_toggle.blockSignals(True)
            self.condemned_toggle.setChecked(False)
            self.condemned_toggle.blockSignals(False)
        self.render()

    def _condemned_changed(self, checked: bool) -> None:
        if checked and self.mutation_toggle.isChecked():
            self.mutation_toggle.blockSignals(True)
            self.mutation_toggle.setChecked(False)
            self.mutation_toggle.blockSignals(False)
        self.render()

    def _render_enemies(self, query: str) -> None:
        self.source.show()
        category = str(self.enemy_category.currentData() or "野外白名")
        variant = (self.sinner_day if category == "罪人" else
                   self.night_boss_days if category == "守夜BOSS" else self.enemy_variant_value)
        has_variant = category not in ("夜王", "罪人")
        mutation = (
            self.mutation_toggle.isChecked()
            and category not in ("守夜BOSS", "夜王", "突袭事件", "罪人")
        )
        condemned = self.condemned_toggle.isChecked() and category == "小头目"
        player_count = int(self.enemy_player_count.currentData() or 1)
        items = self.services.enemies.filter(
            category, variant, self.everdark_toggle.isChecked(), query, mutation,
            condemned, player_count)
        mode = self._enemy_mode()
        if mode == "hp":
            show_runes = category != "夜王"
            headers = ["敌人"]
            if has_variant:
                headers.append("变体")
            headers.append("韧性")
            if show_runes:
                headers.append("卢恩量")
            headers.extend(["无深度", "深度一", "深度二", "深度三", "深度四", "深度五"])
            rows = []
            for item in items:
                row = [item["name"]]
                if has_variant:
                    row.append(item.get("variant") or "-")
                row.append(
                    "免疫" if item.get("stance") is None else self._enemy_number(item["stance"])
                )
                if show_runes:
                    row.append(self._enemy_integer(item["runes"][0]))
                row.extend(self._enemy_integer(value) for value in item["hp"])
                rows.append(row)
        else:
            headers = ["敌人"]
            if has_variant:
                headers.append("变体")
            headers.extend(["物理", "魔力", "火焰", "雷电", "神圣",
                            "中毒", "腐败", "出血", "冻伤", "睡眠", "备注"])
            damage_keys = ("physical", "magic", "fire", "lightning", "holy")
            status_keys = ("poison", "rot", "bleed", "frost", "sleep")
            rows = []
            for item in items:
                status = [{"value": "免疫", "color": "#9296a3"} if key in item["immunities"]
                          else self._enemy_number(item["status"][key]) for key in status_keys]
                damage = []
                for key in damage_keys:
                    value = float(item["damageTaken"][key])
                    text = f"{value:.3f}".rstrip("0").rstrip(".")
                    if "." not in text:
                        text += ".0"
                    color = "#73dfa0" if value > 1.0 else "#ff7888" if value < 1.0 else ""
                    damage.append({"value": text, "color": color} if color else text)
                note = {"value": "—" if category == "突袭事件" else str(item.get("note") or "—"),
                        "tags": item.get("species", [])}
                row = [item["name"]]
                if has_variant:
                    row.append(item.get("variant") or "-")
                rows.append([*row, *damage, *status, note])
        icons: dict[tuple[int, int], object] = {}
        tooltips: dict[tuple[int, int], str] = {}
        for row, item in enumerate(items):
            tooltips[(row, 0)] = self._enemy_tooltip(item)
            if item["category"] == "夜王":
                icon_ids = (MapPage.EVERDARK_LORD_ICON_IDS
                            if str(item.get("form") or "") == "永夜" else MapPage.LORD_ICON_IDS)
                icon_id = icon_ids.get(int(item["lordId"]), 41808)
                path = self.asset(f"assets/game/map/MENU_MenuIcon_{icon_id}.png")
                if Path(path).exists():
                    icons[(row, 0)] = path
            elif item["category"] in ("野外白名", "野外红名", "小头目", "地形BOSS", "封印监牢", "守夜BOSS", "突袭事件"):
                if item["category"] == "小头目" and item.get("landmarkKind"):
                    icons[(row, 0)] = self._enemy_landmark_pixmap(item)
                else:
                    icon_name = (
                        "MENU_MAP_31.png" if item["category"] == "封印监牢" else
                        "MENU_MenuIcon_42015.png" if item["category"] == "野外白名" else
                        "MENU_MenuIcon_42027.png"
                    )
                    path = self.asset(f"assets/game/map/{icon_name}")
                    if Path(path).exists():
                        icons[(row, 0)] = path
        self._visible_affix_items = []
        self.category_active.clear()
        self.category_pool.clear()
        variant_column = headers.index("变体") if has_variant else -1
        self.enemy_variant_column = variant_column
        self.filter_header.set_filter_section(variant_column)
        self.filter_header.set_filter_sections(set())
        variant_filtered = (
            variant != {"初始日", "中间日"} if category == "守夜BOSS"
            else variant != "全部"
        )
        self.filter_header.set_filter_active({variant_column} if has_variant and variant_filtered else set())
        self.filter_header.set_map_style(False)
        header_visuals: dict[int, dict[str, str]] = {}
        for column, title in enumerate(headers):
            if title in {"深度一", "深度二", "深度三", "深度四", "深度五"}:
                depth = ["深度一", "深度二", "深度三", "深度四", "深度五"].index(title) + 1
                header_visuals[column] = {"icon": self.asset(f"assets/game/depth/MENU_MenuIcon_{40202 + depth}.png")}
                continue
            style = self.ENEMY_HEADER_STYLES.get(title)
            if not style:
                continue
            icon_id, color = style
            icon = self.asset(f"assets/game/status/MENU_MenuIcon_{icon_id}.png")
            header_visuals[column] = {"icon": icon, "color": color}
        self.filter_header.set_section_visuals(header_visuals)
        self.table.setUpdatesEnabled(False)
        self.model.set_data(headers, rows, icons, centered=True, cell_tooltips=tooltips,
                            header_visuals=header_visuals)
        header = self.table.horizontalHeader()
        for column in range(len(headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            if column == 0:
                width = 210 if category == "夜王" else 168
            elif headers[column] == "变体":
                width = 86
            elif headers[column] == "备注":
                width = 270
            else:
                width = 76 if mode == "resistance" else 96
            self.table.setColumnWidth(column, width)
        header.setStretchLastSection(False)
        self._column_layout = f"enemies:{mode}"
        if mode == "resistance":
            metrics = self.table.fontMetrics()
            note_column = headers.index("备注")
            for row, item in enumerate(items):
                tags_width = sum(metrics.horizontalAdvance(str(tag)) + 19 for tag in item.get("species", []))
                note_width = max(40, self.table.columnWidth(note_column) - tags_width - 14)
                note_height = metrics.boundingRect(
                    QRect(0, 0, note_width, 10_000),
                    Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                    str(rows[row][note_column]["value"]),
                ).height()
                visible_row = self.table_proxy.mapFromSource(self.model.index(row, 0)).row()
                self.table.setRowHeight(visible_row, max(44, note_height + 14))
        self.table.setUpdatesEnabled(True)
        self.table.horizontalScrollBar().setValue(0)
        self._show_empty_hint("没有勾选任何出现日期" if category == "守夜BOSS" and not variant else "")
        self.source.setText(f"当前{len(items)}个敌人")
        self.table.viewport().update()

    def _enemy_tooltip(self, item: dict) -> str:
        labels = {
            "physical": ("物", "#e8e9ef", None),
            "magic": ("魔", "#69bfff", 40121),
            "fire": ("火", "#ff6b6b", 40122),
            "lightning": ("雷", "#ffe568", 40123),
            "holy": ("圣", "#f0a45b", 40124),
        }

        def attribute_list(predicate: Callable[[float], bool]) -> str:
            rendered = []
            for key, (label, color, icon_id) in labels.items():
                if not predicate(float(item["damageTaken"][key])):
                    continue
                if icon_id is None:
                    rendered.append(f'<span style="color:{color};font-weight:700">{label}</span>')
                else:
                    path = Path(self.asset(f"assets/game/status/MENU_MenuIcon_{icon_id}.png")).resolve().as_uri()
                    rendered.append(f'<img src="{path}" width="16" height="16">')
            return "&nbsp;".join(rendered) if rendered else '<span style="color:#d1d3d8">—</span>'

        details = [f'NPC参数ID：{item["npcId"]}']
        details.append(f'抗：{attribute_list(lambda value: value < 1.0)}')
        details.append(f'弱：{attribute_list(lambda value: value > 1.0)}')
        depth_id = int(item.get("depthCorrectionId") or 0)
        if depth_id > 0:
            details.append(f"深夜修正 ID：{depth_id}")
        mutation = item.get("mutation") or {}
        if item.get("mutationActive") and mutation:
            prefix = "常驻突变" if item.get("mutationPermanent") else "突变"
            details.append(
                f'{prefix} ID：集合 {mutation.get("setId")} / SP '
                f'{"、".join(map(str, mutation.get("spEffectIds") or []))}'
            )
        condemned = item.get("condemned") or {}
        if item.get("condemnedActive") and condemned:
            details.append(
                f'灾域 ID：集合 {condemned.get("setId")} / SP '
                f'{"、".join(map(str, condemned.get("spEffectIds") or []))}'
            )
        multiplayer = item.get("multiplayerActive") or {}
        if multiplayer:
            details.append(
                f'联机补正 ID：{multiplayer.get("paramId")} / SP '
                f'{"、".join(map(str, multiplayer.get("spEffectIds") or []))}'
            )
        if item.get("phaseAllocatedHp"):
            details.append(f'阶段分配后无深度HP：{self._enemy_number(item["phaseAllocatedHp"][0])}')
        if item.get("phaseStatsStatus") == "parameter-base":
            details.append("阶段数据：同一战斗体的基础参数；运行时抗性变化未计入")
        if item.get("note"):
            details.append(str(item["note"]))
        return '<div style="white-space:nowrap">' + '<br>'.join(details) + '</div>'

    def _apply_affix_row_heights(self) -> None:
        if self.tabs.tabData(self.tabs.currentIndex()) != "affixes" or not self._visible_affix_items:
            return
        metrics = self.table.fontMetrics()
        font = self.table.font()
        widths = tuple(self.table.columnWidth(column) for column in range(6))
        font_key = (font.family(), round(font.pointSizeF(), 2), font.weight())
        pool_key = str(self.affix_pool.currentData() or "inside")
        align_left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
        align_center = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap

        def text_height(text: object, width: int, alignment: Qt.AlignmentFlag) -> int:
            return metrics.boundingRect(QRect(0, 0, max(40, width), 10_000),
                                        alignment, str(text or "—")).height()

        self.table.setUpdatesEnabled(False)
        for row, item in enumerate(self._visible_affix_items):
            values = (item.get("name"), item.get("category"), item.get("explanation"),
                      item.get("note"), item.get("stack"))
            cache_key = (pool_key, str(item.get("id")), widths, font_key, *values)
            height = self._affix_height_cache.get(cache_key)
            if height is None:
                name_width = widths[1] - (42 if item.get("icon") else 16)
                height = max(
                    44,
                    text_height(item.get("name"), name_width, align_left) + 14,
                    text_height(item.get("category"), widths[2] - 14, align_center) + 12,
                    text_height(item.get("explanation"), widths[3] - 12, align_left) + 16,
                    text_height(item.get("note"), widths[4] - 12, align_center) + 14,
                    text_height(item.get("stack"), widths[5] - 14, align_center) + 12,
                )
                self._affix_height_cache[cache_key] = height
            self.table.setRowHeight(self.table_proxy.mapFromSource(self.model.index(row, 0)).row(), height)
        self.table.setUpdatesEnabled(True)
        self.table.viewport().update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_affix_resize_timer") and self._visible_affix_items:
            self._affix_resize_timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        table = getattr(self, "table", None)
        if table is not None and watched is table.viewport():
            if event.type() == QEvent.Type.Resize:
                self.empty_hint.setGeometry(table.viewport().rect())
            enemy_view = bool(
                self.tabs.tabData(self.tabs.currentIndex()) == "enemies"
                if hasattr(self, "tabs") else False
            )
            if event.type() == QEvent.Type.ToolTip and enemy_view:
                return True
            if event.type() == QEvent.Type.MouseMove and enemy_view:
                index = self.table_proxy.mapToSource(self.table.indexAt(event.position().toPoint()))
                tooltip = self.model.cell_tooltips.get((index.row(), index.column())) if index.isValid() else ""
                if tooltip:
                    self.window_ref.show_tooltip(
                        self.table.viewport(), tooltip, event.globalPosition().toPoint(), rich=True,
                    )
                else:
                    self.window_ref.hide_tooltip(self.table.viewport())
            elif event.type() in (QEvent.Type.Leave, QEvent.Type.Hide):
                self.window_ref.hide_tooltip(self.table.viewport())
        return super().eventFilter(watched, event)

    def _render_map_atlas(self, query: str) -> None:
        self.source.show()
        analyzer = self._map_analyzer
        if analyzer is None:
            return
        headers = ["地图编号", "地形", "夜间BOSS-初始日", "夜间BOSS-中间日", "突袭事件", "夜王"]
        self._map_headers = headers
        self.table.setWordWrap(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(44)
        rows = self._map_pool()
        # A column absent from map_filter_values is unfiltered (every box checked); an empty set hides every row.
        selected = {column: set(values) for column, values in self.map_filter_values.items()}

        def matches(seed: dict) -> bool:
            for column, values in selected.items():
                if not any(self._seed_matches_filter(seed, column, value) for value in values):
                    return False
            if query and query not in str(seed["id"]):
                return False
            return True

        filtered = [seed for seed in rows if matches(seed)]
        self.map_atlas_rows = filtered
        display_rows = []
        for seed in filtered:
            display_rows.append([
                str(seed["id"]),
                analyzer.TERRAIN_NAMES.get(seed["terrain"], str(seed["terrain"])),
                analyzer.names.get(seed["day1Boss"], f"#{seed['day1Boss']}"),
                analyzer.names.get(seed["day2Boss"], f"#{seed['day2Boss']}"),
                format_raid_label(seed["raid"]) or "—",
                analyzer.NIGHTLORD_NAMES.get(seed["nightLord"], str(seed["nightLord"])),
            ])
        self.source.setText(f"共 {len(filtered)} 张种子 · 双击行可打开完整地图")
        unchecked = [headers[column] for column, values in sorted(selected.items()) if not values]
        self._show_empty_hint(f"没有勾选任何{unchecked[0]}" if unchecked else "")
        self.filter_header.set_filter_section(-1)
        self.filter_header.set_filter_sections({1, 2, 3, 4, 5})
        active = {column for column in self.map_filter_values if column in {1, 2, 3, 4, 5}}
        self.filter_header.set_filter_active(active)
        self.filter_header.set_map_style(True)
        self.table.setUpdatesEnabled(False)
        if self._column_layout != "map-atlas":
            header = self.table.horizontalHeader()
            header.setStretchLastSection(False)
            header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.model.set_data(headers, display_rows, centered=True)
        self.table.verticalHeader().setDefaultSectionSize(30)
        if self._column_layout != "map-atlas":
            header = self.table.horizontalHeader()
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(0, 86)
            self._column_layout = "map-atlas"
        self.table.setUpdatesEnabled(True)
        self.table.viewport().update()
        if self._advanced_filter.isVisible():
            self._advanced_filter.refresh_state()

    def _toggle_advanced_filter(self) -> None:
        if self.tabs.tabData(self.tabs.currentIndex()) != "map-atlas":
            return
        if self._map_filter_popup is not None and self._map_filter_popup.isVisible():
            self._map_filter_popup.close()
        self._advanced_filter.toggle_open()

    def _map_pool(self) -> list[dict]:
        rows = self._map_analyzer.browse_seeds() if self._map_analyzer else []
        if not self.dlc_toggle.isChecked():
            rows = [row for row in rows if int(row["id"]) < 1000]
        return rows

    def _seed_matches_filter(self, seed: dict, column: int, value: object) -> bool:
        if value is None:
            return True
        if column == 0:
            return int(seed["id"]) == int(value)
        if column == 1:
            return int(seed["terrain"]) == int(value)
        if column == 2:
            return str(seed["day1Boss"]) == str(value)
        if column == 3:
            return str(seed["day2Boss"]) == str(value)
        if column == 4:
            return str(seed["raid"]) == str(value)
        if column == 5:
            return int(seed["nightLord"]) == int(value)
        return True

    def _possible_map_rows(self, section: int) -> list[dict]:
        """Rows that remain possible when editing one column filter."""
        rows = self._map_pool()
        for column, values in self.map_filter_values.items():
            if column == section or not values:
                continue
            rows = [row for row in rows
                    if any(self._seed_matches_filter(row, column, value) for value in values)]
        return rows

    def _map_filter_candidates(self, section: int) -> list[tuple[object, str]]:
        analyzer = self._map_analyzer
        rows = self._possible_map_rows(section)
        candidates: list[tuple[object, str]] = []
        if section == 1:
            for terrain in sorted({row["terrain"] for row in rows}):
                candidates.append((terrain, analyzer.TERRAIN_NAMES.get(terrain, str(terrain))))
        elif section in (2, 3):
            boss_names: dict[str, str] = {}
            for row in rows:
                boss_id = row["day1Boss"] if section == 2 else row["day2Boss"]
                boss_names[analyzer.names.get(boss_id, f"#{boss_id}")] = boss_id
            for name in sorted(boss_names):
                candidates.append((boss_names[name], name))
        elif section == 4:
            raid_values = sorted(
                {row["raid"] for row in rows if row["raid"]},
                key=raid_event_sort_key,
            )
            for raid in raid_values:
                candidates.append((raid, format_raid_label(raid)))
        elif section == 5:
            for lord in sorted({row["nightLord"] for row in rows}):
                candidates.append((lord, analyzer.NIGHTLORD_NAMES.get(lord, str(lord))))
        return candidates

    def _open_map_filter_popup(self, section: int,
                               anchor_bottom_left: QPoint | None = None) -> None:
        if (self.tabs.tabData(self.tabs.currentIndex()) != "map-atlas"
                or section not in {1, 2, 3, 4, 5}):
            return
        if self._map_filter_popup is not None and self._map_filter_popup.isVisible():
            same_section = self._map_filter_section == section
            self._map_filter_popup.close()
            if same_section:
                return
        self._map_filter_section = section
        analyzer = self._map_analyzer
        if analyzer is None:
            return
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.destroyed.connect(self._on_map_filter_popup_destroyed)
        popup.setFixedWidth(340)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        head = QHBoxLayout()
        label = QLabel(getattr(self, "_map_headers", ["编号"])[section] if section < 6 else "筛选")
        label.setObjectName("heading")
        head.addWidget(label)
        head.addStretch(1)
        select_all = filter_action("全选")
        invert = filter_action("反选")
        head.addWidget(select_all)
        head.addWidget(invert)
        layout.addLayout(head)

        values = self._map_filter_candidates(section)
        entries: list[tuple[object, SquareCheckBox]] = []
        if not values:
            empty = QLabel("没有可筛选的条目")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(60)
            layout.addWidget(empty)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            host = QWidget()
            host_layout = QVBoxLayout(host)
            host_layout.setContentsMargins(0, 0, 0, 0)
            host_layout.setSpacing(3)
            host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            scroll.setWidget(host)
            layout.addWidget(scroll, 1)
            active_set = self.map_filter_values.get(section)
            for value, name in values:
                box = SquareCheckBox(name)
                box.setChecked(active_set is None or value in active_set)
                host_layout.addWidget(box)
                entries.append((value, box))

            def refresh() -> None:
                selected = {value for value, box in entries if box.isChecked()}
                if selected == {value for value, _ in entries}:
                    self.map_filter_values.pop(section, None)
                else:
                    self.map_filter_values[section] = selected
                self.render()

            for _, box in entries:
                box.toggled.connect(refresh)

            def set_all(checked: bool) -> None:
                for _, box in entries:
                    box.blockSignals(True)
                    box.setChecked(checked)
                    box.blockSignals(False)
                refresh()

            select_all.clicked.connect(lambda: set_all(True))

            def invert_all() -> None:
                for _, box in entries:
                    box.blockSignals(True)
                    box.setChecked(not box.isChecked())
                    box.blockSignals(False)
                refresh()

            invert.clicked.connect(invert_all)
        if anchor_bottom_left is not None:
            point = QPoint(anchor_bottom_left)
        else:
            rect = self.filter_header.section_rect(section)
            point = self.filter_header.mapToGlobal(rect.bottomLeft())
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        self._map_filter_popup = popup
        _ToolPopupGuard(popup)
        popup.show()
        popup.raise_()

    def _on_map_filter_popup_destroyed(self) -> None:
        self._map_filter_popup = None

    def _open_map_preview_from_row(self, index: QModelIndex) -> None:
        if self.tabs.tabData(self.tabs.currentIndex()) != "map-atlas":
            return
        if not index.isValid() or self._map_analyzer is None:
            return
        # The preview steps through the seeds in the order the table shows them.
        proxy = self.table_proxy
        seeds = [self.map_atlas_rows[proxy.mapToSource(proxy.index(row, 0)).row()] for row in range(proxy.rowCount())]
        self.window_ref.show_map_preview([int(seed["id"]) for seed in seeds], index.row())

    def _open_category_popup(self) -> None:
        key = self.tabs.tabData(self.tabs.currentIndex())
        if key == "characters":
            self._open_transition_popup()
            return
        if key == "enemies":
            if str(self.enemy_category.currentData() or "") == "夜王":
                return
            self._open_enemy_variant_popup()
            return
        if not self.category_pool:
            return
        if self._filter_popup is not None and self._filter_popup.isVisible():
            self._filter_popup.close()
            return
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.destroyed.connect(self._on_filter_popup_destroyed)
        popup.setFixedSize(330, 440)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        actions = QHBoxLayout()
        actions.addWidget(QLabel("词条类别"))
        actions.addStretch(1)
        select = filter_action("全选")
        invert = filter_action("反选")
        actions.addWidget(select)
        actions.addWidget(invert)
        layout.addLayout(actions)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(3)
        host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        boxes: list[SquareCheckBox] = []
        for category in sorted(self.category_pool):
            box = SquareCheckBox(category)
            box.setChecked(category in self.category_active)
            host_layout.addWidget(box)
            boxes.append(box)

        def refresh() -> None:
            self.category_active = {str(box.text()) for box in boxes if box.isChecked()}
            self.render()

        for box in boxes:
            box.toggled.connect(refresh)
        def set_all(checked: bool) -> None:
            for box in boxes:
                box.blockSignals(True)
                box.setChecked(checked)
                box.blockSignals(False)
            refresh()

        def invert_all() -> None:
            for box in boxes:
                box.blockSignals(True)
                box.setChecked(not box.isChecked())
                box.blockSignals(False)
            refresh()

        select.clicked.connect(lambda: set_all(True))
        invert.clicked.connect(invert_all)
        rect = self.filter_header.section_rect(2)
        point = self.filter_header.mapToGlobal(rect.bottomLeft())
        screen = QApplication.screenAt(point)
        if screen and point.x() + popup.width() > screen.availableGeometry().right():
            point = QPointF(point.x() - popup.width(), point.y()).toPoint()
        popup.move(point)
        self._filter_popup = popup
        _ToolPopupGuard(popup)
        popup.show()
        popup.raise_()

    def _open_enemy_variant_popup(self) -> None:
        if self._filter_popup is not None and self._filter_popup.isVisible():
            self._filter_popup.close()
            return
        category = str(self.enemy_category.currentData() or "野外白名")
        if category == "夜王":
            return
        if category == "守夜BOSS":
            popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
            popup.setObjectName("affixPopup")
            popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            popup.destroyed.connect(self._on_filter_popup_destroyed)
            popup.setFixedSize(170, 112)
            layout = QVBoxLayout(popup)
            layout.setContentsMargins(12, 9, 12, 9)
            layout.setSpacing(5)
            title = QLabel("出现日期")
            title.setObjectName("muted")
            layout.addWidget(title)
            for day in ("初始日", "中间日"):
                box = SquareCheckBox(day)
                box.setChecked(day in self.night_boss_days)
                def toggle_day(checked: bool, value: str = day) -> None:
                    if checked:
                        self.night_boss_days.add(value)
                    else:
                        self.night_boss_days.discard(value)
                    self.render()
                box.toggled.connect(toggle_day)
                layout.addWidget(box)
            rect = self.filter_header.section_rect(getattr(self, "enemy_variant_column", 1))
            point = self.filter_header.mapToGlobal(rect.bottomLeft())
            screen = QApplication.screenAt(point)
            if screen and point.x() + popup.width() > screen.availableGeometry().right():
                point = QPoint(point.x() - popup.width() + rect.width(), point.y())
            popup.move(point)
            self._filter_popup = popup
            _ToolPopupGuard(popup)
            popup.show()
            popup.raise_()
            return
        available = self.services.enemies.variants(
            category, self.everdark_toggle.isChecked(), self.query.text().casefold().strip())
        variants = [("全部", "全部"), *[(value or "-", value) for value in available]]

        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.destroyed.connect(self._on_filter_popup_destroyed)
        popup.setFixedSize(190, 54 + 34 * len(variants))
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        title = QLabel("变体")
        title.setObjectName("muted")
        layout.addWidget(title)
        choices = QListWidget()
        choices.setObjectName("affixChoices")
        choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label, value in variants:
            choice = QListWidgetItem(label)
            choice.setData(Qt.ItemDataRole.UserRole, value)
            choices.addItem(choice)
            if value == self.enemy_variant_value:
                choices.setCurrentItem(choice)
        layout.addWidget(choices, 1)

        def select_variant(choice: QListWidgetItem) -> None:
            self.enemy_variant_value = str(choice.data(Qt.ItemDataRole.UserRole))
            popup.close()
            self.render()

        choices.itemClicked.connect(select_variant)
        rect = self.filter_header.section_rect(getattr(self, "enemy_variant_column", 1))
        point = self.filter_header.mapToGlobal(rect.bottomLeft())
        screen = QApplication.screenAt(point)
        if screen and point.x() + popup.width() > screen.availableGeometry().right():
            point = QPoint(point.x() - popup.width() + rect.width(), point.y())
        popup.move(point)
        self._filter_popup = popup
        _ToolPopupGuard(popup)
        popup.show()
        popup.raise_()

    def _open_transition_popup(self) -> None:
        if self.sinner_toggle.isChecked():
            return
        growth = self.overview.get("heroGrowth") or {}
        heroes = growth.get("heroes") or []
        if not heroes:
            return
        if self._filter_popup is not None and self._filter_popup.isVisible():
            self._filter_popup.close()
            return
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.destroyed.connect(self._on_filter_popup_destroyed)
        popup.setFixedSize(390, 520)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        head.addWidget(QLabel("角色转职(可叠加)"))
        head.addStretch(1)
        clear = filter_action("清空")
        head.addWidget(clear)
        layout.addLayout(head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(2)
        host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        boxes: list[tuple[str, SquareCheckBox]] = []
        for hero in heroes:
            for transition in hero["transitions"]:
                transition_id = str(transition["id"])
                box = SquareCheckBox(str(transition["label"]))
                box.setToolTip(str(transition.get("description") or ""))
                box.setChecked(transition_id in self.transition_active)
                host_layout.addWidget(box)
                boxes.append((transition_id, box))

        def refresh() -> None:
            self.transition_active = {transition_id for transition_id, box in boxes if box.isChecked()}
            self.render()

        for _, box in boxes:
            box.toggled.connect(refresh)
        clear.clicked.connect(lambda: [box.setChecked(False) for _, box in boxes])
        rect = self.filter_header.section_rect(0)
        point = self.filter_header.mapToGlobal(rect.bottomLeft())
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        self._filter_popup = popup
        _ToolPopupGuard(popup)
        popup.show()
        popup.raise_()

    def _on_filter_popup_destroyed(self) -> None:
        self._filter_popup = None
