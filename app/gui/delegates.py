from __future__ import annotations

import math
import html
import re
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QAbstractListModel, QAbstractTableModel, QCollator, QEvent, QLocale, QModelIndex, QObject, QPointF, QRect, QRectF, QSize, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QListView,
    QListWidget,
    QMenu,
    QStyledItemDelegate,
    QStyle,
    QTableView,
    QWidget,
)

from app.gui.theme import accent_color, OVERLAY_RADIUS, readable_text
from app.services import AppServices


RELIC_COLORS = {
    "火燃 · 红": "#e0526b",
    "水滴 · 蓝": "#3f9cd6",
    "光耀 · 黄": "#e0bc48",
    "幽静 · 绿": "#46b878",
    "特殊": "#a78ee0",
}

RELIC_BADGES = {
    "火燃 · 红": "assets/relic-badges/red.png",
    "水滴 · 蓝": "assets/relic-badges/blue.png",
    "光耀 · 黄": "assets/relic-badges/yellow.png",
    "幽静 · 绿": "assets/relic-badges/green.png",
}


class SimpleTableModel(QAbstractTableModel):
    SORT_ROLE = Qt.ItemDataRole.UserRole + 7  # the raw cell value, so numbers sort by value

    def __init__(self, headers: list[str] | None = None, rows: list[list[object]] | None = None):
        super().__init__()
        self.headers = headers or []
        self.rows = rows or []
        self.cell_icons: dict[tuple[int, int], object] = {}
        self.cell_tooltips: dict[tuple[int, int], str] = {}
        self.header_visuals: dict[int, dict[str, str]] = {}

    def set_data(self, headers: list[str], rows: list[list[object]],
                 cell_icons: dict[tuple[int, int], object] | None = None,
                 centered: bool = False,
                 cell_tooltips: dict[tuple[int, int], str] | None = None,
                 header_visuals: dict[int, dict[str, str]] | None = None) -> None:
        self.beginResetModel()
        self.headers, self.rows = headers, rows
        self.cell_icons = cell_icons or {}
        self.cell_tooltips = cell_tooltips or {}
        self.header_visuals = header_visuals or {}
        self.centered = bool(centered)
        self.endResetModel()

    def set_cell_icon(self, row: int, column: int, path: str) -> None:
        self.cell_icons[(row, column)] = path

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole and getattr(self, "centered", False):
            return Qt.AlignmentFlag.AlignCenter
        value = self.rows[index.row()][index.column()]
        display = value.get("value") if isinstance(value, dict) else value
        if role == Qt.ItemDataRole.DisplayRole:
            return str(display if display not in (None, "") else "—").translate(str.maketrans("\uFF08\uFF09", "()"))
        if role == self.SORT_ROLE:
            return display
        if role == Qt.ItemDataRole.ForegroundRole and isinstance(value, dict):
            if value.get("color"):
                return QColor(readable_text(str(value["color"])))
            delta = int(value.get("delta", 0))
            return QColor(readable_text("#7de8ae")) if delta > 0 else QColor(readable_text("#ff8292")) if delta < 0 else None
        if role == Qt.ItemDataRole.ToolTipRole:
            tooltip = self.cell_tooltips.get((index.row(), index.column()))
            if tooltip:
                return tooltip.translate(str.maketrans("\uFF08\uFF09", "()"))
            if isinstance(value, dict) and int(value.get("delta", 0)):
                delta = int(value["delta"])
                return f"相对无转职 {'+' if delta > 0 else ''}{delta}"
        if role == Qt.ItemDataRole.TextAlignmentRole and isinstance(display, (int, float)):
            return Qt.AlignmentFlag.AlignCenter
        if role == Qt.ItemDataRole.UserRole + 5:
            return self.cell_icons.get((index.row(), index.column()), "")
        if role == Qt.ItemDataRole.UserRole + 6 and isinstance(value, dict):
            return value.get("tags") or []
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return str(section + 1) if role == Qt.ItemDataRole.DisplayRole else None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        visual = self.header_visuals.get(section, {})
        if role == Qt.ItemDataRole.DecorationRole and visual.get("icon"):
            return QIcon(visual["icon"])
        if role == Qt.ItemDataRole.ForegroundRole and visual.get("color"):
            return QColor(readable_text(visual["color"]))
        return None


class TableSortProxy(QSortFilterProxyModel):
    """Sorts a SimpleTableModel by one column: numbers by value, text in pinyin order with embedded
    numbers compared as numbers, and blanks last in either direction."""

    NUMBER, TEXT, BLANK = range(3)

    def __init__(self, source: SimpleTableModel):
        super().__init__()
        self.setSourceModel(source)
        self.setSortRole(SimpleTableModel.SORT_ROLE)
        self._collator = QCollator(QLocale(QLocale.Language.Chinese, QLocale.Country.China))
        self._collator.setNumericMode(True)

    @classmethod
    def _key(cls, value: object) -> tuple[int, float | str]:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return cls.NUMBER, float(value)
        text = str(value if value is not None else "").strip()
        if text in ("", "—", "-"):
            return cls.BLANK, ""
        try:
            return cls.NUMBER, float(text.replace(",", ""))
        except ValueError:
            return cls.TEXT, text

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        (kind_a, a), (kind_b, b) = self._key(left.data(self.sortRole())), self._key(right.data(self.sortRole()))
        if kind_a != kind_b:
            if self.BLANK in (kind_a, kind_b):
                # Descending order compares the pair the other way round.
                return (kind_a == self.BLANK) == (self.sortOrder() == Qt.SortOrder.DescendingOrder)
            return kind_a < kind_b
        if kind_a == self.TEXT:
            return self._collator.compare(a, b) < 0
        return a < b


def sortable_table(view: QTableView, source: SimpleTableModel, notify: Callable[[str], object]) -> TableSortProxy:
    """Show a table through a sort proxy with a FilterHeader that sorts on click, and let a right click copy
    a cell or its row as shown. Rows of the returned proxy must be mapped back to the source."""
    proxy = TableSortProxy(source)
    view.setModel(proxy)
    view.horizontalHeader().set_sortable(True)
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def shown(index: QModelIndex) -> str:
        # Tags are drawn as pills before the text, and a lone dash is hidden when there are tags.
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        tags = [str(tag) for tag in index.data(Qt.ItemDataRole.UserRole + 6) or []]
        return " ".join([*tags, *([text] if text != "—" or not tags else [])])

    def copy(text: str, what: str) -> None:
        QApplication.clipboard().setText(text)
        notify(f"已复制{what}")

    def menu(pos) -> None:
        index = view.indexAt(pos)
        if not index.isValid():
            return
        row = "\t".join(shown(proxy.index(index.row(), column)) for column in range(proxy.columnCount())
                        if not view.isColumnHidden(column))
        popup = QMenu(view)
        popup.addAction("复制单元格", lambda: copy(shown(index), "单元格"))
        popup.addAction("复制整行", lambda: copy(row, "整行"))
        popup.exec(view.viewport().mapToGlobal(pos))

    view.customContextMenuRequested.connect(menu)
    return proxy


class CatalogDelegate(QStyledItemDelegate):
    TONES = {
        "gray": (QColor(199, 196, 206, 26), QColor("#d2ced8")),
        "purple": (QColor(126, 85, 230, 45), QColor("#d1bcff")),
        "red": (QColor(218, 63, 84, 38), QColor("#ff9caa")),
        "green": (QColor(58, 190, 133, 36), QColor("#8de8bd")),
        "orange": (QColor(209, 111, 31, 40), QColor("#f5ba78")),
        "blue": (QColor(50, 143, 201, 40), QColor("#90d1f5")),
    }

    @staticmethod
    def _category_tone(text: str) -> str:
        if re.search("负面|异常|减益|诅咒", text): return "red"
        if re.search("恢复|生命|专注|治疗", text): return "green"
        if re.search("攻击|伤害|武器|投掷|魔法|祷告", text): return "orange"
        if re.search("队伍|队友|协力", text): return "blue"
        if re.search("能力|属性|技艺|绝招", text): return "purple"
        return "gray"

    def _pill(self, painter: QPainter, x: float, y: float, text: str, tone: str) -> float:
        fill, foreground = self.TONES[tone]
        width = painter.fontMetrics().horizontalAdvance(text) + 14
        painter.setPen(QPen(foreground, 1)); painter.setBrush(fill)
        painter.drawRoundedRect(QRectF(x, y, width, 19), 9, 9)
        painter.drawText(QRectF(x + 7, y, width - 14, 19), Qt.AlignmentFlag.AlignCenter, text)
        return x + width + 5

    def sizeHint(self, option, index) -> QSize:
        view = self.parent()
        width = view.gridSize().width() if isinstance(view, QListWidget) else 280
        return QSize(max(240, width), 118)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        rect = option.rect.adjusted(4, 4, -4, -4)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1))
        painter.setBrush(accent_color(82) if selected else Qt.GlobalColor.transparent)
        painter.drawRoundedRect(rect, OVERLAY_RADIUS, OVERLAY_RADIUS)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        text_left = rect.left() + 14
        if isinstance(icon, QIcon) and not icon.isNull():
            icon.paint(painter, int(rect.left() + 12), int(rect.top() + 18), 58, 58)
            text_left += 69
        lines = str(index.data(Qt.ItemDataRole.DisplayRole) or "").splitlines()
        painter.setPen(QColor("#f7f4fb"))
        font = option.font
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(text_left, rect.top() + 13, rect.right() - text_left - 10, 25), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lines[0] if lines else "")
        font.setBold(False); font.setPointSize(max(8, font.pointSize() - 1)); painter.setFont(font); painter.setPen(QColor("#d0c8d5"))
        if len(lines) > 1:
            painter.drawText(QRectF(text_left, rect.top() + 40, rect.right() - text_left - 10, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lines[1])
        metadata = index.data(Qt.ItemDataRole.UserRole + 1) or {}
        x, y = text_left, rect.top() + 67
        if metadata.get("kind") == "affix":
            category = metadata.get("category") or "其他"
            x = self._pill(painter, x, y, category, self._category_tone(category))
            stack = metadata.get("stack") or "叠加未知"
            tone = "red" if "不可" in stack else ("purple" if re.search("不同|部分|条件", stack) else ("green" if "可叠加" in stack else "gray"))
            x = self._pill(painter, x, y, stack, tone)
            if metadata.get("curse") and x < rect.right() - 55:
                self._pill(painter, x, y, "带负面", "red")
        else:
            x = self._pill(painter, x, y, metadata.get("size", "固定"), "purple")
            self._pill(painter, x, y, metadata.get("color", "特殊"), "gray")
        painter.restore()


class SaveRelicModel(QAbstractListModel):
    """Lightweight model used to filter large saves without rebuilding widgets."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.views: list[dict] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.views)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.views):
            return None
        view = self.views[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return view.get("name", "")
        if role == Qt.ItemDataRole.DecorationRole:
            return view.get("qicon")
        if role == Qt.ItemDataRole.UserRole:
            return view.get("item")
        if role == Qt.ItemDataRole.UserRole + 1:
            return view.get("metadata")
        return None

    def set_views(self, views: list[dict]) -> bool:
        signature = tuple(id(view) for view in views)
        if signature == getattr(self, "_signature", ()):
            return False
        self.beginResetModel()
        self.views = views
        self._signature = signature
        self.endResetModel()
        return True


class SaveRelicDelegate(CatalogDelegate):
    ROW_HEIGHT = 47  # three affix rows from y=82 leave room for the illegal summary line
    SUMMARY_TOP = 222

    def sizeHint(self, option, index) -> QSize:
        return QSize(360, 248)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect.adjusted(4, 4, -4, -4)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(QPen(QColor(255, 255, 255, 44), 1))
        painter.setBrush(accent_color(82) if selected else Qt.GlobalColor.transparent)
        painter.drawRoundedRect(rect, OVERLAY_RADIUS, OVERLAY_RADIUS)

        metadata = index.data(Qt.ItemDataRole.UserRole + 1) or {}
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        icon_left = rect.left() + 14
        icon_top = rect.top() + 14
        icon_size = 60
        if isinstance(icon, QIcon) and not icon.isNull():
            icon.paint(painter, int(icon_left), int(icon_top), icon_size, icon_size)
        color_name = str(metadata.get("color") or "特殊")
        color = RELIC_COLORS.get(color_name, RELIC_COLORS["特殊"])
        badge = metadata.get("colorBadge")
        badge_size = 26
        if isinstance(badge, QPixmap) and not badge.isNull():
            painter.drawPixmap(int(icon_left + icon_size - badge_size + 12),
                               int(icon_top + icon_size - badge_size + 5),
                               badge_size, badge_size, badge)
        else:
            painter.save()
            painter.translate(icon_left + icon_size + 1, icon_top + icon_size - 6)
            painter.rotate(45)
            painter.setPen(QPen(QColor(255, 255, 255, 190), 1))
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(-3.5, -3.5, 7, 7), 1, 1)
            painter.restore()

        text_left = rect.left() + 84
        right_edge = rect.right() - 10
        font = option.font
        font.setBold(True)
        font.setPointSize(max(10, font.pointSize()))
        painter.setFont(font)
        painter.setPen(QColor("#fbf8fc"))
        title_width = max(60, right_edge - text_left)
        name = str(metadata.get("name", "未知遗物"))
        painter.drawText(QRectF(text_left, rect.top() + 8, title_width, 38),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                         name)

        # Second line holds the size and deep/official tags, full text without squeezing.
        font.setBold(False)
        font.setPointSize(max(9, font.pointSize() - 1))
        painter.setFont(font)
        tags: list[str] = []
        if metadata.get("size"):
            tags.append(str(metadata.get("size")))
        kind = metadata.get("kind") or ""
        if kind == "深夜遗物":
            tags.append("深夜")
        elif kind == "官方遗物":
            tags.append("官方")
        if metadata.get("illegalLabel"):
            tags.append(str(metadata["illegalLabel"]))
        tag_x = text_left
        tag_y = rect.top() + 48
        for tag in tags:
            tone = "red" if tag.startswith("非法：") else (
                "purple" if tag == "深夜" else ("green" if tag == "官方" else "gray")
            )
            width = painter.fontMetrics().horizontalAdvance(tag) + 18
            self._pill(painter, tag_x, tag_y, tag, tone)
            tag_x += width + 5

        effects = list(metadata.get("effects") or [])
        curses = list(metadata.get("curses") or [])
        icons = list(metadata.get("affixIcons") or [])
        y = rect.top() + 82
        row_height = self.ROW_HEIGHT
        font.setPointSize(8)
        painter.setFont(font)
        for row in range(3):
            effect_name = str(effects[row]) if row < len(effects) and effects[row] else "—"
            curse = str(curses[row]) if row < len(curses) and curses[row] else ""
            pixmap = icons[row] if row < len(icons) and isinstance(icons[row], QPixmap) else None
            x = rect.left() + 14
            if pixmap is not None and effect_name != "—":
                painter.drawPixmap(int(x), int(y + 2), 18, 18, pixmap)
                x += 24
            remaining = right_edge - x
            if curse:
                single = painter.fontMetrics().horizontalAdvance(effect_name) + painter.fontMetrics().horizontalAdvance("丨") + painter.fontMetrics().horizontalAdvance(curse)
                if single <= remaining:
                    painter.setPen(QColor("#e6e2ea"))
                    painter.drawText(QRectF(x, y, remaining, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, effect_name)
                    ex = x + painter.fontMetrics().horizontalAdvance(effect_name)
                    painter.setPen(QColor("#c8a6ff"))
                    painter.drawText(QRectF(ex, y, remaining, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "丨" + curse)
                else:
                    painter.setPen(QColor("#e6e2ea"))
                    painter.drawText(QRectF(x, y, remaining, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, effect_name)
                    painter.setPen(QColor("#c8a6ff"))
                    painter.drawText(QRectF(x, y + 22, remaining, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, "丨" + curse)
            else:
                painter.setPen(QColor("#e6e2ea") if effect_name != "—" else QColor("#767a88"))
                painter.drawText(QRectF(x, y, remaining, row_height - 2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, effect_name)
            y += row_height
        summary = str(metadata.get("illegalSummary") or "")
        if summary:
            painter.setPen(QColor(readable_text("#ff9caa")))
            line = QRectF(rect.left() + 14, rect.top() + self.SUMMARY_TOP - 4, right_edge - rect.left() - 14, 18)
            painter.drawText(line, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(summary, Qt.TextElideMode.ElideRight, int(line.width())))
        painter.restore()


def affix_description_html(text: str) -> str:
    escaped = html.escape(str(text or "-")).replace("\n", "<br>")
    value = r"[+-]?\d+(?:\.\d+)?%?"
    pattern = re.compile(rf"(?<![\d/]){value}(?:\s*/\s*{value}){{2,}}")

    def color_values(match: re.Match[str]) -> str:
        parts = re.split(r"(\s*/\s*)", match.group())
        if len(parts) != 5:
            return match.group()
        return (
            f'<span style="color:#e8e7ef">{parts[0]}</span>{parts[1]}'
            f'<span style="color:#a7d9ff">{parts[2]}</span>{parts[3]}'
            f'<span style="color:#e0caff">{parts[4]}</span>'
        )

    return pattern.sub(color_values, escaped)


class TagCellDelegate(QStyledItemDelegate):
    SPECIES_TONES = {"普通龙": "orange", "古龙": "blue", "死诞者": "green", "虚空生物": "purple"}

    @staticmethod
    def _description_document(option, text: str, width: float, color: str = "#dfe2ea") -> QTextDocument:
        document = QTextDocument()
        document.setDefaultFont(option.font)
        document.setDocumentMargin(0)
        content = (affix_description_html(text) if color == "#dfe2ea"
                   else html.escape(text).replace("\n", "<br>"))
        document.setHtml(f'<div style="margin:0;color:{color}">{content}</div>')
        document.setTextWidth(max(40, width))
        return document

    def sizeHint(self, option, index) -> QSize:
        model = index.model()
        header = model.headerData(index.column(), Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "—")
        if header == "说明":
            view = self.parent()
            cell_width = view.columnWidth(index.column()) if isinstance(view, QTableView) else option.rect.width()
            document = self._description_document(option, text, cell_width - 12)
            return QSize(max(80, cell_width), max(44, math.ceil(document.size().height()) + 14))
        if header in ("词条名称", "敌人", "法术/祷告名", "备注"):
            view = self.parent()
            cell_width = view.columnWidth(index.column()) if isinstance(view, QTableView) else option.rect.width()
            icon_space = 34 if header in ("词条名称", "敌人", "法术/祷告名") and index.data(Qt.ItemDataRole.UserRole + 5) else 12
            width = max(40, cell_width - icon_space - 8)
            alignment = (Qt.AlignmentFlag.AlignCenter if header == "备注" else
                          Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            bounds = option.fontMetrics.boundingRect(
                QRect(0, 0, width, 10_000), alignment | Qt.TextFlag.TextWordWrap, text)
            return QSize(max(80, cell_width), max(44, bounds.height() + 14))
        if header not in ("类型", "种族", "叠加性", "从属"):
            return super().sizeHint(option, index)
        width = max(80, option.rect.width() - 12)
        metrics = option.fontMetrics
        advance = metrics.horizontalAdvance(text)
        if advance <= width:
            lines = 1
        else:
            lines = max(2, (advance + width - 1) // width)
        return QSize(max(80, width), lines * 17 + 12)

    def paint(self, painter: QPainter, option, index) -> None:
        model = index.model()
        header = model.headerData(index.column(), Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        text_color = foreground if isinstance(foreground, QColor) else None
        painter.save()
        if option.backgroundBrush.style() != Qt.BrushStyle.NoBrush:
            painter.fillRect(option.rect, option.backgroundBrush)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, accent_color(105))
        if header in ("词条名称", "敌人", "法术/祷告名"):
            icon_data = index.data(Qt.ItemDataRole.UserRole + 5)
            text_x = option.rect.left() + 8
            pixmap = icon_data if isinstance(icon_data, QPixmap) else QPixmap(str(icon_data or ""))
            if not pixmap.isNull():
                painter.drawPixmap(option.rect.left() + 6,
                                   option.rect.center().y() - 10, 20, 20,
                                   pixmap.scaled(20, 20, Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
                text_x += 24
            painter.setPen(text_color or QColor("#f2eff7"))
            text_rect = QRectF(text_x, option.rect.top() + 4,
                               option.rect.right() - text_x - 6, option.rect.height() - 8)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft |
                             Qt.TextFlag.TextWordWrap, str(index.data(Qt.ItemDataRole.DisplayRole) or "—"))
            painter.restore()
            return
        if header == "说明":
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "—")
            document = self._description_document(option, text, option.rect.width() - 12,
                                                  text_color.name() if text_color else "#dfe2ea")
            y = option.rect.top() + max(6, (option.rect.height() - document.size().height()) / 2)
            painter.setClipRect(option.rect.adjusted(3, 3, -3, -3))
            painter.translate(option.rect.left() + 6, y)
            document.drawContents(painter, QRectF(0, 0, option.rect.width() - 12,
                                                   document.size().height()))
            painter.restore()
            return
        if header == "备注":
            tags = list(index.data(Qt.ItemDataRole.UserRole + 6) or [])
            text = str(index.data(Qt.ItemDataRole.DisplayRole) or "—")
            x = float(option.rect.left() + 6)
            center_y = option.rect.center().y()
            for tag in tags:
                tone = self.SPECIES_TONES.get(str(tag), "gray")
                fill, foreground = CatalogDelegate.TONES[tone]
                width = painter.fontMetrics().horizontalAdvance(str(tag)) + 14
                pill = QRectF(x, center_y - 9.5, width, 19)
                painter.setPen(QPen(foreground, 1)); painter.setBrush(fill)
                painter.drawRoundedRect(pill, 9, 9)
                painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, str(tag))
                x += width + 5
            if text != "—":
                painter.setPen(text_color or QColor("#dfe2ea")); painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawText(QRectF(x, option.rect.top() + 4,
                                        option.rect.right() - x - 6, option.rect.height() - 8),
                                 Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, text)
            painter.restore()
            return
        if header not in ("类型", "种族", "叠加性", "从属") or (
                header == "从属" and index.data(Qt.ItemDataRole.DisplayRole) == "-"):
            painter.restore()
            return super().paint(painter, option, index)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "—")
        if text_color is not None:
            tone = "red"
        elif header == "种族":
            tone = self.SPECIES_TONES.get(text, "gray")
        elif header in ("类型", "从属"):
            tone = CatalogDelegate._category_tone(text)
        else:
            tone = "red" if "不可" in text else ("purple" if re.search("不同|部分|条件", text) else ("green" if "可叠加" in text else "gray"))
        fill, foreground = CatalogDelegate.TONES[tone]
        max_text_width = max(60, option.rect.width() - 14)
        line_height = 17
        metrics = painter.fontMetrics()
        advance = metrics.horizontalAdvance(text)
        lines = 1 if advance <= max_text_width else max(2, (advance + max_text_width - 1) // max_text_width)
        width = min(max_text_width, metrics.horizontalAdvance(text) + 18) if lines == 1 else max_text_width + 4
        height = lines * line_height + 8
        pill = QRectF(option.rect.center().x() - width / 2, option.rect.center().y() - height / 2, width, height)
        painter.setPen(QPen(foreground, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(pill, 9, 9)
        painter.drawText(QRectF(pill.left() + 6, pill.top() + 2, pill.width() - 12, pill.height() - 4),
                         Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)
        painter.restore()


class ActionDetailDelegate(TagCellDelegate):
    """Paint rich action cells on demand instead of allocating hundreds of labels."""

    RICH_ROLE = Qt.ItemDataRole.UserRole + 8

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.documents: dict[tuple, QTextDocument] = {}

    def document(self, text: str, font: QFont, width: int) -> QTextDocument:
        key = (text, font.toString(), width)
        if key not in self.documents:
            if len(self.documents) > 512:
                self.documents.clear()
            document = QTextDocument()
            document.setDefaultFont(font)
            document.setDocumentMargin(0)
            document.setHtml(f'<div style="text-align:center;color:#e5e6eb">{text}</div>')
            document.setTextWidth(max(20, width))
            self.documents[key] = document
        return self.documents[key]

    def paint(self, painter: QPainter, option, index) -> None:
        text = index.data(self.RICH_ROLE)
        if text is None:
            if index.model().headerData(index.column(), Qt.Orientation.Horizontal) == "备注":
                QStyledItemDelegate.paint(self, painter, option, index)
                return
            super().paint(painter, option, index)
            return
        document = self.document(str(text), option.font, option.rect.width() - 12)
        painter.save()
        if option.backgroundBrush.style() != Qt.BrushStyle.NoBrush:
            painter.fillRect(option.rect, option.backgroundBrush)
        painter.setClipRect(option.rect)
        painter.translate(option.rect.left() + 6,
                          option.rect.top() + max(4, (option.rect.height() - document.size().height()) / 2))
        document.drawContents(painter)
        painter.restore()


class FilterHeader(QHeaderView):
    filterClicked = Signal()
    filterSectionClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.filter_section = -1
        self.filter_sections: set[int] = set()
        self.active_sections: set[int] = set()
        self.map_style: bool = False
        self.square_badge: bool = False
        self.section_visuals: dict[int, dict[str, str]] = {}
        self._pulse_phase = 0.0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(55)
        self._pulse_timer.timeout.connect(self._pulse_tick)
        self.sortable = False
        self.sortIndicatorChanged.connect(self._sort_changed)

    def set_sortable(self, enabled: bool) -> None:
        """Clicking a section sorts ascending, then descending, then back to the model's own order.

        The header flips its (undrawn) sort indicator on every click; the model follows the indicator.
        """
        self.sortable = bool(enabled)
        self.setSectionsClickable(self.sortable)
        self.setSortIndicatorClearable(self.sortable)
        self.reset_sort()

    def reset_sort(self) -> None:
        self.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)

    def _sort_changed(self, section: int, order: Qt.SortOrder) -> None:
        if self.sortable:
            self.model().sort(section, order)
            self.viewport().update()

    def set_filter_section(self, section: int) -> None:
        self.filter_section = section
        self.viewport().update()

    def set_filter_sections(self, sections: set[int]) -> None:
        self.filter_sections = set(sections)
        self.viewport().update()

    def set_filter_active(self, sections: set[int]) -> None:
        self.active_sections = set(sections)
        if self.active_sections and not self._pulse_timer.isActive():
            self._pulse_timer.start()
        elif not self.active_sections:
            self._pulse_timer.stop()
            self._pulse_phase = 0.0
        self.viewport().update()

    def set_map_style(self, enabled: bool) -> None:
        """Draw every header section with the same custom routine so enabling a
        filter only changes the title colour, never its position."""
        self.map_style = bool(enabled)
        self.viewport().update()

    def set_section_visuals(self, visuals: dict[int, dict[str, str]]) -> None:
        self.section_visuals = dict(visuals)
        self.viewport().update()

    def _pulse_tick(self) -> None:
        self._pulse_phase += 0.22
        self.viewport().update()

    def section_rect(self, section: int) -> QRect:
        if section < 0:
            return QRect()
        return QRect(self.sectionViewportPosition(section), 0, self.sectionSize(section), self.height())

    def paintSection(self, painter: QPainter, rect, logical_index: int) -> None:
        self._paint_section(painter, rect, logical_index)
        if self.sortable and logical_index == self.sortIndicatorSection():
            self._paint_sort_chevron(painter, rect)

    def _paint_sort_chevron(self, painter: QPainter, rect) -> None:
        """A small chevron centred in the section's top padding, as in Explorer: up for ascending."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(255, 255, 255, 190), 1.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        x, y = rect.center().x() + 0.5, rect.top() + 5.0
        tip = -2.0 if self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder else 2.0
        painter.drawPolyline(QPolygonF([QPointF(x - 4, y - tip), QPointF(x, y + tip), QPointF(x + 4, y - tip)]))
        painter.restore()

    def _paint_section(self, painter: QPainter, rect, logical_index: int) -> None:
        accent = QColor(str(QApplication.instance().property("accentColor") or "#6554C9"))
        if self.map_style:
            # One fixed drawing routine for every column: same position and
            # font; only the colour of an active column pulses in place.
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.fillRect(rect, QColor(18, 18, 27, 170))
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
            painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
            if logical_index in self.active_sections:
                wave = (math.sin(self._pulse_phase) + 1.0) / 2.0
                target = QColor(min(255, accent.red() + 90),
                                min(255, accent.green() + 80),
                                min(255, accent.blue() + 130))
                text_color = QColor(
                    round(accent.red() + (target.red() - accent.red()) * wave),
                    round(accent.green() + (target.green() - accent.green()) * wave),
                    round(accent.blue() + (target.blue() - accent.blue()) * wave),
                )
            else:
                text_color = QColor("#e7e8ef")
            painter.setPen(QPen(text_color, 1))
            painter.setFont(self.font())
            text_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height())
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter,
                             str(self.model().headerData(
                                 logical_index, Qt.Orientation.Horizontal,
                                 Qt.ItemDataRole.DisplayRole) or ""))
            painter.restore()
            if logical_index == self.filter_section or logical_index in self.filter_sections:
                self._paint_filter_badge(painter, rect, accent, self.square_badge)
            return
        elif logical_index in self.section_visuals:
            visual = self.section_visuals[logical_index]
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.fillRect(rect, QColor(18, 18, 27, 170))
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
            painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
            text = str(self.model().headerData(logical_index, Qt.Orientation.Horizontal,
                                               Qt.ItemDataRole.DisplayRole) or "")
            icon_path = visual.get("icon", "")
            icon_width = 18 if icon_path and Path(icon_path).exists() else 0
            text_width = painter.fontMetrics().horizontalAdvance(text)
            start = rect.center().x() - (text_width + icon_width + (4 if icon_width else 0)) / 2
            if icon_width:
                pixmap = QPixmap(icon_path).scaled(18, 18, Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation)
                painter.drawPixmap(round(start), rect.center().y() - 9, pixmap)
                start += 22
            painter.setPen(QColor(readable_text(visual.get("color", "#e7e8ef"))))
            painter.drawText(QRectF(start, rect.top(), text_width + 4, rect.height()),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
            painter.restore()
        else:
            super().paintSection(painter, rect, logical_index)
        if logical_index == self.filter_section or logical_index in self.filter_sections:
            self._paint_filter_badge(painter, rect, accent, self.square_badge)

    @staticmethod
    def _paint_filter_badge(painter: QPainter, rect, accent: QColor, square: bool = False) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        badge = QRectF(rect.right() - 26, rect.top() + (rect.height() - 18) / 2.0, 20, 18)
        painter.setPen(QPen(accent, 1))
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 55))
        painter.drawRoundedRect(badge, 0 if square else 4, 0 if square else 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ffffff"))
        center = badge.center()
        painter.drawPolygon(QPolygonF([
            QPointF(center.x() - 4, center.y() - 2),
            QPointF(center.x() + 4, center.y() - 2),
            QPointF(center.x(), center.y() + 3),
        ]))
        painter.restore()

    def mousePressEvent(self, event) -> None:
        pos = event.position().toPoint()
        index = self.logicalIndexAt(pos)
        if index == self.filter_section or index in self.filter_sections:
            rect = self.section_rect(index)
            if pos.x() >= rect.right() - 30:
                if index == self.filter_section:
                    self.filterClicked.emit()
                if index in self.filter_sections:
                    self.filterSectionClicked.emit(index)
                return
        super().mousePressEvent(event)


class _SaveRelicFlowList(QListView):
    """Virtualized relic grid; large saves no longer paint every card at once."""

    def __init__(self, stable_height: int | None = None):
        super().__init__()
        # Without a stable height the list is as tall as all its rows and leaves scrolling to the page.
        self._stable_height = stable_height
        self.setObjectName("saveRelicList")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self._model = SaveRelicModel(self)
        self.setModel(self._model)
        self.setItemDelegate(SaveRelicDelegate(self))
        self.setSpacing(0)
        self.total_items = 0
        self._fitted = -1
        self._tooltip_key: tuple[int, int, str] | None = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)
        # A fixed-height list reserves its scrollbar: letting it appear/disappear while swapping
        # 474 relics for six changes the viewport width during IconMode layout and can make Qt
        # alternate between two and three rows.
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn if stable_height is not None else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

    def set_views(self, views: list[dict]) -> None:
        signature = tuple(id(view) for view in views)
        if signature == getattr(self._model, "_signature", ()):
            return
        # Reset + relayout must reach the backing store as one frame. Otherwise
        # Qt's transparent IconMode viewport can briefly paint the new six-card
        # preset over stale cells from the previous 474-card layout.
        self.setUpdatesEnabled(False)
        try:
            self._model.set_views(views)
            self._hide_tooltip()
            self.set_total(len(views))
            self.clearSelection()
            self.scrollToTop()
            self.doItemsLayout()
        finally:
            self.setUpdatesEnabled(True)
        self.viewport().repaint()

    def count(self) -> int:
        return self._model.rowCount()

    def set_total(self, count: int) -> None:
        self._hide_tooltip()
        self.total_items = count
        self._fit_height()

    def _fit_height(self) -> None:
        if self._stable_height is not None:
            height = self._stable_height
            if height != self._fitted:
                self._fitted = height
                self.setFixedHeight(height)
            return
        viewport = self.viewport().width()
        columns = 3 if viewport >= 720 else 2 if viewport >= 480 else 1
        rows = max(1, (self.total_items + columns - 1) // columns) if self.total_items else 1
        height = max(266, rows * 248 + 18)
        if height != self._fitted:
            self._fitted = height
            self.setFixedHeight(height)

    def _update_tooltip(self, pos) -> None:
        index_at = self.indexAt(pos)
        if not index_at.isValid():
            self._hide_tooltip()
            return
        metadata = index_at.data(Qt.ItemDataRole.UserRole + 1) or {}
        tips = list(metadata.get("tips") or [])
        rect = self.visualRect(index_at)
        y = pos.y() - rect.top()
        illegal_detail = str(metadata.get("illegalDetail") or "")
        if illegal_detail and 48 <= y <= 72:
            tag_x = 88
            if metadata.get("size"):
                tag_x += self.fontMetrics().horizontalAdvance(str(metadata["size"])) + 23
            kind = str(metadata.get("kind") or "")
            if kind in {"深夜遗物", "官方遗物"}:
                label = "深夜" if kind == "深夜遗物" else "官方"
                tag_x += self.fontMetrics().horizontalAdvance(label) + 23
            local_x = pos.x() - rect.left()
            illegal_width = self.fontMetrics().horizontalAdvance(str(metadata.get("illegalLabel") or "")) + 18
            if tag_x <= local_x <= tag_x + illegal_width:
                key = (index_at.row(), -1, illegal_detail)
                self._tooltip_key = key
                window = self.window()
                if hasattr(window, "show_tooltip"):
                    window.show_tooltip(self.viewport(), illegal_detail, self.viewport().mapToGlobal(pos))
                return
        if illegal_detail and y >= SaveRelicDelegate.SUMMARY_TOP:
            key = (index_at.row(), -2, illegal_detail)
            self._tooltip_key = key
            window = self.window()
            if hasattr(window, "show_tooltip"):
                window.show_tooltip(self.viewport(), illegal_detail, self.viewport().mapToGlobal(pos))
            return
        for index in range(3):
            start = 82 + index * SaveRelicDelegate.ROW_HEIGHT
            if start <= y <= start + SaveRelicDelegate.ROW_HEIGHT - 2:
                tip = tips[index] if index < len(tips) and tips[index] else ""
                if tip:
                    key = (index_at.row(), index, tip)
                    self._tooltip_key = key
                    window = self.window()
                    if hasattr(window, "show_tooltip"):
                        window.show_tooltip(self.viewport(), tip, self.viewport().mapToGlobal(pos), rich=True)
                else:
                    self._hide_tooltip()
                return
        self._hide_tooltip()

    def _hide_tooltip(self) -> None:
        if self._tooltip_key is not None:
            self._tooltip_key = None
            window = self.window()
            if hasattr(window, "hide_tooltip"):
                window.hide_tooltip(self.viewport())

    def eventFilter(self, watched, event) -> bool:
        if watched is self.viewport() and event.type() == QEvent.Type.MouseMove:
            self._update_tooltip(event.position().toPoint())
        elif watched is self.viewport() and event.type() in (QEvent.Type.Leave, QEvent.Type.Hide):
            self._hide_tooltip()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        viewport = self.viewport().contentsRect().width()
        if viewport >= 720:
            columns = 3
        elif viewport >= 480:
            columns = 2
        else:
            columns = 1
        # Leave a small, explicit safety gutter around every row. QListView's
        # style/layout rounding is otherwise able to decide that the last cell
        # misses by a pixel and wrap it, then reverse that decision next pass.
        width = (viewport - 24) // columns
        grid = QSize(max(240, width), 248)
        if self.gridSize() != grid:
            self.setGridSize(grid)
        self._fit_height()


def relic_views(items: list[dict], services: AppServices, asset: Callable[[str], str]) -> list[dict]:
    """Build the same card model used by the main save report."""
    views = []
    for item in items:
        relic_id = int(item.get("itemId", -1))
        relic = services.catalog.relic_by_id.get(relic_id, {})
        color = str(relic.get("colorName") or "特殊")
        kind = str(relic.get("kind") or ("深夜遗物" if relic.get("deep") else "普通遗物"))
        effects = list(item.get("effectNames") or [])
        curses = list(item.get("curseNames") or [])
        details = list(item.get("effectDetails") or [])
        affix_icons = []
        categories = set()
        tips = []
        for detail in details:
            category = str((detail or {}).get("category") or "")
            if category:
                categories.add(category)
            icon_path = asset(str((detail or {}).get("icon") or ""))
            affix_icons.append(QPixmap(icon_path).scaled(17, 17, Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation)
                               if icon_path and Path(icon_path).exists() else None)
        for index in range(3):
            parts = []
            if index < len(details) and details[index]:
                detail = details[index]
                explanation = str(detail.get("explanation") or "").strip()
                if explanation:
                    parts.append(f'<span style="color:#e6e2ea">{html.escape(explanation)}</span>')
            curse_details = list(item.get("curseDetails") or [])
            if index < len(curse_details) and curse_details[index]:
                explanation = str(curse_details[index].get("explanation") or "").strip()
                if explanation:
                    parts.append(f'<span style="color:#dfcaff">{html.escape(explanation)}</span>')
            tips.append('<div style="white-space:normal">' + "<br>".join(parts) + "</div>" if parts else "")
        badge_path = asset(RELIC_BADGES.get(color, ""))
        badge = QPixmap(badge_path).scaled(30, 30, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation) if badge_path and Path(badge_path).exists() else None
        icon_path = asset(str(relic.get("icon") or ""))
        name = str(relic.get("name") or f"遗物 {relic_id}")
        legal, skipped = bool(item.get("legal")), bool(item.get("skipped"))
        metadata = {
            "name": name, "kind": kind, "size": relic.get("sizeName") or "固定", "color": color,
            "effects": effects, "curses": curses, "affixIcons": affix_icons, "colorBadge": badge,
            "tips": tips, "legal": legal, "skipped": skipped,
            "illegalLabel": "" if legal or skipped else str(item.get("illegalLabel") or "非法：暴力修改"),
            "illegalDetail": "" if legal or skipped else str(item.get("illegalDetail") or "\n".join(item.get("reasons") or [])),
            "illegalSummary": "" if legal or skipped else str(item.get("illegalSummary") or ""),
        }
        views.append({
            "item": item, "relic_id": relic_id, "name": name, "kind": kind, "color": color,
            "deep": bool(relic.get("deep")), "legal": legal, "skipped": skipped,
            "categories": categories, "haystack": " ".join([name, str(relic_id), *effects, *curses]).casefold(),
            "qicon": QIcon(icon_path) if icon_path and Path(icon_path).exists() else None, "metadata": metadata,
        })
    return views
