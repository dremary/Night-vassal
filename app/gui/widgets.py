from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEasingCurve, QEvent, QItemSelectionModel, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QIcon, QImage, QIntValidator, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStyleOptionFocusRect,
    QStyleOptionTab,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.gui.delegates import _SaveRelicFlowList
from app.gui.theme import CARD_RADIUS, CONTROL_RADIUS, readable_text
from app.services import AppServices

if TYPE_CHECKING:
    from app.gui.window import NativeWindow


class StableComboBox(QComboBox):
    """Use an opaque Qt popup instead of the briefly flashing native popup surface."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        popup_view = QListView(self)
        popup_view.setUniformItemSizes(True)
        popup_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        popup_view.setAutoFillBackground(True)
        popup_view.viewport().setAutoFillBackground(True)
        popup_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setView(popup_view)
        self.currentIndexChanged.connect(self._sync_popup_selection)

    def _sync_popup_selection(self, index: int) -> None:
        selection = self.view().selectionModel()
        if selection is None:
            return
        if index < 0:
            selection.clearSelection()
        else:
            model_index = self.model().index(index, self.modelColumn(), self.rootModelIndex())
            selection.setCurrentIndex(
                model_index,
                QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
            )
        self.view().viewport().update()

    def showPopup(self) -> None:
        super().showPopup()
        self._sync_popup_selection(self.currentIndex())


def reload_icon(size: int = 20) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#f5f2f7"), 1.7))
    painter.drawArc(QRectF(3.5, 3.5, size - 7, size - 7), 35 * 16, 285 * 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#f5f2f7"))
    painter.drawPolygon(QPolygonF([QPointF(size - 5, 1.8), QPointF(size - 1.7, 5.1), QPointF(size - 6.4, 6.5)]))
    painter.end()
    return QIcon(pixmap)


def search_icon(size: int = 18) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#c5c7d0"), 1.5))
    painter.drawEllipse(QRectF(2.5, 2.5, 9, 9))
    painter.drawLine(QPointF(10.2, 10.2), QPointF(15, 15))
    painter.end()
    return QIcon(pixmap)


def chevron_icon(size: int = 12) -> QIcon:
    """Down chevron for buttons that open a list (the bundled font has no usable arrow glyph)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#f5f2f7"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPolyline(QPolygonF([QPointF(2.5, size * 0.38), QPointF(size / 2, size * 0.68), QPointF(size - 2.5, size * 0.38)]))
    painter.end()
    return QIcon(pixmap)


def _line_icon(size: int, draw: Callable[[QPainter, float], None]) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor("#f5f2f7"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    draw(painter, size)
    painter.end()
    return QIcon(pixmap)


def pencil_icon(size: int = 16) -> QIcon:
    return _line_icon(size, lambda p, s: (
        p.drawPolygon(QPolygonF([QPointF(s * .16, s * .84), QPointF(s * .24, s * .6), QPointF(s * .64, s * .2),
                                 QPointF(s * .8, s * .36), QPointF(s * .4, s * .76)])),
        p.drawLine(QPointF(s * .56, s * .28), QPointF(s * .72, s * .44))))


def trash_icon(size: int = 16) -> QIcon:
    return _line_icon(size, lambda p, s: (
        p.drawLine(QPointF(s * .18, s * .28), QPointF(s * .82, s * .28)),
        p.drawPolyline(QPolygonF([QPointF(s * .4, s * .28), QPointF(s * .42, s * .16), QPointF(s * .58, s * .16),
                                  QPointF(s * .6, s * .28)])),
        p.drawPolyline(QPolygonF([QPointF(s * .28, s * .28), QPointF(s * .32, s * .86), QPointF(s * .68, s * .86),
                                  QPointF(s * .72, s * .28)])),
        p.drawLine(QPointF(s * .44, s * .42), QPointF(s * .44, s * .72)),
        p.drawLine(QPointF(s * .56, s * .42), QPointF(s * .56, s * .72))))


def more_icon(size: int = 16) -> QIcon:
    def dots(p: QPainter, s: float) -> None:
        p.setBrush(QColor("#f5f2f7"))
        for x in (.22, .5, .78):
            p.drawEllipse(QPointF(s * x, s * .5), 1.1, 1.1)
    return _line_icon(size, dots)


def check_pixmap(size: int = 24, color: str = "#3fd394") -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    painter.setPen(QPen(QColor("#ffffff"), max(1.6, size / 10)))
    painter.drawPolyline(QPolygonF([
        QPointF(size * 0.28, size * 0.52),
        QPointF(size * 0.44, size * 0.68),
        QPointF(size * 0.74, size * 0.36),
    ]))
    painter.end()
    return pixmap


def warning_icon(path: str, size: int = 16) -> QIcon:
    if path and Path(path).exists():
        pixmap = QPixmap(path).scaled(
            size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        return QIcon(pixmap)
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#d23a4e"))
    painter.drawPolygon(QPolygonF([
        QPointF(size / 2, 1), QPointF(size - 1, size - 2), QPointF(1, size - 2),
    ]))
    painter.setPen(QPen(QColor("#ffffff"), max(1.4, size / 8), Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(size / 2, size * .32), QPointF(size / 2, size * .62))
    painter.drawPoint(QPointF(size / 2, size * .78))
    painter.end()
    return QIcon(pixmap)


def layered_pixmap(base_path: str, overlay_path: str, size: int = 64) -> QPixmap:
    """Compose two game UI assets without baking generated variants into the bundle."""
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for path in (base_path, overlay_path):
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            painter.drawPixmap(QRect(0, 0, size, size), pixmap)
    painter.end()
    return result


@lru_cache(maxsize=20)
def _weapon_rarity_frame(frame_path: str, rarity: int) -> QPixmap:
    """Reproduce the equipment GFx rarity layers and their per-frame color transforms."""
    colors = (
        ((79, 79, 79), (146, 146, 146)),
        ((61, 82, 100), (108, 131, 166)),
        ((79, 61, 102), (159, 123, 182)),
        ((108, 79, 51), (192, 166, 110)),
    )
    root = Path(frame_path).parent
    result = QImage(frame_path).convertToFormat(QImage.Format.Format_ARGB32)
    if result.isNull():
        return QPixmap()
    for name, multipliers in zip(("MENU_In_Motif_02.png", "MENU_In_Motif_03.png"), colors[max(0, min(3, rarity))]):
        motif = QImage(str(root / name)).convertToFormat(QImage.Format.Format_ARGB32)
        for y in range(motif.height()):
            for x in range(motif.width()):
                pixel = motif.pixelColor(x, y)
                pixel.setRed(pixel.red() * multipliers[0] // 256)
                pixel.setGreen(pixel.green() * multipliers[1] // 256)
                pixel.setBlue(pixel.blue() * multipliers[2] // 256)
                motif.setPixelColor(x, y, pixel)
        painter = QPainter(result)
        painter.drawImage(0, 0, motif)
        painter.end()
    return QPixmap.fromImage(result)


@lru_cache(maxsize=256)
def weapon_slot_pixmap(frame_path: str, icon_path: str, rarity: int = 0, size: int = 128) -> QPixmap:
    """Compose the game's rarity motif and item icon without the selection cursor."""
    frame = _weapon_rarity_frame(frame_path, rarity)
    icon = QPixmap(icon_path)
    if frame.isNull() or icon.isNull():
        return QPixmap()
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    slot_width = round(size * 184 / 208)
    painter.drawPixmap(QRect(0, 0, slot_width, size), frame)
    painter.drawPixmap(QRect(5, 8, slot_width - 10, size - 17), icon)
    painter.end()
    return result


def diamond_pixmap(color: str, size: int = 8) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor(255, 255, 255, 170), 1))
    painter.setBrush(QColor(color))
    painter.translate(size / 2, size / 2)
    painter.rotate(45)
    painter.drawRoundedRect(QRectF(-size * 0.28, -size * 0.28, size * 0.56, size * 0.56), 1.5, 1.5)
    painter.end()
    return pixmap


def card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    return frame


def scroll_page() -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    body = QWidget()
    body.setMaximumWidth(1260)
    body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    layout = QVBoxLayout(body)
    layout.setContentsMargins(28, 24, 28, 36)
    layout.setSpacing(14)
    area.setWidget(body)
    area.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    return area, body, layout


def title(text: str, subtitle: str = "") -> QWidget:
    box = QWidget()
    row = QVBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 4)
    heading = QLabel(text)
    heading.setObjectName("pageTitle")
    row.addWidget(heading)
    if subtitle:
        label = QLabel(subtitle)
        label.setObjectName("muted")
        row.addWidget(label)
    return box


def title_with_icon(text: str, icon_name: str, root: Path, subtitle: str = "",
                    centered: bool = False) -> QWidget:
    """Page heading with the matching top-bar module icon, sized like the title."""
    box = QWidget()
    outer = QVBoxLayout(box)
    outer.setContentsMargins(0, 0, 0, 4)
    outer.setSpacing(2)
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(12)
    icon = QLabel()
    icon.setFixedSize(46, 46)
    icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    pixmap = QPixmap(str(root / "app" / "ui" / "assets" / "game" / "nav" / icon_name))
    if not pixmap.isNull():
        icon.setPixmap(pixmap.scaled(
            34, 34, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))
    heading = QLabel(text)
    heading.setObjectName("pageTitle")
    heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if centered:
        row.addStretch(1)
        row.addWidget(icon)
        row.addWidget(heading)
        row.addStretch(1)
    else:
        row.addWidget(icon)
        row.addWidget(heading)
        row.addStretch(1)
    outer.addLayout(row)
    if subtitle:
        label = QLabel(subtitle)
        label.setObjectName("muted")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter if centered else Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(label)
    return box


def heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("heading")
    return label


class HoverFade(QObject):
    """Eases a widget's hover and press states in and out; stylesheet states switch instantly.

    A button is drawn by its style at rest, hovered and pressed, and the animation mixes the three
    backgrounds, so every button keeps its own stylesheet colors. The label is drawn once, in the nearest
    state, straight onto the widget: text rendered offscreen would lose ClearType for the length of the fade.
    Other widgets (list rows) get a light layer over their normal paint instead.
    """

    HOVER_ALPHA, PRESS_ALPHA = 16, 16

    def __init__(self, widget: QWidget, radius: int = CONTROL_RADIUS):
        super().__init__(widget)
        self.widget = widget
        self.radius = radius
        self.hover = self.press = 0.0
        self._hover = self._animation("hover")
        self._press = self._animation("press")
        if isinstance(widget, QPushButton):
            # The signals also follow the space key and a drag off the button.
            widget.pressed.connect(lambda: self._to(self._press, self.press, 1.0, 80))
            widget.released.connect(lambda: self._to(self._press, self.press, 0.0, 250))
        widget.installEventFilter(self)

    @staticmethod
    def suits(widget: QObject) -> bool:
        """A button the stylesheet paints; custom-painted ones keep their own paint."""
        return isinstance(widget, QPushButton) and type(widget).paintEvent is QPushButton.paintEvent

    def _animation(self, name: str) -> QVariantAnimation:
        animation = QVariantAnimation(self)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(lambda value: setattr(self, name, float(value)))
        # A QObject receiver disconnects automatically when the button is destroyed.
        animation.valueChanged.connect(self.widget.update)
        self.widget.destroyed.connect(animation.stop)
        return animation

    @staticmethod
    def _to(animation: QVariantAnimation, current: float, target: float, duration: int) -> None:
        animation.stop()
        animation.setStartValue(current)
        animation.setEndValue(target)
        animation.setDuration(duration)
        animation.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        button = isinstance(watched, QPushButton)
        if kind == QEvent.Type.Enter:
            self._to(self._hover, self.hover, 1.0, 150)
        elif kind == QEvent.Type.Leave:
            self._to(self._hover, self.hover, 0.0, 250)
            self._to(self._press, self.press, 0.0, 250)
        elif kind == QEvent.Type.Hide:
            self._hover.stop()
            self._press.stop()
            self.hover = self.press = 0.0
        elif kind == QEvent.Type.MouseButtonPress and not button:
            self._to(self._press, self.press, 1.0, 80)
        elif kind == QEvent.Type.MouseButtonRelease and not button:
            self._to(self._press, self.press, 0.0, 250)
        elif kind == QEvent.Type.Paint and watched.isEnabled():
            if button:
                self._paint_button(watched)
                return True
            if self.hover or self.press:
                watched.paintEvent(event)
                painter = QPainter(watched)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, round(self.HOVER_ALPHA * self.hover + self.PRESS_ALPHA * self.press)))
                painter.drawRoundedRect(QRectF(watched.rect()).adjusted(1, 1, -1, -1), self.radius, self.radius)
                return True
        return False

    def _paint_button(self, button: QPushButton) -> None:
        State, Element = QStyle.StateFlag, QStyle.ControlElement
        style = button.style()
        option = QStyleOptionButton()
        button.initStyleOption(option)
        rest = option.state & ~(State.State_MouseOver | State.State_Sunken)
        layers = ((rest, (1 - self.hover) * (1 - self.press)),
                  (rest | State.State_MouseOver, self.hover * (1 - self.press)),
                  (rest | State.State_MouseOver | State.State_Sunken, self.press))
        nearest, weight = max(layers, key=lambda layer: layer[1])
        painter = QPainter(button)
        if weight > 0.999:
            option.state = nearest
            style.drawControl(Element.CE_PushButton, option, painter, button)
            return
        # Each layer is scaled by its weight, then the layers are added: the weights sum to one, so the mix is
        # an exact blend even for translucent backgrounds. (Plus with painter opacity would src-over the alpha.)
        ratio = button.devicePixelRatioF()
        size = QSize(math.ceil(button.width() * ratio), math.ceil(button.height() * ratio))
        mix = self._canvas(size, ratio)
        mixer = QPainter(mix)
        mixer.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for state, share in layers:
            if share > 0.001:
                layer = self._canvas(size, ratio)
                layer_painter = QPainter(layer)
                option.state = state
                style.drawControl(Element.CE_PushButtonBevel, option, layer_painter, button)
                layer_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                layer_painter.fillRect(button.rect(), QColor(0, 0, 0, round(share * 255)))
                layer_painter.end()
                mixer.drawImage(0, 0, layer)
        mixer.end()
        painter.drawImage(0, 0, mix)
        # The rest of CE_PushButton as QCommonStyle draws it: the label, then the keyboard focus frame.
        option.state = nearest
        label = QStyleOptionButton(option)
        label.rect = style.subElementRect(QStyle.SubElement.SE_PushButtonContents, option, button)
        style.drawControl(Element.CE_PushButtonLabel, label, painter, button)
        if option.state & State.State_HasFocus:
            focus = QStyleOptionFocusRect()
            focus.initFrom(button)
            focus.rect = style.subElementRect(QStyle.SubElement.SE_PushButtonFocusRect, option, button)
            style.drawPrimitive(QStyle.PrimitiveElement.PE_FrameFocusRect, focus, painter, button)

    @staticmethod
    def _canvas(size: QSize, ratio: float) -> QImage:
        image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        return image


class CardShadow(QWidget):
    """A soft shadow painted around a card, beneath it in the same parent.

    Stylesheets have no shadows, and a drop-shadow graphics effect would re-render the card's whole
    content (a long relic list included) on every repaint. Only the outside of the card is shaded, so a
    transparent card stays clear.
    """

    SPREAD, OFFSET, LAYERS, LAYER_ALPHA = 16, 4, 8, 9

    def __init__(self, card: QWidget, radius: int = CARD_RADIUS):
        super().__init__(card.parentWidget())
        self.card = card
        self.radius = radius
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        card.installEventFilter(self)
        self._sync()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Hide):
            self._sync()
        return False

    def _sync(self) -> None:
        spread = self.SPREAD
        self.setGeometry(self.card.geometry().adjusted(-spread, -spread, spread, spread + self.OFFSET))
        self.setVisible(not self.card.isHidden())
        self.stackUnder(self.card)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(self.SPREAD, self.SPREAD, self.card.width(), self.card.height())
        outside = QPainterPath()
        outside.addRect(QRectF(self.rect()))
        inside = QPainterPath()
        inside.addRoundedRect(card, self.radius, self.radius)
        painter.setClipPath(outside.subtracted(inside))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, self.LAYER_ALPHA))
        # Stacked, growing rounded rects: the overlap fades the shadow out with distance from the card.
        step = self.SPREAD / self.LAYERS
        for layer in range(1, self.LAYERS + 1):
            grow = layer * step
            painter.drawRoundedRect(card.translated(0, self.OFFSET).adjusted(-grow, -grow, grow, grow),
                                    self.radius + grow, self.radius + grow)


class FloatingTooltip(QLabel):
    """Immediate application tooltip without the native delay/expiry cycle."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("floatingTooltip")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._owner: QWidget | None = None
        self._text = ""
        self._rich = False
        self.hide()

    def show_for(self, owner: QWidget, text: str, global_pos, rich: bool = False) -> None:
        text = str(text or "").strip().translate(str.maketrans("\uFF08\uFF09", "()"))
        if not text:
            self.hide_for(owner)
            return
        if owner is not self._owner:
            self.hide_for()
            self._owner = owner
            owner.destroyed.connect(self._owner_destroyed)
        if text != self._text or rich != self._rich:
            self._text = text
            self._rich = rich
            self.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
            self.setText(text)
            metrics = self.fontMetrics()
            if rich:
                document = QTextDocument()
                document.setDefaultFont(self.font())
                document.setDocumentMargin(0)
                document.setHtml(text)
                content_width = min(452, max(36, math.ceil(document.idealWidth())))
                document.setTextWidth(content_width)
                height = math.ceil(document.size().height()) + 20
            else:
                lines = text.splitlines() or [text]
                content_width = min(452, max(36, max(metrics.horizontalAdvance(line) for line in lines)))
                line_count = sum(max(1, math.ceil(metrics.horizontalAdvance(line) / max(1, content_width))) for line in lines)
                height = line_count * metrics.lineSpacing() + 20
            self.setFixedSize(content_width + 28, max(36, height))
        parent = self.parentWidget()
        point = parent.mapFromGlobal(global_pos) + QPointF(14, 18).toPoint()
        point.setX(max(8, min(point.x(), parent.width() - self.width() - 8)))
        if point.y() + self.height() > parent.height() - 8:
            point.setY(max(8, parent.mapFromGlobal(global_pos).y() - self.height() - 12))
        self.move(point)
        self.show()
        self.raise_()

    def hide_for(self, owner: QWidget | None = None) -> None:
        if (owner is None or owner is self._owner or
                (self._owner is not None and owner.isAncestorOf(self._owner))):
            if self._owner is not None:
                self._owner.destroyed.disconnect(self._owner_destroyed)
            self._owner = None
            self._text = ""
            self._rich = False
            self.hide()

    def _owner_destroyed(self) -> None:
        # Clear the reference before hiding: the owner is already being destroyed.
        self._owner = None
        self.hide_for()


class SimulatorTooltips(QObject):
    """Use the existing immediate tooltip in the panel and its modal windows."""

    FACTORY_ROLE = Qt.ItemDataRole.UserRole + 12

    def __init__(self, panel: QWidget):
        super().__init__(panel)
        self.panel = panel
        self.active: FloatingTooltip | None = None
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind not in (QEvent.Type.Show, QEvent.Type.Enter, QEvent.Type.MouseMove,
                        QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.ToolTip):
            return False
        if not isinstance(watched, QWidget) or isinstance(watched, FloatingTooltip):
            return False
        ancestor = watched
        while ancestor is not None and ancestor is not self.panel:
            ancestor = ancestor.parent()
        if ancestor is None:
            return False
        if kind == QEvent.Type.Show:
            watched.setMouseTracking(True)
            return False
        if kind in (QEvent.Type.Leave, QEvent.Type.Hide):
            if self.active is not None:
                self.active.hide_for(watched)
            return False
        if kind == QEvent.Type.ToolTip:
            return True
        text = watched.toolTip()
        rich = bool(watched.property("richTooltip"))
        factory = watched.property("tooltipFactory")
        if callable(factory):
            text, rich = factory(), True
        position = watched.mapFromGlobal(QCursor.pos())
        if kind == QEvent.Type.MouseMove:
            position = event.position().toPoint()
        view = watched.parentWidget()
        if isinstance(view, QAbstractItemView) and watched is view.viewport():
            index = view.indexAt(position)
            text = str(index.data(Qt.ItemDataRole.ToolTipRole) or "") if index.isValid() else ""
            factory = index.data(self.FACTORY_ROLE) if index.isValid() else None
            if callable(factory):
                text, rich = factory(), True
                view.model().setData(index, text, Qt.ItemDataRole.ToolTipRole)
                view.model().setData(index, None, self.FACTORY_ROLE)
                view.model().setData(index, True, self.FACTORY_ROLE + 1)
            rich = rich or bool(index.data(self.FACTORY_ROLE + 1))
            if isinstance(view, _SaveRelicFlowList) and index.isValid():
                metadata = index.data(Qt.ItemDataRole.UserRole + 1) or {}
                row = (position.y() - view.visualRect(index).top() - 82) // 52
                tips = metadata.get("tips", [])
                text = tips[row] if 0 <= row < len(tips) else ""
                rich = bool(text)
        elif isinstance(watched, QTabBar):
            index = watched.tabAt(position)
            text = watched.tabToolTip(index) if index >= 0 else ""
        if not text:
            if (self.active is not None and
                    (self.active._owner is None or not watched.isAncestorOf(self.active._owner))):
                self.active.hide_for()
            return False
        host = watched.window()
        tip = getattr(host, "_simulator_tooltip", None)
        if tip is None:
            tip = FloatingTooltip(host)
            host._simulator_tooltip = tip
            tip.destroyed.connect(lambda _object=None, current=tip: self._tooltip_destroyed(current))
        if self.active is not None and self.active is not tip:
            self.active.hide_for()
        self.active = tip
        tip.show_for(watched, text.translate(str.maketrans("\uFF08\uFF09", "()")),
                     watched.mapToGlobal(position), rich=rich)
        return False

    def _tooltip_destroyed(self, tip: FloatingTooltip) -> None:
        if tip is self.active:
            self.active = None


class IconTabs(QTabBar):
    """Keep icon-only tabs centered independently of Qt's text-label spacing."""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        for index in range(self.count()):
            option = QStyleOptionTab()
            self.initStyleOption(option, index)
            icon = QIcon(self.tabIcon(index))
            option.icon = QIcon()
            painter.save()
            self.style().drawControl(QStyle.ControlElement.CE_TabBarTabShape, option, painter, self)
            painter.restore()
            rect = self.tabRect(index)
            size = self.iconSize()
            target = QRect(0, 0, size.width(), size.height())
            target.moveCenter(rect.center())
            icon.paint(painter, target)


class HoverHelpButton(QPushButton):
    def __init__(self, tip: str, *, text_sized: bool = False, rich: bool = False):
        super().__init__("?")
        self.tip = tip
        self.text_sized = text_sized
        self.rich = rich
        self.setObjectName("help")
        self.setAccessibleDescription(tip)
        self.setFixedSize(20, 20)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.setMouseTracking(True)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if self.text_sized and event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            size = self.fontMetrics().height()
            style = (f"QPushButton {{ min-width:{size}px; max-width:{size}px; "
                     f"min-height:{size}px; max-height:{size}px; padding:0; border:0; }}")
            if self.styleSheet() != style:
                self.setStyleSheet(style)
            self.setFixedSize(size, size)

    def _show_tip(self, global_pos=None) -> None:
        window = self.window()
        if hasattr(window, "show_tooltip"):
            window.show_tooltip(self, self.tip, global_pos or QCursor.pos(), rich=self.rich)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor("#202027"), 1))
        painter.setBrush(QColor("#ffffff" if self.underMouse() else "#ededf2"))
        painter.drawEllipse(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1))
        painter.setPen(QColor("#202027"))
        font = painter.font()
        font.setBold(True)
        if not self.text_sized:
            font.setPointSize(9)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "?")

    def enterEvent(self, event) -> None:
        self.update()
        self._show_tip()
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self._show_tip(event.globalPosition().toPoint())
        # The map canvas handles its own hover; do not let it dismiss this tip.
        event.accept()

    def leaveEvent(self, event) -> None:
        self.update()
        window = self.window()
        if hasattr(window, "hide_tooltip"):
            window.hide_tooltip(self)
        super().leaveEvent(event)


def help_button(tip: str, *, text_sized: bool = False, rich: bool = False) -> QPushButton:
    return HoverHelpButton(tip, text_sized=text_sized, rich=rich)


def primary(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("primary")
    return button


def filter_action(text: str) -> QPushButton:
    """Compact filter command whose width follows its translated label."""
    button = QPushButton(text)
    button.setObjectName("filterAction")
    button.setFixedHeight(28)
    button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 22)
    button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    return button


def price_field(value: int = 1) -> QLineEdit:
    field = QLineEdit(str(max(1, min(9999, int(value)))))
    field.setObjectName("priceInput")
    field.setValidator(QIntValidator(1, 9999, field))
    field.setMaxLength(4)
    field.setFixedWidth(78)
    field.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return field


def configure_table(view: QTableView) -> None:
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setFrameShape(QFrame.Shape.NoFrame)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.verticalHeader().setVisible(False)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    view.horizontalHeader().setStretchLastSection(True)


class BasePage(QWidget):
    def __init__(self, window: "NativeWindow"):
        super().__init__()
        self.window_ref = window
        self.services: AppServices | None = None

    def set_services(self, services: AppServices, boot: dict) -> None:
        self.services = services

    def asset(self, relative: str) -> str:
        if not relative:
            return ""
        path = Path(relative)
        return str(path if path.is_absolute() else self.window_ref.root / "app" / "ui" / path)


class PillStrip(QWidget):
    def __init__(self):
        super().__init__()
        self.texts: list[str] = []
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        self.setFixedHeight(36)
        self.setMaximumWidth(900)

    def _pill_font(self) -> QFont:
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        return font

    def _pill_width(self, text: str) -> int:
        return QFontMetrics(self._pill_font()).boundingRect(text).width() + 42

    def set_texts(self, texts: list[str]) -> None:
        available = 830
        fitted: list[str] = []
        used = 0
        for text in texts:
            width = self._pill_width(text)
            extra = width + (self.row.spacing() if fitted else 0)
            if fitted and used + extra > available:
                continue
            fitted.append(text)
            used += extra
            if used >= available:
                break
        self.texts = fitted or list(texts[:1])
        while self.row.count():
            item = self.row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text in self.texts:
            label = QLabel(text)
            label.setObjectName("quotePill")
            label.setFont(self._pill_font())
            label.setWordWrap(False)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFixedWidth(self._pill_width(text))
            label.setFixedHeight(36)
            label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            self.row.addWidget(label)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        width = sum(self._pill_width(text) for text in self.texts)
        width += max(0, len(self.texts) - 1) * self.row.spacing()
        return QSize(min(900, max(1, width)), 36)


class _ToolPopupGuard(QObject):
    """Give a Qt.Tool popup Popup-like dismissal without losing Windows IME."""

    def __init__(self, popup: QWidget):
        super().__init__(popup)
        self._popup = popup
        app = QApplication.instance()
        app.installEventFilter(self)
        popup.destroyed.connect(self._release)

    def _release(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self.deleteLater()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._popup.close()
            return True
        if event.type() not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            return False
        global_position = getattr(event, "globalPosition", None)
        if callable(global_position) and self._popup.frameGeometry().contains(global_position().toPoint()):
            return False
        widget = watched if isinstance(watched, QWidget) else None
        while widget is not None:
            if widget is self._popup:
                return False
            widget = widget.parentWidget()
        self._popup.close()
        return True


class AffixPicker(QPushButton):
    affixSelected = Signal(int)

    def __init__(self, placeholder: str, *, icon_root: Path | None = None,
                 reserve_icon: bool = False):
        super().__init__(placeholder)
        self.setObjectName("affixPicker")
        self.placeholder = placeholder
        self.options: list[dict] = []
        self.current_id = -1
        self.warning_path = ""
        self.icon_root = icon_root
        self.reserve_icon = reserve_icon
        self.disable_conflicts = False
        self.tone_resolver: Callable[[int], tuple[QColor, str]] | None = None
        self.filter_state: dict = {
            "showConflicts": True, "excludedCategories": set(), "panelVisible": True,
        }
        self.clicked.connect(self.open_popup)
        if reserve_icon:
            self.setIconSize(QSize(24, 24))
            self.setIcon(self._empty_icon())

    def _empty_icon(self) -> QIcon:
        pixmap = QPixmap(self.iconSize())
        pixmap.fill(Qt.GlobalColor.transparent)
        return QIcon(pixmap)

    def _option_icon(self, option: dict | None) -> QIcon:
        raw_path = str((option or {}).get("icon") or "")
        path = Path(raw_path) if raw_path else None
        if path is not None and not path.is_absolute() and self.icon_root is not None:
            path = self.icon_root / path
        if (option or {}).get("requiresHeld") and self.icon_root is not None:
            held = self.icon_root / "assets" / "game" / "status" / "MENU_MenuIcon_40100.png"
            if path is not None and path.is_file():
                return QIcon(layered_pixmap(str(path), str(held)))
            if held.is_file():
                return QIcon(str(held))
        if path is None or not path.is_file():
            return self._empty_icon() if self.reserve_icon else QIcon()
        return QIcon(str(path))

    def set_options(self, options: list[dict]) -> None:
        self.options = options

    def currentData(self) -> int:
        return self.current_id

    def set_current(self, effect_id: int, emit: bool = True) -> None:
        self.current_id = int(effect_id)
        item = next((item for item in self.options if int(item["id"]) == self.current_id), None)
        self.setProperty("negative", bool(item and item.get("isCurse")))
        self.style().unpolish(self)
        self.style().polish(self)
        self.setText(str(item["name"]).translate(str.maketrans("\uFF08\uFF09", "()"))
                     if item and self.current_id not in (-1, 0) else self.placeholder)
        if self.reserve_icon:
            self.setIcon(self._option_icon(item if self.current_id not in (-1, 0) else None))
        if emit:
            self.affixSelected.emit(self.current_id)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor("#bec0ca"), 1.3))
        x, y = self.width() - 17, self.height() / 2
        painter.drawLine(QPointF(x - 3, y - 4), QPointF(x, y - 7))
        painter.drawLine(QPointF(x, y - 7), QPointF(x + 3, y - 4))
        painter.drawLine(QPointF(x - 3, y + 4), QPointF(x, y + 7))
        painter.drawLine(QPointF(x, y + 7), QPointF(x + 3, y + 4))

    def open_popup(self) -> None:
        if not self.options:
            return
        popup = QFrame(self, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        popup.setObjectName("affixPopup")
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        popup.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        popup._dismiss_guard = _ToolPopupGuard(popup)
        popup.setFixedSize(700, 470)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        search_row = QHBoxLayout()
        search = QLineEdit()
        search.setObjectName("affixSearch")
        search.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        search.setPlaceholderText("搜索词条…")
        search.addAction(search_icon(), QLineEdit.ActionPosition.LeadingPosition)
        search_row.addWidget(search, 1)
        panel_toggle = QPushButton("筛选 ▾")
        panel_toggle.setObjectName("modeTab")
        panel_toggle.setCheckable(True)
        panel_toggle.setChecked(True)
        panel_toggle.setFixedWidth(72)
        search_row.addWidget(panel_toggle)
        layout.addLayout(search_row)

        body = QHBoxLayout()
        body.setSpacing(10)
        choices = QListWidget()
        choices.setObjectName("affixChoices")
        choices.setIconSize(QSize(18, 18))
        choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        choices.setTextElideMode(Qt.TextElideMode.ElideRight)
        body.addWidget(choices, 1)

        panel = QWidget()
        panel.setObjectName("affixFilterPanel")
        panel.setFixedWidth(230)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(10, 9, 10, 9)
        panel_layout.setSpacing(5)
        panel_header = QHBoxLayout()
        panel_header.setSpacing(5)
        panel_header.addWidget(QLabel("词条类别"))
        panel_header.addStretch(1)
        select_all = filter_action("全选")
        invert = filter_action("反选")
        panel_header.addWidget(select_all)
        panel_header.addWidget(invert)
        panel_layout.addLayout(panel_header)
        conflict_box = SquareCheckBox("显示冲突词条")
        conflict_box.setChecked(bool(self.filter_state.get("showConflicts", True)))
        panel_layout.addWidget(conflict_box)
        category_scroll = QScrollArea()
        category_scroll.setObjectName("affixCategoryScroll")
        category_scroll.setWidgetResizable(True)
        category_scroll.setFrameShape(QFrame.Shape.NoFrame)
        category_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        category_host = QWidget()
        category_layout = QVBoxLayout(category_host)
        category_layout.setContentsMargins(0, 0, 0, 0)
        category_layout.setSpacing(3)
        category_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        category_scroll.setWidget(category_host)
        panel_layout.addWidget(category_scroll, 1)
        body.addWidget(panel)
        layout.addLayout(body, 1)

        empty = QLabel("未找到词条")
        empty.setObjectName("affixEmpty")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setFixedHeight(40)
        layout.addWidget(empty)

        categories = sorted({str(option.get("category") or "其他") for option in self.options})
        excluded_categories = self.filter_state.setdefault("excludedCategories", set())
        category_boxes: list[QCheckBox] = []
        conflict_rows: set[int] = set()
        for category in categories:
            box = SquareCheckBox(category)
            box.setChecked(category not in excluded_categories)
            category_boxes.append(box)
            category_layout.addWidget(box)

        rows_meta: list[dict] = []
        warning = warning_icon(self.warning_path)
        for option in self.options:
            item = QListWidgetItem(str(option["name"]).translate(str.maketrans("\uFF08\uFF09", "()")))
            effect_id = int(option["id"])
            item.setData(Qt.ItemDataRole.UserRole, effect_id)
            color, tip = (self.tone_resolver(effect_id) if self.tone_resolver else (QColor("#e8e8ed"), ""))
            conflict = "不能共存" in tip or "不可选择" in tip
            if option.get("isCurse") and not conflict:
                color = QColor("#ff9caa")
            item.setForeground(color)
            item.setToolTip(tip)
            if conflict and not warning.isNull():
                item.setIcon(warning)
                conflict_rows.add(effect_id)
            else:
                icon = self._option_icon(option)
                if not icon.isNull():
                    item.setIcon(icon)
            if conflict and self.disable_conflicts:
                # Keep the item enabled for normal red text/icon rendering, but
                # remove selection so incompatible combinations cannot be chosen.
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setData(Qt.ItemDataRole.UserRole + 2, True)
            choices.addItem(item)
            rows_meta.append({"id": effect_id, "category": str(option.get("category") or "其他"), "conflict": conflict})

        def active_categories() -> set[str]:
            return {box.text() for box in category_boxes if box.isChecked()}

        def refresh() -> None:
            query = search.text().casefold().strip()
            categories_active = active_categories()
            visible = 0
            for row in range(choices.count()):
                item = choices.item(row)
                meta = rows_meta[row]
                if meta["conflict"] and not conflict_box.isChecked():
                    shown = False
                else:
                    shown = (not query or query in item.text().casefold()) and meta["category"] in categories_active
                item.setHidden(not shown)
                visible += int(shown)
            empty.setVisible(not visible)

        def set_all(checked: bool) -> None:
            for box in category_boxes:
                box.blockSignals(True)
                box.setChecked(checked)
                box.blockSignals(False)
            excluded = self.filter_state.setdefault("excludedCategories", set())
            excluded.clear()
            if not checked:
                excluded.update(categories)
            refresh()

        def invert_all() -> None:
            for box in category_boxes:
                box.blockSignals(True)
                box.setChecked(not box.isChecked())
                box.blockSignals(False)
            excluded = self.filter_state.setdefault("excludedCategories", set())
            excluded.clear()
            excluded.update(box.text() for box in category_boxes if not box.isChecked())
            refresh()

        def remember_category(category: str, checked: bool) -> None:
            excluded = self.filter_state.setdefault("excludedCategories", set())
            if checked:
                excluded.discard(category)
            else:
                excluded.add(category)

        def choose(item: QListWidgetItem) -> None:
            if bool(item.data(Qt.ItemDataRole.UserRole + 2)):
                return
            self.set_current(int(item.data(Qt.ItemDataRole.UserRole)))
            popup.close()

        search.textChanged.connect(refresh)
        conflict_box.toggled.connect(lambda checked: self.filter_state.__setitem__("showConflicts", bool(checked)))
        conflict_box.toggled.connect(refresh)
        for category, box in zip(categories, category_boxes):
            box.toggled.connect(lambda checked, value=category: remember_category(value, checked))
            box.toggled.connect(refresh)
        select_all.clicked.connect(lambda: set_all(True))
        invert.clicked.connect(invert_all)
        panel_toggle.setChecked(bool(self.filter_state.get("panelVisible", True)))
        panel.setVisible(panel_toggle.isChecked())
        panel_toggle.toggled.connect(lambda checked: self.filter_state.__setitem__("panelVisible", bool(checked)))
        panel_toggle.toggled.connect(panel.setVisible)
        choices.itemActivated.connect(choose)
        choices.itemClicked.connect(choose)
        refresh()
        point = self.mapToGlobal(self.rect().bottomLeft())
        screen = QApplication.screenAt(point)
        if screen:
            available = screen.availableGeometry()
            if point.y() + popup.height() > available.bottom():
                point.setY(self.mapToGlobal(self.rect().topLeft()).y() - popup.height())
            if point.x() + popup.width() > available.right():
                # Right-hand negative pickers anchor their popup's right edge to
                # the field, keeping the entire panel on the active monitor.
                point.setX(self.mapToGlobal(self.rect().bottomRight()).x() - popup.width())
            point.setX(max(available.left(), min(point.x(), available.right() - popup.width() + 1)))
            point.setY(max(available.top(), min(point.y(), available.bottom() - popup.height() + 1)))
        popup.move(point)
        popup.show()
        popup.activateWindow()
        search.setFocus()
        QTimer.singleShot(0, search.setFocus)
        self._popup = popup


class SwitchButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(42, 22)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QColor(str(self.property("accentColor") or
                           QApplication.instance().property("accentColor") or "#6554C9")) if self.isChecked() else QColor(8, 9, 15, 92)
        painter.setPen(QPen(QColor(255, 255, 255, 65), 1))
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(.5, .5, 41, 21), 10.5, 10.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#f6f6f8"))
        x = 30 if self.isChecked() else 11
        painter.drawEllipse(QPointF(x, 11), 7, 7)


class SquareCheckBox(QCheckBox):
    """Checkbox with a visible square frame and a check drawn inside."""

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.text_color = QColor("#e8e9ef")
        self.setMinimumSize(34 + self.fontMetrics().boundingRect(text).width(), 28)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def set_text_color(self, color: QColor) -> None:
        # Relic colors (e.g. blue on the blue backdrop) are too dark for text as-is.
        self.text_color = QColor(readable_text(color.name()))
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            painter.setOpacity(0.38)
        box = QRectF(1.5, (self.height() - 17) / 2.0, 17, 17)
        accent = QColor(str(self.property("accentColor") or
                            QApplication.instance().property("accentColor") or "#6554C9"))
        if self.isChecked():
            painter.setPen(QPen(QColor(255, 255, 255, 170), 1))
            painter.setBrush(accent)
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1))
            painter.setBrush(QColor(8, 9, 16, 90))
        painter.drawRoundedRect(box, CONTROL_RADIUS, CONTROL_RADIUS)
        if self.isChecked():
            painter.setPen(QPen(QColor("#ffffff"), max(1.5, 16 / 9)))
            painter.drawPolyline(QPolygonF([
                QPointF(box.left() + 3.5, box.top() + 8.5),
                QPointF(box.left() + 6.5, box.top() + 11.5),
                QPointF(box.left() + 12.5, box.top() + 4.5),
            ]))
        text_left = 26
        if not self.icon().isNull():
            size = self.iconSize()
            self.icon().paint(painter, QRect(text_left, (self.height() - size.height()) // 2,
                                            size.width(), size.height()))
            text_left += size.width() + 5
        painter.setPen(self.text_color)
        text_rect = QRectF(text_left, 1, max(0, self.width() - text_left - 2), self.height() - 2)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())

    def sizeHint(self) -> QSize:
        width = 34 + self.fontMetrics().boundingRect(self.text()).width()
        if not self.icon().isNull():
            width += self.iconSize().width() + 5
        return QSize(max(28, width), max(28, self.fontMetrics().height() + 8))


class VerticalTabs(QWidget):
    currentChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("dataTabs")
        self._buttons: list[QPushButton] = []
        self._data: list[object] = []
        self._current = -1
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(5, 5, 5, 5)
        self._layout.setSpacing(4)
        self._layout.addStretch(1)

    def addTab(self, text: str, icon: QIcon | None = None) -> int:
        index = len(self._buttons)
        button = QPushButton(text)
        button.setObjectName("dataTab")
        button.setCheckable(True)
        button.setFixedHeight(50)
        if icon is not None:
            button.setIcon(icon)
            button.setIconSize(QSize(26, 26))
        button.clicked.connect(lambda _checked=False, value=index: self.setCurrentIndex(value))
        self._group.addButton(button, index)
        self._layout.insertWidget(index, button)
        self._buttons.append(button)
        self._data.append(None)
        if self._current < 0:
            self.setCurrentIndex(0)
        return index

    def count(self) -> int:
        return len(self._buttons)

    def setTabData(self, index: int, value: object) -> None:
        self._data[index] = value

    def tabData(self, index: int) -> object:
        return self._data[index] if 0 <= index < len(self._data) else None

    def currentIndex(self) -> int:
        return self._current

    def setCurrentIndex(self, index: int) -> None:
        if not 0 <= index < len(self._buttons) or index == self._current:
            return
        self._current = index
        self._buttons[index].setChecked(True)
        self.currentChanged.emit(index)
