from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.gui.dialogs import exception_payload, show_app_dialog
from app.gui.widgets import (
    AffixPicker,
    BasePage,
    card,
    CardShadow,
    heading,
    help_button,
    price_field,
    primary,
    scroll_page,
    SquareCheckBox,
    title_with_icon,
    weapon_slot_pixmap,
)
from app.services import AppServices

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class MerchantPage(BasePage):
    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 20, 18, 18)
        root.setSpacing(10)
        root.addWidget(title_with_icon("诚实商人", "MENU_MAP_25.png", window.root, centered=True))

        status_row = QHBoxLayout()
        self.container_line = QLabel("regulation.bin版本：校验中")
        self.container_line.setObjectName("muted")
        status_row.addStretch(1)
        status_row.addWidget(self.container_line)
        status_row.addStretch(1)
        root.addLayout(status_row)

        self.simple_filter_states = {
            "normal": {"showConflicts": True, "excludedCategories": set(), "panelVisible": True},
            "deepPositive": {"showConflicts": True, "excludedCategories": set(), "panelVisible": True},
            "deepNegative": {"showConflicts": True, "excludedCategories": set(), "panelVisible": True},
        }
        self.simple_page = self._build_simple()
        root.addWidget(self.simple_page, 1)

        self.changes: list[dict] = []
        self._running = False
        self._launch_timer = QTimer(self)
        self._launch_timer.setInterval(2000)
        self._launch_timer.timeout.connect(self._refresh_running)
        self._running_check_pending = False

    # ---------- simple mode ----------
    def _build_simple(self) -> QWidget:
        area, body, outer = scroll_page()
        body.setMaximumWidth(1420)
        # The card pages below carry the side margin themselves, leaving room for the cards' shadows.
        shadow_room = 16
        outer.setContentsMargins(18 - shadow_room, 24, 18 - shadow_room, 36)
        wrap = QWidget()
        QVBoxLayout(wrap).addWidget(area)

        era_row = QHBoxLayout()
        era_row.setContentsMargins(shadow_room, 0, shadow_room, 0)
        era_row.setSpacing(10)
        era_row.addWidget(heading("修改配置"))
        era_tabs = QWidget()
        era_tabs.setObjectName("modeTabs")
        era_layout = QHBoxLayout(era_tabs)
        era_layout.setContentsMargins(3, 3, 3, 3)
        era_layout.setSpacing(3)
        self.simple_era_group = QButtonGroup(self)
        self.simple_era_group.setExclusive(True)
        for text, value, tip in (("原版池", "old", "DLC 之前的商店池(游戏中标为 1.02 前)"),
                                 ("DLC 池", "new", "当前的商店池，含 DLC 角色词条(游戏中标为 1.02 后)")):
            button = QPushButton(text)
            button.setObjectName("modeTab")
            button.setCheckable(True)
            button.setChecked(value == "new")
            button.setProperty("value", value)
            button.setToolTip(tip)
            button.setFixedWidth(82)
            self.simple_era_group.addButton(button)
            era_layout.addWidget(button)
        era_row.addWidget(era_tabs)
        era_row.addStretch(1)
        outer.addLayout(era_row)

        self.simple_holders: dict[str, dict] = {"old": {True: None, False: None},
                                                "new": {True: None, False: None}}
        self.simple_era_stack = QStackedWidget()
        for use_new in (False, True):
            page = QWidget()
            columns = QHBoxLayout(page)
            columns.setContentsMargins(shadow_room, 12, shadow_room, 20)
            columns.setSpacing(14)
            columns.addLayout(self._build_simple_side(True, use_new), 1)
            columns.addLayout(self._build_simple_side(False, use_new), 1)
            self.simple_era_stack.addWidget(page)
            for normal in (True, False):
                CardShadow(self.simple_holders["new" if use_new else "old"][normal]["frame"])
        outer.addWidget(self.simple_era_stack)
        self.simple_era_stack.setCurrentIndex(1 if self._active_era() == "new" else 0)
        self.simple_era_group.buttonClicked.connect(self._simple_era_changed)

        actions = QHBoxLayout()
        actions.setContentsMargins(shadow_room, 0, shadow_room, 0)
        actions.setSpacing(10)
        # Launching regenerates the Mod, so it is the only action until the game this app started runs;
        # then changes are applied to that game live and it can be closed from here.
        self.launch_button = primary("启动 Mod")
        self.launch_button.clicked.connect(self._launch_simple)
        self.apply_button = primary("应用到游戏")
        self.apply_button.setToolTip("把当前配置写入运行中的游戏，重新抽取时生效")
        self.apply_button.clicked.connect(lambda: self._save_simple())
        self.apply_button.hide()
        self.stop_button = QPushButton("关闭游戏")
        self.stop_button.clicked.connect(self.stop_game)
        self.stop_button.hide()
        backups = QPushButton("查看存档备份")
        backups.setToolTip("到存档页查看“自动备份”：每次启动 Mod 前都会在这里保留本机存档")
        backups.clicked.connect(self._show_backups)
        self.reset_button = QPushButton("重置参数")
        self.reset_button.setObjectName("danger")
        self.reset_button.clicked.connect(self._reset_parameter)
        for button in (self.launch_button, self.apply_button, self.stop_button, backups, self.reset_button):
            actions.addWidget(button)
        actions.addStretch(1)
        self.simple_summary = QLabel("尚未生成方案")
        self.simple_summary.setObjectName("muted")
        actions.addWidget(self.simple_summary)
        outer.addLayout(actions)
        outer.addStretch()
        return wrap

    def _active_era(self) -> str:
        return str(self.simple_era_group.checkedButton().property("value"))

    def _era_summary(self) -> str:
        return f"当前编辑：{'DLC 池' if self._active_era() == 'new' else '原版池'} · 普通 / 深夜"

    def _holder(self, normal: bool, era: str | None = None) -> dict:
        return self.simple_holders[era or self._active_era()][normal]

    def _simple_era_changed(self, *_args) -> None:
        era = self._active_era()
        self.simple_era_stack.setCurrentIndex(1 if era == "new" else 0)
        for normal in (True, False):
            holder = self._holder(normal, era)
            self._refresh_simple_state(holder, normal)
        self.simple_summary.setText(self._era_summary())

    def _build_simple_side(self, normal: bool, use_new: bool) -> QVBoxLayout:
        card_frame = card()
        layout = QVBoxLayout(card_frame)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(9)
        product_row = QHBoxLayout()
        product_row.setSpacing(13)
        stone_icon = QLabel()
        stone_icon.setObjectName("merchantStoneIcon")
        stone_icon.setFixedSize(76, 76)
        stone_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stone_icon_id = 19200 if normal else 19201
        stone_path = self.asset(f"assets/relic-icons/{stone_icon_id}.png")
        frame_path = self.asset("assets/game/simulator/MENU_In_bg_09.png")
        if Path(stone_path).exists() and Path(frame_path).exists():
            stone_icon.setPixmap(weapon_slot_pixmap(frame_path, stone_path, rarity=1, size=76))
        product_row.addWidget(stone_icon, 0, Qt.AlignmentFlag.AlignTop)
        product_details = QVBoxLayout()
        product_details.setContentsMargins(0, 0, 0, 0)
        product_details.setSpacing(4)
        heading_row = QHBoxLayout()
        heading_row.setSpacing(8)
        heading_row.addWidget(heading("情景原石" if normal else "暗淡情景原石"))
        heading_row.addWidget(help_button(
            "定制小壶商人售卖的情景原石大小与词条。" if normal else
            "自由选择深夜词条，需配负面时自动显示负面词条选择框。"
        ))
        heading_row.addStretch(1)
        product_details.addLayout(heading_row)
        era = "new" if use_new else "old"
        holder = {"frame": card_frame, "normal": normal, "era": era,
                  "pickers": {}, "labels": {}, "icons": {}, "colors": [], "price": None,
                  "negativePickers": {},
                  "negativeIcons": {}, "negativeGroups": {}, "state": None, "lastConflict": ""}
        price_row = QHBoxLayout()
        price_row.addWidget(QLabel("商店价格"))
        icon = QLabel()
        path = self.asset("assets/currency-icons/murk.png")
        if Path(path).exists():
            icon.setPixmap(QPixmap(path).scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        price = price_field(1)
        icon.setFixedSize(34, 34)
        price_row.addWidget(icon)
        price_row.addWidget(price)
        price_row.addStretch(1)
        product_details.addLayout(price_row)
        product_row.addLayout(product_details, 1)
        layout.addLayout(product_row)
        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("颜色"))
        color_boxes: list[SquareCheckBox] = []
        for color_id, (text, hex_color) in enumerate((("红", "#e0526b"), ("蓝", "#3f9cd6"), ("黄", "#e0bc48"), ("绿", "#46b878"))):
            box = SquareCheckBox(text)
            box.setChecked(True)
            box.set_text_color(QColor(hex_color))
            color_row.addWidget(box)
            color_boxes.append(box)
        color_row.addStretch(1)
        layout.addLayout(color_row)
        if normal:
            pools = (("普通池 100/110", "a"), ("普通池 200/210", "b"), ("普通池 300/310", "c"))
        else:
            pools = (("深夜词条", "a"), ("深夜词条", "b"), ("深夜词条", "c"))
        pickers: dict[str, AffixPicker] = {}
        labels: dict[str, QLabel] = {}
        icons: dict[str, QLabel] = {}
        negative_pickers: dict[str, AffixPicker] = {}
        negative_icons: dict[str, QLabel] = {}
        negative_groups: dict[str, QWidget] = {}
        for slot, (pool_tip, key) in enumerate(pools):
            row_label = QLabel(f'<b>词条 {slot + 1}：</b><span style="color:#d1d3d8">未选择</span>')
            row_label.setObjectName("affixRowLabel")
            row_label.setToolTip(pool_tip)
            layout.addWidget(row_label)
            labels[key] = row_label
            picker_row = QHBoxLayout()
            picker_row.setSpacing(8)

            positive_group = QWidget()
            positive_layout = QHBoxLayout(positive_group)
            positive_layout.setContentsMargins(0, 0, 0, 0)
            positive_layout.setSpacing(7)
            affix_icon = QLabel()
            affix_icon.setObjectName("affixIconBox")
            affix_icon.setFixedSize(34, 34)
            affix_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            picker = AffixPicker("随机" if normal else "随机(无负面)")
            picker.set_current(-1 if normal else -3, emit=False)
            picker.filter_state = self.simple_filter_states["normal" if normal else "deepPositive"]
            picker.setMinimumHeight(38)
            picker.warning_path = self.asset("assets/warning.png")
            picker.disable_conflicts = True
            picker.setToolTip(pool_tip)
            picker.affixSelected.connect(lambda _value, h=holder, p=picker, neg=False: self._validate_simple_pick(h, p, neg))
            pickers[key] = picker
            icons[key] = affix_icon
            positive_layout.addWidget(affix_icon)
            positive_layout.addWidget(picker, 1)
            picker_row.addWidget(positive_group, 1)
            if not normal:
                negative_group = QWidget()
                negative_layout = QHBoxLayout(negative_group)
                negative_layout.setContentsMargins(0, 0, 0, 0)
                negative_layout.setSpacing(7)
                negative_icon = QLabel()
                negative_icon.setObjectName("affixIconBox")
                negative_icon.setFixedSize(34, 34)
                negative_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
                negative = AffixPicker("随机")
                negative.filter_state = self.simple_filter_states["deepNegative"]
                negative.setMinimumHeight(38)
                negative.warning_path = self.asset("assets/warning.png")
                negative.disable_conflicts = True
                negative.affixSelected.connect(lambda _value, h=holder, p=negative, neg=True: self._validate_simple_pick(h, p, neg))
                negative_pickers[key] = negative
                negative_icons[key] = negative_icon
                negative_groups[key] = negative_group
                negative_layout.addWidget(negative_icon)
                negative_layout.addWidget(negative, 1)
                negative_group.hide()
                picker_row.addWidget(negative_group, 1)
            layout.addLayout(picker_row)
        card_actions = QHBoxLayout()
        reset = QPushButton("重置词条")
        reset.setObjectName("filterAction")
        reset.setMinimumWidth(86)
        reset.setMaximumWidth(110)
        reset.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        reset.clicked.connect(lambda _=None, h=holder: self._simple_reset_side(h, bool(h["normal"])))
        card_actions.addWidget(reset)
        card_actions.addStretch(1)
        layout.addLayout(card_actions)
        state = QLabel("未选择")
        state.setObjectName("muted")
        layout.addWidget(state)
        layout.addStretch(1)
        holder.update({"pickers": pickers, "labels": labels, "icons": icons, "colors": color_boxes, "price": price,
                       "negativePickers": negative_pickers, "negativeIcons": negative_icons,
                       "negativeGroups": negative_groups, "state": state})
        self.simple_holders[era][normal] = holder
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        # The card fills the row, so the two sides of a pool end level.
        column.addWidget(card_frame)
        return column

    def _sync_simple_negative_slots(self, holder: dict) -> None:
        if not self.services:
            return
        for key, picker in holder["negativePickers"].items():
            choice = int(holder["pickers"][key].currentData())
            paired = self.services.merchant.deep_slot_kind(choice) is True
            holder["negativeGroups"][key].setVisible(paired)
            if not paired:
                picker.set_current(-1, emit=False)
                holder["negativeIcons"][key].clear()

    def _validate_simple_pick(self, holder: dict, picker: AffixPicker, is_negative: bool) -> None:
        if not self.services:
            return
        chosen = int(picker.currentData() or -1)
        group_values = holder["negativePickers"].values() if is_negative else holder["pickers"].values()
        group = [int(p.currentData() or -1) for p in group_values if p is not picker]
        others = [value for value in group if value > 0]
        if chosen > 0:
            if chosen in others or (not is_negative and self.services.catalog.cannot_coexist(chosen, others)):
                picker.set_current(-1 if is_negative or holder["normal"] else -3, emit=False)
                holder["lastConflict"] = "冲突词条已禁止选择"
            else:
                holder["lastConflict"] = ""
        else:
            holder["lastConflict"] = ""
        self._refresh_simple_state(holder, bool(holder["normal"]))

    def _simple_reset_side(self, holder: dict, normal: bool) -> None:
        for picker in holder["pickers"].values():
            picker.set_current(-1 if normal else -3, emit=False)
        for picker in holder["negativePickers"].values():
            picker.set_current(-1, emit=False)
        holder["lastConflict"] = ""
        self._refresh_simple_state(holder, normal)

    def _fill_simple_pool_options(self, holder: dict, normal: bool, use_new: bool) -> None:
        if not self.services:
            return
        if normal:
            pool_ids = (110 if use_new else 100, 210 if use_new else 200, 310 if use_new else 300)
            for picker, pool_id in zip(holder["pickers"].values(), pool_ids):
                self._fill_picker(picker, pool_id, positive_only=True)
        else:
            deep_options = [
                item for item in self.services.catalog.affix_options()
                if not item["isCurse"] and set(map(int, item["poolIds"])) & {2_000_000, 2_100_000, 2_200_000}
            ]
            for picker in holder["pickers"].values():
                picker.set_options([
                    {"id": -3, "name": "随机(无负面)", "category": "随机"},
                    {"id": -2, "name": "随机(有负面)", "category": "随机"},
                    *deep_options,
                ])
            for picker in holder["negativePickers"].values():
                self._fill_picker(picker, 3_000_000, positive_only=False)
        for picker in holder["pickers"].values():
            picker.tone_resolver = lambda effect_id, h=holder, p=picker: self._simple_candidate_tone(h, p, False, effect_id)
        for picker in holder["negativePickers"].values():
            picker.tone_resolver = lambda effect_id, h=holder, p=picker: self._simple_candidate_tone(h, p, True, effect_id)

    def _fill_picker(self, picker: AffixPicker, pool_id: int, positive_only: bool) -> None:
        options = [{"id": -1, "name": "随机", "category": "随机"}]
        for item in self.services.catalog.affix_options():
            if int(pool_id) not in item["poolIds"]:
                continue
            if positive_only and item["isCurse"]:
                continue
            if not positive_only and not item["isCurse"]:
                continue
            options.append(item)
        picker.set_options(options)

    def _simple_candidate_tone(self, holder: dict, picker: AffixPicker, is_negative: bool,
                               effect_id: int) -> tuple[QColor, str]:
        if not self.services:
            return QColor("#e8e8ed"), ""
        group = holder["negativePickers"].values() if is_negative else holder["pickers"].values()
        others = [int(item.currentData() or -1) for item in group if item is not picker]
        others = [value for value in others if value > 0]
        if effect_id <= 0:
            return QColor("#e8e8ed"), ""
        conflict = effect_id in others or (not is_negative and self.services.catalog.cannot_coexist(effect_id, others))
        if conflict:
            return QColor("#ff929f"), "与同一块遗物上已选词条不能共存；该选项不可选择"
        return QColor("#e8e8ed"), ""

    def _refresh_simple_picker_visuals(self, holder: dict) -> None:
        if not self.services:
            return
        for slot, (key, picker) in enumerate(holder["pickers"].items()):
            effect_id = int(picker.currentData() or -1)
            item = self.services.catalog.affix_by_id.get(effect_id)
            label = holder["labels"][key]
            icon = holder["icons"][key]
            if not item:
                random_name = {-2: "随机(有负面)", -3: "随机(无负面)"}.get(effect_id, "随机")
                label.setText(f'<b>词条 {slot + 1}：</b><span style="color:#d1d3d8">{random_name}</span>')
                icon.clear()
                continue
            label.setText(f'<b>词条 {slot + 1}：</b><span style="color:#d1d3d9">#{effect_id}</span>')
            icon_path = self.asset(str(item.get("icon") or ""))
            if icon_path and Path(icon_path).exists():
                icon.setPixmap(QPixmap(icon_path).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation))
            else:
                icon.clear()
        for key, picker in holder["negativePickers"].items():
            effect_id = int(picker.currentData() or -1)
            item = self.services.catalog.affix_by_id.get(effect_id)
            icon = holder["negativeIcons"][key]
            icon_path = self.asset(str(item.get("icon") or "")) if item else ""
            if icon_path and Path(icon_path).exists():
                icon.setPixmap(QPixmap(icon_path).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation))
            else:
                icon.clear()

    def _refresh_simple_state(self, holder: dict, normal: bool) -> None:
        self._sync_simple_negative_slots(holder)
        self._refresh_simple_picker_visuals(holder)
        filled = [int(picker.currentData() or -1) for picker in holder["pickers"].values()]
        present = [value for value in filled if value > 0]
        status = f"已指定 {len(present)} 条正面词条"
        if not normal and self.services:
            count = sum(self.services.merchant.deep_slot_kind(value) for value in filled)
            status += f" · {count} 负面池"
        holder["state"].setText(status)
        holder["state"].setStyleSheet("")
        if holder.get("lastConflict"):
            holder["state"].setText(holder["lastConflict"])
            holder["state"].setStyleSheet("color:#ffc4cb")
            return
        if normal and len(present) == 3 and self.services:
            result = self.services.catalog.check_affix_combo(filled)
            if result["status"] == "order":
                holder["state"].setText("顺序将自动校正")
                holder["state"].setStyleSheet("color:#ecd185")
            elif result["legal"]:
                holder["state"].setText("组合合法")
                holder["state"].setStyleSheet("color:#8de8bd")

    def _collect_simple_options(self) -> dict:
        era = self._active_era()
        normal = self._holder(True, era)
        deep = self._holder(False, era)

        def side_options(holder, negative: bool) -> dict:
            colors = [index for index, box in enumerate(holder["colors"]) if box.isChecked()]
            affixes = {"positives": {}, "negatives": {}} if negative else {}
            for slot, picker in enumerate(holder["pickers"].values()):
                value = int(picker.currentData() or -1)
                if value not in (-1, 0):
                    (affixes["positives"] if negative else affixes)[slot] = value
            if negative:
                for slot, picker in enumerate(holder["negativePickers"].values()):
                    value = int(picker.currentData() or -1)
                    if value not in (-1, 0):
                        affixes["negatives"][slot] = value
            return {
                "useNew": era == "new",
                "colors": colors,
                "price": self._price_value(holder["price"]),
                "affixes": affixes,
            }

        return {"era": era, "normal": side_options(normal, False), "deep": side_options(deep, True)}

    @staticmethod
    def _price_value(field: QLineEdit) -> int:
        text = field.text().strip()
        if not re.fullmatch(r"[1-9]\d{0,3}", text):
            raise ValueError("商店价格必须是 1–9999 的自然数")
        return int(text)

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        self.show_status(boot["merchant"]["container"])
        for era, use_new in (("old", False), ("new", True)):
            for normal in (True, False):
                holder = self.simple_holders[era][normal]
                self._fill_simple_pool_options(holder, normal, use_new)
                self._refresh_simple_state(holder, normal)
        self.simple_summary.setText(self._era_summary())
        self._launch_timer.start()

    def preview(self) -> None:
        if not self.services:
            return
        try:
            result = self.services.merchant.build_simple_plan(self._collect_simple_options())
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except Exception as exc:
            return self.window_ref.show_task_error("生成变更预览", exception_payload(exc))
        self.changes = result["changes"]
        summary = result["summary"]
        self.simple_summary.setText(
            f"{summary['itemChanges']} 项遗物权重 · {summary['affixChanges']} 项词条配置 · "
            f"{summary['priceChanges']} 项价格 · 共 {len(self.changes)} 项"
        )

    def show_status(self, status: dict) -> None:
        self.container_line.setText(f"regulation.bin版本：{status.get('regulationVersion', '未知')}")

    def _save_simple(self) -> None:
        if not self.services:
            return
        try:
            result = self.services.merchant.build_simple_plan(self._collect_simple_options())
            self.changes = result["changes"]
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except Exception as exc:
            return self.window_ref.show_task_error("整理诚实商人修改方案", exception_payload(exc))

        def task() -> dict:
            if self.services.mod_manager.is_running():
                # A live memory update should be Smithbox-fast. Persist the
                # complete plan immediately, but do not decrypt/re-encrypt a
                # regulation.bin before touching memory. The next Mod launch
                # regenerates the binary from the current controls as usual.
                staged = self.services.mod_manager.write_changes(self.changes)
                try:
                    hot = self.services.mod_manager.hot_apply(self.changes)
                except Exception as exc:
                    hot = {"error": exception_payload(exc)}
                return {"staged": str(staged), "hot": hot}
            return {"generated": self.services.mod_manager.generate(self.changes)}

        def done(result: dict) -> None:
            generated = result.get("generated")
            message = (f"已保存修改到隔离 Mod({generated['changed']} 个字段)" if generated else
                       "修改方案已保存")
            hot_failed = False
            if result.get("hot"):
                hot_failed = isinstance(result["hot"], dict) and bool(result["hot"].get("error"))
                message += (" · 当前会话内存已验证写入；重新抽取时生效" if not hot_failed else
                            " · 热更新未完成")
            self.window_ref.finish_notice(message, error=hot_failed)
            self._refresh_status_line()
            if hot_failed:
                self.window_ref.show_task_error("热更新当前游戏", result["hot"]["error"])

        self.window_ref.run_task(task, done, "应用到游戏", progress_notice="正在应用修改…", busy=(self.apply_button,))

    def _launch_simple(self) -> None:
        if not self.services:
            return
        if self.services.mod_manager.is_running():
            return self.window_ref.notify("me3 正在运行中", True)

        try:
            result = self.services.merchant.build_simple_plan(self._collect_simple_options())
            changes = list(result["changes"])
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except Exception as exc:
            return self.window_ref.show_task_error("整理诚实商人修改方案", exception_payload(exc))

        def task() -> dict:
            game = self.services.game_resources.require_game()
            generated = self.services.mod_manager.generate(changes)
            backup = None
            save_path = self.services.settings.get("savePath", "")
            if save_path and Path(save_path).is_file():
                backup = self.services.save_manager.backup_before_launch(save_path)
            launched = self.services.mod_manager.launch(game / "nightreign.exe")
            return {"generated": generated, "backup": backup, "launch": launched}

        def done(result: dict) -> None:
            notices = []
            if result.get("backup"):
                notices.append("启动前存档备份成功")
            notices.append(f"Mod 启动成功 · PID {result['launch']['pid']}")
            self.window_ref.notify_sequence(notices)
            self._refresh_running()
            self._refresh_status_line()

        self.window_ref.run_task(task, done, "启动 Mod", progress_notice="正在生成并启动 Mod…", busy=(self.launch_button,))

    def _refresh_running(self) -> None:
        if not self.services or self._running_check_pending:
            return
        self._running_check_pending = True
        self.window_ref.run_task(
            self.services.mod_manager.is_running,
            self._apply_running_state,
            "检测游戏状态",
            quiet=True,
        )

    def _apply_running_state(self, running: bool) -> None:
        self._running_check_pending = False
        if running == self._running:
            return
        self._running = running
        self.launch_button.setVisible(not running)
        self.apply_button.setVisible(running)
        self.stop_button.setVisible(running)
        self.window_ref.update_game_status()

    def _refresh_status_line(self) -> None:
        if self.services:
            self.window_ref.run_task(self.services.mod_manager.status, self.show_status, "刷新容器", quiet=True)

    def _show_backups(self) -> None:
        if not self.services:
            return
        save_page = self.window_ref.save_page
        save_page.show_category(self.services.save_manager.AUTOMATIC_CATEGORY)
        self.window_ref.nav_group.button(self.window_ref.pages.index(save_page)).click()

    def _reset_parameter(self) -> None:
        if not self.services:
            return
        if not show_app_dialog(
            self, "重置参数", "把隔离 Mod 的 regulation.bin 重置为原版，不会改动游戏目录。",
            kind="question", confirm_text="继续重置", cancel_text="取消",
        ):
            return
        self.window_ref.run_task(self.services.mod_manager.reset_generated,
                                 lambda result: (self.window_ref.notify("参数表已重置为原版"), self._refresh_status_line()),
                                 "重置参数", busy=(self.reset_button,))

    def stop_game(self) -> None:
        if not self.services or not show_app_dialog(
            self, "关闭游戏", "关闭由本程序启动的游戏？尚未保存的进度可能丢失。",
            kind="question", confirm_text="关闭游戏", cancel_text="取消",
        ):
            return
        self.window_ref.run_task(self.services.mod_manager.stop_game,
                                 lambda _result: (self.window_ref.notify("游戏进程已关闭"), self._refresh_running()),
                                 "关闭游戏", busy=(self.stop_button, self.apply_button))
