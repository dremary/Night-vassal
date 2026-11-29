from __future__ import annotations

import html
import os
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from app.gui.delegates import _SaveRelicFlowList, RELIC_BADGES, RELIC_COLORS
from app.gui.dialogs import AppDialog, exception_payload, show_app_dialog
from app.gui.theme import CONTROL_RADIUS
from app.gui.widgets import (
    BasePage,
    card,
    CardShadow,
    chevron_icon,
    diamond_pixmap,
    filter_action,
    heading,
    help_button,
    HoverFade,
    more_icon,
    pencil_icon,
    primary,
    search_icon,
    SquareCheckBox,
    StableComboBox,
    title_with_icon,
    trash_icon,
    warning_icon,
)
from app.services import AppServices

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class DeepNightMeter(QWidget):
    """Blue progress bar with the score's progress inside the current depth."""

    def __init__(self):
        super().__init__()
        self.rating: int | None = None
        self.setFixedHeight(34)
        self.setMinimumWidth(220)

    def set_rating(self, rating: int | None) -> None:
        self.rating = rating if rating is not None and 0 <= rating <= 9999 else None
        self.update()

    @staticmethod
    def _metrics(rating: int) -> tuple[int, int, int, int]:
        """Return (start, end, depth, diamonds) for a rating."""
        if rating < 1000:
            return 0, 1000, 1, 0
        if rating < 2000:
            return 1000, 2000, 2, 0
        if rating < 4000:
            return 2000, 4000, 3, 0
        if rating < 6000:
            return 4000, 6000, 4, 0
        extra = (rating - 6000) // 1000
        start = 6000 + extra * 1000
        return start, 9999 if start >= 9000 else start + 1000, 5 + extra, extra

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()
        if self.rating is None:
            painter.setPen(QPen(QColor(255, 255, 255, 70), 1))
            painter.setBrush(QColor(255, 255, 255, 14))
            painter.drawRoundedRect(QRectF(0.5, 10.5, width - 1, 15), CONTROL_RADIUS, CONTROL_RADIUS)
            return
        start, end, _depth, diamonds = self._metrics(self.rating)
        fraction = max(0.0, min(1.0, (self.rating - start) / max(1, end - start)))
        blue = QColor("#3f9df2")
        for index in range(diamonds):
            painter.drawPixmap(int(5 + index * 14), 2, 8, 8, diamond_pixmap("#3f9df2", 8))
        bar_y = 10
        painter.setPen(QPen(QColor(255, 255, 255, 80), 1))
        painter.setBrush(QColor(8, 9, 16, 120))
        track = QRectF(0.5, bar_y + 0.5, width - 1, 14)
        painter.drawRoundedRect(track, CONTROL_RADIUS, CONTROL_RADIUS)
        fill_width = max(2.0, width * fraction)
        gradient = QLinearGradient(0, bar_y, width, bar_y)
        gradient.setColorAt(0, QColor("#2b7bd8"))
        gradient.setColorAt(1, blue)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        rail = QPainterPath()
        rail.addRoundedRect(track, CONTROL_RADIUS, CONTROL_RADIUS)
        painter.setClipPath(rail)
        painter.drawRect(QRectF(0, bar_y, fill_width, 15))


class SaveProgressPanel(QFrame):
    """Game-art-backed header for the Depth of Night progress summary."""

    def __init__(self, background_path: str):
        super().__init__()
        self.setObjectName("saveProgressPanel")
        self.background = QPixmap(background_path) if background_path and Path(background_path).exists() else QPixmap()
        self.setMinimumHeight(126)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not self.background.isNull():
            scaled = self.background.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                            Qt.TransformationMode.SmoothTransformation)
            source_x = max(0, (scaled.width() - self.width()) // 2)
            source_y = max(0, (scaled.height() - self.height()) // 2)
            painter.drawPixmap(self.rect(), scaled, QRect(source_x, source_y, self.width(), self.height()))


def steam_id_value(text: str) -> int | None:
    """A SteamID64 typed by the user (17 digits in the personal account range), else None."""
    text = text.strip()
    return int(text) if len(text) == 17 and text.isdigit() and text.startswith("765611") else None


def confirm_save_write(parent: QWidget, window: "NativeWindow", services: AppServices, target: str, title: str,
                       confirm_text: str, source_line: str, snapshot: str, write: Callable[[int], object],
                       busy: tuple[QWidget, ...] = ()) -> None:
    """Confirm an overwrite of target, keeping its original SteamID; only an unreadable one is asked for here."""
    local = str(services.settings.get("savePath") or "")
    if local and Path(target).resolve() == Path(local).resolve() and services.game_resources.is_game_running():
        return window.notify("游戏正在运行，请先退出游戏再写入本机存档", True)

    def confirm(original: int | None) -> None:
        where = f"{source_line}\n写入位置：{target}\n"
        kept = f"\n\n写入前会在“{services.save_manager.AUTOMATIC_CATEGORY}”中保留{snapshot}。"
        if original is not None:
            if show_app_dialog(parent, title, f"{where}写入 ID：{original}(保留原 ID){kept}",
                               kind="question", confirm_text=confirm_text, cancel_text="取消"):
                write(original)
            return
        dialog = AppDialog(parent, title, f"{where}读不出被覆盖存档原来的 SteamID，请填写要写入的 SteamID64。{kept}",
                           kind="question", confirm_text=confirm_text, cancel_text="取消",
                           input_placeholder="17 位 SteamID64，例如 76561198000000000")
        dialog.confirm_button.setEnabled(False)
        dialog.input.textChanged.connect(lambda text: dialog.confirm_button.setEnabled(steam_id_value(text) is not None))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            write(steam_id_value(dialog.input.text()))

    window.run_task(lambda: services.save_manager.original_steam_id(target), confirm, "读取存档 ID", busy=busy)


def restore_backup_to_local(parent: QWidget, window: "NativeWindow", services: AppServices, slot_id: str,
                            done: Callable[[dict], object], busy: tuple[QWidget, ...] = (),
                            started: Callable[[], object] | None = None,
                            fail: Callable[[dict], object] | None = None) -> None:
    """The "恢复到本机" flow: keep the local SteamID and snapshot the local save first."""
    target = str(services.settings.get("savePath") or "")
    if not target or not Path(target).is_file():
        return window.notify("请先在存档检查页定位有效的本机存档", True)
    slot = services.save_manager.resolve_slot(slot_id)
    stamp = str(slot.get("updatedAt") or "").replace("T", " ")

    def write(steam_id: int) -> None:
        if started:
            started()
        window.run_task(lambda: services.save_manager.restore_resigned(slot_id, target, steam_id),
                        done, "恢复到本机", fail=fail, busy=busy)

    confirm_save_write(parent, window, services, target, "恢复到本机", "确认恢复",
                       f"备份：{slot.get('name') or '未命名存档'} · {stamp}", "恢复前快照", write, busy)


class BackupSlotRow(QWidget):
    selected = Signal(str)
    renameRequested = Signal(str, str)
    inspectRequested = Signal(str)
    restoreRequested = Signal(str)
    deleteRequested = Signal(str)

    def __init__(self, slot: dict):
        super().__init__()
        self.slot = slot
        self.slot_id = str(slot["id"])
        self.setObjectName("backupSlotRow")
        self.setFixedHeight(54)
        stamp = str(slot.get("updatedAt") or "").replace("T", " ")
        self.setToolTip(f"{slot.get('name') or '未命名存档'}\n{stamp}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 6, 5)
        layout.setSpacing(4)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setMinimumWidth(1)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.editor = QLineEdit(str(slot.get("name") or ""))
        self.editor.hide()
        self.editor.editingFinished.connect(self._commit_rename)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.editor, 1)
        inspect = QPushButton("检查")
        inspect.setToolTip("载入右侧工作区查看，不改动本机存档")
        restore = QPushButton("恢复")
        restore.setToolTip("恢复到本机存档：保留本机原来的 SteamID，并先保存恢复前快照")
        rename = QPushButton()
        rename.setIcon(pencil_icon())
        rename.setToolTip("改名")
        delete = QPushButton()
        delete.setIcon(trash_icon())
        delete.setToolTip("删除这份备份")
        for button in (inspect, restore, rename, delete):
            button.setObjectName("slotAction")
            width = button.fontMetrics().horizontalAdvance(button.text()) + 16 if button.text() else 30
            button.setFixedSize(width, 32)
            layout.addWidget(button)
        inspect.clicked.connect(lambda: self.inspectRequested.emit(self.slot_id))
        restore.clicked.connect(lambda: self.restoreRequested.emit(self.slot_id))
        rename.clicked.connect(self.start_rename)
        delete.clicked.connect(lambda: self.deleteRequested.emit(self.slot_id))

    def _refresh_label(self) -> None:
        stamp = str(self.slot.get("updatedAt") or "").replace("T", " ")[5:16]
        size = float(self.slot.get("size") or 0) / 1024 / 1024
        suffix = " · ZIP" if self.slot.get("compressed") else ""
        bold = QFont(self.label.font())
        bold.setBold(True)
        name = QFontMetrics(bold).elidedText(str(self.slot.get("name") or "未命名存档"),
                                             Qt.TextElideMode.ElideRight, max(20, self.label.width()))
        self.label.setText(
            f"<b>{html.escape(name)}</b><br>"
            f"<span style='color:#d1d3d8'>{html.escape(stamp)} · {size:.1f} MB{suffix}</span>"
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh_label()

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        self.selected.emit(self.slot_id)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.start_rename()
        event.accept()

    def start_rename(self) -> None:
        self.selected.emit(self.slot_id)
        self.label.hide()
        self.editor.setText(str(self.slot.get("name") or ""))
        self.editor.show()
        self.editor.setFocus()
        self.editor.selectAll()

    def _commit_rename(self) -> None:
        if not self.editor.isVisible():
            return
        value = self.editor.text().strip()
        self.editor.hide()
        self.label.show()
        if value and value != str(self.slot.get("name") or ""):
            self.renameRequested.emit(self.slot_id, value)


class SavePage(BasePage):
    def __init__(self, window: "NativeWindow"):
        super().__init__(window)
        root = QVBoxLayout(self)
        # The columns keep their own margins as room for card shadows; the page margins shrink to match.
        root.setContentsMargins(12, 22, 28, 4)
        root.setSpacing(2)

        page_title = title_with_icon("存档检查", "MENU_MenuIcon_42046.png", window.root)
        page_title.setContentsMargins(16, 0, 0, 0)
        root.addWidget(page_title)

        columns = QHBoxLayout()
        columns.setSpacing(6)
        root.addLayout(columns, 1)

        left = QWidget()
        left.setObjectName("saveSidebar")
        left_layout = QVBoxLayout(left)
        # The margins leave room for the cards' shadows inside the scroll area.
        left_layout.setContentsMargins(16, 12, 16, 20)
        left_layout.setSpacing(16)
        # Short windows (1080p at 150%) scroll the sidebar instead of overlapping its controls.
        sidebar = QScrollArea()
        sidebar.setWidgetResizable(True)
        sidebar.setFrameShape(QFrame.Shape.NoFrame)
        sidebar.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar.setFixedWidth(430)
        sidebar.setWidget(left)
        columns.addWidget(sidebar)

        opener = card()
        form = QVBoxLayout(opener)
        form.setContentsMargins(18, 14, 18, 18)
        form.setSpacing(10)
        opener_head = QHBoxLayout()
        opener_head.addWidget(heading("选择存档"))
        opener_head.addWidget(help_button(
            "“定位本机存档路径”会从 Steam 默认目录开始选择，并记住本机存档。\n"
            "外部存档只进入工作区，不改变本机路径。\n"
            "使用别人发的存档：导入外部存档，再“覆盖到其他存档…”选择自己的本机存档。\n"
            "写入存档时保留被覆盖文件原来的 SteamID；读不出时会在确认框里请你填写。"
        ))
        opener_head.addStretch(1)
        form.addLayout(opener_head)
        locate = QPushButton("定位本机存档路径")
        locate.setObjectName("compactAction")
        locate.setFixedHeight(36)
        locate.clicked.connect(self.locate_local_save)
        form.addWidget(locate)
        self.local_path_label = QLabel("尚未定位本机存档")
        self.local_path_label.setObjectName("savePathHint")
        # A path has no break points: keep it on one line (the tooltip has all of it) so it neither widens
        # the scrolling sidebar past its viewport nor makes the sidebar size itself by height-for-width.
        self.local_path_label.setMinimumWidth(1)
        self.local_path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addWidget(self.local_path_label)
        path_row = QHBoxLayout()
        import_save = primary("导入外部存档")
        import_save.clicked.connect(self.import_external_save)
        load_local = QPushButton("载入本机存档")
        load_local.setObjectName("compactAction")
        load_local.clicked.connect(self.load_local_save)
        for button in (import_save, load_local):
            button.setFixedHeight(36)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            path_row.addWidget(button, 1)
        form.addLayout(path_row)
        form.addWidget(QLabel("工作区存档"))
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setPlaceholderText("尚未选择 .sl2 / .co2 存档")
        form.addWidget(self.path)
        self.overwrite_button = QPushButton("覆盖到其他存档…")
        self.overwrite_button.setObjectName("primary")
        self.overwrite_button.setFixedHeight(36)
        self.overwrite_button.clicked.connect(self.overwrite_save)
        form.addWidget(self.overwrite_button)
        left_layout.addWidget(opener)

        backup = card()
        backup_layout = QVBoxLayout(backup)
        backup_layout.setContentsMargins(18, 14, 18, 18)
        backup_layout.setSpacing(10)
        backup_head = QHBoxLayout()
        backup_head.addWidget(heading("备份存储"))
        backup_head.addWidget(help_button(
            "“备份当前”把本机存档原样复制到所选分类，随后可直接改名；工作区中的外部存档不影响此操作。\n"
            "“自动备份”存放写入存档或启动 Mod 前的快照；分类右侧的菜单可新建、重命名或删除自建分类。\n"
            "检查：载入右侧工作区查看。恢复：写回本机存档，保留本机原来的 SteamID，并先保存恢复前快照。"
        ))
        backup_head.addStretch(1)
        self.backup_button = QPushButton("备份当前")
        self.backup_button.setObjectName("primary")
        self.backup_button.setFixedSize(88, 36)
        self.backup_button.clicked.connect(self.backup_current)
        backup_head.addWidget(self.backup_button)
        backup_layout.addLayout(backup_head)
        category_row = QHBoxLayout()
        self.backup_category = StableComboBox()
        self.backup_category.currentIndexChanged.connect(self._category_changed)
        self.backup_category.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.backup_category.customContextMenuRequested.connect(
            lambda position: self._show_category_menu(self.backup_category.mapToGlobal(position)))
        # New and renamed categories are typed here, in place of the dropdown.
        self.category_editor = QLineEdit()
        self.category_editor.setPlaceholderText("分类名，回车确认")
        self.category_editor.hide()
        self.category_editor.editingFinished.connect(self._commit_category_editor)
        self._category_edit: str | None = None  # None: not editing; "": creating; else the category renamed
        self.category_menu_button = QPushButton()
        self.category_menu_button.setObjectName("compactAction")
        self.category_menu_button.setIcon(more_icon())
        self.category_menu_button.setFixedSize(36, 36)
        self.category_menu_button.setToolTip("新建、重命名或删除分类")
        self.category_menu_button.clicked.connect(lambda: self._show_category_menu(
            self.category_menu_button.mapToGlobal(QPoint(0, self.category_menu_button.height()))))
        category_row.addWidget(self.backup_category, 1)
        category_row.addWidget(self.category_editor, 1)
        category_row.addWidget(self.category_menu_button)
        backup_layout.addLayout(category_row)
        self.slots = QListWidget()
        self.slots.setObjectName("backupSlots")
        self.slots.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.slots.itemClicked.connect(self._select_backup_item)
        self.slots.setMinimumHeight(120)
        backup_layout.addWidget(self.slots, 1)
        self.slots_hint = QLabel()
        self.slots_hint.setObjectName("slotsHint")
        self.slots_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.slots_hint.setWordWrap(True)
        self.slots_hint.setMinimumHeight(120)
        self.slots_hint.hide()
        backup_layout.addWidget(self.slots_hint, 1)
        left_layout.addWidget(backup, 1)

        self.report_panel = card()
        panel_layout = QVBoxLayout(self.report_panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        report_column = QVBoxLayout()
        report_column.setContentsMargins(0, 12, 0, 20)
        report_column.addWidget(self.report_panel)
        columns.addLayout(report_column, 1)

        self.empty_state = QLabel("◇\n\n载入存档后，这里将显示所选角色的头像、深夜进度、遗物检测与明细")
        self.empty_state.setObjectName("emptyState")
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel_layout.addWidget(self.empty_state, 1)

        self.detail_scroll = QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Keep the page's only scrollbar in place: its appearing and disappearing while filters change the
        # relic count would change the list width and make its column count flip back and forth.
        self.detail_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        detail_body = QWidget()
        self.detail_layout = QVBoxLayout(detail_body)
        self.detail_layout.setContentsMargins(20, 16, 20, 22)
        self.detail_layout.setSpacing(13)
        self.detail_scroll.setWidget(detail_body)
        self.detail_scroll.hide()
        panel_layout.addWidget(self.detail_scroll, 1)

        for frame in (opener, backup, self.report_panel):
            CardShadow(frame)

        self.report: dict | None = None
        self.characters: list[dict] = []
        self.audit_items: dict[int, list[dict]] = {}
        self._icon_cache: dict[str, QPixmap | None] = {}
        self._relic_icon_cache: dict[str, QIcon] = {}
        self._badge_cache: dict[str, QPixmap | None] = {}
        self._view_cache: dict[int, list[dict]] = {}
        self._pending_render: bool = False
        self.affix_active: set[str] = set()
        self._all_affix_categories: set[str] = set()
        self.current_character_slot: int | None = None
        self.local_save_path = ""
        self.replacement_path = ""
        self._slot_rows: dict[str, BackupSlotRow] = {}
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(55)
        self._filter_timer.timeout.connect(self._render_relics_now)
        self._build_detail()

    def _build_detail(self) -> None:
        info_panel = QWidget()
        info_layout = QVBoxLayout(info_panel)
        info_layout.setContentsMargins(0, 0, 0, 0)
        info_layout.setSpacing(0)
        info_grid = QGridLayout()
        info_grid.setContentsMargins(0, 0, 0, 0)
        info_grid.setHorizontalSpacing(0)
        info_grid.setVerticalSpacing(0)
        info_grid.setColumnStretch(0, 1)
        info_grid.setColumnStretch(1, 1)
        info_grid.setRowStretch(0, 1)
        info_grid.setRowStretch(1, 1)

        identity_box = QFrame()
        identity_box.setObjectName("saveIdentityPanel")
        identity_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        identity_box.setMinimumHeight(132)
        identity_layout = QHBoxLayout(identity_box)
        identity_layout.setContentsMargins(12, 12, 12, 12)
        identity_layout.setSpacing(12)
        self.avatar = QLabel()
        self.avatar.setFixedSize(88, 88)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        identity_layout.addWidget(self.avatar)
        identity = QVBoxLayout()
        identity.setSpacing(6)
        self.hero_name = QLabel("未载入")
        self.hero_name.setObjectName("heroTitle")
        self.hero_name.setWordWrap(True)
        self.character = QPushButton("切换角色")
        self.character.setObjectName("characterSwitch")
        self.character.setFixedSize(112, 34)
        self.character.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.character_menu = QMenu(self.character)
        self.character.setMenu(self.character_menu)
        identity.addWidget(self.hero_name)
        identity.addWidget(self.character, 0, Qt.AlignmentFlag.AlignLeft)
        identity.addStretch(1)
        identity_layout.addLayout(identity, 1)
        info_grid.addWidget(identity_box, 0, 0)

        self.progress_panel = SaveProgressPanel(self.asset("assets/game/MENU_MenuIcon_40427.png"))
        self.progress_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.progress_panel.setMinimumHeight(132)
        progress_layout = QHBoxLayout(self.progress_panel)
        progress_layout.setContentsMargins(18, 8, 6, 8)
        progress_layout.setSpacing(16)
        self.depth_icon = QLabel()
        self.depth_icon.setObjectName("depthIcon")
        self.depth_icon.setFixedSize(92, 92)
        self.depth_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        progress_layout.addWidget(self.depth_icon)
        progress_content = QVBoxLayout()
        progress_content.setSpacing(4)
        progress_title_row = QHBoxLayout()
        progress_title = QLabel("深夜进行度")
        progress_title.setObjectName("depthProgressTitle")
        progress_title_row.addWidget(progress_title)
        progress_title_row.addStretch(1)
        self.flag_icon = QLabel()
        self.flag_icon.setFixedSize(50, 50)
        self.flag_icon.setToolTip("曾达到 9999 分")
        self.flag_icon.hide()
        progress_title_row.addWidget(self.flag_icon)
        progress_content.addLayout(progress_title_row)
        self.meter = DeepNightMeter()
        self.meter.setMinimumWidth(0)
        progress_content.addWidget(self.meter)
        self.score_cap = QLabel("— / —")
        self.score_cap.setObjectName("scoreCap")
        self.score_cap.setAlignment(Qt.AlignmentFlag.AlignRight)
        progress_content.addWidget(self.score_cap)
        progress_layout.addLayout(progress_content, 1)
        info_grid.addWidget(self.progress_panel, 0, 1)

        currency_panel = QFrame()
        currency_panel.setObjectName("saveCurrencyPanel")
        currency_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        currency_panel.setMinimumHeight(132)
        currency_layout = QHBoxLayout(currency_panel)
        currency_layout.setContentsMargins(14, 10, 14, 10)
        currency_layout.setSpacing(16)
        self.currency_marks = self._metric_column("暗痕", "assets/currency-icons/murk.png")
        self.currency_crowns = self._metric_column("为王之证", "assets/currency-icons/crown.png")
        self.playtime_value = self._metric_column("游戏时长")
        currency_layout.addLayout(self.currency_marks[0], 1)
        currency_layout.addLayout(self.currency_crowns[0], 1)
        currency_layout.addLayout(self.playtime_value[0], 1)
        info_grid.addWidget(currency_panel, 1, 0)

        record_panel = QFrame()
        record_panel.setObjectName("saveRecordPanel")
        record_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        record_panel.setMinimumHeight(132)
        record_layout = QGridLayout(record_panel)
        record_layout.setContentsMargins(14, 9, 14, 9)
        record_layout.setHorizontalSpacing(18)
        record_layout.setVerticalSpacing(2)
        record_fields = (("出击场次", "audit_sorties"), ("获胜场次", "audit_wins"),
                         ("当前连胜", "streak_value"), ("深夜连胜", "deep_streak_value"),
                         ("最高分数", "best_rating_value"), ("最深进度", "deepest_value"))
        for index, (caption, attr) in enumerate(record_fields):
            label = QLabel(caption); label.setObjectName("metricCaption")
            value = QLabel("—"); value.setObjectName("recordValue"); value.setAlignment(Qt.AlignmentFlag.AlignRight)
            setattr(self, attr, value)
            row, column = divmod(index, 3)
            record_layout.addWidget(label, row * 2, column)
            record_layout.addWidget(value, row * 2 + 1, column)
        record_layout.setRowStretch(4, 1)
        info_grid.addWidget(record_panel, 1, 1)
        info_layout.addLayout(info_grid)
        self.detail_layout.addWidget(info_panel)

        divider = QFrame()
        divider.setObjectName("sectionDivider")
        divider.setFixedHeight(1)
        self.detail_layout.addWidget(divider)

        summary = QHBoxLayout()
        summary.setSpacing(10)
        summary.addWidget(heading("遗物检测"))
        self.audit_verdict = QLabel("等待检测")
        self.audit_verdict.setObjectName("auditVerdictPill")
        self.audit_verdict.setProperty("tone", "green")
        self.audit_verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.audit_verdict.setFixedHeight(26)
        self.audit_verdict.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        summary.addWidget(self.audit_verdict)
        self.audit_total = QLabel("遗物 —")
        self.audit_presets = QLabel("预设 —")
        for value in (self.audit_total, self.audit_presets):
            value.setObjectName("auditStat")
            summary.addWidget(value)
        summary.addStretch(1)
        self.illegal_only = SquareCheckBox("只看非法")
        self.illegal_only.toggled.connect(self.render_relics)
        summary.addWidget(self.illegal_only)
        self.detail_layout.addLayout(summary)

        divider2 = QFrame()
        divider2.setObjectName("sectionDivider")
        divider2.setFixedHeight(1)
        self.detail_layout.addWidget(divider2)

        tools = QHBoxLayout()
        tools.setSpacing(9)
        self.preset_combo = StableComboBox()
        self.preset_combo.setMinimumWidth(230)
        self.preset_combo.setMaximumWidth(360)
        self.preset_combo.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.preset_combo.currentIndexChanged.connect(self.render_relics)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索遗物名称 / 词条 / ID…")
        self.search.textChanged.connect(self.render_relics)
        self.search.addAction(search_icon(), QLineEdit.ActionPosition.LeadingPosition)
        affix_button = QPushButton("词条筛选")
        affix_button.setIcon(chevron_icon())
        affix_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        affix_button.clicked.connect(self._open_affix_popup)
        tools.addWidget(self.preset_combo)
        tools.addWidget(self.search, 1)
        tools.addWidget(affix_button)
        self.detail_layout.addLayout(tools)

        self.type_boxes: dict[str, QCheckBox] = {}
        self.filters_panel = QWidget()
        filters_layout = QVBoxLayout(self.filters_panel)
        filters_layout.setContentsMargins(0, 0, 0, 0)
        filters_layout.setSpacing(7)
        type_row = QHBoxLayout()
        type_row.setSpacing(12)
        type_row.addWidget(QLabel("类型"))
        for key, text in (("普通遗物", "普通"), ("深夜遗物", "深夜"), ("官方遗物", "官方")):
            box = SquareCheckBox(text)
            box.setChecked(True)
            box.toggled.connect(self.render_relics)
            self.type_boxes[key] = box
            type_row.addWidget(box)
        type_row.addStretch(1)
        filters_layout.addLayout(type_row)
        self.color_boxes: dict[str, QCheckBox] = {}
        color_row = QHBoxLayout()
        color_row.setSpacing(12)
        color_row.addWidget(QLabel("颜色"))
        for key, text in (("火燃 · 红", "红"), ("水滴 · 蓝", "蓝"), ("光耀 · 黄", "黄"), ("幽静 · 绿", "绿")):
            box = SquareCheckBox(text)
            box.setChecked(True)
            box.set_text_color(QColor(RELIC_COLORS.get(key, RELIC_COLORS["特殊"])))
            box.toggled.connect(self.render_relics)
            self.color_boxes[key] = box
            color_row.addWidget(box)
        color_row.addStretch(1)
        filters_layout.addLayout(color_row)
        self.detail_layout.addWidget(self.filters_panel)

        self.relics = _SaveRelicFlowList()
        self.detail_layout.addWidget(self.relics, 1)
        self.visible_count = QLabel()
        self.visible_count.setObjectName("muted")
        self.detail_layout.addWidget(self.visible_count)

    def _metric_column(self, caption: str, icon_rel: str = "", capsule: bool = False) -> tuple[QVBoxLayout, QLabel]:
        box = QVBoxLayout()
        box.setSpacing(1)
        label = QLabel(caption)
        label.setObjectName("metricCaption")
        box.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(6)
        value = QLabel("—")
        if capsule:
            value.setObjectName("pill")
            value.setProperty("tone", "green")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setFixedHeight(26)
        else:
            value.setObjectName("metricValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_rel:
            icon_path = self.asset(icon_rel)
            icon = QLabel()
            icon.setFixedSize(36, 36)
            if icon_path and Path(icon_path).exists():
                icon.setPixmap(QPixmap(icon_path).scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(value, 1)
        box.addLayout(row)
        return box, value

    def set_services(self, services: AppServices, boot: dict) -> None:
        super().set_services(services, boot)
        if not self.affix_active:
            categories = set(str(item) for item in services.catalog.categories)
            self.affix_active = set(categories)
            self._all_affix_categories = set(categories)
        self.local_save_path = str(boot["paths"].get("save") or "")
        self.replacement_path = str(boot["settings"].get("replacementPath") or self.local_save_path)
        self._show_local_path()
        self._render_categories(list(boot.get("saveCategories") or []))

    @staticmethod
    def _dialog_start(path: str) -> str:
        candidate = Path(path).expanduser() if path else Path.home()
        return str(candidate.parent if candidate.is_file() or candidate.suffix else candidate)

    def _show_local_path(self) -> None:
        self.local_path_label.setText(self.local_save_path or "尚未定位本机存档")
        self.local_path_label.setToolTip(self.local_save_path)

    def _set_local_path(self, path: str) -> None:
        self.local_save_path = str(Path(path).resolve())
        self.replacement_path = self.local_save_path
        self._show_local_path()
        if self.services:
            self.services.save_settings({"savePath": self.local_save_path,
                                         "replacementPath": self.replacement_path})

    def locate_local_save(self) -> None:
        if not self.services:
            return
        detected = self.services.detect_local_save()
        fallback = Path(os.environ.get("APPDATA", str(Path.home()))) / "Nightreign"
        path, _ = QFileDialog.getOpenFileName(
            self, "定位本机 Nightreign 存档",
            self._dialog_start(detected or self.local_save_path or str(fallback)),
            "Nightreign 存档 (*.sl2 *.co2 *.dat);;所有文件 (*)",
        )
        if path:
            self._set_local_path(path)
            self._load_workspace(path, local=True)

    def import_external_save(self) -> None:
        start = self.path.text() or self.local_save_path
        path, _ = QFileDialog.getOpenFileName(
            self, "导入外部 Nightreign 存档", self._dialog_start(start),
            "Nightreign 存档 (*.sl2 *.co2 *.dat);;所有文件 (*)",
        )
        if path:
            self._load_workspace(path, local=False)

    def load_local_save(self) -> None:
        if not self.local_save_path or not Path(self.local_save_path).is_file():
            return self.window_ref.notify("尚未定位有效的本机存档", True)
        self._set_local_path(self.local_save_path)
        self._load_workspace(self.local_save_path, local=True)

    def _load_workspace(self, path: str, *, local: bool) -> None:
        if not self.services:
            return
        workspace = str(Path(path).resolve())
        self.path.setText(workspace)
        self.report = None

        def loaded(data: dict) -> None:
            self.show_report(data)
            if local:
                self.replacement_path = workspace
                self.services.save_settings({"replacementPath": workspace})

        self.window_ref.run_task(lambda: self.services.inspect_save(workspace), loaded, "解析并检测存档")

    def inspect(self) -> None:
        if not self.path.text():
            return self.window_ref.notify("请先导入或载入存档", True)
        self._load_workspace(self.path.text(), local=False)

    def _select_character(self, slot: int) -> None:
        self.current_character_slot = int(slot)
        self._render_character()

    def show_report(self, data: dict) -> None:
        self.report = data
        characters = list(data.get("characters") or [])
        self.characters = characters
        self._icon_cache.clear()
        self._relic_icon_cache.clear()
        self._badge_cache.clear()
        self._view_cache.clear()
        audit_chars = {int(char.get("slot", index)): char.get("items", []) for index, char in enumerate((data.get("audit") or {}).get("characters", []))}
        self.audit_items = {int(char.get("slot", index)): audit_chars.get(int(char.get("slot", index)), []) for index, char in enumerate(characters)}
        self.character_menu.clear()
        warning = warning_icon(self.asset("assets/warning.png"), 18)
        save_has_illegal = False
        for index, char in enumerate(characters):
            slot = int(char.get("slot", index))
            username = str(char.get("name") or "未命名用户")
            illegal_count = sum(
                1 for item in self.audit_items.get(slot, [])
                if not item.get("legal") and not item.get("skipped")
            )
            save_has_illegal = save_has_illegal or illegal_count > 0
            action = QWidgetAction(self.character_menu)
            row = QPushButton(f"{username}(槽位 {slot + 1})")
            row.setObjectName("illegalCharacterAction" if illegal_count else "characterAction")
            row.setFlat(True)
            if illegal_count:
                row.setIcon(warning)
                row.setToolTip(f"检测到 {illegal_count} 件非法遗物")
            row.clicked.connect(lambda _checked=False, value=slot: (self._select_character(value), self.character_menu.close()))
            action.setDefaultWidget(row)
            self.character_menu.addAction(action)
        self.character.setIcon(warning if save_has_illegal else QIcon())
        self.current_character_slot = int(characters[0].get("slot", 0)) if characters else None
        self.character.setEnabled(len(characters) > 1)
        self.character.setToolTip("切换此存档中的其他角色" if len(characters) > 1 else "此存档只有一个角色")
        self.empty_state.hide()
        self.detail_scroll.show()
        self._render_character()

    def _current_char(self) -> dict:
        if not self.characters:
            return {}
        slot = self.current_character_slot
        for char in self.characters:
            if int(char.get("slot", -1)) == int(slot if slot is not None else -1):
                return char
        return self.characters[0]

    def _hero_avatar(self, hero_id: int | None) -> str:
        if not hero_id or hero_id not in range(1, 11):
            return ""
        return self.asset(f"assets/portraits/hero-{int(hero_id)}.png")

    def _render_character(self) -> None:
        if not self.report:
            return
        char = self._current_char()
        if not char:
            return
        hero_id = char.get("lastHeroId")
        username = str(char.get("name") or "未命名用户")
        self.hero_name.setText(username)
        avatar_path = self._hero_avatar(hero_id)
        self.avatar.clear()
        if avatar_path and Path(avatar_path).exists():
            self.avatar.setPixmap(QPixmap(avatar_path).scaled(92, 92, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self.avatar.setText(username[:2])

        rating = char.get("deepNightRating")
        self.meter.set_rating(rating)
        depth_value = 5 if (rating is not None and rating >= 6000) else 1
        if rating is not None and rating < 6000:
            raw_depth = char.get("deepNightDepth")
            if isinstance(raw_depth, int):
                depth_value = raw_depth
            else:
                match = re.search(r"\d+", str(raw_depth or "1"))
                depth_value = int(match.group()) if match else depth_value
        if rating is None:
            self.depth_icon.clear()
        else:
            depth_path = self.asset(f"assets/game/depth/MENU_MenuIcon_{40202 + max(1, min(5, depth_value))}.png")
            self.depth_icon.setPixmap(QPixmap(depth_path).scaled(
                88, 88, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            ) if Path(depth_path).exists() else QPixmap())
        if rating is None:
            self.score_cap.setText("— / —")
        else:
            _start, cap, _depth, _diamonds = DeepNightMeter._metrics(int(rating))
            cap = min(9999, cap)
            self.score_cap.setText(f"{int(rating)} / {cap}")
        best_rating = char.get("deepNightBestRating")
        reached_cap = (rating is not None and int(rating) >= 9999) or (best_rating is not None and int(best_rating) >= 9999)
        flag_path = self.asset("assets/game/depth/MENU_MenuIcon_40209.png")
        if reached_cap and Path(flag_path).exists():
            self.flag_icon.setPixmap(QPixmap(flag_path).scaled(
                48, 48, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            ))
            self.flag_icon.show()
        else:
            self.flag_icon.hide()
        currencies = char.get("currencies") or {}
        marks = currencies.get("暗痕")
        crowns = currencies.get("为王之证")
        self.currency_marks[1].setText("—" if marks is None else f"{int(marks):,}")
        self.currency_crowns[1].setText("—" if crowns is None else f"{int(crowns):,}")
        self.playtime_value[1].setText(str(char.get("playTime") or "—"))

        items = list(self.audit_items.get(int(char.get("slot", 0)), []))
        illegal = sum(1 for item in items if not item.get("legal") and not item.get("skipped"))
        self.audit_total.setText(f"遗物 {len(items)}")
        loadouts = char.get("loadouts") or {}
        self.audit_presets.setText(f"预设 {int(loadouts.get('presetCount') or 0)}")
        battle = char.get("battleStats") or {}
        self.audit_sorties.setText(f"{int(battle.get('totalSorties') or 0):,}")
        self.audit_wins.setText(f"{int(battle.get('wins') or 0):,}")
        self.streak_value.setText(f"{int(battle.get('winStreak') or 0):,}")
        self.deep_streak_value.setText(f"{int(battle.get('deepWinStreak') or 0):,}")
        self.best_rating_value.setText("—" if best_rating is None else str(int(best_rating)))
        deepest = char.get("deepNightDeepestDepth")
        self.deepest_value.setText("—" if deepest is None else str(int(deepest)))
        verdict_label = self.audit_verdict
        verdict_label.setText(f"存在 {illegal} 件非法" if illegal else "完全合法")
        verdict_label.setProperty("tone", "red" if illegal else "green")
        verdict_label.style().unpolish(verdict_label)
        verdict_label.style().polish(verdict_label)
        self.illegal_only.blockSignals(True)
        self.illegal_only.setChecked(self.illegal_only.isChecked() and bool(illegal))
        self.illegal_only.blockSignals(False)
        self.illegal_only.setEnabled(bool(illegal))

        presets: list[dict] = []
        loadouts = char.get("loadouts") or {}
        for hero_entry in loadouts.get("heroes", []):
            presets.extend(hero_entry.get("presets", []))
        presets.extend(loadouts.get("presets", []))
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItem("当前预设：无", None)
        seen: set[tuple[int, str]] = set()
        for preset in presets:
            key = (int(preset.get("index", 0)), str(preset.get("name", "")))
            if key in seen:
                continue
            seen.add(key)
            hero_name = str(preset.get("heroName") or "")
            preset_name = str(preset.get("name") or "未命名预设")
            value = f"{hero_name}·{preset_name}" if hero_name else preset_name
            label = f"当前预设：{value}"
            self.preset_combo.addItem(label, preset)
        self.preset_combo.setCurrentIndex(0)
        self.preset_combo.blockSignals(False)
        self._render_relics_now()

    def _preset_handles(self) -> list[int] | None:
        preset = self.preset_combo.currentData() if self.preset_combo.count() else None
        if not preset:
            return None
        handles = []
        for relic in preset.get("relics") or []:
            if relic is None:
                continue
            handles.append(int(relic.get("gaHandle", 0)))
        return handles or None

    def _affix_pixmap(self, icon_path: str) -> QPixmap | None:
        if not icon_path:
            return None
        if icon_path in self._icon_cache:
            return self._icon_cache[icon_path]
        path = self.asset(icon_path)
        if not path or not Path(path).exists():
            self._icon_cache[icon_path] = None
            return None
        self._icon_cache[icon_path] = QPixmap(path).scaled(
            17, 17, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        return self._icon_cache[icon_path]

    def _cached_relic_views(self, slot: int) -> list[dict]:
        if slot in self._view_cache:
            return self._view_cache[slot]
        affix_by_id = self.services.catalog.affix_by_id if self.services else {}
        views: list[dict] = []
        for item in self.audit_items.get(slot, []):
            relic_id = int(item.get("itemId") or -1)
            catalog_relic = self.services.catalog.relic_by_id.get(relic_id, {}) if self.services else {}
            relic = {**catalog_relic, **(item.get("relic") or {})}
            kind = relic.get("kind") or (
                "官方遗物" if catalog_relic.get("kind") == "官方遗物"
                else "深夜遗物" if catalog_relic.get("deep") else "普通遗物"
            )
            color = str(relic.get("colorName") or "特殊")
            effects = list(item.get("effectNames") or [])
            curses = list(item.get("curseNames") or [])
            affix_icons: list[QPixmap | None] = []
            categories: set[str] = set()
            for detail in item.get("effectDetails") or []:
                detail = detail or {}
                category = str(detail.get("category") or "")
                if category:
                    categories.add(category)
                icon_path = str(detail.get("icon") or "")
                if not icon_path:
                    effect_id = int(detail.get("id") or -1)
                    icon_path = str(affix_by_id.get(effect_id, {}).get("icon") or "") if effect_id >= 0 else ""
                affix_icons.append(self._affix_pixmap(icon_path))
            tips: list[str] = []
            effect_ids = list(item.get("effects") or [])
            curse_ids = list(item.get("curses") or [])
            for index in range(3):
                parts: list[str] = []
                if index < len(effect_ids):
                    effect_id = int(effect_ids[index])
                    affix = affix_by_id.get(effect_id, {}) if effect_id not in (-1, 0) else {}
                    if affix:
                        explanation = str(affix.get("explanation") or "").strip()
                        if explanation:
                            parts.append(f'<span style="color:#e6e2ea">{html.escape(explanation)}</span>')
                if index < len(curse_ids):
                    curse_id = int(curse_ids[index])
                    curse = affix_by_id.get(curse_id, {}) if curse_id not in (-1, 0) else {}
                    if curse:
                        explanation = str(curse.get("explanation") or "").strip()
                        if explanation:
                            parts.append(f'<span style="color:#dfcaff">{html.escape(explanation)}</span>')
                tips.append('<div style="white-space:normal">' + "<br>".join(parts) + "</div>" if parts else "")
            if color not in self._badge_cache:
                badge_path = self.asset(RELIC_BADGES.get(color, ""))
                self._badge_cache[color] = (
                    QPixmap(badge_path).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation)
                    if badge_path and Path(badge_path).exists() else None
                )
            name = str(relic.get("name") or f"遗物 {relic_id}")
            icon_path = self.asset(str(relic.get("icon") or catalog_relic.get("icon") or ""))
            if icon_path and icon_path not in self._relic_icon_cache and Path(icon_path).exists():
                self._relic_icon_cache[icon_path] = QIcon(icon_path)
            legal = bool(item.get("legal"))
            skipped = bool(item.get("skipped"))
            metadata = {
                "name": name, "kind": kind, "size": relic.get("sizeName") or "固定",
                "color": color, "effects": effects, "curses": curses,
                "affixIcons": affix_icons, "colorBadge": self._badge_cache[color], "tips": tips,
                "legal": legal, "skipped": skipped,
                "illegalLabel": "" if legal or skipped else str(item.get("illegalLabel") or "非法：暴力修改"),
                "illegalDetail": "" if legal or skipped else str(
                    item.get("illegalDetail") or "检测到不符合原版生成规则的数据：\n" +
                    "\n".join(f"• {reason}" for reason in item.get("reasons") or ["未识别的异常数据"])
                ),
                "illegalSummary": "" if legal or skipped else str(item.get("illegalSummary") or ""),
            }
            views.append({
                "item": item, "relic_id": relic_id, "name": name, "kind": kind,
                "color": color, "deep": bool(relic.get("deep") or catalog_relic.get("deep")),
                "legal": legal, "skipped": skipped, "categories": categories,
                "haystack": " ".join([name, str(relic_id), *effects, *curses]).casefold(),
                "qicon": self._relic_icon_cache.get(icon_path), "metadata": metadata,
            })
        self._view_cache[slot] = views
        return views

    def render_relics(self, *_args) -> None:
        if self.report:
            self._filter_timer.start()

    def _render_relics_now(self) -> None:
        if not self.report or self._pending_render:
            return
        char = self._current_char()
        if not char:
            return
        slot = int(char.get("slot", 0))
        items = self._cached_relic_views(slot)
        illegal_only = self.illegal_only.isChecked()
        preset_handles = self._preset_handles()
        preset_handle_set = set(preset_handles or [])
        query = self.search.text().casefold().strip()
        type_keys = {key for key, box in self.type_boxes.items() if box.isChecked()}
        color_keys = {key for key, box in self.color_boxes.items() if box.isChecked()}
        filter_by_affix = self.affix_active != self._all_affix_categories

        visible: list[dict] = []
        for view in items:
            source_item = view["item"]
            if illegal_only and (view["legal"] or view["skipped"]):
                continue
            if preset_handles is not None and int(source_item.get("gaHandle") or 0) not in preset_handle_set:
                continue
            if self.type_boxes and view["kind"] not in type_keys:
                continue
            if self.color_boxes and view["color"] != "特殊" and view["color"] not in color_keys:
                continue
            if filter_by_affix and not (view["categories"] & self.affix_active):
                continue
            if query and query not in view["haystack"]:
                continue
            visible.append(view)
        if preset_handles is not None:
            order = {handle: index for index, handle in enumerate(preset_handles)}
            visible.sort(key=lambda view: order.get(int(view["item"].get("gaHandle") or 0), 9999))
            visible.sort(key=lambda view: 0 if not view["deep"] else 1)
        else:
            visible.sort(key=lambda view: view["legal"] or view["skipped"])  # illegal first
        self._pending_render = True
        self.relics.set_views(visible)
        self.visible_count.setText(f"显示 {len(visible)} / {len(items)} 件")
        self._pending_render = False

    def _set_base_filters(self, checked: bool) -> None:
        for box in [*self.type_boxes.values(), *self.color_boxes.values()]:
            box.blockSignals(True)
            box.setChecked(checked)
            box.blockSignals(False)
        self.render_relics()

    def _invert_base_filters(self) -> None:
        for box in [*self.type_boxes.values(), *self.color_boxes.values()]:
            box.blockSignals(True)
            box.setChecked(not box.isChecked())
            box.blockSignals(False)
        self.render_relics()

    def _open_affix_popup(self) -> None:
        if not self.services:
            return
        button = self.sender() if isinstance(self.sender(), QPushButton) else None
        popup = QFrame(self, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.setFixedSize(340, 480)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.addWidget(QLabel("按词条类别筛选遗物"))
        header.addStretch(1)
        select_all = filter_action("全选")
        invert = filter_action("反选")
        header.addWidget(select_all)
        header.addWidget(invert)
        layout.addLayout(header)
        hint = QLabel("含任一勾选类别即显示")
        hint.setObjectName("muted")
        layout.addWidget(hint)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(3)
        host_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        boxes: list[SquareCheckBox] = []
        for category in sorted(self.services.catalog.categories):
            box = SquareCheckBox(str(category))
            box.setChecked(str(category) in self.affix_active)
            host_layout.addWidget(box)
            boxes.append(box)

        def refresh_active() -> None:
            self.affix_active = {str(box.text()) for box in boxes if box.isChecked()}
            self.render_relics()

        def set_all() -> None:
            for box in boxes:
                box.blockSignals(True)
                box.setChecked(True)
                box.blockSignals(False)
            refresh_active()

        def invert_all() -> None:
            for box in boxes:
                box.blockSignals(True)
                box.setChecked(not box.isChecked())
                box.blockSignals(False)
            refresh_active()

        for box in boxes:
            box.toggled.connect(refresh_active)
        select_all.clicked.connect(set_all)
        invert.clicked.connect(invert_all)
        anchor = button or self.search
        point = anchor.mapToGlobal(anchor.rect().bottomRight())
        screen = QApplication.screenAt(point)
        if screen and point.x() + popup.width() > screen.availableGeometry().right():
            point = anchor.mapToGlobal(anchor.rect().bottomLeft()) - QPointF(popup.width(), 0).toPoint()
        popup.move(point)
        popup.show()

    def _render_categories(self, categories: list[str], selected: str = "") -> None:
        wanted = selected or str(self.backup_category.currentData() or "")
        self.backup_category.blockSignals(True)
        self.backup_category.clear()
        for category in categories:
            self.backup_category.addItem(str(category), str(category))
        if self.backup_category.count():
            index = self.backup_category.findData(wanted)
            self.backup_category.setCurrentIndex(index if index >= 0 else 0)
        else:
            self.backup_category.setCurrentIndex(-1)
        self.backup_category.blockSignals(False)
        self._category_changed()

    def show_category(self, category: str) -> None:
        index = self.backup_category.findData(category)
        if index >= 0:
            self.backup_category.setCurrentIndex(index)

    def _category_changed(self, *_args) -> None:
        if not self.services:
            return
        category = str(self.backup_category.currentData() or "")
        self.render_slots(self.services.save_manager.list_slots(category) if category else [])

    def _show_category_menu(self, point: QPoint) -> None:
        if not self.services:
            return
        category = str(self.backup_category.currentData() or "")
        builtin = category in self.services.save_manager.BUILTIN_CATEGORIES
        menu = QMenu(self)
        create = menu.addAction("新建分类")
        rename = menu.addAction("重命名分类" if not builtin else "重命名分类(内置分类不可改)")
        delete = menu.addAction("删除分类" if not builtin else "删除分类(内置分类不可删)")
        rename.setEnabled(not builtin)
        delete.setEnabled(not builtin)
        chosen = menu.exec(point)
        if chosen is create:
            self._edit_category("")
        elif chosen is rename:
            self._edit_category(category)
        elif chosen is delete:
            self._delete_backup_category(category)

    def _edit_category(self, renaming: str) -> None:
        self._category_edit = renaming
        self.category_editor.setText(renaming)
        self.backup_category.hide()
        self.category_editor.show()
        self.category_editor.setFocus()
        self.category_editor.selectAll()

    def _commit_category_editor(self) -> None:
        renaming = self._category_edit
        if renaming is None:
            return
        self._category_edit = None
        name = self.category_editor.text().strip()
        self.category_editor.hide()
        self.backup_category.show()
        if not name or name == renaming:
            return
        manager = self.services.save_manager
        try:
            category = manager.rename_category(renaming, name) if renaming else manager.create_category(name)
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except (KeyError, OSError) as exc:
            return self.window_ref.show_task_error("重命名备份分类" if renaming else "创建备份分类", exception_payload(exc))
        self._render_categories(manager.list_categories(), category)
        self.window_ref.notify(f"分类已重命名为：{category}" if renaming else f"已创建分类：{category}")

    def _delete_backup_category(self, category: str) -> None:
        slots = self.services.save_manager.list_slots(category)
        if not show_app_dialog(
            self, "删除备份分类",
            f"确定删除“{category}”及其中 {len(slots)} 个备份？\n此操作不影响本机存档。",
            kind="question", confirm_text="确认删除", cancel_text="取消",
        ):
            return
        try:
            result = self.services.save_manager.delete_category(category)
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except (KeyError, OSError) as exc:
            return self.window_ref.show_task_error("删除备份分类", exception_payload(exc))
        self._render_categories(self.services.save_manager.list_categories())
        self.window_ref.notify(f"分类已删除 · {result['removed']} 个备份")

    def render_slots(self, slots: list[dict]) -> None:
        self.slots.clear()
        self._slot_rows.clear()
        automatic = str(self.backup_category.currentData() or "") == self.services.save_manager.AUTOMATIC_CATEGORY
        self.slots_hint.setText("写入存档或启动 Mod 前，这里会自动保留一份快照。" if automatic
                                else "还没有备份。点“备份当前”把本机存档复制到这里。")
        self.slots.setVisible(bool(slots))
        self.slots_hint.setVisible(not slots)
        for slot in slots:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, str(slot["id"]))
            item.setSizeHint(QSize(0, 54))
            self.slots.addItem(item)
            row = BackupSlotRow(slot)
            HoverFade(row)
            row.selected.connect(self._select_backup_by_id)
            row.inspectRequested.connect(self._inspect_backup)
            row.renameRequested.connect(self._rename_backup)
            row.restoreRequested.connect(self._restore_backup)
            row.deleteRequested.connect(self._delete_backup)
            self.slots.setItemWidget(item, row)
            self._slot_rows[str(slot["id"])] = row

    def _select_backup_item(self, item: QListWidgetItem) -> None:
        self._select_backup_by_id(str(item.data(Qt.ItemDataRole.UserRole)))

    def _select_backup_by_id(self, slot_id: str) -> None:
        for index in range(self.slots.count()):
            item = self.slots.item(index)
            selected = str(item.data(Qt.ItemDataRole.UserRole)) == slot_id
            if selected:
                self.slots.setCurrentItem(item)
            row = self._slot_rows.get(str(item.data(Qt.ItemDataRole.UserRole)))
            if row:
                row.set_selected(selected)

    def _rename_backup(self, slot_id: str, name: str) -> None:
        if not self.services:
            return
        try:
            self.services.save_manager.rename_slot(slot_id, name)
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except (KeyError, OSError) as exc:
            return self.window_ref.show_task_error("重命名备份存档", exception_payload(exc))
        self._category_changed()
        self.window_ref.notify("存档名称已更新")

    def _delete_backup(self, slot_id: str) -> None:
        if not self.services:
            return
        slot = self.services.save_manager.resolve_slot(slot_id)
        if not show_app_dialog(
            self, "删除备份存档", f"确定删除“{slot.get('name') or '未命名存档'}”？\n此操作只删除软件备份，不影响本机存档。",
            kind="question", confirm_text="确认删除", cancel_text="取消",
        ):
            return
        try:
            self.services.save_manager.delete_slot(slot_id)
        except ValueError as exc:
            return self.window_ref.notify(str(exc), True)
        except (KeyError, OSError) as exc:
            return self.window_ref.show_task_error("删除备份存档", exception_payload(exc))
        self._category_changed()
        self.window_ref.notify("备份存档已删除")

    def backup_current(self) -> None:
        if not self.services or not self.local_save_path or not Path(self.local_save_path).is_file():
            return self.window_ref.notify("请先定位有效的本机存档", True)
        category = str(self.backup_category.currentData() or self.services.save_manager.MANUAL_CATEGORY)
        name = f"{Path(self.local_save_path).stem} {datetime.now():%m-%d %H%M}"  # names become folders: no colon
        source = self.local_save_path

        def created(slot: dict) -> None:
            self._category_changed()
            row = self._slot_rows.get(str(slot["id"]))
            if row:
                row.start_rename()
            self.window_ref.notify("已备份当前存档，可直接输入名称后回车")

        self.window_ref.run_task(lambda: self.services.save_manager.create_slot(source, name, category=category),
                                 created, "备份当前存档", busy=(self.backup_button,))

    def _inspect_backup(self, slot_id: str) -> None:
        if self.services:
            self._load_workspace(str(self.services.save_manager.resolve_slot(slot_id)["path"]), local=False)

    def _restore_backup(self, slot_id: str) -> None:
        if not self.services:
            return
        local_path = self.local_save_path
        restore_backup_to_local(
            self, self.window_ref, self.services, slot_id,
            lambda _result: (self._category_changed(), self._load_workspace(local_path, local=True),
                             self.window_ref.notify("已恢复到本机，恢复前快照已存入“自动备份”")),
            busy=(self.slots,),
        )

    def overwrite_save(self) -> None:
        if not self.services or not self.path.text():
            return self.window_ref.notify("请先载入工作区存档", True)
        path, _ = QFileDialog.getOpenFileName(
            self, "选择要覆盖的存档", self._dialog_start(self.replacement_path or self.local_save_path),
            "Nightreign 存档 (*.sl2 *.co2 *.dat);;所有文件 (*)",
        )
        if not path:
            return
        destination = str(Path(path).resolve())
        self.replacement_path = destination
        self.services.save_settings({"replacementPath": destination})
        source = self.path.text()
        busy = (self.overwrite_button,)

        def write(steam_id: int) -> None:
            def overwrite_and_audit() -> dict:
                self.services.save_manager.replace_with_resigned(source, destination, steam_id)
                return self.services.inspect_save(destination)

            def completed(report: dict) -> None:
                self.path.setText(destination)
                self.show_report(report)
                self.window_ref.notify("已覆盖所选存档，覆盖前快照已存入“自动备份”")

            self.window_ref.run_task(overwrite_and_audit, completed, "覆盖到其他存档", busy=busy)

        confirm_save_write(self, self.window_ref, self.services, destination, "覆盖到其他存档", "确认覆盖",
                           f"来源：{source}", "覆盖前快照", write, busy)
