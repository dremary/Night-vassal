from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.core.enemy_catalog import EnemyCatalog
from app.gui.widgets import AffixPicker, SquareCheckBox, StableComboBox


class EnemyConfiguration(QWidget):
    changed = Signal()
    ELEMENTS = (("physical", "普通"), ("strike", "打击"), ("slash", "斩击"), ("pierce", "突刺"),
                ("magic", "魔力"), ("fire", "火"), ("lightning", "雷"), ("holy", "圣"))

    def __init__(self, icon_root):
        super().__init__()
        self.catalog: EnemyCatalog | None = None
        self.rows: list[dict] = []
        self.debuff_options: list[dict] = []
        self.debuff_rows: list[tuple[QWidget, AffixPicker]] = []
        self.icon_root = icon_root
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(10)
        selectors = QHBoxLayout()
        self.category = StableComboBox()
        self.category.addItem("自定义", None)
        for category in EnemyCatalog.CATEGORIES:
            self.category.addItem(category, category)
        self.variant = StableComboBox()
        self.variant.addItem("全部", "全部")
        selectors.addWidget(self.category)
        selectors.addWidget(self.variant, 1)
        self.enemy = StableComboBox()
        self.enemy.setMaxVisibleItems(18)
        selectors.addWidget(self.enemy, 2)
        layout.addLayout(selectors)
        modes = QHBoxLayout()
        self.mutation = SquareCheckBox("突变")
        self.everdark = SquareCheckBox("永夜")
        self.condemned = SquareCheckBox("灾域")
        for box in (self.mutation, self.everdark, self.condemned):
            modes.addWidget(box)
            box.toggled.connect(lambda checked, owner=box: self._mode_changed(owner, checked))
        modes.addStretch(1)
        self.depth = StableComboBox()
        self.depth.addItem("无深度", 0)
        for depth in range(1, 6):
            self.depth.addItem(f"深度 {depth}", depth)
        self.depth.currentIndexChanged.connect(self._load_values)
        modes.addWidget(self.depth)
        layout.addLayout(modes)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.hp = self._number(1, 100_000_000, 10000, 0)
        self.stance = self._number(0, 100_000, 100, 1)
        for row, (name, control) in enumerate((("血量", self.hp), ("韧性", self.stance))):
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(control, row, 1, 1, 3)
        caption = QLabel("各属性吸收率 (1.0 为标准承伤)")
        caption.setObjectName("muted")
        caption.setWordWrap(True)
        grid.addWidget(caption, 2, 0, 1, 4)
        self.resistances: dict[str, QDoubleSpinBox] = {}
        for index, (key, name) in enumerate(self.ELEMENTS):
            control = self._number(0, 11, 1, 3)
            row, pair = divmod(index, 2)
            label = QLabel(name)
            visual = {"magic": (40121, "#69bfff"), "fire": (40122, "#ff6b6b"),
                      "lightning": (40123, "#ffe568"), "holy": (40124, "#f0a45b")}.get(key)
            if visual:
                label.setText(f'<img src="{(self.icon_root / f"assets/game/status/MENU_MenuIcon_{visual[0]:05d}.png").as_uri()}" '
                              f'width="18" height="18"> <span style="color:{visual[1]}">{name}</span>')
            grid.addWidget(label, row + 3, pair * 2)
            grid.addWidget(control, row + 3, pair * 2 + 1)
            self.resistances[key] = control
        layout.addLayout(grid)
        conditions = QGridLayout()
        conditions.setHorizontalSpacing(10)
        conditions.setVerticalSpacing(6)
        conditions.addWidget(QLabel("种族"), 0, 0)
        conditions.addWidget(QLabel("异常"), 1, 0)
        self.species = {name: SquareCheckBox(name) for name in ("普通龙", "古龙", "死诞者", "虚空生物")}
        for column, box in enumerate(self.species.values(), 1):
            conditions.addWidget(box, 0, column)
            conditions.setColumnStretch(column, 1)
            box.toggled.connect(self.changed)
        self.statuses = {name: SquareCheckBox(name) for name in ("中毒", "腐败", "冻伤", "出血")}
        visuals = {"中毒": (40130, "#6fd58b"), "腐败": (40131, "#a84b55"),
                   "冻伤": (40134, "#9edcf5"), "出血": (40132, "#d04452")}
        for column, (name, box) in enumerate(self.statuses.items(), 1):
            icon_id, color = visuals[name]
            box.setIcon(QIcon(str(self.icon_root / f"assets/game/status/MENU_MenuIcon_{icon_id:05d}.png")))
            box.setIconSize(QSize(18, 18))
            box.set_text_color(QColor(color))
            conditions.addWidget(box, 1, column)
            box.toggled.connect(self.changed)
        layout.addLayout(conditions)
        self.statuses["冻伤"].setToolTip("启用冻伤状态时，同时计入冻伤自身的承伤提升。")
        debuff_header = QHBoxLayout()
        debuff_header.addWidget(QLabel("敌方负面效果"))
        debuff_header.addStretch(1)
        add = QPushButton("＋ 添加")
        add.setObjectName("filterAction")
        add.clicked.connect(self.add_debuff)
        debuff_header.addWidget(add)
        layout.addLayout(debuff_header)
        self.debuff_layout = QVBoxLayout()
        self.debuff_layout.setSpacing(6)
        layout.addLayout(self.debuff_layout)
        layout.addStretch(1)
        self.category.currentIndexChanged.connect(self._category_changed)
        self.variant.currentIndexChanged.connect(self._refresh_choices)
        self.enemy.currentIndexChanged.connect(self._load_values)

    def _number(self, minimum: float, maximum: float, value: float, decimals: int) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setDecimals(decimals)
        control.setRange(minimum, maximum)
        control.setValue(value)
        control.setObjectName("simRuneInput")
        control.valueChanged.connect(self.changed)
        return control

    def set_catalog(self, catalog: EnemyCatalog, debuffs: list[dict]) -> None:
        self.catalog = catalog
        self.debuff_options = debuffs
        self._category_changed()

    def _category_changed(self) -> None:
        if self.catalog is None:
            return
        category = self.category.currentData()
        if category is None:
            self.hp.setValue(10000)
            self.stance.setValue(100)
            for control in self.resistances.values():
                control.setValue(1)
            for box in self.species.values():
                box.setChecked(False)
        self.variant.blockSignals(True)
        self.variant.clear()
        self.variant.addItem("全部", "全部")
        if category is not None:
            for value in self.catalog.variants(category):
                self.variant.addItem(value.translate(str.maketrans("（）", "()")), value)
        self.variant.blockSignals(False)
        self.variant.setEnabled(category not in (None, "夜王"))
        self._refresh_choices()

    def _mode_changed(self, owner: SquareCheckBox, checked: bool) -> None:
        if checked and owner in (self.mutation, self.condemned):
            other = self.condemned if owner is self.mutation else self.mutation
            other.blockSignals(True)
            other.setChecked(False)
            other.blockSignals(False)
        self._refresh_choices()

    def _refresh_choices(self) -> None:
        if self.catalog is None:
            return
        category = self.category.currentData()
        previous = self.enemy.currentData()
        previous_item = self.rows[self.enemy.currentIndex()] if self.enemy.currentIndex() >= 0 else None
        self.rows = self.catalog.filter(category, self.variant.currentData() or "全部", self.everdark.isChecked(),
                                        mutation=self.mutation.isChecked(), condemned=self.condemned.isChecked()) if category else []
        self.enemy.blockSignals(True)
        self.enemy.clear()
        for index, row in enumerate(self.rows):
            self.enemy.addItem(str(row["name"]).translate(str.maketrans("（）", "()")), (row["npcId"], row.get("variant", ""), row.get("form", "")))
        found = self.enemy.findData(previous)
        if found < 0 and category == "夜王" and previous_item:
            found = next((index for index, row in enumerate(self.rows)
                          if row.get("lordId") == previous_item.get("lordId")
                          and row.get("componentOrder") == previous_item.get("componentOrder")), -1)
        self.enemy.setCurrentIndex(max(0, found) if self.rows else -1)
        self.enemy.blockSignals(False)
        self.enemy.setEnabled(category is not None)
        self._load_values()

    def _load_values(self) -> None:
        if self.catalog is None:
            return
        category = self.category.currentData()
        item = self.rows[self.enemy.currentIndex()] if self.enemy.currentIndex() >= 0 else None
        custom = category is None
        modes = {
            self.everdark: bool(item and category == "夜王" and any(
                row.get("form") == "永夜" and row.get("lordId") == item.get("lordId")
                for row in self.catalog.items)),
            self.mutation: bool(item and item.get("mutation") and not item.get("alwaysMutated")
                                and category not in ("守夜BOSS", "夜王", "突袭事件", "罪人")),
            self.condemned: bool(item and category == "小头目" and item.get("condemned")
                                 and not item.get("alwaysMutated")),
        }
        reset = False
        for box, available in modes.items():
            box.setEnabled(available)
            if not available and box.isChecked():
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
                reset = True
        if reset:
            self._refresh_choices()
            return
        controls = [self.hp, self.stance, *self.resistances.values(), *self.species.values()]
        for control in controls:
            control.blockSignals(True)
            control.setEnabled(custom)
        if item:
            depth = int(self.depth.currentData())
            profile = self.catalog.data["depthProfiles"][str(item["depthCorrectionId"])][depth]
            self.hp.setValue(float(item["hp"][depth]))
            self.stance.setValue(float(item["stance"] or 0))
            for key, control in self.resistances.items():
                control.setValue(float(item["damageTaken"][key]) * float(profile["damageTakenRates"][key]))
            for name, box in self.species.items():
                box.setChecked(name in item["species"])
        for control in controls:
            control.blockSignals(False)
        self.changed.emit()

    def add_debuff(self) -> None:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        picker = AffixPicker("选择负面效果", icon_root=self.icon_root, reserve_icon=True)
        picker.setObjectName("simAffixPicker")
        picker.set_options(self.debuff_options)
        picker.warning_path = str(self.icon_root / "assets/warning.png")
        picker.disable_conflicts = True
        picker.tone_resolver = lambda candidate: self._debuff_tone(picker, candidate)
        picker.affixSelected.connect(lambda: self._debuff_changed(picker))
        remove = QPushButton("×")
        remove.setObjectName("miniRemove")
        remove.clicked.connect(lambda: self._remove_debuff(row))
        layout.addWidget(picker, 1)
        layout.addWidget(remove)
        self.debuff_layout.addWidget(row)
        self.debuff_rows.append((row, picker))

    def _debuff_tone(self, owner: AffixPicker, candidate: int) -> tuple[QColor, str]:
        option = next((row for row in self.debuff_options if row["id"] == candidate), None)
        if option:
            for _, picker in self.debuff_rows:
                if picker is owner:
                    continue
                other = next((row for row in self.debuff_options if row["id"] == picker.currentData()), None)
                if other and (candidate == other["id"] or set(option["conflictGroups"]).intersection(other["conflictGroups"])):
                    return QColor("#ff8d9b"), f"与{other['name']}不能共存"
        return QColor("#e8e8ed"), ""

    def _debuff_changed(self, picker: AffixPicker) -> None:
        if self._debuff_tone(picker, int(picker.currentData()))[1]:
            picker.set_current(-1, emit=False)
        self.changed.emit()

    def _remove_debuff(self, row: QWidget) -> None:
        self.debuff_rows = [pair for pair in self.debuff_rows if pair[0] is not row]
        self.debuff_layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self.changed.emit()

    def payload(self) -> dict:
        item = self.rows[self.enemy.currentIndex()] if self.enemy.currentIndex() >= 0 else None
        correction_id = str(item["depthCorrectionId"]) if item else "7710"
        profile = self.catalog.data["depthProfiles"][correction_id][int(self.depth.currentData())] if self.catalog else {}
        return {"hp": self.hp.value(), "stance": self.stance.value(), "damageMultiplier": 1,
                "poiseDamageRate": float(profile.get("poiseDamageRate", 1)),
                "damageTaken": {key: control.value() for key, control in self.resistances.items()},
                "species": [name for name, box in self.species.items() if box.isChecked()],
                "statuses": [name for name, box in self.statuses.items() if box.isChecked()],
                "debuffIds": [picker.currentData() for _, picker in self.debuff_rows if picker.currentData() > 0]}
