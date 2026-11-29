from __future__ import annotations

import random
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.gui.widgets import (
    AffixPicker,
    BasePage,
    card,
    CardShadow,
    check_pixmap,
    heading,
    help_button,
    PillStrip,
    reload_icon,
    scroll_page,
    title_with_icon,
    warning_icon,
)
from app.services import AppServices

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class RelicPage(BasePage):
    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        area, body, outer = scroll_page()
        body.setMaximumWidth(1120)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(area)

        intro = QWidget()
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(4, 0, 4, 8)
        intro_layout.setSpacing(8)
        intro_layout.addWidget(title_with_icon(
            "遗物合法性检验", "MENU_MAP_173.png", window.root, centered=True))

        self.nickname = "player"
        self.greeting = QLabel("正在载入本地资料…")
        self.greeting.setObjectName("relicGreeting")
        self.online = QLabel("正在查看渡夜人数……")
        self.online.setObjectName("relicOnline")
        for label in (self.greeting, self.online):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        intro_layout.addWidget(self.greeting)
        intro_layout.addWidget(self.online)

        quote_row = QHBoxLayout()
        quote_row.setSpacing(8)
        quote_row.addStretch(1)
        refresh = QPushButton()
        refresh.setObjectName("quoteRefresh")
        refresh.setIcon(reload_icon())
        refresh.setIconSize(QSize(19, 19))
        refresh.setFixedSize(36, 36)
        refresh.setToolTip("换一批台词")
        refresh.clicked.connect(self.refresh_quotes)
        quote_row.addWidget(refresh, 0, Qt.AlignmentFlag.AlignTop)
        self.quote_strip = PillStrip()
        self.quote_strip.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        quote_row.addWidget(self.quote_strip)
        quote_row.addStretch(1)
        intro_layout.addLayout(quote_row)
        outer.addWidget(intro)

        selector = card()
        selector.setFixedHeight(450)
        selector.setMinimumWidth(0)
        selector.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        selector_layout = QVBoxLayout(selector)
        selector_layout.setContentsMargins(26, 22, 26, 24)
        selector_layout.setSpacing(13)
        selector_top = QHBoxLayout()
        selector_top.addWidget(heading("选择词条"))
        selector_top.addWidget(help_button(
            "选择任意词条后，其他选择器会将不能共存的词条标为红色，但仍可选择。\n"
            "紫色文字表示仅属于深夜遗物；右上角会自动收敛为普通或深夜。\n"
            "存在负面表示所选深夜词条在游戏中会配对负面词条。\n"
            "选好后自动鉴定，一到三条分别对应小型、中型、大型遗物：绿色为合法，黄色为顺序错误，红色为非法。"
        ))
        selector_top.addStretch()
        self.normal_badge = QLabel("普通")
        self.normal_badge.setObjectName("familyBadge")
        self.normal_badge.setProperty("tone", "normal")
        self.deep_badge = QLabel("深夜")
        self.deep_badge.setObjectName("familyBadge")
        self.deep_badge.setProperty("tone", "deep")
        selector_top.addWidget(self.normal_badge)
        selector_top.addWidget(self.deep_badge)
        selector_layout.addLayout(selector_top)

        self.affix_boxes: list[AffixPicker] = []
        self.affix_labels: list[QLabel] = []
        self.affix_icons: list[QLabel] = []
        self.affix_curse_pills: list[QLabel] = []
        self.affix_options: dict[int, dict] = {}
        self.affix_filter_state = {
            "showConflicts": True, "excludedCategories": set(), "panelVisible": True,
        }
        self._populating = False
        for index in range(3):
            label = QLabel(f'<b>词条 {index + 1}：</b><span style="color:#d1d3d8">未选择</span>')
            label.setObjectName("affixRowLabel")
            label_row = QHBoxLayout()
            label_row.setSpacing(8)
            label_row.addWidget(label)
            curse_pill = QLabel("负面")
            curse_pill.setObjectName("negativePill")
            curse_pill.hide()
            label_row.addWidget(curse_pill)
            label_row.addStretch(1)
            selector_layout.addLayout(label_row)
            row = QHBoxLayout()
            row.setSpacing(10)
            icon = QLabel()
            icon.setObjectName("affixIconBox")
            icon.setProperty("filled", False)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.setFixedSize(52, 52)
            picker = AffixPicker(f"选择词条 {index + 1}")
            picker.filter_state = self.affix_filter_state
            picker.setFixedHeight(44)
            picker.affixSelected.connect(lambda _, i=index: self._selection_changed(i))
            row.addWidget(icon)
            row.addWidget(picker, 1)
            selector_layout.addLayout(row)
            self.affix_labels.append(label)
            self.affix_icons.append(icon)
            self.affix_curse_pills.append(curse_pill)
            self.affix_boxes.append(picker)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(10)
        random_button = QPushButton("随机组合")
        random_button.setObjectName("squareTool")
        random_button.setIcon(reload_icon())
        random_button.clicked.connect(self.random_combo)
        reset_button = QPushButton("重置")
        reset_button.setObjectName("squareTool")
        reset_button.clicked.connect(self.reset_combo)
        tools_row.addWidget(random_button)
        tools_row.addWidget(reset_button)
        tools_row.addStretch(1)
        selector_layout.addLayout(tools_row)

        self.result_card = card()
        self.result_card.setFixedHeight(450)
        self.result_card.setMinimumWidth(0)
        self.result_card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        result_layout = QVBoxLayout(self.result_card)
        result_layout.setContentsMargins(26, 22, 26, 24)
        result_layout.setSpacing(12)
        result_layout.addWidget(heading("鉴定结果"))
        self.result_box = QFrame()
        self.result_box.setObjectName("affixResultBox")
        self.result_box.setProperty("tone", "waiting")
        box_layout = QVBoxLayout(self.result_box)
        box_layout.setContentsMargins(16, 13, 16, 13)
        box_layout.setSpacing(6)
        head_row = QHBoxLayout()
        head_row.setSpacing(9)
        self.result_check = QLabel()
        self.result_check.setFixedSize(26, 26)
        self.result_check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_check.hide()
        self.result_headline = QLabel("等待选择词条")
        self.result_headline.setObjectName("resultHeadline")
        head_row.addWidget(self.result_check)
        head_row.addWidget(self.result_headline, 1)
        self.result_detail = QLabel("")
        self.result_detail.setObjectName("resultDetail")
        self.result_detail.setWordWrap(True)
        box_layout.addLayout(head_row)
        box_layout.addWidget(self.result_detail)
        self.issues_box = QWidget()
        issues_layout = QVBoxLayout(self.issues_box)
        issues_layout.setContentsMargins(0, 2, 0, 0)
        issues_layout.setSpacing(4)
        self.issues_box.hide()
        box_layout.addWidget(self.issues_box)
        self.result_box_layout = issues_layout
        result_layout.addWidget(self.result_box)
        self.order_title = QLabel("规范顺序")
        self.order_title.setObjectName("orderTitle")
        self.order_title.hide()
        result_layout.addWidget(self.order_title)
        self.order_rows: list[QLabel] = []
        for index in range(3):
            order_row = QLabel()
            order_row.setObjectName("orderRow")
            order_row.hide()
            result_layout.addWidget(order_row)
            self.order_rows.append(order_row)
        self.order_fix = QPushButton("按正确顺序排列")
        self.order_fix.setObjectName("primary")
        self.order_fix.clicked.connect(self.apply_correct_order)
        self.order_fix.hide()
        result_layout.addWidget(self.order_fix, 0, Qt.AlignmentFlag.AlignLeft)
        result_layout.addStretch(1)
        tools_row = QHBoxLayout()
        tools_row.setSpacing(14)
        tools_row.addWidget(selector, 1)
        tools_row.addWidget(self.result_card, 1)
        outer.addLayout(tools_row)
        for frame in (selector, self.result_card):
            CardShadow(frame)
        outer.addStretch()
        self.update_time(datetime.now())

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        self.nickname = boot["playerName"]
        self._set_quotes(boot["quotes"])
        options = [item for item in boot["affixOptions"] if not item["isCurse"] and services.catalog.affix_families(item["id"])]
        self.affix_options = {int(item["id"]): item for item in options}
        self._populating = True
        for index, picker in enumerate(self.affix_boxes):
            picker.set_options(options)
            picker.warning_path = self.asset("assets/warning.png")
            picker.tone_resolver = lambda effect_id, i=index: self._candidate_tone(i, effect_id)
            picker.set_current(-1, emit=False)
        self._populating = False
        self._selection_changed(-1)
        self.update_time(datetime.now())

    def update_time(self, now: datetime) -> None:
        greeting = self.services.greeting() if self.services else AppServices.greeting()
        self.greeting.setText(f"{greeting}，{self.nickname}")

    def set_online(self, payload: dict | None) -> None:
        self.online.setText(f"{int(payload['count']):,} 人正在渡夜" if payload and payload.get("count") else "正在查看渡夜人数……")

    def _set_quotes(self, quotes: list[str]) -> None:
        self.quote_strip.set_texts(quotes)

    def refresh_quotes(self) -> None:
        if self.services:
            self._set_quotes(self.services.random_quotes())

    def _selected_affixes(self) -> list[int]:
        return [int(combo.currentData() or -1) for combo in self.affix_boxes]

    def _set_badge_visible(self, badge: QLabel, visible: bool) -> None:
        badge.setVisible(visible)

    def _selection_changed(self, changed_index: int) -> None:
        if self._populating or not self.services:
            return
        selected = self._selected_affixes()
        for index, effect_id in enumerate(selected):
            item = self.affix_options.get(effect_id)
            icon = self.affix_icons[index]
            if not item:
                icon.clear()
                icon.setProperty("filled", False)
                icon.style().unpolish(icon)
                icon.style().polish(icon)
                self.affix_curse_pills[index].hide()
                self.affix_labels[index].setText(f'<b>词条 {index + 1}：</b><span style="color:#d1d3d8">未选择</span>')
                continue
            self.affix_labels[index].setText(f'<b>词条 {index + 1}：</b><span style="color:#d1d3d9">#{effect_id}</span>')
            self.affix_curse_pills[index].setVisible(bool(item.get("requiresCurse")))
            icon.setProperty("filled", True)
            icon.style().unpolish(icon)
            icon.style().polish(icon)
            icon_path = self.asset(item.get("icon", ""))
            if icon_path and Path(icon_path).exists():
                icon.setPixmap(QPixmap(icon_path).scaled(38, 38, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            else:
                icon.clear()

        self._refresh_option_tones(selected)
        filled = [value for value in selected if value not in (-1, 0)]
        possible = self.services.catalog.possible_families(filled)
        coexistence_invalid = not possible if filled else False
        if coexistence_invalid:
            self._set_badge_visible(self.normal_badge, False)
            self._set_badge_visible(self.deep_badge, False)
        elif possible == {"normal"}:
            self._set_badge_visible(self.normal_badge, True)
            self._set_badge_visible(self.deep_badge, False)
        elif possible == {"deep"}:
            self._set_badge_visible(self.normal_badge, False)
            self._set_badge_visible(self.deep_badge, True)
        else:
            self._set_badge_visible(self.normal_badge, True)
            self._set_badge_visible(self.deep_badge, True)

        if filled:
            self.check_combo()
        else:
            self._show_waiting_result()

    def _refresh_option_tones(self, selected: list[int]) -> None:
        return

    def _candidate_tone(self, box_index: int, effect_id: int) -> tuple[QColor, str]:
        if not self.services:
            return QColor("#e8e8ed"), ""
        selected = self._selected_affixes()
        others = [value for index, value in enumerate(selected) if index != box_index and value not in (-1, 0)]
        conflict = self.services.catalog.cannot_coexist(effect_id, others)
        families = self.services.catalog.affix_families(effect_id)
        if conflict:
            return QColor("#ff929f"), "与其他已选词条不能共存；仍可选择"
        if families == {"deep"}:
            return QColor("#c8adff"), "仅属于深夜遗物词条池"
        return QColor("#e8e8ed"), ""

    def _show_waiting_result(self) -> None:
        self.result_box.setProperty("tone", "waiting")
        self.result_box.style().unpolish(self.result_box)
        self.result_box.style().polish(self.result_box)
        self.result_check.hide()
        self.result_headline.setText("等待选择词条")
        self.result_detail.clear()
        self._set_issues([])
        self.order_title.hide()
        self.order_fix.hide()
        for row in self.order_rows:
            row.hide()

    def _set_issues(self, issues: list[dict]) -> None:
        while self.result_box_layout.count():
            item = self.result_box_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.issues_box.setVisible(bool(issues))
        if not issues:
            return
        for issue in issues:
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(7)
            icon = QLabel()
            icon.setFixedSize(18, 18)
            icon.setPixmap(warning_icon(self.asset("assets/warning.png"), 18).pixmap(18, 18))
            text = QLabel(str(issue.get("text", "")))
            text.setObjectName("issueText")
            text.setWordWrap(True)
            text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(text, 1)
            self.result_box_layout.addWidget(row_widget)

    def check_combo(self) -> None:
        if not self.services:
            return
        result = self.services.catalog.check_affix_combo(self._selected_affixes())
        status = result.get("status", "legal" if result.get("legal") else "invalid")
        self.correct_order = [int(item["effectId"]) for item in result.get("correctOrder") or []]
        self.result_check.hide()
        self.order_fix.setVisible(status == "order")
        if status == "legal":
            tone = "legal"
            self.result_check.show()
            self.result_check.setPixmap(check_pixmap(24))
            self.result_headline.setText("合法遗物")
            details = f"这是一颗{result['sizeName']}{result['family']}遗物的规范组合"
            details += "，词条顺序正确。" if len(result["effects"]) > 1 else "。"
            notes = result.get("notes") or []
            if notes:
                details += "\n" + "；".join(notes)
            self.result_detail.setText(details)
            self._set_issues([])
            self.order_title.hide()
            for row in self.order_rows:
                row.hide()
        elif status == "order":
            tone, headline = "order", "遗物顺序错误"
            details = f"这组{result['sizeName']}遗物词条本身有效，只是顺序不对。"
            self.result_detail.setText(details)
            self._set_issues([])
            self.order_title.show()
            for index, row in enumerate(self.order_rows):
                if index < len(result.get("correctOrder") or []):
                    item = result["correctOrder"][index]
                    row.setText(f'<b>{index + 1}</b>　{item.get("name", "未知词条")}　<span style="color:#d1d3d9">#{item.get("effectId", "—")}</span>')
                    row.show()
                else:
                    row.hide()
        else:
            tone, headline = "invalid", "非法词条组合"
            issues = list(result.get("issues") or [])
            if not issues:
                issues = [{"kind": "rule", "text": text} for text in result.get("reasons", [])]
            details = ""
            self.result_detail.clear()
            self._set_issues(issues)
            self.order_title.hide()
            for row in self.order_rows:
                row.hide()
            self.normal_badge.hide()
            self.deep_badge.hide()
        self.result_box.setProperty("tone", tone)
        self.result_box.style().unpolish(self.result_box)
        self.result_box.style().polish(self.result_box)
        if status != "legal":
            self.result_headline.setText(headline)

    def apply_correct_order(self) -> None:
        """Move the checked affixes into canonical order at the top slots; empty slots go last."""
        order = [*self.correct_order, *[-1] * len(self.affix_boxes)]
        self._populating = True
        for picker, effect_id in zip(self.affix_boxes, order):
            picker.set_current(effect_id, emit=False)
        self._populating = False
        self._selection_changed(-1)

    def random_combo(self) -> None:
        if not self.services:
            return
        options = [item for item in self.affix_options.values() if "normal" in self.services.catalog.affix_families(item["id"])]
        picked: list[dict] = []
        for _ in range(500):
            item = random.choice(options)
            if self.services.catalog.cannot_coexist(item["id"], [value["id"] for value in picked]):
                continue
            picked.append(item)
            if len(picked) == 3:
                break
        picked.sort(key=lambda item: (int(self.services.catalog.affix_by_id[item["id"]].get("sortId", 0)), item["id"]))
        self._populating = True
        for picker, item in zip(self.affix_boxes, picked):
            picker.set_current(item["id"], emit=False)
        self._populating = False
        self._selection_changed(-1)

    def reset_combo(self) -> None:
        if self._populating or not self.services:
            return
        self._populating = True
        for picker in self.affix_boxes:
            picker.set_current(-1, emit=False)
        self._populating = False
        self._selection_changed(-1)
